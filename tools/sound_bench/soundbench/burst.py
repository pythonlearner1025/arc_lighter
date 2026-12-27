"""Build one burst (stereo stream) from several trials, and align the recording to it."""
from dataclasses import dataclass, field
import numpy as np
from scipy import signal
from . import dsp
from .protocol import (Settings, build_frame, modulate, FRAME_SAMPLES as F, FS)

CHIRP_S = 0.2
GAP_S = 0.3            # arcs on, left silent, between trials
HOLD_S = 0.2
START_FRAMES = 5       # FIRE frames before the left signal starts (3 are needed to start the arcs)
PRELUDE_S = 2.0        # FIRE=0 frames and silence first, so the Bluetooth link settles
STOP_FRAMES = 3
LEAD_NOISE_S = 2.0     # recorded before playback starts
TAIL_REC_S = 1.0       # recorded after the stream ends
MAX_BURST_S = 13.0     # arc time planned for one burst (firmware limit 15 s)


@dataclass
class Trial:
    """One test. left = what is sent to the arcs (44.1 kHz float, -1..1).
    reference = the original audio the score compares with (default: left itself)."""
    name: str
    kind: str                      # sweep | multitone | silence | steps | program | custom
    left: np.ndarray
    settings: Settings = field(default_factory=Settings)
    reference: np.ndarray = None
    meta: dict = field(default_factory=dict)
    holdout: bool = False
    is_reference: bool = False     # repeatability trial

    def __post_init__(self):
        self.left = np.asarray(self.left, float)
        if self.reference is None:
            self.reference = self.left
        if np.max(np.abs(self.left), initial=0) > 1.0:
            raise ValueError(f"trial {self.name}: left channel above full scale")

    @property
    def seconds(self):
        return len(self.left) / FS


@dataclass
class Burst:
    trials: list
    settings: Settings
    stereo: np.ndarray             # (n, 2) float32
    t_fire: int                    # sample of first FIRE frame
    n_fire_frames: int
    starts: list                   # sample of each trial's first sample
    head: int
    tail: int
    limit_ms: int
    seq_next: int
    stop_stereo: np.ndarray = None   # FIRE=0 frames, played at once on abort

    @property
    def arc_s(self):               # upper bound: includes the frame that carries the stop
        return (self.n_fire_frames + 1) * F / FS

    @property
    def seconds(self):
        return len(self.stereo) / FS


def burst_content_s(trials):
    n = START_FRAMES * F / FS + CHIRP_S + GAP_S
    for t in trials:
        n += t.seconds + GAP_S
    return n + CHIRP_S + HOLD_S


def burst_arc_s(trials):
    return (int(np.ceil(burst_content_s(trials) * FS / F)) + 1) * F / FS


def pack(trials, rng, max_arc_s=MAX_BURST_S):
    """Group by identical settings (the firmware starts only on equal settings and the carrier
    changes only with outputs off), shuffle, fill bursts up to max_arc_s."""
    groups = {}
    for t in trials:
        t.settings.validate()
        groups.setdefault(t.settings.key(), []).append(t)
    bursts = []
    for g in groups.values():
        order = list(rng.permutation(len(g)))
        cur = []
        for i in order:
            t = g[i]
            if burst_arc_s([t]) > max_arc_s:
                raise ValueError(f"trial {t.name} ({t.seconds:.1f} s) does not fit one burst of {max_arc_s} s")
            if cur and burst_arc_s(cur + [t]) > max_arc_s:
                bursts.append(cur); cur = []
            cur.append(t)
        if cur:
            bursts.append(cur)
    return bursts


def build_burst(trials, seq0=0, prelude_s=PRELUDE_S):
    s = trials[0].settings
    assert all(t.settings == s for t in trials)
    ch = dsp.chirp(FS, CHIRP_S) * 0.5
    n_pre = int(np.ceil(prelude_s * FS / F))
    t_fire = n_pre * F
    left_start = t_fire + START_FRAMES * F
    segs, starts = [], []
    pos = left_start
    pieces = [(pos, ch)]; head = pos
    pos += len(ch) + int(GAP_S * FS)
    for t in trials:
        starts.append(pos)
        pieces.append((pos, t.left))
        pos += len(t.left) + int(GAP_S * FS)
    tail = pos
    pieces.append((pos, ch))
    pos += len(ch) + int(HOLD_S * FS)
    n_fire = int(np.ceil((pos - t_fire) / F))
    total_frames = n_pre + n_fire + STOP_FRAMES
    n = total_frames * F
    left = np.zeros(n)
    for p, x in pieces:
        left[p:p + len(x)] = x
    arc_s = (n_fire + 1) * F / FS
    limit_ms = int(np.ceil(arc_s * 1000)) + 1000
    if limit_ms > 15000:
        raise ValueError("burst would exceed the 15 s limit")
    right = np.zeros(n)
    seq = seq0
    for k in range(total_frames):
        fire = n_pre <= k < n_pre + n_fire
        right[k * F:(k + 1) * F] = modulate(build_frame(s, seq, fire, limit_ms))
        seq = (seq + 1) & 255
    stereo = np.stack([left, right], axis=1).astype(np.float32)
    stop = np.zeros((4 * F, 2), np.float32)
    for k in range(4):
        stop[k * F:(k + 1) * F, 1] = modulate(build_frame(s, (seq + k) & 255, False, limit_ms))
    return Burst(trials, s, stereo, t_fire, n_fire, starts, head, tail, limit_ms, seq, stop)


# ---------------------------------------------------------------- alignment
@dataclass
class Alignment:
    ok: bool
    delay_s: float = np.nan        # recording time of the head chirp minus stream time
    drift_ppm: float = np.nan      # recording seconds per stream second, minus 1
    psr_head: float = 0.0
    psr_tail: float = 0.0
    rec_al: np.ndarray = None      # recording resampled onto the stream time grid, fs_rec
    noise: np.ndarray = None       # room noise before the arcs fired, from the raw recording
    fs: int = 48000
    note: str = ""

    def seg(self, a_s, b_s):
        i, j = int(round(a_s * self.fs)), int(round(b_s * self.fs))
        return self.rec_al[max(i, 0):j]


PSR_MIN = 12.0


def _top_peaks(env, fs, k=12):
    pk, _ = signal.find_peaks(env, distance=int(0.05 * fs))
    pk = pk[np.argsort(env[pk])[::-1][:k]]
    return pk


def align(rec, fs, burst):
    """Find the head and tail chirps, estimate delay and clock drift, resample the recording
    onto stream time. Returns Alignment (ok False when no arc sound is found)."""
    rec = np.asarray(rec, float)
    tmpl = dsp.chirp(fs, CHIRP_S) * 0.5
    if len(rec) < len(tmpl) * 4:
        return Alignment(False, note="recording too short", fs=fs)
    c, env = dsp.matched(rec, tmpl)
    med = np.median(env) + 1e-18
    th, tt = burst.head / FS, burst.tail / FS
    dt = tt - th
    peaks = _top_peaks(env, fs)
    best = None
    tol = max(0.05, dt * 2e-3)
    for i in peaks:
        for j in peaks:
            sep = (j - i) / fs
            if abs(sep - dt) < tol:
                sc = min(env[i], env[j])
                if best is None or sc > best[0]:
                    best = (sc, i, j)
    if best is None:
        top = env[peaks[0]] / med if len(peaks) else 0
        return Alignment(False, psr_head=top, note="no chirp pair found", fs=fs)
    _, i, j = best
    psr_h, psr_t = env[i] / med, env[j] / med
    if min(psr_h, psr_t) < PSR_MIN:
        return Alignment(False, psr_head=psr_h, psr_tail=psr_t, note="chirp too weak", fs=fs)
    # the matched filter aligns the centre of the chirp, also when the clock drift stretches it
    tau_h = dsp.parabolic(env, i) / fs + CHIRP_S / 2
    tau_t = dsp.parabolic(env, j) / fs + CHIRP_S / 2
    th += CHIRP_S / 2
    s = (tau_t - tau_h) / dt
    n = int(np.ceil(len(burst.stereo) / FS * fs))
    t = np.arange(n) / fs
    p = (tau_h + s * (t - th)) * fs
    rec_al = dsp.warp(rec, p)
    tau0 = tau_h + s * (burst.t_fire / FS - th)
    n0, n1 = int(0.15 * fs), int((tau0 - 0.1) * fs)
    noise = rec[n0:max(n0, n1)][-6 * fs:]
    note = "" if abs(s - 1) < 1e-3 else "drift above 1000 ppm"
    return Alignment(True, tau_h - th, (s - 1) * 1e6, float(psr_h), float(psr_t), rec_al, noise, fs, note)
