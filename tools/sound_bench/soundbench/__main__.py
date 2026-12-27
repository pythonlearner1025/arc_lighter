import argparse, glob, json, os, subprocess, sys
import numpy as np
from . import bench, signals as S, scores as C
from .config import RESULTS_DIR, USB_GLOB, DEVICE_NAME
from .protocol import Settings


def _print_run(res):
    print("\n" + res.table())
    if res.reference_spread:
        print("\nrepeatability of the reference trials (min_detectable = 2.77 sd, 95 % for a difference of two runs):")
        for k, v in sorted(res.reference_spread.items()):
            if k.split(".", 1)[1] in bench._SHOW:
                print(f"  {k:<34} mean {v['mean']:9.3g} sd {v['sd']:7.3g} n {v['n']}  min_detectable {v['min_detectable']:.3g}" + ("  (n<3: weak)" if v["weak"] else ""))
    print("\nunits: see scores.SCORE_INFO; every mic number is a comparison value (mic and room are uncalibrated).")
    if res.out_dir:
        print("saved:", res.out_dir)


def main(argv=None):
    ap = argparse.ArgumentParser(prog="soundbench")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("devices", help="list audio devices and USB ports (opens no audio)")
    c = sub.add_parser("clips", help="list clips; --write DIR renders wav files")
    c.add_argument("--write")
    for name in ("offline", "live"):
        p = sub.add_parser(name)
        p.add_argument("--suite", choices=["standard", "holdout", "reference"], default="standard")
        p.add_argument("--seed", type=int, default=0)
        p.add_argument("--ref-repeats", type=int, default=3)
        p.add_argument("--final", action="store_true", help="allow holdout clips (final test only)")
        p.add_argument("--results-dir", default=None)
        if name == "live":
            p.add_argument("--live", action="store_true", help="required: the arcs will fire")
            p.add_argument("--lighter-restarted", action="store_true", help="reset the arc time ledger")
            p.add_argument("--budget", type=float, default=170.0)
    sub.add_parser("selftest", help="run all tests in parallel")
    a = ap.parse_args(argv)

    if a.cmd == "devices":
        import sounddevice as sd
        for i, d in enumerate(sd.query_devices()):
            print(i, d["name"], f"in {d['max_input_channels']} out {d['max_output_channels']}")
        print("USB ports:", glob.glob(USB_GLOB) or "none")
        return 0
    if a.cmd == "clips":
        for r in S.clip_table():
            print(r["name"], r["split"], r["kind"], r["seconds"], "s |", r["description"], "|", r["licence"], "|", r["source"])
        from . import bench
        for synth in (False, True):
            try:
                bench.standard_suite(synthetic=synth); bench.holdout_suite(synthetic=synth)
            except FileNotFoundError as e:
                print("real clips missing:", e)
        if a.write:
            import soundfile as sf
            os.makedirs(a.write, exist_ok=True)
            for k in S.CLIPS:
                sf.write(os.path.join(a.write, k + ".wav"), S.clip(k), S.FS)
        return 0
    if a.cmd == "selftest":
        here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        files = sorted(glob.glob(os.path.join(here, "tests", "test_*.py")))
        ps = [(f, subprocess.Popen([sys.executable, f], cwd=here, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)) for f in files]
        bad = 0
        for f, p in ps:
            out = p.communicate()[0]
            print(f"--- {os.path.basename(f)} exit {p.returncode}\n{out.strip()[-1500:]}")
            bad += p.returncode != 0
        return 1 if bad else 0

    kw = dict(seed=a.seed, ref_repeats=a.ref_repeats, final=a.final, results_dir=a.results_dir)
    if a.suite == "reference":
        trials, kw["ref_repeats"] = [], max(a.ref_repeats, 1)
    else:
        trials = bench.standard_suite() if a.suite == "standard" else bench.holdout_suite()
    if a.suite == "holdout":
        kw["final"] = True
    from .safety import SafetyRefusal
    if a.cmd == "live":
        try:
            res = bench.run(trials, mode="live", live=a.live, lighter_restarted=a.lighter_restarted, budget_s=a.budget, **kw)
        except SafetyRefusal as e:
            print(e)
            return 2
    else:
        res = bench.run(trials, mode="offline", **kw)
    _print_run(res)
    return 1 if res.stopped else 0


if __name__ == "__main__":
    sys.exit(main())
