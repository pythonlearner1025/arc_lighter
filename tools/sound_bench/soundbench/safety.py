"""Safety rules of PROTOCOL.md "Rules in the Mac tool", in one place."""
import json, os, time
from .config import DEVICE_NAME, MIC_NAME, ARC_BUDGET_S, ARC_TOTAL_LIMIT_S


class SafetyRefusal(RuntimeError):
    """The run must not start."""


class BudgetError(SafetyRefusal):
    """The plan needs more arc time than is left."""


class SafetyStop(RuntimeError):
    """The run must stop now. reason: usb | no_arc_sound | budget | ctrl_c"""
    def __init__(self, reason, msg=""):
        super().__init__(f"{reason}: {msg}")
        self.reason = reason


class Clock:
    def now(self): return time.monotonic()
    def wall(self): return time.time()
    def sleep(self, s): time.sleep(max(0.0, s))


class FakeClock(Clock):
    def __init__(self): self.t = 1000.0; self.slept = 0.0
    def now(self): return self.t
    def wall(self): return self.t
    def sleep(self, s): self.t += max(0.0, s); self.slept += max(0.0, s)


class Ledger:
    """Arc time used since the lighter was last restarted. The firmware locks remote control at
    180 s total until restart, so the tool keeps the count between runs in a file.
    Reset only when the caller says the lighter restarted."""

    def __init__(self, path, clock):
        self.path, self.clock = path, clock
        self.arc_s, self.last_stop, self.last_len = 0.0, -1e9, 0.0
        if path and os.path.exists(path):
            d = json.load(open(path))
            self.arc_s, self.last_stop, self.last_len = d["arc_s"], d["last_stop_wall"], d["last_len_s"]

    def reset(self):
        self.arc_s, self.last_stop, self.last_len = 0.0, -1e9, 0.0
        self.save()

    def save(self):
        if self.path:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            json.dump(dict(arc_s=self.arc_s, last_stop_wall=self.last_stop, last_len_s=self.last_len), open(self.path, "w"))

    def rest_needed(self):
        """Seconds still to wait: rest = max(burst time, 3 s) plus 1 s margin."""
        return max(0.0, self.last_stop + max(self.last_len, 3.0) + 1.0 - self.clock.wall())

    def add(self, arc_s):
        self.arc_s += arc_s
        self.last_len = arc_s
        self.last_stop = self.clock.wall()
        self.save()


class Safety:
    def __init__(self, hw, clock, ledger, live=False, budget_s=ARC_BUDGET_S):
        if budget_s > ARC_TOTAL_LIMIT_S:
            raise SafetyRefusal("budget above the firmware limit of 180 s")
        self.hw, self.clock, self.ledger, self.live, self.budget_s = hw, clock, ledger, live, budget_s
        self.misses = 0
        self.announced = False
        self.run_arc_s = 0.0

    # rules 1, 2, 3 and the volume, before the first burst
    def preflight(self, plan_arc_s):
        hw = self.hw
        if self.ledger.arc_s + plan_arc_s > self.budget_s:
            raise BudgetError(f"plan needs {plan_arc_s:.1f} s of arc time; {self.ledger.arc_s:.1f} s used of "
                              f"{self.budget_s:.0f} s allowed (firmware limit 180 s). At the limit the firmware locks until "
                              f"RESET is pressed on the Feather: ask the user for a heat check first, then pass "
                              f"lighter_restarted=True. Or plan less.")
        if getattr(hw, "is_sim", False):
            return
        if not self.live:
            raise SafetyRefusal("refused: live run needs the --live flag (live=True)")
        self.check_usb()
        outs = [n for n in hw.output_devices()]
        if DEVICE_NAME not in outs:
            raise SafetyRefusal(f'refused: no output device named exactly "{DEVICE_NAME}" '
                                f"(the lighter must be awake and connected). Found: {outs}")
        if MIC_NAME not in hw.input_devices():
            raise SafetyRefusal(f'refused: input device "{MIC_NAME}" not found')
        vol = hw.set_volume_full()
        if vol is None or vol < 0.99:
            raise SafetyRefusal(f"refused: lighter volume is {vol}, not 100 %")

    def check_usb(self):
        ports = self.hw.usb_ports()
        if ports:
            raise SafetyRefusal(f"refused: USB serial port present {ports}; the lighter is on USB")

    def abort_check(self):
        """Called while a burst plays. Raises to stop it."""
        if not getattr(self.hw, "is_sim", False):
            ports = self.hw.usb_ports()
            if ports:
                raise SafetyStop("usb", f"USB port appeared {ports}")

    def announce(self):
        """Rule 2: spoken warning on the Mac speakers before the first burst of a run."""
        if self.announced or getattr(self.hw, "is_sim", False):
            return
        self.hw.speak("Warning. High voltage arcs will fire in five seconds.")
        self.clock.sleep(5.0)
        self.announced = True

    def before_burst(self, arc_s):
        if self.ledger.arc_s + arc_s > self.budget_s:
            raise SafetyStop("budget", f"next burst needs {arc_s:.1f} s; {self.ledger.arc_s:.1f} s used")
        self.abort_check()                     # rule 1 again: USB may have been plugged in since the last burst
        w = self.ledger.rest_needed()
        if w > 0:
            self.clock.sleep(w)

    def after_burst(self, arc_s, heard):
        """Rule 4: two bursts in a row without arc sound stop the run."""
        self.ledger.add(arc_s)
        self.run_arc_s += arc_s
        self.misses = 0 if heard else self.misses + 1
        if self.misses >= 2:
            raise SafetyStop("no_arc_sound", "two bursts in a row gave no arc sound")

    def after_abort(self, arc_s):
        """A burst was cut short (Ctrl-C, USB, error). Count its full planned arc time, the safe side."""
        self.ledger.add(arc_s)
        self.run_arc_s += arc_s
