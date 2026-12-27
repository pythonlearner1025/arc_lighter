"""Coherent-level score.  Level = the part of the recording that follows the reference through the best linear filter
(per band); everything else (mirrors, images, distortion, hiss) is error, weighted by how audible it is next to the music
in its own band.  It needs only (reference, recording); the filter absorbs gain and mild EQ.

score(ref, rec, fs_ref, fs_rec, ref_kind) -> dict(L_db, E_db, sndr_db, eq_part...)
  L  = A-weighted power of the coherent part                 (loudness of what follows the source)
  E  = A-weighted power of the error that is NOT masked      (masked = below MASK_DB of the coherent music in the band,
                                                              with spread to the neighbour bands)
  sndr = L - E.     'eq dB' between two chains = dL + dsndr  (louder at equal cleanliness)
Weights: A-weighting in power (mirrors above 10 kHz count much less than mirrors at 2-6 kHz).
Window: the filter is fitted per block of BLOCK_S seconds (the arc gain and the drive change slowly); BLOCK_S=None = whole clip.
"""
import numpy as np
import scipy.signal as sg

NPERSEG = 2048
EDGES = np.geomspace(140.0, 20000.0, 22)          # about 1/3 octave
CEN = np.sqrt(EDGES[:-1] * EDGES[1:])
MASK_DB = -15.0
SPREAD_DB = -8.0
BLOCK_S = 1.0


def a_pow(f):
    f2 = np.asarray(f, float) ** 2
    ra = 12194.0 ** 2 * f2 ** 2 / ((f2 + 20.6 ** 2) * np.sqrt((f2 + 107.7 ** 2) * (f2 + 737.9 ** 2)) * (f2 + 12194.0 ** 2))
    return ra ** 2


W_A = a_pow(CEN) / a_pow(1000.0)


def align(ref, rec, fs, max_lag_s=0.25):
    """delay (samples) of rec behind ref from the 150-4000 Hz cross-correlation; both at fs"""
    b = sg.butter(2, [150 / (fs / 2), 4000 / (fs / 2)], "band", output="sos")
    a, c = sg.sosfilt(b, ref), sg.sosfilt(b, rec)
    n = min(len(a), len(c))
    cc = sg.fftconvolve(c[:n], a[:n][::-1], mode="full")
    mid = n - 1
    m = int(max_lag_s * fs)
    seg = cc[mid - m: mid + m + 1]
    return int(np.argmax(np.abs(seg))) - m


def _stft(x):
    f, t, Z = sg.stft(x, 1.0, window="hann", nperseg=NPERSEG, noverlap=NPERSEG // 2, boundary=None, padded=False)
    return Z


def score(ref, rec, fs_rec=44100.0, fs_ref=44100.0, block_s=BLOCK_S, mask_db=MASK_DB, lag=None):
    ref = np.asarray(ref, float)
    rec = np.asarray(rec, float)
    fs = 44100.0
    if fs_rec != fs:
        g = np.gcd(int(fs_rec), int(fs))
        rec = sg.resample_poly(rec, int(fs) // g, int(fs_rec) // g)
    if fs_ref != fs:
        g = np.gcd(int(fs_ref), int(fs))
        ref = sg.resample_poly(ref, int(fs) // g, int(fs_ref) // g)
    if lag is None:
        lag = align(ref, rec, fs)
    rec = rec[lag:] if lag >= 0 else np.concatenate([np.zeros(-lag), rec])
    n = min(len(ref), len(rec))
    X, Y = _stft(ref[:n]), _stft(rec[:n])
    fb = np.fft.rfftfreq(NPERSEG, 1 / fs)
    nfr = X.shape[1]
    hop = NPERSEG // 2
    K = nfr if not block_s else max(8, int(block_s * fs / hop))
    S = np.zeros((nfr // K + (nfr % K > 0), len(CEN)))
    E = np.zeros_like(S)
    for j, s0 in enumerate(range(0, nfr, K)):
        xs, ys = X[:, s0:s0 + K], Y[:, s0:s0 + K]
        for b in range(len(CEN)):
            k = (fb >= EDGES[b]) & (fb < EDGES[b + 1])
            if not k.any():
                continue
            x, y = xs[k].ravel(), ys[k].ravel()
            sxx = np.sum(np.abs(x) ** 2) + 1e-30
            H = np.sum(np.conj(x) * y) / sxx
            # bias of a fitted filter: each of the 2 real dof removes 1/(number of values) of the error
            sig = np.abs(H) ** 2 * sxx
            err = np.sum(np.abs(y - H * x) ** 2) * (1 + 2.0 / max(len(x), 2))
            S[j, b], E[j, b] = sig, err
    s, e = S.sum(0), E.sum(0)
    # masking: error below MASK_DB of the music in the band (and a spread to the neighbours) is not heard
    thr = 10 ** (mask_db / 10) * s
    sp = 10 ** (SPREAD_DB / 10)
    thr = np.maximum(thr, np.maximum(np.r_[0, thr[:-1]], np.r_[thr[1:], 0]) * sp)
    ew = np.maximum(e - thr, 0.0)
    L = float(np.sum(W_A * s))
    Ea = float(np.sum(W_A * ew)) + 1e-30
    # sound seen as a whole: absolute scale of the recording is kept (dB re the unit of the recording)
    return dict(L_db=10 * np.log10(L + 1e-30), E_db=10 * np.log10(Ea), sndr_db=10 * np.log10(L / Ea + 1e-30),
                err_total_db=10 * np.log10(float(np.sum(W_A * e)) + 1e-30), band_s=s, band_e=e, lag=lag,
                coh=float(np.sum(s) / (np.sum(s) + np.sum(e))))


def eq_db(a, b):
    """louder at equal cleanliness: dL + dSNDR, as in the older eq dB"""
    return (a["L_db"] - b["L_db"]) + (a["sndr_db"] - b["sndr_db"])
