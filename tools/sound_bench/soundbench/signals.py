"""Test signals and program clips. Test signals and synthetic clips are generated here, deterministically.
Real clips (public domain / CC0 recordings) are listed in ../clips_manifest.json and stored outside the repo.
All clips: mono, 44.1 kHz, float, RMS -18 dBFS or peak -1 dBFS, whichever is lower."""
import hashlib, json, os
import numpy as np
import soundfile as sf
from scipy import signal as sg
from .config import CLIPS_DIR

FS = 44100
TWO_PI = 2 * np.pi


def _fade(x, fs=FS, ms=10.0):
    n = int(fs * ms / 1000)
    w = np.ones(len(x))
    r = 0.5 - 0.5 * np.cos(np.pi * np.arange(n) / n)
    w[:n] = r
    w[-n:] = r[::-1]
    return x * w


# ------------------------------------------------------------ measurement signals
def sweep(T=3.0, f1=20.0, f2=20000.0, level_db=-10.0, tail=0.5, fs=FS):
    """Exponential sweep (Farina). Returns (left, meta). level_db = peak dBFS."""
    t = np.arange(int(T * fs)) / fs
    L = np.log(f2 / f1)
    x = np.sin(TWO_PI * f1 * T / L * (np.exp(t / T * L) - 1))
    x = _fade(x, fs, 5.0) * 10 ** (level_db / 20)
    return np.concatenate([x, np.zeros(int(tail * fs))]), dict(T=T, f1=f1, f2=f2, level_db=level_db, tail=tail)


def multitone_freqs():
    idx = np.arange(20)
    tones = 125.0 * 2 ** (idx / 3)
    keep = (idx % 4) != 3
    return tones[keep], tones[~keep]       # tones, gap centres


def multitone(dur=2.0, rms_db=-18.0, fs=FS):
    """Tones every 1/3 octave from 125 Hz, every 4th slot left empty (gap). Schroeder phases."""
    tones, gaps = multitone_freqs()
    t = np.arange(int(dur * fs)) / fs
    n = len(tones)
    x = np.zeros(len(t))
    for k, f in enumerate(tones):
        x += np.sin(TWO_PI * f * t - np.pi * k * (k + 1) / n)
    x = _fade(x, fs, 20.0)
    x *= 10 ** (rms_db / 20) / np.sqrt(np.mean(x[int(.1 * fs):-int(.1 * fs)] ** 2))
    return x, dict(tones=tones.tolist(), gaps=gaps.tolist(), rms_db=rms_db, dur=dur,
                   crest_db=float(20 * np.log10(np.max(np.abs(x)) / np.sqrt(np.mean(x ** 2)))))


def silence(dur=1.5, fs=FS):
    return np.zeros(int(dur * fs)), dict(dur=dur)


def steps(f=1000.0, levels_db=(-42, -36, -30, -24, -18, -12, -6, 0), step_dur=0.35, fs=FS):
    """Stepped tone levels (peak dBFS). 5 ms ramps between steps."""
    out, n = [], int(step_dur * fs)
    t = np.arange(n) / fs
    for L in levels_db:
        s = np.sin(TWO_PI * f * t) * 10 ** (L / 20)
        out.append(_fade(s, fs, 5.0))
    return np.concatenate(out), dict(f=f, levels_db=list(levels_db), step_dur=step_dur)


# ------------------------------------------------------------ musical building blocks
def _adsr(n, fs, a, d, s, r):
    na, nd, nr = int(a * fs), int(d * fs), int(r * fs)
    e = np.ones(n) * s
    na = min(na, n)
    e[:na] = np.linspace(0, 1, na, endpoint=False) if na else 1
    nd = min(nd, n - na)
    e[na:na + nd] = np.linspace(1, s, nd)
    nr = min(nr, n)
    if nr:
        e[-nr:] *= np.linspace(1, 0, nr)
    return e


def _mid(m):
    return 440.0 * 2 ** ((m - 69) / 12)


def _place(buf, x, start, fs=FS):
    i = int(start * fs)
    if i >= len(buf):
        return
    x = x[:len(buf) - i]
    buf[i:i + len(x)] += x


def _flute(f, dur, rng, fs=FS):
    n = int((dur + .15) * fs)
    t = np.arange(n) / fs
    vib = 1 + 0.006 * np.sin(TWO_PI * 5.5 * t) * np.minimum(t / .3, 1)
    ph = TWO_PI * np.cumsum(f * vib) / fs
    x = np.sin(ph) + .35 * np.sin(2 * ph) + .12 * np.sin(3 * ph) + .05 * np.sin(4 * ph)
    br = sg.lfilter(*sg.butter(2, [2000, 6000], 'bp', fs=fs), rng.standard_normal(n)) * 0.04
    return (x + br) * _adsr(n, fs, .04, .08, .8, .12)


def _piano(f, dur, rng, fs=FS, vel=1.0):
    n = int((dur + 1.0) * fs)
    t = np.arange(n) / fs
    x = np.zeros(n)
    B = 2e-4
    tau0 = 3.0 * (261.6 / f) ** 0.4
    for k in range(1, 16):
        fk = f * k * np.sqrt(1 + B * k * k)
        if fk > 16000:
            break
        a = vel / k ** 1.15 * (1 + 0.5 * np.sin(k * 1.7))
        d1 = np.exp(-t / (tau0 / (1 + .35 * k)))
        for det in (-0.4, 0.4):
            x += a * 0.5 * np.sin(TWO_PI * (fk + det * k * .05) * t + rng.uniform(0, 6.28)) * d1
    ham = sg.lfilter(*sg.butter(2, [800, 4000], 'bp', fs=fs), rng.standard_normal(n)) * np.exp(-t / .012) * .15 * vel
    x = (x + ham) * np.minimum(t / .002, 1)
    return x * np.minimum(1, (dur + 1.0 - t) / .3)


def _string_pad(f, dur, rng, fs=FS):
    n = int((dur + .5) * fs)
    t = np.arange(n) / fs
    x = np.zeros(n)
    for cents in (-9, -3, 3, 9):
        fc = f * 2 ** (cents / 1200)
        vib = 1 + 0.003 * np.sin(TWO_PI * (5 + rng.uniform(-.4, .4)) * t + rng.uniform(0, 6))
        ph = TWO_PI * np.cumsum(fc * vib) / fs
        for k in range(1, int(min(12000, fs / 2.2) / fc) + 1):
            x += np.sin(k * ph + rng.uniform(0, 6.28)) / k ** 1.3
    return x * _adsr(n, fs, .25, .2, .85, .45) * .3


_VOWELS = {'a': (800, 1150, 2900), 'e': (400, 1600, 2700), 'i': (270, 2100, 3000),
           'o': (450, 800, 2830), 'u': (325, 700, 2530)}


def _voice(f0, dur, vowel, rng, fs=FS):
    n = int((dur + .1) * fs)
    t = np.arange(n) / fs
    vib = 1 + 0.012 * np.sin(TWO_PI * 5.8 * t) * np.minimum(t / .4, 1) + 0.002 * rng.standard_normal(n).cumsum() / 200
    ph = TWO_PI * np.cumsum(f0 * vib) / fs
    src = np.zeros(n)
    for k in range(1, int(9000 / f0)):
        src += np.sin(k * ph) / k ** 1.6          # about -12 dB/oct glottal tilt
    src += 0.02 * rng.standard_normal(n)          # aspiration
    y = np.zeros(n)
    for fr, bw, g in zip(_VOWELS[vowel], (80, 100, 140), (1.0, .6, .3)):
        w0 = fr / (fs / 2)
        b, a = sg.iirpeak(w0, fr / bw)
        y += g * sg.lfilter(b, a, src)
    return y * _adsr(n, fs, .05, .1, .9, .12)


def _drum(kind, rng, fs=FS):
    n = int(.5 * fs)
    t = np.arange(n) / fs
    if kind == 'kick':
        f = 45 + 90 * np.exp(-t / .03)
        x = np.sin(TWO_PI * np.cumsum(f) / fs) * np.exp(-t / .16)
        x += .3 * rng.standard_normal(n) * np.exp(-t / .004)
    elif kind == 'snare':
        nz = sg.lfilter(*sg.butter(2, [900, 9000], 'bp', fs=fs), rng.standard_normal(n))
        x = nz * np.exp(-t / .09) * .8 + np.sin(TWO_PI * 190 * t) * np.exp(-t / .06) * .6
    elif kind == 'hat':
        nz = sg.lfilter(*sg.butter(3, 7000, 'hp', fs=fs), rng.standard_normal(n))
        x = nz * np.exp(-t / .03) * .35
    elif kind == 'open':
        nz = sg.lfilter(*sg.butter(3, 6000, 'hp', fs=fs), rng.standard_normal(n))
        x = nz * np.exp(-t / .16) * .3
    else:  # tom
        f = 110 + 50 * np.exp(-t / .05)
        x = np.sin(TWO_PI * np.cumsum(f) / fs) * np.exp(-t / .2)
    return x


def _bell(f, dur, fs=FS):
    n = int((dur + 1.2) * fs)
    t = np.arange(n) / fs
    x = np.zeros(n)
    for r, a, tau in ((1, 1, .9), (2.76, .5, .5), (5.4, .3, .25), (8.93, .15, .12)):
        if f * r < 16000:
            x += a * np.sin(TWO_PI * f * r * t) * np.exp(-t / tau)
    return x * np.minimum(t / .001, 1)


def _bass(f, dur, fs=FS):
    n = int((dur + .1) * fs)
    t = np.arange(n) / fs
    x = np.sin(TWO_PI * f * t) + .4 * np.sin(TWO_PI * 2 * f * t) + .15 * np.sin(TWO_PI * 3 * f * t)
    return x * _adsr(n, fs, .01, .1, .7, .08)


def _finish(x, fs=FS):
    x = x - np.mean(x)
    x = _fade(x, fs, 20.0)
    g = min(10 ** (-18 / 20) / np.sqrt(np.mean(x ** 2)), 10 ** (-1 / 20) / np.max(np.abs(x)))
    return (x * g).astype(float)


# ------------------------------------------------------------ the clips
def _clip_melody(rng):
    # original pentatonic tune, 7 s at 100 bpm (0.6 s per beat)
    notes = [(69, 1), (72, 1), (74, 2), (76, 1), (74, 1), (72, 1), (69, 1), (67, 2), (69, 1), (72, 1), (76, 1.5), (74, .5), (72, 1.5)]
    buf = np.zeros(int(7.2 * FS)); t = .1
    for m, b in notes:
        d = b * .5
        if t + d > 7.0:
            break
        _place(buf, _flute(_mid(m), d, rng), t); t += d
    return buf


def _clip_piano(rng):
    buf = np.zeros(int(6.5 * FS))
    chords = [(48, (60, 64, 67, 72)), (53, (60, 65, 69, 72)), (55, (59, 62, 67, 71)), (48, (60, 64, 67, 76))]
    for bar, (bass, ch) in enumerate(chords):
        t0 = .1 + bar * 1.6
        _place(buf, _piano(_mid(bass), 1.6, rng, vel=1.0), t0)
        for i, m in enumerate(list(ch) + [ch[2], ch[1], ch[2], ch[3]]):
            _place(buf, _piano(_mid(m), .6, rng, vel=.55 + .1 * (i % 2)), t0 + i * .2)
    return buf


def _clip_strings(rng):
    buf = np.zeros(int(7 * FS))
    chords = [(57, 60, 64, 69), (53, 60, 65, 69), (55, 59, 62, 67), (52, 59, 64, 67)]
    for i, ch in enumerate(chords):
        for m in ch:
            _place(buf, _string_pad(_mid(m), 1.9, rng), .05 + i * 1.7)
    mel = [(76, 1.7), (77, 1.7), (79, 1.7), (76, 1.7)]
    for i, (m, d) in enumerate(mel):
        _place(buf, _string_pad(_mid(m), d - .1, rng) * 1.2, .05 + i * 1.7)
    return buf


def _clip_voice(rng):
    buf = np.zeros(int(6.5 * FS))
    seq = [(57, 'a', .7), (60, 'o', .5), (62, 'e', 1.0), (60, 'a', .5), (57, 'u', .5), (55, 'o', 1.0), (57, 'i', .6), (62, 'a', 1.4)]
    t = .1
    for m, v, d in seq:
        if t + d > 6.3:
            break
        _place(buf, _voice(_mid(m), d, v, rng), t); t += d
    return buf


def _drum_pattern(buf, rng, bpm, t0=.05, bars=4, fill=True):
    beat = 60 / bpm
    for b in range(bars):
        for i in range(8):
            tt = t0 + (b * 8 + i) * beat / 2
            if i in (0, 4) or (i == 5 and b % 2):
                _place(buf, _drum('kick', rng), tt)
            if i in (2, 6):
                _place(buf, _drum('snare', rng), tt)
            _place(buf, _drum('open' if i == 7 and b % 2 else 'hat', rng) * (1 if i % 2 == 0 else .6), tt)
        if fill and b == bars - 1:
            for j, k in enumerate(('snare', 'tom', 'tom', 'kick')):
                _place(buf, _drum(k, rng), t0 + (b * 8 + 6) * beat / 2 + j * beat / 4)


def _clip_drums(rng):
    buf = np.zeros(int(6.4 * FS))
    _drum_pattern(buf, rng, 125, bars=3)
    return buf


def _clip_fullmix(rng):
    buf = np.zeros(int(8.2 * FS))
    beat = .6                                   # 100 bpm
    _drum_pattern(buf, rng, 100, bars=4)
    roots = [45, 41, 43, 40]
    chords = [(57, 60, 64), (53, 57, 60), (55, 59, 62), (52, 59, 64)]
    for bar in range(4):
        for i in range(4):
            _place(buf, _bass(_mid(roots[bar]), beat * .9), .05 + (bar * 4 + i) * beat)
        for m in chords[bar]:
            _place(buf, _piano(_mid(m), 1.9, rng, vel=.5), .05 + bar * 4 * beat)
    t = 1.25
    for m, b in [(76, 1), (79, 1), (81, 2), (77, 1), (76, 1), (74, 2), (72, 1), (74, 1), (76, 2)]:
        if t + b * beat > 8.0:
            break
        _place(buf, _flute(_mid(m), b * beat, rng) * 1.1, t)
        t += b * beat
    return buf


def _clip_christmas(rng):
    """Jingle Bells, first chorus line (J. Pierpont, 1857, public domain). 16 beats at 120 bpm = 8 s."""
    E, G, C, D = 64, 67, 60, 62
    mel = [(E, 1), (E, 1), (E, 2), (E, 1), (E, 1), (E, 2), (E, 1), (G, 1), (C, 1.5), (D, .5), (E, 4)]
    buf = np.zeros(int(8.6 * FS)); beat = .5; t = .1
    for m, b in mel:
        _place(buf, _bell(_mid(m + 12), b * beat) * .8, t)
        _place(buf, _piano(_mid(m), b * beat, rng, vel=.45), t)
        t += b * beat
    for bar, (root, ch) in enumerate([(48, (64, 67)), (48, (64, 67)), (48, (64, 67)), (43, (62, 65))]):
        t0 = .1 + bar * 2.0
        for i in range(4):
            _place(buf, _bass(_mid(root), .4), t0 + i * .5)
            if i % 2:
                for m in ch:
                    _place(buf, _piano(_mid(m - 12 + 12), .3, rng, vel=.3), t0 + i * .5)
    # sleigh bells on every 8th note
    for i in range(0, 32):
        nz = sg.lfilter(*sg.butter(2, [4500, 9000], 'bp', fs=FS), rng.standard_normal(int(.08 * FS))) * np.exp(-np.arange(int(.08 * FS)) / (.02 * FS))
        _place(buf, nz * .18, .1 + i * .25)
    return buf


CLIPS = {
    "melody": (_clip_melody, "solo melody: original pentatonic tune on additive flute synth"),
    "piano": (_clip_piano, "piano: inharmonic partials with hammer noise, arpeggiated chords"),
    "strings": (_clip_strings, "strings: detuned band-limited saw ensemble, slow attack"),
    "voice": (_clip_voice, "voice: glottal source through 3 formant resonators, sung vowels"),
    "drums": (_clip_drums, "drums: synthesised kick, snare, hats, toms, 125 bpm with a fill"),
    "fullmix": (_clip_fullmix, "full mix: bass, piano chords, flute melody, drums"),
    "christmas": (_clip_christmas, "Jingle Bells chorus (J. Pierpont 1857, public domain) on bells, piano, bass, sleigh bells"),
}
HOLDOUT = ("voice", "drums", "christmas")     # the loop never tunes on these
DEV = tuple(k for k in CLIPS if k not in HOLDOUT)
LICENCE = "CC0 1.0 (generated by this repo; tune is public domain)"
SOURCE = "synthesised by tools/sound_bench/soundbench/signals.py, fixed random seed, no downloaded audio"


_CACHE = {}


# ---- real recordings (public domain / CC0). The audio lives OUTSIDE the repo (CLIPS_DIR); the repo holds only
# clips_manifest.json: title, performer, source URL, licence, excerpt start, and the sha256 of each processed wav.
MANIFEST_PATH = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "clips_manifest.json")


def real_manifest():
    if not os.path.exists(MANIFEST_PATH):
        return {}
    return json.load(open(MANIFEST_PATH))["clips"]


def real_names(split):
    """Names of the real clips of one split: "dev" or "final"."""
    return tuple(k for k, v in real_manifest().items() if v["split"] == split)


def _load_real(name, fs):
    m = real_manifest()[name]
    path = os.path.join(CLIPS_DIR, m["file"])
    if not os.path.exists(path):
        raise FileNotFoundError(f"real clip {name}: {path} missing. Rebuild it from the source URL in clips_manifest.json "
                                f"(see README, 'Real clips'), or use synthetic clips (synthetic=True)")
    h = hashlib.sha256(open(path, "rb").read()).hexdigest()
    if h != m["sha256"]:
        raise ValueError(f"real clip {name}: file changed (sha256 {h[:12]} != manifest {m['sha256'][:12]})")
    x, f = sf.read(path, dtype="float64")
    assert f == FS and x.ndim == 1
    return x


def clip(name, fs=FS):
    """Program clip, 5 to 8 s. Returns a copy. Synthetic names are in CLIPS, real names in clips_manifest.json."""
    if name in real_manifest() and name not in CLIPS:
        if name not in _CACHE:
            _CACHE[name] = _load_real(name, fs)
        return _CACHE[name].copy()
    if name not in _CACHE:
        fn, _ = CLIPS[name]
        seed = sum(map(ord, name)) * 7919
        _CACHE[name] = _finish(fn(np.random.default_rng(seed))[:int(8.0 * fs)], fs)
    return _CACHE[name].copy()


def clip_table(real=True, synthetic=True):
    rows = []
    if real:
        for k, v in real_manifest().items():
            rows.append(dict(name=k, split="holdout" if v["split"] == "final" else "dev", kind="real",
                             seconds=v["dur_s"], description=f'{v["role"]}: {v["title"]}', performer=v["performer"],
                             source=v["source_page"], licence=v["licence"], start_s=v["start_s"]))
    if synthetic:
        rows += [dict(name=k, split="holdout" if k in HOLDOUT else "dev", kind="synthetic", seconds=round(len(clip(k)) / FS, 2),
                      description=d, performer="synthesised", source=SOURCE, licence=LICENCE) for k, (_, d) in CLIPS.items()]
    return rows


def is_holdout(name):
    """Synthetic holdout clips and every real "final" clip: the loop never tunes on these."""
    return name in HOLDOUT or (name in real_manifest() and real_manifest()[name]["split"] == "final")
