"""Tiny test runner: runs every function named t_* in the calling module, prints, exits non-zero on failure."""
import os, sys, time, traceback
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def main(mod_globals):
    bad, t0 = 0, time.time()
    for name, fn in list(mod_globals.items()):
        if name.startswith("t_") and callable(fn):
            t = time.time()
            try:
                msg = fn()
                print(f"PASS {name} ({time.time() - t:.1f}s) {msg or ''}")
            except Exception:
                bad += 1
                print(f"FAIL {name}\n{traceback.format_exc()}")
    print(f"{'FAILED' if bad else 'ok'} in {time.time() - t0:.1f}s")
    sys.exit(1 if bad else 0)


def close(a, b, tol, what=""):
    assert abs(a - b) <= tol, f"{what}: got {a:.4g}, expected {b:.4g} +- {tol}"
