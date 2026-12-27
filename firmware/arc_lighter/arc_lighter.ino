// ============================================================================
// Bluetooth music arc lighter
// Board : Adafruit ESP32 Feather V2 (product 5400), original ESP32
// Core  : Arduino-ESP32 (esp32 by Espressif) 3.3.13   -- see ../README.md
// Lib   : ESP32-A2DP (pschatzmann) 1.8.12
//
// What it does: drives the two transistors of a Zippo 65828 double-arc insert
// from GPIO25 / GPIO26 with two ~15.6 kHz outputs in antiphase. With no phone
// connected, a held lever gives a steady test carrier. With a phone connected,
// the audio changes the duty of every carrier period, so the arcs play music.
//
// Safety design (read this before changing anything):
//  * The two outputs come from ONE LEDC timer. Output A is high from count 0
//    to d. Output B is high from count T/2 to T/2 + d. d is clamped to
//    MAX_DUTY (< 50% minus the dead time) in ONE place, writeDuty(). So A
//    stays in the first half period and B in the second half, whatever d is
//    and whenever each channel latches a new d. They cannot overlap.
//  * A 15.6 kHz timer ISR (IRAM, no flash calls, no float, no division) does
//    the audio math, updates the duty, watches the lever and enforces the
//    20 s cap (60 s while music plays). A stalled main loop cannot keep the arcs on.
//  * Every stop path detaches both pins from the LEDC and writes them LOW as
//    plain GPIO. Not just "duty 0".
//  * A crash restarts only the CPUs. The LEDC and the pin routing run on through the crash print, the core dump
//    and the boot (measured: 1 s of drive signal). So the panic hook drives both pins LOW first. A hang with
//    interrupts off reaches the hook after 300 ms (interrupt watchdog). If that is blocked too, the second stage
//    of the same watchdog resets all digital parts after 600 ms, also the LEDC and the pin routing.
// ============================================================================

#include <Arduino.h>
#include "BluetoothA2DPSink.h"
#include "driver/ledc.h"
#include "driver/rtc_io.h"
#include "esp_sleep.h"
#include "esp_task_wdt.h"
#include "esp_rom_gpio.h"
#include "soc/gpio_struct.h"
#include "soc/gpio_sig_map.h"
#include "soc/ledc_struct.h"

#if !defined(ESP_ARDUINO_VERSION_MAJOR) || ESP_ARDUINO_VERSION_MAJOR < 3
#error "This sketch needs Arduino-ESP32 core 3.x (tested on 3.3.13). See firmware/README.md."
#endif

// ============================================================================
// SETTINGS  (the single block you may edit)
// ============================================================================

// --- Bluetooth ---------------------------------------------------------------
#define BT_NAME                "Arc Lighter"
#define RECONNECT_TRIES        5         // after a start: call the last phone this many times more (the library gives up after one failed call)
#define RECONNECT_EVERY_MS     8000      // time between the calls. One call takes up to about 5 s when the phone does not answer.

// --- Lever polarity ----------------------------------------------------------
// 1 = active-LOW: lever shorts GPIO27 to ground. Internal pull-up. Wake on LOW. (default)
// 0 = active-HIGH: lever switches to B+ through the 10k/30k divider
//     (docs/BUILD.md, Troubleshooting). No pull-up. Wake on HIGH.
#define LEVER_ACTIVE_LOW       1

// --- Carrier and dead time ---------------------------------------------------
#define CARRIER_HZ             15625.0f  // 10000..25000. Each output toggles every 32 us at 15.625 kHz.
#define DEAD_TIME_US           2.0f      // minimum gap between one output turning off and the other on
#define MAX_DUTY_PCT           45.0f     // per output; the code also caps it at 50% minus the dead time

// --- Duty shaping ------------------------------------------------------------
#define TEST_DUTY_PCT          45.0f     // steady duty with no phone (meter reads ~1.5 V per G leg)
#define BASE_DUTY_PCT          28.0f     // music mode: duty at silence. Keep well above 0 or the arc dies.
#define DEPTH_PCT              17.0f     // music mode: duty swing at a full-scale sample
#define MIN_DUTY_PCT           10.0f     // music mode: floor, keeps the arc alive in quiet parts
#define SOFT_START_MS          10        // duty ramps up over this time at the start of each burst (was 50: too slow for quick taps)

// --- Audio -------------------------------------------------------------------
#define DC_BLOCK_R_Q15         32604     // one-pole DC blocker, R = 0.995 (corner about 12 Hz at 15.6 kHz)
#define AUDIO_PREBUFFER        3584      // audio reserve at a start and after an underrun (~81 ms). Packets come up to ~46 ms late.
#define AUDIO_ACTIVITY_LEVEL   200       // peak level (of 32768) that counts as "audio is playing"
#define DEFAULT_SAMPLE_RATE    44100

// --- Sound of the arcs (runs in the Bluetooth task; see arc_sound.h) -------------
// Chain: mono -> high-pass -> slow look-ahead gain -> clip and filter -> volume. It adds 29 ms.
#define SOUND_HP_HZ            180.0     // high-pass corner (4th order)
#define SOUND_DRIVE_DB         2.0f      // peak level into the clip stage, dB over full level. More = louder and rougher.
#define SOUND_CLIP_LOW         0.85f     // lower clip limit, part of DEPTH_PCT: 28 - 0.85 x 17 = 13.6 % width
#define SOUND_RELEASE_MS       600.0     // the gain rises with this time constant
#define SOUND_RECENT_MS        10000.0   // the gain stays within SOUND_RANGE of the gain for the loudest part of about this time
#define SOUND_RANGE            6.0f
#define SOUND_MAX_GAIN         8.0f      // largest boost for a very quiet song
#define SOUND_GATE_LEVEL       150       // input peak (of 32768) below which it is a pause: the gain goes back to 1 ...
#define SOUND_PAUSE_MS         300.0     // ... with this time constant, and is back 12 ms before the next sound

// --- Activity measure (audio_dsp.h): the old sound chain. The arcs do not play it. ---
// Its output decides if "audio plays" (press limits). It also holds the volume of the phone.
// Chain: mono -> high-pass -> automatic gain -> soft clip -> volume.
#define AUDIO_HP_HZ            250.0f    // high-pass corner (2nd order). An arc cannot play bass.
#define AGC_TARGET_PCT         75.0f     // target peak level after gain, % of full scale
#define AGC_MAX_GAIN           8.0f      // largest boost (8 = +18 dB). Must stay under 15.
#define AGC_MIN_GAIN           0.25f     // largest cut for very loud input
#define AGC_GATE_LEVEL         150       // input peak envelope (of 32768) below which gain is not raised
#define AGC_ATTACK_MS          8.0f      // gain falls with this time constant
#define AGC_RELEASE_MS         500.0f    // gain rises with this time constant
#define AGC_ENV_RELEASE_MS     80.0f     // peak follower decay
#define SOFTCLIP_KNEE_PCT      50.0f     // output is linear below this, then bends toward full scale
#define VOLUME_GAMMA           1.0f      // volume curve: factor = (v/127)^gamma. 1.0 = half volume is -6 dB.
                                         // Replaces the library curve. 0 is silent, 127 is full level.

// --- Timing ------------------------------------------------------------------
#define BOOT_QUIET_MS          1000      // bench build only: no output for this long after boot. The normal build arms on a released lever, see ARM_RELEASE_MS.
#define LEVER_PRESS_MS         3         // a press must be stable this long before firing (3 reads in a row, 4 to 6 ms)
#define LEVER_DEBOUNCE_MS      10        // a release must be stable this long to end the press (the ISR has stopped the arcs before that)
#define LEVER_RELEASE_MS       3         // ISR stops after the lever reads released this long without a break
#define LEVER_NOISE_STEP       4         // a tick that reads "pressed" takes back this many "released" ticks
#define LEVER_SAMPLES          4         // pin reads per tick ...
#define LEVER_SAMPLE_GAP_NS    700       // ... this far apart; any "pressed" read makes the tick "pressed"
#define BURST_CAP_NORMAL_MS    20000     // on-time cap per press (all bursts of one press add up). Used with no phone or no audio.
#define BURST_CAP_MUSIC_MS     60000     // cap per press while a phone is connected and audio plays (chosen at press start)
#define MUSIC_AUDIO_RECENT_MS  1000      // "audio plays" = audio seen within this time of the press start
#define MUSIC_SILENCE_END_MS   2000      // long press ends when the press total is over the normal cap and audio is silent this long
#define ARM_RELEASE_MS         20        // after boot the lever must read released this long before any fire
#ifndef WAKE_PRESS_FIRES
#define WAKE_PRESS_FIRES       0         // 1 = the press that wakes the lighter fires too, if it is still held after the start (about 0.8 s). A pocket can do that.
#endif
#define BT_START_MAX_MS        15000     // Bluetooth start not finished after this long -> crash restart (the library retries a failed start without end)
#define PRESS_SLEEP_MS         300000    // this long after the end of the last press (or after the start) -> deep sleep. Music, a phone or USB do not change it.
#define HELD_SLEEP_MS          10000     // lever held this long without arcs (limit reached, pocket, stuck) -> deep sleep, wake on RELEASE
#define WDT_TIMEOUT_MS         3000      // main loop must run at least this often

// --- Sound sampling ------------------------------------------------------------
#ifndef SOUND_HALF_PERIOD
#define SOUND_HALF_PERIOD      1         // 1 = B takes the audio half a carrier period later than A (twice the sample rate). Measured on the arcs: images 10 to 20 kHz are 10 dB lower.
#endif
#ifndef BALANCE_TRIM_TENTH_PCT
#define BALANCE_TRIM_TENTH_PCT 0         // A duty x (1 + t), B duty x (1 - t), t in 0.1 % units (+-100 = +-10 %). 0 = off.
#endif

// --- Bench remote (see tools/sound_bench/PROTOCOL.md). Build with -DBENCH_REMOTE=1. ---
// 1 = fire from Bluetooth control frames in the right channel; the lever never fires, any press locks the remote.
// The normal build keeps 0: none of this code is compiled.
#ifndef BENCH_REMOTE
#define BENCH_REMOTE           0
#endif
// 1 = DRY RUN (needs BENCH_REMOTE=1): everything runs, but the drive pins are never connected to the LEDC.
// They stay plain GPIO LOW. Compile-time only.
#ifndef BENCH_DRY
#define BENCH_DRY              0
#endif
#if BENCH_DRY && !BENCH_REMOTE
#error "BENCH_DRY needs BENCH_REMOTE=1"
#endif
// LEDC fade length used for every duty update. The ESP32 LEDC runs a "fade" of duty_num steps after every
// duty_start, and accepts no new duty until it ends (IDF: "hardware does not support any duty change while a
// fade operation is running"). The driver default duty_num = 1 keeps duty_start set for a whole extra period,
// so writeDuty() lost every second value (measured: 7620 writes in 15272 ticks). duty_num = 0 ends the fade at
// once: one fresh value per period (measured: 15228 writes in 15273 ticks). 1 = the old driver default.
#ifndef LEDC_DUTY_NUM
#define LEDC_DUTY_NUM          0
#endif
#ifndef BENCH_LEDC_SWEEP
#define BENCH_LEDC_SWEEP       0         // dry build only: cycle LEDC fade settings every 1.5 s to measure which one gives one update per period
#endif
#define BENCH_BURST_MAX_MS     15000     // one remote burst, hard limit
#define BENCH_REST_MIN_MS      3000      // rest after a burst = burst time, at least this
#define BENCH_TOTAL_MS         180000    // total arc time since restart, then the remote locks
#define BENCH_FRAME_TIMEOUT_MS 400       // no valid FIRE frame for this long: stop
#define BENCH_AUDIO_TIMEOUT_MS 100       // no audio data for this long: stop
#define BENCH_NO_BURST_SLEEP_MS 1200000  // no remote burst for this long -> deep sleep, also with a phone or Mac connected (a forgotten bench build drained the cell)
#define BENCH_START_FRAMES     3         // valid FIRE frames in a row before a burst starts

// --- USB (see usbPoll()) -------------------------------------------------------
#ifndef USB_BLOCK
#define USB_BLOCK              1         // 1 = no arcs while USB power is present (normal build). 0 = off: GPIO3 is not read and never blocks.
#endif
#define USB_ON_MS              50        // USB counts as present after this long of unbroken HIGH on GPIO3 ...
#define USB_OFF_MS             200       // ... and as gone after this long of unbroken LOW

// --- Battery (millivolts of the cell; the Feather divides by 2) ---------------
// 1 = enforce the limits below (REQUIRED for any real fire).
// 0 = bench build: no battery protection, burst cap cut to 3 s, loud warnings. Bench on USB only.
#define VBAT_PROTECT           1
#define VBAT_REFUSE_MV         3400      // below this at rest: refuse to fire, blink the LED
#define VBAT_RECOVER_MV        3500      // refusal ends above this (hysteresis)
#define VBAT_SLEEP_MV          3200      // below this at rest: deep sleep
#define VBAT_LOAD_STOP_MV      3000      // while firing: stop the burst if the loaded reading stays below this ...
#define VBAT_LOAD_STOP_MS      1000      // ... for this long (any good reading restarts the count)
#define VBAT_LOAD_POLL_MS      100       // while firing: one averaged reading this often (8 ADC reads, one per loop pass)
#define VBAT_LOAD_FIRST_MS     15        // first loaded reading of a burst starts here, so quick taps are measured too
#define VBAT_POLL_MS           1000
#define VBAT_SETTLE_MS         1000      // no reading at rest until this long after a burst
#define VBAT_SLEEP_COUNT       3         // sleep only after this many low readings in a row

// --- Pins (Feather V2) -------------------------------------------------------
#define PIN_DRIVE1             25        // A1 -> 51 ohm -> transistor 1 gate
#define PIN_DRIVE2             26        // A0 -> 51 ohm -> transistor 2 gate
#define PIN_LEVER              27
// GPIO35 is the VBAT monitor: Adafruit's "ESP32 Feather V2 / Pinouts" page,
// "Battery Monitor": "VOLTAGE_MONITOR pin (GPI35) ... perform an analog read
// and multiply by two", two 200K resistors. The core variant calls it A13 and
// BATT_MONITOR.
#define PIN_VBAT               35
#define PIN_LED                13        // red LED
#define PIN_USB_SENSE          3         // UART0 RX. The USB chip drives it HIGH when idle, and that chip has power only from USB.

// ============================================================================
// END OF SETTINGS
// ============================================================================

// ---- derived constants ------------------------------------------------------
#if VBAT_PROTECT
#define CAP_PLAIN_MS BURST_CAP_NORMAL_MS
#define CAP_MUSIC_MS BURST_CAP_MUSIC_MS
#else
#warning "VBAT_PROTECT is 0: BENCH BUILD, NO BATTERY PROTECTION. Do not use for real fire."
#define CAP_PLAIN_MS 3000
#define CAP_MUSIC_MS 3000
#endif
// Highest tick rate is the highest carrier (25 kHz). The ISR tick counter is 32 bits.
static_assert((uint64_t)BURST_CAP_MUSIC_MS * 25000ULL / 1000ULL < 0xFFFFFFFFULL, "ISR tick counter would overflow");
static_assert(BURST_CAP_MUSIC_MS >= BURST_CAP_NORMAL_MS, "music cap must not be below the normal cap");
static_assert(PRESS_SLEEP_MS > BURST_CAP_MUSIC_MS, "the sleep time must be longer than a press");
static_assert(VBAT_LOAD_STOP_MV < VBAT_SLEEP_MV, "loaded stop must be below the at-rest sleep limit");
static_assert(VBAT_LOAD_POLL_MS >= 50 && VBAT_LOAD_STOP_MS >= 3 * VBAT_LOAD_POLL_MS, "loaded stop needs several readings");
static_assert(VBAT_LOAD_FIRST_MS >= SOFT_START_MS, "the first loaded reading must come after the ramp");
static_assert(VBAT_LOAD_POLL_MS + 40 < WDT_TIMEOUT_MS, "loaded readings must not starve the watchdog");
#include "press_policy.h"
#define SOUND_EXTRA (SOUND_HALF_PERIOD || (BALANCE_TRIM_TENTH_PCT != 0) || BENCH_REMOTE)
#if BENCH_REMOTE
#include "bench_remote.h"
#endif
#define AGC_TARGET_Q15     ((int32_t)(AGC_TARGET_PCT * 327.68f))
#define AGC_MAX_GAIN_Q16   ((int32_t)(AGC_MAX_GAIN * 65536.0f))
#define AGC_MIN_GAIN_Q16   ((int32_t)(AGC_MIN_GAIN * 65536.0f))
#define AGC_KNEE_Q15       ((int32_t)(SOFTCLIP_KNEE_PCT * 327.68f))
static_assert(AGC_MAX_GAIN < 15.0f && AGC_MAX_GAIN >= 1.0f, "AGC_MAX_GAIN must be 1..15");
static_assert(AGC_TARGET_PCT > 10.0f && AGC_TARGET_PCT <= 100.0f, "AGC_TARGET_PCT out of range");
static_assert(SOFTCLIP_KNEE_PCT >= 10.0f && SOFTCLIP_KNEE_PCT < 100.0f, "SOFTCLIP_KNEE_PCT out of range");
static_assert(CARRIER_HZ >= 10000.0f && CARRIER_HZ <= 25000.0f, "CARRIER_HZ out of range");
static_assert(LEVER_RELEASE_MS >= 1 && LEVER_RELEASE_MS <= 4, "release-to-stop must stay under 5 ms");
static_assert(DEAD_TIME_US >= 1.0f, "DEAD_TIME_US must be at least 1 us");

static constexpr uint32_t DUTY_BITS   = 12;
static constexpr int      PERIOD_CNT  = 1 << DUTY_BITS;      // 4096 counts per carrier period
static constexpr int      HALF_CNT    = PERIOD_CNT / 2;      // B starts here
static constexpr float    PERIOD_US_F = 1.0e6f / CARRIER_HZ;
// Largest duty that still leaves the dead time before the other output starts.
static constexpr float    DEAD_FRAC_F = DEAD_TIME_US / PERIOD_US_F;
static constexpr float    LIMIT_PCT_F = (0.5f - DEAD_FRAC_F) * 100.0f;
static constexpr float    MAXPCT_F    = (MAX_DUTY_PCT < LIMIT_PCT_F) ? MAX_DUTY_PCT : LIMIT_PCT_F;
static constexpr int      MAX_CNT_CT  = (int)(MAXPCT_F * PERIOD_CNT / 100.0f);
static_assert(MAX_CNT_CT > 200, "MAX_DUTY too small for this carrier and dead time");
static_assert(MAX_CNT_CT < HALF_CNT, "max duty must stay below half a period");
static_assert((HALF_CNT - MAX_CNT_CT) * PERIOD_US_F / PERIOD_CNT >= DEAD_TIME_US * 0.999f,
              "dead time not guaranteed");
static_assert(BASE_DUTY_PCT > MIN_DUTY_PCT && MIN_DUTY_PCT > 0.0f, "base must be above min, min above 0");

#include "audio_dsp.h"
#include "arc_sound.h"

#if BENCH_REMOTE
// The carrier can change at run time, so half period and period time are variables.
static uint32_t g_halfCntRt = HALF_CNT;
static float    g_periodUsRt = PERIOD_US_F;
#define HALF_CNT_NOW  ((int)g_halfCntRt)
#define PERIOD_US_NOW (g_periodUsRt)
#else
#define HALF_CNT_NOW  HALF_CNT
#define PERIOD_US_NOW PERIOD_US_F
#endif

#define LEDC_MODE    LEDC_HIGH_SPEED_MODE
#define LEDC_TIMER_N LEDC_TIMER_0
#define CH_A         LEDC_CHANNEL_0
#define CH_B         LEDC_CHANNEL_1
#define LEVER_ACTIVE_LEVEL (LEVER_ACTIVE_LOW ? 0 : 1)

static constexpr uint32_t DRIVE_MASK = (1UL << PIN_DRIVE1) | (1UL << PIN_DRIVE2);

// ---- shared state (DRAM, touched by the ISR) ----------------------------------
// Parameters are written by setup()/main loop while firing is off. The ISR reads them.
static volatile int32_t  g_maxCnt, g_minCnt, g_baseCnt, g_testCnt, g_gainQ4;
static volatile uint32_t g_capTicks, g_rampStepQ16, g_stepQ16;
static volatile uint32_t g_tickHz;
static volatile int32_t  g_windowRecip;   // 2^36 / g_stepQ16, see audioWindow(). Set with g_stepQ16 by setAudioStep().

static volatile uint8_t  g_firing;        // 1 while the ISR owns the outputs
static volatile uint8_t  g_music;         // 1 = music mode, 0 = steady test carrier
static volatile uint8_t  g_stopReason;    // set by ISR: 1 = lever released, 2 = burst cap, 3 = music ended, 4 = loaded battery low, 5 = ISR audio deadman, 6 = ISR frame deadman, 7 = USB present

#if SOUND_EXTRA
static volatile int32_t  g_trimQ15 = (int32_t)(BALANCE_TRIM_TENTH_PCT * 32768 / 1000);   // A x (1 + t), B x (1 - t)
static volatile uint8_t  g_halfSample = SOUND_HALF_PERIOD;
#endif
#if BENCH_REMOTE
static volatile uint32_t g_audioDeadTicks, g_frameDeadTicks;   // ISR deadmen: reloaded by the BT task / main loop
static volatile uint32_t g_audioReload, g_frameReload;
static volatile uint8_t  g_rawMode;
static volatile uint32_t g_isrSumCyc, g_isrMaxCyc, g_isrCount;  // ISR run time, cycles per tick
#endif

// ISR private state (main resets it only while g_firing == 0)
static uint32_t g_tickCount, g_relCount, g_rampQ16, g_acc;
static volatile uint32_t g_glitch;        // ticks that read "released" while firing and then recovered
static uint32_t g_relTicksNeeded, g_sampleGapCyc;   // set in setup()
static int32_t  g_x1, g_y1;
static uint8_t  g_primed;

// Audio ring buffer: BT task writes head, ISR writes tail. Free-running indices.
#define RING_SIZE 8192                    // power of two, ~186 ms at 44.1 kHz: the reserve plus late packets that arrive together
#define RING_MASK (RING_SIZE - 1)
static int16_t           g_ring[RING_SIZE];
static volatile uint32_t g_head, g_tail;
static_assert(AUDIO_PREBUFFER <= RING_SIZE / 2, "the ring needs room above the reserve");
static uint32_t g_seenHead, g_quietTicks;  // trimRing() (ISR only): last head, ticks without new samples
#if BENCH_DRY
// Ring counters of one burst: underruns, refills after them, windows without audio, lowest and highest fill while playing.
struct RingStat { uint32_t under, refill, silent, lo, hi; };
static RingStat g_ringStat;
#endif

// ---- other state (main context) -----------------------------------------------
static BluetoothA2DPSink a2dp_sink;
static AudioDsp g_dsp;                    // activity measure and volume
static ArcSound g_snd;                    // the sound (BT task only)
static uint32_t g_sndLastMs;              // BT task: time of the last audio data

// Our own volume control. The library applies nothing to the samples; it only
// tells us the AVRCP volume, and AudioDsp applies it once, after the gain stage.
// A phone that never sends a volume leaves the default (full level).
class ArcVolumeControl : public A2DPVolumeControl {
 public:
  void update_audio_data(uint8_t *, uint16_t) override {}
  void update_audio_data(Frame *, uint16_t) override {}
  void set_volume(uint8_t v) override { g_dsp.setVolume(v); }
};
static ArcVolumeControl g_volCtl;
static hw_timer_t *g_timer = nullptr;

static volatile bool     g_btStarted   = false;   // set when a2dp_sink.start() has returned
static volatile bool     g_btConnected = false;
static volatile bool     g_btPlaying   = false;
static volatile int      g_btVolume    = -1;
static volatile uint32_t g_lastAudioMs = 0;
static volatile uint32_t g_sampleRate  = DEFAULT_SAMPLE_RATE;

enum State { ST_IDLE, ST_FIRING, ST_CAPPED };
static State    g_state = ST_IDLE;
static uint32_t g_stateSince = 0;
static uint32_t g_lastFireEndMs = 0;
static int      g_vbatMv = 0;             // 0 = not read yet
static uint32_t g_lastVbatMs = 0;
static bool     g_lowRefuse = false;
static bool     g_sleepRequested = false;
static const char *g_sleepReason = "";
static uint32_t g_ledBlinkUntil = 0;
static uint32_t g_burstStartMs = 0;
static uint32_t g_pressCapMs = CAP_PLAIN_MS;     // press limit, chosen when the press starts
static LoadMonitor g_load;
static uint32_t g_burstAllowedMs = 0;     // on-time left for this press when the burst started
static uint32_t g_pressUsedMs = 0;        // on-time already used by this press (all bursts)
static bool     g_armed = false;          // set once the lever has read released after boot
static int      g_vbatPinMv = 0;
static int      g_lowCount = 0;

// ---- logging ------------------------------------------------------------------
#define LOG(fmt, ...) Serial.printf("[%8lu] " fmt "\n", (unsigned long)millis(), ##__VA_ARGS__)

// ============================================================================
// Output control. These are the only functions that touch the drive pins after setup.
// ============================================================================

// Detach both pins from the LEDC and drive them LOW as plain GPIO. Register-only,
// so it is safe in the ISR, in the main loop and in the panic hook. Idempotent.
static inline void IRAM_ATTR forceOutputsLow() {
  GPIO.func_out_sel_cfg[PIN_DRIVE1].func_sel = SIG_GPIO_OUT_IDX;
  GPIO.func_out_sel_cfg[PIN_DRIVE2].func_sel = SIG_GPIO_OUT_IDX;
  GPIO.out_w1tc = DRIVE_MASK;
  GPIO.enable_w1ts = DRIVE_MASK;
}

// Runs with the constructors after every reset, before the Arduino core and setup() start.
static void __attribute__((constructor(101))) earlyOutputsLow() { forceOutputsLow(); }

// Runs at the start of every panic, before the crash print and the core dump. The pins then stay plain LOW outputs
// through the restart, because a panic restart does not reset the GPIO registers.
static void IRAM_ATTR onPanic(arduino_panic_info_t *, void *) { forceOutputsLow(); }

// The only place a duty reaches the hardware after startup. Clamps to
// [1, g_maxCnt]. 1 not 0, because duty 0 with a non-zero hpoint is not a
// documented "always low" case on the ESP32 LEDC. A 1-count pulse is 16 ns.
// ESP32 LEDC latches the new duty at the next timer overflow, so each channel
// changes only at a period boundary. If the previous update is still pending
// (duty_start still set) we skip this tick and keep the old, already valid, duty.
#if BENCH_DRY
// ISR-side LEDC counters (dry build only): per channel, how often the write was skipped because
// duty_start was still set, how often duty_rd really changed, and how many ticks duty_start stayed set.
struct LedcDbg { uint32_t wr, skip, chg, hist[4]; uint32_t busy; uint8_t armed; uint32_t prevRd; uint32_t diff, fast; };
static LedcDbg g_ldbg[2];
static uint32_t g_phN, g_phSum, g_phMin = 0xFFFFFFFF, g_phMax;     // LEDC counter value when the ISR writes
static volatile int32_t g_cfgPending = -1;
static int32_t g_cfgApplied = -1;
struct LedcCfg { uint8_t num, cycle, scale; };
static const LedcCfg kCfgs[] = {{1,1,0},{0,0,0},{0,1,0},{1,0,0},{2,1,0},{1,2,0},{1,1,1}};
#define N_LEDC_CFGS ((int)(sizeof(kCfgs) / sizeof(kCfgs[0])))
#endif

#if SOUND_EXTRA
// Two-output form: A and B can carry different duties (half-period sampling, balance trim).
// This is still the only place that clamps: both values go through [1, g_maxCnt].
static inline void IRAM_ATTR writeDuty(int32_t dA, int32_t dB) {
  const int32_t mx = g_maxCnt;
  if (dA > mx) dA = mx;
  if (dA < 1)  dA = 1;
  if (dB > mx) dB = mx;
  if (dB < 1)  dB = 1;
  auto &a = LEDC.channel_group[0].channel[CH_A];
  auto &b = LEDC.channel_group[0].channel[CH_B];
#if BENCH_DRY
  {
    // Counters and the fade-setting sweep. Dry build only: the pins are not connected.
    const uint32_t cnt = LEDC.timer_group[0].timer[LEDC_TIMER_N].value.timer_cnt;
    g_phN++; g_phSum += cnt; if (cnt < g_phMin) g_phMin = cnt; if (cnt > g_phMax) g_phMax = cnt;
    const int32_t want = g_cfgPending;
    if (want >= 0 && want != g_cfgApplied) {
      const LedcCfg c = kCfgs[want % N_LEDC_CFGS];
      for (int i = 0; i < 2; i++) { auto &ch = LEDC.channel_group[0].channel[i == 0 ? CH_A : CH_B];
        ch.conf1.duty_num = c.num; ch.conf1.duty_cycle = c.cycle; ch.conf1.duty_scale = c.scale; }
      g_cfgApplied = want;
    }
    for (int i = 0; i < 2; i++) {
      auto &ch = (i == 0) ? a : b;
      LedcDbg &d = g_ldbg[i];
      const uint32_t rd = ch.duty_rd.duty_read >> 4;
      if (rd != d.prevRd) { d.chg++; d.prevRd = rd; }
      if (ch.conf1.duty_start) { d.skip++; if (d.armed) d.busy++; }
      else if (d.armed) { d.hist[d.busy > 3 ? 3 : d.busy]++; d.armed = 0; }
    }
    if (!a.conf1.duty_start) {
      const uint32_t before = a.duty_rd.duty_read >> 4;
      a.duty.duty = (uint32_t)dA << 4; a.conf1.duty_start = 1; g_ldbg[0].wr++; g_ldbg[0].armed = 1; g_ldbg[0].busy = 0;
      if ((uint32_t)dA != before) {
        // Does the live duty change inside the ISR (immediate) or only at the next period start (latched)?
        g_ldbg[0].diff++;
        const uint32_t t0 = esp_cpu_get_cycle_count();
        while (esp_cpu_get_cycle_count() - t0 < 960) { if ((a.duty_rd.duty_read >> 4) != before) { g_ldbg[0].fast++; break; } }   // 4 us
      }
    }
    if (!b.conf1.duty_start) { b.duty.duty = (uint32_t)dB << 4; b.conf1.duty_start = 1; g_ldbg[1].wr++; g_ldbg[1].armed = 1; g_ldbg[1].busy = 0; }
    return;
  }
#endif
  if (!a.conf1.duty_start) { a.duty.duty = (uint32_t)dA << 4; a.conf1.duty_start = 1; }
  if (!b.conf1.duty_start) { b.duty.duty = (uint32_t)dB << 4; b.conf1.duty_start = 1; }
}
#else
static inline void IRAM_ATTR writeDuty(int32_t d) {
  const int32_t mx = g_maxCnt;
  if (d > mx) d = mx;
  if (d < 1)  d = 1;
  auto &a = LEDC.channel_group[0].channel[CH_A];
  auto &b = LEDC.channel_group[0].channel[CH_B];
  if (!a.conf1.duty_start) { a.duty.duty = (uint32_t)d << 4; a.conf1.duty_start = 1; }
  if (!b.conf1.duty_start) { b.duty.duty = (uint32_t)d << 4; b.conf1.duty_start = 1; }
}

#endif

static inline void IRAM_ATTR stopFromIsr(uint8_t reason) {
  forceOutputsLow();
  g_stopReason = reason;
  g_firing = 0;
}

// Audio samples per tick, and the matching gain for audioWindow(). Task context (it divides).
// Two stores: a tick between them can get one value with the old gain (44.1 <-> 48 kHz: 9 % off, still clamped).
static void setAudioStep(uint32_t rate) {
  const uint32_t step = (uint32_t)(((uint64_t)rate << 16) / g_tickHz);
  g_windowRecip = (int32_t)((1ULL << 36) / step);
  g_stepQ16 = step;
}

// While nothing plays: keep only the newest AUDIO_PREBUFFER samples, so a start has its full reserve at once.
// No new samples for 1/8 s (pause, disconnect): empty the ring, so old sound cannot play later, and ask for a full reserve again.
static inline void IRAM_ATTR trimRing() {
  const uint32_t head = __atomic_load_n(&g_head, __ATOMIC_ACQUIRE);
  const uint32_t quietMax = g_tickHz >> 3;
  if (head != g_seenHead) { g_seenHead = head; g_quietTicks = 0; }
  else if (g_quietTicks < quietMax) g_quietTicks++;
  const uint32_t keep = (g_quietTicks < quietMax) ? AUDIO_PREBUFFER : 0;
  if (keep == 0) g_primed = 0;
  else if (head - g_tail >= keep) g_primed = 1;
  if (head - g_tail > keep) __atomic_store_n(&g_tail, head - keep, __ATOMIC_RELEASE);
}

// audioWindow() helper: the part of the area that belongs to a window edge at k + u/65536, in Q12.
// a/2 + a*u + (b - a)*u^2/2, with a, b = samples k, k + 1. Every product fits in 32 bits at full scale.
static inline int32_t IRAM_ATTR edgeArea(uint32_t k, uint32_t u) {
  const int32_t a = g_ring[k & RING_MASK];
  const int32_t d = g_ring[(k + 1) & RING_MASK] - a;
  return a * 2048 + ((a * (int32_t)u + d * (int32_t)((u * u + 65536) >> 17)) >> 4);
}

// Mean of the audio over exactly stepQ16/65536 samples, with straight lines between the samples.
// The window starts where the last one ended: g_tail (whole samples) + g_acc (fraction, Q16).
// Every window has the same length, so there are no false tones from uneven windows (whole samples: 2 or 3 per tick).
// Area = sum of the n samples passed + edge(end) - edge(start). recip = 2^36 / stepQ16 makes it a mean.
// Returns false while the ring refills after an underrun.
static inline bool IRAM_ATTR audioWindow(uint32_t stepQ16, int32_t recip, int32_t &x) {
  const uint32_t u0 = g_acc;
  const uint32_t end = u0 + stepQ16;
  const uint32_t u1 = end & 0xFFFF;
  uint32_t n = end >> 16;
  if (n > 8) n = 8;                       // bounds the loop and the sum; 48 kHz at 10 kHz needs 5
  const uint32_t head = __atomic_load_n(&g_head, __ATOMIC_ACQUIRE);
  const uint32_t tail = g_tail;
  const uint32_t fill = head - tail;
#if BENCH_DRY
  const uint8_t played = g_primed;
#endif
  if (!g_primed) {
    if (fill >= (uint32_t)AUDIO_PREBUFFER) g_primed = 1;
  } else if (fill < n + 2) {              // the end edge reads samples n and n + 1
    g_primed = 0;                         // underrun: wait for the buffer to refill
  }
#if BENCH_DRY
  if (!g_primed) {
    if (played) g_ringStat.under++;
    g_ringStat.silent++;
  } else {
    if (!played && g_ringStat.under) g_ringStat.refill++;
    if (fill < g_ringStat.lo) g_ringStat.lo = fill;
    if (fill > g_ringStat.hi) g_ringStat.hi = fill;
  }
#endif
  if (!g_primed) return false;
  int32_t sum = 0;
  for (uint32_t i = 0; i < n; i++) sum += g_ring[(tail + i) & RING_MASK];
  const int32_t area = sum * 4096 + edgeArea(tail + n, u1) - edgeArea(tail, u0);
  g_acc = u1;
  __atomic_store_n(&g_tail, tail + n, __ATOMIC_RELEASE);
  x = (int32_t)(((int64_t)area * recip) >> 32);
  return true;
}

// One duty from the audio ring: window mean, DC blocker, duty. Base duty during an underrun, not zero, not garbage.
static inline int32_t IRAM_ATTR audioDuty(uint32_t stepQ16, int32_t recip) {
  int32_t duty = g_baseCnt;
  int32_t x;
  if (audioWindow(stepQ16, recip, x)) {
    // one-pole DC blocker: y = x - x1 + R*y1
    int32_t y = x - g_x1 + ((g_y1 * DC_BLOCK_R_Q15) >> 15);
    g_x1 = x;
    if (y > 32767) y = 32767;
    if (y < -32767) y = -32767;
    g_y1 = y;
    // duty = base + depth * y; gain already holds depth in counts * 16, so >> (15 + 4)
    duty = g_baseCnt + ((y * g_gainQ4) >> 19);
  }
  if (duty < g_minCnt) duty = g_minCnt;
  return duty;
}

// 15.6 kHz tick. IRAM, no flash calls, no float, no division, no logging.
static void IRAM_ATTR isrTick() {
  if (!g_firing) {
    // Idle: keep only the newest audio in the ring for the next burst, and
    // make sure nothing left a pin attached to the LEDC.
    trimRing();
    if (GPIO.func_out_sel_cfg[PIN_DRIVE1].func_sel != SIG_GPIO_OUT_IDX ||
        GPIO.func_out_sel_cfg[PIN_DRIVE2].func_sel != SIG_GPIO_OUT_IDX) {
      forceOutputsLow();
    }
    return;
  }
#if BENCH_REMOTE
  const uint32_t isrC0 = esp_cpu_get_cycle_count();
#endif

  // Lever: several reads per tick, a few hundred ns apart. Any "pressed" read
  // means pressed, so a drive-edge glitch cannot fake a release. A tick counts
  // as released only if every read is released; the ISR stops only after
  // g_relTicksNeeded such ticks in a row (LEVER_RELEASE_MS).
  uint32_t relReads = 0;
  {
    uint32_t t = esp_cpu_get_cycle_count();
    for (int i = 0; i < LEVER_SAMPLES; i++) {
      if ((int)((GPIO.in >> PIN_LEVER) & 1) != LEVER_ACTIVE_LEVEL) relReads++;
      if (i < LEVER_SAMPLES - 1) {
        t += g_sampleGapCyc;
        while ((int32_t)(esp_cpu_get_cycle_count() - t) < 0) {}
      }
    }
  }
#if BENCH_REMOTE
  // Bench: the lever only STOPS. Pressed on every read of g_relTicksNeeded ticks in a row (3 ms) -> stop.
  // A mixed tick is an edge glitch and restarts the count.
  if (relReads == 0) {
    if (++g_relCount >= g_relTicksNeeded) { stopFromIsr(1); return; }
  } else {
    if (relReads < (uint32_t)LEVER_SAMPLES) g_glitch++;
    g_relCount = 0;
  }
  // Deadmen, independent of the main loop: no audio data for 100 ms, or no valid FIRE frame for 400 ms.
  if (g_audioDeadTicks && --g_audioDeadTicks == 0) { stopFromIsr(5); return; }
  if (g_frameDeadTicks && --g_frameDeadTicks == 0) { stopFromIsr(6); return; }
#else
  // A pressed or mixed tick takes LEVER_NOISE_STEP back, not the whole count. So arc noise on the wire of a released
  // lever (up to 1 tick in 6) can delay the stop a little, but it cannot prevent it.
  if (relReads < (uint32_t)LEVER_SAMPLES) {
    if (relReads || g_relCount) g_glitch++;
    g_relCount = g_relCount > LEVER_NOISE_STEP ? g_relCount - LEVER_NOISE_STEP : 0;
  } else if (++g_relCount >= g_relTicksNeeded) {
    stopFromIsr(1);
    return;
  }
#endif
  // Burst cap, independent of the main loop.
  if (++g_tickCount >= g_capTicks) {
    stopFromIsr(2);
    return;
  }
  if (!g_music) g_primed = 0;             // no phone: a reconnect in this burst starts with fresh audio
  if (!g_primed) trimRing();

#if SOUND_EXTRA
  int32_t dA, dB;
  if (!g_music) {
    dA = dB = g_testCnt;
  } else if (g_halfSample) {
    // Two audio windows per carrier period: A takes the first half, B the later half.
    const uint32_t stepA = g_stepQ16 >> 1;
    const int32_t recip = g_windowRecip * 2;
    dA = audioDuty(stepA, recip);
    dB = audioDuty(g_stepQ16 - stepA, recip);
  } else {
    dA = dB = audioDuty(g_stepQ16, g_windowRecip);
  }
  if (dA > g_maxCnt) dA = g_maxCnt;
  if (dB > g_maxCnt) dB = g_maxCnt;
  if (g_rampQ16 < 65536) {
    g_rampQ16 += g_rampStepQ16;
    if (g_rampQ16 > 65536) g_rampQ16 = 65536;
    dA = (int32_t)(((uint32_t)dA * g_rampQ16) >> 16);
    dB = (int32_t)(((uint32_t)dB * g_rampQ16) >> 16);
  }
  const int32_t tr = g_trimQ15;
  if (tr) {                               // balance: A x (1 + t), B x (1 - t); writeDuty() clamps the result
    dA += (int32_t)(((int64_t)dA * tr) >> 15);
    dB -= (int32_t)(((int64_t)dB * tr) >> 15);
  }
  writeDuty(dA, dB);
#if BENCH_REMOTE
  {
    const uint32_t c = esp_cpu_get_cycle_count() - isrC0;
    g_isrSumCyc += c; g_isrCount++;
    if (c > g_isrMaxCyc) g_isrMaxCyc = c;
  }
#endif
}
#else
  int32_t duty;
  if (!g_music) {
    duty = g_testCnt;
  } else {
    duty = audioDuty(g_stepQ16, g_windowRecip);
  }
  if (duty > g_maxCnt) duty = g_maxCnt;

  // Soft start.
  if (g_rampQ16 < 65536) {
    g_rampQ16 += g_rampStepQ16;
    if (g_rampQ16 > 65536) g_rampQ16 = 65536;
    duty = (int32_t)(((uint32_t)duty * g_rampQ16) >> 16);
  }
  writeDuty(duty);
}
#endif

static bool parkDuties();

// Main context only.
static void setupLedc() {
  ledc_timer_config_t tcfg = {};
  tcfg.speed_mode      = LEDC_MODE;
  tcfg.duty_resolution = (ledc_timer_bit_t)DUTY_BITS;
  tcfg.timer_num       = LEDC_TIMER_N;
  tcfg.freq_hz         = (uint32_t)CARRIER_HZ;
  tcfg.clk_cfg         = LEDC_AUTO_CLK;
  if (ledc_timer_config(&tcfg) != ESP_OK) LOG("ERROR: ledc_timer_config failed");

  // This core rejects gpio_num = -1, so configure the channels with the real
  // pins and detach them at once. The duty is 1 count (16 ns), so the pins
  // stay LOW meanwhile. startOutputs() attaches them again when a burst starts.
  ledc_channel_config_t c = {};
  c.gpio_num   = PIN_DRIVE1;
  c.speed_mode = LEDC_MODE;
  c.timer_sel  = LEDC_TIMER_N;
  c.intr_type  = LEDC_INTR_DISABLE;
  c.duty       = 1;
  c.channel    = CH_A;
  c.hpoint     = 0;
  esp_err_t e1 = ledc_channel_config(&c);
  c.gpio_num   = PIN_DRIVE2;
  c.channel    = CH_B;
  c.hpoint     = HALF_CNT_NOW;            // B starts half a period after A
  esp_err_t e2 = ledc_channel_config(&c);
  forceOutputsLow();
  if (e1 != ESP_OK || e2 != ESP_OK) LOG("ERROR: ledc_channel_config failed (%d, %d)", (int)e1, (int)e2);
  // Program the duty/update registers once through the driver, so the ISR only
  // has to write the duty value and the start bit.
  if (!parkDuties()) LOG("ERROR: could not park duties in setup");
  // The timer runs freely from now on. Pins are attached only while firing.
}

// Main context. Sets both channels to duty 1 (with their hpoints) and checks
// that the hardware took it. ledc_set_duty_and_update() needs the fade service
// (not installed), so use ledc_set_duty_with_hpoint() + ledc_update_duty().
static bool parkDuties() {
  const ledc_channel_t ch[2] = {CH_A, CH_B};
  const uint32_t hp[2] = {0, (uint32_t)HALF_CNT_NOW};
  for (int i = 0; i < 2; i++) {
    // wait until any earlier update has latched (duty_start self-clears)
    uint32_t t0 = micros();
    while (LEDC.channel_group[0].channel[ch[i]].conf1.duty_start && micros() - t0 < 1000) {}
    esp_err_t e = ledc_set_duty_with_hpoint(LEDC_MODE, ch[i], 1, hp[i]);
    if (e != ESP_OK) { LOG("ERROR: ledc_set_duty_with_hpoint ch%d = %d", (int)i, (int)e); return false; }
    e = ledc_update_duty(LEDC_MODE, ch[i]);
    if (e != ESP_OK) { LOG("ERROR: ledc_update_duty ch%d = %d", (int)i, (int)e); return false; }
  }
  delayMicroseconds((uint32_t)(3.0f * PERIOD_US_NOW));   // let both latch at the next overflow
  for (int i = 0; i < 2; i++) {
    if (ledc_get_duty(LEDC_MODE, ch[i]) != 1) { LOG("ERROR: duty ch%d did not latch", (int)i); return false; }
  }
  // ledc_set_duty_with_hpoint() just wrote duty_num = 1. Set the fade length (see LEDC_DUTY_NUM). Both channels are
  // idle here (duty_start is clear, the ISR does not run).
  for (int i = 0; i < 2; i++) LEDC.channel_group[0].channel[ch[i]].conf1.duty_num = LEDC_DUTY_NUM;
  return true;
}

// Returns false (and leaves the pins LOW) if the duties could not be parked.
static bool startOutputs() {
  // 1. Park both duties at the floor and check they latched (soft start needs this).
  if (!parkDuties()) { forceOutputsLow(); return false; }
  // 2. Reset ISR state (the ISR does not touch it while g_firing == 0).
  g_tickCount = 0; g_relCount = 0; g_glitch = 0; g_rampQ16 = 0; g_acc = 0;
  g_x1 = 0; g_y1 = 0;                       // g_primed stays: after a quick release and press the ring still holds its reserve
  g_stopReason = 0;
  // 3. Attach the pins and hand over to the ISR with the ISR masked.
  noInterrupts();
#if !BENCH_DRY
  esp_rom_gpio_connect_out_signal(PIN_DRIVE1, LEDC_HS_SIG_OUT0_IDX + CH_A, false, false);
  esp_rom_gpio_connect_out_signal(PIN_DRIVE2, LEDC_HS_SIG_OUT0_IDX + CH_B, false, false);
#endif   // BENCH_DRY: the pins stay plain GPIO LOW
  g_firing = 1;
  interrupts();
  return true;
}

static void stopOutputs() {
  g_firing = 0;           // the ISR sees this first ...
  forceOutputsLow();      // ... then both pins are plain LOW GPIO
}

#if BENCH_REMOTE
// ============================================================================
// Bench remote: carrier change and burst start (main loop only, outputs OFF)
// ============================================================================
// Set the carrier to `hz` and recompute every limit that depends on it:
// duty counts (12 bits up to 19 kHz, 11 bits above: 80 MHz / 4096 cannot make more than 19.5 kHz),
// dead time, tick rate, soft-start step, release ticks, audio step. Refuses while firing.
static bool applyCarrier(uint32_t hz) {
  if (g_firing) return false;
  forceOutputsLow();
  const int bits = (hz > 19000) ? 11 : 12;
  const int32_t period = 1 << bits;
  ledc_timer_config_t tcfg = {};
  tcfg.speed_mode      = LEDC_MODE;
  tcfg.duty_resolution = (ledc_timer_bit_t)bits;
  tcfg.timer_num       = LEDC_TIMER_N;
  tcfg.freq_hz         = hz;
  tcfg.clk_cfg         = LEDC_AUTO_CLK;
  const esp_err_t te = ledc_timer_config(&tcfg);
  if (te != ESP_OK) { LOG("ERROR: applyCarrier: ledc_timer_config(%lu Hz, %d bit) = %d (%s)", (unsigned long)hz, bits, (int)te, esp_err_to_name(te)); return false; }
  const esp_err_t re = ledc_timer_resume(LEDC_MODE, LEDC_TIMER_N);    // a reconfigured timer must be running for the duty to latch
  if (re != ESP_OK) LOG("WARNING: applyCarrier: ledc_timer_resume = %d (%s)", (int)re, esp_err_to_name(re));
  g_halfCntRt = (uint32_t)(period / 2);
  float realHz = (float)ledc_get_freq(LEDC_MODE, LEDC_TIMER_N);
  if (realHz < 5000.0f) realHz = (float)hz;
  const float periodUs = 1.0e6f / realHz;
  g_periodUsRt = periodUs;
  if (!parkDuties()) { LOG("ERROR: applyCarrier: parkDuties failed after the timer change (%lu Hz, %d bit, hpoint %lu)", (unsigned long)hz, bits, (unsigned long)g_halfCntRt); return false; }
  // Largest duty: MAX_DUTY_PCT, and 50 % minus the dead time, and the counted dead time (as in setup()).
  const float limitPct = (0.5f - DEAD_TIME_US / periodUs) * 100.0f;
  const float maxPct = (MAX_DUTY_PCT < limitPct) ? MAX_DUTY_PCT : limitPct;
  int32_t maxCnt = (int32_t)(maxPct * period / 100.0f);
  const int32_t deadCnt = (int32_t)(DEAD_TIME_US / periodUs * period) + 2;
  if ((int32_t)g_halfCntRt - maxCnt < deadCnt) maxCnt = (int32_t)g_halfCntRt - deadCnt;
  g_maxCnt = maxCnt;
  const uint32_t timerHz = 10000000;
  const uint32_t alarm = (uint32_t)(timerHz / realHz + 0.5f);
  g_tickHz = (uint32_t)(timerHz / (float)alarm + 0.5f);
  g_relTicksNeeded = (uint32_t)((uint64_t)LEVER_RELEASE_MS * g_tickHz / 1000);
  if (g_relTicksNeeded < 2) g_relTicksNeeded = 2;
  const uint32_t rampTicks = (uint32_t)((uint64_t)SOFT_START_MS * g_tickHz / 1000);
  g_rampStepQ16 = rampTicks ? (65536 / rampTicks) + 1 : 65536;
  setAudioStep(g_sampleRate);
  timerAlarm(g_timer, alarm, true, 0);
  g_audioReload = g_tickHz / 1000 * BENCH_AUDIO_TIMEOUT_MS;
  g_frameReload = g_tickHz / 1000 * BENCH_FRAME_TIMEOUT_MS;
  LOG("carrier %.1f Hz (requested %lu), %d-bit duty, tick %lu Hz, period %.2f us, max duty %ld of %ld (dead >= %.2f us)",
      realHz, (unsigned long)hz, bits, (unsigned long)g_tickHz, periodUs, (long)g_maxCnt, (long)period,
      (g_halfCntRt - g_maxCnt) * periodUs / period);
  return true;
}

// Apply the frame's settings and start the burst. `allowedMs` already holds every limit.
static bool benchStart(const BenchFrame &f, uint32_t allowedMs, uint32_t now) {
  if (g_lowRefuse || now < BOOT_QUIET_MS) { LOG("benchStart step 1 failed: %s", g_lowRefuse ? "battery refuse (VBAT low at rest)" : "boot lockout"); return false; }
  if (!applyCarrier(f.carrier)) { LOG("benchStart step 2 failed: applyCarrier(%u)", f.carrier); return false; }
  const int32_t period = (int32_t)(g_halfCntRt * 2);
  int32_t base = (int32_t)((int64_t)f.base * period / 10000);
  int32_t minc = (int32_t)((int64_t)f.minD * period / 10000);
  int32_t gain = (int32_t)((int64_t)f.depth * period / 10000 * 16);
  if (base > g_maxCnt) base = g_maxCnt;
  if (minc > g_maxCnt) minc = g_maxCnt;
  if (gain > 32768) gain = 32768;
  g_baseCnt = base; g_minCnt = minc; g_gainQ4 = gain; g_testCnt = base;
  g_music = 1;
  g_rawMode = f.raw() ? 1 : 0;
  g_trimQ15 = benchTrimQ15(f.pa);
  g_halfSample = (f.pb & 1) ? 1 : 0;
  g_capTicks = (uint32_t)((uint64_t)allowedMs * g_tickHz / 1000);
  g_audioDeadTicks = g_audioReload;
  g_frameDeadTicks = g_frameReload;
  g_isrSumCyc = 0; g_isrMaxCyc = 0; g_isrCount = 0;
#if BENCH_DRY
  g_ringStat = {0, 0, 0, 0xFFFFFFFF, 0};
#endif
  g_load.reset();
  g_burstStartMs = now;
  if (!startOutputs()) { LOG("benchStart step 3 failed: startOutputs (parkDuties)"); return false; }
  return true;
}
#endif

// ============================================================================
// Bluetooth
// ============================================================================
// Before the samples of one packet: a new sample rate, or a pause (the ring is empty then too, see trimRing()).
static inline void soundBegin() {
  const uint32_t now = millis();
  if (g_snd.rate != g_sampleRate) g_snd.setRate(g_sampleRate);
  if (now - g_sndLastMs > 125) g_snd.flush();
  g_sndLastMs = now;
}

#if BENCH_REMOTE
// Decoded frames go to the main loop through this small queue (BT task writes head, main loop reads tail).
static BenchDecoder g_dec;                // BT task only
static BenchFrame g_frameQ[8];
static volatile uint32_t g_qHead, g_qTail;
static volatile uint32_t g_lastCbMs;      // last time any audio data arrived
static volatile int32_t  g_dbgPeakL, g_dbgPeakR;   // peaks since the last report (BT task writes, main loop clears)
static volatile uint32_t g_dbgCb, g_dbgSamples;

static void audioCb(const uint8_t *data, uint32_t len) {
  // BT task. Left channel = sound, right channel = control frames (never sound).
  const int16_t *s = (const int16_t *)data;
  const uint32_t frames = len >> 2;
  uint32_t head = g_head;
  const uint32_t tail = __atomic_load_n(&g_tail, __ATOMIC_ACQUIRE);
  g_lastCbMs = millis();
  g_audioDeadTicks = g_audioReload;
  if (g_dsp.rate != g_sampleRate) g_dsp.setRate(g_sampleRate);
  if (g_dec.rate() != g_sampleRate) g_dec.setRate(g_sampleRate);   // bit = 36 samples at 44.1 kHz, 39.18 at 48 kHz
  const bool decode = true;
  int32_t pl = 0, pr = 0;
  const bool raw = g_rawMode;
  soundBegin();
  int peak = 0;
  for (uint32_t i = 0; i < frames; i++) {
    { const int32_t l = s[2 * i], r = s[2 * i + 1]; const int32_t al = l < 0 ? -l : l, ar = r < 0 ? -r : r; if (al > pl) pl = al; if (ar > pr) pr = ar; }
    if (decode) {
      BenchFrame f;
      if (g_dec.push(s[2 * i + 1], f)) {
        const uint32_t h = g_qHead;
        if (h - __atomic_load_n(&g_qTail, __ATOMIC_ACQUIRE) < 8) { g_frameQ[h & 7] = f; __atomic_store_n(&g_qHead, h + 1, __ATOMIC_RELEASE); }
      }
    }
    const int m = raw ? (int)s[2 * i] : (int)g_dsp.process(s[2 * i]);
    const int a = m < 0 ? -m : m;
    if (a > peak) peak = a;
    const int o = raw ? m : (int)g_snd.push(s[2 * i], g_dsp.volQ12);
    if (head - tail < RING_SIZE) {        // full: drop the new sample
      g_ring[head & RING_MASK] = (int16_t)o;
      head++;
    }
  }
  __atomic_store_n(&g_head, head, __ATOMIC_RELEASE);
  if (peak > AUDIO_ACTIVITY_LEVEL) g_lastAudioMs = millis();
  if (pl > g_dbgPeakL) g_dbgPeakL = pl;
  if (pr > g_dbgPeakR) g_dbgPeakR = pr;
  g_dbgCb++; g_dbgSamples += frames;
}
#else
static void audioCb(const uint8_t *data, uint32_t len) {
  // BT task: mono mix, activity measure, sound chain, ring. Measured: 22 % of one core.
  const int16_t *s = (const int16_t *)data;
  const uint32_t frames = len >> 2;
  uint32_t head = g_head;
  const uint32_t tail = __atomic_load_n(&g_tail, __ATOMIC_ACQUIRE);
  if (g_dsp.rate != g_sampleRate) g_dsp.setRate(g_sampleRate);
  soundBegin();
  int peak = 0, inMax = -32768, inMin = 32767;
  for (uint32_t i = 0; i < frames; i++) {
    const int in = ((int)s[2 * i] + (int)s[2 * i + 1]) >> 1;
    if (in > inMax) inMax = in;
    if (in < inMin) inMin = in;
    const int m = g_dsp.process(in);
    const int a = m < 0 ? -m : m;
    if (a > peak) peak = a;
    const int16_t o = g_snd.push(in, g_dsp.volQ12);
    if (head - tail < RING_SIZE) {        // full: drop the new sample
      g_ring[head & RING_MASK] = o;
      head++;
    }
  }
  __atomic_store_n(&g_head, head, __ATOMIC_RELEASE);
  // The swing of the input too: when music ends in digital zeros, the integer high-pass stays at a constant value (up to 400,
  // then x 8 gain), and that alone would count as "audio plays" for as long as the phone sends zeros.
  if (peak > AUDIO_ACTIVITY_LEVEL && inMax - inMin > 8) g_lastAudioMs = millis();
}
#endif

static void onConnState(esp_a2d_connection_state_t st, void *) {
  g_btConnected = (st == ESP_A2D_CONNECTION_STATE_CONNECTED);
  if (!g_btConnected) g_btPlaying = false;
}
static void onAudioState(esp_a2d_audio_state_t st, void *) {
  g_btPlaying = (st == ESP_A2D_AUDIO_STATE_STARTED);
}
static void onVolume(int v) { g_btVolume = v; }   // the volume is applied by AudioDsp (once), not by the library
static void onSampleRate(uint16_t r) {
  if (r < 8000) return;
  g_sampleRate = r;
  setAudioStep(r);
}

// ============================================================================
// Helpers
// ============================================================================
static inline bool leverRaw() { return digitalRead(PIN_LEVER) == LEVER_ACTIVE_LEVEL; }

// While the arcs burn: 16 reads, 4 us apart, cover one whole carrier period; the majority wins. The interrupt reads the
// lever at a FIXED phase of the carrier (same crystal), so drive-edge noise at that phase can hide a release from it on every
// tick. This vote does not depend on the phase, so the main loop still stops the arcs about 12 ms after the release.
// Before a start the vote is spread over 1 ms and needs 13 of 16, so a short noise burst on the open lever wire cannot start the arcs.
static bool leverVote(uint32_t gapUs = 4, int need = 9) {
  int n = 0;
  for (int i = 0; i < 16; i++) { if (leverRaw()) n++; delayMicroseconds(gapUs); }
  return n >= need;
}

static int readVbatMv() {
  uint32_t sum = 0;
  for (int i = 0; i < 8; i++) sum += analogReadMilliVolts(PIN_VBAT);
  g_vbatPinMv = (int)(sum / 8);
  return g_vbatPinMv * 2;                  // the Feather divides VBAT by 2
}

// Decide refuse / sleep from one reading. Sleep needs VBAT_SLEEP_COUNT low readings in a row.
static void evalBattery(int mv, bool verbose) {
  g_vbatMv = mv;
  if (verbose) LOG("VBAT = %d mV (pin %d mV x 2). Compare with a meter on BAT and GND.", mv, g_vbatPinMv);
  if (!VBAT_PROTECT) return;
  if (mv < VBAT_SLEEP_MV) {
    if (g_lowCount < VBAT_SLEEP_COUNT) g_lowCount++;
    LOG("battery below %d mV: low reading %d of %d", VBAT_SLEEP_MV, g_lowCount, VBAT_SLEEP_COUNT);
    if (g_lowCount >= VBAT_SLEEP_COUNT && !g_sleepRequested) {
      g_sleepRequested = true; g_sleepReason = "low battery";
    }
  } else {
    g_lowCount = 0;
    if (g_sleepRequested) { g_sleepRequested = false; LOG("battery reading good again: sleep request cleared"); }
  }
  if (mv < VBAT_REFUSE_MV) {
    if (!g_lowRefuse) LOG("battery low (%d mV): refusing to fire", mv);
    g_lowRefuse = true;
  } else if (mv >= VBAT_RECOVER_MV && g_lowRefuse) {
    g_lowRefuse = false;
    LOG("battery ok again (%d mV)", mv);
  }
}

// USB power sense. No pin of the Feather sees VBUS, so use the serial line from the USB chip: idle HIGH with USB,
// pulled LOW by our pull-down without USB. Incoming serial data keeps the last state.
static bool g_usb = false;
static void usbPoll(uint32_t now) {
  static bool last = false, first = true;
  static uint32_t since = 0;
  if (!USB_BLOCK) return;
  const bool hi = digitalRead(PIN_USB_SENSE) == HIGH;
  if (first) { first = false; g_usb = last = hi; since = now; if (hi) LOG("USB power present: arcs blocked"); }   // the lever can arm before USB_ON_MS
  if (hi != last) { last = hi; since = now; }
  if (hi != g_usb && now - since >= (hi ? USB_ON_MS : USB_OFF_MS)) {
    g_usb = hi;
    LOG("USB power %s%s", hi ? "present" : "gone", hi ? ": arcs blocked" : "");
  }
}

static void setState(State s, const char *why) {
  g_state = s;
  g_stateSince = millis();
  LOG("state -> %s (%s)", s == ST_IDLE ? "IDLE" : s == ST_FIRING ? "FIRING" : "CAPPED", why);
}

static void blinkLed(uint32_t ms) { g_ledBlinkUntil = millis() + ms; }

// Set when we slept with the lever held. The release then wakes the chip only to sleep again until the next press.
RTC_DATA_ATTR static bool g_sleptHeld = false;

// pressWakes: a press while we go to sleep wakes the chip again at once (else a held lever means: wake on the release).
static void enterDeepSleep(const char *why, bool pressWakes = false) {
  stopOutputs();
  LOG("deep sleep: %s (vbat %d mV)", why, g_vbatMv);
  bool pressed = false;                      // a tap during the disconnect must not get lost
  if (g_btConnected) {
    a2dp_sink.disconnect();
    for (int i = 0; i < 300; i++) { pressed |= leverRaw(); delay(1); }
  }
  Serial.flush();
  digitalWrite(PIN_LED, LOW);
  // Hold both drive pins LOW through deep sleep (board pulldowns back this up).
  const gpio_num_t drv[2] = {(gpio_num_t)PIN_DRIVE1, (gpio_num_t)PIN_DRIVE2};
  for (int i = 0; i < 2; i++) {
    rtc_gpio_init(drv[i]);
    rtc_gpio_set_direction(drv[i], RTC_GPIO_MODE_OUTPUT_ONLY);
    rtc_gpio_set_level(drv[i], 0);
    rtc_gpio_hold_en(drv[i]);
  }
  // Wake on the lever. The RTC peripheral domain must stay on for the pull-up.
  esp_sleep_pd_config(ESP_PD_DOMAIN_RTC_PERIPH, ESP_PD_OPTION_ON);
  // Lever up: wake on a press. Lever held: wake on the release (a wake on "pressed" would wake at once, again and again).
  g_sleptHeld = !pressWakes && leverRaw();
  if (pressWakes && pressed) esp_sleep_enable_timer_wakeup(1000);
  esp_sleep_enable_ext0_wakeup((gpio_num_t)PIN_LEVER, g_sleptHeld ? !LEVER_ACTIVE_LEVEL : LEVER_ACTIVE_LEVEL);
#if LEVER_ACTIVE_LOW
  rtc_gpio_pullup_en((gpio_num_t)PIN_LEVER);
  rtc_gpio_pulldown_dis((gpio_num_t)PIN_LEVER);
#else
  rtc_gpio_pullup_dis((gpio_num_t)PIN_LEVER);
  rtc_gpio_pulldown_dis((gpio_num_t)PIN_LEVER);   // the external 30k divider sets the idle level
#endif
  esp_deep_sleep_start();
}

// Bluetooth start: about 1.5 s. The normal build runs it as a task on core 0, so the lever works meanwhile.
static void btStart(void *) {
  a2dp_sink.start(BT_NAME);
  g_btStarted = true;
#if !BENCH_REMOTE
  vTaskDelete(NULL);
#endif
}

// ============================================================================
// setup / loop
// ============================================================================
void setup() {
  // FIRST: drive pins LOW. If we woke from deep sleep with the pins held, release
  // the hold only after the output register is already 0.
  pinMode(PIN_DRIVE1, OUTPUT); digitalWrite(PIN_DRIVE1, LOW);
  pinMode(PIN_DRIVE2, OUTPUT); digitalWrite(PIN_DRIVE2, LOW);
  rtc_gpio_hold_dis((gpio_num_t)PIN_DRIVE1);
  rtc_gpio_hold_dis((gpio_num_t)PIN_DRIVE2);
  rtc_gpio_deinit((gpio_num_t)PIN_DRIVE1);
  rtc_gpio_deinit((gpio_num_t)PIN_DRIVE2);
  pinMode(PIN_DRIVE1, OUTPUT); digitalWrite(PIN_DRIVE1, LOW);
  pinMode(PIN_DRIVE2, OUTPUT); digitalWrite(PIN_DRIVE2, LOW);
  forceOutputsLow();
  set_arduino_panic_handler(onPanic, nullptr);

  Serial.setTxBufferSize(2048);            // without it a log line blocks the loop (measured: 11 ms per pass with 3 lines)
  Serial.begin(115200);
  if (USB_BLOCK) gpio_set_pull_mode((gpio_num_t)PIN_USB_SENSE, GPIO_PULLDOWN_ONLY);   // Serial.begin() leaves a pull-up here
#if !VBAT_PROTECT
  // Distinct boot pattern for the bench build: 6 fast flashes.
  pinMode(PIN_LED, OUTPUT);
  for (int i = 0; i < 6; i++) { digitalWrite(PIN_LED, HIGH); delay(70); digitalWrite(PIN_LED, LOW); delay(70); }
#endif
  LOG("VBAT_PROTECT=%d, press limit %d ms (music %d ms), loaded stop %d mV, sleep %d s after the last press", VBAT_PROTECT, CAP_PLAIN_MS, CAP_MUSIC_MS, VBAT_LOAD_STOP_MV, PRESS_SLEEP_MS / 1000);
#if BENCH_DRY
  LOG("*** DRY RUN: outputs never switch on ***");
#endif
#if BENCH_REMOTE
  pinMode(PIN_LED, OUTPUT);
  for (int i = 0; i < 3; i++) { digitalWrite(PIN_LED, HIGH); delay(300); digitalWrite(PIN_LED, LOW); delay(300); }   // bench boot pattern: 3 slow flashes
  LOG("*** BENCH REMOTE BUILD: fires from Bluetooth control frames, never from the lever. Burst max %d ms, rest >= %d ms, total %d ms ***",
      BENCH_BURST_MAX_MS, BENCH_REST_MIN_MS, BENCH_TOTAL_MS);
#endif
  LOG("boot: Arc Lighter firmware, core %d.%d.%d, wake cause %d",
      ESP_ARDUINO_VERSION_MAJOR, ESP_ARDUINO_VERSION_MINOR, ESP_ARDUINO_VERSION_PATCH,
      (int)esp_sleep_get_wakeup_cause());

  pinMode(PIN_LED, OUTPUT); digitalWrite(PIN_LED, LOW);
#ifdef NEOPIXEL_I2C_POWER
  pinMode(NEOPIXEL_I2C_POWER, OUTPUT); digitalWrite(NEOPIXEL_I2C_POWER, LOW);   // the board start-up code switches the NeoPixel and I2C supply on; not used here
#endif
  rtc_gpio_deinit((gpio_num_t)PIN_LEVER);
#if LEVER_ACTIVE_LOW
  pinMode(PIN_LEVER, INPUT_PULLUP);
#else
  pinMode(PIN_LEVER, INPUT);
#endif
  analogSetPinAttenuation(PIN_VBAT, ADC_11db);
  if (g_sleptHeld) {                       // woke because a held lever was released: no Bluetooth, sleep until the next press
    g_sleptHeld = false;
    delay(50);
    if (esp_sleep_get_wakeup_cause() == ESP_SLEEP_WAKEUP_EXT0 && !leverRaw()) enterDeepSleep("held lever released", true);
  } else if (WAKE_PRESS_FIRES && esp_sleep_get_wakeup_cause() == ESP_SLEEP_WAKEUP_EXT0) {
    g_armed = true;                        // the wake press may fire
  }

  // LEDC carrier and the tick timer. Real carrier may differ slightly from the
  // request (divider steps), so the ISR period is derived from the real value.
  setupLedc();
  float realHz = (float)ledc_get_freq(LEDC_MODE, LEDC_TIMER_N);
  if (realHz < 5000.0f) realHz = CARRIER_HZ;
  const float realPeriodUs = 1.0e6f / realHz;
  // Re-check the dead time with the real frequency.
  int32_t maxCnt = MAX_CNT_CT;
  const int32_t deadCnt = (int32_t)(DEAD_TIME_US / realPeriodUs * PERIOD_CNT) + 2;
  if (HALF_CNT - maxCnt < deadCnt) maxCnt = HALF_CNT - deadCnt;
  g_maxCnt  = maxCnt;
  g_minCnt  = (int32_t)(MIN_DUTY_PCT  * PERIOD_CNT / 100.0f);
  g_baseCnt = (int32_t)(BASE_DUTY_PCT * PERIOD_CNT / 100.0f);
  g_testCnt = (int32_t)(TEST_DUTY_PCT * PERIOD_CNT / 100.0f);
  if (g_minCnt  > maxCnt) g_minCnt  = maxCnt;
  if (g_baseCnt > maxCnt) g_baseCnt = maxCnt;
  if (g_testCnt > maxCnt) g_testCnt = maxCnt;
  g_gainQ4 = (int32_t)(DEPTH_PCT * PERIOD_CNT / 100.0f * 16.0f);
  if (g_gainQ4 > 32768) g_gainQ4 = 32768;

  const uint32_t timerHz = 10000000;                       // 10 MHz tick
  const uint32_t alarm = (uint32_t)(timerHz / realHz + 0.5f);
  g_tickHz = (uint32_t)(timerHz / (float)alarm + 0.5f);
  g_relTicksNeeded = (uint32_t)((uint64_t)LEVER_RELEASE_MS * g_tickHz / 1000);
  if (g_relTicksNeeded < 2) g_relTicksNeeded = 2;
  g_sampleGapCyc = (uint32_t)((uint64_t)getCpuFrequencyMhz() * LEVER_SAMPLE_GAP_NS / 1000);
  if (g_sampleGapCyc < 1) g_sampleGapCyc = 1;
  const uint32_t rampTicks = (uint32_t)((uint64_t)SOFT_START_MS * g_tickHz / 1000);
  g_rampStepQ16 = rampTicks ? (65536 / rampTicks) + 1 : 65536;
  setAudioStep(DEFAULT_SAMPLE_RATE);

  LOG("carrier %.1f Hz (requested %.1f), tick %lu Hz, period %.2f us", realHz, CARRIER_HZ,
      (unsigned long)g_tickHz, realPeriodUs);
  LOG("duty counts of %d: max %ld (dead >= %.2f us), test %ld, base %ld, min %ld, gainQ4 %ld",
      PERIOD_CNT, (long)g_maxCnt, (HALF_CNT - g_maxCnt) * realPeriodUs / PERIOD_CNT,
      (long)g_testCnt, (long)g_baseCnt, (long)g_minCnt, (long)g_gainQ4);

  g_timer = timerBegin(timerHz);
  timerAttachInterrupt(g_timer, &isrTick);
  timerAlarm(g_timer, alarm, true, 0);

  // Battery first, before anything draws current.
  g_lastVbatMs = millis();
  evalBattery(readVbatMv(), true);

  // Bluetooth A2DP sink, stream reader only (no I2S output).
  g_dsp.init(DEFAULT_SAMPLE_RATE);
  g_snd.init(DEFAULT_SAMPLE_RATE);
  a2dp_sink.set_volume_control(&g_volCtl);
  a2dp_sink.set_volume(127);               // the library reports 0 to a new phone, but AudioDsp starts at full level: report the real level
  a2dp_sink.set_stream_reader(audioCb, false);
  a2dp_sink.set_sample_rate_callback(onSampleRate);
  a2dp_sink.set_on_connection_state_changed(onConnState);
  a2dp_sink.set_on_audio_state_changed(onAudioState);
  a2dp_sink.set_avrc_rn_volumechange(onVolume);
  a2dp_sink.set_auto_reconnect(true);
#if BENCH_REMOTE
  btStart(nullptr);
#else
  xTaskCreatePinnedToCore(btStart, "btStart", 8192, nullptr, 1, nullptr, 0);
#endif

  // Watchdog on the loop task. A hang of the main loop ends in a panic, and the panic hook drives the pins LOW.
  // (The panic restart itself does not reset the LEDC or the pin routing.)
  esp_task_wdt_config_t wcfg = {};
  wcfg.timeout_ms = WDT_TIMEOUT_MS;
  wcfg.idle_core_mask = (1 << 0);
  wcfg.trigger_panic = true;
  esp_err_t w1 = esp_task_wdt_reconfigure(&wcfg);
  esp_err_t w2 = esp_task_wdt_add(NULL);
  LOG("watchdog %d ms: reconfigure %d, add %d", WDT_TIMEOUT_MS, (int)w1, (int)w2);

  g_stateSince = millis();
  LOG("ready");
}

#if BENCH_REMOTE
// ============================================================================
// Bench main loop: the lever never fires. Frames from the right channel decide.
// ============================================================================
static BenchPolicy g_pol;                 // main loop only
static uint8_t g_benchWhy = BW_NONE;      // reason of a stop that the main loop ordered

static void benchStop(uint8_t why) {
  stopOutputs();
  g_stopReason = 7;
  g_benchWhy = why;
}

struct BenchHw {
  bool firing() { return g_firing; }
  bool start(const BenchFrame &f, uint32_t allowedMs, uint32_t now) {
    LOG("REMOTE START: seq %u carrier %u base %u depth %u min %u (0.01%%) limit %u ms, %s, algo %u, A %u B %u; allowed %lu ms, total used %lu of %d ms",
        f.seq, f.carrier, f.base, f.depth, f.minD, f.limitMs, f.raw() ? "RAW" : "processed", f.algo, f.pa, f.pb,
        (unsigned long)allowedMs, (unsigned long)g_pol.totalMs, BENCH_TOTAL_MS);
#if BENCH_DRY
    LOG("*** DRY RUN: outputs never switch on ***");
#endif
    if (g_state == ST_FIRING) { LOG("benchStart not called: state is FIRING"); return false; }
    if (!benchStart(f, allowedMs, now)) return false;
    g_state = ST_FIRING; g_stateSince = now;
    return true;
  }
  void stop(uint8_t why) { benchStop(why); }
  void refreshFrameDeadman() { g_frameDeadTicks = g_frameReload; }
  void startRefused() { LOG("REMOTE START REFUSED (battery low, boot lockout or hardware)"); blinkLed(600); }
};
static BenchHw g_hw;
#if BENCH_DRY
static void logRing() {
  const RingStat r = g_ringStat;
  LOG("BENCH: ring in this burst: underruns %lu, refills %lu, %lu ms without audio, fill lowest %lu highest %lu of %d (start reserve %d)",
      (unsigned long)r.under, (unsigned long)r.refill, (unsigned long)((uint64_t)r.silent * 1000 / g_tickHz / (g_halfSample ? 2 : 1)),
      (unsigned long)(r.hi ? r.lo : 0), (unsigned long)r.hi, RING_SIZE, AUDIO_PREBUFFER);
}
#endif
static uint8_t g_lastFlags, g_lastSeq;
static uint32_t g_lastFrameLogMs;

static void loopBench() {
  esp_task_wdt_reset();
  const uint32_t now = millis();

  // ---- lever: any press locks the remote until restart ----
  static uint32_t pressedSince = 0;
  const bool raw = leverRaw();
  if (raw) { if (pressedSince == 0) pressedSince = now; } else pressedSince = 0;
  if (raw && !g_pol.locked && now - pressedSince >= LEVER_DEBOUNCE_MS) {
    benchOnLever(g_pol, g_hw, now);
    LOG("REMOTE LOCKED: lever pressed. Restart the board to unlock.");
  }

  // ---- bluetooth events ----
  static bool lastConn = false, lastPlay = false, warnedRate = false;
  const bool conn = g_btConnected, play = g_btPlaying;
  if (conn != lastConn) { lastConn = conn; LOG("bluetooth %s", conn ? "connected" : "disconnected"); }
  if (play != lastPlay) { lastPlay = play; LOG("audio %s (rate %lu, volume %d)", play ? "started" : "stopped", (unsigned long)g_sampleRate, g_btVolume); }
  if (g_sampleRate != 44100 && !warnedRate) { warnedRate = true; LOG("NOTE: sample rate %lu Hz: the frame decoder follows it (bit = %.2f samples)", (unsigned long)g_sampleRate, g_sampleRate / 1225.0); }
  if (g_sampleRate == 44100) warnedRate = false;
  g_music = conn ? 1 : 0;

  // ---- frames from the right channel ----
  while (g_qTail != __atomic_load_n(&g_qHead, __ATOMIC_ACQUIRE)) {
    const BenchFrame f = g_frameQ[g_qTail & 7];
    __atomic_store_n(&g_qTail, g_qTail + 1, __ATOMIC_RELEASE);
    g_lastFlags = f.flags; g_lastSeq = f.seq; g_lastFrameLogMs = now;
    // After a wake from deep sleep a FIRE stream may still run on the Mac. It must not start a burst: ignore FIRE until
    // one frame with FIRE = 0 has come. The Mac tool sends 2 s of them before every burst.
    static bool wokeUp = esp_sleep_get_wakeup_cause() != 0;
    if (wokeUp && (f.version != 1 || f.fire())) continue;
    if (wokeUp) { wokeUp = false; LOG("first FIRE = 0 frame after the wake: remote open"); }
    benchOnFrame(g_pol, g_hw, now, f);
  }

  // ---- once per second while audio arrives: what the board sees (both bench builds) ----
  static uint32_t lastDiagMs = 0;
  if (now - lastDiagMs >= 1000) {
    lastDiagMs = now;
    if (ageMs(now, g_lastCbMs) < 1000) {
      const int32_t pl = g_dbgPeakL, pr = g_dbgPeakR; g_dbgPeakL = 0; g_dbgPeakR = 0;
      const uint32_t cb = g_dbgCb, sm = g_dbgSamples; g_dbgCb = 0; g_dbgSamples = 0;
      LOG("BENCH: rate %lu Hz, %lu callbacks %lu samples/s, peak L %ld R %ld, frames good %lu bad %lu, last flags 0x%02X seq %u (%lu ms ago), %s, cnt %u, start: %s%s",
          (unsigned long)g_sampleRate, (unsigned long)cb, (unsigned long)sm, (long)pl, (long)pr,
          (unsigned long)g_dec.framesOk, (unsigned long)g_dec.framesBad, g_lastFlags, g_lastSeq,
          (unsigned long)(g_lastFrameLogMs ? now - g_lastFrameLogMs : 0), g_pol.firing ? "FIRING" : "not firing", g_pol.cnt,
          benchBlockText(g_pol.block), g_lowRefuse ? ", BATTERY REFUSE" : "");
#if BENCH_DRY
      if (g_firing) logRing();
      if (g_firing && g_phN) {
        auto &ca = LEDC.channel_group[0].channel[CH_A]; auto &cb = LEDC.channel_group[0].channel[CH_B];
        const uint32_t period = g_halfCntRt * 2;
        LOG("BENCH: LEDC cfg %d: A num %u cycle %u scale %u inc %u | B num %u cycle %u scale %u inc %u | ticks %lu | A wr %lu skip %lu chg %lu busyTicks[0,1,2,3+] %lu/%lu/%lu/%lu | B wr %lu skip %lu chg %lu busy %lu/%lu/%lu/%lu | A writes with a new value %lu, of which live duty changed within 4 us (immediate) %lu | write phase cnt avg %lu min %lu max %lu of %lu",
            (int)g_cfgApplied, (unsigned)ca.conf1.duty_num, (unsigned)ca.conf1.duty_cycle, (unsigned)ca.conf1.duty_scale, (unsigned)ca.conf1.duty_inc,
            (unsigned)cb.conf1.duty_num, (unsigned)cb.conf1.duty_cycle, (unsigned)cb.conf1.duty_scale, (unsigned)cb.conf1.duty_inc, (unsigned long)g_phN,
            (unsigned long)g_ldbg[0].wr, (unsigned long)g_ldbg[0].skip, (unsigned long)g_ldbg[0].chg, (unsigned long)g_ldbg[0].hist[0], (unsigned long)g_ldbg[0].hist[1], (unsigned long)g_ldbg[0].hist[2], (unsigned long)g_ldbg[0].hist[3],
            (unsigned long)g_ldbg[1].wr, (unsigned long)g_ldbg[1].skip, (unsigned long)g_ldbg[1].chg, (unsigned long)g_ldbg[1].hist[0], (unsigned long)g_ldbg[1].hist[1], (unsigned long)g_ldbg[1].hist[2], (unsigned long)g_ldbg[1].hist[3],
            (unsigned long)g_ldbg[0].diff, (unsigned long)g_ldbg[0].fast, (unsigned long)(g_phSum / g_phN), (unsigned long)g_phMin, (unsigned long)g_phMax, (unsigned long)period);
      }
      for (int i = 0; i < 2; i++) { const uint32_t pr = g_ldbg[i].prevRd; g_ldbg[i] = LedcDbg(); g_ldbg[i].prevRd = pr; }
      g_phN = 0; g_phSum = 0; g_phMin = 0xFFFFFFFF; g_phMax = 0;
#endif
    }
  }
#if BENCH_DRY && BENCH_LEDC_SWEEP
  if (g_firing) g_cfgPending = (int32_t)(((now - g_burstStartMs) / 1500) % N_LEDC_CFGS);
#endif

  // ---- timeouts and limits ----
  // Read the BT task's stamp FIRST, then the clock: the stamp can never be newer than the time.
  // (A start takes about 12 ms, and the BT task runs on the other core meanwhile.)
  const uint32_t cbStamp = g_lastCbMs;
  const uint32_t nowT = millis();
  benchOnTick(g_pol, g_hw, nowT, ageMs(nowT, cbStamp), conn, g_burstStartMs);
  if (g_state == ST_FIRING && g_firing) {
    // ---- loaded battery, one ADC read per pass (see loop()) ----
    static uint32_t loadNextMs = 0, loadSum = 0;
    static int loadN = 0;
    if (g_firing && (int32_t)(now - loadNextMs) >= 0) {
      loadSum += analogReadMilliVolts(PIN_VBAT);
      if (++loadN >= 8) {
        const int mv = (int)(loadSum / 8) * 2;
        loadSum = 0; loadN = 0;
        loadNextMs = now + VBAT_LOAD_POLL_MS;
        if (g_load.update(now, mv) && VBAT_PROTECT) { LOG("BATTERY STOP: loaded VBAT %d mV below %d mV for %d ms", mv, VBAT_LOAD_STOP_MV, VBAT_LOAD_STOP_MS); benchStop(BW_BATTERY); blinkLed(600); }
      }
    }
  }

  // ---- a burst that has ended (any reason) ----
  if (g_state == ST_FIRING && !g_firing) {
    const uint32_t burstMs = now - g_burstStartMs;
    uint8_t why = g_benchWhy;
    switch (g_stopReason) {
      case 1: why = BW_LEVER; { BenchAct a = BA_NONE; g_pol.lever(now, a); LOG("REMOTE LOCKED: lever pressed. Restart the board to unlock."); } break;
      case 2: why = BW_LIMIT; break;
      case 5: why = BW_ISR_AUDIO; break;
      case 6: why = BW_ISR_FRAME; break;
      default: break;
    }
    g_benchWhy = BW_NONE;
    g_lastFireEndMs = now;
    g_pol.burstEnded(now, burstMs);
    char lowBuf[24];
    if (g_load.minMv >= 0) snprintf(lowBuf, sizeof lowBuf, "%d mV", g_load.minMv); else snprintf(lowBuf, sizeof lowBuf, "no reading");
    LOG("REMOTE STOP: %s after %lu ms; total %lu of %d ms; rest %lu ms; lowest loaded VBAT %s; lever glitches %lu; ISR %lu Hz avg %lu max %lu cycles",
        benchWhyText(why), (unsigned long)burstMs, (unsigned long)g_pol.totalMs, BENCH_TOTAL_MS,
        (unsigned long)(g_pol.restUntilMs - now), lowBuf, (unsigned long)g_glitch, (unsigned long)g_tickHz,
        (unsigned long)(g_isrCount ? g_isrSumCyc / g_isrCount : 0), (unsigned long)g_isrMaxCyc);
#if BENCH_DRY
    logRing();
#endif
    if (g_pol.locked && why != BW_LEVER) LOG("REMOTE LOCKED: total arc time %d ms used. Restart the board to unlock.", BENCH_TOTAL_MS);
    setState(ST_IDLE, "remote burst over");
  }

  // ---- battery at rest ----
  const bool quiet = (g_state != ST_FIRING) && (now - g_lastFireEndMs >= VBAT_SETTLE_MS);
  if (quiet && now - g_lastVbatMs >= VBAT_POLL_MS) {
    g_lastVbatMs = now;
    const int mv = readVbatMv();
    static uint32_t lastReport = 0;
    const bool verbose = (now - lastReport >= 30000) || mv < VBAT_REFUSE_MV;
    if (verbose) lastReport = now;
    evalBattery(mv, verbose);
  }

  // ---- LED: locked = fast blink, firing = solid, ready = two short flashes every 1.6 s, no phone = one flash ----
  bool led;
  if (now < g_ledBlinkUntil) led = ((now / 100) & 1);
  else if (g_pol.locked) led = ((now / 100) & 1);
  else if (g_state == ST_FIRING) led = true;
  else {
    const uint32_t ph = now % 1600;
    led = conn ? (ph < 80 || (ph >= 240 && ph < 320)) : (ph < 80);
  }
  digitalWrite(PIN_LED, led ? HIGH : LOW);

  // ---- sleep: low battery, or no burst for a long time. A connection does not prevent it. A lever tap wakes the board. ----
  const bool noBurstLong = ageMs(now, g_lastFireEndMs) >= BENCH_NO_BURST_SLEEP_MS;   // g_lastFireEndMs is 0 until the first burst: counts from the start
  if ((g_sleepRequested || noBurstLong) && g_state != ST_FIRING) {
    for (int i = 0; i < 3; i++) { digitalWrite(PIN_LED, HIGH); delay(150); digitalWrite(PIN_LED, LOW); delay(150); esp_task_wdt_reset(); }
    enterDeepSleep(g_sleepRequested ? g_sleepReason : "no remote burst");
  }

  delay(2);
}
void loop() { loopBench(); }
#else
void loop() {
  esp_task_wdt_reset();
  const uint32_t now = millis();
  static const uint32_t loopStartMs = now;

  // ---- lever, debounced ----
  static bool leverStable = false, leverLast = false;
  static uint32_t leverChangedMs = 0;
  const bool raw = g_firing ? leverVote() : leverRaw();
  if (raw != leverLast) { leverLast = raw; leverChangedMs = now; }
  if (raw != leverStable && now - leverChangedMs >= (raw ? LEVER_PRESS_MS : LEVER_DEBOUNCE_MS)) {
    leverStable = raw;
    LOG("lever %s", leverStable ? "pressed" : "released");
  }

  // ---- USB plugged in: no arcs, and stop a running burst ----
  usbPoll(now);
  if (g_usb && g_state == ST_FIRING && g_firing) {
    stopOutputs();
    g_stopReason = 7;
    LOG("USB STOP: USB power present");
  }

  // ---- bluetooth events ----
  static bool lastConn = false, lastPlay = false;
  const bool conn = g_btConnected, play = g_btPlaying;
  if (conn != lastConn) { lastConn = conn; LOG("bluetooth %s", conn ? "connected" : "disconnected"); }
  if (play != lastPlay) { lastPlay = play; LOG("audio %s (rate %lu, volume %d)", play ? "started" : "stopped", (unsigned long)g_sampleRate, g_btVolume); }
  static bool btReady = false;
  if (!btReady) {
    if (g_btStarted) { btReady = true; LOG("bluetooth started, name \"%s\"", BT_NAME); }
    else if (now - loopStartMs >= BT_START_MAX_MS && g_state != ST_FIRING) abort();   // the panic hook drives the pins LOW, then the chip restarts
  }
  static uint32_t callNextMs = RECONNECT_EVERY_MS;
  static int callsLeft = RECONNECT_TRIES;
  if (conn) callsLeft = 0;                   // connected once: if the user disconnects later, do not call back
  else if (btReady && callsLeft > 0 && (int32_t)(now - callNextMs) >= 0 && g_state != ST_FIRING) {
    callsLeft--; callNextMs = now + RECONNECT_EVERY_MS;
    const bool sent = a2dp_sink.reconnect();
    if (!sent) callsLeft = 0;                // no phone known yet
    LOG("calling the last phone: %s", sent ? "sent" : "none known");
  }
  g_music = conn ? 1 : 0;

  // ---- arming: after boot the lever must read released for ARM_RELEASE_MS ----
  static uint32_t releasedSince = 0, lastArmWarn = 0;
  if (!g_armed) {
    if (!raw) {
      if (releasedSince == 0) releasedSince = now;
      if (now - releasedSince >= ARM_RELEASE_MS) { g_armed = true; LOG("armed: lever read released"); }
    } else {
      releasedSince = 0;
      if (now - loopStartMs >= 3000) {
        blinkLed(300);
        if (now - lastArmWarn >= 5000) { lastArmWarn = now; LOG("NOT ARMED: the lever has not read released since boot. Check wire 3 and polarity."); }
      }
    }
  }

  // ---- backup for the ISR cap: the ISR can stall during flash writes ----
  if (g_state == ST_FIRING && g_firing && now - g_burstStartMs > g_burstAllowedMs + 200) {
    stopOutputs();
    g_stopReason = 2;
    LOG("BACKUP CAP: ISR did not stop the burst; stopped from the main loop");
  }
  // ---- long press: end it when the music stops; loaded battery check ----
  static uint32_t loadNextMs = 0, loadSum = 0;
  static int loadN = 0;
  if (g_state == ST_FIRING && g_firing) {
    if (musicEnded(g_pressCapMs, g_pressUsedMs + (now - g_burstStartMs), conn, g_lastAudioMs, now)) {
      stopOutputs();
      g_stopReason = 3;
      g_pressCapMs = CAP_PLAIN_MS;             // the press is over its short limit: wait for release
      LOG("music stopped during a long press: burst ended");
    } else if ((int32_t)(now - loadNextMs) >= 0) {
      // One ADC read per loop pass (a few tens of us each), so no long stretch
      // of ADC work can sit in front of the lever or the ISR.
      loadSum += analogReadMilliVolts(PIN_VBAT);
      if (++loadN >= 8) {
        const int mv = (int)(loadSum / 8) * 2;
        loadSum = 0; loadN = 0;
        loadNextMs = now + VBAT_LOAD_POLL_MS;
        if (g_load.update(now, mv) && VBAT_PROTECT) {
          stopOutputs();
          g_stopReason = 4;
          LOG("BATTERY STOP: loaded VBAT %d mV below %d mV for %d ms", mv, VBAT_LOAD_STOP_MV, VBAT_LOAD_STOP_MS);
          blinkLed(600);
        }
      }
    }
  } else {
    loadSum = 0; loadN = 0;
    loadNextMs = now + VBAT_LOAD_FIRST_MS;
  }
  // Debounced release while the ISR still thinks it is firing (should not happen): stop anyway.
  if (g_state == ST_FIRING && g_firing && !leverStable && !raw) {
    stopOutputs();
    g_stopReason = 1;
  }

  // ---- a burst that has ended ----
  if (g_state == ST_FIRING && !g_firing) {
    g_lastFireEndMs = now;
    g_pressUsedMs += now - g_burstStartMs;
    LOG("lever glitches: %lu", (unsigned long)g_glitch);
    char lowBuf[24];
    if (g_load.minMv >= 0) snprintf(lowBuf, sizeof lowBuf, "%d mV", g_load.minMv); else snprintf(lowBuf, sizeof lowBuf, "no reading");
    LOG("burst ended after %lu ms (press total %lu of %lu ms, lowest loaded VBAT %s)", (unsigned long)(now - g_burstStartMs),
        (unsigned long)g_pressUsedMs, (unsigned long)g_pressCapMs, lowBuf);
    if (g_stopReason == 2 || g_stopReason == 3 || g_stopReason == 4 || g_stopReason == 7 || g_pressUsedMs >= g_pressCapMs) {
      LOG("press limit %lu ms reached or press stopped (reason %d); release the lever", (unsigned long)g_pressCapMs, (int)g_stopReason);
      blinkLed(400);
      setState(ST_CAPPED, "cap");
    } else {
      setState(ST_IDLE, raw ? "lever contact gap, same press continues" : "released");
    }
  }

  // ---- battery, at rest only ----
  const bool quiet = btReady && (g_state != ST_FIRING) && (now - g_lastFireEndMs >= VBAT_SETTLE_MS);   // the Bluetooth start draws current peaks
  if (quiet && now - g_lastVbatMs >= VBAT_POLL_MS) {
    g_lastVbatMs = now;
    const int mv = readVbatMv();
    static uint32_t lastReport = 0;
    const bool verbose = (now - lastReport >= 30000) || mv < VBAT_REFUSE_MV;
    if (verbose) lastReport = now;
    evalBattery(mv, verbose);
  }

#if !VBAT_PROTECT
  static uint32_t lastBanner = 0;
  if (now - lastBanner >= 5000) { lastBanner = now; LOG("*** BENCH BUILD: NO BATTERY PROTECTION (VBAT_PROTECT=0, burst cap %d ms) ***", CAP_PLAIN_MS); }
#endif

  // ---- state machine ----
  static bool refused = false;                 // this press was refused: it stays refused, only a NEW press can fire
  if (!raw && !leverStable) refused = false;   // (else pulling the USB cable with the lever held would start the arcs)
  switch (g_state) {
    case ST_IDLE:
      if (!leverStable && !raw) {
        g_pressUsedMs = 0;                     // the press is over: the next one has its full time
      } else if (g_armed && raw && leverStable && now - leverChangedMs >= LEVER_PRESS_MS && leverVote(64, 13)) {
        if (g_lowRefuse || g_usb || refused) {
          refused = true;
          blinkLed(150);                       // keep blinking while the lever is held
        } else if (g_pressUsedMs > 0 && g_pressUsedMs >= g_pressCapMs) {
          setState(ST_CAPPED, "press budget used");
        } else {
          if (g_pressUsedMs == 0) g_pressCapMs = pressCapMs(g_btConnected, g_btPlaying, g_lastAudioMs, now);   // new press: choose the limit
          g_burstAllowedMs = g_pressCapMs - g_pressUsedMs;
          g_load.newBurst(now - g_lastFireEndMs >= VBAT_SETTLE_MS);
          g_capTicks = (uint32_t)((uint64_t)g_burstAllowedMs * g_tickHz / 1000);
          g_burstStartMs = now;
          if (startOutputs()) {
            setState(ST_FIRING, g_music ? "music" : "test carrier");
          } else {
            LOG("start refused: duty park failed");
            blinkLed(600);
            setState(ST_CAPPED, "start failed");
          }
        }
      }
      break;
    case ST_CAPPED:
      if (!leverStable && !raw) { g_pressUsedMs = 0; setState(ST_IDLE, "released"); }
      break;
    case ST_FIRING:
      break;
  }

  // ---- LED ----
  // Fast blinking = a refusal or a limit. Else a short flash every 2 s: one = awake, no phone; two = phone connected.
  const uint32_t ph = now % 2000;
  const bool alive = ph < 30 || (conn && ph >= 250 && ph < 280);
  digitalWrite(PIN_LED, (now < g_ledBlinkUntil) ? (((now / 100) & 1) ? HIGH : LOW) : (alive ? HIGH : LOW));

  // ---- sleep ----
  static uint32_t lastPressMs = now;         // end of the last press, or the start
  if (raw || leverStable || g_state == ST_FIRING) lastPressMs = now;
  const bool pressLong = (now - lastPressMs) >= PRESS_SLEEP_MS;
  static uint32_t notHeldMs = now;           // last time the lever was up or the arcs were on
  if (!raw || g_state == ST_FIRING) notHeldMs = now;
  const bool heldLong = (now - notHeldMs) >= HELD_SLEEP_MS;
  if ((g_sleepRequested || heldLong || pressLong) && g_state != ST_FIRING) {
    if (g_sleepRequested) {                    // show the cut-off with 3 flashes
      for (int i = 0; i < 3; i++) { digitalWrite(PIN_LED, HIGH); delay(150); digitalWrite(PIN_LED, LOW); delay(150); esp_task_wdt_reset(); }
    }
    if (g_sleepRequested || heldLong) enterDeepSleep(g_sleepRequested ? g_sleepReason : "lever held");
    else enterDeepSleep("no press", true);
  }

  delay(2);
}
#endif   // !BENCH_REMOTE
