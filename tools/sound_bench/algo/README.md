# Measured results

Two sessions on the real arcs on 2026-12-24, recorded with a MacBook microphone. The microphone and the room are not calibrated, so only differences inside one session count. The raw recordings are not in the repo.

| Variant | Base width | What it is |
|---|---|---|
| a | 28 % | first sound chain (`audio_dsp.h`), one audio value per period |
| b | 28 % | a + half-period sampling: each arc gets its own audio value |
| c | 32 % | `keepalive.py`: the music sets the arc power, not the width |
| d | 28 % | c at the drive power of a |
| **e** | 28 % | **`loud.py`, half-period sampling. This is in the finished firmware.** |

Variant e is a 180 Hz high-pass (4th order), a slow gain that sees the next 24 ms, +2 dB of drive, and clip-and-filter with uneven limits (13.6 to 45 % width).

## e against b (`session2c_loud.py`)

12 recordings with 44.2 s of arc, on the clips real_band and real_voice.

| e - b, +- 95 % | dB | Verdict |
|---|---|---|
| level | +3.31 +- 0.34 | better |
| clean, room noise included | +1.43 +- 0.15 | better |
| clean, room noise taken off | -0.01 +- 0.30 | same |
| error of the arcs, room noise taken off | +3.32 +- 0.59 | rises with the level |
| images 10-20 kHz | +0.56 +- 2.30 | inside the noise |
| Bark score / combined score | +0.22 +- 0.37 / -0.65 +- 1.10 | inside the noise |

e is louder. It does not make the arcs cleaner, but it stands higher above the room noise. Only two clips were played on the arcs. Against b, the calculated drive power is +2.5 to +3.4 % on four clips and +5.3 % in the worst second.

## a, b, c, d (`session2b_music.py`)

16 recordings with 58.9 s of arc, on the same two clips. +- is the 95 % range of a difference.

| | a | b | c | d | +- |
|---|---|---|---|---|---|
| level that follows the source, dB(A) | -56.0 | -55.7 | -56.0 | -58.4 | 0.5 |
| clean below 10 kHz, dB | 6.7 | 7.4 | 6.9 | 5.0 | 0.7 |
| the same, room noise taken off, dB | 10.6 | 12.0 | 11.1 | 10.2 | 1.2 |
| images 10-20 kHz against music, dB | -1.6 | -11.6 | -7.2 | -11.0 | 3.8 |
| 15.6 kHz line against music, dB | -16.4 | -16.7 | -6.6 | -17.3 | 6.3 |
| calculated drive power against a | 0 | 0 | +30 % | -1 % | |

b lowers the false tones between 10 and 20 kHz by 10 dB. c was better than b in simulation (+0.7 dB level, +1.9 dB clean), but on the arcs it was not, and it needs 30 % more drive power. The simulation had no room noise and no arc noise. The arcs also gave about 1.4 dB less sound than expected at base 32 %, and the cause is not known.

## Arc behaviour (earlier tone tests)

- Strike in cold gas: 22.7 % width.
- Sound power: about zero below 20-21 % width, then almost a straight line.
- Relight at 20 % width after a dark gap: 0.89 after 0.5 ms, 0.60 after 1 ms, 0.06 after 2 ms.

## In the firmware

`loud.render_stream()` is the reference for `arc_sound.h`. It is causal, 1280 samples (29 ms) late, and gives the same result within 0.004 % width (0.07 % for a song at -40 dB). It differs from `render()`, which ran in the session: the loudest part is that of the last 10 s and not of the clip, the gain is at most 8, and in a pause the gain goes back to 1.

The delay from phone to arc is 110 ms, and the audio callback takes 20.8 to 22.3 % of one core.

## Files

| File | What |
|---|---|
| `loud.py` | the final algorithm (e) |
| `keepalive.py`, `algo.py`, `twin.json` | c and d, the blocks that e shares, and the fitted arc curve |
| `session2b_music.py`, `session2c_loud.py`, `common_session.py` | the two sessions. `--plan` prints the arc time. **`--mode live` fires the arcs.** `--analyze DIR` scores saved recordings. |
| `score2.py`, `coherent.py`, `slip.py` | scores and buffer-slip check |
| `noisy.py`, `noisy.npz`, `arcsim.py`, `arc_model.py`, `modelbridge.py` | arc models for offline runs, fitted on the recordings |

The session scripts need numba and the real clips.
