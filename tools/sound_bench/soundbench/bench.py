"""run(): the call for the loop."""
import json, os, time
from dataclasses import dataclass, field
import numpy as np
import soundfile as sf
from . import burst as B, dsp, scores as C, signals as S
from .burst import Trial
from .config import RESULTS_DIR, LIVE_MARKER, ARC_BUDGET_S
from .protocol import Settings, FS
from .safety import Clock, FakeClock, Ledger, Safety, SafetyStop, SafetyRefusal


# ------------------------------------------------------------------ trial builders
def sweep_trial(settings=None, T=3.0, level_db=-10.0, **kw):
    x, m = S.sweep(T=T, level_db=level_db)
    return Trial("sweep", "sweep", x, settings or Settings(), meta=m, **kw)


def multitone_trial(settings=None, dur=2.0, **kw):
    x, m = S.multitone(dur=dur)
    return Trial("multitone", "multitone", x, settings or Settings(), meta=m, **kw)


def silence_trial(settings=None, dur=1.5, **kw):
    x, m = S.silence(dur)
    return Trial("silence", "silence", x, settings or Settings(), meta=m, **kw)


def steps_trial(settings=None, **kw):
    x, m = S.steps()
    return Trial("steps", "steps", x, settings or Settings(), meta=m, **kw)


def program_trial(name, settings=None, processed=None, **kw):
    """Program clip. processed: what to send to the arcs when the algorithm runs on the Mac
    (None: send the original)."""
    ref = S.clip(name)
    return Trial(f"clip_{name}", "program", ref if processed is None else processed, settings or Settings(),
                 reference=ref, holdout=S.is_holdout(name), **kw)


def standard_suite(settings=None, clips=None, processed=None, synthetic=False, ref_repeats=3, verbose=True):
    """Sweep, multitone, silence, steps and the development clips. Default: the real development clips.
    synthetic=True uses the synthetic development clips. Holdout clips are never included.
    Prints the planned arc time (with ref_repeats reference bursts) unless verbose=False."""
    st = settings or Settings()
    clips = clips or (S.DEV if synthetic else S.real_names("dev") or S.DEV)
    suite = [sweep_trial(st), multitone_trial(st), silence_trial(st), steps_trial(st)] + \
            [program_trial(c, st, None if processed is None else processed.get(c)) for c in clips]
    if verbose:
        print(suite_budget(suite, "standard suite", ref_repeats, st))
    return suite


def holdout_suite(settings=None, processed=None, synthetic=False, ref_repeats=3, verbose=True):
    """The final test clips (never tune on them; run(..., final=True)). Default: the real final clips."""
    clips = S.HOLDOUT if synthetic else S.real_names("final") or S.HOLDOUT
    suite = [program_trial(c, settings, None if processed is None else processed.get(c)) for c in clips]
    if verbose:
        print(suite_budget(suite, "holdout suite", ref_repeats, settings))
    return suite


def suite_budget(trials, label="suite", ref_repeats=3, settings=None, budget_s=ARC_BUDGET_S, rng_seed=0):
    """Planned arc time of a suite plus ref_repeats reference bursts, as a text line. Raises BudgetError over budget_s."""
    from .safety import BudgetError
    arc, nb = suite_arc_s(trials, ref_repeats, settings, rng_seed)
    line = f"{label}: {len(trials)} trials in {nb} bursts incl. {ref_repeats} reference: arc time {arc:.1f} s of {budget_s:.0f} s budget"
    if arc > budget_s:
        raise BudgetError(line + " -> over budget; split the suite")
    return line


def suite_arc_s(trials, ref_repeats=3, settings=None, rng_seed=0):
    """(arc seconds, number of bursts) the run would plan for these trials."""
    groups = B.pack(list(trials), np.random.default_rng(rng_seed), B.MAX_BURST_S)
    groups += [reference_trials(settings) for _ in range(ref_repeats)]
    return sum(B.burst_arc_s(g) for g in groups), len(groups)


def reference_trials(settings=None):
    """The repeatability burst: short sweep, multitone, silence and 2.5 s of the full mix."""
    st = settings or Settings()
    x, m = S.sweep(T=1.5, tail=0.5)
    clip = S.clip("fullmix")[int(1.0 * FS):int(3.5 * FS)].copy()
    clip *= np.hanning(len(clip)) ** 0.1
    mt, mm = S.multitone(dur=1.2)
    sl, sm = S.silence(1.0)
    return [Trial("ref_sweep", "sweep", x, st, meta=m, is_reference=True),
            Trial("ref_multitone", "multitone", mt, st, meta=mm, is_reference=True),
            Trial("ref_silence", "silence", sl, st, meta=sm, is_reference=True),
            Trial("ref_program", "program", clip, st, reference=clip, is_reference=True)]


# ------------------------------------------------------------------ results
@dataclass
class TrialResult:
    name: str
    kind: str
    burst: int
    scores: dict                 # scalars and curves; units in scores.SCORE_INFO
    rec: np.ndarray = None       # recording aligned to the original, at fs_rec
    ref: np.ndarray = None       # original at fs_rec
    fs: int = 48000
    is_reference: bool = False
    failed: str = ""
    settings: Settings = None


@dataclass
class RunResult:
    trials: list = field(default_factory=list)
    reference_spread: dict = field(default_factory=dict)
    arc_time_s: float = 0.0
    ledger_arc_s: float = 0.0
    stopped: str = ""
    noisy: bool = False
    noise_info: dict = field(default_factory=dict)
    alignments: list = field(default_factory=list)
    seed: int = 0
    order: list = field(default_factory=list)
    out_dir: str = ""

    def get(self, name, repeat=0):
        hits = [t for t in self.trials if t.name == name]
        return hits[repeat]

    def scalars(self, include_reference=False):
        out = {}
        for t in self.trials:
            if t.is_reference and not include_reference:
                continue
            for k, v in t.scores.items():
                if isinstance(v, (int, float, np.floating, bool)) and not isinstance(v, bool):
                    out[f"{t.name}.{k}"] = float(v)
        return out

    def is_real_change(self, key, a, b):
        """True when |a-b| is larger than the repeatability noise of reference score key
        (e.g. "ref_sweep.bass_gap_db"). None when there is no spread for the key."""
        s = self.reference_spread.get(key)
        return None if not s else bool(abs(a - b) > s["min_detectable"])

    def table(self):
        lines = []
        for t in self.trials:
            if t.failed:
                lines.append(f"{t.name:<16} FAILED: {t.failed}")
                continue
            lines.append(f"{t.name:<16} " + "  ".join(f"{k}={v:.3g}" for k, v in t.scores.items()
                                                       if isinstance(v, (float, np.floating)) and k in _SHOW))
        return "\n".join(lines)


_SHOW = {"bass_gap_db", "hf_rolloff_db", "fr_flatness_db", "thd_mid_pct", "thd_high_pct", "imd_db", "imd_corrected_db",
         "hiss_dbfs", "carrier_dbfs", "whine_prom_db", "compression_top_db", "loudness_gain_lu", "snr_hiss_db",
         "carrier_rel_music_db", "hf_rel_music_db", "bark_dist_db", "bark_dist_floor_db", "bark_dist_eq_db", "mel_dist_db", "combined"}


# ------------------------------------------------------------------ fan noise wait
def wait_for_quiet(hw, clock, max_s=90.0, win_s=3.0, tol_db=1.5):
    """Wait until the room noise level is steady: last three 3 s windows within tol_db.
    Returns dict(settled, start_db, end_db, waited_s)."""
    t0 = clock.now()
    lv = []
    while True:
        lv.append(float(dsp.rms_db(hw.record_noise(win_s))))
        waited = clock.now() - t0
        if len(lv) >= 3 and max(lv[-3:]) - min(lv[-3:]) <= tol_db:
            return dict(settled=True, start_db=lv[0], end_db=lv[-1], waited_s=waited)
        if waited + win_s > max_s:
            return dict(settled=False, start_db=lv[0], end_db=lv[-1], waited_s=waited)


# ------------------------------------------------------------------ scoring of one burst set
def _score_bursts(done, fs):
    results, sil = [], {}
    pend = []
    for bi, (b, al) in enumerate(done):
        for k, t in enumerate(b.trials):
            if al is None or not al.ok:
                results.append(TrialResult(t.name, t.kind, bi, {}, failed=(al.note if al else "not played") or "no arc sound",
                                           is_reference=t.is_reference, settings=t.settings))
                continue
            a = b.starts[k] / FS - 0.05
            seg = al.seg(a, b.starts[k] / FS + t.seconds + B.GAP_S - 0.03)
            pre = int(round(b.starts[k] / FS * al.fs)) - int(round(a * al.fs))
            pend.append((bi, t, seg, pre, al))
    for bi, t, seg, pre, al in pend:                         # pass 1: silence trials give noise references
        if t.kind == "silence":
            r = C.analyze_silence(seg, al.fs, al.noise, pre, t.meta["dur"])
            sil.setdefault(t.settings.key(), r)
            results.append(TrialResult(t.name, t.kind, bi, {k: v for k, v in r.items() if k not in ("psd", "noise_psd")} | {"_psd": r["psd"]},
                                       is_reference=t.is_reference, settings=t.settings, fs=al.fs))
    for bi, t, seg, pre, al in pend:
        if t.kind == "silence":
            continue
        s = sil.get(t.settings.key())
        sc, ref = {}, None
        n = int(t.seconds * al.fs)
        if t.kind == "sweep":
            sc = C.analyze_sweep(seg, al.fs, t.meta, pre)
        elif t.kind == "multitone":
            sc = C.analyze_multitone(seg, al.fs, t.meta, pre, s["noise_psd"] if s else None)
            if s is None:
                sc["note"] = "no silence trial with these settings: IMD floor not removed"
        elif t.kind == "steps":
            sc = C.analyze_steps(seg, al.fs, t.meta, pre)
        else:
            ref = dsp.to_rate(t.reference, FS, al.fs)
            rec = seg[pre:pre + len(ref)]
            sc = C.analyze_program(rec, ref, al.fs, al.noise, s)
        results.append(TrialResult(t.name, t.kind, bi, sc, rec=seg[pre:pre + n], ref=ref, fs=al.fs,
                                   is_reference=t.is_reference, settings=t.settings))
    return results


def _spread(results):
    by = {}
    for r in results:
        if not r.is_reference or r.failed:
            continue
        for k, v in r.scores.items():
            if isinstance(v, (float, np.floating)) and np.isfinite(v):
                by.setdefault(f"{r.name}.{k}", []).append(float(v))
    out = {}
    for k, v in by.items():
        if len(v) >= 2:
            sd = float(np.std(v, ddof=1))
            out[k] = dict(mean=float(np.mean(v)), sd=sd, n=len(v), min_detectable=2.77 * sd,
                          weak=len(v) < 3)
    return out


def _json(o):
    if isinstance(o, dict):
        return {k: _json(v) for k, v in o.items() if not k.startswith("_")}
    if isinstance(o, (list, tuple)):
        return [_json(v) for v in o]
    if isinstance(o, np.ndarray):
        return [None if not np.isfinite(x) else float(x) for x in o.ravel()]
    if isinstance(o, (np.floating, float)):
        return None if not np.isfinite(o) else float(o)
    if isinstance(o, (np.integer, np.bool_)):
        return o.item()
    return o


# ------------------------------------------------------------------ raw data
def level_table(x, fs, step=0.5):
    """Band levels over time (dB re full scale, per step): 300-5k, 15.4-15.9k, 16-20k Hz."""
    n = int(step * fs)
    if len(x) < n:
        return []
    w, f = np.hanning(n), np.fft.rfftfreq(n, 1 / fs)
    def band(p, a, c):
        return float(10 * np.log10(p[(f >= a) & (f < c)].sum() + 1e-20))
    rows = []
    for i in range(0, len(x) - n + 1, n):
        p = np.abs(np.fft.rfft(x[i:i + n] * w)) ** 2 / n ** 2
        rows.append((i / fs, band(p, 300, 5000), band(p, 15400, 15900), band(p, 16000, 20000)))
    return rows


def _save_raw(d, bi, b, rec, fs):
    """Save the raw microphone recording, the exact stereo stream sent (and the stop stream) of one burst."""
    os.makedirs(d, exist_ok=True)
    base = os.path.join(d, f"raw_burst{bi:02d}")
    sf.write(base + "_mic.wav", np.asarray(rec, float), int(fs), subtype="FLOAT")
    sf.write(base + "_sent.wav", np.asarray(b.stereo, np.float32), FS, subtype="FLOAT")
    with open(base + "_levels.txt", "w") as fh:
        fh.write("t_s  300-5k_dB  15.4-15.9k_dB  16-20k_dB  (re full scale, 0.5 s steps)\n")
        for r in level_table(np.asarray(rec, float), fs):
            fh.write("%5.1f %9.1f %11.1f %9.1f\n" % r)


# ------------------------------------------------------------------ run
def run(trials, *, mode="offline", live=False, model=None, seed=0, results_dir=None, ref_repeats=3,
        ref_settings=None, budget_s=ARC_BUDGET_S, max_burst_s=B.MAX_BURST_S, final=False,
        lighter_restarted=False, hw=None, clock=None, verbose=True, save=True, noise_wait=None,
        room=None, prelude_s=B.PRELUDE_S):
    """Play trials through the arcs (mode="live", needs live=True) or through the offline arc model
    (mode="offline"), record, align, score.

    trials: list of Trial (build with sweep_trial, multitone_trial, silence_trial, steps_trial,
    program_trial, or Trial(name, kind, left, settings, reference=...)).
    model: offline only, model(x, fs, settings, fire, rng) -> pressure (see sim.py).
    ref_repeats: how many times the reference burst runs, in random positions. 0 turns it off.
    final: allow holdout clips (the final test; never use them for tuning).
    Returns RunResult. A rule that stops the run mid-way sets result.stopped and returns what was done."""
    from . import sim
    from .hw import SoundDeviceHardware
    out_root = results_dir or RESULTS_DIR
    clock = clock or getattr(hw, 'clock', None) or (FakeClock() if mode == 'offline' else Clock())
    trials = list(trials)
    for t in trials:
        t.settings.validate()
        if t.holdout and not final:
            raise ValueError(f"trial {t.name} uses a holdout clip; pass final=True only for the final test")
    if hw is None:
        if mode == "live":
            hw = SoundDeviceHardware(clock=clock)
        elif mode == "offline":
            hw = sim.SimHardware(model or sim.simple_arc_model, room=room, seed=seed, clock=clock)
        else:
            raise ValueError("mode must be 'offline' or 'live'")
    sim_mode = getattr(hw, "is_sim", False)
    if sim_mode and getattr(hw, 'clock', None) is None:
        hw.clock = clock
    rng = np.random.default_rng(seed)

    # plan: bursts of trials with equal settings, random order, reference bursts at random places
    groups = B.pack(trials, rng, max_burst_s)
    bursts = [g for g in groups]
    refs = []
    for _ in range(ref_repeats):
        rt = reference_trials(ref_settings)
        refs.append(rt)
    allb = bursts + refs
    order = list(rng.permutation(len(allb)))
    allb = [allb[i] for i in order]
    plan_arc = sum(B.burst_arc_s(g) for g in allb)
    if verbose:
        print(f"plan: {len(allb)} bursts ({len(refs)} reference), {sum(len(g) for g in allb)} trials, arc time {plan_arc:.1f} s, "
              f"seed {seed}, order {[ [t.name for t in g] for g in allb]}")

    ledger = Ledger(os.path.join(out_root, "arc_ledger.json") if not sim_mode else None, clock)
    if lighter_restarted:
        ledger.reset()
    safety = Safety(hw, clock, ledger, live=live, budget_s=budget_s)
    if live and not sim_mode and hasattr(hw, "ensure_connected") and not hw.usb_ports():
        status = hw.ensure_connected()     # a connection makes no sound; with USB present the preflight refuses first
        if verbose:
            print("bluetooth:", status)
    safety.preflight(plan_arc)             # refuses here, before any file or sound
    res = RunResult(seed=seed, order=[[t.name for t in g] for g in allb])
    done, seq = [], int(rng.integers(0, 256))
    marker = LIVE_MARKER if not sim_mode else None
    run_dir = os.path.join(out_root, "runs", time.strftime("%Y%m%d_%H%M%S") + f"_s{seed}") if save else None
    try:
        if marker:
            os.makedirs(os.path.dirname(marker), exist_ok=True)
            open(marker, "w").write(f"live run pid {os.getpid()} started {time.ctime()}\n")
            wait = True if noise_wait is None else noise_wait
        else:
            wait = bool(noise_wait)
        if wait:
            info = wait_for_quiet(hw, clock)
            res.noise_info = info
            res.noisy = not info["settled"]
            if verbose:
                print(f"room noise {info['start_db']:.1f} -> {info['end_db']:.1f} dB re FS, "
                      f"{'steady' if info['settled'] else 'NOT steady: run marked noisy'} after {info['waited_s']:.0f} s")
        safety.announce()
        for bi, g in enumerate(allb):
            b = B.build_burst(g, seq, prelude_s)
            seq = b.seq_next
            played = False
            try:
                safety.before_burst(b.arc_s)
                played = True
                rec, fs, under = hw.play_record(b.stereo, B.LEAD_NOISE_S, B.TAIL_REC_S, safety.abort_check, b.stop_stereo) \
                    if not sim_mode else hw.play_record(b.stereo, B.LEAD_NOISE_S, B.TAIL_REC_S, safety.abort_check)
            except KeyboardInterrupt:
                if played: safety.after_abort(b.arc_s)
                res.stopped = "ctrl_c"
                if verbose: print("STOP: Ctrl-C; stop frames sent, arc time counted in full")
                break
            except SafetyStop as e:
                if played:
                    safety.after_abort(b.arc_s)
                res.stopped = e.reason
                if verbose: print("STOP:", e)
                break
            if run_dir:                                  # raw data first, also when no arc sound is found
                _save_raw(run_dir, bi, b, rec, fs)
            al = B.align(rec, fs, b)
            done.append((b, al))
            if verbose:
                print(f"burst {bi + 1}/{len(allb)} [{', '.join(t.name for t in g)}] arc {b.arc_s:.1f} s | run {safety.run_arc_s + b.arc_s:.1f} s | "
                      f"ledger {ledger.arc_s + b.arc_s:.1f}/{budget_s:.0f} s | " +
                      (f"delay {al.delay_s:.4f} s drift {al.drift_ppm:+.1f} ppm psr {al.psr_head:.0f}" if al.ok else f"NO ARC SOUND ({al.note})"))
            try:
                safety.after_burst(b.arc_s, al.ok)
            except SafetyStop as e:
                res.stopped = e.reason
                if verbose: print("STOP:", e)
                break
    finally:
        if marker and os.path.exists(marker):
            os.remove(marker)
    res.arc_time_s = safety.run_arc_s
    res.ledger_arc_s = ledger.arc_s
    res.alignments = [dict(ok=al.ok, delay_s=al.delay_s, drift_ppm=al.drift_ppm, psr=al.psr_head) for _, al in done]
    fs = getattr(hw, "fs_rec", 48000)
    res.trials = _score_bursts(done, fs)
    res.reference_spread = _spread(res.trials)
    if verbose:
        print(f"arc time used: {res.arc_time_s:.1f} s this run, {res.ledger_arc_s:.1f} s since the lighter restarted "
              f"(tool limit {budget_s:.0f} s, firmware limit 180 s)" + (f"; STOPPED: {res.stopped}" if res.stopped else "")
              + ("; NOISY room" if res.noisy else ""))
    if save and done:
        d = run_dir
        os.makedirs(d, exist_ok=True)
        for r in res.trials:
            if r.rec is not None:
                sf.write(os.path.join(d, f"{r.name}_b{r.burst}.wav"), r.rec, r.fs, subtype="FLOAT")
        json.dump(_json(dict(seed=seed, order=res.order, arc_time_s=res.arc_time_s, stopped=res.stopped, noisy=res.noisy,
                             noise_info=res.noise_info, alignments=res.alignments, reference_spread=res.reference_spread,
                             trials=[dict(name=r.name, kind=r.kind, burst=r.burst, failed=r.failed, scores=r.scores)
                                     for r in res.trials])), open(os.path.join(d, "results.json"), "w"), indent=1)
        res.out_dir = d
    return res
