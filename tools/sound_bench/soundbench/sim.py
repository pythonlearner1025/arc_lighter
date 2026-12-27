"""Offline mode: SBC round trip, firmware rules, simple arc model, room and microphone.

A model is a plain function:
    model(x, fs, settings, fire, rng) -> y
x: left channel after SBC, at fs = 48000 (float, -1..1). settings: protocol.Settings.
fire: bool array, True while the firmware would have the arcs on. y: sound pressure at the
microphone before room and microphone effects, same length as x, same units as x (full scale = 1).
"""
import subprocess
from dataclasses import dataclass, field
import numpy as np
from scipy import signal
from . import dsp
from .protocol import Settings, demodulate, FRAME_SAMPLES as F, FS


# ---------------------------------------------------------------- SBC
def _ff(args, data):
    r = subprocess.run(["ffmpeg", "-loglevel", "error"] + args, input=data, capture_output=True)
    if r.returncode:
        raise RuntimeError("ffmpeg failed: " + r.stderr.decode()[:300])
    return r.stdout


def sbc_roundtrip(stereo, kbps=328, mode="stereo"):
    """Encode and decode with ffmpeg SBC at 44.1 kHz. mode 'stereo': two channels coded separately.
    mode 'ms': worst case of joint stereo, mid and side coded as two mono streams (ffmpeg has no
    joint stereo encoder), so the left channel noise leaks into the right channel."""
    x = np.asarray(stereo, float)
    n = len(x)
    def rt(ch):
        pcm = (np.clip(ch, -1, 1) * 32767).astype("<i2").tobytes()
        ar = ["-f", "s16le", "-ar", "44100", "-ac", str(1 if ch.ndim == 1 else 2), "-i", "-"]
        sbc = _ff(ar + ["-c:a", "sbc", "-b:a", f"{kbps if ch.ndim == 2 else kbps // 2}k", "-f", "sbc", "-"], pcm)
        out = _ff(["-f", "sbc", "-i", "-", "-f", "s16le", "-ar", "44100", "-ac", str(1 if ch.ndim == 1 else 2), "-"], sbc)
        y = np.frombuffer(out, "<i2").astype(float) / 32768
        y = y if ch.ndim == 1 else y.reshape(-1, 2)
        y = np.concatenate([y, np.zeros((max(0, n - len(y)),) + y.shape[1:])])[:n]
        return y
    if mode == "stereo":
        return rt(x)
    m, s = rt((x[:, 0] + x[:, 1]) / 2), rt((x[:, 0] - x[:, 1]) / 2)
    return np.stack([m + s, m - s], axis=1)


# ---------------------------------------------------------------- firmware rules
class FirmwareSim:
    """Python copy of the firmware policy (bench_remote.h BenchPolicy), to check the Mac tool does not
    break the rules. tests/test_firmware.py checks the real C++ code against the tool as well."""
    MAX_BURST, REST_MIN, TOTAL, TIMEOUT, START = 15.0, 3.0, 180.0, 0.4, 3

    def __init__(self):
        self.locked = False
        self.total = 0.0
        self.rest_until = -1e9
        self.fire_was_zero = True
        self.last_frame_t = -1e9
        self.log = []

    def lever(self):
        self.locked = True

    @staticmethod
    def _in_range(f):
        base, depth, mn = round(f["base"] * 100), round(f["depth"] * 100), round(f["min_duty"] * 100)
        return (15625 <= f["carrier_hz"] <= 25000 and 1000 <= base <= 3200 and base + depth <= 4500
                and 100 <= mn <= base and 50 <= f["limit_ms"] <= 15000 and f["a"] <= 2000 and f["b"] in (0, 1)
                and (f["raw"] or f["algo"] == 0))

    @staticmethod
    def _same(a, b):
        return {k: v for k, v in a.items() if k != "seq"} == {k: v for k, v in b.items() if k != "seq"}

    def process(self, frames, t0, n_samples):
        """frames: [(sample, dict)] from demodulate. t0: wall time of stream sample 0.
        Returns [(start_sample, end_sample, frame dict)] while the arcs are on."""
        out, cnt, cur, last_seq, have_seq = [], 0, None, 0, False
        on = None                                   # (start_t, allowed_s, frame, last_fresh_t)

        def stop(t, why):
            nonlocal on, cnt
            a, allowed, f, _ = on
            out.append((int(round((a - t0) * FS)), int(round((t - t0) * FS)), f))
            self.total += t - a
            self.rest_until = t + max(t - a, self.REST_MIN)
            self.fire_was_zero = False
            self.log.append(("stop", t, why))
            if self.total >= self.TOTAL:
                self.locked = True
            on, cnt = None, 0

        for pos, f in frames:
            t = t0 + (pos + F) / FS                 # frame is complete here
            if on is not None:                      # timers that ran before this frame arrived
                a, allowed, fr, fresh = on
                lim, tmo = a + allowed, fresh + self.TIMEOUT
                if min(lim, tmo) <= t:
                    stop(min(lim, tmo), "limit" if lim <= tmo else "frame timeout")
            if on is None and t - self.last_frame_t >= self.TIMEOUT:
                self.fire_was_zero, cnt = True, 0
            self.last_frame_t = t
            if on is not None:
                if not f["fire"]:
                    stop(t, "fire0"); have_seq, last_seq = True, f["seq"]
                    continue
                if not self._in_range(f) or not self._same(f, cur):
                    stop(t, "settings"); continue
                if 1 <= (f["seq"] - last_seq) & 255 <= 8:
                    last_seq = f["seq"]; on = (on[0], on[1], on[2], t)
                continue
            if not f["fire"]:
                self.fire_was_zero, cnt, have_seq, last_seq = True, 0, True, f["seq"]
                continue
            fresh = have_seq and (f["seq"] - last_seq) & 255 == 1
            same = cnt > 0 and self._same(f, cur)
            have_seq, last_seq = True, f["seq"]
            if self.locked or not self.fire_was_zero or t < self.rest_until or not self._in_range(f) or self.TOTAL - self.total < 0.05:
                cnt = 0; continue
            if cnt > 0 and fresh and same:
                cnt += 1
            else:
                cnt, cur = 1, f
            if cnt >= self.START:
                cnt = 0
                self.fire_was_zero = False
                allowed = min(f["limit_ms"] / 1000, self.MAX_BURST, self.TOTAL - self.total)
                on = (t, allowed, f, t)
                self.log.append(("start", t))
        if on is not None:                          # audio ended: arcs stop after 100 ms without audio
            end = t0 + n_samples / FS
            stop(min(end + 0.1, on[0] + on[1]), "audio end")
        return out


# ---------------------------------------------------------------- arc model
@dataclass
class ArcParams:
    hp_hz: float = 400.0        # gap in the bass: the arc follows power change, 12 dB/oct below this
    lp_hz: float = 12000.0
    k2: float = 0.10            # second order term
    k3: float = 0.08            # third order term
    gain_db: float = -22.0      # sound at the microphone for left = 1
    hiss_dbfs: float = -64.0    # arc hiss rms at the microphone
    carrier_dbfs: float = -50.0
    carrier_hz_override: float = None


def simple_arc_model(x, fs, settings, fire, rng, p=ArcParams()):
    if settings.raw:                                   # firmware RAW path has a 12 Hz DC blocker
        x = signal.sosfilt(signal.butter(1, 12, "hp", fs=fs, output="sos"), x)
    duty = np.where(fire, np.clip(settings.base_duty_pct + settings.depth_pct * x,
                                  settings.min_duty_pct, settings.base_duty_pct + settings.depth_pct), 0.0)
    ac = signal.sosfilt(signal.butter(2, p.hp_hz, "hp", fs=fs, output="sos"), duty) / max(settings.depth_pct, 1e-6)
    ac = signal.lfilter(*signal.butter(1, p.lp_hz, fs=fs), ac)
    y = ac + p.k2 * ac ** 2 + p.k3 * ac ** 3
    y = y * 10 ** (p.gain_db / 20)
    amp = duty / max(settings.base_duty_pct, 1e-6)
    hiss = signal.lfilter(*signal.butter(1, 9000, fs=fs), rng.standard_normal(len(x)))
    hiss *= 10 ** (p.hiss_dbfs / 20) / np.sqrt(np.mean(hiss ** 2)) * amp
    fc = p.carrier_hz_override or settings.carrier_hz
    car = np.sin(2 * np.pi * fc * np.arange(len(x)) / fs) * 10 ** (p.carrier_dbfs / 20) * np.sqrt(2) * amp * fire
    return y + hiss + car


def _pink(n, rng):
    b = [0.049922035, -0.095993537, 0.050612699, -0.004408786]
    a = [1, -2.494956002, 2.017265875, -0.522189400]
    return signal.lfilter(b, a, rng.standard_normal(n))


@dataclass
class RoomParams:
    rt60: float = 0.2
    reflections_db: float = -16.0
    mic_hp_hz: float = 60.0
    noise_dbfs: float = -57.0
    delay_s: float = 0.18
    drift_ppm: float = 40.0
    mic_tilt_db: float = 0.0


class SimHardware:
    """Stands in for the lighter, the mic and the speaker. Same interface as hw.SoundDeviceHardware.
    Never plays anything."""
    is_sim = True
    fs_rec = 48000

    def __init__(self, model=simple_arc_model, room=None, seed=0, sbc_kbps=328, sbc_mode="stereo",
                 firmware=None, clock=None, noise_fn=None):
        self.model, self.room = model, room or RoomParams()
        self.rng = np.random.default_rng(seed)
        self.sbc_kbps, self.sbc_mode = sbc_kbps, sbc_mode
        self.fw = firmware or FirmwareSim()
        self.clock = clock
        self.spoken, self.calls = [], []
        self.noise_fn = noise_fn
        nir = int(0.35 * self.fs_rec)                 # one fixed room for the whole run
        tt = np.arange(nir) / self.fs_rec
        self.ir = np.random.default_rng(12345).standard_normal(nir) * np.exp(-6.9 * tt / self.room.rt60) \
            * 10 ** (self.room.reflections_db / 20) * 0.3
        self.ir[0] += 1.0

    # -- interface used by bench/safety
    def usb_ports(self): return []
    def output_devices(self): return ["Arc Lighter"]
    def input_devices(self): return ["MacBook Pro Microphone"]
    def set_volume_full(self): return 1.0
    def speak(self, text): self.spoken.append(text)

    def record_noise(self, seconds):
        if self.clock:
            self.clock.sleep(seconds)
        return self._noise(seconds)

    def _noise(self, seconds):
        n = int(seconds * self.fs_rec)
        lvl = self.noise_fn() if self.noise_fn else self.room.noise_dbfs
        x = _pink(n, self.rng)
        return x * 10 ** (lvl / 20) / np.sqrt(np.mean(x ** 2))

    def play_record(self, stereo, lead_s, tail_s, abort_check=lambda: None):
        abort_check()
        fs = self.fs_rec
        self.calls.append("play_record")
        st = sbc_roundtrip(stereo, self.sbc_kbps, self.sbc_mode)
        t0 = self.clock.now() + lead_s if self.clock else 0.0
        frames = demodulate(st[:, 1])
        ivs = self.fw.process(frames, t0, len(st))
        x48 = dsp.to_rate(st[:, 0], FS, fs)
        n = len(x48)
        fire = np.zeros(n, bool)
        settings = Settings()
        for a, b, f in ivs:
            fire[int(a * fs / FS):int(b * fs / FS)] = True
            settings = Settings(carrier_hz=f["carrier_hz"], base_duty_pct=f["base"], depth_pct=f["depth"],
                                min_duty_pct=f["min_duty"], raw=f["raw"], algo=f["algo"])
        y = self.model(x48, fs, settings, fire, self.rng) if fire.any() else np.zeros(n)
        r = self.room
        # room: direct sound plus decaying reflections
        y = signal.fftconvolve(y, self.ir)[:n]
        y = signal.sosfilt(signal.butter(2, r.mic_hp_hz, "hp", fs=fs, output="sos"), y)
        # delay and clock drift between the two sound cards
        total = lead_s + len(st) / FS + r.delay_s + tail_s
        m = int(total * fs)
        pad = int(1.0 * fs)
        ypad = np.concatenate([np.zeros(pad), y, np.zeros(pad)])
        tq = np.arange(m) / fs
        stream_t = (tq - lead_s - r.delay_s) / (1 + r.drift_ppm * 1e-6)
        rec = dsp.warp(ypad, (stream_t * fs + pad))
        rec = rec + self._noise(total)[:m]
        if self.clock:
            self.clock.sleep(total)          # virtual time: the burst took this long
        return rec, fs, 0
