"""Candidate sound chains for the plasma-arc speaker, as switchable blocks.

render(x, cfg, gain_db) -> (left, info)
    x        mono music, 44.1 kHz, any level
    left     left-channel signal for RAW mode.  The firmware sets duty = base + depth * left with
             BASE_PCT = 28, DEPTH_PCT = 17 (send those in the frame, protocol offsets 10/12).
    info     mean duty and heat proxies, trough violations, base-leak, etc.

Use:  s, info = render(music_44k, BEST, gain_db=4.0)   # then send s as the left channel, frame base 28 %, depth 17 %

Blocks (cfg flags; PLAIN = all off, FULL = all on, BEST = bass+mband+phase+clip):
    bass     virtual bass: take 40-170 Hz out of the drive, add harmonics (rectifier + b|b|) at 200-1500 Hz
    eq       drive low-pass (inverse of the +6 dB/oct heat-release response), corner EQ_HZ
    mband    6-band look-ahead dynamics; per-frame LP gives the swing budget to the bands where
             (f^2 * ear sensitivity) is largest, within +-MB_RANGE_DB of the tonal target
    phase    time-varying Hilbert phase rotation picks the angle with the lowest local peak
    clip     iterative clip-and-filter (CLIP_MODE='limit': look-ahead smooth limiter); off: legacy rational soft clip
    aa       linear-phase low-pass below carrier/2 (or carrier in interleave) before the sampler
    pmap     square-root style energy law: duty = (power-linear drive)^(1/gamma_hat)
    nspre    natural-sampling pre-warp: the arc fires at the turn-off edge, so pulse time moves with duty
    envbase  base duty follows the (look-ahead) swing envelope; trough stays at the floor, heat budget held

Everything here runs offline in numpy.  The real-time subset and its cost is in README.md.
"""
import numpy as np
import scipy.signal as sg
from scipy.ndimage import minimum_filter1d, maximum_filter1d, uniform_filter1d

FS = 44100
BASE, DEPTH = 0.28, 0.17          # what the frame must carry (28 %, 17 %)
D_FLOOR, D_HI, D_MEAN = 0.12, 0.45, 0.28
BLOCKS = ["bass", "eq", "mband", "phase", "clip", "aa", "pmap", "nspre", "envbase"]
OPT = dict(SLOPE_HAT=0.2, EQ_HZ=4000.0, MB_RANGE_DB=4.0, GAMMA_HAT=2.0, RHO_HAT=1.1, CARRIER=15625.0, INTERLEAVE=False,
           HP_HZ=90.0, VB_HP_HZ=200.0, RMS=0.25, LOOK_MS=60.0, CLIP_MODE="icf", ICF_BW=5000.0, ICF_ITERS=4)
PLAIN = {b: False for b in BLOCKS}
FULL = {b: True for b in BLOCKS}
# Recommended chain after an offline ablation: the four blocks that helped in every constants draw.
BEST = dict(PLAIN, mband=True, phase=True, clip=True)     # bass (virtual bass) left out: neutral under the coherent score, unproven by ear
BEST_VB = dict(BEST, bass=True)


def cfg_of(on=(), **opt):
    c = dict(PLAIN)
    for b in on:
        c[b] = True
    c.update(opt)
    return c


# ---------------------------------------------------------------- helpers
def _sos(kind, f, order=2):
    return sg.butter(order, f / (FS / 2), kind, output="sos")


def lp1(x, fc):
    a = np.exp(-2 * np.pi * fc / FS)
    return sg.lfilter([1 - a], [1, -a], x)


def a_weight_pow(f):
    """A-weighting as a power gain (linear), f in Hz."""
    f2 = np.asarray(f, float) ** 2
    ra = 12194.0 ** 2 * f2 ** 2 / ((f2 + 20.6 ** 2) * np.sqrt((f2 + 107.7 ** 2) * (f2 + 737.9 ** 2)) * (f2 + 12194.0 ** 2))
    return (ra * 10 ** (2.0 / 20)) ** 2


def rms(x):
    return float(np.sqrt(np.mean(np.square(x)) + 1e-20))


# ---------------------------------------------------------------- legacy chain (audio_dsp.h in float)
def legacy(x):
    """Float emulation of AudioDsp::process: HP 250 Hz (2nd order), peak-follower AGC, rational soft clip."""
    y = sg.sosfilt(_sos("high", 250.0), x)
    n = len(y)
    env = 0.0
    rel = 1.0 - 1.0 / (FS * 0.080)
    g = 1.0
    out = np.empty(n)
    ay = np.abs(y)
    atk = 1 - np.exp(-32 / FS / 0.008)
    rl = 1 - np.exp(-32 / FS / 0.5)
    for i in range(n):
        a = ay[i]
        env = env + (a - env) * 0.25 if a > env else env * rel
        if i % 32 == 31:
            want = 1.0
            if env >= 150 / 32768:
                want = min(8.0, max(0.25, 0.75 / env))
            g += (want - g) * (atk if want < g else rl)
        out[i] = y[i] * g
    T = 0.5
    R = 1 - T
    au = np.abs(out)
    e = np.maximum(au - T, 0)
    o = np.where(au > T, T + R * e / (R + e), au)
    return np.sign(out) * np.minimum(o, 1.0)


def plain_chain(x, gain_db=0.0):
    """HP 90 Hz, static gain to RMS target, hard clip, linear duty.  The 'nothing clever' reference."""
    y = sg.sosfilt(_sos("high", 90.0), x)
    y = y / rms(y) * OPT["RMS"] * 10 ** (gain_db / 20)
    return np.clip(y, -1, 1)


# ---------------------------------------------------------------- blocks
def b_bass(x, on, o):
    if not on:
        return sg.sosfilt(_sos("high", o["HP_HZ"]), x), {}
    rest = sg.sosfilt(_sos("high", o["VB_HP_HZ"], 4), x)
    b = sg.sosfilt(sg.butter(2, [40 / (FS / 2), 170 / (FS / 2)], "band", output="sos"), x)
    ab = np.abs(b)
    env = lp1(ab, 25.0) + 1e-5
    even = ab - env                                    # rectifier: 2f0, 4f0 ... (degree 1 in amplitude)
    odd = b * ab / (env * 2.0)                         # b|b| / env: 3f0, 5f0 ...
    h = sg.sosfilt(sg.butter(2, [200 / (FS / 2), 1500 / (FS / 2)], "band", output="sos"), 0.9 * even + 0.6 * odd)
    return rest + 1.0 * h, {}


def b_eq(v, on, o):
    if not on:
        return v
    return lp1(v, o["EQ_HZ"])


_MB_EDGES = [160, 500, 1250, 3000, 7000]


def b_mband(v, on, o, target_rms):
    """Look-ahead six-band dynamics with a per-frame linear programme for the swing budget."""
    if not on:
        return v
    bands, rest = [], v
    for fe in _MB_EDGES:
        lo = sg.sosfilt(_sos("low", fe, 2), sg.sosfilt(_sos("low", fe, 2), rest))
        bands.append(lo)
        rest = rest - lo
    bands.append(rest)
    B = np.stack(bands)                                  # [6, n]
    n = B.shape[1]
    H = 220                                              # 5 ms frames
    a12 = np.exp(-1 / (0.012 * FS))
    p = sg.lfilter([1 - a12], [1, -a12], B ** 2, axis=1)
    pf = p[:, H // 2::H].T                               # [F, 6]
    pf = np.vstack([pf[2:], np.repeat(pf[-1:], 2, 0)])   # ~10 ms look-ahead
    fcen = np.array([100, 280, 700, 1900, 4600, 10000.0])
    c = fcen ** (2.0 * o['SLOPE_HAT']) * a_weight_pow(fcen)   # radiated power per unit swing ~ f^(2n); n fitted (first recording: ~0)
    order = np.argsort(-c)
    rho = 10 ** (o["MB_RANGE_DB"] / 10)
    Bd = target_rms ** 2
    tot = pf.sum(1)
    gate = (1e-3 * target_rms) ** 2
    G = np.ones_like(pf)
    for i in range(len(pf)):
        s2 = pf[i]
        if tot[i] < gate:
            continue
        B_i = min(Bd, tot[i] * 16.0)                     # at most +12 dB boost
        v0 = B_i / tot[i]
        vlo, vhi = v0 / rho, v0 * rho
        vb = np.full(6, vlo)
        remain = B_i - vlo * tot[i]
        for k in order:
            if remain <= 0:
                break
            add = min(remain, (vhi - vlo) * s2[k])
            vb[k] += add / max(s2[k], 1e-20)
            remain -= add
        G[i] = np.sqrt(vb)
    t_fr = np.arange(len(pf)) * H + H // 2
    gains = np.stack([np.interp(np.arange(n), t_fr, G[:, k]) for k in range(6)])
    return (gains * B).sum(0)


def b_phase(v, on, o):
    if not on:
        return v, {}
    vh = np.imag(sg.hilbert(v))
    angs = np.arange(8) * np.pi / 4
    blk = 2048
    nb = int(np.ceil(len(v) / blk))
    pad = nb * blk - len(v)
    pk = np.zeros((8, nb))
    for i, a in enumerate(angs):
        r = np.pad(np.cos(a) * v + np.sin(a) * vh, (0, pad))
        m = np.abs(r).reshape(nb, blk).max(1)
        pk[i] = maximum_filter1d(m, 3)
    choice = angs[np.argmin(pk, 0)]
    # smooth the choice: hold the previous angle unless the gain is > 5 %
    cur = choice[0]
    sel = np.empty(nb)
    for b in range(nb):
        best = int(np.argmin(pk[:, b]))
        icur = int(np.argmin(np.abs(((angs - cur + np.pi) % (2 * np.pi)) - np.pi)))
        if pk[best, b] < 0.95 * pk[icur, b]:
            cur = angs[best]
        sel[b] = cur
    ph = np.unwrap(sel)
    ph_t = np.interp(np.arange(len(v)), (np.arange(nb) + 0.5) * blk, ph)
    return np.cos(ph_t) * v + np.sin(ph_t) * vh, {"phase_angles": sel}


def limiter(v, look_ms=1.5):
    L = int(look_ms * 1e-3 * FS)
    g = np.minimum(1.0, 1.0 / np.maximum(np.abs(v), 1e-9))
    g = minimum_filter1d(g, 2 * L + 1, mode="nearest")
    g = uniform_filter1d(g, L + 1, mode="nearest")
    return np.clip(v * g, -1, 1)


def clip_icf(v, bw=5000.0, iters=4):
    """iterative clip-and-filter: the clipping error is band-limited to the music band before it is
    subtracted again, so the distortion that remains lies under the signal, not in the images above it."""
    h = sg.firwin(33, bw, fs=FS, window=("kaiser", 6.0))
    y = v.copy()
    for _ in range(iters):
        e = np.clip(y, -1, 1) - y
        if not e.any():
            break
        y = y + np.convolve(np.pad(e, (16, 16)), h, "valid")
    return np.clip(y, -1, 1)


def softclip(v, knee=0.5):
    au = np.abs(v)
    e = np.maximum(au - knee, 0)
    return np.sign(v) * np.where(au > knee, knee + (1 - knee) * e / ((1 - knee) + e), au)


def b_aa(v, on, o):
    if not on:
        return v
    fcut = 0.42 * o["CARRIER"] * (2.0 if o["INTERLEAVE"] else 1.0)
    fcut = min(fcut, 20000.0)
    h = sg.firwin(129, fcut, fs=FS, window=("kaiser", 7.0))
    return np.convolve(np.pad(v, (64, 64), mode="edge"), h, "valid")[:len(v)]


def _lookahead_env(a, look_ms, rel_ms, hop=110):
    """decimated max-hold over +-look, one-sided release. returns full-rate envelope."""
    n = len(a)
    nb = n // hop + 1
    m = np.pad(np.abs(a), (0, nb * hop - n)).reshape(nb, hop).max(1)
    Lw = max(1, int(look_ms * 1e-3 * FS / hop))
    m = maximum_filter1d(m, 2 * Lw + 1, mode="nearest")
    # release to the right only (so the envelope never drops before the signal does)
    rel = np.exp(-hop / FS / (rel_ms * 1e-3))
    e = m.copy()
    for i in range(1, nb):
        e[i] = max(m[i], e[i - 1] * rel)
    # smooth (zero-phase) so the base moves slowly
    fr = FS / hop
    b, a_ = sg.butter(2, 12.0 / (fr / 2))
    es = sg.filtfilt(b, a_, e)
    t = (np.arange(nb)) * hop + hop / 2
    return np.interp(np.arange(n), t, es)


def duty_design(v, on_pmap, on_nspre, on_env, o):
    """drive v in [-1,1] -> duty trajectory in [D_FLOOR..D_HI] with mean(d) <= D_MEAN."""
    gam = o["GAMMA_HAT"] if on_pmap else 1.0
    qlo, qhi = D_FLOOR ** gam, D_HI ** gam
    Hh = 0.5 * (qhi - qlo)
    info = {}
    if on_env:
        A = np.clip(_lookahead_env(v, o["LOOK_MS"], 300.0), 0.02, 1.0)

        def make(lam):
            return qlo + lam * Hh * A + lam * Hh * v
        lam = 1.0
        if np.mean(np.clip(make(1.0), qlo * 0.5, qhi) ** (1 / gam)) > D_MEAN:
            lo_, hi_ = 0.0, 1.0
            for _ in range(30):
                lam = 0.5 * (lo_ + hi_)
                if np.mean(np.clip(make(lam), qlo * 0.5, qhi) ** (1 / gam)) > D_MEAN:
                    hi_ = lam
                else:
                    lo_ = lam
            lam = lo_
        q = make(lam)
        qc = qlo + lam * Hh * A
        info["lambda"] = lam
        info["trough_violation"] = float(np.mean(q < qlo * 0.98))
        dq = np.gradient(q)
        info["base_leak_db"] = 10 * np.log10(np.mean(np.gradient(qc) ** 2) / (np.mean(dq ** 2) + 1e-20) + 1e-20)
    else:
        lo_, hi_ = qlo + 1e-6, qhi - 1e-6
        for _ in range(40):
            c = 0.5 * (lo_ + hi_)
            Hf = min(c - qlo, qhi - c)
            if np.mean((c + Hf * v) ** (1 / gam)) > D_MEAN:
                hi_ = c
            else:
                lo_ = c
        c = lo_
        Hf = min(c - qlo, qhi - c)
        q = c + Hf * v
        info["base_leak_db"] = -200.0
    q = np.clip(q, qlo * 0.5, qhi)
    if on_nspre:
        # pulses sit at k*T + rho*d*T, so pulse spacing (= local pulse density) changes with duty.
        # w(s) = P_t(s + theta(s)) * (1 + theta'(s)); energy per pulse ~ d^gh.  Three fixed-point passes.
        gh = o["GAMMA_HAT"]
        n = len(q)
        d = np.clip(q, 1e-6, None) ** (1 / gam)
        Pt = d ** gh
        T_fs = FS / o["CARRIER"]
        idx = np.arange(n)
        for _ in range(3):
            theta = o["RHO_HAT"] * T_fs * d
            w = np.interp(idx + theta, idx, Pt) * (1 + np.gradient(theta))
            d = np.clip(w, (0.5 * D_FLOOR) ** gh, D_HI ** gh) ** (1 / gh)
        q = d ** gam
    d = np.clip(q, 1e-6, None) ** (1 / gam)
    d = np.clip(d, 0.10, D_HI)
    info.update(mean_d=float(d.mean()), mean_d2=float((d ** 2).mean()), mean_d3=float((d ** 3).mean()))
    return d, info


def render(x, cfg=None, gain_db=0.0, **opt):
    """Full pipeline.  cfg: dict of block flags (see BLOCKS) plus option overrides."""
    cfg = dict(PLAIN if cfg is None else cfg)
    o = dict(OPT)
    o.update({k: cfg.pop(k) for k in list(cfg) if k in OPT})
    o.update(opt)
    x = np.asarray(x, float)
    x = x - x.mean()
    info = {}
    v, _ = b_bass(x, cfg["bass"], o)
    v = b_eq(v, cfg["eq"], o)
    tgt = o["RMS"]
    v = v / (rms(v) + 1e-12) * tgt                       # static level (the "AGC set-point")
    v = b_mband(v, cfg["mband"], o, tgt)
    v, pi = b_phase(v, cfg["phase"], o)
    info.update(pi)
    v = v / (np.max(np.abs(v)) + 1e-12) * 10 ** (gain_db / 20)   # 0 dB = peak at full swing, > 0 dB drives the limiter
    if cfg["clip"]:
        v = clip_icf(v, o["ICF_BW"], o["ICF_ITERS"]) if o["CLIP_MODE"] == "icf" else limiter(v)
    else:
        v = softclip(v)
    v = b_aa(v, cfg["aa"], o)
    v = np.clip(v, -1, 1)
    d, di = duty_design(v, cfg["pmap"], cfg["nspre"], cfg["envbase"], o)
    info.update(di)
    s = np.clip((d - BASE) / DEPTH, -1.0, 1.0)
    info["crest"] = float(np.max(np.abs(v)) / rms(v))
    return s, info


def settings_for(cfg=None, **extra):
    """frame / model settings that go with the signal"""
    st = {"base_pct": 28.0, "depth_pct": 17.0, "min_pct": 10.0, "carrier_hz": OPT["CARRIER"]}
    st.update(extra)
    return st
