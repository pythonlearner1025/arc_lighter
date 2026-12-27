# Build guide

This guide builds the finished version. Do the steps and checks in order, because they find shorts before the battery is connected.

The arcs are thousands of volts and ignite things, and a LiPo that is shorted or pierced can burn. Never fire the arcs while USB is connected. Probe your own board, because boards differ between lighters that look the same.

Contents: [Parts](#parts) · [How the board works](#how-the-lighter-board-works) · [Print](#1-print-the-case) · [Probe](#2-open-the-insert-and-probe-it) · [Remove the chip](#3-remove-the-control-chip) · [Wire](#4-solder-the-wires) · [Pulse test](#5-pulse-test-with-no-power-on-the-coils) · [First fire](#6-connect-the-battery-and-fire) · [Close the case](#7-close-the-case) · [Troubleshooting](#troubleshooting)

## Parts

| Part | Notes |
|---|---|
| Zippo 65828 double-arc insert | Board marked CRUISE RF-07. Its steel can, stock cell and control chip are not used. |
| Adafruit ESP32 Feather V2 (5400) | No headers. The version with soldered headers does not fit. |
| 1S LiPo pouch with a protection board | It must supply a few amps in bursts and accept the Feather's charge current. The capacity of the one in this build was not recorded. |
| Capacitor, 100 µF 10 V, 5 × 11 mm | Keeps the ESP32 from resetting when the arcs start. Panasonic ECA-1AM101 is one example. |
| Wire, 30 AWG silicone | For the two drive wires and the lever wire |
| Wire, 26 AWG | For B+ and B−, which carry the arc current |
| Kapton tape, heat-shrink | Cover every bare joint |
| Glue | The case is glued. The type was not recorded. |
| 2 × N-MOSFET, DPAK | Only if your transistors fail the test in step 2. Rated 60 V or more, fully on at 2.5 to 3 V. |
| 4 × 10 kΩ resistor | Only if your lever switches to battery + |

Tools: fine-tip iron, 63/37 solder, flux, solder wick, tweezers, flush cutters, wire strippers, safety glasses, a clothes peg, and a multimeter with beep, diode, Ω and DC V modes.

The case model leaves room for a pouch with a foil body 9.5 mm thick (0.5 mm of that is slack), 20.5 mm wide and 23 mm long, plus a taped end 7 mm long and 4.5 mm thick. These sizes were scaled from photos, so measure your cell.

## How the lighter board works

Each arc has its own chain:

```
Stock:     lever -> control chip -> 51 Ω -> transistor gate -> coil -> arc
Modified:  lever -> ESP32        -> 51 Ω -> transistor gate -> coil -> arc
```

**T1** is the transistor at the chimney end and **T2** is the other one. Hold the board so that a transistor's legs point at you: the gate (**G**) is the left leg, the source (**S**) is the right leg, and the short middle leg is not used. The resistor marked `510` is the 51 Ω one, in series with the gate. The one marked `562` is 5.6 kΩ from gate to source, and it holds the transistor off while the ESP32 starts or sleeps. **B+** is the pad of the stock red battery wire and **B−** is the joint of the black wire. Do not use the board's own micro-USB port again.

**Chip legs.** With the dot on the chip at the bottom left, legs 1 to 4 run left to right along the bottom row. Legs 5 to 8 run right to left along the top row, so leg 8 is above leg 1.

| Transistor side | Chip side |
|---|---|
| <img src="photos/board_transistor_side.jpg" alt="Transistor side of the board, marked CRUISE RF-07" height="600"> | <img src="photos/board_chip_side.jpg" alt="Chip side of the board with the 8-leg control chip" height="600"> |

## 1. Print the case

| Part | File in `case/print/` | Position on the bed |
|---|---|---|
| Body | `case_body_v7_final.stl` | Standing up, mouth at the top, 5 mm brim |
| Sled | `case_sled_v7_short26.stl` | On its back plate, pegs up (as exported) |
| Collar | `case_collar_v7.stl` | As exported |

`case_body_v7_final_pla.3mf` is the body sliced for a Bambu A1 mini: PLA, 0.16 mm layers, 3 walls, 15 % infill, no supports. The slicer estimates 19 g and 83 minutes.

**Measure your insert first.** The case holds the bare white frame and the chrome top, without the steel can, and the model uses these sizes:

| Size | mm | Name in `case/arc_case.scad` |
|---|---|---|
| Frame thickness | 9.4 | `frame_t` |
| Frame width at its faces | 32.72 | `fw_face` |
| Frame width at mid-thickness | 34.8 | `fw_mid` |
| Frame height | 26.3 | `frame_h` |
| Chrome top, width | 36.4 | `top_w` |
| Chrome top, depth | 11.66 | `top_d` |
| Chrome top, height | 21.5 | `top_h` |

If a size is off by more than about 0.3 mm, change it and export the parts again. The `p5_` values set the pouch size. These commands reproduce the three final files:

```bash
openscad -D 'cell="v5"' -D p5_v6=true -D p5_v7=true -D 'part="body"' -D p7_groove_dn=3.0 -o body.stl case/arc_case.scad
openscad -D 'cell="v5"' -D p5_v6=true -D p5_v7=true -D 'part="sled"' -D p5_shift=1.4 -o sled.stl case/arc_case.scad
openscad -D 'cell="v5"' -D p5_v6=true -D p5_v7=true -D 'part="collar"' -o collar.stl case/arc_case.scad
```

| Print problem | Fix |
|---|---|
| Sled does not slide in | Trim the brim and the spread-out first layer from the bottom edge |
| Feather does not fit on the pegs | Pegs are 2.3 mm for 2.5 mm holes. Shave them, or lower `peg_d`. |
| USB-C socket does not reach the slot | Push the Feather fully onto the pegs. The slot has 0.5 mm of air per side (`usb_fit`). |
| Body lifts off the bed | Clean the plate, keep the brim, print the body alone |

## 2. Open the insert and probe it

![The insert with its steel can removed: chrome top and lever, black coil block, circuit board and stock battery](photos/insert_open.jpg)

Do these tests in order and write the results down. The probe maps show the points on a CRUISE RF-07 board.

1. **Open it.** Slide the steel can off the white frame, and the pins come out. The can is not used again.
2. **Disconnect the stock cell.** Unsolder the red wire at B+ and tape its end at once, then unsolder the black wire. Never let the two ends touch. Remove the cell and recycle it. DC V from B+ to B− must now read about 0 V.
3. **Check the transistor type** ([map](probe-maps/transistor_type.png)). With the meter in diode mode, put the probes on G and S, then swap them. Test both T1 and T2.
   - MOSFET, good: the same reading both ways, or OL both ways, or 0.5 to 0.8 V only with red on S.
   - Bipolar, stop: 0.5 to 0.8 V with red on G. An ESP32 pin cannot drive it.
   - Read the code on each transistor and check in its datasheet that it switches fully on with 3.3 V at the gate.
4. **Find the two drive legs** ([map](probe-maps/drive_legs.png)). With the meter on 200 Ω, hold one probe on the G leg of T1 and touch each chip leg. The leg at about 51 Ω drives T1. Repeat for T2, which must be a different leg. If no leg reads about 51 Ω, stop: your board works differently.
5. **Find the lever leg** ([map](probe-maps/lever_leg.png)). Set the meter to beep with the black probe on B−. Hold the lever down with a clothes peg and touch each chip leg, then release the lever and test the legs that beeped. The one that goes quiet is the lever leg, and a leg that always beeps is ground.
   - If no leg changes, repeat with the black probe on B+. A leg that changes now means the lever switches to battery +. That can damage the ESP32, so use the resistor fix in [Troubleshooting](#troubleshooting).

On the board in this build, T1 is leg 6, T2 is leg 5 and the lever is leg 7. Do not copy these numbers without probing.

## 3. Remove the control chip

1. Take a photo and mark the leg numbers on it. The pads keep these numbers.
2. Put flux on the legs and cut each leg with flush cutters where it leaves the chip body. Do not pry or pull, because the pads tear off.
3. Heat each leg stub, lift it off with tweezers, and clean the pads with wick.
4. Test the bare pads ([map](probe-maps/bare_pads.png)):

| Probes | Meter | Expect |
|---|---|---|
| T1 drive pad to T1 G | Ω | about 51 Ω |
| T2 drive pad to T2 G | Ω | about 51 Ω |
| Each G to B− | 20 kΩ | about 5.6 kΩ |
| Lever pad to B−, lever held | beep | beeps |
| Lever pad to B−, lever released | beep | silent |
| T1 drive pad to T2 drive pad | beep | silent |

If a row is wrong, look for a solder bridge or a leg stub and fix it before you continue.

## 4. Solder the wires

| # | Lighter board | Feather | Gauge | Cut length |
|---|---|---|---|---|
| 1 | T1 drive pad | **A1** (GPIO25) | 30 AWG | 105 mm |
| 2 | T2 drive pad | **A0** (GPIO26) | 30 AWG | 105 mm |
| 3 | Lever pad | **27** (GPIO27) | 30 AWG | 105 mm |
| 4 | B+ | **BAT** | 26 AWG | 120 mm |
| 5 | B− | **GND** | 26 AWG | 90 mm |

The lengths come from the case model and include about 15 mm spare, but check them against your parts before you cut. The gauges of 4 and 5 follow the arc current; the gauge on the finished lighter was not recorded.

1. Strip 2 mm, tin each end, and tape a number on each wire.
2. Solder all five wires to the lighter board, heating each joint for 1 to 2 s, and tape the wires down with Kapton.
3. Put wires 1, 2, 3 and 5 into the Feather from the plain side and solder them on the chip side, where the names are printed.
4. **Leave wire 4 loose and tape its end.** Do not connect the LiPo yet.
5. With USB unplugged, test on beep:

| Probes | Expect |
|---|---|
| B+ to B− | silent, or a short chirp |
| A1 to A0 | silent |
| 27 to A1, and 27 to A0 | silent |
| 27 to GND, lever released | silent |
| 27 to GND, lever held | beeps |
| Each Feather pin to its pad | beeps |
| BAT to GND on the Feather | silent, or a short chirp |

A steady beep where you expect silence is a short. Find it now.

## 5. Pulse test, with no power on the coils

This test shows that the ESP32 drives the transistors correctly while the coils have no power. **Wire 4 must be loose and taped, and the LiPo must not be connected.**

The normal firmware blocks its outputs while USB is connected, so this test needs a special build with `USB_BLOCK=0`:

```bash
arduino-cli compile --upload -p <port> --fqbn esp32:esp32:adafruit_feather_esp32_v2:PartitionScheme=huge_app --build-property "compiler.cpp.extra_flags=-DUSB_BLOCK=0" firmware/arc_lighter
```

1. Keep phones disconnected, and release the lever once after power-up.
2. Set the meter to DC V, with black on B− and red on the G leg of T1. Read it with the lever released, then held, and repeat on T2.
   - **Pass:** about 0 V released and about 1.5 V held, on both.
   - The voltage drops to 0 V after 20 s. Release the lever to start again.
   - **Stop** if there is any voltage with the lever released, or a steady 3.3 V, because the coil would fire on its own.
   - If it stays at 0 V, read the serial log at 115200 baud. A Feather without a battery may report a low battery. For this test only, you can set `VBAT_PROTECT` to 0 in the sketch, which also limits a press to 3 s.
3. **Load the normal firmware again** ([firmware/README.md](../firmware/README.md#upload-the-finished-build)). If you changed `VBAT_PROTECT`, set it back to 1.
4. The log must show `VBAT_PROTECT=1` and `USB power present: arcs blocked`. Hold the lever: both G legs must now stay at 0 V.
5. Unplug USB.

## 6. Connect the battery and fire

From here on the board is live all the time. Work on wood, and keep metal clips and metal tools away from bare joints, since a metal clip can short the battery.

1. Solder wire 4 to **BAT**.
2. Put heat-shrink on both capacitor leads and solder it across BAT and GND, **striped side to GND**.
3. Check again that BAT to GND is not a steady beep. The capacitor can make a short chirp.
4. Solder the LiPo black wire to **GND**, then the red wire to **BAT**, last. Keep the bare ends apart.
5. Cover every bare joint with Kapton.
6. **First fire.** With USB unplugged, safety glasses on and the tips pointed away from you, have flush cutters ready and press the lever for 1 s.
   - Expect both arcs with a steady buzz, only while you hold the lever.
   - **If it fires alone or does not stop, cut the LiPo red wire.** Cut only that wire, because cutting both together shorts the battery.
   - If the lighter was asleep, the first press only wakes it.

When USB is connected, the log shows a `VBAT = ... mV` line, which must agree with a meter on BAT and GND within about 100 mV.

## 7. Close the case

Unplug USB. The battery is connected now, so keep metal tools away and keep off the lever: a press fires the arcs.

1. Put Kapton on the coil end of the LiPo.
2. Put the LiPo in the white frame from the open side, coil end up and taped end down, without bending or pushing it hard. At most 8.9 mm of foil may stand out below the frame, or it presses on the ESP32 module.
3. Slide the collar up over the Feather, the LiPo and the frame, with the sloped edge toward the chimney. Keep the thin copper coil wires inside the collar.
4. Slide the rails of the sled along the frame, up to the stop.
5. Press the Feather onto the four pegs, chips facing you and USB-C down.
6. Lay the wires beside the ESP32 module rather than across its antenna end, and put the capacitor in the free strip beside the chips. No wire may stand out in front of the LiPo.
7. Push the body on from below until the collar clicks in, with the USB-C socket in the slot. If it binds, stop, pull back and look. Do not pull the wires.
8. Test before you glue:
   - A USB-C plug fits. Unplug it.
   - The lever moves freely.
   - A phone connects to "Arc Lighter" from 5 m away.
   - One short press fires both arcs.
9. Glue the case parts together, keeping glue away from the LiPo, the wires, the lever and the USB-C socket. The exact glue points were not recorded.

## Troubleshooting

### Soldering

| Symptom | Fix |
|---|---|
| A drive pad came off | Solder the wire to the end of the `510` resistor away from the G leg, and check for about 51 Ω to G. |
| The lever pad came off | Follow its trace to the next part and solder there, then repeat the lever test. |
| Bridge between pads | Add flux and drag it off with a clean tip or wick, then repeat the pad test in step 3. |

### Electrical

| Symptom | Cause and fix |
|---|---|
| Nothing on a press | It may be asleep (press again), USB may be connected (unplug it), or the battery may be low (charge it). If none of these help, check wire 4, then wire 3, then repeat the pulse test with the battery and wire 4 disconnected. |
| LED blinks quickly on a press | The firmware refused to fire: low battery, USB connected, or press limit reached |
| Fires alone or does not stop | Cut the LiPo red wire. Look for a short on wire 3, the lever pad, or from a drive pad to B+. |
| Only one arc | Check wire 1 or 2 and its pad, then that G leg in the pulse test. The transistor can be damaged. |
| Arcs start, then the ESP32 resets | The battery voltage drops too far. Check the capacitor and charge the cell, then lower `MAX_DUTY_PCT` in the firmware. |
| Weak arcs | Charge the cell and repeat the pulse test: each G leg must read about 1.5 V. |
| Coils or transistors get hot | Use shorter presses and lower the duty settings in the firmware. |
| Lever works backwards, or it wakes at once | The lever switches to battery +. Put 10 kΩ in series from the lever pad to pin 27, and 30 kΩ (3 × 10 kΩ) from pin 27 to GND. Set `LEVER_ACTIVE_LOW` to 0 and build the firmware again. |
| Phone does not find it | Press the lever to wake it and wait 5 s. Delete the old pairing on the phone. |
| Bluetooth drops out | Move the wires away from the antenna end of the Feather |
| Harsh sound | Lower the phone volume |
| Weak sound | Raise the phone volume and charge the cell. |
| Does not charge | Try another USB-C cable, and check the LiPo wires at BAT and GND. |
| Battery is swollen, hot or smells sweet | Stop. Take it outside onto concrete. Do not charge it again. |

The firmware settings for sound and arc strength are in [firmware/README.md](../firmware/README.md#tuning-by-ear).

## Not tested

No result was recorded for these checks on the closed lighter:

- Case temperature after long presses
- The full set of press tests on the finished firmware
