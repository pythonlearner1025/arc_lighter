"""Scores. Each function takes aligned recordings and returns plain floats/arrays.
Units are in SCORE_INFO. Everything measured through the microphone is a comparison
value unless the info line says otherwise (microphone, preamp and room are not calibrated)."""
import numpy as np
from scipy import signal, ndimage
from . import dsp

NAN = float("nan")
HI = 15000.0

# name: (unit, validity, better)
SCORE_INFO = {
    "fr_db": ("dB re 1 kHz band, 1/6 oct", "comparison: mic and room are in the chain", ""),
    "bass_gap_db": ("dB", "comparison; mean 100-300 Hz minus mean 500-2000 Hz", "higher"),
    "hf_rolloff_db": ("dB", "comparison; mean 8-16 kHz minus mean 500-2000 Hz", "higher"),
    "fr_flatness_db": ("dB rms", "comparison; rms of response 100 Hz-16 kHz about its 500-2000 Hz mean", "lower"),
    "f_lo_10db": ("Hz", "comparison; lowest frequency within 10 dB of the mid band", "lower"),
    "f_hi_10db": ("Hz", "comparison; highest frequency within 10 dB of the mid band", "higher"),
    "thd_pct": ("% (harmonics 2-5 re fundamental), noise removed", "approximately absolute if mic is flat; else comparison", "lower"),
    "thd_mid_pct": ("% 200-2000 Hz", "see thd_pct", "lower"),
    "thd_high_pct": ("% 2-8 kHz", "see thd_pct", "lower"),
    "thd_floor_pct": ("% (smallest THD this measurement can see)", "limit of the measurement", ""),
    "imd_db": ("dB, power in 1/6-oct gap bands re one tone", "approximately absolute; comparison near the floor", "lower"),
    "imd_floor_db": ("dB, same bands with no signal (arc hiss, room)", "limit of the measurement", ""),
    "imd_corrected_db": ("dB, imd with the noise floor power removed", "see imd_db", "lower"),
    "hiss_dbfs": ("dB re recorder full scale, 20 Hz-15 kHz, room noise removed", "comparison (mic gain unknown)", "lower"),
    "hiss_dba": ("dB(A) re recorder full scale", "comparison", "lower"),
    "hiss_floor_limited": ("bool", "True: room noise hides the hiss; the value is an upper bound", ""),
    "carrier_hz": ("Hz found", "absolute within 6 Hz", ""),
    "carrier_dbfs": ("dB re recorder full scale (tone rms)", "comparison: mic response above 15 kHz unknown", "lower"),
    "hf_band_dbfs": ("dB re recorder full scale, 15-24 kHz", "comparison", "lower"),
    "whine_prom_db": ("dB peak over local median, 200 Hz-15 kHz", "approximately absolute", "lower"),
    "whine_hz": ("Hz", "", ""),
    "compression_top_db": ("dB (small-signal gain minus gain at top step)", "approximately absolute", "lower"),
    "p1db_in_dbfs": ("dB FS input level of 1 dB compression, nan if none", "approximately absolute", "higher"),
    "gain_small_db": ("dB (recorded FS per input FS)", "comparison", ""),
    "lufs_in": ("LUFS (BS.1770-4) of the original", "absolute", ""),
    "lufs_rec": ("LUFS of the recording, re recorder full scale", "comparison only (no SPL calibration)", ""),
    "loudness_gain_lu": ("LU, recording minus original", "comparison only", ""),
    "dba_rec": ("dB(A) re recorder full scale", "comparison only", ""),
    "dba_in": ("dB(A) re full scale of the original", "absolute", ""),
    "snr_hiss_db": ("dB, music level over arc hiss, 20 Hz-15 kHz", "comparison (room noise removed from hiss)", "higher"),
    "snr_hiss_dba": ("dB, same, A-weighted", "comparison", "higher"),
    "carrier_rel_music_db": ("dB, carrier line re music rms, 20 Hz-15 kHz", "comparison", "lower"),
    "hf_rel_music_db": ("dB, 15-24 kHz power re music power", "comparison", "lower"),
    "bark_dist_db": ("dB, rms over 24 Bark bands, A-weighted, level matched", "comparison", "lower"),
    "bark_dist_floor_db": ("dB, Bark distance of a perfect lighter at this level in this room", "limit of the measurement: read bark_dist_db minus this", "lower"),
    "mel_dist_floor_db": ("dB, same for mel", "limit of the measurement", "lower"),
    "bark_dist_eq_db": ("dB, same after removing the mean spectral difference (static EQ)", "comparison", "lower"),
    "mel_dist_db": ("dB, mean abs over 80 mel bands, A-weighted, level matched", "comparison", "lower"),
    "mel_dist_eq_db": ("dB, same after static EQ", "comparison", "lower"),
    "level_match_gain_db": ("dB applied to the recording before the distance", "comparison", ""),
    "combined": ("points 0-100, heuristic", "comparison; read the pieces", "higher"),
}


# ------------------------------------------------------------------ sweep
def _sweep_ref(fs, T, f1, f2):
    t = np.arange(int(T * fs)) / fs
    L = np.log(f2 / f1)
    x = np.sin(2 * np.pi * f1 * T / L * (np.exp(t / T * L) - 1))
    inv = x[::-1] * np.exp(-t / T * L)
    return x, inv, L


def _win(h, c, fs, pre_ms=3.0, post_ms=40.0):
    a, b = c - int(pre_ms * fs / 1000), c + int(post_ms * fs / 1000)
    w = np.ones(b - a)
    r = int(0.001 * fs)
    w[:r] = 0.5 - 0.5 * np.cos(np.pi * np.arange(r) / r)
    m = (b - a) // 2
    w[m:] = 0.5 + 0.5 * np.cos(np.pi * np.arange(b - a - m) / (b - a - m))
    seg = np.zeros(b - a)
    lo, hi = max(a, 0), min(b, len(h))
    seg[lo - a:hi - a] = h[lo:hi]
    return seg * w


def analyze_sweep(seg, fs, meta, pre):
    T, f1, f2, lvl = meta["T"], meta["f1"], meta["f2"], meta["level_db"]
    x, inv, L = _sweep_ref(fs, T, f1, f2)
    nf = 16384
    fr = np.fft.rfftfreq(nf, 1 / fs)
    # calibration: the sweep deconvolved with its own inverse filter is a unity system
    p = signal.fftconvolve(x, inv)
    pc = int(np.argmax(np.abs(p)))
    P = np.abs(np.fft.rfft(_win(p, pc, fs), nf))
    scale = 1 / np.median(P[(fr > 500) & (fr < 5000)])
    P = P * scale
    h = signal.fftconvolve(seg, inv) * scale
    lo = max(len(inv) - 1 + pre - int(0.1 * fs), 0)
    hi = len(inv) - 1 + pre + int(0.3 * fs)
    pk = lo + int(np.argmax(np.abs(h[lo:hi])))
    amp = 10 ** (lvl / 20)
    spec = lambda c: np.abs(np.fft.rfft(_win(h, c, fs), nf)) / amp
    H1 = spec(pk)
    cen = dsp.band_edges_third(50, 18000)
    cen6 = 2.0 ** (np.arange(int(np.floor(6 * np.log2(50 / 1000))), int(np.ceil(6 * np.log2(18000 / 1000))) + 1) / 6) * 1000
    p1 = dsp.octave_smooth_power(fr, H1 ** 2, cen6)
    fr_db = 10 * np.log10(np.maximum(p1, 1e-20))
    mid = (cen6 > 500) & (cen6 < 2000)
    ref = np.nanmean(fr_db[mid])
    rel = fr_db - ref
    # noise power in the same representation, from IR lags well after the response
    noise = np.zeros(len(fr))
    nwin = 0
    for j in range(5):
        c = pk + int((0.14 + 0.045 * j) * fs)
        if c + int(0.04 * fs) < len(h):
            noise += np.abs(np.fft.rfft(_win(h, c, fs), nf)) ** 2 / amp ** 2
            nwin += 1
    noise = noise / max(nwin, 1)
    # harmonics
    thd = np.full(len(cen6), np.nan); floor = np.full(len(cen6), np.nan)
    ok = (cen6 >= 100) & (cen6 * 2 <= 19000)
    ph = np.zeros(len(cen6)); pn = np.zeros(len(cen6)); pm = np.zeros(len(cen6))
    specp = lambda c: np.abs(np.fft.rfft(_win(p * scale, c, fs), nf))
    for k in range(2, 6):
        c = pk - int(round(T * np.log(k) / L * fs))
        valid = cen6 * k <= 19000
        for acc, spectrum in ((ph, spec(c)), (pm, specp(pc - int(round(T * np.log(k) / L * fs))))):
            q = dsp.octave_smooth_power(fr, spectrum ** 2, cen6 * k)
            acc += np.where(valid, np.nan_to_num(q), 0)
        pnk = dsp.octave_smooth_power(fr, noise, cen6 * k)
        pn += np.where(valid, np.nan_to_num(pnk), 0)
    ph_c = np.maximum(ph - pn - pm * p1, 0)     # pm: leakage of the method itself, from a unity system
    thd[ok] = 100 * np.sqrt(ph_c[ok] / p1[ok])
    floor[ok] = 100 * np.sqrt(pn[ok] / p1[ok])
    band = lambda a, b, v: float(np.sqrt(np.nanmean(v[(cen6 >= a) & (cen6 < b)] ** 2))) if np.isfinite(v[(cen6 >= a) & (cen6 < b)]).any() else NAN
    m = lambda a, b: float(np.nanmean(rel[(cen6 >= a) & (cen6 < b)]))
    good = (cen6 >= 100) & (cen6 <= 16000)
    above = np.flatnonzero(rel > -10)
    return dict(freq_hz=cen6, fr_db=rel, fr_abs_db=fr_db, thd_pct=thd, thd_floor_pct_curve=floor,
                bass_gap_db=m(100, 300), hf_rolloff_db=m(8000, 16000),
                fr_flatness_db=float(np.sqrt(np.nanmean(rel[good] ** 2))),
                f_lo_10db=float(cen6[above[0]]) if len(above) else NAN,
                f_hi_10db=float(cen6[above[-1]]) if len(above) else NAN,
                thd_mid_pct=band(200, 2000, thd), thd_high_pct=band(2000, 8000, thd),
                thd_floor_pct=band(200, 2000, floor))


# ------------------------------------------------------------------ multitone
def _band_power(X, nf, w, fs, a, b):
    k0, k1 = int(np.ceil(a * nf / fs)), int(np.floor(b * nf / fs))
    return 2 * np.sum(np.abs(X[k0:k1 + 1]) ** 2) / (nf * np.sum(w ** 2))


def _mt_powers(x, fs, tones, gaps):
    w = signal.windows.blackmanharris(len(x))
    nf = 1 << 17
    X = np.fft.rfft(x * w, nf)
    h = 2 ** (1 / 12)
    pt = np.array([_band_power(X, nf, w, fs, f / 2 ** (1 / 24), f * 2 ** (1 / 24)) for f in tones])
    pg = np.array([_band_power(X, nf, w, fs, g / h, g * h) for g in gaps])
    return pt, pg


def analyze_multitone(seg, fs, meta, pre, noise_psd=None):
    n = int(meta["dur"] * fs)
    x = seg[pre + int(0.25 * fs): pre + n - int(0.15 * fs)]
    tones, gaps = np.array(meta["tones"]), np.array(meta["gaps"])
    pt, pg = _mt_powers(x, fs, tones, gaps)
    imd = 10 * np.log10(np.mean(pg) / np.mean(pt))
    out = dict(imd_db=float(imd), tone_db=10 * np.log10(pt))
    if noise_psd is not None:
        f, psd = noise_psd
        h = 2 ** (1 / 12)
        pn = np.array([np.trapezoid(psd[(f >= g / h) & (f <= g * h)], f[(f >= g / h) & (f <= g * h)]) for g in gaps])
        fl = 10 * np.log10(np.mean(pn) / np.mean(pt))
        out["imd_floor_db"] = float(fl)
        out["imd_corrected_db"] = float(10 * np.log10(max(np.mean(pg) - np.mean(pn), 1e-20) / np.mean(pt)))
    return out


# ------------------------------------------------------------------ silence with arcs on
def _psd(x, fs, nper=8192):
    return signal.welch(x, fs, window="hann", nperseg=min(nper, len(x)), noverlap=min(nper, len(x)) // 2)


def _band(f, psd, a, b, aw=False):
    m = (f >= a) & (f <= b)
    v = psd[m] * (10 ** (dsp.a_weight_db(f[m]) / 10) if aw else 1)
    return float(np.trapezoid(v, f[m]))


def analyze_silence(seg, fs, noise, pre, dur):
    x = seg[pre + int(0.1 * fs): pre + int((dur - 0.1) * fs)]
    f, ps = _psd(x, fs)
    fn, pn = _psd(noise, fs, 8192)
    pn = np.interp(f, fn, pn)
    out = dict(psd=(f, ps), noise_psd=(f, pn))
    for tag, aw in (("dbfs", False), ("dba", True)):
        s, r = _band(f, ps, 20, HI, aw), _band(f, pn, 20, HI, aw)
        lim = s < 1.26 * r
        v = s if lim else s - r
        out["hiss_" + tag] = float(dsp.power_db(v))
        out["hiss_floor_limited"] = bool(lim) or out.get("hiss_floor_limited", False)
        out["_p_" + tag] = v
    top = min(fs / 2 * 0.995, 24000.0)
    hs, hr = _band(f, ps, HI, top), _band(f, pn, HI, top)
    out["hf_band_dbfs"] = float(dsp.power_db(max(hs - hr, 1e-16)))
    m = (f >= HI) & (f <= top)
    fc = float(f[m][np.argmax(ps[m])])
    xx = x - np.mean(x)
    # refine on a finer grid
    nf = 1 << 18
    X = np.abs(np.fft.rfft(xx * signal.windows.blackmanharris(len(xx)), nf))
    ff = np.fft.rfftfreq(nf, 1 / fs)
    mm = (ff >= fc - 100) & (ff <= fc + 100)
    fc = float(ff[mm][np.argmax(X[mm])])
    out["carrier_hz"] = fc
    out["carrier_dbfs"] = float(dsp.power_db(dsp.tone_power(xx, fs, fc, nfft=nf)))
    w = max(3, int(600 / (f[1] - f[0])) | 1)
    med = ndimage.median_filter(ps, size=w, mode="nearest")
    mw = (f >= 200) & (f <= HI)
    prom = 10 * np.log10(ps[mw] / np.maximum(med[mw], 1e-30))
    i = int(np.argmax(prom))
    out["whine_prom_db"], out["whine_hz"] = float(prom[i]), float(f[mw][i])
    return out


# ------------------------------------------------------------------ stepped level
def analyze_steps(seg, fs, meta, pre):
    f0, lv, sd = meta["f"], np.array(meta["levels_db"], float), meta["step_dur"]
    n = int(sd * fs)
    out_db, thd, pn_all = [], [], []
    for k in range(len(lv)):
        x = seg[pre + k * n + int(0.2 * n): pre + (k + 1) * n - int(0.15 * n)]
        x = x - np.mean(x)
        nf = 1 << 16
        p1 = dsp.tone_power(x, fs, f0, nfft=nf)
        pn = np.mean([dsp.tone_power(x, fs, f0 + d, nfft=nf) for d in (-211.0, -137.0, 137.0, 211.0)])
        hs = sum(max(dsp.tone_power(x, fs, f0 * h, nfft=nf) - pn, 0) for h in range(2, 6) if f0 * h < 0.45 * fs)
        out_db.append(10 * np.log10(max(p1 - pn, 1e-20)))
        thd.append(100 * np.sqrt(hs / max(p1 - pn, 1e-20)) if p1 > 10 * pn else NAN)
        pn_all.append(p1 / pn)
    out_db = np.array(out_db)
    gain = out_db - (lv - 3.0103)                  # tone rms re full scale in vs out
    valid = np.array(pn_all) > 20                  # 13 dB over the noise
    if valid.sum() >= 2:
        g0 = float(np.mean(gain[np.flatnonzero(valid)[:2]]))
    else:
        g0 = NAN
    comp = g0 - gain
    comp[~valid] = NAN
    over = np.flatnonzero(comp >= 1.0)
    return dict(in_dbfs=lv, out_dbfs=out_db, gain_db=gain, compression_db=comp, thd_step_pct=np.array(thd),
                gain_small_db=g0, compression_top_db=float(comp[valid][-1]) if valid.any() else NAN,
                p1db_in_dbfs=float(lv[over[0]]) if len(over) else NAN)


# ------------------------------------------------------------------ perceptual distance
BARK_EDGES = np.array([20, 100, 200, 300, 400, 510, 630, 770, 920, 1080, 1270, 1480, 1720, 2000, 2320,
                       2700, 3150, 3700, 4400, 5300, 6400, 7700, 9500, 12000, 15500], float)


def _mel(f): return 2595 * np.log10(1 + f / 700)
def _imel(m): return 700 * (10 ** (m / 2595) - 1)


def _mel_matrix(fs, nfft, n=80, fmin=50.0, fmax=16000.0):
    pts = _imel(np.linspace(_mel(fmin), _mel(fmax), n + 2))
    fr = np.fft.rfftfreq(nfft, 1 / fs)
    M = np.zeros((n, len(fr)))
    for i in range(n):
        a, b, c = pts[i:i + 3]
        M[i] = np.clip(np.minimum((fr - a) / (b - a), (c - fr) / (c - b)), 0, None)
    return M, pts[1:-1]


def _bark_matrix(fs, nfft):
    fr = np.fft.rfftfreq(nfft, 1 / fs)
    M = np.zeros((len(BARK_EDGES) - 1, len(fr)))
    for i in range(len(BARK_EDGES) - 1):
        M[i] = (fr >= BARK_EDGES[i]) & (fr < BARK_EDGES[i + 1])
    return M, np.sqrt(BARK_EDGES[:-1] * BARK_EDGES[1:])


def _banded(x, fs, M, centres, nfft=2048, hop=512):
    f, t, Z = signal.stft(x, fs, window="hann", nperseg=nfft, noverlap=nfft - hop, boundary=None, padded=False)
    P = np.abs(Z) ** 2
    B = (M @ P).T                                  # frames x bands
    B = B * 10 ** (dsp.a_weight_db(centres) / 10)  # A-weighting as the loudness compensation
    return 10 * np.log10(np.maximum(B, 1e-18))


def perceptual(ref, rec, fs):
    """Level-matched, A-weighted band distance between original and recording. Returns dict.
    ref, rec: same sample grid, fs."""
    n = min(len(ref), len(rec))
    ref, rec = ref[:n], rec[:n]
    ks = dsp.k_weight_sos(fs)
    g = np.sqrt(np.mean(signal.sosfilt(ks, ref) ** 2) / max(np.mean(signal.sosfilt(ks, rec) ** 2), 1e-20))
    rec = rec * g
    out = dict(level_match_gain_db=float(20 * np.log10(g)))
    for tag, mk in (("bark", _bark_matrix), ("mel", _mel_matrix)):
        M, c = mk(fs, 2048)
        Lr, Lc = _banded(ref, fs, M, c), _banded(rec, fs, M, c)
        tot = 10 * np.log10(np.sum(10 ** (Lr / 10), axis=1))
        act = tot > tot.max() - 40
        floor = 10 * np.log10(np.mean(10 ** (tot[act] / 10))) - 70
        Lr, Lc = np.maximum(Lr, floor)[act], np.maximum(Lc, floor)[act]
        d = Lr - Lc
        de = d - d.mean(axis=0, keepdims=True)
        agg = (lambda a: float(np.mean(np.sqrt(np.mean(a ** 2, axis=1))))) if tag == "bark" else (lambda a: float(np.mean(np.abs(a))))
        out[f"{tag}_dist_db"], out[f"{tag}_dist_eq_db"] = agg(d), agg(de)
    return out


# ------------------------------------------------------------------ program
def _bandlimit(x, fs, a, b):
    X = np.fft.rfft(x)
    f = np.fft.rfftfreq(len(x), 1 / fs)
    X[(f < a) | (f > b)] = 0
    return np.fft.irfft(X, len(x))


def analyze_program(rec, ref, fs, noise, sil):
    """rec: recording of the clip on the stream grid. ref: original at fs. sil: silence analysis for
    the same settings or None."""
    n = min(len(rec), len(ref))
    rec, ref = rec[:n], ref[:n]
    o = dict(lufs_in=dsp.lufs(ref, fs), lufs_rec=dsp.lufs(rec, fs), dba_in=dsp.dba(ref, fs), dba_rec=dsp.dba(rec, fs))
    o["loudness_gain_lu"] = o["lufs_rec"] - o["lufs_in"]
    o.update(perceptual(ref, rec, fs))
    # floor: the distance a perfect lighter would still show here, because the room noise is in the recording
    ks = dsp.k_weight_sos(fs)
    g = np.sqrt(np.mean(signal.sosfilt(ks, rec) ** 2) / max(np.mean(signal.sosfilt(ks, ref) ** 2), 1e-20))
    if len(noise) > fs:
        fl = perceptual(ref, ref * g + np.resize(noise, len(ref)), fs)
        o["bark_dist_floor_db"], o["mel_dist_floor_db"] = fl["bark_dist_db"], fl["mel_dist_db"]
    band = _bandlimit(rec, fs, 20, HI)
    lev = dsp.rms_db(band)
    leva = dsp.rms_db(dsp.a_weighted(band, fs))
    top = min(fs / 2 * 0.995, 24000.0)
    hf = np.mean(_bandlimit(rec, fs, HI, top) ** 2)
    hfn = np.mean(_bandlimit(noise, fs, HI, top) ** 2) if len(noise) > fs else 0
    o["hf_rel_music_db"] = float(10 * np.log10(max(hf - hfn, 1e-16) / np.mean(band ** 2)))
    if sil is not None:
        o["snr_hiss_db"] = float(lev - sil["hiss_dbfs"])
        o["snr_hiss_dba"] = float(leva - sil["hiss_dba"])
        o["carrier_rel_music_db"] = float(sil["carrier_dbfs"] - lev)
    o["combined"] = combined(o)
    return o


COMBINED_WEIGHTS = dict(bark=3.0, snr=0.3, snr_target_db=50.0, carrier=0.3, carrier_limit_db=-50.0)


def combined(o):
    """Heuristic 0-100 score for ranking only: 100 - 3*bark - 0.3*(50 - SNR)+ - 0.3*(carrier - (-50))+.
    Not psychoacoustically validated. Always read the pieces beside it."""
    w = COMBINED_WEIGHTS
    s = 100 - w["bark"] * o["bark_dist_db"]
    if "snr_hiss_db" in o:
        s -= w["snr"] * max(0, w["snr_target_db"] - o["snr_hiss_db"])
    if "carrier_rel_music_db" in o:
        s -= w["carrier"] * max(0, o["carrier_rel_music_db"] - w["carrier_limit_db"])
    return float(np.clip(s, 0, 100))
