"""Session 2b: today's sound against the keep-alive algorithm on real development clips.  At most 60 s of arc.

  budget only :  python session2b_music.py --plan
  live        :  python session2b_music.py --mode live --live --no-prompt --out DIR
  again       :  python session2b_music.py --analyze DIR

  a_today  firmware chain, 28 / 17 %, one value per period            b_half   the same, half-period sampling only
  c_new    keepalive.render, 32 / 13 %, half-period sampling          d_equal  the same algorithm, base 28 %, average drive power of a
Every burst plays both clips with one variant; every variant has one burst in each half of the run (seed 513 gives this balance).
"""
import argparse
import json
import os
import sys

import numpy as np
import scipy.signal as sg

import algo
import arcsim as A
import common_session as cs
import keepalive as K
import score2
import slip
from common_session import bench, Settings, Trial, FS, dsp
from soundbench import scores as C, signals as SG
from soundbench.sim import RoomParams

DEV = ["real_violin", "real_piano", "real_voice", "real_band"]
VAR = ["a_today", "b_half", "c_new", "d_equal"]
SET = dict(a_today=Settings(), b_half=Settings(param_b=1), c_new=Settings(raw=True, base_duty_pct=32.0, depth_pct=13.0, param_b=1),
           d_equal=Settings(raw=True, base_duty_pct=28.0, depth_pct=17.0, param_b=1))
DRIVE = dict(c_new=1.5, d_equal=0.0)
MAXB = 8.0
SHOW = [("level", "loudness of what follows the source, dB(A)", 1), ("clean", "clean below 10 kHz, dB", 1), ("clean_heard", "same, error over 15 dB under music only", 1),
        ("image", "images 10-20 kHz against music, dB", -1), ("line", "15.6 kHz line against music, dB", -1), ("out_pct", "time without any arc, %", -1),
        ("bark", "tool: Bark distance, dB", -1), ("bark_eq", "tool: same after a fixed EQ, dB", -1), ("combined", "tool: combined score", 1), ("loud_lu", "tool: loudness gain, LU", 1)]


def excerpt(name, dur):
    x = np.asarray(SG.clip(name), float)
    n = int(dur * FS)
    i = max(range(0, len(x) - n, FS // 2), key=lambda i: np.mean(x[i:i + n] ** 2))
    s = x[i:i + n] - np.mean(x[i:i + n])
    m = int(0.01 * FS)
    s[:m] *= np.linspace(0, 1, m)
    s[-m:] *= np.linspace(1, 0, m)
    return s


def left_of(v, x):
    if v in ("a_today", "b_half"):
        return x
    s = SET[v]
    return K.render(x, s.base_duty_pct, s.depth_pct, DRIVE[v])[0]


def drive_power(v, x):
    """mean of width squared: the energy the coils take from the battery, relative"""
    s = SET[v]
    l = np.clip(algo.legacy(x), -1, 1) if not s.raw else left_of(v, x)
    return float(np.mean(A.from_settings(l, s) ** 2))


def fire(out, trials, items, args):
    cs.patch_scorer(full=False)
    os.makedirs(out, exist_ok=True)
    np.savez_compressed(os.path.join(out, "stimuli.npz"), **{t.name: t.left for t in trials}, **{"ref__" + i["clip"]: i["ref"] for i in items})
    man = dict(args=vars(args), runs=[], items=[{k: v for k, v in i.items() if k not in ("ref", "left")} for i in items])
    json.dump(man, open(os.path.join(out, "manifest.json"), "w"), indent=1)
    res = bench.run(trials, mode=args.mode, live=args.live, seed=args.seed, ref_repeats=0, max_burst_s=MAXB,
                    lighter_restarted=args.lighter_restarted, room=RoomParams(noise_dbfs=-75.0, reflections_db=-36.0))
    man["runs"].append(dict(run_dir=res.out_dir, arc_s=res.arc_time_s, stopped=res.stopped, order=res.order))
    json.dump(man, open(os.path.join(out, "manifest.json"), "w"), indent=1)
    if res.stopped:
        print("STOPPED (%s): the analysis uses the bursts that exist" % res.stopped)


def cut(mic, fs, sent, start, left, ref):
    """recording of one trial on the grid of the source.  The audio buffer can slip in the first 0.6 s of a burst: the delay is tracked and only
    the part after the last slip is used.  Returns recording, first good sample, delay"""
    n = int(len(left) / FS * fs)
    a = int(start / FS * fs)
    seg = np.zeros_like(sent)
    seg[start:start + len(left)] = sent[start:start + len(left)]
    t = slip.track(mic, seg, fs, win=0.25, hop=0.05)
    t = t[(t[:, 0] >= start / FS - 0.05) & (t[:, 2] > 6)]
    if len(t) < 5:
        return None
    d = np.median(t[len(t) // 2:, 1])
    bad = t[abs(t[:, 1] - d) > 0.002, 0]
    good = max(0.0, (bad[bad < np.median(t[:, 0])].max() + 0.25 - start / FS) if np.any(bad < np.median(t[:, 0])) else 0.0)
    i = int(round((start / FS + d) * fs))
    return mic[i:i + n], int(good * fs), d


def analyze(out, args):
    import glob
    import soundfile as sf
    man = json.load(open(os.path.join(out, "manifest.json")))
    z = np.load(os.path.join(out, "stimuli.npz"))
    it = {i["name"]: i for i in man["items"]}
    rows, recs = [], {}
    for r in man["runs"]:
        for b, names in enumerate(r["order"]):
            p = os.path.join(r["run_dir"], "raw_burst%02d_" % b)
            if not glob.glob(p + "mic.wav"):
                continue
            mic, fs = sf.read(p + "mic.wav")
            sent, _ = sf.read(p + "sent.wav")
            noise = mic[int(0.3 * fs):int(1.8 * fs)]
            hp = sg.butter(4, 5000, "high", fs=fs, output="sos")
            env = lambda y: np.sqrt(sg.sosfiltfilt(sg.butter(2, 1500, fs=fs, output="sos"), sg.sosfiltfilt(hp, y) ** 2).clip(0))
            for n in names:
                i = it[n]
                left, ref = z[n], z["ref__" + i["clip"]]
                start = int(np.argmax(sg.fftconvolve(sent[:, 0], left[::-1], "valid")))
                c = cut(mic, fs, sent[:, 0], start, left, ref)
                if c is None:
                    print("  %s: no arc sound found" % n)
                    continue
                y, g, d = c
                r48 = dsp.to_rate(ref, FS, fs)[:len(y)]
                s = score2.score(dsp.to_rate(r48[g:], fs, FS), y[g:], fs)
                t = C.analyze_program(y[g:], r48[g:], fs, noise, None)
                e = env(y[g:])
                sc = {k: s[k] for k in ("level", "clean", "clean_heard", "image", "line")}
                sc.update(out_pct=100 * float(np.mean(e < 3e-4)), bark=t["bark_dist_db"], bark_eq=t["bark_dist_eq_db"], combined=t["combined"], loud_lu=t["loudness_gain_lu"])
                rows.append(dict(name=n, var=i["var"], clip=i["clip"], burst=b, used_s=(len(y) - g) / fs, delay=float(d), scores={k: float(v) for k, v in sc.items()}))
                recs[n] = (y, fs)
                cs.save_wav(os.path.join(out, "recs", n + ".wav"), y, fs)
    if not rows:
        print("nothing to analyse")
        return
    clips = sorted({r["clip"] for r in rows})
    get = lambda v, c, k: [r["scores"][k] for r in rows if r["var"] == v and r["clip"] == c]
    print("\nSESSION 2b: %d recordings; seconds used of each: %.1f to %.1f" % (len(rows), min(r["used_s"] for r in rows), max(r["used_s"] for r in rows)))
    print("  %-44s" % "mean of both clips (+ = higher is better)" + "".join("%9s" % v for v in VAR) + "    sd   min diff")
    res = {}
    for k, lab, good in SHOW:
        dev = [np.array(get(v, c, k)) - np.mean(get(v, c, k)) for v in VAR for c in clips if len(get(v, c, k)) > 1]
        dof = sum(len(x) - 1 for x in dev)
        sd = np.sqrt(sum(np.sum(x ** 2) for x in dev) / dof) if dof else np.nan
        m = [np.mean([np.mean(get(v, c, k)) for c in clips if get(v, c, k)] or [np.nan]) for v in VAR]
        n = np.median([len(get(v, c, k)) for v in VAR for c in clips]) * len(clips)
        md = 2.77 * sd / np.sqrt(n)
        res[k] = dict(mean=dict(zip(VAR, m)), sd=sd, min_diff=md, per_clip={v: {c: get(v, c, k) for c in clips} for v in VAR})
        print("  %-44s" % (lab + (" (+)" if good > 0 else " (-)")) + "".join("%9.2f" % x for x in m) + "%7.2f %8.2f" % (sd, md))
    print("\n  AGAINST a_today (inside = the difference is smaller than the repeat spread allows)")
    for k, lab, good in SHOW:
        m = res[k]["mean"]
        t = []
        for v in VAR[1:]:
            df = m[v] - m["a_today"]
            per = [np.mean(get(v, c, k)) - np.mean(get("a_today", c, k)) for c in clips if get(v, c, k) and get("a_today", c, k)]
            w = "inside" if not abs(df) > res[k]["min_diff"] else ("better" if df * good > 0 else "WORSE")
            if w != "inside" and min(per) * max(per) < 0:
                w += ", clips disagree"
            t.append("%s %+.1f %s" % (v[0], df, w))
        print("  %-44s %s" % (lab, " | ".join(t)))
    pw = {v: np.mean([i["power"] for i in man["items"] if i["var"] == v]) for v in VAR}
    print("  average drive power against a: " + "  ".join("%s %+.0f %%" % (v, 100 * (pw[v] / pw["a_today"] - 1)) for v in VAR))
    # listening files, all variants of a clip at the same loudness
    ld = os.path.join(out, "listen")
    ks = dsp.k_weight_sos(48000)
    lv = lambda y: np.sqrt(np.mean(sg.sosfilt(ks, y) ** 2))
    for c in clips:
        ref = dsp.to_rate(z["ref__" + c], FS, 48000)
        parts = [ref / lv(ref)]
        for v in VAR:
            n = [r["name"] for r in rows if r["var"] == v and r["clip"] == c]
            if n:
                y = sg.sosfiltfilt(sg.butter(2, 120, "high", fs=48000, output="sos"), recs[n[-1]][0])
                parts.append(y / lv(y))
                cs.save_wav(os.path.join(ld, "%s_%s.wav" % (c, v)), 0.08 * parts[-1], 48000)
        gap = np.zeros(24000)
        cs.save_wav(os.path.join(ld, "%s_ALL_source_a_b_c_d.wav" % c), 0.08 * np.concatenate([q for p in parts for q in (p, gap)]), 48000)
    print("\n  listening files (same loudness):", ld)
    json.dump(dict(rows=rows, summary=res, power=pw), open(os.path.join(out, "analysis.json"), "w"), indent=1, default=float)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=["live"])
    ap.add_argument("--live", action="store_true")
    ap.add_argument("--lighter-restarted", action="store_true")
    ap.add_argument("--no-prompt", action="store_true")
    ap.add_argument("--plan", action="store_true")
    ap.add_argument("--out", default=None)
    ap.add_argument("--analyze", default=None)
    ap.add_argument("--clips", default="real_voice,real_band")
    ap.add_argument("--dur", type=float, default=2.4)
    ap.add_argument("--repeats", type=int, default=2)
    ap.add_argument("--seed", type=int, default=513)
    ap.add_argument("--max-arc", type=float, default=60.0)
    args = ap.parse_args(argv)
    if args.analyze:
        analyze(args.analyze, args)
        return 0
    clips = args.clips.split(",")
    if [c for c in clips if c not in DEV]:
        sys.exit("refused: only development clips")
    items = []
    for c in clips:
        x = excerpt(c, args.dur)
        for v in VAR:
            l, pw = left_of(v, x), drive_power(v, x)
            items += [dict(name="%s__%s__r%d" % (c, v, r), clip=c, var=v, rep=r, power=pw, left=l, ref=x) for r in range(args.repeats)]
    items = [items[i] for i in np.random.default_rng(args.seed).permutation(len(items))]
    trials = [Trial(i["name"], "custom", i["left"], SET[i["var"]], reference=i["ref"]) for i in items]
    groups, arcs, wall = cs.plan_arcs(trials, args.seed, MAXB)
    cs.print_budget([("2b", "music, 4 variants x %d clips x %d" % (len(clips), args.repeats), len(trials), len(groups), sum(arcs), wall)], args.max_arc)
    print("  drive power against a: " + "  ".join("%s %+.0f %%" % (v, 100 * (np.mean([i["power"] for i in items if i["var"] == v]) / np.mean([i["power"] for i in items if i["var"] == "a_today"]) - 1)) for v in VAR))
    if args.plan:
        return 0
    if args.mode != "live":
        sys.exit("nothing to do: use --plan, --analyze DIR or --mode live --live")
    out = cs.new_out("session2b", args.out)
    print("session directory:", out)
    cs.confirm_live(args)
    fire(out, trials, items, args)
    analyze(out, args)
    return 0


if __name__ == "__main__":
    sys.exit(main())
