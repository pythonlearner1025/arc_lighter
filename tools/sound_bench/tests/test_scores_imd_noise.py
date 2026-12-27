"""Known cases: multitone intermodulation, hiss, carrier, whine, stepped-level compression."""
import numpy as np
from scipy import signal
from _t import main, close
from soundbench import signals as S, scores as C, dsp

fs = 48000
PRE = int(.05 * fs)
rng = np.random.default_rng(1)
MT, MM = S.multitone()
MTX = dsp.to_rate(MT, 44100, fs)


def seg(y): return np.concatenate([np.zeros(PRE), y, np.zeros(int(.3 * fs))])
def white(n, db): return rng.standard_normal(n) * 10 ** (db / 20)


def imd(f, noise=None, psd=None):
    y = f(MTX) + (0 if noise is None else white(len(MTX), noise))
    return C.analyze_multitone(seg(y), fs, MM, PRE, psd)


def t_imd_scales_with_distortion():
    z = imd(lambda x: x)["imd_db"]
    assert z < -62, z
    r = {}
    for a in (0.025, 0.05, 0.1):
        r[("a", a)] = imd(lambda x: x + a * x ** 2)["imd_db"]
    for b in (0.05, 0.1, 0.2):
        r[("b", b)] = imd(lambda x: x + b * x ** 3)["imd_db"]
    for k in "ab":
        v = [r[(k, c)] for c in sorted(c for kk, c in r if kk == k)]
        for i in (0, 1):
            close(v[i + 1] - v[i], 6.02, 0.7, f"doubling {k}")
    return f"floor {z:.1f} dB; doubling the coefficient adds 6 dB (a: {r[('a',0.05)]:.1f}->{r[('a',0.1)]:.1f}, b: {r[('b',0.1)]:.1f}->{r[('b',0.2)]:.1f})"


def t_imd_absolute_vs_independent_calc():
    """Gap power of b*x^3 measured by a plain Hann FFT, band by band, against the tool's number."""
    b = 0.3
    y = MTX + b * MTX ** 3
    d = b * MTX ** 3
    n = len(MTX)
    x = d[int(.25 * fs):n - int(.15 * fs)]
    w = np.hanning(len(x)); X = np.abs(np.fft.rfft(x * w, 1 << 17)) ** 2
    f = np.fft.rfftfreq(1 << 17, 1 / fs)
    tones, gaps = np.array(MM["tones"]), np.array(MM["gaps"])
    k = 2 ** (1 / 12)
    gp = np.mean([X[(f >= g / k) & (f <= g * k)].sum() for g in gaps])
    xt = MTX[int(.25 * fs):n - int(.15 * fs)]
    Xt = np.abs(np.fft.rfft(xt * w, 1 << 17)) ** 2
    tp = np.mean([Xt[(f >= t / 2 ** (1 / 24)) & (f <= t * 2 ** (1 / 24))].sum() for t in tones])
    exp = 10 * np.log10(gp / tp)
    got = imd(lambda x: x + b * x ** 3)["imd_db"]
    close(got, exp, 1.0, "IMD vs independent estimate")
    return f"tool {got:.2f} dB, independent {exp:.2f} dB"


def t_imd_noise_floor_removed():
    noise = white(fs * 4, -50)
    f, p = C._psd(noise, fs)
    clean = imd(lambda x: x + 0.1 * x ** 2)["imd_db"]
    r = imd(lambda x: x + 0.1 * x ** 2, noise=-50, psd=(f, p))
    assert r["imd_db"] > clean + 3, "noise must raise the raw IMD"
    close(r["imd_corrected_db"], clean, 1.5, "corrected IMD")
    assert r["imd_floor_db"] > -45
    return f"clean {clean:.1f}, with noise raw {r['imd_db']:.1f}, corrected {r['imd_corrected_db']:.1f}, floor {r['imd_floor_db']:.1f} dB"


def silence_case(hiss_db=None, room_db=-57, carrier_db=None, fc=19500, spur=None, dur=1.5):
    n = int(dur * fs) + PRE + int(.3 * fs)
    t = np.arange(n) / fs
    x = np.zeros(n)
    if hiss_db is not None:      # white noise 20 Hz-15 kHz band power = total * 14980/24000
        x += white(n, hiss_db + 10 * np.log10(24000 / 14980))
    if carrier_db is not None:
        x += np.sqrt(2) * 10 ** (carrier_db / 20) * np.sin(2 * np.pi * fc * t)
    if spur is not None:
        x += np.sqrt(2) * 10 ** (spur[1] / 20) * np.sin(2 * np.pi * spur[0] * t)
    x += white(n, room_db + 10 * np.log10(2))      # room noise white; its band share is handled below
    room = white(fs * 4, room_db + 10 * np.log10(2))
    return C.analyze_silence(x, fs, room, PRE, dur)


def t_hiss_level():
    for h in (-55, -50, -45):
        r = silence_case(hiss_db=h, room_db=-60)
        close(r["hiss_dbfs"], h, 0.7, f"hiss {h}")
        assert not r["hiss_floor_limited"]
    return "hiss -55/-50/-45 dBFS reported within 0.7 dB with room noise removed"


def t_hiss_hidden_by_room_is_flagged():
    r = silence_case(hiss_db=-75, room_db=-55)
    assert r["hiss_floor_limited"], "hiss 20 dB below the room must be flagged as floor limited"


def t_carrier_found():
    for fc, lv in ((16000, -40), (19500, -50), (23000, -45)):
        r = silence_case(carrier_db=lv, fc=fc, room_db=-70)
        close(r["carrier_hz"], fc, 6, "carrier Hz")
        close(r["carrier_dbfs"], lv, 0.4, "carrier dBFS")
    return "carrier at 16, 19.5, 23 kHz found within 6 Hz and 0.4 dB"


def t_whine_found():
    r = silence_case(hiss_db=-65, spur=(3300.0, -55), room_db=-70)
    close(r["whine_hz"], 3300, 12, "whine Hz")
    assert r["whine_prom_db"] > 15, r["whine_prom_db"]
    quiet = silence_case(hiss_db=-65, room_db=-70)
    assert quiet["whine_prom_db"] < 8, quiet["whine_prom_db"]


def t_compression_matches_describing_function():
    st, meta = S.steps()
    y = dsp.to_rate(st, 44100, fs)
    k = 3.0
    r = C.analyze_steps(seg(np.tanh(k * y) / k + white(len(y), -80)), fs, meta, PRE)
    th = np.linspace(0, 2 * np.pi, 20001)[:-1]
    ex = []
    for L in meta["levels_db"]:
        A = 10 ** (L / 20)
        g1 = np.mean(np.tanh(k * A * np.sin(th)) / k * np.sin(th)) * 2 / A       # fundamental gain
        ex.append(-20 * np.log10(g1))
    ex = np.array(ex)
    m = np.isfinite(r["compression_db"])
    err = np.max(np.abs(r["compression_db"][m] - ex[m]))
    assert err < 0.25, (err, r["compression_db"], ex)
    exp1 = meta["levels_db"][np.flatnonzero(ex >= 1.0)[0]]
    assert r["p1db_in_dbfs"] == exp1, (r["p1db_in_dbfs"], exp1)
    close(r["gain_small_db"], 0.0, 0.1, "small signal gain")
    return f"compression within {err:.2f} dB of the analytic fundamental; 1 dB point at {exp1} dBFS"


def t_steps_thd_cubic():
    st, meta = S.steps()
    y = dsp.to_rate(st, 44100, fs)
    b = 0.5
    r = C.analyze_steps(seg(y + b * y ** 3 + white(len(y), -90)), fs, meta, PRE)
    A = 10 ** (np.array(meta["levels_db"]) / 20)
    exp = 100 * (b * A ** 3 / 4) / (A + .75 * b * A ** 3)
    for i in range(len(A)):
        if exp[i] > 0.05 and np.isfinite(r["thd_step_pct"][i]):
            close(20 * np.log10(r["thd_step_pct"][i] / exp[i]), 0, 0.5, f"step {i}")
    return "per-step THD within 0.5 dB of HD3 = bA^2/4"


main(globals())
