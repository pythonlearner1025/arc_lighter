"""Candidate e: the loudest sound that the arc can follow at the base of today (28 %), with the clip under our control.

Reason, from the 2b recordings: the noise of the arcs and of the room does not change with the algorithm, so more level is the only way to a cleaner sound.
More base power does not give level (c, base 32 %: 0.8 to 2 dB less than the curve).  Below about 15 % width the arc gives nothing, so it clips there by itself.
Therefore: a gain that sees the next 24 ms, then clip-and-filter with uneven limits (-0.85 = 13.6 % width, +1 = 45 %), then the width directly.
Per sample; look-ahead 28 ms.  In the firmware: SOUND_HALF_PERIOD, SOUND_HP180, SOUND_LEVELLER, SOUND_CLIP_FILTER = 1, SOUND_POWER_MAP = 0."""
import numpy as np
import scipy.signal as sg

import keepalive as K

DRIVE_DB, LOW, HP = 2.0, -0.85, 180.0


def render(x, drive_db=DRIVE_DB, low=LOW):
    x = np.asarray(x, float) - np.mean(x)
    v = sg.sosfilt(sg.butter(4, HP / (K.FS / 2), "high", output="sos"), x)
    v = K.level(v, 600.0) * 10 ** (drive_db / 20)
    return K.clip2(v, low, 1.0, 4000.0)


def render_stream(x, fs=44100, vol=None, flush_at=()):
    """The same chain as the lighter runs it: causal, sample in, sample out, 1280 samples late.  Reference for firmware arc_sound.h (float64).
    x in -1..1, vol = factor per sample (read at the last sample of a block), flush_at = sample numbers (multiples of 64) after a stream pause.
    Differences from render(): the loudest part is the one of about the last 10 s, not of the clip; at most 8 x gain; in a pause the gain goes back to 1."""
    N, LK, PRE = 64, 8, 32                                   # PRE blocks of zeros in front, like init()
    n = len(x) // N * N
    vol = np.ones(n) if vol is None else np.asarray(vol, float)
    out = np.zeros(n)
    sos = sg.butter(4, HP / (fs / 2), "high", output="sos")
    v = np.r_[np.zeros(PRE * N), sg.sosfilt(sos, x[:n])]
    B = len(v) // N
    pk = np.abs(v).reshape(B, N).max(1)
    w = np.hanning(2 * LK + 3)[1:-1]
    w /= w.sum()
    rel, rec, gate = np.exp(-N / fs / .6), np.exp(-N / fs / 10.0), 150 / 32768
    m, g, M, R, pause = np.ones(B), np.zeros(B), 0.0, 0.0, 0  # m[b], g[b]: values made when block b arrives
    for b in range(B):
        p = pk[max(0, b - 2 * LK):b + 1].max()
        if p >= gate:
            M = max(p, M * rel)
            R, pause = max(M, R * rec), 0
        else:
            pause += 1                                       # a pause: the gain goes back to 1 with 0.3 s
        m[b] = max(M, R / 6.0, 1 / 8.0)
        if m[b] < 1:
            m[b] = min(1.0, m[b] * np.exp(min(pause * N / fs / .3, 50.0)))
        q = np.r_[np.ones(max(0, 2 * LK - b)), m[max(0, b - 2 * LK):b + 1]]
        g[b] = 10 ** (DRIVE_DB / 20) / float(np.dot(w, q))
    # gain ramps from g[b-1] to g[b] over the 64 samples that leave the 1056-sample delay with block b
    G = np.concatenate([(g[b - 1] if b else 1.0) + (g[b] - (g[b - 1] if b else 1.0)) * np.arange(N) / N for b in range(B)])
    cuts = [0] + sorted(flush_at) + [n]
    for a, e in zip(cuts[:-1], cuts[1:]):                    # a flush empties the delay lines, the gain and the high-pass go on
        u = v[PRE * N + a:PRE * N + e]
        y = np.r_[np.zeros(1056), u][:len(u)] * G[PRE * N + a:PRE * N + e]
        h = sg.firwin(65, 4000, fs=fs, window=("kaiser", 6.0))
        for _ in range(5):                                   # causal: every pass is 32 samples late
            c = np.clip(y, LOW, 1.0) - y
            y = np.r_[np.zeros(32), y][:len(y)] + 1.5 * np.convolve(c, h)[:len(y)]
        y = np.clip(y, LOW, 1.0)
        out[a + N:e] = y[:e - a - N]
    V = vol.reshape(-1, N)[:, -1]
    V0 = np.r_[1.0, V[:-1]]
    ramp = (V0[:, None] + (V - V0)[:, None] * np.arange(1, N + 1) / N).ravel()
    out[N:] *= ramp[:-N]
    return out
