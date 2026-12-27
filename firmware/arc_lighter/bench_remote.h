// Bench remote control over A2DP audio (BENCH_REMOTE=1 only). See tools/sound_bench/PROTOCOL.md.
// Pure C++, integer only, no Arduino calls: the same code runs in the firmware and in
// the desktop tests. Needs these macros from arc_lighter.ino:
//   BENCH_BURST_MAX_MS, BENCH_REST_MIN_MS, BENCH_TOTAL_MS, BENCH_FRAME_TIMEOUT_MS,
//   BENCH_AUDIO_TIMEOUT_MS, BENCH_START_FRAMES
//
// Parts:
//   BenchDecoder  right-channel samples (44.1 kHz) -> CRC-checked frames
//   BenchPolicy   frames + time + events -> start / stop decisions (main loop only)
#pragma once
#include <stdint.h>
#include <math.h>

// ---- frame --------------------------------------------------------------------
static constexpr int BR_SAMPLES_PER_BIT = 36;
static constexpr int BR_FRAME_BITS = 192;
static constexpr uint32_t BR_SYNC_WORD = 0xAAAAD391u;       // preamble AA AA, sync D3 91

enum : uint8_t { BR_FLAG_FIRE = 1, BR_FLAG_RAW = 2 };

struct BenchFrame {
  uint8_t  version = 0, seq = 0, flags = 0, algo = 0;
  uint16_t carrier = 0, base = 0, depth = 0, minD = 0, limitMs = 0, pa = 0, pb = 0;
  bool fire() const { return flags & BR_FLAG_FIRE; }
  bool raw() const { return flags & BR_FLAG_RAW; }
  // everything except the sequence number
  bool sameSettings(const BenchFrame &o) const {
    return version == o.version && flags == o.flags && algo == o.algo && carrier == o.carrier &&
           base == o.base && depth == o.depth && minD == o.minD && limitMs == o.limitMs &&
           pa == o.pa && pb == o.pb;
  }
};

static inline uint16_t brCrc16(const uint8_t *p, int n) {     // CRC-16/CCITT-FALSE
  uint16_t c = 0xFFFF;
  for (int i = 0; i < n; i++) {
    c ^= (uint16_t)p[i] << 8;
    for (int b = 0; b < 8; b++) c = (c & 0x8000) ? (uint16_t)((c << 1) ^ 0x1021) : (uint16_t)(c << 1);
  }
  return c;
}

// Value rules (PROTOCOL.md rule 6). Units: 0.01 % duty. A frame that fails this is rejected for START.
// Ranges that the protocol leaves open are fixed here: depth >= 0, min duty 100..base (1 % .. base),
// burst limit 50..15000 ms, algorithm 0 only (when RAW = 0), reserved flag bits 0, parameter B bits 1..15 = 0,
// parameter A 0..2000.
static inline bool benchFrameInRange(const BenchFrame &f) {
  if (f.version != 1) return false;
  if (f.flags & ~(BR_FLAG_FIRE | BR_FLAG_RAW)) return false;
  if (!f.raw() && f.algo != 0) return false;
  if (f.carrier < 15625 || f.carrier > 25000) return false;
  if (f.base < 1000 || f.base > 3200) return false;
  if ((uint32_t)f.base + f.depth > 4500) return false;
  if (f.minD < 100 || f.minD > f.base) return false;
  if (f.limitMs < 50 || f.limitMs > BENCH_BURST_MAX_MS) return false;
  if (f.pa > 2000) return false;
  if (f.pb & ~1u) return false;
  return true;
}

// Parameter A -> balance trim in Q15 (+-10 % = +-3277). 0 = none; 1..2000 -> -10 %..+10 %.
// A is multiplied by (1 + t), B by (1 - t).
static inline int32_t benchTrimQ15(uint16_t a) {
  if (a == 0) return 0;
  return ((2 * (int32_t)a - 2001) * 3277) / 1999;
}

// ---- decoder ------------------------------------------------------------------
// Bit 1 = one cycle of 1225 Hz, bit 0 = two cycles of 2450 Hz, 36 samples per bit.
// A sliding DFT with absolute phase (additions only, no drift) gives the energy at
// 1225 Hz and 2450 Hz for the last 36 samples. The larger one is the bit. The 32
// preamble+sync bits are searched at all 36 phases at once; the middle of the run of
// matching phases fixes the bit timing, then 160 bits are read and the CRC is checked.
class BenchDecoder {
 public:
  BenchDecoder() { setRate(44100); }
  // Sample rate of the incoming stream. The bit is 1/1225 s long: 36 samples at 44.1 kHz, 39.18 at 48 kHz.
  // The DFT window is the nearest whole number of samples; the bit timing keeps the fraction.
  // Resets all decoder state. Call from the same task as push().
  void setRate(uint32_t fs) {
    if (fs < 16000) fs = 16000;
    if (fs > 78000) fs = 78000;
    rate_ = fs;
    const double spb = (double)fs / 1225.0;
    N_ = (int)(spb + 0.5);
    if (N_ > kMaxN) N_ = kMaxN;
    stepQ16_ = (int32_t)(spb * 65536.0 + 0.5);
    for (int n = 0; n < N_; n++) {
      const double a1 = 6.283185307179586 * n / N_, a2 = 2.0 * a1;
      c1_[n] = (int16_t)lround(256.0 * cos(a1)); s1_[n] = (int16_t)lround(256.0 * sin(a1));
      c2_[n] = (int16_t)lround(256.0 * cos(a2)); s2_[n] = (int16_t)lround(256.0 * sin(a2));
    }
    st_ = SEARCH; phase_ = 0; re1_ = im1_ = re2_ = im2_ = 0;
    for (int i = 0; i < kMaxN; i++) { hist_[i] = 0; reg_[i] = 0; }
  }
  uint32_t rate() const { return rate_; }

  // One right-channel sample. Returns true when a frame with a good CRC and version 1 is ready in `out`.
  bool push(int16_t x, BenchFrame &out) {
    const int p = phase_;
    const int32_t d = (int32_t)x - hist_[p];
    hist_[p] = x;
    re1_ += d * c1_[p]; im1_ -= d * s1_[p];
    re2_ += d * c2_[p]; im2_ -= d * s2_[p];
    phase_ = (p + 1 == N_) ? 0 : p + 1;

    const int32_t m1 = mag(re1_, im1_), m2 = mag(re2_, im2_);
    const uint32_t bit = (m1 > m2 && m1 > kMinMag) ? 1u : 0u;
    reg_[p] = (reg_[p] << 1) | bit;          // window ends at this sample; bit decided for phase p

    bool done = false;
    switch (st_) {
      case SEARCH:
        if (match(reg_[p])) { st_ = ALIGN; runLen_ = 1; }
        break;
      case ALIGN: {
        // The run of matching phases continues while the next sample's register also matches.
        if (match(reg_[p]) && runLen_ < 20) { runLen_++; }
        else {
          // This sample is the first one past the run. The best bit timing is the middle of the run.
          // The first bit window ends one bit after the middle; this call counts as step 1.
          const int fromMiddle = runLen_ - (runLen_ - 1) / 2;       // samples from the middle to this sample
          countQ16_ = stepQ16_ - (fromMiddle - 1) * 65536;
          bitsLeft_ = 160; bitPos_ = 0; cur_ = 0;
          st_ = COLLECT;
          done = collectStep(bit, out);
        }
        break;
      }
      case COLLECT:
        done = collectStep(bit, out);
        break;
    }
    return done;
  }

  uint32_t framesOk = 0, framesBad = 0;      // counters for the log

 private:
  enum { SEARCH, ALIGN, COLLECT } st_ = SEARCH;
  static constexpr int kMaxN = 64;
  static constexpr int32_t kMinMag = 1500;   // below this the window holds no tone (a 0.25 tone gives about 150000)
  int16_t c1_[kMaxN], s1_[kMaxN], c2_[kMaxN], s2_[kMaxN];
  int16_t hist_[kMaxN] = {0};
  uint32_t reg_[kMaxN] = {0};
  uint32_t rate_ = 44100;
  int N_ = 36, phase_ = 0;
  int32_t stepQ16_ = 36 * 65536, countQ16_ = 0;
  int32_t re1_ = 0, im1_ = 0, re2_ = 0, im2_ = 0;
  int runLen_ = 0, bitsLeft_ = 0, bitPos_ = 0;
  uint8_t cur_ = 0;
  uint8_t bytes_[20] = {0};

  static inline int32_t mag(int32_t a, int32_t b) {          // max + min/2, close enough to compare two bins
    a = a < 0 ? -a : a; b = b < 0 ? -b : b;
    return a > b ? a + (b >> 1) : b + (a >> 1);
  }
  static inline bool match(uint32_t r) {                       // at most one bit differs from preamble + sync
    const uint32_t x = r ^ BR_SYNC_WORD;
    return (x & (x - 1)) == 0;
  }
  bool collectStep(uint32_t bit, BenchFrame &out) {
    countQ16_ -= 65536;
    if (countQ16_ > 0) return false;
    countQ16_ += stepQ16_;
    cur_ = (uint8_t)((cur_ << 1) | bit);
    if (++bitPos_ == 8) { bytes_[(160 - bitsLeft_) / 8] = cur_; bitPos_ = 0; cur_ = 0; }
    if (--bitsLeft_ > 0) return false;
    st_ = SEARCH;
    // bytes_[0..19] = frame offsets 4..23
    const uint16_t crc = brCrc16(bytes_, 18);
    const uint16_t got = (uint16_t)((bytes_[18] << 8) | bytes_[19]);
    if (crc != got) { framesBad++; return false; }
    out.version = bytes_[0]; out.seq = bytes_[1]; out.flags = bytes_[2]; out.algo = bytes_[3];
    out.carrier = (uint16_t)((bytes_[4] << 8) | bytes_[5]);
    out.base    = (uint16_t)((bytes_[6] << 8) | bytes_[7]);
    out.depth   = (uint16_t)((bytes_[8] << 8) | bytes_[9]);
    out.minD    = (uint16_t)((bytes_[10] << 8) | bytes_[11]);
    out.limitMs = (uint16_t)((bytes_[12] << 8) | bytes_[13]);
    out.pa      = (uint16_t)((bytes_[14] << 8) | bytes_[15]);
    out.pb      = (uint16_t)((bytes_[16] << 8) | bytes_[17]);
    if (out.version != 1) { framesBad++; return false; }
    framesOk++;
    return true;
  }
};

// ---- policy -------------------------------------------------------------------
enum BenchAct : uint8_t { BA_NONE, BA_START, BA_STOP };
enum BenchWhy : uint8_t {
  BW_NONE, BW_FIRE0, BW_FRAME_TIMEOUT, BW_NO_AUDIO, BW_BT_LOST, BW_LIMIT, BW_BATTERY, BW_LEVER,
  BW_TOTAL, BW_SETTINGS, BW_ISR_AUDIO, BW_ISR_FRAME, BW_MAIN_BACKUP, BW_START_FAILED
};
static inline const char *benchBlockText(uint8_t b) {
  static const char *t[] = {"counting", "locked (lever or total time)", "FIRE has not been 0 since the last burst", "resting after a burst", "frame values out of range", "total arc time used"};
  return b < sizeof(t) / sizeof(t[0]) ? t[b] : "?";
}
static inline const char *benchWhyText(uint8_t w) {
  static const char *t[] = {"none", "FIRE=0 frame", "no valid frame for the timeout", "no audio data", "Bluetooth lost",
                            "burst limit", "low battery", "lever pressed", "total arc time used",
                            "settings changed during the burst", "ISR: no audio data", "ISR: no valid frame",
                            "main-loop backup", "start failed"};
  return w < sizeof(t) / sizeof(t[0]) ? t[w] : "?";
}

// All calls come from the main loop. Times are millis().
struct BenchPolicy {
  bool locked = false;            // lever pressed or total used: no more fire until restart
  bool firing = false;
  bool fireWasZero = true;        // FIRE was 0 (or absent) since the last burst
  uint8_t cnt = 0;                // consecutive matching FIRE frames
  uint8_t lastSeq = 0;
  bool haveSeq = false;
  BenchFrame cur;                 // settings of the burst being counted or running
  uint32_t lastFrameMs = 0;       // last valid frame of any kind
  uint32_t lastFreshMs = 0;       // last fresh FIRE frame of the running burst
  uint32_t restUntilMs = 0;
  uint32_t totalMs = 0;           // arc time used
  uint32_t burstStartMs = 0;
  uint32_t burstAllowedMs = 0;    // limit for the running burst
  uint8_t why = BW_NONE;          // reason of the last stop
  uint8_t block = 0;              // why the last FIRE frame did not count toward a start (0 = it counted)

  static uint8_t seqStep(uint8_t from, uint8_t to) { return (uint8_t)(to - from); }

  // Arc time left for a new burst.
  uint32_t remainingMs() const { return totalMs >= BENCH_TOTAL_MS ? 0 : BENCH_TOTAL_MS - totalMs; }

  void lever(uint32_t now, BenchAct &act) {
    (void)now;
    locked = true; cnt = 0;
    if (firing) { act = BA_STOP; why = BW_LEVER; }
  }

  // A frame with a good CRC.
  BenchAct onFrame(uint32_t now, const BenchFrame &f) {
    lastFrameMs = now;
    if (f.version != 1) return BA_NONE;
    if (firing) {
      if (!f.fire()) { why = BW_FIRE0; fireWasZero = true; cnt = 0; haveSeq = true; lastSeq = f.seq; return BA_STOP; }
      if (!benchFrameInRange(f) || !f.sameSettings(cur)) { why = BW_SETTINGS; return BA_STOP; }
      const uint8_t d = seqStep(lastSeq, f.seq);
      if (d >= 1 && d <= 8) { lastSeq = f.seq; lastFreshMs = now; }   // stale or replayed frames do not refresh
      return BA_NONE;
    }
    // not firing
    if (!f.fire()) { fireWasZero = true; cnt = 0; haveSeq = true; lastSeq = f.seq; return BA_NONE; }
    const bool fresh = haveSeq && seqStep(lastSeq, f.seq) == 1;
    const bool sameAsCounting = cnt > 0 && f.sameSettings(cur);
    haveSeq = true; lastSeq = f.seq;
    block = locked ? 1 : !fireWasZero ? 2 : ((int32_t)(now - restUntilMs) < 0) ? 3 : !benchFrameInRange(f) ? 4 : remainingMs() < 50 ? 5 : 0;
    if (block) { cnt = 0; return BA_NONE; }
    if (cnt > 0 && fresh && sameAsCounting) cnt++; else { cnt = 1; cur = f; }
    if (cnt >= BENCH_START_FRAMES) {
      cnt = 0;
      firing = true; fireWasZero = false;
      burstStartMs = now; lastFreshMs = now;
      uint32_t lim = f.limitMs;
      if (lim > BENCH_BURST_MAX_MS) lim = BENCH_BURST_MAX_MS;
      if (lim > remainingMs()) lim = remainingMs();
      burstAllowedMs = lim;
      return BA_START;
    }
    return BA_NONE;
  }

  // Called every loop pass. audioAgeMs = time since the last audio data arrived.
  BenchAct tick(uint32_t now, uint32_t audioAgeMs, bool connected) {
    if (firing) {
      if (!connected) { why = BW_BT_LOST; return BA_STOP; }
      if (audioAgeMs >= BENCH_AUDIO_TIMEOUT_MS) { why = BW_NO_AUDIO; return BA_STOP; }
      if ((uint32_t)(now - lastFreshMs) >= BENCH_FRAME_TIMEOUT_MS) { why = BW_FRAME_TIMEOUT; return BA_STOP; }
      if ((uint32_t)(now - burstStartMs) >= burstAllowedMs) { why = BW_LIMIT; return BA_STOP; }
    } else {
      // Silence for the timeout counts as "FIRE absent": the next burst may start.
      if ((uint32_t)(now - lastFrameMs) >= BENCH_FRAME_TIMEOUT_MS) { fireWasZero = true; cnt = 0; }
    }
    return BA_NONE;
  }

  // The outputs are off now (any reason). burstMs = how long they were on.
  void burstEnded(uint32_t now, uint32_t burstMs) {
    firing = false; fireWasZero = false; cnt = 0;
    totalMs += burstMs;
    const uint32_t rest = burstMs > BENCH_REST_MIN_MS ? burstMs : BENCH_REST_MIN_MS;
    restUntilMs = now + rest;
    if (totalMs >= BENCH_TOTAL_MS) { locked = true; why = BW_TOTAL; }
  }
  // Start could not be completed (battery refuse, hardware): undo.
  void startFailed(uint32_t now) { firing = false; fireWasZero = false; restUntilMs = now + BENCH_REST_MIN_MS; why = BW_START_FAILED; }
};

// ---- glue shared by the firmware and the desktop tests --------------------------
// Hw must provide:  bool firing();  bool start(const BenchFrame&, uint32_t allowedMs, uint32_t now);
//                   void stop(uint8_t why);  void refreshFrameDeadman();  void startRefused();
template <class Hw>
static inline void benchOnFrame(BenchPolicy &pol, Hw &hw, uint32_t now, const BenchFrame &f) {
  const BenchAct a = pol.onFrame(now, f);
  if (pol.firing && pol.lastFreshMs == now) hw.refreshFrameDeadman();
  if (a == BA_START) {
    if (hw.firing() || !hw.start(f, pol.burstAllowedMs, now)) { hw.startRefused(); pol.startFailed(now); }
  } else if (a == BA_STOP && hw.firing()) {
    hw.stop(pol.why);
  }
}

// Every main-loop pass. burstStartMs = when the running burst started.
template <class Hw>
static inline void benchOnTick(BenchPolicy &pol, Hw &hw, uint32_t now, uint32_t audioAgeMs, bool connected, uint32_t burstStartMs) {
  if (hw.firing()) {
    if (pol.tick(now, audioAgeMs, connected) == BA_STOP) hw.stop(pol.why);
    // backup for the ISR cap
    if (hw.firing() && (uint32_t)(now - burstStartMs) > pol.burstAllowedMs + 200) hw.stop(BW_MAIN_BACKUP);
  } else {
    pol.tick(now, audioAgeMs, connected);
  }
}

// The lever was pressed (debounced or from the ISR): lock, and stop if firing.
template <class Hw>
static inline void benchOnLever(BenchPolicy &pol, Hw &hw, uint32_t now) {
  BenchAct a = BA_NONE;
  pol.lever(now, a);
  if (a == BA_STOP && hw.firing()) hw.stop(BW_LEVER);
}
