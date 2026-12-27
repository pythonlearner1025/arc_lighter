# sound_bench

A closed-loop sound test for the arc lighter. The Mac plays a stereo stream to the lighter over Bluetooth, with the sound for the arcs on the left and control frames on the right (see PROTOCOL.md). It records the arcs with the Mac microphone, aligns the recording, and scores it. An offline mode replaces the lighter with an arc model.

It needs Python 3 with numpy, scipy, sounddevice and soundfile, plus ffmpeg. Run everything from this directory.
Results and recordings go to `sound_data/` in the root of the repo, which git ignores (`SOUND_BENCH_DIR` overrides).
A live run needs a Mac and the bench firmware ([firmware/README.md](../../firmware/README.md#bench-remote-build-sound-bench-not-for-normal-use)), and it fires the arcs without the lever.

Measured results and the scripts that made them: [algo/README.md](algo/README.md).

## Commands
```
P=python3
$P -m soundbench selftest                      # all tests in parallel (about 1 minute)
$P -m soundbench clips [--write DIR]           # list clips with licences; write wav files
$P -m soundbench devices                       # list audio devices and USB ports (opens no audio)
$P -m soundbench offline --suite standard --seed 1       # whole suite on the arc model
$P -m soundbench offline --suite reference --ref-repeats 5
$P -m soundbench live --live --suite standard --seed 1   # FIRES THE ARCS (see Safety)
$P -m soundbench live --live --lighter-restarted ...     # after RESET: clears the arc-time ledger
$P -m soundbench live --live --suite holdout             # final test on the 5 real held-out clips, once
```

## Live run details
- `Settings()` defaults are the baseline of the comparisons: carrier 15625 Hz, base 28 %, depth 17 %, minimum 10 %, one value per period, no trim. The finished firmware also uses half-period sampling.
- Connect step: if "Arc Lighter" is not an output device that really opens, `hw.ensure_connected()` connects the paired device with IOBluetooth (`bt_connect.swift`) and waits up to 10 s. A stale entry after a lighter restart counts as not connected. This runs only with `--live` and only when no USB port is present; the USB check, `--live` flag and spoken warning are unchanged.
- Raw data: every burst saves `raw_burstNN_mic.wav` (microphone), `raw_burstNN_sent.wav` (the exact stereo stream) and `raw_burstNN_levels.txt` (band levels over time) in the run folder, even when no arc sound is found.

## The call for the loop
```python
run(trials, *, mode="offline"|"live", live=False, model=None, seed=0, ref_repeats=3, ref_settings=None,
    budget_s=170, max_burst_s=13, final=False, lighter_restarted=False, results_dir=None, verbose=True, save=True)
    -> RunResult   (.trials, .get(name), .reference_spread, .arc_time_s, .ledger_arc_s, .stopped, .noisy, .order, .out_dir)
```
```python
from soundbench import bench
from soundbench.protocol import Settings
st = Settings(carrier_hz=15625, base_duty_pct=28, depth_pct=17, min_duty_pct=10)
trials = bench.standard_suite(st)            # sweep, multitone, silence, steps + 4 real dev clips (synthetic=True: synthetic ones)
trials.append(bench.program_trial("real_piano", st, processed=my_algorithm(bench.S.clip("real_piano"))))  # your left signal
res = bench.run(trials, mode="offline", model=my_model, seed=1)       # live: mode="live", live=True
sw, pi = res.get("sweep").scores, res.get("clip_real_piano").scores
print(sw["bass_gap_db"], sw["thd_mid_pct"], pi["bark_dist_db"], pi["bark_dist_floor_db"], pi["combined"])
k = "ref_program.bark_dist_db"; print(res.reference_spread[k]["min_detectable"], res.is_real_change(k, old, new))
```
A trial is `Trial(name, kind, left, settings, reference=None)`. `left` (44.1 kHz, -1..1) is what the arcs get, and
`reference` is the original that the distance scores compare to (default: `left`). The kinds are sweep, multitone,
silence, steps, program and custom. Trials with equal settings share bursts, with one settings block per burst, because the
firmware stops a burst when settings change. A run that stops (rule 4, USB, Ctrl-C, budget) returns what it has, and
`res.stopped` says why.

## Offline model
A model is a plain function: `model(x, fs, settings, fire, rng) -> y`.
`x` is the left channel after the SBC round trip, 48 kHz, -1..1. `settings` is a `Settings`. `fire` is a bool array, True while
the simulated firmware has the arcs on. `y` is the pressure at the microphone, same length, full scale = 1 (room,
microphone, delay and clock drift are added after). The default is `sim.simple_arc_model` (duty -> power -> 400 Hz
high-pass bass gap, 12 kHz low-pass, 2nd and 3rd order terms, hiss -64 dBFS, carrier -50 dBFS). Offline mode
also runs the SBC codec (ffmpeg, 328 kbps; `sim.sbc_roundtrip(mode="ms")` is the worst case of joint stereo),
a Python copy of the firmware policy (`sim.FirmwareSim`: 3-frame start, rest, 400 ms timeout, 180 s lock), a fixed
room, and a virtual clock, so nothing waits.

## Test signals (signals.py, 44.1 kHz, all made here, no downloads)
| name | kind | length | what it measures |
|---|---|---|---|
| sweep | exponential sweep 20 Hz-20 kHz, -10 dBFS peak | 3.0 s + tail | frequency response, THD vs frequency (harmonics 2-5) |
| multitone | 15 tones, 1/3 octave from 125 Hz, every 4th slot empty, Schroeder phase, -18 dBFS rms | 2.0 s | intermodulation (power in the empty slots) |
| silence | zeros with the arcs on | 1.5 s | hiss, carrier line, whine |
| steps | 1 kHz, -42 to 0 dBFS in 6 dB steps | 2.8 s | compression, THD vs level |
| ref_* | short sweep + multitone + silence + 2.5 s of full mix | 8 s | repeatability |

Program clips are 6.5 s each, mono 44.1 kHz, all at -23 LUFS (peak at most -1 dBFS, no clipping, no fades).
**Real recordings (default).** All are public domain or CC0, and each licence was read on the file page. The audio is not in git.
Processed wavs live in `$SOUND_BENCH_CLIPS` (default `sound_data/clips`), and `clips_manifest.json` holds title, performer,
source page, file URL, licence, excerpt start, and the sha256 of the source and of the processed wav, which `signals.clip()` checks.
`prep_real_clips.py` shows how the excerpts were chosen (ffmpeg decode only; downloads were never executed).

| clip | split | content, performer | licence |
|---|---|---|---|
| real_violin | dev | Introduction and Rondo capriccioso, op. 28 (Saint-Saens), violin and Skidmore College Orchestra; soloist not named on the page | music PD-old-70-1923; recording PD-author (Musopen, public domain) ([page](https://commons.wikimedia.org/wiki/File:Camille_Saint-Saens_-_introduction_et_rondo_capriccioso,_op._28.ogg)) |
| real_piano | dev | Piano Sonata No. 10 in C, K. 330, 3rd movement (Mozart), pianist Vadim Chaimovich (Musopen) | PD-author (Musopen, public domain mark 1.0) ([page](https://commons.wikimedia.org/wiki/File:Mozart,_Wolfgang_Amadeus_%E2%80%94_Piano_Sonata_No._10_in_C_major,_K._330,_3rd_movement_%E2%80%94_Vadim_Chaimovich_%E2%80%94_Musopen_-8825.mp3)) |
| real_voice | dev | "Una Voce Poco Fa" (Rossini), Singing Sergeants and Concert Band, US Air Force Band | US government work (PD-USGov-Military-Air Force); composition PD-old ([page](https://commons.wikimedia.org/wiki/File:%22Una_Voce_Poco_Fa%22_from_Il_Barbiere_Di_Siviglia_-_Singing_Sergeants_-_United_States_Air_Force_Band.mp3)) |
| real_band | dev | "Everyday Adventures" (Ben Patterson), Airmen of Note jazz big band, US Air Force Band | US government work (PD-USGov-Military-Air Force) ([page](https://commons.wikimedia.org/wiki/File:Everyday_Adventures_-_Airmen_of_Note_-_United_States_Air_Force_Band.mp3)) |
| real_speech | **holdout** | The Adventures of Tom Sawyer, chapters 1-2 (Mark Twain), read by John Greenman, LibriVox | LibriVox public domain; archive.org licenseurl creativecommons.org/licenses/publicdomain/ ([page](https://archive.org/details/tom_sawyer_librivox)) |
| real_solo | **holdout** | Asturias (Leyenda), Suite espanola op. 47 (Albeniz), performer and instrument not stated on the page (Musopen) | PD-author (Musopen, public domain) ([page](https://commons.wikimedia.org/wiki/File:Isaac_Albeniz_-_suite_espanola_op._47_-_leyenda.ogg)) |
| real_voice_f | **holdout** | "Amazing Grace" jazz vocal version, arr. MSgt Alan Baylock, Airmen of Note, US Air Force Band | US government work (PD-USGov-Military-Air Force); tune PD-old-100 ([page](https://commons.wikimedia.org/wiki/File:Amazing_Grace_(USAFB_jazz_vocal).ogg)) |
| real_band_f | **holdout** | "Blues for Mundy" (Rick Whitehead), Airmen of Note with Ernie Hensley, US Air Force Band | US government work (PD-USGov-Military-Air Force) ([page](https://commons.wikimedia.org/wiki/File:Blues_for_Mundy_-_Airmen_of_Note_-_United_States_Air_Force_Band.mp3)) |
| real_xmas | **holdout** | "Jingle Bells" (Pierpont), Starlifter and Roots in Blue, US Air Force Band of Mid-America, 2020 | US government work (PD-USGov-Military-Air Force); tune PD-old-auto-expired (Pierpont d. 1893) ([page](https://commons.wikimedia.org/wiki/File:Jingle_Bells_(2020)_-_Starlifter_and_Roots_in_Blue_-_United_States_Air_Force_Band_of_Mid-America.mp3)) |

`real_violin` is violin with orchestra, because no PD solo violin file with a clear licence was found. The `real_solo` page does not
name the performer or instrument. `real_speech` is a 64 kbit/s LibriVox mp3 with no content above about 11 kHz. Synthetic stand-ins are still available
(`synthetic=True`, all CC0 1.0, generated by `signals.py`):

| clip | split | content |
|---|---|---|
| melody | dev | solo flute-like melody, original pentatonic tune |
| piano | dev | inharmonic additive piano, arpeggiated chords |
| strings | dev | detuned saw ensemble, slow attack |
| fullmix | dev | bass, piano, flute, drums |
| voice | **holdout** | glottal source through formants, sung vowels |
| drums | **holdout** | kick, snare, hats, toms |
| christmas | **holdout** | Jingle Bells chorus line (J. Pierpont, 1857, public domain) |

**Suite arc time** (printed by `standard_suite()` and `holdout_suite()`, 3 reference bursts included, budget 170 s):
standard (4 test signals + 4 real dev clips) 75.4 s; holdout (5 real final clips) 73.5 s; synthetic standard 78.4 s; synthetic holdout 57.2 s.

`run()` refuses holdout trials unless `final=True`, and `standard_suite()` never contains them.

## Scores (scores.py, `SCORE_INFO` has every unit)
The microphone, its gain and the room are not calibrated, and every level is dB re recorder full scale.
Some scores are **valid only as comparisons** (same mic, same place, same room): frequency response shape, hiss and carrier levels,
loudness (LUFS and dB(A) of the recording), all distance scores, and combined. Others are **close to absolute, within the
measurement floor that is reported next to them**: THD, IMD, SNR to hiss, compression, whine prominence.
They are absolute only if the microphone is flat and the room adds no colour.

| score | unit | how |
|---|---|---|
| fr_db, bass_gap_db, hf_rolloff_db, fr_flatness_db, f_lo/f_hi_10db | dB, Hz | sweep deconvolution (Farina), 3 ms + 40 ms window, 1/6 octave power smoothing, re mean of 500-2000 Hz. Below about 100 Hz the 40 ms window limits accuracy (0.5 dB in tests). Room echoes after 40 ms are cut. |
| thd_pct, thd_mid_pct, thd_high_pct | % | harmonics 2-5 from the Farina impulse response windows, noise power and the method's own leakage removed. thd_floor_pct = smallest value the noise lets us see. |
| imd_db, imd_floor_db, imd_corrected_db | dB | power in the empty slots (1/6 octave wide) re one tone. The SBC codec alone gives about -36 dB. |
| hiss_dbfs, hiss_dba | dB, dB(A) | silence with arcs on, 20 Hz-15 kHz, room noise power removed. hiss_floor_limited=True: room noise hides the hiss, value is an upper bound. |
| snr_hiss_db, snr_hiss_dba | dB | clip level (20 Hz-15 kHz) minus hiss |
| carrier_hz, carrier_dbfs, carrier_rel_music_db, hf_band_dbfs, hf_rel_music_db | Hz, dB | tone found at 15-24 kHz in silence; its level re the music; whole 15-24 kHz band re the music |
| whine_prom_db, whine_hz | dB, Hz | biggest narrow peak over local median, 200 Hz-15 kHz, arcs on, silence |
| compression_top_db, p1db_in_dbfs, gain_small_db | dB | fundamental gain per step against the small-signal gain |
| lufs_in, lufs_rec, loudness_gain_lu, dba_in, dba_rec | LUFS, LU, dB(A) | BS.1770-4 with gating; A-weighting exact analog curve |
| bark_dist_db, mel_dist_db (and _eq_, _floor_) | dB | after level matching (K-weighted mean square), A-weighted 24 Bark bands (rms) and 80 mel bands (mean abs), 43 ms frames, frames within 40 dB of the loudest, bands floored at 70 dB below the clip. `_eq_` = after removing the mean spectral difference (what a static EQ could fix). `_floor_` = what a perfect lighter would score in this room at this level, because the room noise is in the recording. Read distance minus floor. |
| combined | 0-100 | 100 - 3 x bark - 0.3 x (50 - SNR)+ - 0.3 x (carrier re music + 50)+. A heuristic for ranking. Not validated against listeners. Look at the pieces. |

## Repeatability
`run()` adds `ref_repeats` reference bursts (default 3) at random places in the burst order. `res.reference_spread[key]`
holds mean, sd (n-1), n and `min_detectable = 2.77 sd` (95 % for the difference of two single runs), and n < 3 is marked weak.
`res.is_real_change(key, a, b)` says whether a difference is larger than that noise. Trial order inside bursts and the burst
order are randomised by `seed`, and the order is stored in `res.order`.

## Alignment
Each burst has a head chirp and a tail chirp (0.2 s, 0.8-12 kHz). Matched filters (envelope, parabolic peak) give the
delay and clock drift (ppm), and the recording is then resampled onto the stream clock (4x oversample, cubic).
Tests recovered delay and drift to 0.03 ppm and 50 us, with residual lag under 25 us at the end of a burst with 200 ppm drift.
The room noise for each burst is the recording before the arcs fire (at least 3 s).

## Safety (PROTOCOL.md, "Rules in the Mac tool")
1. `FIRE` is refused while any `/dev/cu.wchusbserial*` port exists. The check runs at preflight, before each burst, and every 50 ms during a burst, and a port that appears cuts the burst with FIRE=0 frames. The tool only lists ports and never opens one.
2. A live run needs `--live` / `live=True`. It speaks a warning on the Mac speakers (`say -a <speaker id>`, never the default output) and waits 5 s before the first burst.
3. Audio goes only to the output device named exactly `Arc Lighter` (one match, by index), and the Mac default output is never read or changed. The lighter volume is set to 100 % with CoreAudio (`arc_volume.swift`, built on first use) and read back; below 99 % the run is refused.
4. The run stops after two bursts in a row without arc sound (no chirp pair), on Ctrl-C (stop frames at once, arc time of the cut burst counted in full), on USB, and when the arc-time budget (default 170 s, firmware 180 s) is used up. The budget is a ledger file (`arc_ledger.json`) that survives between runs. At the limit the firmware locks until RESET on the Feather, and the tool asks for a heat check; pass `lighter_restarted=True` after that.
5. Recording runs only inside a test: before the first burst, with the noise check, and during bursts. Files stay on this Mac.
6. `LIVE` in the results folder exists during a live run and is removed at the end, also after an error or Ctrl-C. After creating it, the tool waits until the room noise is steady (last three 3 s windows within 1.5 dB, at most 90 s) before the first burst. If the noise does not settle, the run goes on and `res.noisy` is True (also in results.json).
7. The rest between bursts is max(burst arc time, 3 s) + 1 s, counted from the end of the previous stream. Bursts are at most 13 s of arc time (firmware 15 s). The arc time printed per burst is an upper bound; the firmware counts less.

## Tests
`$P -m soundbench selftest` runs `tests/test_*.py` as parallel processes. They cover the protocol (CRC, ranges, frames through the SBC worst case),
the firmware (our encoder against the real C++ decoder and policy in `firmware/arc_lighter/bench_remote.h`), alignment, three score
files with known cases, safety (fake device lists, fake sounddevice), and the offline loop. No test plays audio or fires the arcs.
`test_real_clips.py` and one test in `test_loop.py` need the real clips, and they fail until the clips are in the clips folder.
