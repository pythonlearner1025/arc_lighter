// Audio chain for music mode. Runs in the Bluetooth task, before the ring buffer.
// Pure C++, integer only, no Arduino calls, so it also builds on a desktop for tests.
// Needs the macros of the "Audio shaping" settings block in arc_lighter.ino.
//
//   mono sample -> high-pass (2nd order) -> automatic gain (gated) -> soft clip -> volume
//
// The volume is applied here and only here (the library volume stage is a no-op).
#pragma once
#include <stdint.h>
#include <math.h>

struct AudioDsp {
  static constexpr int UPDATE_EVERY = 32;                  // samples between gain updates
  static constexpr int32_t ONE_Q16 = 65536;

  // biquad (Q14) and its state
  int32_t b0 = 0, b1 = 0, b2 = 0, a1 = 0, a2 = 0;
  int32_t x1 = 0, x2 = 0, y1 = 0, y2 = 0;
  // envelope (Q8 sample units) and gain (Q16)
  int32_t envQ8 = 0;
  int32_t gainQ16 = ONE_Q16;
  uint32_t atkQ16 = 0, relQ16 = 0;
  int envRelShift = 12;
  int cnt = 0;
  uint32_t rate = 0;
  volatile int32_t volQ12 = 4096;                          // 4096 = full level (default: phone never sent a volume)

  void init(uint32_t fs) { reset(); setRate(fs); }

  void reset() {
    x1 = x2 = y1 = y2 = 0; envQ8 = 0; gainQ16 = ONE_Q16; cnt = 0;
  }

  // Recompute the filter and time constants. Call from the same task as process().
  void setRate(uint32_t fs) {
    if (fs < 8000) fs = 8000;
    rate = fs;
    const double K = tan(M_PI * (double)AUDIO_HP_HZ / (double)fs);
    const double r2 = 1.41421356237309505;
    const double n = 1.0 / (1.0 + r2 * K + K * K);
    b0 = (int32_t)lround(n * 16384.0);
    b1 = -2 * b0;
    b2 = b0;
    a1 = (int32_t)lround(2.0 * (K * K - 1.0) * n * 16384.0);
    a2 = (int32_t)lround((1.0 - r2 * K + K * K) * n * 16384.0);
    const double dt = (double)UPDATE_EVERY / (double)fs;
    atkQ16 = (uint32_t)lround((1.0 - exp(-dt / (AGC_ATTACK_MS * 1e-3))) * 65536.0);
    relQ16 = (uint32_t)lround((1.0 - exp(-dt / (AGC_RELEASE_MS * 1e-3))) * 65536.0);
    if (atkQ16 > 65536) atkQ16 = 65536;
    if (relQ16 < 1) relQ16 = 1;
    envRelShift = (int)lround(log2((double)fs * AGC_ENV_RELEASE_MS * 1e-3));
    if (envRelShift < 4) envRelShift = 4;
    if (envRelShift > 20) envRelShift = 20;
  }

  // v = 0..127 (AVRCP). 0 is silent, 127 is full level, half is about -6 dB at gamma 1.
  void setVolume(uint8_t v) {
    if (v > 127) v = 127;
    int32_t q = (v == 0) ? 0 : (int32_t)lround(4096.0 * pow((double)v / 127.0, (double)VOLUME_GAMMA));
    if (q > 4096) q = 4096;
    volQ12 = q;
  }

  // One mono sample in (int16 range), one out (int16 range).
  inline int16_t process(int32_t in) {
    if (in > 32767) in = 32767;
    if (in < -32768) in = -32768;
    // high-pass, direct form 1, Q14
    int64_t acc = (int64_t)b0 * in + (int64_t)b1 * x1 + (int64_t)b2 * x2
                - (int64_t)a1 * y1 - (int64_t)a2 * y2;
    int32_t y = (int32_t)((acc + 8192) >> 14);
    if (y > 32767) y = 32767;
    if (y < -32767) y = -32767;
    x2 = x1; x1 = in; y2 = y1; y1 = y;

    // envelope: fast attack, slow release (peak follower)
    const int32_t a8 = (y < 0 ? -y : y) << 8;
    if (a8 > envQ8) envQ8 += (a8 - envQ8) >> 2;
    else            envQ8 -= envQ8 >> envRelShift;

    // gain update
    if (++cnt >= UPDATE_EVERY) {
      cnt = 0;
      const int32_t env = envQ8 >> 8;
      int32_t want = ONE_Q16;                              // gate: no boost below the gate level
      if (env >= AGC_GATE_LEVEL) {
        const uint32_t w = (uint32_t)(((uint64_t)AGC_TARGET_Q15 << 16) / (uint32_t)env);
        want = (w > (uint32_t)AGC_MAX_GAIN_Q16) ? AGC_MAX_GAIN_Q16 : (int32_t)w;
        if (want < AGC_MIN_GAIN_Q16) want = AGC_MIN_GAIN_Q16;
      }
      const int64_t d = (int64_t)want - gainQ16;
      const uint32_t k = (want < gainQ16) ? atkQ16 : relQ16;   // falling gain = attack
      int32_t step = (int32_t)((d * (int64_t)k) >> 16);
      if (step == 0 && d != 0) step = (d > 0) ? 1 : -1;
      gainQ16 += step;
      if (gainQ16 > AGC_MAX_GAIN_Q16) gainQ16 = AGC_MAX_GAIN_Q16;
      if (gainQ16 < AGC_MIN_GAIN_Q16) gainQ16 = AGC_MIN_GAIN_Q16;
    }

    // apply gain (gain <= 15.9x, so the product fits in 32 bits)
    int32_t u = (int32_t)(((int64_t)y * (gainQ16 >> 4)) >> 12);
    // soft clip: linear up to the knee, then a rational curve that stays below full scale
    const uint32_t T = (uint32_t)AGC_KNEE_Q15, R = 32767u - T;
    const uint32_t au = (uint32_t)(u < 0 ? -u : u);
    uint32_t o = au;
    if (au > T) {
      uint32_t e = au - T;
      if (e > 4 * R) e = 4 * R;                            // R*e stays under 2^32: 32-bit divide
      o = T + (R * e) / (R + e);
    }
    if (o > 32767u) o = 32767u;
    // volume, once
    const int32_t ov = (int32_t)(((int64_t)o * volQ12) >> 12);
    return (int16_t)(u < 0 ? -ov : ov);
  }
};
