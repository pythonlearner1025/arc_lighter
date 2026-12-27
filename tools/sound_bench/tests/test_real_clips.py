"""Real clips: manifest fields, files, loudness, split, suite budgets, holdout refusal."""
import os, glob, hashlib
import numpy as np
from _t import main
from soundbench import bench, signals as S, dsp
from soundbench.safety import BudgetError

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
M = S.real_manifest()
FIELDS = ("split", "role", "title", "performer", "source_page", "file_url", "licence", "start_s", "dur_s", "lufs",
          "peak_db", "source_sha256", "file", "sha256")


def t_manifest_has_every_field_and_licence():
    assert len(M) == 9, len(M)
    for k, v in M.items():
        for f in FIELDS:
            assert v.get(f) not in (None, ""), (k, f)
        assert v["source_page"].startswith("https://"), k
        assert any(w in v["licence"] for w in ("PD", "public domain", "Public domain", "CC0")), (k, v["licence"])
        assert "NC" not in v["licence"] and "SA" not in v["licence"], k


def t_split_roles():
    dev = {v["role"] for v in M.values() if v["split"] == "dev"}
    fin = {v["role"] for v in M.values() if v["split"] == "final"}
    assert len(S.real_names("dev")) == 4 and len(S.real_names("final")) == 5
    assert any("violin" in r for r in dev) and "solo piano" in dev and "singing" in dev and any("full mix" in r for r in dev)
    assert {"speech", "solo instrument", "singing", "Christmas tune"} <= fin and any("full mix" in r for r in fin)
    titles = [v["title"] for v in M.values()]
    assert len(set(titles)) == len(titles)
    srcs = [v["file_url"] for v in M.values()]
    assert len(set(srcs)) == len(srcs), "final and dev must be different recordings"


def t_files_match_manifest_and_are_clean():
    out = []
    for k, v in M.items():
        x = S.clip(k)                                  # also checks the sha256
        assert 5.0 <= len(x) / S.FS <= 8.0, k
        assert abs(dsp.lufs(x, S.FS) - -23.0) < 0.15, (k, dsp.lufs(x, S.FS))
        pk = 20 * np.log10(np.max(np.abs(x)))
        assert pk <= -1.0, (k, pk)
        fr = x[:len(x) // 4410 * 4410].reshape(-1, 4410)
        r = 20 * np.log10(np.sqrt((fr ** 2).mean(1)) + 1e-9)
        assert r.min() > -62 and np.percentile(r, 10) > -40, (k, r.min())     # no silence, no fade-out
        out.append(f"{k} {pk:.1f}")
    return "peaks dBFS " + ", ".join(out)


def t_no_audio_in_the_repo():
    bad = [f for ext in ("wav", "mp3", "ogg", "flac", "oga") for f in glob.glob(os.path.join(HERE, "**", "*." + ext), recursive=True)]
    assert not bad, bad


def t_suites_use_real_clips_and_fit_the_budget():
    std, hold = bench.standard_suite(verbose=False), bench.holdout_suite(verbose=False)
    assert [t.name for t in std if t.kind == "program"] == ["clip_" + n for n in S.real_names("dev")]
    assert all(t.holdout for t in hold) and not any(t.holdout for t in std)
    a, _ = bench.suite_arc_s(std, 3); b, _ = bench.suite_arc_s(hold, 3)
    assert a <= 170 and b <= 170, (a, b)
    syn = bench.standard_suite(synthetic=True, verbose=False)
    assert [t.name for t in syn if t.kind == "program"] == ["clip_" + n for n in S.DEV]
    try:
        bench.suite_budget(std, ref_repeats=40)
    except BudgetError:
        pass
    else:
        raise AssertionError("over-budget suite accepted")
    return f"standard {a:.1f} s, holdout {b:.1f} s (3 reference bursts included)"


def t_real_final_clips_are_refused_without_final():
    try:
        bench.run(bench.holdout_suite(verbose=False)[:1], mode="offline", verbose=False, save=False, ref_repeats=0)
    except ValueError:
        return
    raise AssertionError("holdout clip ran without final=True")


main(globals())
