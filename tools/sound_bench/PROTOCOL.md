# Bench remote control over A2DP audio (bench firmware only)

The Mac plays a stereo stream to "Arc Lighter", with the signal for the arcs on the left and control frames on the right.
The arcs fire only while valid FIRE frames keep arriving, so if the audio stops, Bluetooth drops or the Mac crashes,
the arcs stop too.

## Right channel, 44100 Hz
Each bit is 36 samples (1225 baud). Bit 1 is one cycle of 1225 Hz and bit 0 is two cycles of 2450 Hz, with the phase starting at 0.
Start at an amplitude of 0.25 of full scale and tune it with SBC round trips (ffmpeg has an SBC encoder and decoder).
Bytes go MSB first and multi-byte fields are big-endian. Frames are sent back to back, 192 bits each, which is about 157 ms.

| Offset | Bytes | Field |
|---|---|---|
| 0 | 2 | preamble AA AA |
| 2 | 2 | sync D3 91 |
| 4 | 1 | version = 1 |
| 5 | 1 | sequence, +1 for each frame, wraps |
| 6 | 1 | flags: bit0 FIRE, bit1 RAW (skip the firmware sound processing and volume) |
| 7 | 1 | algorithm number when RAW = 0 (0 = current chain) |
| 8 | 2 | carrier Hz, 15625..25000 |
| 10 | 2 | base duty, 0.01 % units |
| 12 | 2 | depth, 0.01 % units |
| 14 | 2 | minimum duty, 0.01 % units |
| 16 | 2 | burst limit, ms, max 15000 |
| 18 | 4 | parameters A, B (u16 each), 0 = default |
| 22 | 2 | CRC-16/CCITT-FALSE over offsets 4..21 |

## Rules in the firmware (it never trusts the Mac)
1. Compiled only with BENCH_REMOTE=1. The normal build has none of this code.
2. Start: 3 valid frames in a row with FIRE set, a rising sequence and equal settings. FIRE must have been 0 (or absent) since the last burst.
3. Stop: a valid frame with FIRE = 0, no valid frame for 400 ms, no audio data for 100 ms, Bluetooth lost, the burst limit, or low battery.
4. Any lever press stops the arcs and locks remote control until the next restart. The lever does not fire in this build.
5. Burst limit 15 s. The rest after a burst equals the burst time, at least 3 s. After 180 s of total arc time, remote control locks until restart.
6. Values outside the ranges reject the frame. Base duty is 10..32 %, and base + depth is 45 % at most. The writeDuty() clamp and dead time stay as they are.
7. Carrier changes happen only while the outputs are off.

## Rules in the Mac tool
1. Refuse to send FIRE while a /dev/cu.wchusbserial* port exists (USB connected).
2. Refuse without the --live flag, and play a spoken warning on the Mac speakers before the first burst of a run.
3. Send audio only to the device named "Arc Lighter", and never change the Mac's default output.
4. Stop the run when a burst gives no arc sound twice in a row, on Ctrl-C, or when the arc-time budget is used up.
5. Record only during a test, and keep recordings on this Mac.

## Firmware details (from the firmware side, matched by the Mac tool)
The source of truth is firmware/arc_lighter/bench_remote.h. The Mac tool checks its encoder against that code:
tests/test_firmware.py compiles it on the Mac and runs it over an SBC round trip.

- Frame ranges. A start is refused unless base duty is 1000..3200 (10..32 %), base + depth is at most 4500,
  minimum duty is 100..base, the burst limit is 50..15000 ms, the algorithm is 0 when RAW = 0, and flag bits 2..7 are zero.
- Parameter A is the balance trim: 0 = none, and 1..2000 maps linearly to -10..+10 % (output A times 1+t, output B times 1-t).
  Parameter B bit 0 = half-period sampling, and the other bits of B must be 0.
- A settings change during a burst stops it. One lost frame is tolerated, but two lost frames stop the arcs (400 ms).
- Between bursts, send at least one FIRE = 0 frame after the one that stopped the burst, or leave 400 ms without
  frames. The rest after a burst equals the burst time, at least 3 s. A burst starts after 3 matching FIRE frames, each with
  sequence +1, about 0.5 s after the first, and the left channel must be silent during that time. At the end, the
  fire flag must drop before the audio ends.
- Audio must be 44100 Hz. The firmware has a 50 ms soft start and about 23 ms of audio buffering before sound begins.
- Above a 19 kHz carrier the duty has 11 bits instead of 12.
- RAW: duty = base + depth * sample, with a 12 Hz DC blocker and the average over one carrier period
  (half of one with parameter B bit 0). No volume is applied.
- After 180 s of arc time, or a lever press, remote control locks until the RESET button on the Feather is pressed.
  Ask the user for a heat check at that point.

How the Mac tool follows these: every burst starts with 2 s of FIRE = 0 frames, then 5 FIRE frames of silence on the
left channel before the first sound. It has a head chirp and a tail chirp for alignment, 3 FIRE = 0 frames at the end
and one settings block, and bursts are max(burst time, 3 s) + 1 s apart.
