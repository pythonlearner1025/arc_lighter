"""Real hardware: PortAudio streams to "Arc Lighter", the MacBook microphone, CoreAudio volume, speech.
The Mac default output is never read for playback and never changed: every stream names its device."""
import glob, os, subprocess, threading, time
import numpy as np
from .config import DEVICE_NAME, MIC_NAME, FS_PLAY, FS_REC, USB_GLOB, RESULTS_DIR
from .safety import Clock, SafetyRefusal

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class SoundDeviceHardware:
    is_sim = False

    def __init__(self, sd=None, run=subprocess.run, glob_fn=glob.glob, clock=None, bin_dir=RESULTS_DIR):
        if sd is None:
            import sounddevice as sd
        self.sd, self._run, self._glob, self.clock = sd, run, glob_fn, clock or Clock()
        self.bin_dir = bin_dir
        self.fs_rec = FS_REC
        self.underruns = 0

    # ---- queries (no audio is opened)
    def usb_ports(self):
        return sorted(self._glob(USB_GLOB))

    def _devs(self):
        return list(self.sd.query_devices())

    def output_devices(self):
        return [d["name"] for d in self._devs() if d["max_output_channels"] >= 2]

    def input_devices(self):
        return [d["name"] for d in self._devs() if d["max_input_channels"] >= 1]

    def _index(self, name, out):
        key = "max_output_channels" if out else "max_input_channels"
        hits = [i for i, d in enumerate(self._devs()) if d["name"] == name and d[key] > 0]
        if len(hits) != 1:
            raise SafetyRefusal(f'refused: expected one device named exactly "{name}", found {len(hits)}')
        return hits[0]

    # ---- connect (IOBluetooth helper; no address is needed or printed)
    def _refresh_devices(self):
        """PortAudio caches its device list: re-read it."""
        try:
            self.sd._terminate(); self.sd._initialize()
        except Exception:
            pass

    def output_opens(self):
        """True when "Arc Lighter" is listed AND a stream really opens on it. The stream is closed, never started."""
        try:
            i = self._index(DEVICE_NAME, True)
            self.sd.check_output_settings(device=i, channels=2, samplerate=FS_PLAY)
            st = self.sd.OutputStream(device=i, channels=2, samplerate=FS_PLAY, dtype="float32")
            st.close()
            return True
        except Exception:
            return False

    def ensure_connected(self, wait_s=10.0):
        """If "Arc Lighter" is not an output device that opens, connect the paired device and wait up to wait_s.
        A stale entry (listed but failing to open, seen after a lighter restart) counts as not connected.
        Returns a short status string. Raises SafetyRefusal when it cannot connect."""
        self._refresh_devices()
        if self.output_opens():
            return "already connected"
        src, exe = os.path.join(HERE, "bt_connect.swift"), os.path.join(self.bin_dir, "bt_connect")
        if not os.path.exists(exe) or os.path.getmtime(exe) < os.path.getmtime(src):
            os.makedirs(self.bin_dir, exist_ok=True)
            r = self._run(["swiftc", "-O", src, "-o", exe], capture_output=True, text=True)
            if r.returncode:
                raise SafetyRefusal("refused: cannot build the Bluetooth helper: " + r.stderr[:200])
        t0 = time.monotonic(); said = ""
        while True:
            r = self._run([exe], capture_output=True, text=True)
            said = (r.stdout or "").strip()
            if r.returncode == 2:
                raise SafetyRefusal('refused: "Arc Lighter" is not paired with this Mac')
            for _ in range(5):
                self.clock.sleep(0.5)
                self._refresh_devices()
                if self.output_opens():
                    return f"connected after {time.monotonic() - t0:.1f} s ({said})"
            if time.monotonic() - t0 >= wait_s:
                raise SafetyRefusal(f'refused: "Arc Lighter" did not become an output device that opens within {wait_s:.0f} s ({said})')

    # ---- volume
    def set_volume_full(self):
        """Set the lighter volume to 100 % with CoreAudio and read it back. Returns the lowest value read."""
        src, exe = os.path.join(HERE, "arc_volume.swift"), os.path.join(self.bin_dir, "arc_volume")
        if not os.path.exists(exe) or os.path.getmtime(exe) < os.path.getmtime(src):
            os.makedirs(self.bin_dir, exist_ok=True)
            r = self._run(["swiftc", "-O", src, "-o", exe], capture_output=True, text=True)
            if r.returncode:
                raise SafetyRefusal("refused: cannot build the volume helper: " + r.stderr[:200])
        r = self._run([exe, "1.0"], capture_output=True, text=True)
        if r.returncode:
            raise SafetyRefusal(f"refused: cannot set the volume ({r.stdout.strip()})")
        vals = [float(l.split()[2]) for l in r.stdout.splitlines() if l.startswith("SET")]
        return min(vals) if vals else None

    # ---- speech on the Mac speakers (not on the default output, which could be the lighter)
    def speak(self, text):
        lst = self._run(["say", "-a", "?"], capture_output=True, text=True).stdout
        ids = [l.split()[0] for l in lst.splitlines() if "Speakers" in l and l.split() and l.split()[0].isdigit()]
        if len(ids) != 1:
            raise SafetyRefusal("refused: cannot find the Mac speakers for the spoken warning")
        self._run(["say", "-a", ids[0], text], check=True)

    # ---- audio
    def _in_rate(self, idx):
        try:
            self.sd.check_input_settings(device=idx, channels=1, samplerate=FS_REC)
            return FS_REC
        except Exception:
            return int(self.sd.query_devices(idx)["default_samplerate"])

    def record_noise(self, seconds):
        idx = self._index(MIC_NAME, False)
        fs = self._in_rate(idx)
        chunks = []
        st = self.sd.InputStream(device=idx, channels=1, samplerate=fs, dtype="float32",
                                 callback=lambda x, n, t, s: chunks.append(x[:, 0].copy()))
        st.start()
        try:
            self.clock.sleep(seconds)
        finally:
            st.stop(); st.close()
        self.fs_rec = fs
        return np.concatenate(chunks).astype(float) if chunks else np.zeros(0)

    def play_record(self, stereo, lead_s, tail_s, abort_check=lambda: None, stop_stereo=None):
        """Record the microphone, wait lead_s, play stereo (n,2) float32 at 44.1 kHz to "Arc Lighter" only,
        wait tail_s, stop. abort_check() may raise: the stream then switches to stop frames (FIRE=0).
        Returns (recording float64, fs_rec, underruns)."""
        sd = self.sd
        out_i, in_i = self._index(DEVICE_NAME, True), self._index(MIC_NAME, False)
        fs = self._in_rate(in_i)
        self.fs_rec = fs
        stereo = np.ascontiguousarray(stereo, np.float32)
        stop = np.zeros((0, 2), np.float32) if stop_stereo is None else np.ascontiguousarray(stop_stereo, np.float32)
        chunks, state = [], dict(pos=0, abort=False, spos=0, under=0)
        done = threading.Event()

        def in_cb(x, n, t, s):
            chunks.append(x[:, 0].copy())

        def out_cb(outdata, n, t, status):
            if status and getattr(status, "output_underflow", False):
                state["under"] += 1
            buf, key = (stop, "spos") if state["abort"] else (stereo, "pos")
            p = state[key]
            m = max(0, min(n, len(buf) - p))
            outdata[:m] = buf[p:p + m]
            outdata[m:] = 0
            state[key] = p + n
            if m < n:
                raise sd.CallbackStop

        inp = sd.InputStream(device=in_i, channels=1, samplerate=fs, dtype="float32", callback=in_cb)
        out = sd.OutputStream(device=out_i, channels=2, samplerate=FS_PLAY, dtype="float32", callback=out_cb,
                              latency="high", finished_callback=done.set)
        err = None
        try:
            inp.start()
            self._wait(lead_s, abort_check)
            out.start()
            while not done.is_set():
                self.clock.sleep(0.05)
                abort_check()
        except BaseException as e:               # includes KeyboardInterrupt: stop the arcs first
            err = e
            state["abort"] = True
            done.wait(timeout=3.0)
        finally:
            try:
                out.stop(); out.close()
            finally:
                try:
                    if err is None:
                        self.clock.sleep(tail_s)
                finally:
                    inp.stop(); inp.close()
        self.underruns += state["under"]
        if err is not None:
            raise err
        return np.concatenate(chunks).astype(float), fs, state["under"]

    def _wait(self, s, abort_check):
        t = 0.0
        while t < s:
            self.clock.sleep(0.05); t += 0.05
            abort_check()
