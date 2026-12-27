// Sound chain of the arcs. Runs in the Bluetooth task on every audio packet, also when nothing fires, so the ring always
// holds finished sound for the next press. Float, no Arduino calls: it also builds on a desktop.
// Reference: tools/sound_bench/algo/loud.py (render_stream). Measured on the arcs against the old chain: 3.3 dB louder, not less clean.
//
//   mono -> high-pass 180 Hz -> slow gain that sees the next 24 ms -> clip and filter -> volume -> ring
//
// Clip and filter: cut the peaks, keep only the part of the cut below 4 kHz, five times. The cut then makes less harsh sound.
// The lower limit is not the full depth: below 13.6 % width the arc gives nothing and would clip by itself.
// Needs the macros of the "Sound of the arcs" settings block in arc_lighter.ino.
#pragma once
#include <stdint.h>
#include <string.h>
#include <math.h>

struct ArcSound {
  static constexpr int N = 64;                 // samples per block
  static constexpr int HALF = 32;              // half the clip filter: 65 taps
  static constexpr int PASSES = 5;             // clip and filter
  static constexpr int LOOK = 8;               // gain: blocks before and after
  static constexpr int GAIN_DLY = 16 * N + N / 2;
  static constexpr int DELAY = N + GAIN_DLY + PASSES * HALF;   // input to output, samples: 1280 = 29.0 ms at 44.1 kHz

  uint32_t rate = 0;

  // Call init(), setRate(), flush() and push() from one task (init() before the task starts).
  void init(uint32_t fs) {
    memset(pk, 0, sizeof pk); memset(s1, 0, sizeof s1); memset(s2, 0, sizeof s2);
    for (float &m : mq) m = 1.0f;
    mPrev = recent = 0; gPrev = lift = 1.0f; volNow = 1.0f; pos = 0;
    target = powf(10.0f, SOUND_DRIVE_DB / 20.0f);
    setRate(fs);
    flush();
  }

  // No local arrays here: this can run on the small stack of the Bluetooth audio task.
  void setRate(uint32_t r) {
    rate = r;
    const double fs = r < 8000 ? 8000 : r;
    // Butterworth high-pass, 4th order: two sections with Q 0.5412 and 1.3066
    const double q[2] = {0.541196100146197, 1.306562964876377}, K = tan(M_PI * SOUND_HP_HZ / fs);
    for (int i = 0; i < 2; i++) {
      const double n = 1.0 / (1.0 + K / q[i] + K * K);
      hb[i] = (float)n; ha1[i] = (float)(2.0 * (K * K - 1.0) * n); ha2[i] = (float)((1.0 - K / q[i] + K * K) * n);
    }
    relGain = (float)exp(-N / (fs * SOUND_RELEASE_MS * 1e-3));
    relRecent = (float)exp(-N / (fs * SOUND_RECENT_MS * 1e-3));
    relPause = (float)exp(N / (fs * SOUND_PAUSE_MS * 1e-3));
    for (int i = 0; i <= 2 * LOOK; i++)        // Hann window, sum 1
      hann[i] = (float)((0.5 - 0.5 * cos(2.0 * M_PI * (i + 1) / (2 * LOOK + 2))) / (LOOK + 1));
    // Low-pass 4 kHz, Kaiser window with beta 6, times 1.5 (the step of the clip loop)
    double sum = 0;
    for (int i = 0; i <= 2 * HALF; i++) {
      const double t = i - HALF, c = 2.0 * 4000.0 / fs, z = t / HALF;
      const double h = (i == HALF ? c : sin(M_PI * c * t) / (M_PI * t)) * bessel0(6.0 * sqrt(1.0 - z * z));
      fir[i] = (float)h; sum += h;
    }
    const float k = (float)(1.5 / sum);
    for (int i = 0; i <= 2 * HALF; i++) fir[i] *= k;
  }

  // Forget the sound that is still inside (after a pause of the stream). The gain stays.
  void flush() {
    memset(in, 0, sizeof in); memset(out, 0, sizeof out); memset(dly, 0, sizeof dly); dpos = 0;
    memset(cx, 0, sizeof cx); memset(cc, 0, sizeof cc);
  }

  // One mono sample in (int16 range), one ring sample out. volQ12: 4096 = full level.
  inline int16_t push(int32_t x, int32_t volQ12) {
    in[pos] = (float)x;
    float y = out[pos] * 32768.0f;
    if (++pos == N) { pos = 0; block(volQ12); }
    if (y > 32767.0f) y = 32767.0f;
    if (!(y > -32767.0f)) y = -32767.0f;
    return (int16_t)((int32_t)(y + 32768.5f) - 32768);
  }

 private:
  float in[N], out[N];
  int   pos;
  float volNow, target;
  float hb[2], ha1[2], ha2[2], s1[2], s2[2];
  float relGain, relRecent, relPause, hann[2 * LOOK + 1], pk[2 * LOOK + 1], mq[2 * LOOK + 1];   // newest last
  float mPrev, recent, lift, gPrev;
  float dly[GAIN_DLY];
  int   dpos;
  float fir[2 * HALF + 1], work[N + 2 * HALF];
  float cx[PASSES][HALF];                      // per pass: the last 32 inputs
  float cc[PASSES][2 * HALF];                  // per pass: corrections already known for the 64 samples around the block edge

  static double bessel0(double x) { double s = 1, t = 1; for (int k = 1; k < 30; k++) { t *= (x / (2 * k)) * (x / (2 * k)); s += t; } return s; }

  void block(int32_t volQ12) {
    float *v = out;
    for (int i = 0; i < N; i++) v[i] = in[i] * (1.0f / 32768.0f);
    for (int k = 0; k < 2; k++) {              // transposed direct form 2, b = n * (1, -2, 1)
      const float b = hb[k], a1 = ha1[k], a2 = ha2[k];
      float p = s1[k], q = s2[k];
      for (int i = 0; i < N; i++) {
        const float x = b * v[i], y = x + p;
        p = q - 2.0f * x - a1 * y;
        q = x - a2 * y;
        v[i] = y;
      }
      s1[k] = p; s2[k] = q;
    }
    gain(v);
    clip(v);
    const float vol = volQ12 * (1.0f / 4096.0f), dv = (vol - volNow) * (1.0f / N);     // the volume, once, with a ramp over the block
    float g = volNow;
    for (int i = 0; i < N; i++) { g += dv; v[i] *= g; }
    volNow = vol;
  }

  void gain(float *v) {
    float p = 0;
    for (int i = 0; i < N; i++) { const float a = fabsf(v[i]); if (a > p) p = a; }
    memmove(pk, pk + 1, sizeof(float) * 2 * LOOK); pk[2 * LOOK] = p;
    for (int i = 0; i < 2 * LOOK; i++) if (pk[i] > p) p = pk[i];       // peak from 8 blocks before to 8 blocks after
    if (p >= SOUND_GATE_LEVEL / 32768.0f) {
      mPrev *= relGain;                        // slow release
      recent *= relRecent;
      if (p > mPrev) mPrev = p;
      if (mPrev > recent) recent = mPrev;
      lift = 1.0f;
    } else if (lift < 1000.0f) {
      lift *= relPause;                        // pause: the gain goes back to 1, so it does not lift noise. The music finds its old gain again.
    }
    float m = mPrev;
    if (m < recent * (1.0f / SOUND_RANGE)) m = recent * (1.0f / SOUND_RANGE);
    if (m < 1.0f / SOUND_MAX_GAIN) m = 1.0f / SOUND_MAX_GAIN;
    if (m < 1.0f) { m *= lift; if (m > 1.0f) m = 1.0f; }
    memmove(mq, mq + 1, sizeof(float) * 2 * LOOK); mq[2 * LOOK] = m;
    m = 0;
    for (int i = 0; i <= 2 * LOOK; i++) m += hann[i] * mq[i];          // smooth, and complete before the peak comes out of the delay
    const float g1 = target / m, dg = (g1 - gPrev) * (1.0f / N);
    float g = gPrev;
    gPrev = g1;
    int d = dpos;
    for (int i = 0; i < N; i++) {
      const float x = dly[d]; dly[d] = v[i];
      if (++d == GAIN_DLY) d = 0;
      v[i] = x * g; g += dg;
    }
    dpos = d;
  }

  void clip(float *v) {
    const float hi = 1.0f, lo = -SOUND_CLIP_LOW;
    for (int p = 0; p < PASSES; p++) {
      // c[k] belongs to input sample k - 32 of this block. A clipped sample i spreads over i - 32 .. i + 32.
      float *c = work;
      memcpy(c, cc[p], sizeof cc[p]);
      memset(c + 2 * HALF, 0, sizeof(float) * N);
      for (int i = 0; i < N; i++) {
        const float x = v[i];
        float e;
        if (x > hi) e = hi - x; else if (x < lo) e = lo - x; else continue;
        float *o = c + i;
        for (int k = 0; k <= 2 * HALF; k++) o[k] += e * fir[k];
      }
      memcpy(cc[p], c + N, sizeof cc[p]);
      float keep[HALF];                        // out: samples -32 .. 31 of this block
      memcpy(keep, v + N - HALF, sizeof keep);
      for (int i = N - 1; i >= HALF; i--) v[i] = v[i - HALF] + c[i];
      for (int i = 0; i < HALF; i++) v[i] = cx[p][i] + c[i];
      memcpy(cx[p], keep, sizeof keep);
    }
    for (int i = 0; i < N; i++) { if (v[i] > hi) v[i] = hi; if (v[i] < lo) v[i] = lo; }
  }
};
