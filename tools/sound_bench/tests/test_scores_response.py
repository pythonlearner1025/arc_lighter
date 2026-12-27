"""Known cases for the sweep scores: frequency response and harmonic distortion."""
import numpy as np
from scipy import signal
from _t import main, close
from soundbench import signals as S, scores as C, dsp

fs = 48000
PRE = int(.05 * fs)
X44, META = S.sweep(T=3.0)
X = dsp.to_rate(X44, 44100, fs)
A = 10 ** (META["level_db"] / 20)
rng = np.random.default_rng(0)


def run(f, noise_db=None):
    y = f(X)
    seg = np.concatenate([np.zeros(PRE), y, np.zeros(int(.8 * fs))])
    if noise_db is not None:
        seg = seg + rng.standard_normal(len(seg)) * 10 ** (noise_db / 20)
    return C.analyze_sweep(seg, fs, META, PRE)


def db(a, b): return 20 * np.log10(a / b)


def t_identity_is_flat_and_clean():
    r = run(lambda x: 0.5 * x)
    f = r["freq_hz"]; m = (f >= 100) & (f <= 16000)
    assert np.max(np.abs(r["fr_db"][m])) < 0.6, np.max(np.abs(r["fr_db"][m]))
    assert r["thd_mid_pct"] < 0.05 and r["thd_high_pct"] < 0.05, (r["thd_mid_pct"], r["thd_high_pct"])
    return f"max |FR error| {np.max(np.abs(r['fr_db'][m])):.2f} dB, THD {r['thd_mid_pct']:.3f} %"


def t_known_second_harmonic():
    out = []
    for a in (0.02, 0.1, 0.3):
        r = run(lambda x: x + a * x ** 2)
        exp = 100 * (a * A / 2) / 1.0               # fundamental amplitude is A
        e = db(r["thd_mid_pct"], exp)
        assert abs(e) < 0.5, f"a={a}: {r['thd_mid_pct']:.4f} % vs {exp:.4f} % ({e:+.2f} dB)"
        out.append(f"{e:+.2f}")
    return "HD2 error dB " + ",".join(out)


def t_known_third_harmonic():
    out = []
    for b in (0.1, 0.4, 1.0):
        r = run(lambda x: x + b * x ** 3)
        exp = 100 * (b * A ** 3 / 4) / (A + .75 * b * A ** 3)
        e = db(r["thd_mid_pct"], exp)
        assert abs(e) < 0.5, f"b={b}: {r['thd_mid_pct']:.4f} % vs {exp:.4f} % ({e:+.2f} dB)"
        out.append(f"{e:+.2f}")
    return "HD3 error dB " + ",".join(out)


def t_thd_vs_frequency():
    """Distortion that exists only for source frequencies above 2 kHz must show up only there."""
    hp = signal.butter(4, 2000, "hp", fs=fs, output="sos")
    r = run(lambda x: x + 0.3 * signal.sosfilt(hp, x) ** 2)
    f, t = r["freq_hz"], r["thd_pct"]
    lo = np.nanmean(t[(f > 200) & (f < 1000)]); hi = np.nanmean(t[(f > 3000) & (f < 6000)])
    assert hi > 20 * lo, (lo, hi)
    return f"THD {lo:.3f} % below 1 kHz, {hi:.2f} % at 3-6 kHz"


def t_noise_is_removed_from_thd():
    clean = run(lambda x: x + 0.1 * x ** 2)["thd_mid_pct"]
    r = run(lambda x: x + 0.1 * x ** 2, noise_db=-55)
    assert abs(db(r["thd_mid_pct"], clean)) < 0.7, (clean, r["thd_mid_pct"])
    assert r["thd_floor_pct"] > 0.05      # the floor is reported
    return f"clean {clean:.3f} %, with -55 dB noise {r['thd_mid_pct']:.3f} %, floor {r['thd_floor_pct']:.3f} %"


def t_thd_floor_is_honest():
    r = run(lambda x: x + 0.002 * x ** 2, noise_db=-45)      # true HD2 = 0.01 %, far below the noise
    assert r["thd_mid_pct"] < 3 * r["thd_floor_pct"] + 0.02
    return f"true 0.0095 %, reported {r['thd_mid_pct']:.3f} %, floor {r['thd_floor_pct']:.3f} %"


def t_response_change_is_reported():
    hs = signal.butter(2, 3000, "hp", fs=fs, output="sos")
    bc = signal.butter(2, 300, "hp", fs=fs, output="sos")
    ref = run(lambda x: x)
    f = ref["freq_hz"]
    for name, fn, filt in (("shelf +6 dB", lambda x: x + signal.sosfilt(hs, x), lambda w: 1 + signal.sosfreqz(hs, w, fs=fs)[1]),
                           ("bass cut", lambda x: signal.sosfilt(bc, x), lambda w: signal.sosfreqz(bc, w, fs=fs)[1])):
        r = run(fn)
        m = (f > 150) & (f < 16000)
        exp = 20 * np.log10(np.abs(filt(f[m])))
        got = (r["fr_abs_db"] - ref["fr_abs_db"])[m]
        err = np.max(np.abs(got - exp))
        assert err < 0.6, f"{name}: max error {err:.2f} dB"
    r = run(lambda x: signal.sosfilt(bc, x))
    exp = 20 * np.log10(abs(signal.sosfreqz(bc, [200.0], fs=fs)[1][0]))
    close(np.interp(200, f, r["fr_abs_db"] - ref["fr_abs_db"]), exp, 0.4, "bass at 200 Hz")
    assert r["bass_gap_db"] < ref["bass_gap_db"] - 8
    return "shelf and bass cut within 0.6 dB of the analytic response"


main(globals())
