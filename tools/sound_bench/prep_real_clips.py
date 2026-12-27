"""Decode (ffmpeg only), pick passage, loudness-match, write clips. Run with -I."""
import sys, json, os, subprocess, numpy as np
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from soundbench import dsp
from soundbench.config import RESULTS_DIR, CLIPS_DIR
import soundfile as sf
R = os.path.join(RESULTS_DIR, "real", "")      # downloads.json: {name: {"file": path of the downloaded recording}}
OUT = os.path.join(CLIPS_DIR, "")
os.makedirs(OUT, exist_ok=True)
FS = 44100; DUR = 6.5; TARGET = -23.0
man = json.load(open(R + "downloads.json"))
def decode(path):
    p = subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-i", path, "-ac", "1", "-ar", str(FS), "-f", "f32le", "-"], capture_output=True, check=True)
    return np.frombuffer(p.stdout, np.float32).astype(np.float64)
def pick(x, speech=False):
    n = int(DUR * FS); hop = int(0.5 * FS); fr = int(0.1 * FS)
    nf = len(x) // fr
    rms = 20*np.log10(np.sqrt(np.mean(x[:nf*fr].reshape(nf, fr)**2, 1)) + 1e-9)
    gl = np.percentile(rms, 95)
    best = None
    lo, hi = max(int(8*FS), int(.15*len(x))), min(len(x) - n - int(8*FS), int(.8*len(x)))   # skip intro/outro fades
    for s in range(lo, hi, hop):
        w = x[s:s+n]
        if np.sum(np.abs(w) > 0.99) > 20: continue
        r = rms[s//fr:(s+n)//fr]
        q = np.percentile(r, 10 if speech else 5)
        edge = min(r[:5].mean(), r[-5:].mean())
        # steady, clearly audible, no silence: high low-percentile, low spread
        sc = q - 0.3*np.std(r) + 0.2*edge - abs(np.mean(r) - gl)*0.5
        if best is None or sc > best[0]: best = (sc, s)
    return best[1]/FS
res = {}
for k, v in man.items():
    x = decode(v["file"])
    t0 = pick(x, speech=(k == "fin_speech"))
    n = int(DUR * FS); w = x[int(t0*FS):int(t0*FS)+n].copy()
    w -= np.mean(w)
    f = int(0.02 * FS); w[:f] *= np.linspace(0, 1, f); w[-f:] *= np.linspace(1, 0, f)
    l0 = dsp.lufs(w, FS)
    w *= 10**((TARGET - l0)/20)
    pk = 20*np.log10(np.max(np.abs(w)))
    res[k] = dict(start_s=round(t0, 2), dur_s=DUR, lufs=round(dsp.lufs(w, FS), 2), peak_db=round(pk, 2), src_dur_s=round(len(x)/FS, 1))
    sf.write(OUT + k + ".wav", w.astype(np.float32), FS, subtype="FLOAT")
    print(k, res[k])
json.dump(res, open(OUT + "prep.json", "w"), indent=1)
