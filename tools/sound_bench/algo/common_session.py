"""Shared helpers for session2b_music.py and session2c_loud.py.  Imports soundbench; edits nothing there."""
import json
import os
import sys
import time

import numpy as np
import soundfile as sf

import modelbridge as mb                      # puts soundbench on sys.path
from soundbench import bench
from soundbench import burst as B
from soundbench import dsp
from soundbench.config import RESULTS_DIR, ARC_TOTAL_LIMIT_S, BURST_LIMIT_S
from soundbench.protocol import Settings, FS
from soundbench.burst import Trial

OUT_ROOT = os.path.join(RESULTS_DIR, "algo_sessions")


def minimal_score(done, fs):
    """Aligned recording of every trial, no scores.  Analysis is ours and runs again on saved data."""
    out = []
    for bi, (b, al) in enumerate(done):
        for k, t in enumerate(b.trials):
            if al is None or not al.ok:
                out.append(bench.TrialResult(t.name, t.kind, bi, {}, failed=(al.note if al else "not played") or "no arc sound",
                                             settings=t.settings))
                continue
            a = b.starts[k] / FS - 0.05
            seg = al.seg(a, b.starts[k] / FS + t.seconds + B.GAP_S - 0.03)
            pre = int(round(b.starts[k] / FS * al.fs)) - int(round(a * al.fs))
            n = int(t.seconds * al.fs)
            out.append(bench.TrialResult(t.name, t.kind, bi, {}, rec=seg[pre:pre + n],
                                         ref=dsp.to_rate(t.reference, FS, al.fs), fs=al.fs, settings=t.settings))
    return out


def patch_scorer(full):
    """full=False: only aligned recordings.  full=True: the tool's scores, and the plain recordings if scoring fails."""
    orig = bench._score_bursts

    def safe(done, fs):
        if not full:
            return minimal_score(done, fs)
        try:
            return orig(done, fs)
        except Exception as e:                      # raw data is already on disk; keep going
            print("WARNING: tool scoring failed (%r); keeping aligned recordings only" % (e,))
            return minimal_score(done, fs)
    bench._score_bursts = safe


def plan_arcs(trials, seed, max_burst=B.MAX_BURST_S):
    """what run() will do with these trials: list of bursts, arc seconds, wall seconds incl. rests"""
    rng = np.random.default_rng(seed)
    groups = B.pack(trials, rng, max_burst)
    arcs = [B.burst_arc_s(g) for g in groups]
    wall = sum(B.PRELUDE_S + a + B.LEAD_NOISE_S + B.TAIL_REC_S + max(a, 3.0) + 1.0 for a in arcs)
    return groups, arcs, wall


def print_budget(rows, cap, ledger_used=0.0):
    """rows: (tier, label, n_trials, bursts, arc_s, wall_s)"""
    print("\nARC BUDGET (tool estimate: upper bound, includes start frames, chirps, gaps, stop frame)")
    print("  %-6s %-34s %7s %7s %8s %9s" % ("tier", "what", "trials", "bursts", "arc s", "wall min"))
    tot = 0.0
    for t, lab, n, nb, a, w in rows:
        tot += a
        print("  %-6s %-34s %7d %7d %8.1f %9.1f   cumulative %.1f s" % (t, lab[:34], n, nb, a, w / 60, tot))
    print("  total %.1f s of %.0f s asked; firmware lock at %.0f s (already used since restart: %.1f s -> %.1f s after this)" % (
        tot, cap, ARC_TOTAL_LIMIT_S, ledger_used, ledger_used + tot))
    print("  rules: a burst lasts at most %.0f s (tool plans %.0f s), the rest after a burst is as long as the burst (at least 3 s)" % (
        BURST_LIMIT_S, B.MAX_BURST_S))
    assert tot <= cap + 1e-6, "plan above the cap"
    return tot


def save_wav(path, x, fs):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    sf.write(path, np.asarray(x, float), int(fs), subtype="FLOAT")


def settings_dict(s):
    return {k: getattr(s, k) for k in ("carrier_hz", "base_duty_pct", "depth_pct", "min_duty_pct", "raw", "algo", "param_a", "param_b")}


def new_out(prefix, given=None):
    d = given or os.path.join(OUT_ROOT, time.strftime(prefix + "_%Y%m%d_%H%M%S"))
    os.makedirs(d, exist_ok=True)
    return d


def confirm_live(args):
    if args.mode == "live" and sys.stdin.isatty() and not args.no_prompt:
        input("\nLIVE: the arcs will fire. Press Enter when the user is ready (Ctrl-C to cancel) ")
