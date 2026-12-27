"""Known cases: LUFS, A-weighting, perceptual distance, combined score."""
import numpy as np
from scipy import signal
from _t import main, close
from soundbench import signals as S, scores as C, dsp

fs = 48000
rng = np.random.default_rng(2)
REF = dsp.to_rate(S.clip("fullmix"), 44100, fs)


def t_lufs_sine_and_gain():
    t = np.arange(fs * 4) / fs
    x = 0.1 * np.sin(2 * np.pi * 997 * t)
    close(dsp.lufs(x, fs), -20 - 3.01 - 0.0, 0.05, "997 Hz sine -20 dBFS peak")
    close(dsp.lufs(2 * x, fs) - dsp.lufs(x, fs), 6.02, 0.01, "+6 dB")
    y = np.concatenate([x, np.zeros(fs * 10)])           # silence is gated out (partial blocks at the edge cost under 0.3 LU)
    close(dsp.lufs(y, fs), dsp.lufs(x, fs), 0.3, "gating")
    return f"{dsp.lufs(x, fs):.2f} LUFS"


def t_lufs_44k_and_48k_agree():
    a = dsp.lufs(REF, fs); b = dsp.lufs(S.clip("fullmix"), 44100)
    close(a, b, 0.15, "K-weighting at 44.1 and 48 kHz")


def t_a_weighting():
    for f, ex in ((100, -19.1), (1000, 0.0), (4000, 1.0), (10000, -2.5)):
        close(float(dsp.a_weight_db(f)), ex, 0.15, f"A at {f}")
    t = np.arange(fs * 2) / fs
    x = np.sin(2 * np.pi * 100 * t)
    close(dsp.dba(x, fs) - dsp.rms_db(x), -19.1, 0.2, "dBA of 100 Hz")


def program(rec, ref=None, sil=None):
    ref = REF if ref is None else ref
    return C.analyze_program(rec, ref, fs, rng.standard_normal(fs * 3) * 1e-4, sil)


def t_loudness_gain_reported():
    r = program(REF * 10 ** (-10 / 20))
    close(r["loudness_gain_lu"], -10, 0.05, "loudness gain")
    assert r["bark_dist_db"] < 0.3 and r["mel_dist_db"] < 0.3, "pure level change must not count as distance (level matched)"
    return f"-10 dB gain reported as {r['loudness_gain_lu']:.2f} LU, distance {r['bark_dist_db']:.3f} dB"


def t_identity_distance_zero():
    r = program(REF)
    assert r["bark_dist_db"] < 1e-6 and r["mel_dist_db"] < 1e-6 and r["combined"] > 95


def t_distance_reports_eq_change():
    out = {}
    for g in (3, 6, 12):
        sos = signal.butter(2, 2500, "hp", fs=fs, output="sos")
        y = REF + (10 ** (g / 20) - 1) * signal.sosfilt(sos, REF)       # high shelf of +g dB
        r = program(y)
        out[g] = r
    d = [out[g]["bark_dist_db"] for g in (3, 6, 12)]
    assert d[0] < d[1] < d[2], d
    assert d[0] > 0.5 and d[2] > 3, d                                     # shelf covers about half the bands
    for g in (3, 6, 12):
        assert out[g]["bark_dist_eq_db"] < 0.35 * out[g]["bark_dist_db"] + 0.15, "a static EQ change must vanish after static EQ"
    return "shelf +3/+6/+12 dB gives Bark distance " + ", ".join(f"{x:.2f}" for x in d) + " dB; eq-removed distance " + ", ".join(f"{out[g]['bark_dist_eq_db']:.2f}" for g in (3, 6, 12))


def t_distance_reports_noise_and_distortion():
    dn, dd = [], []
    rms = np.sqrt(np.mean(REF ** 2))
    for snr in (40, 25, 10):
        dn.append(program(REF + rng.standard_normal(len(REF)) * rms * 10 ** (-snr / 20))["bark_dist_db"])
    for a in (0.05, 0.2, 0.6):
        dd.append(program(REF + a * REF ** 2 * np.sign(REF) + a * REF ** 3)["bark_dist_db"])
    assert dn[0] < dn[1] < dn[2] and dd[0] < dd[1] < dd[2], (dn, dd)
    return f"noise 40/25/10 dB SNR -> {dn[0]:.2f}/{dn[1]:.2f}/{dn[2]:.2f} dB; distortion -> {dd[0]:.2f}/{dd[1]:.2f}/{dd[2]:.2f} dB"


def t_distance_ignores_small_delay():
    d = int(0.004 * fs)
    r = program(np.concatenate([np.zeros(d), REF])[:len(REF)])
    assert r["bark_dist_db"] < 0.8, r["bark_dist_db"]
    return f"4 ms delay: {r['bark_dist_db']:.2f} dB"


def t_hf_and_carrier_relative_to_music():
    t = np.arange(len(REF)) / fs
    music = np.sqrt(np.mean(_band(REF) ** 2))
    for rel in (-30, -20):
        tone = np.sqrt(2) * music * 10 ** (rel / 20) * np.sin(2 * np.pi * 20000 * t)
        sil = dict(hiss_dbfs=-70.0, hiss_dba=-72.0, carrier_dbfs=float(20 * np.log10(music) + rel))
        r = program(REF + tone, sil=sil)
        p_hf = np.mean(C._bandlimit(REF, fs, 15000, 23880) ** 2) + np.mean(tone ** 2)
        close(r["hf_rel_music_db"], 10 * np.log10(p_hf / np.mean(_band(REF) ** 2)), 0.5, "HF band re music (music's own HF included)")
        close(r["carrier_rel_music_db"], rel, 0.3, "carrier line re music")
    return "20 kHz tone at -30 and -20 dB re music: HF band within 0.5 dB of an independent sum, line within 0.3 dB"


def _band(x):
    return C._bandlimit(x, fs, 20, 15000)


def t_snr_to_hiss():
    lev = dsp.rms_db(_band(REF))
    sil = dict(hiss_dbfs=lev - 35.0, hiss_dba=dsp.rms_db(dsp.a_weighted(_band(REF), fs)) - 35.0, carrier_dbfs=-90.0)
    r = program(REF, sil=sil)
    close(r["snr_hiss_db"], 35, 0.1, "SNR"); close(r["snr_hiss_dba"], 35, 0.1, "SNR dBA")


def t_combined_orders_quality():
    good = program(REF)["combined"]
    mid = program(REF + rng.standard_normal(len(REF)) * 0.01)["combined"]
    sos = signal.butter(2, 300, "hp", fs=fs, output="sos")
    bad = program(signal.sosfilt(sos, REF) + rng.standard_normal(len(REF)) * 0.03)["combined"]
    assert good > mid > bad, (good, mid, bad)
    return f"combined {good:.1f} > {mid:.1f} > {bad:.1f}"


main(globals())
