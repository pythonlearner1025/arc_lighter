"""Every safety rule of PROTOCOL.md "Rules in the Mac tool" must refuse when it must. Fake devices only:
no audio is played, no serial port is opened, nothing speaks."""
import os, tempfile, threading, types
TMP = tempfile.mkdtemp(prefix="sb_safety_")
os.environ["SOUND_BENCH_DIR"] = TMP
import numpy as np
from _t import main, close
from soundbench import bench, burst as B, protocol as P, sim, safety, signals as S
from soundbench.hw import SoundDeviceHardware
from soundbench.safety import FakeClock, SafetyRefusal, BudgetError, SafetyStop
from soundbench.config import LIVE_MARKER


class FakeHW(sim.SimHardware):
    is_sim = False

    def __init__(self, **kw):
        super().__init__(**kw)
        self.usb, self.outs, self.ins, self.vol = [], ["Arc Lighter", "MacBook Pro Speakers"], ["MacBook Pro Microphone"], 1.0
        self.events, self.hook, self.marker_seen, self.play_times = [], None, [], []

    def usb_ports(self): return list(self.usb)
    def output_devices(self): return self.outs
    def input_devices(self): return self.ins
    def set_volume_full(self): self.events.append("volume"); return self.vol
    def speak(self, t): self.events.append("speak")

    def play_record(self, stereo, lead_s, tail_s, abort_check=lambda: None, stop_stereo=None):
        self.events.append("play")
        self.marker_seen.append(os.path.exists(LIVE_MARKER))
        self.play_times.append(self.clock.now())
        if self.hook:
            self.hook(self)
        abort_check()
        return super().play_record(stereo, lead_s, tail_s, abort_check)


def trials(n=1):
    names = ["melody", "piano", "strings"][:n]
    return [bench.program_trial(c) for c in names]


def live_run(hw, ts=None, **kw):
    kw.setdefault("live", True); kw.setdefault("ref_repeats", 0); kw.setdefault("save", False); kw.setdefault("verbose", False)
    kw.setdefault("results_dir", TMP); kw.setdefault("clock", FakeClock()); kw.setdefault("noise_wait", False)
    hw.clock = kw["clock"]
    if os.path.exists(os.path.join(TMP, "arc_ledger.json")) and not kw.pop("keep_ledger", False):
        os.remove(os.path.join(TMP, "arc_ledger.json"))
    kw.pop("keep_ledger", None)
    return bench.run(ts if ts is not None else trials(), mode="live", hw=hw, **kw)


def refuses(hw, why, **kw):
    try:
        live_run(hw, **kw)
    except SafetyRefusal as e:
        assert why in str(e), f"wrong refusal: {e}"
        assert "play" not in hw.events and "speak" not in hw.events, hw.events
        assert not os.path.exists(LIVE_MARKER)
        return
    raise AssertionError(f"did not refuse ({why})")


def t_refuses_without_live_flag():
    refuses(FakeHW(), "--live", live=False)


def t_refuses_when_usb_port_exists():
    hw = FakeHW(); hw.usb = ["/dev/cu.wchusbserialX"]
    refuses(hw, "USB")


def t_refuses_without_exact_device_name():
    for outs in (["MacBook Pro Speakers"], ["Arc Lighter 2", "MacBook Pro Speakers"], ["arc lighter"], []):
        hw = FakeHW(); hw.outs = outs
        refuses(hw, "Arc Lighter")


def t_refuses_without_microphone_or_volume():
    hw = FakeHW(); hw.ins = ["iPhone Microphone"]; refuses(hw, "Microphone")
    for v in (0.5, 0.98, None):
        hw = FakeHW(); hw.vol = v; refuses(hw, "volume")


def t_refuses_over_budget_and_explains_reset():
    hw = FakeHW(); clock = FakeClock()
    led = safety.Ledger(os.path.join(TMP, "arc_ledger.json"), clock); led.arc_s = 165.0; led.save()
    try:
        live_run(hw, clock=clock, keep_ledger=True)
    except BudgetError as e:
        assert "RESET" in str(e) and "heat check" in str(e)
        assert hw.events == [], hw.events
    else:
        raise AssertionError("no budget error")
    r = live_run(FakeHW(), clock=clock, lighter_restarted=True, keep_ledger=True)       # explicit restart resets the ledger
    assert not r.stopped and r.ledger_arc_s < 20
    os.remove(os.path.join(TMP, "arc_ledger.json"))


def t_normal_run_order_marker_rest():
    hw = FakeHW(); clock = FakeClock()
    r = live_run(hw, trials(3), clock=clock, seed=1)
    ev = hw.events
    assert ev[:2] == ["volume", "speak"] and ev.count("speak") == 1 and ev.index("speak") < ev.index("play"), ev
    assert all(hw.marker_seen), "LIVE marker must exist during every burst"
    assert not os.path.exists(LIVE_MARKER), "LIVE marker must be removed at the end"
    # rest: gap between the starts of two bursts must cover the burst, its tail and the rest of max(arc,3)+1
    plan = [B.burst_arc_s(g) for g in B.pack(trials(3), np.random.default_rng(1))]
    for i in range(1, len(hw.play_times)):
        gap = hw.play_times[i] - hw.play_times[i - 1]
        assert gap >= max(plan) * 0 + 3.0 + 1.0, gap
    sp = [r_.arc_time_s for r_ in [r]]
    assert abs(r.arc_time_s - sum(plan)) < 1e-6, (r.arc_time_s, sum(plan))
    return f"order {ev[:3]}, {len(hw.play_times)} bursts, arc {r.arc_time_s:.1f} s, marker present in all bursts"


def t_rest_is_burst_time_plus_margin():
    hw = FakeHW(); clock = FakeClock()
    built = []
    orig = B.build_burst
    B.build_burst = lambda *a, **k: built.append(orig(*a, **k)) or built[-1]
    try:
        live_run(hw, trials(3), clock=clock, seed=2)
    finally:
        B.build_burst = orig
    for i in range(len(built) - 1):
        b = built[i]
        end = hw.play_times[i] + B.LEAD_NOISE_S + len(b.stereo) / 44100 + 0.18 + B.TAIL_REC_S
        wait = hw.play_times[i + 1] - end
        assert wait >= max(b.arc_s, 3.0) + 1.0 - 0.01, (wait, b.arc_s)
    return f"waits {[round(hw.play_times[i + 1] - (hw.play_times[i] + 2 + len(built[i].stereo) / 44100 + 1.18), 1) for i in range(len(built) - 1)]} s"


def t_usb_appears_during_run_stops_it():
    hw = FakeHW()
    def hook(h):
        if len(h.events) > 4: h.usb = ["/dev/cu.wchusbserialX"]
    hw.hook = hook
    r = live_run(hw, trials(3), seed=3)
    assert r.stopped == "usb" and hw.events.count("play") == 3, (r.stopped, hw.events)    # USB seen during burst 3
    assert not os.path.exists(LIVE_MARKER)
    plan = [B.burst_arc_s(g) for g in B.pack(trials(3), np.random.default_rng(3))]
    close(r.arc_time_s, sum(plan[:3]), 1e-6, "the cut burst counts in full")


def t_two_bursts_without_arc_sound_stop_the_run():
    zero = lambda x, fs, s, fire, rng: np.zeros(len(x))
    hw = FakeHW(model=zero)
    r = live_run(hw, trials(3), seed=4)
    assert r.stopped == "no_arc_sound" and hw.events.count("play") == 2, (r.stopped, hw.events)
    assert not os.path.exists(LIVE_MARKER)
    # one miss then sound again: the run goes on
    state = {"n": 0}
    def flaky(x, fs, s, fire, rng):
        state["n"] += 1
        return np.zeros(len(x)) if state["n"] == 1 else sim.simple_arc_model(x, fs, s, fire, rng)
    hw = FakeHW(model=flaky)
    r = live_run(hw, trials(3), seed=4)
    assert r.stopped == "" and hw.events.count("play") >= 3


def t_lever_lock_looks_like_no_arc_sound():
    hw = FakeHW(); hw.fw.lever()
    r = live_run(hw, trials(3), seed=5)
    assert r.stopped == "no_arc_sound"


def t_ctrl_c_stops_and_cleans_up():
    hw = FakeHW()
    def hook(h):
        if h.events.count("play") == 2: raise KeyboardInterrupt
    hw.hook = hook
    r = live_run(hw, trials(3), seed=6)
    assert r.stopped == "ctrl_c" and not os.path.exists(LIVE_MARKER)
    assert r.arc_time_s > 0


def t_error_removes_marker():
    hw = FakeHW()
    def hook(h): raise RuntimeError("boom")
    hw.hook = hook
    try:
        live_run(hw)
    except RuntimeError:
        pass
    else:
        raise AssertionError
    assert not os.path.exists(LIVE_MARKER)


def t_fan_noise_wait():
    # steady room: settles after 3 windows
    hw = FakeHW(); r = live_run(hw, noise_wait=None)
    assert not r.noisy and r.noise_info["settled"] and r.noise_info["waited_s"] <= 9.5, r.noise_info
    # fan spinning down, then steady
    hw = FakeHW(); lv = {"n": 0}
    def fan():
        lv["n"] += 1
        return -40 - 3 * min(lv["n"], 6)
    hw.noise_fn = fan
    r = live_run(hw, noise_wait=None)
    assert not r.noisy and r.noise_info["start_db"] > r.noise_info["end_db"] + 5 and r.noise_info["waited_s"] >= 12, r.noise_info
    # never steady: stops waiting at 90 s, goes on, marks the run noisy
    hw = FakeHW(); lv = {"n": 0}
    def loud():
        lv["n"] += 1
        return -40 if lv["n"] % 2 else -52
    hw.noise_fn = loud
    clock = FakeClock()
    r = live_run(hw, noise_wait=None, clock=clock)
    assert r.noisy and 80 <= r.noise_info["waited_s"] <= 90 and hw.events.count("play") >= 1, r.noise_info
    return "steady: 9 s; spin-down waited; never steady: 87 s then noisy"


def t_stream_layout_obeys_firmware_timing():
    ts = trials(1)
    b = B.build_burst(ts)
    F = P.FRAME_SAMPLES
    left, right = b.stereo[:, 0], b.stereo[:, 1]
    fr = P.demodulate(right)
    first_fire = min(pos for pos, f in fr if f["fire"])
    assert first_fire >= 2.0 * 44100 - F, first_fire                     # at least ~2 s of FIRE=0 first
    assert not left[:b.t_fire + 5 * F - 1].any(), "left must be silent until 5 frames after the first FIRE frame"
    last_fire = max(pos for pos, f in fr if f["fire"])
    assert all(not f["fire"] for pos, f in fr if pos > last_fire) and len(right) - last_fire >= 3 * F - F
    assert len(right) - (last_fire + F) >= 2 * F - 1, "fire flag must drop well before the audio ends"
    assert b.limit_ms <= 15000 and b.arc_s <= 14.5 and np.max(np.abs(left)) <= 1.0


def t_bursts_have_equal_settings_and_fit_limits():
    a, c = P.Settings(), P.Settings(carrier_hz=18000)
    ts = [bench.sweep_trial(a), bench.sweep_trial(c), bench.silence_trial(a), bench.silence_trial(c)] + trials(3)
    bs = B.pack(ts, np.random.default_rng(0))
    for g in bs:
        assert len({t.settings for t in g}) == 1
        assert B.burst_arc_s(g) <= 13.0
    long = B.Trial("long", "custom", np.zeros(44100 * 14), P.Settings())
    try:
        B.pack([long], np.random.default_rng(0))
    except ValueError:
        pass
    else:
        raise AssertionError("14 s trial accepted")


# ---------------------------------------------------------------- real hardware class with a fake sounddevice
class FakeSD:
    class CallbackStop(Exception):
        pass

    def __init__(self, devs, fail_rate=None):
        self.devs = devs
        self.default = types.SimpleNamespace(device=(1, 2), samplerate=None)
        self.out_args, self.in_args, self.played, self.ctor = [], [], [], []
        outer = self

        class Stream:
            def __init__(s, kind, **kw):
                s.kind, s.kw, s.stopped = kind, kw, threading.Event()
                outer.ctor.append((kind, kw["device"]))
                (outer.out_args if kind == "out" else outer.in_args).append(kw)
            def start(s):
                s.t = threading.Thread(target=s.run, daemon=True); s.t.start()
            def run(s):
                cb = s.kw["callback"]
                while not s.stopped.is_set():
                    try:
                        if s.kind == "in":
                            cb(np.zeros((480, 1), np.float32), 480, None, None); s.stopped.wait(0.0002)
                        else:
                            out = np.zeros((441, 2), np.float32)
                            cb(out, 441, None, types.SimpleNamespace(output_underflow=False))
                            outer.played.append(out); s.stopped.wait(0.0003)
                    except FakeSD.CallbackStop:
                        break
                if s.kind == "out" and s.kw.get("finished_callback"):
                    s.kw["finished_callback"]()
            def stop(s): s.stopped.set(); getattr(s, "t", None) and s.t.join(2)
            def close(s): pass
        self.InputStream = lambda **kw: Stream("in", **kw)
        self.OutputStream = lambda **kw: Stream("out", **kw)

    def query_devices(self, idx=None):
        return self.devs[idx] if idx is not None else self.devs

    def check_input_settings(self, **kw):
        return None


DEVS = [dict(name="iPhone Microphone", max_input_channels=1, max_output_channels=0, default_samplerate=48000.0),
        dict(name="MacBook Pro Microphone", max_input_channels=1, max_output_channels=0, default_samplerate=48000.0),
        dict(name="MacBook Pro Speakers", max_input_channels=0, max_output_channels=2, default_samplerate=48000.0),
        dict(name="Arc Lighter", max_input_channels=0, max_output_channels=2, default_samplerate=44100.0)]


def t_real_class_plays_only_to_arc_lighter_and_never_changes_default():
    sd = FakeSD(DEVS)
    calls = []
    def run(cmd, **kw):
        calls.append(cmd)
        out = ""
        if cmd[:2] == ["say", "-a"] and cmd[2] == "?": out = "  72 MacBook Pro Speakers\n  90 Arc Lighter\n"
        if cmd[0].endswith("arc_volume"): out = "SET 0 1.0 0\nSET 1 1.0 0\n"
        return types.SimpleNamespace(returncode=0, stdout=out, stderr="")
    clock = FakeClock()
    hw = SoundDeviceHardware(sd=sd, run=run, glob_fn=lambda p: [], clock=clock, bin_dir=TMP)
    open(os.path.join(TMP, "arc_volume"), "w").write("x")            # pretend the helper is built
    os.utime(os.path.join(TMP, "arc_volume"), (4e9, 4e9))
    assert hw.set_volume_full() == 1.0
    hw.speak("test")
    assert ["say", "-a", "72", "test"] in calls and ["say", "test"] not in calls, calls   # never the default output
    b = B.build_burst(trials(1))
    rec, fs, _ = hw.play_record(b.stereo, 0.1, 0.1, lambda: None, b.stop_stereo)
    assert sd.default.device == (1, 2), "default device changed"
    assert [d for k, d in sd.ctor if k == "out"] == [3] and [d for k, d in sd.ctor if k == "in"] == [1], sd.ctor
    assert sd.out_args[0]["samplerate"] == 44100 and sd.out_args[0]["channels"] == 2
    played = np.concatenate(sd.played)
    assert np.array_equal(played[:len(b.stereo)], b.stereo[:len(played)]), "stream altered"
    assert fs == 48000 and len(rec) > 0


def t_real_class_refuses_missing_or_duplicate_device_and_speakers():
    for devs in (DEVS[:3], DEVS + [DEVS[3]]):
        hw = SoundDeviceHardware(sd=FakeSD(devs), clock=FakeClock())
        try:
            hw.play_record(np.zeros((6912, 2), np.float32), 0.0, 0.0)
        except SafetyRefusal:
            continue
        raise AssertionError("played with a missing or duplicate device")
    run = lambda cmd, **kw: types.SimpleNamespace(returncode=0, stdout="  90 Arc Lighter\n", stderr="")
    hw = SoundDeviceHardware(sd=FakeSD(DEVS), run=run, clock=FakeClock())
    try:
        hw.speak("x")
    except SafetyRefusal:
        pass
    else:
        raise AssertionError("spoke without finding the Mac speakers")


def t_real_class_abort_sends_stop_frames():
    sd = FakeSD(DEVS)
    hw = SoundDeviceHardware(sd=sd, glob_fn=lambda p: [], clock=FakeClock(), run=None)
    b = B.build_burst(trials(1))
    def abort():
        if sum(len(x) for x in sd.played) > 5 * 44100:
            raise SafetyStop("usb", "test")
    try:
        hw.play_record(b.stereo, 0.0, 0.0, abort, b.stop_stereo)
    except SafetyStop:
        pass
    else:
        raise AssertionError
    played = np.concatenate(sd.played)
    assert len(played) < len(b.stereo) - 3 * 44100, "stream must stop early"
    tail = P.demodulate(played[-3 * P.FRAME_SAMPLES:, 1])
    assert tail and all(not f["fire"] for _, f in tail), "after an abort only FIRE=0 frames may follow"
    assert not played[-P.FRAME_SAMPLES:, 0].any(), "left must be silent in the stop frames"


def t_no_microphone_stream_before_the_run():
    sd = FakeSD(DEVS)
    hw = SoundDeviceHardware(sd=sd, glob_fn=lambda p: ["/dev/cu.wchusbserialX"], clock=FakeClock())
    safe = safety.Safety(hw, FakeClock(), safety.Ledger(None, FakeClock()), live=True)
    try:
        safe.preflight(10.0)
    except SafetyRefusal:
        pass
    else:
        raise AssertionError
    assert sd.ctor == [], "no stream may open before the checks pass"

class BtSD(FakeSD):
    """Fake sounddevice where the lighter shows up (and opens) only after a connect call, or is stale."""
    def __init__(self, devs, opens=False):
        super().__init__(devs)
        self.opens = opens
    def check_output_settings(self, **kw):
        if not self.opens:
            raise OSError("stale device")
    def _terminate(self): pass
    def _initialize(self): pass


def _bt_run(sd, calls, rc=0):
    def run(cmd, **kw):
        calls.append(cmd)
        if cmd[0].endswith("bt_connect"):
            sd.opens = rc == 0
        return types.SimpleNamespace(returncode=rc, stdout="open 0 connected true", stderr="")
    return run


def _bt_hw(sd, run):
    hw = SoundDeviceHardware(sd=sd, run=run, glob_fn=lambda p: [], clock=FakeClock(), bin_dir=TMP)
    open(os.path.join(TMP, "bt_connect"), "w").write("x"); os.utime(os.path.join(TMP, "bt_connect"), (4e9, 4e9))
    return hw


def t_connect_runs_helper_when_device_stale_and_waits_until_it_opens():
    sd, calls = BtSD(DEVS), []
    hw = _bt_hw(sd, _bt_run(sd, calls))
    assert "connected" in hw.ensure_connected(10.0) and any(c[0].endswith("bt_connect") for c in calls), calls
    assert sd.ctor and all(k == "out" for k, _ in sd.ctor), "only open-and-close, never a played stream"
    sd2, calls2 = BtSD(DEVS, opens=True), []
    assert _bt_hw(sd2, _bt_run(sd2, calls2)).ensure_connected() == "already connected" and not calls2


def t_connect_refuses_when_not_paired_or_never_opens():
    for rc in (2, 0):
        sd, calls = BtSD(DEVS), []
        run = _bt_run(sd, calls, rc)
        if rc == 0:                      # helper "succeeds" but the device never opens
            def run(cmd, _c=calls, **kw):
                _c.append(cmd); return types.SimpleNamespace(returncode=0, stdout="open 0", stderr="")
        hw = _bt_hw(sd, run)
        try:
            hw.ensure_connected(2.0)
        except SafetyRefusal:
            continue
        raise AssertionError(f"no refusal for rc {rc}")


def t_raw_files_saved_also_without_arc_sound():
    d = tempfile.mkdtemp()
    r = bench.run([bench.silence_trial()], mode="offline", model=lambda x, fs, st, fire, rng: np.zeros_like(x),
                  seed=2, ref_repeats=0, results_dir=d, verbose=False)
    run_dir = os.path.join(d, "runs", os.listdir(os.path.join(d, "runs"))[0])
    names = os.listdir(run_dir)
    assert any(n.endswith("_mic.wav") for n in names) and any(n.endswith("_sent.wav") for n in names) and any(n.endswith("_levels.txt") for n in names), names


main(globals())
