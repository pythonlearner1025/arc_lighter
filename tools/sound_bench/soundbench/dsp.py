"""Small DSP helpers: resampling, time warp, chirp, weighting filters, loudness, bands."""
from math import gcd
import numpy as np
from scipy import signal
from scipy.ndimage import map_coordinates


def to_rate(x, fs_in, fs_out):
    x = np.asarray(x, float)
    if fs_in == fs_out:
        return x.copy()
    g = gcd(int(fs_in), int(fs_out))
    return signal.resample_poly(x, int(fs_out) // g, int(fs_in) // g)


def warp(x, t_query_samples):
    """Sample x at fractional positions (in samples). 4x oversample + cubic, error below -80 dB."""
    up = signal.resample_poly(np.asarray(x, float), 4, 1)
    return map_coordinates(up, [np.asarray(t_query_samples) * 4.0], order=3, mode="nearest")


def power_db(p, floor=1e-14):
    return 10 * np.log10(np.maximum(p, floor))


def rms_db(x):
    x = np.asarray(x, float)
    return power_db(np.mean(x ** 2)) if len(x) else -140.0


def chirp(fs, dur=0.2, f0=800.0, f1=12000.0, fade=0.01):
    t = np.arange(int(round(dur * fs))) / fs
    k = (f1 / f0) ** (1 / dur)
    ph = 2 * np.pi * f0 * (k ** t - 1) / np.log(k)
    y = np.sin(ph)
    n = int(fade * fs)
    w = np.ones(len(y))
    w[:n] = 0.5 - 0.5 * np.cos(np.pi * np.arange(n) / n)
    w[-n:] = w[:n][::-1]
    return y * w


def parabolic(y, i):
    if i <= 0 or i >= len(y) - 1:
        return float(i)
    a, b, c = y[i - 1], y[i], y[i + 1]
    d = a - 2 * b + c
    return float(i) if d == 0 else i + 0.5 * (a - c) / d


def matched(rec, tmpl):
    """Envelope of the cross-correlation of rec with tmpl. Index k = lag where tmpl starts at rec[k]."""
    c = signal.fftconvolve(rec, tmpl[::-1], mode="valid")
    env = np.abs(signal.hilbert(c))
    return c, env


def sos_filt(sos, x):
    return signal.sosfilt(sos, np.asarray(x, float))


def a_weight_db(f):
    """Analog IEC 61672 A-weighting, dB."""
    f = np.asarray(f, float)
    f2 = f ** 2
    ra = (12194.217 ** 2 * f2 ** 2) / ((f2 + 20.598997 ** 2) * np.sqrt((f2 + 107.65265 ** 2) * (f2 + 737.86223 ** 2)) * (f2 + 12194.217 ** 2))
    return 20 * np.log10(np.maximum(ra, 1e-12)) + 2.0


def a_weighted(x, fs):
    """A-weight a signal in the frequency domain (exact analog curve, no bilinear error)."""
    x = np.asarray(x, float)
    X = np.fft.rfft(x)
    f = np.fft.rfftfreq(len(x), 1 / fs)
    return np.fft.irfft(X * 10 ** (a_weight_db(f) / 20), len(x))


def k_weight_sos(fs):
    """ITU-R BS.1770-4 K-weighting (two biquads) for any fs."""
    def shelf():
        f0, G, Q = 1681.974450955533, 3.999843853973347, 0.7071752369554196
        K = np.tan(np.pi * f0 / fs); Vh = 10 ** (G / 20); Vb = Vh ** 0.4996667741545416
        a0 = 1 + K / Q + K * K
        return [(Vh + Vb * K / Q + K * K) / a0, 2 * (K * K - Vh) / a0, (Vh - Vb * K / Q + K * K) / a0,
                1, 2 * (K * K - 1) / a0, (1 - K / Q + K * K) / a0]
    def hp():
        f0, Q = 38.13547087602444, 0.5003270373238773
        K = np.tan(np.pi * f0 / fs); a0 = 1 + K / Q + K * K
        return [1, -2, 1, 1, 2 * (K * K - 1) / a0, (1 - K / Q + K * K) / a0]
    return np.array([shelf(), hp()])


def lufs(x, fs):
    """Integrated loudness, BS.1770-4 / EBU R128 gating, mono signal. LUFS re digital full scale."""
    y = sos_filt(k_weight_sos(fs), x)
    blk, hop = int(0.4 * fs), int(0.1 * fs)
    if len(y) < blk:
        return -120.0
    z = np.array([np.mean(y[i:i + blk] ** 2) for i in range(0, len(y) - blk + 1, hop)])
    l = -0.691 + 10 * np.log10(np.maximum(z, 1e-20))
    g = z[l > -70]
    if len(g) == 0:
        return -120.0
    rel = -0.691 + 10 * np.log10(g.mean()) - 10
    g = z[l > rel]
    return float(-0.691 + 10 * np.log10(g.mean())) if len(g) else -120.0


def dba(x, fs):
    """A-weighted RMS level, dB re digital full scale of the signal (sine of amplitude 1 = -3.01 dB)."""
    return float(rms_db(a_weighted(x, fs)))


def band_edges_third(fmin, fmax):
    n0 = int(np.floor(3 * np.log2(fmin / 1000.0)))
    n1 = int(np.ceil(3 * np.log2(fmax / 1000.0)))
    c = 1000.0 * 2.0 ** (np.arange(n0, n1 + 1) / 3)
    return c


def octave_smooth_power(f, p, centers, frac=6):
    """Average power p(f) in bands of 1/frac octave around centers."""
    out = np.full(len(centers), np.nan)
    h = 2.0 ** (1 / (2 * frac))
    for i, c in enumerate(centers):
        m = (f >= c / h) & (f < c * h)
        if m.any():
            out[i] = p[m].mean()
    return out


def tone_power(x, fs, f, nfft=None, half_bins=4.5):
    """Mean-square power of a tone near f. Blackman-Harris window, sum over the main lobe.
    Exact for a tone of amplitude A: returns A**2/2."""
    N = len(x)
    n = N if nfft is None else nfft
    w = signal.windows.blackmanharris(N)
    X = np.fft.rfft(x * w, n)
    k = int(round(f * n / fs))
    h = int(np.ceil(half_bins * n / N))
    kk = slice(max(k - h, 0), k + h + 1)
    return float(2 * np.sum(np.abs(X[kk]) ** 2) / (n * np.sum(w ** 2)))
