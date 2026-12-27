"""Alignment: delay, clock drift, and refusal to align when there is no arc sound."""
import numpy as np
from scipy import signal
from _t import main, close
from soundbench import bench, burst as B, protocol as P, sim, signals as S, dsp

FS = 44100
CLEAN = dict(rt60=0.01, reflections_db=-120.0, mic_hp_hz=5.0, noise_dbfs=-80.0)


def ideal_model(x, fs, settings, fire, rng):
    return x * fire * 0.05


def play(delay, drift, noise=-60.0, model=ideal_model, seed=0, trials=None):
    room = sim.RoomParams(**{**CLEAN, "noise_dbfs": noise}, delay_s=delay, drift_ppm=drift)
    hw = sim.SimHardware(model, room=room, seed=seed, clock=None)
    ts = trials or [bench.sweep_trial(T=2.0), bench.program_trial("melody")]
    b = B.build_burst(ts)
    rec, fs, _ = hw.play_record(b.stereo, B.LEAD_NOISE_S, B.TAIL_REC_S)
    return b, rec, fs, B.align(rec, fs, b)


def t_delay_and_drift_recovered():
    worst_d = worst_p = 0
    base = None                 # the SBC codec itself delays the stream by about 1.6 ms: measured with no drift
    for delay, drift in ((0.05, 0.0), (0.18, -80.0), (0.41, 120.0), (1.2, 33.0), (0.3, -250.0)):
        b, rec, fs, al = play(delay, drift, seed=int(abs(drift)))
        assert al.ok
        err = (al.delay_s - (B.LEAD_NOISE_S + delay) - b.head / FS * drift * 1e-6) * 1e6
        base = err if base is None else base
        worst_d = max(worst_d, abs(err - base))
        worst_p = max(worst_p, abs(al.drift_ppm - drift))
    assert worst_d < 60, worst_d
    assert worst_p < 3.0, worst_p
    return f"worst delay error {worst_d:.0f} us, worst drift error {worst_p:.2f} ppm"


def t_aligned_trial_matches_original_at_start_and_end():
    """With an ideal chain the aligned recording must equal the original: check the lag by correlation
    near the start and the end of two clips in a burst that carries 200 ppm of drift (2.4 ms by the end)."""
    ts = [B.Trial("a", "program", S.clip("melody")[:int(5.5 * FS)]), B.Trial("b", "program", S.clip("piano")[:int(5.5 * FS)])]
    b, rec, fs, al = play(0.25, 200.0, noise=-90.0, trials=ts)
    lags = []
    for k, t in enumerate(b.trials):
        ref = dsp.to_rate(t.left, FS, fs) * 0.05
        a = b.starts[k] / FS
        seg = al.seg(a, a + t.seconds)[:len(ref)]
        for lo in (0.3, 4.3):
            i = int(lo * fs); j = i + fs
            c = signal.fftconvolve(seg[i - 200:j + 200], ref[i:j][::-1], mode="valid")
            lags.append((np.argmax(c) - 200) / fs * 1e6)
    assert max(abs(x) for x in lags) < 25, lags
    return f"residual lags (us) {', '.join(f'{x:.0f}' for x in lags)}"


def t_no_arc_sound_is_not_aligned():
    b, rec, fs, al = play(0.18, 10.0, model=lambda x, fs, s, f, r: np.zeros(len(x)))
    assert not al.ok, "silent arcs must not align"
    rng = np.random.default_rng(3)
    noise = rng.standard_normal(len(rec)) * 10 ** (-57 / 20)
    assert not B.align(noise, fs, b).ok, "room noise must not align"
    assert not B.align(noise[:1000], fs, b).ok


def t_alignment_survives_loud_room_noise():
    b, rec, fs, al = play(0.2, 50.0, noise=-35.0)           # arcs at -26 dBFS rms vs noise at -35
    assert al.ok and abs(al.drift_ppm - 50) < 6, (al.ok, al.drift_ppm)


def t_noise_segment_is_before_the_arcs():
    b, rec, fs, al = play(0.2, 0.0, noise=-57.0)
    lvl = 10 * np.log10(np.mean(al.noise ** 2))
    close(lvl, -57, 0.6, "noise level")
    assert len(al.noise) >= 3 * fs


main(globals())
