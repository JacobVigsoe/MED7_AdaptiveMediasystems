/*
This script has been made with help from claude code

  rf_sender.ino - DK uplink filter bank (rev C) on the M5Stamp S3: Max, TouchDesigner, ML and phone-guess data
  ------------------------------------------------------------------------------------------------------------
  Every 20 ms it measures B20, B8, B1, B7 and B3 together and
    - sends one identical RfPacket over ESP-NOW to each receiver in RX_MACS (rf_receiver on each)
    - writes the same packet to its own USB as text lines: max / td / ml / ph (and bd after "bands 1").
  The fields are described in rf_structs.h (keep that file next to this one).

  USB commands (end with newline): "bands 1" adds the per-band "bd" line for the test page, "bands 0" removes it.

  Own radio: the Stamp's 2.4 GHz packets can leak into B7. The sketch knows when it transmits and ignores B7
  for a few ms around each packet (BLANK_MASK). Test: set BLANK_MASK to 0 with no phones nearby; if bursts
  jump to about 50 per second, the leak is real and the blanking should stay on.

  Wiring (J2 -> M5Stamp S3): B20 GPIO1, B8 GPIO3, B1 GPIO4, B7 GPIO5, B3 GPIO6. J2 pin 1 VIN through the
  5.6 ohm dropper to 5V, pin 2 GND, pin 4 (B28) not connected.
  Board: Arduino-ESP32 core 3.x, "ESP32S3 Dev Module" (or M5Stamp S3), USB CDC On Boot: Enabled.
*/

#include <WiFi.h>
#include <esp_now.h>
#include <esp_wifi.h>
#include <esp_timer.h>
#include <esp_idf_version.h>
#include "esp_adc/adc_continuous.h"
#include "esp_adc/adc_cali.h"
#include "esp_adc/adc_cali_scheme.h"
#include <math.h>
#include "rf_structs.h"

// ------------------------------------------------------------------ settings
#define WIFI_CHANNEL   1        // must match the receivers. Channel 1 (2412 MHz) is furthest from B7.
#define TX_POWER_QDBM  34       // radio power in 0.25 dBm (34 = 8.5 dBm)
#define FAST_RATE      1        // 1 = 24 Mbit/s (short time on air), 0 = 1 Mbit/s (longer range)

const int     NB              = RF_NB;
const int     ADC_PINS[NB]    = {1, 3, 4, 5, 6};                          // B20, B8, B1, B7, B3
const float   ICPT[NB]        = {-37.0f, -37.0f, -35.1f, -33.0f, -35.1f};  // LMH2110 intercept per band, dBm
const float   SLOPE_MV_DB     = 43.9f;
const float   THRESH_DB       = 6.0f;   // burst = this far above the band's background
const int     MERGE_GAP_MS    = 1;      // a quiet gap this short does not end a burst
const uint8_t BLANK_MASK      = 1 << 3; // bands ignored around our own packets (bit 3 = B7); 0 = none
const int     BLANK_PRE_US    = 1000;
const int     BLANK_POST_US   = 1500;
// phone guess
const int     PH_WINDOW_MS    = 2000;   // look at bursts from the last 2 s
const float   PH_CLUSTER_DB   = 8.0f;   // bursts on one band more than this apart in level = different phones
const int     PH_MIN_BURSTS   = 2;      // a "phone" needs at least this many bursts in the window
const float   PH_ECHO_DB      = 10.0f;  // a band burst this much weaker than a burst on another band at the
                                        // same moment is treated as leakage, not a phone
const int     SPMS            = 10;     // samples per band per ms
const int     TOTAL_HZ        = NB * SPMS * 1000; 
const int     LED_PIN         = 21;     // M5Stamp S3 RGB LED: red while there is a burst

// ------------------------------------------------------------------ ESP-NOW
// The receivers. Each gets the same packet, sent to its own address: the receiver acknowledges it and the
// radio retries a lost one. Each rf_receiver can print its MAC with the command "stat".
static const uint8_t RX_MACS[][6] = {
  {0x48, 0xCA, 0x43, 0xB7, 0xCF, 0xAC},
  {0x48, 0xCA, 0x43, 0xB7, 0xD1, 0xB4},
};
static const int N_RX = sizeof(RX_MACS) / sizeof(RX_MACS[0]);
static volatile int64_t txStartUs = -1000000, txDoneUs = -1000000;
#if ESP_IDF_VERSION >= ESP_IDF_VERSION_VAL(5, 5, 0)
static void onSent(const wifi_tx_info_t*, esp_now_send_status_t) { txDoneUs = esp_timer_get_time(); }
#else
static void onSent(const uint8_t*, esp_now_send_status_t) { txDoneUs = esp_timer_get_time(); }
#endif
static void startEspNow() {
  WiFi.mode(WIFI_STA);
  WiFi.disconnect();
  esp_wifi_set_ps(WIFI_PS_NONE);
  esp_wifi_set_channel(WIFI_CHANNEL, WIFI_SECOND_CHAN_NONE);
  esp_wifi_set_max_tx_power(TX_POWER_QDBM);
#if FAST_RATE && ESP_IDF_VERSION < ESP_IDF_VERSION_VAL(5, 4, 0)
  esp_wifi_config_espnow_rate(WIFI_IF_STA, WIFI_PHY_RATE_24M);
#endif
  if (esp_now_init() != ESP_OK) { Serial.println("# error: esp_now_init failed"); return; }
  esp_now_register_send_cb(onSent);
  for (int r = 0; r < N_RX; r++) {
    esp_now_peer_info_t p = {};
    memcpy(p.peer_addr, RX_MACS[r], 6);
    p.channel = WIFI_CHANNEL; p.ifidx = WIFI_IF_STA; p.encrypt = false;
    if (esp_now_add_peer(&p) != ESP_OK) Serial.printf("# error: could not add receiver %d\n", r + 1);
#if FAST_RATE && ESP_IDF_VERSION >= ESP_IDF_VERSION_VAL(5, 4, 0)
    esp_now_rate_config_t rc = {};
    rc.phymode = WIFI_PHY_MODE_11G; rc.rate = WIFI_PHY_RATE_24M; rc.ersu = false; rc.dcm = false;
    esp_now_set_peer_rate_config(RX_MACS[r], &rc);
#endif
  }
}

// ------------------------------------------------------------------ ADC (DMA frames of 1 ms, so we know when each ms happened)
static adc_continuous_handle_t adc = nullptr;
static adc_cali_handle_t       cali = nullptr;
static uint8_t                 chOf[10];
static const uint32_t          DMA_FRAME = NB * SPMS * SOC_ADC_DIGI_RESULT_BYTES;
static uint8_t                 dmaBuf[DMA_FRAME];

static bool startAdc() {
  memset(chOf, 255, sizeof chOf);
  adc_continuous_handle_cfg_t hc = {};
  hc.max_store_buf_size = 64 * DMA_FRAME;
  hc.conv_frame_size    = DMA_FRAME;
  if (adc_continuous_new_handle(&hc, &adc) != ESP_OK) return false;
  adc_digi_pattern_config_t pat[NB] = {};
  for (int i = 0; i < NB; i++) {
    adc_unit_t unit; adc_channel_t ch;
    if (adc_continuous_io_to_channel(ADC_PINS[i], &unit, &ch) != ESP_OK || unit != ADC_UNIT_1) return false;
    chOf[ch] = i;
    pat[i].atten = ADC_ATTEN_DB_12; pat[i].channel = ch; pat[i].unit = ADC_UNIT_1; pat[i].bit_width = SOC_ADC_DIGI_MAX_BITWIDTH;
  }
  adc_continuous_config_t cc = {};
  cc.pattern_num = NB; cc.adc_pattern = pat; cc.sample_freq_hz = TOTAL_HZ;
  cc.conv_mode = ADC_CONV_SINGLE_UNIT_1; cc.format = ADC_DIGI_OUTPUT_FORMAT_TYPE2;
  if (adc_continuous_config(adc, &cc) != ESP_OK) return false;
  adc_cali_curve_fitting_config_t cf = {};
  cf.unit_id = ADC_UNIT_1; cf.atten = ADC_ATTEN_DB_12; cf.bitwidth = ADC_BITWIDTH_DEFAULT;
  if (adc_cali_create_scheme_curve_fitting(&cf, &cali) != ESP_OK) cali = nullptr;
  return adc_continuous_start(adc) == ESP_OK;
}
static inline int toMv(int raw) {
  int mv;
  if (cali && adc_cali_raw_to_voltage(cali, raw, &mv) == ESP_OK) return mv;
  return raw * 3100 / 4095;
}
static inline float mvToDbm(float mv, int b) { float d = mv / SLOPE_MV_DB + ICPT[b]; return d < ICPT[b] ? ICPT[b] : d; }
static inline float toDbm(double mw) { return mw > 1e-6 ? 10.0f * log10f((float)mw) : -60.0f; }

// ------------------------------------------------------------------ state
const int QN = 512;
static uint16_t q[NB][QN];
static uint32_t qw[NB], qr[NB];
static float    bg[NB];
static bool     bgInit = false;
static uint32_t msCount = 0;

const int W1 = 1000;                       // 1 s rings, one entry per ms
struct BurstTrack {                        // burst on/off with a short merge gap
  bool on = false; int quiet = 0;
  bool step(bool active) {                 // returns true when a new burst starts
    if (active) { quiet = 0; if (!on) { on = true; return true; } return false; }
    if (on && ++quiet > MERGE_GAP_MS) on = false;
    return false;
  }
};
static BurstTrack all, per[NB];
static uint8_t  rAct[W1], rStart[W1];      // combined: active ms, burst starts
static int      sumAct = 0, sumStart = 0;
static float    rPow[W1];                  // combined power above the floor, mW, per ms
static uint8_t  rbAct[NB][W1], rbStart[NB][W1];
static int      sbAct[NB], sbStart[NB];
static uint32_t starts[64]; static int nStarts = 0;       // ms of the latest combined burst starts (ring)
static uint32_t lastStartMs = 0; static bool anyStart = false;

// phone guess: finished band bursts that were not leakage (not used)
struct Ev { uint32_t ms; float peak; };
static Ev       ev[NB][32]; static int evN[NB], evW[NB];
static float    curPeak[NB]; static bool curReal[NB];
static uint8_t  phHist[25]; static int phN = 0;

// current 20 ms frame
static RfPacket pk;
static int      fMs = 0;
static float    fMaxMv = 0; static double fMaxPow = 0;
static uint16_t fBandMv[NB];
static bool     fBlanked = false, lastBurst = false, sendBands = false;
static uint32_t seq = 0;

//test function we had that was trying to guess the number of phones in proximity to the antenna. Was not reliable and not used.
/*
static uint8_t guessPhones(uint8_t perBand[NB]) {
  uint8_t total = 0;
  for (int b = 0; b < NB; b++) {
    float v[32]; int n = 0;
    for (int i = 0; i < evN[b]; i++) { const Ev& e = ev[b][i]; if (msCount - e.ms <= (uint32_t)PH_WINDOW_MS) v[n++] = e.peak; }
    for (int i = 1; i < n; i++) { float x = v[i]; int j = i - 1; while (j >= 0 && v[j] > x) { v[j + 1] = v[j]; j--; } v[j + 1] = x; }
    int groups = 0, size = 0;
    for (int i = 0; i < n; i++) {
      if (i > 0 && v[i] - v[i - 1] > PH_CLUSTER_DB) { if (size >= PH_MIN_BURSTS) groups++; size = 0; }
      size++;
    }
    if (size >= PH_MIN_BURSTS) groups++;
    perBand[b] = groups > 3 ? 3 : groups;
    total += perBand[b];
  }
  phHist[phN++ % 25] = total;                // median of the last 0.5 s, so the guess does not flicker
  int m = phN < 25 ? phN : 25; uint8_t s[25]; memcpy(s, phHist, m);
  for (int i = 1; i < m; i++) { uint8_t x = s[i]; int j = i - 1; while (j >= 0 && s[j] > x) { s[j + 1] = s[j]; j--; } s[j + 1] = x; }
  return s[m / 2];
}

*/

static void endFrame() {
  // combined, last 1 s
  double pw = 0; for (int i = 0; i < W1; i++) pw += rPow[i];
  int nIn = 0; uint32_t first = 0, last = 0; float iv[64]; int nIv = 0;
  for (int i = 0; i < 64 && i < nStarts; i++) {
    uint32_t t = starts[(nStarts - 1 - i) & 63];
    if (msCount - t > (uint32_t)W1) break;
    if (nIn == 0) last = t; else iv[nIv++] = (float)(first - t);
    first = t; nIn++;
  }
  float gap = nIn >= 2 ? (float)(last - first) / (nIn - 1)
                       : (anyStart ? fminf(5000.0f, (float)(msCount - lastStartMs)) : 5000.0f);
  float regular = 0;
  if (nIv >= 2) {
    float m = 0, s2 = 0; for (int i = 0; i < nIv; i++) m += iv[i]; m /= nIv;
    for (int i = 0; i < nIv; i++) s2 += (iv[i] - m) * (iv[i] - m);
    regular = 1.0f - sqrtf(s2 / nIv) / m; if (regular < 0) regular = 0;
  }
  float duty = sumAct / (float)W1;
  float levelDbm = toDbm(fMaxPow);

  pk.magic = RF_MAGIC; pk.version = RF_VERSION; pk.flags = fBlanked ? 1 : 0; pk.seq = seq++; pk.ms = msCount;
  pk.mx = {fMaxMv, levelDbm, (uint16_t)sumStart, duty, gap};
  pk.td = {fMaxMv, levelDbm, (uint16_t)sumStart, duty};
  pk.ml = {toDbm(pw / W1), (uint16_t)sumStart, duty * 100, gap, sumStart ? (float)sumAct / sumStart : 0.0f, regular};
  //pk.ph.phones = guessPhones(pk.ph.per_band);
  for (int b = 0; b < NB; b++) {
    pk.band[b].peak_mv = fBandMv[b];
    pk.band[b].bg_dbm10 = (int16_t)lroundf(bg[b] * 10);
    pk.band[b].bursts_1s = sbStart[b] > 255 ? 255 : sbStart[b];
    pk.band[b].duty_pct = (uint8_t)lroundf(sbAct[b] * 100.0f / W1);
  }

  static char line[640];
  int len = rfFormat(line, sizeof line, pk, sendBands);
  if (Serial.availableForWrite() >= len) Serial.write((const uint8_t*)line, len);
  txStartUs = esp_timer_get_time();
  for (int r = 0; r < N_RX; r++) esp_now_send(RX_MACS[r], (const uint8_t*)&pk, sizeof pk);   // same packet to each

  fMs = 0; fMaxMv = 0; fMaxPow = 0; fBlanked = false;
  for (int b = 0; b < NB; b++) fBandMv[b] = 0;
}

static void stepMs(int64_t endUs) {        // endUs: when the last sample of this ms was taken (estimate)
  int64_t s0 = txStartUs - BLANK_PRE_US, d = txDoneUs;
  int64_t s1 = (d >= txStartUs ? d : txStartUs + 1000) + BLANK_POST_US;
  bool own = endUs > s0 && endUs - 1000 < s1;

  float above[NB]; bool act[NB], blank[NB];
  double pw = 0; bool any = false;
  for (int b = 0; b < NB; b++) {
    uint32_t sum = 0; uint16_t mx = 0;
    for (int k = 0; k < SPMS; k++) { uint16_t v = q[b][qr[b]++ & (QN - 1)]; sum += v; if (v > mx) mx = v; }
    blank[b] = own && (BLANK_MASK & (1 << b));
    above[b] = 0; act[b] = false;
    if (blank[b]) { fBlanked = true; continue; }
    float meanDb = mvToDbm(sum / (float)SPMS, b), pkDb = mvToDbm(mx, b);
    if (!bgInit) bg[b] = meanDb;
    bg[b] += (meanDb < bg[b] ? 0.02f : 0.0004f) * (meanDb - bg[b]);   // falls in ~50 ms, rises over ~2.5 s
    above[b] = pkDb > bg[b] ? pkDb - bg[b] : 0;
    act[b] = above[b] > THRESH_DB;
    any |= act[b];
    double p = pow(10.0, pkDb / 10.0) - pow(10.0, bg[b] / 10.0);
    if (p > 0) pw += p;
    if (mx > fBandMv[b]) fBandMv[b] = mx;
    if (mx > fMaxMv) fMaxMv = mx;
  }
  bgInit = true;

  // combined
  int i = msCount % W1;
  bool st = all.step(any);
  sumAct += any - rAct[i]; rAct[i] = any;
  sumStart += st - rStart[i]; rStart[i] = st;
  rPow[i] = (float)pw;
  if (pw > fMaxPow) fMaxPow = pw;
  if (st) { starts[nStarts++ & 63] = msCount; lastStartMs = msCount; anyStart = true; }
  lastBurst = any;

  // per band, and the events for the phone guess
  for (int b = 0; b < NB; b++) {
    bool wasOn = per[b].on;
    bool bst = per[b].step(act[b]);
    sbAct[b] += act[b] - rbAct[b][i]; rbAct[b][i] = act[b];
    sbStart[b] += bst - rbStart[b][i]; rbStart[b][i] = bst;
    if (bst) { curPeak[b] = 0; curReal[b] = false; }
    if (act[b]) {
      if (above[b] > curPeak[b]) curPeak[b] = above[b];
      bool echo = false;
      for (int o = 0; o < NB; o++) if (o != b && act[o] && above[o] >= above[b] + PH_ECHO_DB) echo = true;
      if (!echo) curReal[b] = true;
    }
    if (wasOn && !per[b].on && curReal[b]) {          // burst ended: keep it if it was not just leakage
      ev[b][evW[b] & 31] = {msCount, curPeak[b]}; evW[b]++;
      if (evN[b] < 32) evN[b]++;
    }
  }

  for (int b = 0; b < NB; b++) { float v = above[b] * 4; pk.wave[b][fMs] = v >= 255 ? 255 : (uint8_t)v; }
  msCount++;
  if (++fMs == RF_FRAME_MS) endFrame();
}

static void readAdc() {
  uint32_t got = 0;
  while (adc_continuous_read(adc, dmaBuf, DMA_FRAME, &got, 0) == ESP_OK && got) {
    for (uint32_t k = 0; k + SOC_ADC_DIGI_RESULT_BYTES <= got; k += SOC_ADC_DIGI_RESULT_BYTES) {
      const adc_digi_output_data_t* p = (const adc_digi_output_data_t*)&dmaBuf[k];
      uint32_t ch = p->type2.channel;
      if (ch >= 10 || chOf[ch] == 255) continue;
      int b = chOf[ch];
      if (qw[b] - qr[b] >= QN) qr[b]++;
      q[b][qw[b]++ & (QN - 1)] = (uint16_t)toMv(p->type2.data);
    }
  }
  uint32_t pending = UINT32_MAX;
  for (int b = 0; b < NB; b++) { uint32_t m = (qw[b] - qr[b]) / SPMS; if (m < pending) pending = m; }
  int64_t now = esp_timer_get_time();
  for (uint32_t j = 0; j < pending; j++) stepMs(now - (int64_t)(pending - 1 - j) * 1000);
}

static void readCommands() {
  static char cmd[24]; static int n = 0;
  while (Serial.available()) {
    char c = Serial.read();
    if (c == '\n' || c == '\r') {
      cmd[n] = 0;
      if (!strcmp(cmd, "bands 1")) sendBands = true;
      else if (!strcmp(cmd, "bands 0")) sendBands = false;
      n = 0;
    } else if (n < 23) cmd[n++] = c;
  }
}

void setup() {
  Serial.setTxBufferSize(8192);
  Serial.begin(921600);
  startEspNow();
  if (!startAdc()) { delay(2000); Serial.println("# error: ADC did not start, check ADC_PINS"); }
}

void loop() {
  readCommands();
  readAdc();
  uint32_t now = millis();
  static bool ledOn = false; static uint32_t ledAt = 0;
  if (lastBurst != ledOn && now - ledAt >= 20) { ledOn = lastBurst; ledAt = now; rgbLedWrite(LED_PIN, ledOn ? 40 : 0, 0, 0); }
  delay(1);
}
