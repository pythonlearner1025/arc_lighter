// Press-limit and loaded-battery rules. Pure C++ with no Arduino calls, so the
// same code runs in the firmware and in the desktop simulation.
// Needs the macros CAP_PLAIN_MS, CAP_MUSIC_MS and the settings of arc_lighter.ino.
#pragma once
#include <stdint.h>

// Age of a time stamp that another task wrote (the Bluetooth task, the ISR). The stamp can be NEWER
// than `now` when the other task wrote it after this task read the clock. Plain `now - stamp` then
// wraps to about 4 billion. This returns 0 in that case.
static inline uint32_t ageMs(uint32_t now, uint32_t stamp) {
  const int32_t d = (int32_t)(now - stamp);
  return d < 0 ? 0u : (uint32_t)d;
}

// Chosen once, when a press starts. 60 s only while a phone is connected and
// audio really plays; every other case gets the short limit.
static inline uint32_t pressCapMs(bool connected, bool playing, uint32_t lastAudioMs, uint32_t now) {
  const bool music = connected && playing && lastAudioMs != 0 &&
                     ageMs(now, lastAudioMs) < MUSIC_AUDIO_RECENT_MS;
  return music ? (uint32_t)CAP_MUSIC_MS : (uint32_t)CAP_PLAIN_MS;
}

// True when a long press must end: the press total passed the short limit and
// the audio has been silent (or the phone has gone) for MUSIC_SILENCE_END_MS.
static inline bool musicEnded(uint32_t capMs, uint32_t pressTotalMs, bool connected,
                              uint32_t lastAudioMs, uint32_t now) {
  if (capMs <= (uint32_t)CAP_PLAIN_MS || pressTotalMs <= (uint32_t)CAP_PLAIN_MS) return false;
  return !connected || lastAudioMs == 0 || ageMs(now, lastAudioMs) >= MUSIC_SILENCE_END_MS;
}

// Loaded-battery stop. One averaged reading about every VBAT_LOAD_POLL_MS.
// A single bad reading never stops a burst: the reading must stay below
// VBAT_LOAD_STOP_MV for VBAT_LOAD_STOP_MS without one good reading between.
// Quick taps count together: only a pause long enough for a reading at rest starts a new count.
struct LoadMonitor {
  int minMv = -1;                 // lowest loaded reading of this burst, -1 = none yet
  bool low = false;
  uint32_t lowSince = 0;
  void reset() { minMv = -1; low = false; lowSince = 0; }
  void newBurst(bool rested) { minMv = -1; if (rested) low = false; }
  bool update(uint32_t now, int mv) {
    if (minMv < 0 || mv < minMv) minMv = mv;
    if (mv < VBAT_LOAD_STOP_MV) {
      if (!low) { low = true; lowSince = now; }
      return (uint32_t)(now - lowSince) >= VBAT_LOAD_STOP_MS;
    }
    low = false;
    return false;
  }
};
