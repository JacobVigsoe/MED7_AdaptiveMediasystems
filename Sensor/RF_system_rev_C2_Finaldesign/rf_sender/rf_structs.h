// rf_structs.h - the data the DK uplink sender broadcasts every 20 ms (shared by rf_sender and rf_receiver)
// -------------------------------------------------------------------------------------------------------
// One ESP-NOW packet (RfPacket, 202 bytes) per 20 ms. Both the sender and every receiver write the same
// packet to USB as text, one line per struct, always in this order:
//
//   max <level_mv> <level_dbm> <bursts_1s> <duty_1s> <gap_ms>                       -> Max/MSP
//   td  <level_mv> <level_dbm> <bursts_1s> <duty_1s>                                 -> TouchDesigner
//   ml  <level_1s_dbm> <bursts_1s> <duty_1s_pct> <gap_1s_ms> <blen_1s_ms> <regular_1s> -> machine learning
//   ph  <phones> <B20> <B8> <B1> <B7> <B3>                                           -> phone-count guess
//   bd  <seq> <flags> 5 x (<peak_mv> <bg_dbm*10> <bursts_1s> <duty_pct>) <wave hex>  -> test page (only after "bands 1")
//
// All values are for all bands together, except ph's per-band counts and the bd line.
//   level_mv     highest detector output voltage of any band in this 20 ms, mV (about 0-10 mV when quiet)
//   level_dbm    RF power above the quiet floor, all bands added as power, strongest ms of this 20 ms,
//                dBm at the detectors (about 12 dB above what reaches the antenna). -60 = nothing.
//   bursts_1s    bursts that started in the last 1 s (any band)
//   duty_1s      share of the last 1 s with a burst, 0..1 (ml: the same in %)
//   gap_ms       average time between burst starts in the last 1 s. With fewer than 2 bursts in that second:
//                time since the last burst started (max 5000)
//   level_1s_dbm the same power as level_dbm, averaged over the last 1 s
//   blen_1s_ms   average burst length in the last 1 s, ms (long = data transfer, short = signalling/voice)
//   regular_1s   how evenly spaced the bursts were in the last 1 s: 1 = clockwork (voice call), 0 = random
//   phones       GUESS of how many phones are transmitting (last 2 s), and the share of it per band
//   wave hex     per band, per ms: dB above that band's background x 4, 2 hex digits, B20 first (20 ms each)

#pragma once
#include <stdint.h>
#include <stdio.h>

#define RF_MAGIC    0x5246      // "RF"
#define RF_VERSION  2
#define RF_NB       5           // B20, B8, B1, B7, B3
#define RF_FRAME_MS 20

struct __attribute__((packed)) RfMax {
  float    level_mv;
  float    level_dbm;
  uint16_t bursts_1s;
  float    duty_1s;
  float    gap_ms;
};
struct __attribute__((packed)) RfTd {
  float    level_mv;
  float    level_dbm;
  uint16_t bursts_1s;
  float    duty_1s;
};
struct __attribute__((packed)) RfMl {
  float    level_1s_dbm;
  uint16_t bursts_1s;
  float    duty_1s_pct;
  float    gap_1s_ms;
  float    blen_1s_ms;
  float    regular_1s;
};
struct __attribute__((packed)) RfPhones {
  uint8_t  phones;
  uint8_t  per_band[RF_NB];
};
struct __attribute__((packed)) RfBand {
  uint16_t peak_mv;             // highest detector voltage of this band in the 20 ms
  int16_t  bg_dbm10;            // this band's background (quiet level), dBm x 10
  uint8_t  bursts_1s;
  uint8_t  duty_pct;
};
struct __attribute__((packed)) RfPacket {
  uint16_t magic;               // RF_MAGIC
  uint8_t  version;             // RF_VERSION
  uint8_t  flags;               // bit0: B7 was ignored for a moment because the sender itself transmitted
  uint32_t seq;                 // +1 per packet, lets a receiver count lost packets
  uint32_t ms;                  // sender time, ms
  RfMax    mx;
  RfTd     td;
  RfMl     ml;
  RfPhones ph;
  RfBand   band[RF_NB];
  uint8_t  wave[RF_NB][RF_FRAME_MS];
};
static_assert(sizeof(RfPacket) <= 250, "ESP-NOW packets are at most 250 bytes");

// Writes the text lines for one packet into buf. Returns the length.
static inline int rfFormat(char* buf, int cap, const RfPacket& p, bool bands) {
  int n = snprintf(buf, cap,
    "max %.0f %.1f %u %.3f %.0f\n"
    "td %.0f %.1f %u %.3f\n"
    "ml %.1f %u %.1f %.0f %.1f %.2f\n"
    "ph %u %u %u %u %u %u\n",
    p.mx.level_mv, p.mx.level_dbm, p.mx.bursts_1s, p.mx.duty_1s, p.mx.gap_ms,
    p.td.level_mv, p.td.level_dbm, p.td.bursts_1s, p.td.duty_1s,
    p.ml.level_1s_dbm, p.ml.bursts_1s, p.ml.duty_1s_pct, p.ml.gap_1s_ms, p.ml.blen_1s_ms, p.ml.regular_1s,
    p.ph.phones, p.ph.per_band[0], p.ph.per_band[1], p.ph.per_band[2], p.ph.per_band[3], p.ph.per_band[4]);
  if (bands && n < cap) {
    n += snprintf(buf + n, cap - n, "bd %lu %u", (unsigned long)p.seq, p.flags);
    for (int b = 0; b < RF_NB && n < cap; b++)
      n += snprintf(buf + n, cap - n, " %u %d %u %u", p.band[b].peak_mv, p.band[b].bg_dbm10, p.band[b].bursts_1s, p.band[b].duty_pct);
    if (n < cap) buf[n++] = ' ';
    static const char H[] = "0123456789abcdef";
    for (int b = 0; b < RF_NB; b++)
      for (int k = 0; k < RF_FRAME_MS && n + 2 < cap; k++) { buf[n++] = H[p.wave[b][k] >> 4]; buf[n++] = H[p.wave[b][k] & 15]; }
    if (n < cap) buf[n++] = '\n';
  }
  return n < cap ? n : cap;
}
