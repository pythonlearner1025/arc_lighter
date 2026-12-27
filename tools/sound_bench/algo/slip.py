"""Delay of the arcs against the sent stream over time.  A jump = the audio ring ran empty (firmware refills 1024 samples = 23 ms).
python slip.py RUN_DIR ..."""
import glob
import sys
import numpy as np
import scipy.signal as sg
import soundfile as sf
import modelbridge
import arcsim as A

SOS = sg.butter(4, [500, 9000], "band", fs=48000, output="sos")


def track(mic, left, fs=48000, win=0.12, hop=0.03, d0=(1.9, 3.2)):
    """[(stream time, delay s, peak over median)] for windows that carry sound"""
    x = sg.sosfiltfilt(SOS, sg.resample_poly(left, 160, 147))
    y = sg.sosfiltfilt(SOS, mic)
    n, out = int(win * fs), []
    for i in range(0, len(x) - n, int(hop * fs)):
        s = x[i:i + n]
        if np.std(s) < 0.02:
            continue
        a, b = i + int(d0[0] * fs), min(i + int(d0[1] * fs) + n, len(y))
        if b - a < 2 * n:
            continue
        c = np.abs(sg.hilbert(sg.fftconvolve(y[a:b], s[::-1], "valid")))
        k = int(np.argmax(c))
        out.append((i / fs, (a + k - i) / fs, c[k] / np.median(c)))
    return np.array(out)


if __name__ == "__main__":
    for run in sys.argv[1:]:
        for p in sorted(glob.glob(run + "/raw_burst*_mic.wav")):
            mic, fs = sf.read(p)
            sent, _ = sf.read(p.replace("_mic", "_sent"))
            t = track(mic, sent[:, 0])
            t = t[t[:, 2] > 8]
            if len(t) < 3:
                print(p[-19:-8], "no sound"); continue
            seg = [[t[0]]]
            for r in t[1:]:
                if abs(r[1] - np.median([q[1] for q in seg[-1]])) > 0.004:
                    seg.append([r])
                else:
                    seg[-1].append(r)
            seg = [s for s in seg if len(s) >= 3]
            print(p[-19:-8], " ".join("[%.2f-%.2f s: %.1f ms]" % (s[0][0] , s[-1][0] + 0.12, 1e3 * np.median([q[1] for q in s])) for s in seg))
