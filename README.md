# Arc Lighter

A Bluetooth speaker that makes its sound with two electric arcs. It is a Zippo two-arc lighter insert with the stock control chip replaced by an Adafruit ESP32 Feather V2. Pair a phone with "Arc Lighter", hold the lever, and the arcs play the music. With no phone it works as a plain arc lighter.

![The finished lighter in a hand, both arcs lit as a purple X](docs/photos/lighter_arcs.jpg)

<img src="docs/photos/lighter.jpg" alt="The whole lighter: chrome insert on a silver 3D-printed case" width="420">

[Explainer video](docs/video/arc_lighter_explainer.mp4) (11 minutes, 26 MB, [subtitles](docs/video/arc_lighter_explainer.srt)).

**Safety.** The arcs are thousands of volts and ignite things, and a LiPo that is shorted or pierced can burn. Never fire the arcs while USB is connected. Probe your own board before you solder, because boards differ between lighters that look the same.

## How it works

```
phone --Bluetooth--> ESP32 --pulses--> 2 transistors --> 2 coils --> 2 arcs --> sound
                       ^
                     lever
```

A transistor switches battery current into a coil. When it switches off, the coil makes thousands of volts and an arc jumps the gap, and this repeats 15,625 times a second.

The sound comes from the width of those pulses. A longer pulse makes a hotter arc, and hot air expands, so when the pulse width follows the music, the air pressure follows it too. The width rests at 28 % of the period and swings between about 14 % and 45 %.

The second arc fires half a period after the first and gets its own audio sample. The two outputs are never on together. Before any of this, the firmware removes bass below 180 Hz, looks 24 ms ahead to set the gain, and rounds off the peaks.

## Parts

- Zippo 65828 double-arc insert (board marked CRUISE RF-07)
- Adafruit ESP32 Feather V2, product 5400, without headers. The S2, S3, C3 and C6 chips lack Bluetooth Classic, so they do not work.
- 1S LiPo pouch cell with a protection board, foil body at most about 9 × 20.5 × 23 mm
- 100 µF 10 V capacitor, 5 × 11 mm
- Wire, Kapton tape, heat-shrink, solder, flux, glue, PLA

Details and tools: [docs/BUILD.md](docs/BUILD.md#parts).

## Print

| Part | File |
|---|---|
| Body | [case_body_v7_final.stl](case/print/case_body_v7_final.stl), or [case_body_v7_final_pla.3mf](case/print/case_body_v7_final_pla.3mf) sliced for a Bambu A1 mini |
| Sled | [case_sled_v7_short26.stl](case/print/case_sled_v7_short26.stl) |
| Collar | [case_collar_v7.stl](case/print/case_collar_v7.stl) |

With the chrome top on, the closed case is about 40 × 16 × 112 mm.

## Wire

Remove the stock control chip and the stock battery, then wire the Feather in their place:

| Lighter board | Feather |
|---|---|
| Transistor 1 drive (chip leg 6 on this board) | A1 (GPIO25) |
| Transistor 2 drive (chip leg 5 on this board) | A0 (GPIO26) |
| Lever (chip leg 7 on this board) | 27 (GPIO27) |
| B+ | BAT, with the LiPo red wire |
| B− | GND, with the LiPo black wire |

The capacitor goes across BAT and GND with the striped side to GND. [docs/BUILD.md](docs/BUILD.md) gives the order of the steps and the checks between them.

## Flash

Flash before you connect the battery or the B+ wire. You need [arduino-cli](https://arduino.github.io/arduino-cli/) and the `esp32:esp32` core 3.3.13.

```bash
arduino-cli upload --verify -p <port> \
  --fqbn esp32:esp32:adafruit_feather_esp32_v2:PartitionScheme=huge_app \
  --input-dir firmware/build
```

To build from source, see [firmware/README.md](firmware/README.md).

## Use

| | |
|---|---|
| Play | Pair with "Arc Lighter", start the music, hold the lever |
| Longest press | 60 s with music, 20 s without. Release the lever to fire again. |
| Heat | The firmware does not limit heat from many long presses, and case temperature was not measured. |
| Sleep | 5 minutes after the last press, even with music playing |
| Wake | Press the lever. That press only wakes it; the next one fires. |
| Charge | USB-C. The arcs stay off while USB is connected. |
| Low battery | Below 3.4 V it does not fire, and below 3.2 V it sleeps |

There is no power switch and no lid.

## Measured results

A Mac's microphone recorded the real arcs playing two music clips. Full tables: [tools/sound_bench/algo](tools/sound_bench/algo/README.md).

Giving each arc its own sample cut the false tones between 10 and 20 kHz by about 10 dB. The final sound chain is 3.3 dB louder than that version and just as clean. A third algorithm did better in simulation, but on the arcs it did not, and it needed about 30 % more calculated drive power, so it is not used.

## Repo map

| Path | Contents |
|---|---|
| [docs/BUILD.md](docs/BUILD.md) | Build guide with photos and probe points |
| [firmware](firmware/README.md) | Arduino sketch, compiled build, settings, behaviour |
| [case](case) | OpenSCAD model and print files |
| [tools/sound_bench](tools/sound_bench/README.md) | Plays, records and scores the arcs |
| [docs/video](docs/video) | Explainer video and subtitles |

## Credits

- [UltraKeet, "Modulated Arc Lighter"](https://ultrakeet.com.au/write-ups/modulated-arc-lighter) (2016) reverse-engineered a similar two-arc lighter and made it play music. This project started from that work.
- [ESP32-A2DP](https://github.com/pschatzmann/ESP32-A2DP) by Phil Schatzmann receives the Bluetooth audio.
- Test music: public-domain and CC0 recordings, listed in [tools/sound_bench](tools/sound_bench/README.md).

Not affiliated with Zippo or Adafruit.
