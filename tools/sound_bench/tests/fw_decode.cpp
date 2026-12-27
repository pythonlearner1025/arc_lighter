// Runs the firmware decoder and start/stop policy (firmware/arc_lighter/bench_remote.h) over a mono
// 16-bit little-endian 44.1 kHz stream from stdin. Prints one line per event. Built by test_firmware.py.
#include <cstdio>
#include <cstdint>
#include <vector>
#define BENCH_BURST_MAX_MS 15000
#define BENCH_REST_MIN_MS 3000
#define BENCH_TOTAL_MS 180000
#define BENCH_FRAME_TIMEOUT_MS 400
#define BENCH_AUDIO_TIMEOUT_MS 100
#define BENCH_START_FRAMES 3
#include "bench_remote.h"

struct Hw {
  bool fir = false; uint32_t startMs = 0;
  bool firing() { return fir; }
  bool start(const BenchFrame &, uint32_t, uint32_t now) { fir = true; startMs = now; return true; }
  void stop(uint8_t) { fir = false; }
  void refreshFrameDeadman() {}
  void startRefused() { printf("REFUSED\n"); }
};

int main() {
  BenchDecoder dec; BenchPolicy pol; Hw hw;
  std::vector<int16_t> x;
  int16_t s;
  while (fread(&s, 2, 1, stdin) == 1) x.push_back(s);
  uint32_t lastMs = 0;
  for (size_t i = 0; i < x.size(); i++) {
    const uint32_t now = (uint32_t)(i * 1000ull / 44100);
    BenchFrame f;
    if (dec.push(x[i], f)) {
      printf("FRAME %u seq %u flags %u algo %u carrier %u base %u depth %u min %u limit %u a %u b %u inrange %d\n", now, f.seq, f.flags, f.algo,
             f.carrier, f.base, f.depth, f.minD, f.limitMs, f.pa, f.pb, (int)benchFrameInRange(f));
      bool was = pol.firing;
      benchOnFrame(pol, hw, now, f);
      if (!was && pol.firing) printf("START %u\n", now);
    }
    if (now != lastMs) {                       // 1 ms main-loop tick
      lastMs = now;
      benchOnTick(pol, hw, now, 0, true, hw.startMs);
    }
    if (pol.firing && !hw.fir) {
      printf("STOP %u why %s on %u\n", now, benchWhyText(pol.why), now - hw.startMs);
      pol.burstEnded(now, now - hw.startMs);
    }
  }
  printf("END total_on_ms %u locked %d\n", pol.totalMs, (int)pol.locked);
  return 0;
}
