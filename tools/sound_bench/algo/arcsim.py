"""Two-arc forward model with strike, extinction and gas memory.  OFFLINE ONLY.

    left signal (after SBC) -> fw_duty(): exact copy of audioDuty()/isrTick() -> duty of arc A and arc B per carrier period
    -> state(): per arc a hot-gas state H decides if the pulse strikes -> sound(): pulse powers -> pressure at the microphone

fw_duty differs from arc_model.isr_duty: the real interrupt averages a WHOLE number of samples (2 or 3 per period, 1 or 2 per
half period).  The window centre moves by up to half a sample, which puts sidebands at f +- 2775 Hz on the real arcs
(-23 dB at 2 kHz, -14 dB at 8 kHz in session 1).  frac=True is the proposed fractional window (no sidebands).

Arc parameters (pairs = arc A, arc B), widths as a fraction of the period:
    TH   strike width with cold gas        HELP  how much hot gas lowers it (H = 1 after long burning at 36 %)
    TAU  memory of the gas, s              SIG   random part of the strike width, rms
    G    power of the arc                  D0    width at which the power reaches zero      GAM  power law
A pulse burns when  d >= TH - HELP * H + SIG * noise.   H <- a H + (1 - a) * burn * d / 0.36,  a = exp(-T / TAU).
"""
import numpy as np
import scipy.signal as sg
from numba import njit

FS, FC = 44100, 15625.0
T = 1.0 / FC
P0 = dict(TH=(0.27, 0.30), HELP=(0.13, 0.13), TAU=(1.0e-3, 1.0e-3), SIG=(0.01, 0.01), G=(1.0, 0.8), D0=(0.05, 0.08), GAM=(1.5, 1.5),
          SLOPE=0.2, HISS=0.03, WANDER=0.04)


@njit(cache=True)
def _windows(x, step, half, n0, frac, ntick):
    """window means exactly like audioDuty(); frac=True: fractional ends"""
    out = np.zeros((2, ntick))
    acc, tail = 0, n0
    n = len(x)
    pos = float(n0)
    stepA = step >> 1 if half else step
    for k in range(ntick):
        for j in range(2 if half else 1):
            st = stepA if j == 0 else step - stepA
            if frac:
                a, b = pos, pos + st / 65536.0
                pos = b
                ia, ib = int(a), int(b)
                s = 0.0
                for i in range(ia, min(ib + 1, n)):
                    lo, hi = max(a, i), min(b, i + 1.0)
                    if hi > lo:
                        s += x[i] * (hi - lo)
                v = s / (b - a)
            else:
                acc += st
                m = acc >> 16
                acc &= 0xFFFF
                s = 0.0
                for i in range(tail, min(tail + m, n)):
                    s += x[i]
                tail += m
                v = s / m if m else (out[j, k - 1] if k else 0.0)
            out[j, k] = v
        if not half:
            out[1, k] = out[0, k]
    return out


@njit(cache=True)
def _dcblock(u, half):
    R = 32604.0 / 32768.0
    x1 = y1 = 0.0
    out = np.zeros_like(u)
    for k in range(u.shape[1]):
        for j in range(2 if half else 1):
            y = u[j, k] - x1 + R * y1
            y = min(1.0, max(-1.0, y))
            x1, y1 = u[j, k], y
            out[j, k] = y
        if not half:
            out[1, k] = out[0, k]
    return out


def fw_duty(left, base, depth, mn, half=False, trim=0.0, n0=0, frac=False, dc=True, mx=45.0):
    """duty fractions [2, n] per carrier period.  Period k starts at time (n0 / FS + k T) of the left signal plus a constant."""
    x = np.asarray(left, float)
    step = (44100 << 16) // 15625
    nt = int((len(x) - n0) / (step / 65536.0)) - 2
    u = _windows(x, step, half, n0, frac, nt)
    if dc:
        u = _dcblock(u, half)
    d = np.floor(base * 40.96) + np.floor(u * np.floor(depth * 40.96))
    d = np.minimum(np.maximum(d, np.floor(mn * 40.96)), np.floor(mx * 40.96))
    d[0] *= 1 + trim
    d[1] *= 1 - trim
    return np.clip(d, 1, np.floor(mx * 40.96)) / 4096.0


def from_settings(left, s, **kw):
    t = 0.0 if not s.param_a else (s.param_a - 1000.5) / 9995.0
    return fw_duty(left, s.base_duty_pct, s.depth_pct, s.min_duty_pct, half=bool(s.param_b & 1), trim=t, **kw)


@njit(cache=True)
def burn(d, th, hlp, tau, noise, H0=0.0):
    a = np.exp(-T / tau)
    H = H0
    b = np.zeros(len(d), np.bool_)
    Hs = np.zeros(len(d))
    for k in range(len(d)):
        Hs[k] = H
        b[k] = d[k] >= th - hlp * H + noise[k]
        H = a * H + (1 - a) * (d[k] / 0.36 if b[k] else 0.0)
    return b, Hs


def state(d, p, rng=None):
    out = []
    for j in range(2):
        nz = p["SIG"][j] * rng.standard_normal(d.shape[1]) if rng is not None else np.zeros(d.shape[1])
        out.append(burn(d[j], p["TH"][j], p["HELP"][j], p["TAU"][j], nz)[0])
    return np.array(out)


def sound(d, b, p, fs=48000, rng=None, fire_until=None):
    """pressure at the microphone (arbitrary unit), time 0 = start of period 0"""
    M = 8
    n = int((d.shape[1] + 4) * T * fs) * M
    q = np.zeros(n + 4)
    for j in range(2):
        w = p["G"][j] * np.maximum(d[j] - p["D0"][j], 0) ** p["GAM"][j] * b[j]
        if rng is not None:
            w = w * (1 + p["HISS"] * rng.standard_normal(len(w)))
        t = (np.arange(d.shape[1]) + 0.5 * j + d[j]) * T * fs * M
        i = np.floor(t).astype(int)
        f = t - i
        q[:n + 2] += np.bincount(i, w * (1 - f), minlength=n + 2)[:n + 2] + np.bincount(i + 1, w * f, minlength=n + 2)[:n + 2]
    y = sg.resample_poly(q[:n], 1, M) * M
    Y = np.fft.rfft(y)
    f = np.fft.rfftfreq(len(y), 1 / fs)
    Y *= (np.maximum(f, 20.0) / 1000.0) ** p["SLOPE"] * (f > 60)
    return np.fft.irfft(Y, len(y))


def bench_model(p, n0=7, gain=0.05):
    """adapter for soundbench offline mode: model(x48k, fs, Settings, fire, rng).  The simulated tool drops param_a / param_b, so
    the caller passes the real Settings through a queue (see session scripts)."""
    def model(x, fs, settings, fire, rng):
        s = model.queue.pop(0) if model.queue else settings
        x44 = sg.resample_poly(x, 147, 160)
        d = from_settings(x44, s, n0=n0)
        on = np.interp(np.arange(d.shape[1]) * T, np.arange(len(fire)) / fs, fire.astype(float)) > 0.5
        d = np.where(on, d, 0.0)
        y = gain * sound(d, state(d, p, rng), p, int(fs), rng)
        return np.pad(y, (0, max(0, len(x) - len(y))))[:len(x)]
    model.queue = []
    return model
