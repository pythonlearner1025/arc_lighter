"""Forward model of the arc-lighter loudspeaker.  OFFLINE ONLY: nothing here touches the device.

    left signal (44.1 kHz, -1..1)  ->  SBC  ->  ISR averaging + 12-bit duty  ->  coil current
    -> arc pulse (energy, timing, length)  ->  heat-release derivative  ->  air  ->  phone mic

Entry point for the harness:

    model(left_signal, settings) -> recording        (mono float array at settings['rec_fs'])

`settings` keys (all optional):
    carrier_hz 15625 | base_pct 28 | depth_pct 17 | min_pct 10 | max_pct 45
    interleave False   arc B takes the next half-period sample (needs the firmware option)
    trim_B 0.0         relative change of B duty (balance trim, firmware option)
    spread_pct 0.0     random carrier spread, +-pct of the period (firmware option)
    dc_block_hz 12.0   ISR DC blocker corner (0 = removed).  Firmware today: R=0.995 -> ~12 Hz.
    sbc 'ffmpeg' | 'surrogate' | 'none'     bitpool via sbc_kbps (default 328)
    right_signal None  control channel (default: silence).  Matters for joint stereo.
    rec_fs 44100, seed 0, params {name: value} overrides of PARAMS, noise True

Every uncertain constant lives in PARAMS = {name: (nominal, lo, hi, unit, what)}.
Nothing in the real arc is measured yet: the ranges are priors from physics and from one
phone video (a.wav), not facts.  fit_constants() narrows them from a recorded sweep.
"""
import os
import shutil
import subprocess
import tempfile

import numpy as np
import scipy.io.wavfile as wavfile
import scipy.signal as sg
from scipy.optimize import least_squares

FS = 44100
SIM_MULT = 8
FS_SIM = FS * SIM_MULT          # 352.8 kHz simulation grid for the pulse train
C_AIR = 343.0

# name: (nominal, lo, hi, unit, meaning / why uncertain)
PARAMS = {
    # --- driver: MOSFET + coil + cell ---------------------------------------------------
    "V_BAT":      (3.7, 3.2, 4.2, "V", "cell voltage under load"),
    "L_COIL_UH":  (200.0, 50.0, 1000.0, "uH", "primary inductance of the coil"),
    "R_LOOP":     (1.0, 0.3, 3.0, "ohm", "cell + switch + coil series resistance"),
    "I_SAT_A":    (3.0, 0.8, 8.0, "A", "coil saturation current (tanh knee); sets how far E follows duty^2"),
    # --- arc ----------------------------------------------------------------------------
    "D_TH":       (0.07, 0.03, 0.12, "duty", "duty below which the arc often fails to restrike"),
    "W_TH":       (0.012, 0.004, 0.03, "duty", "width of that restrike transition"),
    "ARC_KAPPA":  (0.5, 0.1, 1.5, "-", "arc burn time = KAPPA * d * T (flyback decay)"),
    "STRIKE_RHO": (1.1, 0.4, 3.0, "-", "pulse centre = k*T + RHO*d*T; 1 = strikes at MOSFET turn-off"),
    "STRIKE_JIT_US": (0.3, 0.03, 2.0, "us", "random breakdown delay (rms)"),
    "SLOPE_EXP":  (0.2, 0.0, 1.0, "-", "pressure ~ (j w)^n of arc power; 1 = ideal heat-release monopole. FIRST RECORDING: response flat 500-9000 Hz (n near 0), prior was 0.4..1.3"),
    "GAS_LP_HZ":  (40e3, 8e3, 120e3, "Hz", "heat-to-gas smoothing corner"),
    # --- noise --------------------------------------------------------------------------
    "PULSE_JIT":  (0.08, 0.008, 0.4, "-", "pulse-to-pulse relative energy noise (white, per arc)"),
    "WANDER":     (0.04, 0.005, 0.25, "-", "slow arc wander, relative energy (per arc)"),
    "WANDER_HZ":  (40.0, 3.0, 300.0, "Hz", "wander corner frequency"),
    "FLOW_NOISE": (0.03, 0.004, 0.15, "-", "pressure-domain white flow/turbulence noise at full-swing reference, scales with sqrt(power)"),
    # --- two arcs and geometry ----------------------------------------------------------
    "ARC_MISMATCH": (0.3, -0.6, 1.5, "-", "energy of arc B relative to A at equal duty"),
    "B_OFFSET_US": (0.0, -10.0, 10.0, "us", "timing error of arc B against the half period"),
    "PATH_DIFF_MM": (1.5, -8.0, 8.0, "mm", "extra path length arc B -> mic against arc A"),
    # --- microphone / phone -------------------------------------------------------------
    "MIC_HP_HZ":  (150.0, 60.0, 300.0, "Hz", "phone microphone / video processing high-pass"),
    "MIC_LP_HZ":  (18e3, 12e3, 21e3, "Hz", "microphone low-pass"),
    "MIC_NOISE_DB": (-115.0, -121.0, -108.0, "dB re FS^2/Hz", "recording noise floor (a.wav, arcs off: -112..-117)"),
    # --- codec ----------------------------------------------------------------------------
    "SBC_KBPS":   (328.0, 198.0, 345.0, "kbit/s", "bitrate the phone/Mac encoder picks (bitpool 53 = 328)"),
    # --- live fit only: not part of the priors used by the ablation (NAMES leaves them out) --------------
    "RESP_HF_DB": (0.0, 0.0, 15.0, "dB", "extra response rise from 8 kHz (0) to 14 kHz and above (this value); first recording suggests images above 10 kHz are over-strong"),
    "SENS_DB":    (0.0, -20.0, 60.0, "dB", "gain from model units to recorder full scale; applied to the arc signal only"),
    "REC_NOISE_DB": (-100.0, -125.0, -80.0, "dB re FS^2/Hz (white)", "recording floor of mic + room; used instead of MIC_NOISE_DB when given in params"),
}
LIVE_ONLY = ("SENS_DB", "REC_NOISE_DB", "RESP_HF_DB")
NAMES = [k for k in PARAMS if k not in LIVE_ONLY]


def nominal_params():
    return {k: v[0] for k, v in PARAMS.items() if k not in LIVE_ONLY}


def sample_params(n, seed=0, names=None):
    """Latin hypercube over the prior ranges (log-uniform for positive spans > 10x)."""
    rng = np.random.default_rng(seed)
    out = [nominal_params() for _ in range(n)]
    for k in (names or NAMES):
        nom, lo, hi = PARAMS[k][:3]
        u = (rng.permutation(n) + rng.random(n)) / n
        if lo > 0 and hi / lo > 10:
            vals = lo * (hi / lo) ** u
        else:
            vals = lo + (hi - lo) * u
        for i in range(n):
            out[i][k] = float(vals[i])
    return out


def to_unit(p, names):
    return np.array([(p[k] - PARAMS[k][1]) / (PARAMS[k][2] - PARAMS[k][1]) for k in names])


def from_unit(u, names, base=None):
    p = dict(base or nominal_params())
    for k, x in zip(names, u):
        p[k] = PARAMS[k][1] + float(np.clip(x, 0, 1)) * (PARAMS[k][2] - PARAMS[k][1])
    return p


# ------------------------------------------------------------------------------------------
# SBC
# ------------------------------------------------------------------------------------------
def _align(ref, y, maxlag=400):
    n = min(len(ref), len(y), 30000)
    c = sg.fftconvolve(y[:n], ref[:n][::-1], "full")
    lag = int(np.argmax(c[n - 1 - 50: n - 1 + maxlag])) - 50
    return lag


def sbc_ffmpeg(left, right=None, kbps=328.0):
    """Round trip through ffmpeg's SBC encoder/decoder (stereo, 44.1 kHz). Returns decoded left, right."""
    if shutil.which("ffmpeg") is None:
        raise RuntimeError("ffmpeg not found")
    left = np.asarray(left, float)
    right = np.zeros_like(left) if right is None else np.asarray(right, float)
    st = np.stack([left, right], 1)
    with tempfile.TemporaryDirectory() as d:
        wavfile.write(f"{d}/i.wav", FS, (np.clip(st, -1, 1) * 32767).astype(np.int16))
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", f"{d}/i.wav", "-c:a", "sbc", "-b:a",
                        f"{int(kbps)}k", f"{d}/o.sbc"], check=True)
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", f"{d}/o.sbc", "-f", "wav", f"{d}/o.wav"], check=True)
        _, y = wavfile.read(f"{d}/o.wav")
    y = y.astype(float) / 32768
    lag = 73  # SBC filter-bank delay; ffmpeg's output is constant here
    y = y[lag:lag + len(left)]
    if len(y) < len(left):
        y = np.pad(y, ((0, len(left) - len(y)), (0, 0)))
    return y[:, 0], y[:, 1]


def _mdct_basis(M=8):
    n = np.arange(2 * M)[:, None]
    k = np.arange(M)[None, :]
    return np.cos(np.pi / M * (n + 0.5 + M / 2) * (k + 0.5)) * np.sqrt(2.0 / M) * np.sin(np.pi * (n + 0.5) / (2 * M))


_BASIS = _mdct_basis()


def sbc_surrogate(left, right=None, kbps=328.0, blocks=16):
    """Pure numpy stand-in for SBC: 8-band lapped transform, 16-block frames, power-of-two scale
    factors, uniform mid-rise quantiser, SNR-method bit allocation to a bitpool shared by both
    channels.  Not bit exact (real SBC uses an 80-tap filter bank); compared with ffmpeg in sbc_check.py (noise
    flatter, a few dB higher).  Use only when ffmpeg is missing."""
    xs = [np.asarray(left, float), np.zeros(len(left)) if right is None else np.asarray(right, float)]
    n = len(xs[0])
    bitpool = int((kbps * 1000.0 * 128 / FS - 104) // blocks)
    nfr_blk = 8 * blocks
    pad = (-(n + 8)) % nfr_blk
    C = []
    for x in xs:
        xp = np.concatenate([np.zeros(8), x, np.zeros(pad + 16)])
        nf = (len(xp) - 8) // 8
        idx = np.arange(nf - 1)[:, None] * 8 + np.arange(16)[None, :]
        C.append(xp[idx] @ _BASIS)
    nf = (C[0].shape[0] // blocks) * blocks
    C = [c[:nf].reshape(-1, blocks, 8) for c in C]
    out = [np.zeros_like(c) for c in C]
    for g in range(C[0].shape[0]):
        sf = [np.ceil(np.log2(np.maximum(np.abs(c[g]).max(0), 1e-9) * 32768.0)) for c in C]
        need = np.concatenate(sf)
        bits = np.zeros(16)
        for sl in range(int(need.max()) - 40, int(need.max()) + 3):
            b = np.where(need < sl + 2, 0, np.minimum(need - sl, 16))
            if b.sum() <= bitpool:
                bits = b
                break
        for ci in range(2):
            bb = bits[ci * 8:(ci + 1) * 8]
            amp = 2.0 ** sf[ci] / 32768.0
            lev = 2.0 ** bb - 1
            z = C[ci][g] / np.maximum(amp, 1e-12)
            q = np.clip(np.floor((z + 1) * lev / 2), 0, np.maximum(lev - 1, 0))
            rec = np.where(lev > 0, ((2 * q + 1) / np.maximum(lev, 1) - 1) * amp, 0.0)
            out[ci][g] = rec
    res = []
    for oc in out:
        oc = oc.reshape(-1, 8)
        fr = oc @ _BASIS.T
        y = np.zeros(8 * oc.shape[0] + 16)
        for j in range(16):
            y[j:j + 8 * oc.shape[0]:8][:oc.shape[0]] += fr[:, j]
        res.append(y[8:8 + n] if len(y) >= 8 + n else np.pad(y[8:], (0, 8 + n - len(y))))
    return res[0], res[1]


def sbc_roundtrip(left, right=None, mode="ffmpeg", kbps=328.0):
    if mode == "none":
        return np.asarray(left, float), (np.zeros(len(left)) if right is None else np.asarray(right, float))
    if mode == "ffmpeg" and shutil.which("ffmpeg"):
        return sbc_ffmpeg(left, right, kbps)
    return sbc_surrogate(left, right, kbps)


# ------------------------------------------------------------------------------------------
# ISR sampler (what arc_lighter.ino does every carrier period)
# ------------------------------------------------------------------------------------------
def _boxcar(cs, a, b):
    """mean of the 44.1 kHz stream over fractional sample interval [a, b] (cs = cumsum with leading 0)."""
    n = len(cs) - 1
    ia = np.clip(a, 0, n)
    ib = np.clip(b, 0, n)
    ca = np.interp(ia, np.arange(n + 1), cs)
    cb = np.interp(ib, np.arange(n + 1), cs)
    w = np.maximum(ib - ia, 1e-6)
    return (cb - ca) / w


def isr_duty(sig, st, rng):
    """duty fraction of arc A and B per carrier period, period start times (s) and lengths (s).
    Same-duty mode: both arcs get the mean of the stream over the period.  Interleave mode: A gets
    the mean over the first half, B over the second half (the firmware option)."""
    fc = float(st["carrier_hz"])
    T = 1.0 / fc
    n_per = int(len(sig) / FS * fc) - 3
    spread = st.get("spread_pct", 0.0) / 100.0
    Tk = T * (1 + spread * (rng.random(n_per) * 2 - 1)) if spread > 0 else np.full(n_per, T)
    tk = np.concatenate([[0.0], np.cumsum(Tk)[:-1]]) + 0.5 * T
    cs = np.concatenate([[0.0], np.cumsum(sig)])
    a = tk * FS
    if st.get("interleave", False):
        mid = a + 0.5 * Tk * FS
        yA = _boxcar(cs, a, mid)
        yB = _boxcar(cs, mid, a + Tk * FS)
    else:
        yA = _boxcar(cs, a, a + Tk * FS)
        yB = yA
    fdc = st.get("dc_block_hz", 12.0)
    if fdc and fdc > 0:
        R = 1.0 - 2 * np.pi * fdc / fc
        same = yB is yA
        yA = sg.lfilter([1, -1], [1, -R], yA)
        yB = yA if same else sg.lfilter([1, -1], [1, -R], yB)
    cnt = 4096.0
    base = np.floor(st["base_pct"] * cnt / 100.0)
    depthc = np.floor(st["depth_pct"] * cnt / 100.0)
    mn = np.floor(st["min_pct"] * cnt / 100.0)
    mx = np.floor(min(st["max_pct"], 100 * (0.5 - 2.0 * fc * 1e-6)) * cnt / 100.0)
    out = []
    for y in (yA, yB):
        c = np.floor(base + np.floor(np.clip(y, -1, 1) * 32767 * depthc / 32768.0))
        out.append(np.clip(c, mn, mx) / cnt)
    N = int(st.get("update_every", 1))
    if N > 1:                       # firmware bug case: a new value only every N periods, the others are dropped
        for j in range(2):
            o = out[j]
            if st.get("update_mode", "drop") == "mean":      # the values of the N periods are averaged, then held
                m = len(o) // N * N
                v = np.repeat(o[:m].reshape(-1, N).mean(1), N)
                out[j] = np.concatenate([v, o[m:]])
            else:
                out[j] = np.repeat(o[::N], N)[:len(o)]
    return out[0], out[1] * (1.0 + st.get("trim_B", 0.0)), tk - 0.5 * T, Tk


# ------------------------------------------------------------------------------------------
# coil, arc and air
# ------------------------------------------------------------------------------------------
def coil_energy(d, T, p):
    """energy stored when the switch opens, J.  RL ramp with tanh saturation."""
    L = p["L_COIL_UH"] * 1e-6
    R = p["R_LOOP"]
    tau = L / R
    i = (p["V_BAT"] / R) * (1 - np.exp(-d * T / tau))
    ipk = p["I_SAT_A"] * np.tanh(i / p["I_SAT_A"])
    return 0.5 * L * ipk ** 2


def _pulses_to_grid(times, weights, n):
    """put weights at fractional positions on the FS_SIM grid (linear split keeps timing exact)."""
    pos = times * FS_SIM
    i0 = np.floor(pos).astype(np.int64)
    fr = pos - i0
    ok = (i0 >= 0) & (i0 < n - 1)
    i0, fr, w = i0[ok], fr[ok], weights[ok]
    return (np.bincount(i0, weights=w * (1 - fr), minlength=n + 2)[:n]
            + np.bincount(i0 + 1, weights=w * fr, minlength=n + 2)[:n])


_K_CAL = {}


def _k_cal():
    """Instrument gain: a full-swing 1 kHz tone at nominal constants reads -66 dBFS rms at 1 kHz
    (about the loudest note in a.wav).  Absolute level is a guess; only differences matter."""
    if "k" not in _K_CAL:
        t = np.arange(int(0.5 * FS)) / FS
        r = model(np.sin(2 * np.pi * 1000 * t), {"sbc": "none", "noise": False, "dc_block_hz": 0, "_k": 1.0})
        sos = sg.butter(4, [700 / (FS / 2), 1400 / (FS / 2)], "band", output="sos")
        r = sg.sosfilt(sos, r)[int(0.1 * FS):]
        _K_CAL["k"] = 10 ** (-66 / 20) / (np.sqrt(np.mean(r ** 2)) + 1e-30)
    return _K_CAL["k"]


def _lp1(x, fc, fs):
    a = np.exp(-2 * np.pi * fc / fs)
    return sg.lfilter([1 - a], [1, -a], x)


def model(left_signal, settings=None):
    """The one function the harness plugs in.  See module docstring for `settings`."""
    st = {"carrier_hz": 15625.0, "base_pct": 28.0, "depth_pct": 17.0, "min_pct": 10.0, "max_pct": 45.0,
          "interleave": False, "trim_B": 0.0, "spread_pct": 0.0, "dc_block_hz": 12.0, "sbc": "ffmpeg",
          "right_signal": None, "rec_fs": FS, "seed": 0, "params": {}, "noise": True}
    st.update(settings or {})
    p = nominal_params()
    p.update(st["params"])
    rng = np.random.default_rng(st["seed"])
    x = np.asarray(left_signal, float)
    if st["sbc"] != "none":
        x, _ = sbc_roundtrip(x, st["right_signal"], st["sbc"], p["SBC_KBPS"])
    dA, dB, t0, Tk = isr_duty(x, st, rng)
    n_per = len(dA)
    # LEDC latches at the next overflow: duty set in period k acts in period k+1 (pure delay)
    fc = st["carrier_hz"]
    T = 1.0 / fc
    dur = len(x) / FS
    N = int(dur * FS_SIM) + 64
    noise = st["noise"]
    pulses_t, pulses_w = [], []
    wander = None
    for arc, d in enumerate((dA, dB)):
        tstart = t0 + (0.5 * Tk if arc else 0.0) + T  # +T: one-period latch delay
        E = coil_energy(d, Tk, p)
        if arc:
            E = E * (1 + p["ARC_MISMATCH"])
        if noise:
            pk = 1.0 / (1.0 + np.exp(-(d - p["D_TH"]) / p["W_TH"]))
            keep = rng.random(n_per) < pk
            w = rng.standard_normal(n_per)
            wan = _lp1(rng.standard_normal(n_per), p["WANDER_HZ"], fc)
            wan = wan / (np.std(wan) + 1e-12)
            E = E * np.maximum(0, 1 + p["PULSE_JIT"] * w + p["WANDER"] * wan) * keep
            jit = p["STRIKE_JIT_US"] * 1e-6 * rng.standard_normal(n_per)
        else:
            jit = np.zeros(n_per)
        tau = np.maximum(p["ARC_KAPPA"] * d * Tk, 0.5e-6)
        tpos = tstart + p["STRIKE_RHO"] * d * Tk + jit
        # end alignment (firmware LEDC hpoint = grid - c*duty): the pulse start moves so that the strike lands on the grid
        tpos = tpos - st.get("end_align_c", 0.0) * d * Tk
        if arc:
            tpos = tpos + p["B_OFFSET_US"] * 1e-6 + p["PATH_DIFF_MM"] * 1e-3 / C_AIR - st.get("phase_B_us", 0.0) * 1e-6
        P = E / tau
        pulses_t += [tpos, tpos + tau]
        pulses_w += [P, -P]
    dq = _pulses_to_grid(np.concatenate(pulses_t), np.concatenate(pulses_w), N)
    # heat -> gas smoothing, then slope correction
    dq = _lp1(dq, p["GAS_LP_HZ"], FS_SIM)
    # mean arc power (for flow noise) from pulse energies
    # decimate to the audio rate
    y = sg.resample_poly(dq, 1, SIM_MULT, window=("kaiser", 8.0))
    if abs(p["SLOPE_EXP"] - 1.0) > 1e-6:
        Y = np.fft.rfft(y)
        f = np.fft.rfftfreq(len(y), 1 / FS)
        Y *= (np.maximum(f, 20.0) / 1000.0) ** (p["SLOPE_EXP"] - 1.0)
        y = np.fft.irfft(Y, len(y))
    if p.get("RESP_HF_DB", 0.0) != 0.0:
        Y = np.fft.rfft(y)
        f = np.fft.rfftfreq(len(y), 1 / FS)
        Y *= 10 ** (p["RESP_HF_DB"] / 20 * np.clip((f - 8000.0) / 6000.0, 0, 1) ** 2)
        y = np.fft.irfft(Y, len(y))
    k = st.get("_k") or _k_cal()
    y = y * k * 10 ** (p.get("SENS_DB", 0.0) / 20)
    if noise:
        # pressure-domain flow noise ~ sqrt(local arc power)
        pw = _lp1(np.abs(sg.resample_poly(_pulses_power(pulses_t, pulses_w, N), 1, SIM_MULT)), 200.0, FS)
        pw = pw / (pw.max() + 1e-30)
        ref = 10 ** (-66 / 20)
        y = y + ref * p["FLOW_NOISE"] * np.sqrt(pw[:len(y)]) * rng.standard_normal(len(y))
    # microphone
    sos = sg.butter(2, p["MIC_HP_HZ"] / (FS / 2), "high", output="sos")
    y = sg.sosfilt(sos, y)
    sos = sg.butter(4, min(p["MIC_LP_HZ"], 0.49 * FS) / (FS / 2), "low", output="sos")
    y = sg.sosfilt(sos, y)
    if noise:
        nz = st["params"].get("REC_NOISE_DB", p["MIC_NOISE_DB"])
        y = y + rng.standard_normal(len(y)) * np.sqrt(10 ** (nz / 10) * FS / 2)
    rf = st["rec_fs"]
    if rf != FS:
        from math import gcd
        g = gcd(rf, FS)
        y = sg.resample_poly(y, rf // g, FS // g)
    return y


def _pulses_power(ts, ws, N):
    """crude arc-power track (positive pulse weights only, spread on the grid) for noise scaling."""
    t = np.concatenate(ts)
    w = np.concatenate(ws)
    m = w > 0
    return _pulses_to_grid(t[m], w[m], N)


# ------------------------------------------------------------------------------------------
# fitting constants to a recorded sweep
# ------------------------------------------------------------------------------------------
FIT_BANDS = np.geomspace(150, 20000, 36)


def spec_features(rec, fs=FS, n=4096):
    """log band-power spectrogram, 1/6-octave-ish bands x 0.25 s frames (phase- and timing-tolerant)."""
    f, t, S = sg.spectrogram(rec, fs, nperseg=n, noverlap=n // 2, mode="psd")
    edges = FIT_BANDS
    out = np.zeros((len(edges) - 1, S.shape[1]))
    for i in range(len(edges) - 1):
        m = (f >= edges[i]) & (f < edges[i + 1])
        out[i] = S[m].mean(0) if m.any() else 1e-30
    return 10 * np.log10(out + 1e-16)


def carrier_line_db(rec, fc, fs=FS):
    if fc > 0.46 * fs:
        return -120.0
    f, P = sg.welch(rec, fs, nperseg=16384)
    m = (f > fc - 60) & (f < fc + 60)
    mm = (f > fc - 800) & (f < fc + 800) & ~m
    return 10 * np.log10(P[m].max() + 1e-16) - 10 * np.log10(P[mm].mean() + 1e-16)


def fit_constants(left_signal, recording, settings=None, free=("L_COIL_UH", "I_SAT_A", "SLOPE_EXP", "D_TH",
                  "ARC_KAPPA", "STRIKE_RHO", "PULSE_JIT", "FLOW_NOISE", "ARC_MISMATCH", "MIC_HP_HZ"),
                  x0=None, max_nfev=25, verbose=0):
    """Fit named constants to a recording of `left_signal` (a sweep, ideally with a few levels).

    The recording must start at the same instant as the left signal (the harness trims the
    Bluetooth latency).  Cost = log-spectrogram distance + carrier-line level.  The log-band
    mean is matched too, so the gain is absorbed by the fit, not assumed.  Returns
    (params, result).  Uncertain constants not in `free` stay at their nominal value."""
    settings = dict(settings or {})
    base = dict(settings.get("params", {}))
    right = settings.get("right_signal")
    x, _ = sbc_roundtrip(left_signal, right, settings.get("sbc", "ffmpeg"))
    s2 = dict(settings, sbc="none", noise=True, seed=1)
    fs_rec = settings.get("rec_fs", FS)
    ref = spec_features(np.asarray(recording, float), fs_rec)
    fc = settings.get("carrier_hz", 15625.0)
    ref_c = carrier_line_db(np.asarray(recording, float), fc, fs_rec)
    start = from_unit(to_unit(dict(nominal_params(), **base), free) if x0 is None else x0, free, dict(nominal_params(), **base))

    def resid(u):
        s2["params"] = from_unit(u, free, dict(nominal_params(), **base))
        r = model(x, s2)
        n = min(len(r), len(recording))
        sf = spec_features(r[:n], fs_rec)
        m = min(sf.shape[1], ref.shape[1])
        d = (sf[:, :m] - ref[:, :m])
        d = np.maximum(d, -40)
        res = np.concatenate([d.ravel() / np.sqrt(d.size) * 3.0, [(carrier_line_db(r, fc, fs_rec) - ref_c) / 6.0]])
        return res

    u0 = to_unit(start, free)
    sol = least_squares(resid, u0, bounds=(0, 1), diff_step=0.05, max_nfev=max_nfev, verbose=verbose)
    return from_unit(sol.x, free, dict(nominal_params(), **base)), sol


def selftest(seeds=(3, 4, 5, 6), free=("SLOPE_EXP", "L_COIL_UH", "I_SAT_A", "ARC_KAPPA", "PULSE_JIT", "FLOW_NOISE", "MIC_HP_HZ", "STRIKE_RHO")):
    """Simulate a recording of a two-level log sweep with random constants (the other constants stay
    nominal), fit `free` from the nominal start, print |fit - truth| / prior range per constant.
    A value near 0.29 means 'no better than the prior' (uniform prior sd).  About 30 s."""
    t = np.arange(int(3.0 * FS)) / FS
    f = 100 * (15000 / 100) ** (t / t[-1])
    sweep = np.where(t < 1.5, 0.35, 0.9) * np.sin(2 * np.pi * np.cumsum(f) / FS)
    err = {k: [] for k in free}
    for sd in seeds:
        truth = sample_params(1, sd, list(free))[0]
        rec = model(sweep, {"sbc": "none", "params": truth, "seed": 11})
        fit, _ = fit_constants(sweep, rec, {"sbc": "none"}, free=list(free), max_nfev=20)
        for k in free:
            err[k].append(abs(fit[k] - truth[k]) / (PARAMS[k][2] - PARAMS[k][1]))
    print("%-12s %s" % ("constant", "median |error| / range over %d fits" % len(seeds)))
    for k in free:
        print("%-12s %.2f" % (k, float(np.median(err[k]))))
    return err


if __name__ == "__main__":
    selftest()
