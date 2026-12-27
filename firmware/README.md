# Firmware

Arduino sketch for the **Adafruit ESP32 Feather V2 (product 5400)**, an original ESP32 with Classic Bluetooth. It drives the two transistors of a Zippo 65828 double-arc insert (board CRUISE RF-07) after the control chip of the insert is removed. Wiring and assembly are in [docs/BUILD.md](../docs/BUILD.md).

## Files
- `arc_lighter/arc_lighter.ino` is the sketch. The sound chain is in `arc_sound.h`, the press limits in `press_policy.h`.
- `build/` holds the compiled firmware. It is a rebuild of the same source as the firmware on the finished lighter, with neutral file paths. It is not the byte-identical file, and this rebuild was not run on a board.
- Compile result (core 3.3.13, ESP32-A2DP 1.8.12, Huge APP): flash 1172185 bytes (37% of 3145728), RAM 67220 bytes (20% of 327680).

## Upload the finished build
Do the first upload before you connect the battery or the lighter's B+ wire. You need `arduino-cli` and the `esp32:esp32` core 3.3.13. Run this from the root of the repo:
```
arduino-cli upload --verify -p <port> --fqbn esp32:esp32:adafruit_feather_esp32_v2:PartitionScheme=huge_app --input-dir firmware/build
```
Always give `--input-dir`. Without it, the tool can upload an older build that is still in `firmware/arc_lighter/build`.

After the upload, the boot log has no `BENCH REMOTE BUILD` line and shows `VBAT_PROTECT=1`. A press fires the arcs only on battery, with USB out.

## Build from source (Arduino IDE 2)
1. **Install Arduino IDE 2** from arduino.cc.
2. **Add the board URL.** File > Preferences > "Additional boards manager URLs": add `https://espressif.github.io/arduino-esp32/package_esp32_index.json`.
3. **Install the core, pinned.** Tools > Board > Boards Manager. Search `esp32`, choose "esp32 by Espressif Systems", pick version **3.3.13** (not "latest": 4.0.0 is untested), click Install.
4. **Install the library, pinned.** ESP32-A2DP is not in the Library Manager list.
   - Download `https://github.com/pschatzmann/ESP32-A2DP/archive/refs/tags/v1.8.12.zip`.
   - In the IDE: Sketch > Include Library > Add .ZIP Library, pick that file. Version **1.8.12**.
   - Do not install AudioTools. The compiler prints a warning "AudioTools library is not included first or installed". It is harmless: this sketch does not use I2S.
5. **Open the sketch:** File > Open > `firmware/arc_lighter/arc_lighter.ino`.
6. **Pick the board and settings** (Tools menu):
   - Board: **Adafruit Feather ESP32 V2**
   - Partition Scheme: **Huge APP (3MB No OTA/1MB SPIFFS)**
   - Port: the Feather's USB port
7. Plug the Feather in with a USB-C data cable. For the first upload, keep the B+ wire of the lighter and the battery disconnected ([docs/BUILD.md](../docs/BUILD.md#4-solder-the-wires)). Click Upload.
8. Open Tools > Serial Monitor at **115200** baud. You should see `boot:`, the carrier and duty lines, `vbat ... mV`, and `ready`.
9. If the upload will not start: hold the BOOT button, tap RESET, release BOOT, then upload again.

Command-line equivalent:
```
arduino-cli compile --fqbn esp32:esp32:adafruit_feather_esp32_v2:PartitionScheme=huge_app firmware/arc_lighter
```

## Meter test with no power on the coils
The steps are in [docs/BUILD.md](../docs/BUILD.md#5-pulse-test-with-no-power-on-the-coils). The normal build keeps the outputs off while USB is connected (`USB_BLOCK` 1), so the test needs a build with `-DUSB_BLOCK=0`. Use that build only while the coils have no power.
- With no phone connected, hold the lever. Each G leg shows about **1.5 V** (45% of 3.3 V). Released: 0 V. Never a steady 3.3 V.
- Release the lever after power-up before testing. The firmware arms only on a released lever.
- If the log says `battery low` or the board goes to sleep on USB: read the `VBAT =` line. For this test only, set `VBAT_PROTECT` to 0 (3 s burst cap, warning banner every 5 s). Set it back to 1 before the first real fire.

## First-fire check (before any real arc)
- Open the Serial Monitor at 115200 and reset the board. The boot log must show `VBAT_PROTECT=1`.
- If it shows `VBAT_PROTECT=0` or the LED flashes 6 times at boot, the battery protection is off. Set `VBAT_PROTECT` back to 1 and upload again.
- Compare the `VBAT = ... mV` line with a meter on BAT and GND. They should agree within about 100 mV.
- After boot or a wake from sleep, release the lever first. The firmware arms only after the lever reads released for 20 ms. The lever works before Bluetooth is ready. The press that wakes the lighter does not fire (`WAKE_PRESS_FIRES` 0). If the lever never reads released, the LED blinks and the log says `NOT ARMED`.
- Each press has a limit: 60 s while a phone is connected and audio plays, 20 s otherwise (`BURST_CAP_MUSIC_MS`, `BURST_CAP_NORMAL_MS`; chosen when the press starts). There is no rest after a press: the next press fires at once. After a limit stop, release the lever once. Nothing in the firmware limits the heat of many long presses. While firing, the firmware reads the loaded battery about every 100 ms (first after 15 ms; quick taps count together) and stops the burst if it stays under 3.0 V for 1 s (`VBAT_LOAD_STOP_MV`). A long press also ends when the press total is over 20 s and audio has been silent for 2 s.

## Tuning by ear
All settings are in the block at the top of `arc_lighter.ino`. Change one at a time.
- **Too quiet or no sound:** raise the phone volume first. Then raise `SOUND_DRIVE_DB` (2.0) or, for quiet songs, `SOUND_MAX_GAIN` (8). Then raise `DEPTH_PCT` (default 17).
- **Harsh or crackly:** lower the phone volume, `SOUND_DRIVE_DB` or `DEPTH_PCT`.
- **Arc goes out in quiet passages:** raise `BASE_DUTY_PCT` (28) and `MIN_DUTY_PCT` (10).
- **Arc is too weak overall:** raise `BASE_DUTY_PCT`. Never above `MAX_DUTY_PCT`.
- **Hot coils or transistors:** lower `MAX_DUTY_PCT` (45), `BASE_DUTY_PCT` and `TEST_DUTY_PCT`.
- **Pitch or buzz of the carrier:** `CARRIER_HZ` (15625). Allowed range 10000 to 25000. If the stock chip turns out to run elsewhere, match it.
- **Bass is thin or boomy:** `SOUND_HP_HZ` (180). A higher value cuts more bass. `DC_BLOCK_R_Q15` (12 Hz) has no audible effect behind it.
- Do not change `AUDIO_HP_HZ`, `AGC_*` or `SOFTCLIP_KNEE_PCT` for the sound. They only decide if "audio plays" (20 s or 60 s limit).
- **Resets when the arc starts:** add the 100 uF capacitor first. Then lower `MAX_DUTY_PCT` and raise `SOFT_START_MS`.
- **Lever is active-HIGH (divider version):** set `LEVER_ACTIVE_LOW` to 0.
- **Name:** `BT_NAME`.

The firmware does not use the library volume curve. It was exponential and removed most of the level at half volume. A custom volume control (`ArcVolumeControl`) leaves the samples untouched and passes the AVRCP volume to `AudioDsp` (`audio_dsp.h`). `AudioDsp` turns it into a factor and `ArcSound` applies it once, as the last step: factor = (v/127)^`VOLUME_GAMMA`. At gamma 1.0 half volume is -6 dB, full volume is full level, and 0 is silent. A phone that never sends a volume gets full level. So the phone volume still sets the modulation depth.

Audio chain (Bluetooth task, before the ring buffer, float, `arc_sound.h`): mono mix, high-pass (`SOUND_HP_HZ`, 180 Hz, 4th order), slow gain that sees the next 24 ms (`SOUND_RELEASE_MS`, `SOUND_RANGE`, `SOUND_MAX_GAIN`, gate `SOUND_GATE_LEVEL` for pauses), clip and filter five times (`SOUND_DRIVE_DB`, `SOUND_CLIP_LOW`), volume. It adds 29 ms. The older chain in `audio_dsp.h` still runs: it decides if "audio plays" and holds the phone volume. Both chains together take about 22 % of one core (core 0).

## How the outputs stay apart
Both outputs come from one LEDC timer with 4096 counts per period. A is high from count 0 to d. B is high from count 2048 to 2048 + d. A and B can have different widths (`SOUND_HALF_PERIOD` = 1: each arc gets its own audio value, half a period apart). The single function `writeDuty()` clamps both widths to at most `MAX_DUTY_PCT` or 50% minus `DEAD_TIME_US`, whichever is lower (about 1843 counts, a 3.2 us gap at 15.6 kHz). A therefore stays in the first half of the period and B in the second half, for any widths and for any moment each channel loads its new duty. A compile-time check fails the build if the dead time is under 2 us.

## Lever and output details
- **Release timing:** each ISR tick reads the lever 4 times, 700 ns apart. Any "pressed" read counts as pressed. The ISR stops after 3 ms (`LEVER_RELEASE_MS`) of "released" ticks; a tick that reads "pressed" takes 4 of them back. This rejects drive-edge glitches. While the arcs burn, the main loop also takes a majority vote of 16 reads over one carrier period, so noise at a fixed point of the period cannot hide a release. The log prints `lever glitches: N` once per burst.
- **Test duty is 45%, not 50%:** needed to keep the dead time.
- **LEDC, not MCPWM:** the new MCPWM driver and the old one conflict in core 3.x, and the dead-band mode is complementary, which breaks the 50% rule.
- **Music mode:** it starts when a phone is connected, even if nothing plays. A quiet or paused stream gives the base duty.

## Pins

| Function | GPIO | Feather label | Notes |
|---|---|---|---|
| Drive 1 → 51 Ω → transistor 1 G | 25 | A1 | Output. **Set LOW first thing in `setup()`.** A 5.6 kΩ pulldown on the board holds it off during reset and boot. |
| Drive 2 → 51 Ω → transistor 2 G | 26 | A0 | Same as drive 1. |
| Lever | 27 | 27 | Input, internal pull-up; **pressed = LOW** (the lever shorts it to B−). RTC GPIO, so it can wake from deep sleep. If the lever of your board switches to B+, add a divider (10 kΩ series, 30 kΩ to GND) and set `LEVER_ACTIVE_LOW` to 0. |
| Battery voltage | 35 | A13 | The Feather's VBAT divider (reads half the battery voltage). Confirmed on Adafruit's Feather V2 pinouts page ("VOLTAGE_MONITOR pin (GPI35)", two 200K resistors, multiply by two). |
| Status LED | 13 | red LED | One short flash every 2 s: awake. Two flashes: phone connected. Fast blinking: fire refused or press limit reached. |
| USB sense | 3 | RX | HIGH while USB is connected. The arcs then stay off. |

## Behaviour

1. **Boot:** the drive pins go LOW before anything else. The outputs stay off until the lever has read released for 20 ms.
2. **Two outputs:** they are never on at the same time, with at least 2 µs between them. Each one is on for at most 45% of the period.
3. **Carrier:** 15,625 Hz. UltraKeet measured about 15.6 kHz on a similar stock chip. The stock rate of this board was never measured.
4. **Lever:** the outputs run only while the lever is held. A press must be stable for 3 ms. The outputs stop about 3 ms after a release.
5. **Press limit:** 60 s while music plays, 20 s otherwise. Then the lever must be released. There is no rest between presses.
6. **No phone:** a steady carrier at 45% per output. The lighter then works as a plain arc lighter.
7. **Music:** the audio sets the width of every pulse: `duty = base + depth * sample`, 28% ± 17%.
8. **Bluetooth:** A2DP speaker named `"Arc Lighter"`. After a start it calls the last phone again. The phone volume sets the depth.
9. **Sleep:** deep sleep 5 minutes after the end of the last press, or after the start (`PRESS_SLEEP_MS`). Music, a connected phone or USB do not change this. A lever held for 10 s without arcs also ends in sleep. A press wakes the board (ext0 on GPIO27) and does not fire. The expected sleep current is about 70 µA (an estimate).
10. **Watchdog:** a crash or hang restarts only the CPUs, while the LEDC and the pin routing run on. So the panic hook drives both pins LOW. A hang with interrupts off ends in the interrupt watchdog (300 ms: hook, 600 ms: reset of all digital parts).
11. **Battery:** at rest, below 3.4 V it refuses to fire and blinks the LED, and below 3.2 V it sleeps. While firing, it stops the burst if the loaded voltage stays under 3.0 V for 1 s.
12. **Brown-out:** each burst ramps up over 10 ms (`SOFT_START_MS`). The capacitor across BAT and GND also helps. Do not disable the brown-out detector.
13. **USB:** no arcs while USB is connected. A running burst stops.

## Bench remote build (sound bench, not for normal use)

`BENCH_REMOTE=1` builds a firmware that fires from Bluetooth control frames in the right audio channel (`tools/sound_bench/PROTOCOL.md`). The lever never fires in this build, and any press locks the remote until restart. The normal build has none of this code (its binary is identical apart from the ELF digest). Files: `bench_remote.h` (decoder and rules), `press_policy.h`. Settings: `BENCH_*`, `SOUND_HALF_PERIOD`, `BALANCE_TRIM_TENTH_PCT` at the top of the sketch.

- Compile: `arduino-cli compile --fqbn esp32:esp32:adafruit_feather_esp32_v2:PartitionScheme=huge_app --build-property "compiler.cpp.extra_flags=-DBENCH_REMOTE=1" --output-dir firmware/bench_remote_build firmware/arc_lighter`
- **Never leave a bench build on a finished lighter.** It can fire without the lever. To go back, use the command in [Upload the finished build](#upload-the-finished-build).
- The bench builds go to deep sleep after 20 minutes without a remote burst (`BENCH_NO_BURST_SLEEP_MS`) and under 3.2 V at rest, also with a phone or Mac connected. A short lever tap wakes the board. Release the lever before the start is over (about 4 s), else the press locks the remote. After a wake, the remote waits for a frame with FIRE = 0.
- Check after the upload of a normal build: the boot log has no `BENCH REMOTE BUILD` line, the LED gives no 3 slow flashes at a reset, and a press fires the arcs (on battery, USB out).

