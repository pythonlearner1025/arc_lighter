# Firmware

Arduino sketch for the **Adafruit ESP32 Feather V2 (product 5400)**, an original ESP32 with Classic Bluetooth. Once the control chip of a Zippo 65828 double-arc insert (board CRUISE RF-07) is removed, the sketch drives the insert's two transistors. Wiring and assembly are in [docs/BUILD.md](../docs/BUILD.md).

## Files
`arc_lighter/arc_lighter.ino` is the sketch, with the sound chain in `arc_sound.h` and the press limits in `press_policy.h`.

`build/` holds the compiled firmware. It is a rebuild of the same source as the firmware on the finished lighter, with neutral file paths, so it is not the byte-identical file, and this rebuild was not run on a board. With core 3.3.13, ESP32-A2DP 1.8.12 and Huge APP it uses 1172185 bytes of flash (37% of 3145728) and 67220 bytes of RAM (20% of 327680).

## Upload the finished build
Do the first upload before you connect the battery or the lighter's B+ wire. You need `arduino-cli` and the `esp32:esp32` core 3.3.13. Run this from the root of the repo:
```
arduino-cli upload --verify -p <port> --fqbn esp32:esp32:adafruit_feather_esp32_v2:PartitionScheme=huge_app --input-dir firmware/build
```
Always give `--input-dir`. Without it, the tool can upload an older build that is still in `firmware/arc_lighter/build`.

After the upload, the boot log shows `VBAT_PROTECT=1` and has no `BENCH REMOTE BUILD` line. A press fires the arcs only on battery, with USB out.

## Build from source (Arduino IDE 2)
1. **Install Arduino IDE 2** from arduino.cc.
2. **Add the board URL.** In File > Preferences > "Additional boards manager URLs", add `https://espressif.github.io/arduino-esp32/package_esp32_index.json`.
3. **Install the core, pinned.** In Tools > Board > Boards Manager, search `esp32`, choose "esp32 by Espressif Systems", pick version **3.3.13** and click Install. Do not take "latest": 4.0.0 is untested.
4. **Install the library, pinned.** ESP32-A2DP is not in the Library Manager list, so add it by hand.
   - Download `https://github.com/pschatzmann/ESP32-A2DP/archive/refs/tags/v1.8.12.zip`.
   - In the IDE, use Sketch > Include Library > Add .ZIP Library and pick that file. Version **1.8.12**.
   - Do not install AudioTools. The compiler prints the warning "AudioTools library is not included first or installed", which is harmless because this sketch does not use I2S.
5. **Open the sketch:** File > Open > `firmware/arc_lighter/arc_lighter.ino`.
6. **Pick the board and settings** (Tools menu):
   - Board: **Adafruit Feather ESP32 V2**
   - Partition Scheme: **Huge APP (3MB No OTA/1MB SPIFFS)**
   - Port: the Feather's USB port
7. Plug the Feather in with a USB-C data cable. For the first upload, keep the lighter's B+ wire and the battery disconnected ([docs/BUILD.md](../docs/BUILD.md#4-solder-the-wires)). Click Upload.
8. Open Tools > Serial Monitor at **115200** baud. You should see `boot:`, the carrier and duty lines, `vbat ... mV`, and `ready`.
9. If the upload will not start, hold the BOOT button, tap RESET, release BOOT, and upload again.

Command-line equivalent:
```
arduino-cli compile --fqbn esp32:esp32:adafruit_feather_esp32_v2:PartitionScheme=huge_app firmware/arc_lighter
```

## Meter test with no power on the coils
The steps are in [docs/BUILD.md](../docs/BUILD.md#5-pulse-test-with-no-power-on-the-coils). The normal build keeps the outputs off while USB is connected (`USB_BLOCK` 1), so the test needs a build with `-DUSB_BLOCK=0`. Use that build only while the coils have no power.

Release the lever after power-up before testing, because the firmware arms only on a released lever. Then, with no phone connected, hold the lever: each G leg shows about **1.5 V** (45% of 3.3 V), and 0 V when released. It never shows a steady 3.3 V. If the log says `battery low` or the board goes to sleep on USB, read the `VBAT =` line. For this test only, set `VBAT_PROTECT` to 0 (3 s burst cap, warning banner every 5 s), and set it back to 1 before the first real fire.

## First-fire check (before any real arc)
Open the Serial Monitor at 115200 and reset the board. The boot log must show `VBAT_PROTECT=1`. If it shows `VBAT_PROTECT=0`, or the LED flashes 6 times at boot, the battery protection is off: set `VBAT_PROTECT` back to 1 and upload again. Then compare the `VBAT = ... mV` line with a meter on BAT and GND. They should agree within about 100 mV.

After boot or a wake from sleep, release the lever first. The firmware arms only after the lever reads released for 20 ms, and the lever works before Bluetooth is ready. The press that wakes the lighter does not fire (`WAKE_PRESS_FIRES` 0). If the lever never reads released, the LED blinks and the log says `NOT ARMED`.

Each press has a limit, chosen when the press starts: 60 s while a phone is connected and audio plays, 20 s otherwise (`BURST_CAP_MUSIC_MS`, `BURST_CAP_NORMAL_MS`). After a limit stop, release the lever once. There is no rest after a press, so the next press fires at once, and nothing in the firmware limits the heat of many long presses. While firing, the firmware reads the loaded battery about every 100 ms (first after 15 ms; quick taps count together) and stops the burst if it stays under 3.0 V for 1 s (`VBAT_LOAD_STOP_MV`). A long press also ends when the press total is over 20 s and audio has been silent for 2 s.

## Tuning by ear
All settings are in the block at the top of `arc_lighter.ino`. Change one at a time.
- **Too quiet or no sound:** raise the phone volume first, then `SOUND_DRIVE_DB` (2.0) or, for quiet songs, `SOUND_MAX_GAIN` (8), and after that `DEPTH_PCT` (default 17).
- **Harsh or crackly:** lower the phone volume, `SOUND_DRIVE_DB` or `DEPTH_PCT`.
- **Arc goes out in quiet passages:** raise `BASE_DUTY_PCT` (28) and `MIN_DUTY_PCT` (10).
- **Arc is too weak overall:** raise `BASE_DUTY_PCT`, but never above `MAX_DUTY_PCT`.
- **Hot coils or transistors:** lower `MAX_DUTY_PCT` (45), `BASE_DUTY_PCT` and `TEST_DUTY_PCT`.
- **Pitch or buzz of the carrier:** `CARRIER_HZ` (15625), allowed range 10000 to 25000. If the stock chip turns out to run elsewhere, match it.
- **Bass is thin or boomy:** `SOUND_HP_HZ` (180). A higher value cuts more bass. `DC_BLOCK_R_Q15` (12 Hz) has no audible effect behind it.
- Do not change `AUDIO_HP_HZ`, `AGC_*` or `SOFTCLIP_KNEE_PCT` for the sound. They only decide whether "audio plays" (20 s or 60 s limit).
- **Resets when the arc starts:** add the 100 uF capacitor first, then lower `MAX_DUTY_PCT` and raise `SOFT_START_MS`.
- **Lever is active-HIGH (divider version):** set `LEVER_ACTIVE_LOW` to 0.
- **Name:** `BT_NAME`.

The firmware does not use the library volume curve, which was exponential and removed most of the level at half volume. A custom volume control (`ArcVolumeControl`) leaves the samples untouched and passes the AVRCP volume to `AudioDsp` (`audio_dsp.h`), which turns it into a factor. `ArcSound` applies that factor once, as the last step: factor = (v/127)^`VOLUME_GAMMA`. At gamma 1.0, half volume is -6 dB, full volume is full level and 0 is silent. A phone that never sends a volume gets full level. That way the phone volume still sets the modulation depth.

The audio chain in `arc_sound.h` runs in float on the Bluetooth task, before the ring buffer: mono mix, 4th-order high-pass (`SOUND_HP_HZ`, 180 Hz), a slow gain that sees the next 24 ms (`SOUND_RELEASE_MS`, `SOUND_RANGE`, `SOUND_MAX_GAIN`, gate `SOUND_GATE_LEVEL` for pauses), clip and filter five times (`SOUND_DRIVE_DB`, `SOUND_CLIP_LOW`), then volume. It adds 29 ms. The older chain in `audio_dsp.h` still runs, because it decides whether "audio plays" and holds the phone volume. Together the two chains take about 22 % of one core (core 0).

## How the outputs stay apart
Both outputs come from one LEDC timer with 4096 counts per period. A is high from count 0 to d, and B is high from count 2048 to 2048 + d. The two can have different widths: with `SOUND_HALF_PERIOD` = 1, each arc gets its own audio value, half a period apart. The single function `writeDuty()` clamps both widths to `MAX_DUTY_PCT` or 50% minus `DEAD_TIME_US`, whichever is lower (about 1843 counts, a 3.2 us gap at 15.6 kHz). That keeps A in the first half of the period and B in the second half, for any widths and whenever each channel loads its new duty. A compile-time check fails the build if the dead time is under 2 us.

## Lever and output details
- **Release timing:** each ISR tick reads the lever 4 times, 700 ns apart, and any "pressed" read counts as pressed. The ISR stops after 3 ms (`LEVER_RELEASE_MS`) of "released" ticks, and a tick that reads "pressed" takes 4 of them back. This rejects drive-edge glitches. While the arcs burn, the main loop also takes a majority vote of 16 reads over one carrier period, so noise at a fixed point of the period cannot hide a release. The log prints `lever glitches: N` once per burst.
- **Test duty is 45%,** which is needed to keep the dead time.
- **Why LEDC:** the new and old MCPWM drivers conflict in core 3.x, and the MCPWM dead-band mode is complementary, which breaks the 50% rule.
- **Music mode** starts when a phone is connected, even if nothing plays. A quiet or paused stream gives the base duty.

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

1. **Boot:** the drive pins go LOW before anything else, and the outputs stay off until the lever has read released for 20 ms.
2. **Two outputs:** they are never on at the same time, with at least 2 µs between them, and each is on for at most 45% of the period.
3. **Carrier:** 15,625 Hz. UltraKeet measured about 15.6 kHz on a similar stock chip; the stock rate of this board was never measured.
4. **Lever:** the outputs run only while the lever is held. A press must be stable for 3 ms, and the outputs stop about 3 ms after a release.
5. **Press limit:** 60 s while music plays, 20 s otherwise, and then the lever must be released. There is no rest between presses.
6. **No phone:** a steady carrier at 45% per output, so the lighter works as a plain arc lighter.
7. **Music:** the audio sets the width of every pulse: `duty = base + depth * sample`, 28% ± 17%.
8. **Bluetooth:** an A2DP speaker named `"Arc Lighter"`. After a start it calls the last phone again, and the phone volume sets the depth.
9. **Sleep:** deep sleep 5 minutes after the end of the last press, or after the start (`PRESS_SLEEP_MS`). Music, a connected phone or USB do not change this. A lever held for 10 s without arcs also ends in sleep. A press wakes the board (ext0 on GPIO27) and does not fire. The expected sleep current is about 70 µA (an estimate).
10. **Watchdog:** a crash or hang restarts only the CPUs while the LEDC and the pin routing run on, so the panic hook drives both pins LOW. A hang with interrupts off ends in the interrupt watchdog (300 ms: hook, 600 ms: reset of all digital parts).
11. **Battery:** at rest it refuses to fire and blinks the LED below 3.4 V, and sleeps below 3.2 V. While firing, it stops the burst if the loaded voltage stays under 3.0 V for 1 s.
12. **Brown-out:** each burst ramps up over 10 ms (`SOFT_START_MS`), and the capacitor across BAT and GND also helps. Do not disable the brown-out detector.
13. **USB:** no arcs while USB is connected, and connecting it stops a running burst.

## Bench remote build (sound bench, not for normal use)

`BENCH_REMOTE=1` builds a firmware that fires from Bluetooth control frames in the right audio channel (`tools/sound_bench/PROTOCOL.md`). In this build the lever never fires, and any press locks the remote until restart. The normal build has none of this code; its binary is identical apart from the ELF digest. The files are `bench_remote.h` (decoder and rules) and `press_policy.h`, and the settings are `BENCH_*`, `SOUND_HALF_PERIOD` and `BALANCE_TRIM_TENTH_PCT` at the top of the sketch.

- Compile: `arduino-cli compile --fqbn esp32:esp32:adafruit_feather_esp32_v2:PartitionScheme=huge_app --build-property "compiler.cpp.extra_flags=-DBENCH_REMOTE=1" --output-dir firmware/bench_remote_build firmware/arc_lighter`
- **Never leave a bench build on a finished lighter.** It can fire without the lever. To go back, use the command in [Upload the finished build](#upload-the-finished-build).
- Bench builds go to deep sleep after 20 minutes without a remote burst (`BENCH_NO_BURST_SLEEP_MS`) and under 3.2 V at rest, even with a phone or Mac connected. A short lever tap wakes the board. Release the lever before the start is over (about 4 s), or the press locks the remote. After a wake, the remote waits for a frame with FIRE = 0.
- After uploading a normal build, check that the boot log has no `BENCH REMOTE BUILD` line, the LED gives no 3 slow flashes at a reset, and a press fires the arcs (on battery, USB out).
