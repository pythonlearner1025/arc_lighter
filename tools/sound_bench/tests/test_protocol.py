import numpy as np
from _t import main, close
from soundbench import protocol as P, sim, signals as S


def t_crc_check_value():
    assert P.crc16(b"123456789") == 0x29B1


def t_frame_roundtrip_and_layout():
    s = P.Settings(carrier_hz=19000, base_duty_pct=22.5, depth_pct=15.0, min_duty_pct=8.0, raw=True, algo=3, param_a=7, param_b=1)
    b = P.build_frame(s, 250, True, 9000)
    assert len(b) == 24 and b[:4] == bytes([0xAA, 0xAA, 0xD3, 0x91]) and b[4] == 1 and b[5] == 250 and b[6] == 3 and b[7] == 3
    assert int.from_bytes(b[8:10], "big") == 19000 and int.from_bytes(b[10:12], "big") == 2250
    f = P.parse_frame(b)
    assert f["fire"] and f["raw"] and f["limit_ms"] == 9000 and f["base"] == 22.5 and f["b"] == 1
    bad = bytearray(b); bad[12] ^= 1
    assert P.parse_frame(bytes(bad)) is None
    assert len(P.modulate(b)) == 6912


def t_ranges_refused():
    for kw in (dict(carrier_hz=15000), dict(carrier_hz=25001), dict(base_duty_pct=9.9), dict(base_duty_pct=32.1),
               dict(base_duty_pct=30, depth_pct=15.1), dict(min_duty_pct=29), dict(algo=300), dict(param_a=70000)):
        try:
            P.Settings(**kw).validate()
        except ValueError:
            continue
        raise AssertionError(f"accepted {kw}")
    try:
        P.build_frame(P.Settings(), 0, True, 15001)
    except ValueError:
        pass
    else:
        raise AssertionError("accepted limit 15001")
    P.Settings(base_duty_pct=32, depth_pct=13).validate()


def t_demod_clean_and_offset():
    s = P.Settings()
    x = np.concatenate([np.zeros(1000), np.concatenate([P.modulate(P.build_frame(s, i, i > 1, 5000)) for i in range(6)])])
    fr = P.demodulate(x)
    assert [f["seq"] for _, f in fr][:5] == [0, 1, 2, 3, 4], fr
    assert [f["fire"] for _, f in fr][:4] == [False, False, True, True]


def t_frames_survive_sbc_worst_cases():
    """PROTOCOL.md amplitude 0.25 with loud left channel, SBC separate stereo and worst-case mid/side coding."""
    s = P.Settings(); n = 30
    right = np.concatenate([P.modulate(P.build_frame(s, i, True, 10000)) for i in range(n)])
    rng = np.random.default_rng(1)
    L = len(right)
    lefts = {"white 0.3": np.clip(rng.standard_normal(L) * .3, -1, 1),
             "square 3 kHz full scale": np.sign(np.sin(2 * np.pi * 3000 * np.arange(L) / 44100)),
             "drums": np.resize(S.clip("drums"), L), "multitone": np.resize(S.multitone()[0], L)}
    report = []
    for mode, kbps in (("stereo", 328), ("stereo", 193), ("ms", 328), ("ms", 193)):
        for k, l in lefts.items():
            st = sim.sbc_roundtrip(np.stack([l, right], 1), kbps, mode)
            got = sum(1 for _, f in P.demodulate(st[:, 1]) if f["seq"] < n)
            assert got >= n - 2, f"{mode} {kbps} {k}: only {got}/{n} frames"
        report.append(f"{mode}/{kbps}k ok")
    return "frames decoded >= 28/30 in " + ", ".join(report)


main(globals())
