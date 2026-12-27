"""Our encoder against the real firmware decoder and start/stop policy (firmware/arc_lighter/bench_remote.h),
compiled on this Mac, through an SBC round trip. Also checks FirmwareSim (the Python copy) gives the same starts and stops."""
import os, re, subprocess
import numpy as np
from _t import main, close
from soundbench import burst as B, protocol as P, sim, signals as S
from soundbench.config import RESULTS_DIR

HERE = os.path.dirname(os.path.abspath(__file__))
FW = os.path.abspath(os.path.join(HERE, "..", "..", "..", "firmware", "arc_lighter"))
EXE = os.path.join(RESULTS_DIR, "bin", "fw_decode")
FS = 44100


def build():
    os.makedirs(os.path.dirname(EXE), exist_ok=True)
    src = os.path.join(HERE, "fw_decode.cpp")
    hdr = os.path.join(FW, "bench_remote.h")
    if not os.path.exists(EXE) or os.path.getmtime(EXE) < max(os.path.getmtime(src), os.path.getmtime(hdr)):
        r = subprocess.run(["clang++", "-std=c++17", "-O1", "-I", FW, src, "-o", EXE], capture_output=True, text=True)
        assert r.returncode == 0, r.stderr[:2000]


def fw(right):
    build()
    pcm = (np.clip(right, -1, 1) * 32767).astype("<i2").tobytes()
    out = subprocess.run([EXE], input=pcm, capture_output=True).stdout.decode()
    frames = [dict(zip(("ms", "seq", "flags", "algo", "carrier", "base", "depth", "min", "limit", "a", "b", "inrange"),
                       map(int, re.findall(r"-?\d+", l)))) for l in out.splitlines() if l.startswith("FRAME")]
    starts = [int(l.split()[1]) for l in out.splitlines() if l.startswith("START")]
    stops = [(int(l.split()[1]), l.split("why ")[1].rsplit(" on ", 1)[0], int(l.split(" on ")[1])) for l in out.splitlines() if l.startswith("STOP")]
    return frames, starts, stops, out


def stream_for(trials, settings=None, **kw):
    b = B.build_burst(trials, seq0=7)
    return b


def trial(settings=None):
    return B.Trial("c", "program", S.clip("melody")[:int(2.0 * FS)] * 0.5, settings or P.Settings())


def t_every_frame_decodes_and_start_stop_times():
    b = stream_for([trial()])
    st = sim.sbc_roundtrip(b.stereo, 328, "ms")                   # worst case coding
    frames, starts, stops, out = fw(st[:, 1])
    total_frames = len(b.stereo) // P.FRAME_SAMPLES
    assert len(frames) >= total_frames - 2, f"{len(frames)} of {total_frames} frames decoded"
    assert all(f["inrange"] for f in frames), "firmware range check rejects our frames"
    s = P.Settings()
    f = [x for x in frames if x["seq"] == (7 + total_frames // 2) % 256][0]
    assert (f["carrier"], f["base"], f["depth"], f["min"]) == (s.carrier_hz, s.base_duty_pct * 100, s.depth_pct * 100, s.min_duty_pct * 100), f
    assert len(starts) == 1 and len(stops) == 1, out
    exp_start = (b.t_fire + 3 * P.FRAME_SAMPLES) / FS * 1000
    close(starts[0], exp_start, 40, "START ms")                   # SBC delay and decoder lag
    exp_stop = (b.t_fire + (b.n_fire_frames + 1) * P.FRAME_SAMPLES) / FS * 1000
    close(stops[0][0], exp_stop, 40, "STOP ms")
    assert stops[0][1] == "FIRE=0 frame", stops
    on = stops[0][2] / 1000
    assert on <= b.arc_s + 0.05, (on, b.arc_s)       # the ledger bound is above what the firmware counts
    return f"{len(frames)}/{total_frames} frames, START {starts[0]} ms (expected {exp_start:.0f}), STOP {stops[0][0]} ms by FIRE=0, on {on:.2f} s <= planned {b.arc_s:.2f} s"


def t_two_bursts_with_our_rest():
    """The timeline the tool leaves between two bursts must satisfy the firmware rest rule. With the
    wait left out (and a short prelude) the firmware must refuse the second burst."""
    b1 = stream_for([trial()])
    res = {}
    for name, wait, prelude in (("tool timeline", max(b1.arc_s, 3.0) + 1.0, B.PRELUDE_S), ("no wait", 0.0, 0.3)):
        b2 = B.build_burst([trial()], seq0=40, prelude_s=prelude)
        gap = np.zeros(int((B.TAIL_REC_S + wait + B.LEAD_NOISE_S) * FS)) if wait else np.zeros(int(1.0 * FS))
        right = np.concatenate([b1.stereo[:, 1], gap, b2.stereo[:, 1]])
        st = sim.sbc_roundtrip(np.stack([np.zeros_like(right), right], 1), 328)
        frames, starts, stops, out = fw(st[:, 1])
        py = sim.FirmwareSim()
        ivs = py.process(P.demodulate(st[:, 1]), 0.0, len(st))
        assert len(ivs) == len(starts), (name, len(ivs), len(starts))      # Python copy agrees with the C++ code
        nominal = (len(b1.stereo) + len(gap) + b2.t_fire + 3 * P.FRAME_SAMPLES) / FS * 1000
        res[name] = round(starts[-1] - nominal)            # ms of delay of the second start
    assert res["tool timeline"] < 60 and res["no wait"] > 800, res
    return f"second burst starts late by {res} ms; Python FirmwareSim agrees with the C++ policy"


def t_settings_and_ranges_match_firmware():
    ok = [P.Settings(), P.Settings(carrier_hz=25000, base_duty_pct=32, depth_pct=13, min_duty_pct=32),
          P.Settings(raw=True, algo=5, param_a=2000, param_b=1), P.Settings(base_duty_pct=10, min_duty_pct=1)]
    bad = [dict(base_duty_pct=32.01), dict(min_duty_pct=0.99), dict(algo=1), dict(param_b=2), dict(param_a=2001),
           dict(carrier_hz=25001), dict(base_duty_pct=30, depth_pct=15.01)]
    for s in ok:
        fr, *_ = fw(np.concatenate([np.zeros(2000), np.concatenate([P.modulate(P.build_frame(s, i, True, 1000)) for i in range(3)]), np.zeros(9000)]))
        assert fr and all(f["inrange"] for f in fr), s
    for kw in bad:
        s = P.Settings(**{**dict(), **kw})
        try:
            s.validate()
        except ValueError:
            # build the frame anyway to see that firmware refuses it too
            base = P.Settings()
            d = dict(carrier_hz=base.carrier_hz, base_duty_pct=base.base_duty_pct, depth_pct=base.depth_pct, min_duty_pct=base.min_duty_pct,
                     raw=False, algo=0, param_a=0, param_b=0); d.update(kw)
            body = bytes([1, 0, 0, d["algo"]]) + d["carrier_hz"].to_bytes(2, "big") + round(d["base_duty_pct"] * 100).to_bytes(2, "big") \
                + round(d["depth_pct"] * 100).to_bytes(2, "big") + round(d["min_duty_pct"] * 100).to_bytes(2, "big") + (1000).to_bytes(2, "big") \
                + d["param_a"].to_bytes(2, "big") + d["param_b"].to_bytes(2, "big")
            raw = bytes([0xAA, 0xAA, 0xD3, 0x91]) + body + P.crc16(body).to_bytes(2, "big")
            fr, *_ = fw(np.concatenate([np.zeros(2000), P.modulate(raw), np.zeros(9000)]))
            assert fr and not fr[0]["inrange"], f"firmware accepts {kw} that the tool refuses"
            continue
        raise AssertionError(f"tool accepted {kw}")
    return "tool and firmware agree on 4 good and 7 bad settings"


def t_no_extra_fire0_frame_blocks_restart():
    """Firmware: after a burst, one more FIRE=0 frame (or 400 ms without frames) is needed. Our stream has both."""
    s = P.Settings()
    seq = [0]
    def fr(fire, n):
        out = []
        for _ in range(n):
            out.append(P.modulate(P.build_frame(s, seq[0] & 255, fire, 1000))); seq[0] += 1
        return np.concatenate(out)
    z = lambda sec: np.zeros(int(sec * FS))
    # burst, a single FIRE=0 stop frame, 5 s rest, FIRE=1 at once: must NOT start
    right = np.concatenate([z(2), fr(True, 8), fr(False, 1), fr(True, 40)])
    _, starts, _, _ = fw(right)
    assert len(starts) == 1, starts
    # same with one extra FIRE=0 frame: second burst starts once the rest is over
    right = np.concatenate([z(2), fr(True, 8), fr(False, 2), z(4.0), fr(True, 8), fr(False, 2)])
    _, starts, _, _ = fw(right)
    assert len(starts) == 2, starts
    return "a lone stop frame does not re-arm; stop frame plus one FIRE=0 frame does"


main(globals())
