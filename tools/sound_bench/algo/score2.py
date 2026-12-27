"""Coherent score, second version.  What follows the source is level; the rest is error.
Changes against coherent.py: the fixed response is fitted per frequency bin over the whole clip (a delay or a tilt inside a band is no
error), then a slow complex gain per band and 0.2 s takes up levelling and phase rotation.  Error is split: below 10 kHz (in the music),
10-20 kHz without the 15.6 kHz line (images), and the line itself.  All A-weighted.  python score2.py = checks with known answers"""
import numpy as np
import scipy.signal as sg
import coherent as co

N, H = 1024, 512
FS = 44100.0
f = np.fft.rfftfreq(N, 1 / FS)
WA = co.a_pow(np.maximum(f, 1)) / co.a_pow(1000.0)
EDG = np.geomspace(178, 17800, 21)
BI = [np.flatnonzero((f >= a) & (f < b)) for a, b in zip(EDG[:-1], EDG[1:])]
CEN = np.sqrt(EDG[:-1] * EDG[1:])


def st(x):
    return sg.stft(x, 1.0, window='hann', nperseg=N, noverlap=N - H, boundary=None, padded=False)[2]


def score(ref, rec, fs_rec, block=0.2, lag=None):
    if fs_rec != FS:
        g = np.gcd(int(fs_rec), int(FS))
        rec = sg.resample_poly(rec, int(FS) // g, int(fs_rec) // g)
    if lag is None:
        lag = co.align(ref, rec, FS)
    rec = rec[lag:] if lag >= 0 else np.r_[np.zeros(-lag), rec]
    n = min(len(ref), len(rec))
    X, Y = st(np.asarray(ref[:n], float)), st(rec[:n])
    Sxx = np.sum(abs(X) ** 2, 1)
    Hf = np.sum(np.conj(X) * Y, 1) / (Sxx + 1e-6 * Sxx.max())
    P = Hf[:, None] * X
    K = max(4, int(block * FS / H))
    s, e = np.zeros(len(f)), np.zeros(len(f))
    for j in range(0, X.shape[1], K):
        for b in BI:
            p, y = P[np.ix_(b, range(j, min(j + K, X.shape[1])))], Y[np.ix_(b, range(j, min(j + K, X.shape[1])))]
            g = np.sum(np.conj(p) * y) / (np.sum(abs(p) ** 2) + 1e-30)
            s[b] += np.sum(abs(g * p) ** 2, 1)
            e[b] += np.sum(abs(y - g * p) ** 2, 1)
    s, e = s * WA, e * WA
    line = abs(f - 15625) < 130
    m = f < 10000
    db = lambda v: 10 * np.log10(v + 1e-30)
    # error is counted where it is heard: above 15 dB under the music of its own band
    ew = sum(max(e[b].sum() - 10 ** -1.5 * s[b].sum(), 0) for b, c in zip(BI, CEN) if c < 10000)
    L = db(s[m].sum())
    return dict(level=L, clean=L - db(e[m].sum()), clean_heard=L - db(ew), image=db(e[(f >= 10000) & (f < 20000) & ~line].sum()) - L, line=db(e[line].sum()) - L,
                bs=np.array([db(s[b].sum()) for b in BI]), be=np.array([db(e[b].sum()) for b in BI]), lag=lag)


if __name__ == '__main__':
    import session2b_music as S2
    x = S2.excerpt('real_band', 2.4)
    r = np.random.default_rng(1)
    y0 = sg.lfilter(*sg.butter(1, 700 / 22050, 'high'), x)
    p = np.sqrt(np.mean(y0 ** 2))
    show = lambda n, y: print('%-42s level %.1f clean %.1f heard %.1f image %.1f' % ((n,) + tuple(score(x, np.r_[np.zeros(100), y], 44100.)[k] for k in ('level', 'clean', 'clean_heard', 'image'))))
    show('filtered copy (want: very clean)', y0)
    show('same + 6 dB (level +6, same clean)', 2 * y0)
    show('+ noise at -20 dB (want about 20 or less)', y0 + .1 * p * r.standard_normal(len(x)))
    show('+ noise at -10 dB (10 dB lower)', y0 + .316 * p * r.standard_normal(len(x)))
    show('slow gain change +-6 dB, 1 Hz', y0 * 2 ** np.sin(2 * np.pi * np.arange(len(x)) / 44100))
    show('hard clip at 1 sigma', np.clip(y0, -p, p))
