"""run() end to end in offline mode: known cases through SBC, firmware rules, alignment and scoring."""
import contextlib, io, os, tempfile
TMP = tempfile.mkdtemp(prefix="sb_loop_")
os.environ["SOUND_BENCH_DIR"] = TMP
import numpy as np
from scipy import signal
from _t import main, close
from soundbench import bench, burst as B, protocol as P, sim, signals as S
from soundbench.safety import BudgetError, FakeClock

CLEAN = sim.RoomParams(rt60=0.01, reflections_db=-120.0, mic_hp_hz=5.0, noise_dbfs=-75.0, drift_ppm=60.0)
G = 0.05


def small_suite(settings=None, clips=("melody",)):
    st = settings or P.Settings()
    return [bench.sweep_trial(st), bench.multitone_trial(st), bench.silence_trial(st), bench.steps_trial(st)] + \
           [bench.program_trial(c, st) for c in clips]


def go(model, trials=None, **kw):
    kw.setdefault("ref_repeats", 0); kw.setdefault("verbose", False); kw.setdefault("save", False); kw.setdefault("room", CLEAN)
    return bench.run(trials if trials is not None else small_suite(), mode="offline", model=model, **kw)


def lin(x, fs, s, fire, rng):
    return G * x * fire


def t_packing_shares_bursts_and_stays_in_limits():
    ts = small_suite(clips=("melody", "piano", "strings"))
    bursts = B.pack(ts, np.random.default_rng(0))
    assert len(bursts) < len(ts) - 2, len(bursts)
    assert all(B.burst_arc_s(g) <= 13.0 for g in bursts)
    return f"{len(ts)} trials in {len(bursts)} bursts, arc {[round(B.burst_arc_s(g), 1) for g in bursts]} s"


def t_clean_linear_chain_scores_are_clean():
    r = go(lin, seed=1)
    assert not r.stopped, r.stopped
    sw, mt, sl, st, pr = (r.get(n) for n in ("sweep", "multitone", "silence", "steps", "clip_melody"))
    f = sw.scores["freq_hz"]; m = (f > 120) & (f < 15000)
    assert np.max(np.abs(sw.scores["fr_db"][m])) < 1.0, np.max(np.abs(sw.scores["fr_db"][m]))   # whole path incl. SBC
    assert sw.scores["thd_mid_pct"] < 0.1, sw.scores["thd_mid_pct"]
    assert mt.scores["imd_db"] < -30, mt.scores["imd_db"]      # the SBC codec alone limits this to about -36 dB
    assert abs(st.scores["compression_top_db"]) < 0.2
    close(pr.scores["loudness_gain_lu"], 20 * np.log10(G), 0.3, "loudness gain")
    assert pr.scores["bark_dist_db"] < pr.scores["bark_dist_floor_db"] + 1.5, (pr.scores["bark_dist_db"], pr.scores["bark_dist_floor_db"])
    return f"FR within {np.max(np.abs(sw.scores['fr_db'][m])):.2f} dB, THD {sw.scores['thd_mid_pct']:.3f} %, IMD {mt.scores['imd_db']:.1f} dB, bark {pr.scores['bark_dist_db']:.2f} dB (room-noise floor {pr.scores['bark_dist_floor_db']:.2f})"


def t_known_distortion_noise_response_through_the_whole_chain():
    A = 10 ** (-10 / 20)
    a = 0.08
    r = go(lambda x, fs, s, fire, rng: G * (x + a * x ** 2) * fire, small_suite()[:1])
    close(20 * np.log10(r.get("sweep").scores["thd_mid_pct"] / (100 * a * A / 2)), 0, 0.7, "THD through SBC and alignment")
    # known hiss: white noise at -50 dBFS (20 Hz-15 kHz power -52.0) while the arcs are on
    def hiss(x, fs, s, fire, rng):
        n = rng.standard_normal(len(x)); n *= 10 ** (-50 / 20) / np.std(n)
        return (G * x + n) * fire
    r = go(hiss, [bench.silence_trial()])
    close(r.get("silence").scores["hiss_dbfs"], -50 + 10 * np.log10(14980 / 24000), 1.0, "hiss level")
    # known carrier: -45 dBFS rms at 21 kHz
    def car(x, fs, s, fire, rng):
        return (G * x + np.sqrt(2) * 10 ** (-45 / 20) * np.sin(2 * np.pi * 21000 * np.arange(len(x)) / fs)) * fire
    r = go(car, [bench.silence_trial(P.Settings(carrier_hz=21000))])
    close(r.get("silence").scores["carrier_hz"], 21000, 6, "carrier Hz"); close(r.get("silence").scores["carrier_dbfs"], -45, 0.6, "carrier level")
    # known response change: 12 dB/oct bass cut below 600 Hz
    sos = signal.butter(2, 600, "hp", fs=48000, output="sos")
    r = go(lambda x, fs, s, fire, rng: G * signal.sosfilt(sos, x) * fire, small_suite()[:1] + [bench.program_trial("melody")])
    gap = r.get("sweep").scores["bass_gap_db"]
    assert gap < -12, gap
    assert r.get("clip_melody").scores["bark_dist_db"] > 2.0
    return "THD, hiss, carrier and bass-cut reported through SBC, delay, drift and room noise"


def t_processed_left_is_scored_against_the_original():
    ref = S.clip("melody")
    t = bench.program_trial("melody", processed=ref * 0.5)
    r = go(lin, [t])
    close(r.get("clip_melody").scores["loudness_gain_lu"], 20 * np.log10(G * 0.5), 0.3, "gain of processed signal vs original")


def t_order_is_random_and_reproducible():
    ts = lambda: small_suite(clips=("melody", "piano", "strings"))
    a = go(lin, ts(), seed=11, ref_repeats=2).order
    b = go(lin, ts(), seed=11, ref_repeats=2).order
    c = go(lin, ts(), seed=12, ref_repeats=2).order
    assert a == b and a != c, (a, c)
    refpos = [i for i, g in enumerate(a) if g[0].startswith("ref_")]
    assert len(refpos) == 2
    return f"seed 11 -> {len(a)} bursts, reference at positions {refpos}; seed 12 differs"


def t_reference_spread_and_significance():
    r = go(sim.simple_arc_model, [bench.program_trial("melody")], seed=2, ref_repeats=4, room=None)
    sp = r.reference_spread
    keys = [k for k in sp if k.startswith("ref_program.") and k.endswith("bark_dist_db")]
    assert keys and sp[keys[0]]["n"] == 4 and sp[keys[0]]["sd"] >= 0
    k = "ref_sweep.bass_gap_db"
    v = sp[k]
    assert v["min_detectable"] == 2.77 * v["sd"]
    assert r.is_real_change(k, v["mean"], v["mean"] + 3 * v["min_detectable"]) is True
    assert r.is_real_change(k, v["mean"], v["mean"] + 0.3 * v["min_detectable"]) is False
    return "; ".join(f"{k.split('.', 1)[1]} sd {sp[k]['sd']:.3f}" for k in ("ref_sweep.bass_gap_db", "ref_sweep.thd_mid_pct", "ref_multitone.imd_db", "ref_program.bark_dist_db", "ref_program.combined") if k in sp)


def t_holdout_clips_refused_for_tuning():
    t = bench.holdout_suite()
    try:
        go(lin, t)
    except ValueError as e:
        assert "holdout" in str(e)
    else:
        raise AssertionError("holdout accepted")
    assert set(S.HOLDOUT) == {"voice", "drums", "christmas"} and not set(S.DEV) & set(S.HOLDOUT)
    assert all(not tr.holdout for tr in bench.standard_suite())
    r = go(lin, [t[0]], final=True)
    sc = r.get(t[0].name).scores
    assert sc["bark_dist_db"] < sc["bark_dist_floor_db"] + 2.5, sc["bark_dist_db"]


def t_budget_refuses_before_any_sound_and_prints_arc_time():
    big = []
    for i in range(10):
        big += small_suite(clips=("melody", "piano", "strings"))
    hw = sim.SimHardware(lin, clock=FakeClock())
    try:
        bench.run(big, mode="offline", hw=hw, ref_repeats=0, verbose=False, save=False)
    except BudgetError:
        assert hw.calls == []
    else:
        raise AssertionError("plan over budget accepted")
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        r = go(lin, [bench.program_trial("melody")], verbose=True)
    out = buf.getvalue()
    assert "arc time used:" in out and "firmware limit 180 s" in out and "burst 1/1" in out, out
    assert 0 < r.arc_time_s < 15


def t_firmware_sim_enforces_rest_and_the_tool_obeys():
    ts = lambda: [bench.program_trial("melody"), bench.program_trial("piano"), bench.program_trial("strings")]
    ok = go(lin, ts(), seed=3)
    assert not ok.stopped and all(not t.failed for t in ok.trials), [t.failed for t in ok.trials]
    # negative control: remove the tool's rest. The simulated firmware refuses the late starts.
    from soundbench import safety
    orig = safety.Ledger.rest_needed
    safety.Ledger.rest_needed = lambda self: 0.0
    try:
        bad = go(lin, ts(), seed=3, prelude_s=0.3)
    finally:
        safety.Ledger.rest_needed = orig
    assert bad.stopped == "no_arc_sound" or any(t.failed for t in bad.trials), "firmware sim must refuse without rest"
    # total arc time never above 180 s: the firmware sim locks, the tool refuses first
    assert ok.ledger_arc_s <= 170


def t_results_saved_locally():
    d = tempfile.mkdtemp(prefix="sb_save_")
    r = go(lin, [bench.program_trial("melody")], save=True, results_dir=d)
    assert r.out_dir.startswith(d) and os.path.exists(os.path.join(r.out_dir, "results.json"))
    assert any(f.endswith(".wav") for f in os.listdir(r.out_dir))


main(globals())
