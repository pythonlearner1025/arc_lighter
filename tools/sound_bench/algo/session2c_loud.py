"""Session 2c: b (today's chain, half-period sampling) against e (loud.py), 44.2 s of arc.  Same base 28 % and depth 17 % for both.

  budget only :  python session2c_loud.py --plan
  offline test:  python session2c_loud.py --out DIR            (noisy.py: measured curve, response and noise)
  live        :  python session2c_loud.py --mode live --live --no-prompt --out DIR
  again       :  python session2c_loud.py --analyze DIR
Six bursts, each with both clips and one variant; three repeats of each variant, one in each third of the run."""
import argparse
import glob
import json
import os
import sys

import numpy as np
import scipy.signal as sg
import soundfile as sf

import algo
import common_session as cs
import loud
import noisy as N
import session2b_music as S2
from common_session import bench, Settings, Trial, FS, dsp
from soundbench import scores as C
from soundbench.sim import RoomParams

VAR = ["b_half", "e_loud"]
SET = dict(b_half=Settings(param_b=1), e_loud=Settings(raw=True, base_duty_pct=28.0, depth_pct=17.0, param_b=1))
SEED = 1                                  # order b e e b b e; which clip comes first is balanced
SHOW = [("level", "loudness of what follows the source, dB(A)", 1), ("clean", "clean below 10 kHz, room noise included, dB", 1), ("clean_arc", "clean, room noise taken off, dB", 1),
        ("dist", "error without the room, dB(A)", -1), ("image", "images 10-20 kHz against music, dB", -1), ("line", "15.6 kHz line against music, dB", -1),
        ("bark", "tool: Bark distance, dB", -1), ("combined", "tool: combined score", 1), ("loud_lu", "tool: loudness gain, LU", 1)]


def left_of(v, x):
    return x if v == "b_half" else loud.render(x)


def fire(out, trials, items, args):
    cs.patch_scorer(full=False)
    os.makedirs(out, exist_ok=True)
    np.savez_compressed(os.path.join(out, "stimuli.npz"), **{t.name: t.left for t in trials}, **{"ref__" + i["clip"]: i["ref"] for i in items})
    man = dict(args=vars(args), runs=[], items=[{k: v for k, v in i.items() if k not in ("ref", "left")} for i in items])
    json.dump(man, open(os.path.join(out, "manifest.json"), "w"), indent=1)

    def model(x, fs, settings, fire_, r):
        import arcsim as A
        l = sg.resample_poly(x, 147, 160)
        if not settings.raw:
            l = np.clip(algo.legacy(l), -1, 1)
        m = N.load()
        y = N.sound(A.from_settings(l, settings, frac=True))
        y = sg.resample_poly(y + N.noise(np.maximum(m["arc"] - m["room"], 0), len(y), r), 160, 147)
        return np.pad(y, (0, max(0, len(x) - len(y))))[:len(x)] * fire_ * args.sim_gain
    res = bench.run(trials, mode=args.mode, live=args.live, model=model if args.mode == "offline" else None, seed=args.seed, ref_repeats=0, max_burst_s=S2.MAXB,
                    lighter_restarted=args.lighter_restarted, room=RoomParams(noise_dbfs=-75.0, reflections_db=-36.0))
    man["runs"].append(dict(run_dir=res.out_dir, arc_s=res.arc_time_s, stopped=res.stopped, order=res.order))
    json.dump(man, open(os.path.join(out, "manifest.json"), "w"), indent=1)
    if res.stopped:
        print("STOPPED (%s): the analysis uses the bursts that exist" % res.stopped)


def measure(ref, y, fs, room, pre):
    """scores of one recording.  Steps of 0.2 s with a loud event (error 6 dB over the median in the low or middle band) are left out."""
    s = N.score2.score(ref, y, fs)
    r = N.Session.r44(y, fs)
    r = N.shift(r, N.finelag(ref, r))
    Y = N.st(r[:len(ref)])
    Q = N.follow(ref, Y)
    k = (N.f >= 200) & (N.f < 10000)
    w, n, K = N.WA[:, None], Y.shape[1], max(4, int(.2 * N.F0 / N.score2.H))
    E, bad = w * abs(Y - Q) ** 2, np.zeros(Y.shape[1], bool)
    for lo, hi in ((200, 1000), (1000, 3000)):
        q = (N.f >= lo) & (N.f < hi)
        t = np.array([E[q][:, j:j + K].mean(1).sum() for j in range(0, n, K)])
        for j in np.flatnonzero(t > 4 * np.median(t)):
            bad[j * K:(j + 1) * K] = True
    g = ~bad
    sig, err = np.mean(np.sum((w * abs(Q) ** 2)[k], 0)[g]), np.mean(np.sum(E[k], 0)[g])
    rm = np.sum((N.WA * room)[k])
    db = lambda x: float(10 * np.log10(max(x, 1e-12)))
    t = C.analyze_program(y, dsp.to_rate(ref, FS, fs)[:len(y)], fs, pre, None)
    return dict(level=db(sig), clean=db(sig / err), clean_arc=db(sig / max(err - rm, 1e-3 * err)), dist=db(err - rm), image=s["image"], line=s["line"],
                bark=t["bark_dist_db"], combined=t["combined"], loud_lu=t["loudness_gain_lu"]), float(bad.mean())


def analyze(out):
    man = json.load(open(os.path.join(out, "manifest.json")))
    z, it, bursts, q, rows, recs = np.load(os.path.join(out, "stimuli.npz")), {i["name"]: i for i in man["items"]}, [], [], [], {}
    for r in man["runs"]:
        for b, names in enumerate(r["order"]):
            p = os.path.join(r["run_dir"], "raw_burst%02d_" % b)
            if glob.glob(p + "mic.wav"):
                mic, fs = sf.read(p + "mic.wav")
                bursts.append((b, names, mic, sf.read(p + "sent.wav")[0]))
                q += [np.mean(abs(N.st(N.Session.r44(mic[i:i + int(1.2 * fs)], fs))) ** 2, 1) for i in (int(.3 * fs), len(mic) - int(1.2 * fs))]
    room = np.median(q, 0)
    k = (N.f >= 200) & (N.f < 10000)
    lv = [10 * np.log10(np.sum((N.WA * x)[k])) for x in q]
    print("\nSESSION 2c: room %.1f dB(A) 200-10000 Hz, single windows %.1f to %.1f" % (10 * np.log10(np.sum((N.WA * room)[k])), min(lv), max(lv)))
    for b, names, mic, sent in bursts:
        for n in names:
            ref, start = z["ref__" + it[n]["clip"]] * 1.0, int(np.argmax(sg.fftconvolve(sent[:, 0], z[n][::-1], "valid")))
            c = S2.cut(mic, fs, sent[:, 0], start, z[n], ref)
            if c is None:
                print("  %s: no arc sound found" % n)
                continue
            y, g, d = c
            m, bad = measure(ref, y, fs, room, mic[int(.3 * fs):int(1.8 * fs)])
            rows.append(dict(name=n, var=it[n]["var"], clip=it[n]["clip"], burst=b, used_s=(len(y) - g) / fs, delay=float(d), left_out=bad, scores=m))
            recs[n] = y
            cs.save_wav(os.path.join(out, "recs", n + ".wav"), y, fs)
            print("  burst %d %-24s peak %.2f, left out %2.0f %%, level %.1f clean %.1f without room %.1f" % (b, n, abs(y).max(), 100 * bad, m["level"], m["clean"], m["clean_arc"]) + (", BUFFER SLIP at %.2f s" % (g / fs) if g else ""))
    clips = sorted({r["clip"] for r in rows})
    get = lambda v, c, s: np.array([r["scores"][s] for r in rows if r["var"] == v and r["clip"] == c])
    res = {}
    print("\n  %-46s %8s %8s   e - b  +- 95 %%   by clip %s" % ("mean of the clips (+ = higher is better)", *VAR, " ".join(c[5:] for c in clips)))
    from scipy.stats import t as tq
    for s, lab, good in SHOW:
        a = {(v, c): get(v, c, s) for v in VAR for c in clips}
        dof = sum(len(x) - 1 for x in a.values())
        sd = np.sqrt(sum(np.sum((x - x.mean()) ** 2) for x in a.values()) / dof) if dof > 0 else np.nan
        d = [a[VAR[1], c].mean() - a[VAR[0], c].mean() for c in clips]
        ci = tq.ppf(.975, dof) * sd * np.sqrt(sum(1 / len(x) for x in a.values())) / len(clips) if dof > 0 else np.nan
        m = [np.mean([a[v, c].mean() for c in clips]) for v in VAR]
        w = "inside the noise" if not abs(np.mean(d)) > ci else ("BETTER" if np.mean(d) * good > 0 else "WORSE")
        res[s] = dict(b=m[0], e=m[1], diff=float(np.mean(d)), ci=float(ci), by_clip=dict(zip(clips, map(float, d))))
        print("  %-46s %8.2f %8.2f  %+5.2f  %5.2f   %s  %s" % (lab + (" (+)" if good > 0 else " (-)"), *m, np.mean(d), ci, " ".join("%+5.2f" % x for x in d), w))
    ld, ks = os.path.join(out, "listen"), dsp.k_weight_sos(48000)
    hp = lambda y: sg.sosfiltfilt(sg.butter(2, 120, "high", fs=48000, output="sos"), y)
    lvl = lambda y: np.sqrt(np.mean(sg.sosfilt(ks, y) ** 2))
    for c in clips:
        y = {v: hp(recs[[r["name"] for r in rows if r["var"] == v and r["clip"] == c][-1]]) for v in VAR}
        ref, gap = dsp.to_rate(z["ref__" + c] * 1.0, FS, 48000), np.zeros(24000)
        g = 0.08 / lvl(y[VAR[0]])
        cs.save_wav(os.path.join(ld, "%s_source_b_e_same_loudness.wav" % c), np.concatenate([ref / lvl(ref) * .08, gap] + [q for v in VAR for q in (y[v] / lvl(y[v]) * .08, gap)]), 48000)
        cs.save_wav(os.path.join(ld, "%s_b_e_real_loudness.wav" % c), np.concatenate([q for v in VAR for q in (y[v] * g, gap)]), 48000)
    print("\n  listening files:", ld)
    json.dump(dict(rows=rows, summary=res), open(os.path.join(out, "analysis.json"), "w"), indent=1, default=float)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=["offline", "live"], default="offline")
    for o in ("live", "lighter-restarted", "no-prompt", "plan"):
        ap.add_argument("--" + o, action="store_true")
    ap.add_argument("--out")
    ap.add_argument("--analyze")
    ap.add_argument("--clips", default="real_voice,real_band")
    ap.add_argument("--repeats", type=int, default=3)
    ap.add_argument("--seed", type=int, default=SEED)
    ap.add_argument("--max-arc", type=float, default=45.0)
    ap.add_argument("--sim-gain", type=float, default=1.0, help=argparse.SUPPRESS)
    args = ap.parse_args(argv)
    if args.analyze:
        return analyze(args.analyze)
    clips = args.clips.split(",")
    if [c for c in clips if c not in S2.DEV]:
        sys.exit("refused: only development clips")
    items = []
    for c in clips:
        x = S2.excerpt(c, 2.4)
        items += [dict(name="%s__%s__r%d" % (c, v, r), clip=c, var=v, rep=r, left=left_of(v, x), ref=x) for v in VAR for r in range(args.repeats)]
    items = [items[i] for i in np.random.default_rng(args.seed).permutation(len(items))]
    trials = [Trial(i["name"], "custom", i["left"], SET[i["var"]], reference=i["ref"]) for i in items]
    groups, arcs, wall = cs.plan_arcs(trials, args.seed, S2.MAXB)
    cs.print_budget([("2c", "b against e, %d clips x %d" % (len(clips), args.repeats), len(trials), len(groups), sum(arcs), wall)], args.max_arc)
    if args.plan:
        return
    out = cs.new_out("session2c", args.out)
    print("session directory:", out)
    cs.confirm_live(args)
    fire(out, trials, items, args)
    analyze(out)


if __name__ == "__main__":
    sys.exit(main())
