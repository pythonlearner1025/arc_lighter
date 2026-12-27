"""Control-frame protocol (PROTOCOL.md): encoder, decoder, range checks."""
from dataclasses import dataclass, asdict
import numpy as np

FS = 44100
SPB = 36                      # samples per bit
BITS = 192
FRAME_SAMPLES = SPB * BITS    # 6912 = 156.7 ms
AMP = 0.25
FLAG_FIRE, FLAG_RAW = 1, 2


def crc16(data: bytes, crc=0xFFFF) -> int:
    """CRC-16/CCITT-FALSE."""
    for b in data:
        crc ^= b << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) & 0xFFFF if crc & 0x8000 else (crc << 1) & 0xFFFF
    return crc


@dataclass(frozen=True)
class Settings:
    """Frame settings. Units: carrier Hz, duties in percent, burst limit set by the tool.
    param_a: balance trim, 0 none, 1..2000 maps to -10..+10 %. param_b: bit 0 = half-period sampling.
    Above a 19 kHz carrier the firmware duty has 11 bits instead of 12."""
    carrier_hz: int = 15625          # defaults = what the lighter runs today (the baseline for every comparison)
    base_duty_pct: float = 28.0
    depth_pct: float = 17.0
    min_duty_pct: float = 10.0
    raw: bool = False
    algo: int = 0
    param_a: int = 0
    param_b: int = 0

    def key(self):
        return tuple(asdict(self).items())

    def validate(self):
        """Same ranges as the firmware (bench_remote.h benchFrameInRange). Raises ValueError."""
        if not 15625 <= self.carrier_hz <= 25000:
            raise ValueError(f"carrier {self.carrier_hz} Hz outside 15625..25000")
        if not 10.0 <= self.base_duty_pct <= 32.0:
            raise ValueError(f"base duty {self.base_duty_pct} % outside 10..32")
        if self.depth_pct < 0 or round((self.base_duty_pct + self.depth_pct) * 100) > 4500:
            raise ValueError(f"base+depth {self.base_duty_pct + self.depth_pct} % above 45")
        if not 1.0 <= self.min_duty_pct <= self.base_duty_pct:
            raise ValueError("min duty must be 1 % .. base duty")
        if not self.raw and self.algo != 0:
            raise ValueError("algo must be 0 unless raw")
        if not 0 <= self.algo <= 255:
            raise ValueError("algo outside 0..255")
        if not 0 <= self.param_a <= 2000:
            raise ValueError("param A (balance trim) outside 0..2000")
        if self.param_b not in (0, 1):
            raise ValueError("param B: only bit 0 (half-period sampling) may be set")


def _u(v, n):
    return int(round(v)).to_bytes(n, "big")


def build_frame(s: Settings, seq: int, fire: bool, burst_limit_ms: int) -> bytes:
    s.validate()
    if not 0 <= burst_limit_ms <= 15000:
        raise ValueError("burst limit outside 0..15000 ms")
    flags = (FLAG_FIRE if fire else 0) | (FLAG_RAW if s.raw else 0)
    body = (bytes([1, seq & 255, flags, s.algo]) + _u(s.carrier_hz, 2)
            + _u(s.base_duty_pct * 100, 2) + _u(s.depth_pct * 100, 2) + _u(s.min_duty_pct * 100, 2)
            + _u(burst_limit_ms, 2) + _u(s.param_a, 2) + _u(s.param_b, 2))
    assert len(body) == 18
    return bytes([0xAA, 0xAA, 0xD3, 0x91]) + body + _u(crc16(body), 2)


def parse_frame(b: bytes):
    """Return dict or None when preamble, sync, version or CRC is wrong."""
    if len(b) != 24 or b[:4] != bytes([0xAA, 0xAA, 0xD3, 0x91]) or b[4] != 1:
        return None
    if crc16(b[4:22]) != int.from_bytes(b[22:24], "big"):
        return None
    g = lambda o: int.from_bytes(b[o:o + 2], "big")
    return dict(seq=b[5], fire=bool(b[6] & 1), raw=bool(b[6] & 2), algo=b[7], carrier_hz=g(8),
                base=g(10) / 100, depth=g(12) / 100, min_duty=g(14) / 100, limit_ms=g(16),
                a=g(18), b=g(20))


_t = np.arange(SPB)
_ONE = np.sin(2 * np.pi * _t / SPB)
_ZERO = np.sin(2 * np.pi * 2 * _t / SPB)


def modulate(data: bytes) -> np.ndarray:
    bits = np.unpackbits(np.frombuffer(data, np.uint8))
    return AMP * np.concatenate([_ONE if b else _ZERO for b in bits])


def demodulate(x: np.ndarray):
    """Find frames in a control-channel signal. Returns list of (sample_index, frame dict)."""
    x = np.asarray(x, float)
    n = len(x) // SPB - 1
    if n < BITS:
        return []
    out, seen = [], set()
    c1 = np.exp(-2j * np.pi * _t / SPB)
    c0 = np.exp(-2j * np.pi * 2 * _t / SPB)
    sync = np.unpackbits(np.frombuffer(bytes([0xAA, 0xAA, 0xD3, 0x91]), np.uint8))
    for o in range(SPB):
        cells = x[o:o + n * SPB].reshape(-1, SPB)
        bits = (np.abs(cells @ c1) > np.abs(cells @ c0)).astype(np.uint8)
        # preamble+sync search over the bit stream
        if len(bits) < 32:
            continue
        win = np.lib.stride_tricks.sliding_window_view(bits, 32)
        for i in np.flatnonzero((win == sync).all(axis=1)):
            if i + BITS > len(bits):
                continue
            f = parse_frame(np.packbits(bits[i:i + BITS]).tobytes())
            if f:
                pos = o + i * SPB
                if pos not in seen and not any(abs(pos - p) < SPB for p in seen):
                    seen.add(pos)
                    out.append((pos, f))
    return sorted(out, key=lambda t: t[0])
