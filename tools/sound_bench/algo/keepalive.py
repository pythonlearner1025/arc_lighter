"""Keep-alive arc sound: put the music into the arc POWER, not into the pulse width, and stay where the arc gives power.

Measured on the real arcs (session 1b, twin.json):  power(width) = 0 below about 20 %, then 1 + c1 u + c2 u^2, u = width - 30 %;
the pulse sits at rho * width * period after its start, so a wide pulse comes later (2nd harmonic that grows with the frequency).

render(x, base, depth, drive_db) -> (left, info), 44.1 kHz.  Blocks, in order:
  hp      4th order high-pass 230 Hz (the arc gives almost nothing there)                               per sample
  voice   lift around VOICE_HZ against the measured fall of the arc below 700 Hz                        per sample
  mband   six-band leveller (algo.b_mband)                                                              per sample + 5 ms frames, look-ahead 10 ms
  phase   rotation of all phases, chosen so that the big peaks point UP, where there is room            46 ms blocks, look-ahead 46 ms
  clip    clip and filter to the unequal limits up and down                                             per sample, look-ahead 1.5 ms
  linear  wanted power -> width, with the shift of the pulse taken back (two table reads, one difference) per sample, 1 sample
The floor FLOOR keeps the width where the arc still gives power, so it never goes out.
"""
import json
import os

import numpy as np
import scipy.signal as sg
from scipy.ndimage import maximum_filter1d

import algo

FS = 44100
T = 1 / 15625.0
CEIL = 0.445
OPT = dict(HP=180.0, VOICE_DB=0.0, VOICE_HZ=500.0, FLOOR=0.21, MBAND=False, PHASE=False, LEVEL=True, REL_MS=600.0, PRE=None, LIM=False, OVER_DB=1.0, LIM_REL=15.0, LINEAR=True, SHIFT=True, ICF_BW=4000.0, LP=0.0)


def arc():
    j = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), 'twin.json')))
    q = j['q']
    g = np.array([1.0, q[2]]) / (1 + q[2])
    return float(g @ [1, 1]), float(g[0] * q[0] + g[1] * q[3]), float(g[0] * q[1] + g[1] * q[4]), float(q[6])


def power(d, k):
    u = d - 0.30
    return 1 + k[1] * u + k[2] * u * u


def width(p, k):
    c = k[1] ** 2 - 4 * k[2] * (1 - p)
    return 0.30 + (-k[1] + np.sqrt(np.maximum(c, 1e-6))) / (2 * k[2])


def clip2(v, lo, hi, bw, iters=5):
    """clip and filter with different limits up and down: the error is band-limited before it is subtracted"""
    h = sg.firwin(65, bw, fs=FS, window=("kaiser", 6.0))
    y = v.copy()
    for _ in range(iters):
        e = np.clip(y, lo, hi) - y
        if not e.any():
            break
        y = y + 1.5 * np.convolve(np.pad(e, (32, 32)), h, "valid")
    return np.clip(y, lo, hi)


def limit(v, lo, hi, look_ms=1.5, rel_ms=15.0):
    """look-ahead peak limiter with unequal limits: gain only, no clipping"""
    L = int(look_ms * 1e-3 * FS)
    need = np.maximum(np.maximum(v / hi, v / lo), 1.0)
    m = maximum_filter1d(need, 2 * L + 1)
    r = np.exp(-1 / FS / (rel_ms * 1e-3))
    env = np.empty_like(m)
    e = 1.0
    for i, a in enumerate(m):
        e = max(a, 1 + (e - 1) * r)
        env[i] = e
    w = np.hanning(2 * L + 3)[1:-1]
    env = np.convolve(np.pad(env, (L, L), mode='edge'), w / w.sum(), 'valid')
    return v / env


def level(v, rel_ms, look_ms=12.0, max_gain=6.0):
    """one slow gain for the whole band: peak over a look-ahead window, slow release, smoothed so that it never makes edges"""
    H = 64
    nb = len(v) // H + 1
    m = np.pad(np.abs(v), (0, nb * H - len(v))).reshape(nb, H).max(1)
    L = int(look_ms * 1e-3 * FS / H)
    m = maximum_filter1d(m, 2 * L + 1)
    r = np.exp(-H / FS / (rel_ms * 1e-3))
    for i in range(1, nb):
        m[i] = max(m[i], m[i - 1] * r)
    w = np.hanning(2 * L + 3)[1:-1]
    m = np.convolve(np.pad(m, (L, L), mode='edge'), w / w.sum(), 'valid')
    g = 1 / np.maximum(m, np.max(m) / max_gain)
    return v * np.interp(np.arange(len(v)), np.arange(nb) * H + H / 2, g)


def rotate_up(v, lo, hi):
    """per block the phase angle (16 steps) that needs the least clipping for the limits lo < 0 < hi"""
    vh = np.imag(sg.hilbert(v))
    n = 16
    angs = np.arange(n) * 2 * np.pi / n
    B = 2048
    nb = int(np.ceil(len(v) / B))
    pk = np.zeros((n, nb))
    for i, a in enumerate(angs):
        r = np.pad(np.cos(a) * v + np.sin(a) * vh, (0, nb * B - len(v))).reshape(nb, B)
        ov = np.maximum(np.maximum(r / hi, r / lo) - 1, 0)
        pk[i] = np.sum(ov ** 2, 1) + 1e-3 * np.maximum(r / hi, r / lo).max(1)
    pk = pk + 0.5 * np.pad(pk, ((0, 0), (1, 1)), mode='edge')[:, 2:]
    cur = int(np.argmin(pk.sum(1)))
    sel = []
    for b in range(nb):
        cand = [(cur - 1) % n, cur, (cur + 1) % n]          # move one step per block at most: 22 degrees in 46 ms is not heard
        cur = min(cand, key=lambda c: pk[c, b] * (1.0 if c == cur else 1.05))
        sel.append(cur)
    ph = np.unwrap(angs[np.array(sel)])
    p = np.interp(np.arange(len(v)), (np.arange(nb) + 0.5) * B, ph)
    return np.cos(p) * v + np.sin(p) * vh


def render(x, base=32.0, depth=13.0, drive_db=0.0, **opt):
    o = dict(OPT, **opt)
    k = arc()
    x = np.asarray(x, float) - np.mean(x)
    v = sg.sosfilt(sg.butter(4, o['HP'] / (FS / 2), 'high', output='sos'), x)
    if o['PRE'] == 'legacy':
        v = algo.legacy(x)
        o.update(LEVEL=False, VOICE_DB=0, MBAND=False)
    if o['VOICE_DB']:
        # peaking lift (RBJ), Q 0.7
        A_, w = 10 ** (o['VOICE_DB'] / 40), 2 * np.pi * o['VOICE_HZ'] / FS
        al = np.sin(w) / 1.4
        v = sg.lfilter([1 + al * A_, -2 * np.cos(w), 1 - al * A_], [1 + al / A_, -2 * np.cos(w), 1 - al / A_], v)
    if o['PRE'] is None:
        v = v / algo.rms(v) * 0.25
    if o['MBAND']:
        v = algo.b_mband(v, True, dict(algo.OPT, SLOPE_HAT=0.2), 0.25)
        v = v / algo.rms(v) * 0.25
    p0 = power(base / 100, k)
    hi, lo = power(CEIL, k) - p0, power(o['FLOOR'], k) - p0
    s = min(hi, -lo) if o.get('SYM') else np.sqrt(hi * -lo)
    if o['LEVEL']:
        v = level(v, o['REL_MS'])                           # peak 1
    v = v * s * 10 ** (drive_db / 20)                       # 0 dB: rms a quarter of the room, like the 12 dB peak factor of the chain
    if o['PHASE']:
        v = rotate_up(v, lo, hi)
    if o['LP']:
        v = np.convolve(np.pad(v, (32, 32)), sg.firwin(65, o['LP'], fs=FS), 'valid')
    if o['LIM']:
        c = 10 ** (o['OVER_DB'] / 20)                       # peaks up to OVER_DB above the limits are left to clip-and-filter
        v = limit(v, lo * c, hi * c, rel_ms=o['LIM_REL'])
    v = clip2(v, lo, hi, o['ICF_BW'])
    if o['LINEAR']:
        P = p0 + v
        if o['SHIFT']:
            for _ in range(2):
                m = (width(P, k) - base / 100) * P
                P = np.clip(p0 + v + k[3] * T * np.gradient(m) * FS, power(o['FLOOR'], k), power(CEIL, k))
        d = width(P, k)
    else:
        d = base / 100 + v / k[1]
    d = np.clip(d, o['FLOOR'], CEIL)
    left = np.clip((d - base / 100) / (depth / 100), -1, 1)
    return left, dict(mean_d2=float(np.mean(d ** 2)), mean_d=float(d.mean()), rms=float(np.std(d)))
