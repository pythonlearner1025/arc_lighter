"""Arc model from the 2b music recordings: one fixed curve width -> pulse strength, one shared response, and the MEASURED noise of the room and of the arcs.
The model before it had no noise, so it promised clean values that no recording can show.
python noisy.py DIR = fit on session2b in DIR, print the gain of every recording against the fixed curve (also with one variant left out), save noisy.npz"""
import json
import os
import sys

import numpy as np
import scipy.signal as sg
import soundfile as sf
from numba import njit

import modelbridge
import algo
import arcsim as A
import score2

F0 = 44100.0
NPZ = os.path.join(os.path.dirname(os.path.abspath(__file__)), "noisy.npz")
KN = np.array([.10, .14, .18, .21, .24, .28, .32, .36, .40, .45])        # knots of the curve, width
f, WA, st = score2.f, score2.WA, score2.st
FIT = np.flatnonzero((f > 300) & (f < 9000))
WIDE = np.flatnonzero((f > 150) & (f < 14000))
RHO, OFFB, UP = 0.586, 0.5e-6, 8


@njit(cache=True)
def _tr(W, d, offb, rho, n, fsu):
    x = np.zeros(n)
    for j in range(2):
        for k in range(d.shape[1]):
            t = ((k + 0.5 * j + rho * d[j, k]) / 15625.0 + j * offb) * fsu
            i = int(t)
            if i + 1 < n:
                x[i] += W[j, k] * (1 - (t - i))
                x[i + 1] += W[j, k] * (t - i)
    return x


def train(W, d):
    n = int(d.shape[1] / 15625 * F0)
    return sg.resample_poly(_tr(W, d, OFFB, RHO, n * UP, F0 * UP), 1, UP)[:n] * UP


def shift(y, d):
    return np.fft.irfft(np.fft.rfft(y) * np.exp(2j * np.pi * np.fft.rfftfreq(len(y)) * d), len(y))


def finelag(a, b):
    """delay of b against a, samples, 300-5000 Hz, steps of 1/16"""
    h = sg.butter(4, [300, 5000], "band", fs=F0, output="sos")
    a, b = sg.sosfiltfilt(h, a), sg.sosfiltfilt(h, b)
    n = min(len(a), len(b))
    X = np.fft.irfft(np.conj(np.fft.rfft(a[:n], 2 * n)) * np.fft.rfft(b[:n], 2 * n), 32 * n)
    m = 60 * 16
    return (np.argmax(np.r_[X[-m:], X[:m + 1]]) - m) / 16


class Session:
    """recordings of session 2b or 2c: source, recording at 44.1 kHz, widths that the firmware made, room noise"""

    def __init__(self, out, SET):
        man = json.load(open(os.path.join(out, "manifest.json")))
        self.z = np.load(os.path.join(out, "stimuli.npz"))
        self.R = {r["name"]: r for r in json.load(open(os.path.join(out, "analysis.json")))["rows"]}
        self.rd, self.SET, self.out, self._leg = man["runs"][0]["run_dir"], SET, out, {}
        q = []
        for b in range(len(man["runs"][0]["order"])):
            mic, fs = sf.read(os.path.join(self.rd, "raw_burst%02d_mic.wav" % b))
            q += [np.mean(abs(st(self.r44(mic[i:i + int(1.2 * fs)], fs))) ** 2, 1) for i in (int(.3 * fs), len(mic) - int(1.2 * fs))]
        self.room = np.median(q, 0)

    @staticmethod
    def r44(y, fs):
        g = np.gcd(int(fs), 44100)
        return sg.resample_poly(y, 44100 // g, int(fs) // g)

    def rec(self, n):
        y, fs = sf.read(os.path.join(self.out, "recs", n + ".wav"))
        return self.r44(y, fs)

    def ref(self, n):
        return self.z["ref__" + self.R[n]["clip"]] * 1.0

    def widths(self, n):
        s, l = self.SET[self.R[n]["var"]], self.z[n]
        if not s.raw:                                                    # today's gain control carries its state over: run it on the whole burst
            b = self.R[n]["burst"]
            if b not in self._leg:
                x, fs = sf.read(os.path.join(self.rd, "raw_burst%02d_sent.wav" % b))
                assert fs == 44100
                self._leg[b] = (x[:, 0], np.clip(algo.legacy(x[:, 0]), -1, 1))
            x, y = self._leg[b]
            i = int(np.argmax(sg.fftconvolve(x, l[::-1], "valid")))
            l = y[i:i + len(l)]
        return A.from_settings(l, s, frac=True)


def hats(d):
    return [train(np.interp(d, KN, np.eye(len(KN))[i]), d) for i in range(len(KN))]


def dataset(S):
    D = {}
    for n in S.R:
        d = S.widths(n)
        B, y = np.array(hats(d)), S.rec(n)
        m = min(len(y), B.shape[1])
        if n == "real_band__c_new__r0":
            m = min(m, int(1.7 * F0))                                    # a loud event below 3 kHz in the last 0.6 s, not from the arcs
        t = train(1 + 11 * (d - .3) + 9.5 * (d - .3) ** 2, d)
        D[n] = (np.array([st(b[:m] - b[:m].mean()) for b in B]), st(shift(y[:m], finelag(t[:m], y[:m]))))
    T, w2 = np.arange(-8, 8.01, 1 / 16), 2j * np.pi * f / F0
    for _ in range(4):                                                   # common curve and response first, then the delay of each recording
        c, H = fit(D, S.room, list(D))
        for n, (B, Y) in D.items():
            C = np.sum(Y[FIT] * np.conj(H[:, None] * np.tensordot(c, B[:, FIT], 1)), 1) * WA[FIT]
            D[n] = (B, Y * np.exp(w2 * T[np.argmax([np.sum((C * np.exp(w2[FIT] * t)).real) for t in T])])[:, None])
    return D


def fit(D, room, names, it=25, ridge=1e-3):
    nb, w = len(KN), 1 / room[FIT]
    c = np.maximum(1 + 11 * (KN - .3) + 9.5 * (KN - .3) ** 2, 0)
    for _ in range(it):
        N = Q = 0
        for n in names:
            B, Y = D[n]
            X = np.tensordot(c, B[:, FIT], 1)
            N, Q = N + np.sum(np.conj(X) * Y[FIT], 1), Q + np.sum(abs(X) ** 2, 1)
        H = N / Q
        M, V = np.zeros((nb, nb)), np.zeros(nb)
        for n in names:
            B, Y = D[n]
            Z = (B[:, FIT] * (H * np.sqrt(w))[None, :, None]).reshape(nb, -1)
            M += (Z @ Z.conj().T).real
            V += (Z.conj() @ (Y[FIT] * np.sqrt(w)[:, None]).ravel()).real
        c = np.linalg.solve(M + ridge * np.diag(np.diag(M)) + 1e-9 * np.trace(M) * np.eye(nb), V)
        c = c / (np.interp(.32, KN, c) - np.interp(.24, KN, c)) * .9
    return c, H


def gains(D, room, c, H):
    """per recording: real gain against the model in dB, explained share after the room noise is taken off"""
    out, w = {}, WA[FIT][:, None]
    for n, (B, Y) in D.items():
        P, y = H[:, None] * np.tensordot(c, B[:, FIT], 1), Y[FIT]
        r = y.shape[1] * np.sum(WA[FIT] * room[FIT])
        out[n] = (20 * np.log10(np.sum(w * (np.conj(P) * y).real) / np.sum(w * abs(P) ** 2)), 1 - (np.sum(w * abs(y - P) ** 2) - r) / (np.sum(w * abs(y) ** 2) - r))
    return out


def follow(ref, Y):
    """part of the spectrum Y that follows the source: fixed response per bin, slow gain per band and 0.2 s"""
    X = st(ref)[:, :Y.shape[1]]
    S = np.sum(abs(X) ** 2, 1)
    P = (np.sum(np.conj(X) * Y, 1) / (S + 1e-6 * S.max()))[:, None] * X
    Q, K = np.zeros_like(P), max(4, int(.2 * F0 / score2.H))
    for j in range(0, X.shape[1], K):
        for b in score2.BI:
            ix = np.ix_(b, range(j, min(j + K, X.shape[1])))
            Q[ix] = P[ix] * np.sum(np.conj(P[ix]) * Y[ix]) / (np.sum(abs(P[ix]) ** 2) + 1e-30)
    return Q


# ------------------------------------------------------------------ use of the saved model
_M = {}


def load():
    if not _M:
        _M.update({k: v for k, v in np.load(NPZ).items()})
    return _M


def sound(d):
    """widths [2, n] -> sound at 44.1 kHz at the microphone, no noise"""
    m = load()
    x = train(np.interp(d, KN, m["c"]), d)
    return sg.fftconvolve(x - x.mean(), m["h"], "same")


def noise(psd, n, rng):
    e = rng.standard_normal(n + 4096)
    y = np.fft.irfft(np.fft.rfft(e) * np.sqrt(np.interp(np.fft.rfftfreq(len(e), 1 / F0), f, psd)), len(e))[2048:2048 + n]
    return y * np.sqrt(np.sum(psd) / np.sum(np.mean(abs(st(y)) ** 2, 1)))


def promise(left, ref, settings):
    """dB(A) 200-10000 Hz: level that follows the source, distortion, clean in the 2b room, clean in a silent room (arc noise only), power of the drive"""
    m, d = load(), A.from_settings(left, settings, frac=True)
    y = sound(d)
    y = np.pad(y, (0, max(0, len(ref) - len(y))))[:len(ref)]
    Y = st(shift(y, finelag(ref, y)))
    Q, k = follow(ref, Y), (f >= 200) & (f < 10000)
    w, nt = WA[k, None], Y.shape[1]
    s, e = np.sum(w * abs(Q[k]) ** 2) / nt, np.sum(w * abs((Y - Q)[k]) ** 2) / nt
    r, a = np.sum(WA[k] * m["room"][k]), np.sum(WA[k] * np.maximum(m["arc"][k] - m["room"][k], 0))
    db = lambda x: float(10 * np.log10(x))
    return dict(level=db(s), dist=db(e), clean=db(s / (e + r + a)), clean_silent=db(s / (e + a)), power=float(np.mean(d ** 2)))


def main(out):
    import session2b_music as S2
    S = Session(out, S2.SET)
    D = dataset(S)
    show = lambda t, miss=None: [print("   %-8s" % v, " ".join("%+.1f/%.2f%s" % (t[n] + ("*" if v == miss else "",)) for n in sorted(S.R) if S.R[n]["var"] == v)) for v in S2.VAR]
    print("real gain against the fixed curve, dB / explained share.  * = not in the fit")
    for miss in [None] + S2.VAR:
        print("  fit on all" if miss is None else "  fit without " + miss)
        show(gains(D, S.room, *fit(D, S.room, [n for n in D if S.R[n]["var"] != miss])), miss)
    nm = [n for n in D if S.R[n]["var"] in ("b_half", "d_equal")]        # these two match one curve at base 28 % with half-period sampling
    c, H = fit(D, S.room, nm)
    N = Q = 0
    for n in nm:
        B, Y = D[n]
        X = np.tensordot(c, B[:, WIDE], 1)
        N, Q = N + np.sum(np.conj(X) * Y[WIDE], 1), Q + np.sum(abs(X) ** 2, 1)
    Hw = np.zeros(len(f), complex)
    Hw[WIDE] = N / Q
    Hw = np.convolve(Hw, np.hanning(7)[1:-1] / np.hanning(7).sum(), "same")
    h = np.fft.fftshift(np.fft.irfft(Hw, score2.N))
    arc = []
    for cl in ("real_band", "real_voice"):                               # what differs between two recordings of the same signal
        a, b = [S.rec("%s__b_half__r%d" % (cl, i)) for i in (0, 1)]
        m = min(len(a), len(b))
        arc.append(np.mean(abs(st(a[:m]) - st(shift(b[:m], finelag(a[:m], b[:m])))) ** 2, 1) / 2)
    np.savez(NPZ, c=c, h=h * np.hanning(len(h)), room=S.room, arc=np.mean(arc, 0))
    k = (f >= 200) & (f < 10000)
    print("curve:", " ".join("%.0f%%:%.2f" % (100 * a, b - np.interp(.28, KN, c)) for a, b in zip(KN, c)), "| room %.1f dB(A), room + random arc noise %.1f dB(A)" % (10 * np.log10(np.sum((WA * S.room)[k])), 10 * np.log10(np.sum((WA * np.mean(arc, 0))[k]))))


if __name__ == "__main__":
    main(sys.argv[1])
