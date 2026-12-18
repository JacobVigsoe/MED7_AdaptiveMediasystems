/*
This script has been made with help from claude code

  rf_receiver.ino - receives rf_sender over ESP-NOW and writes exactly the same lines to USB
  -------------------------------------------------------------------------------------------
  Flash on any ESP32 with USB (S3, C3, C6, classic). The sender sends to the MAC addresses in its RX_MACS list; "stat" prints this board's MAC.
  Every 20 ms it writes the same max / td / ml / ph lines as the sender (and bd after "bands 1"),
  from the same RfPacket struct (rf_structs.h, keep it next to this file). So Max, TouchDesigner,
  the ML script and the test page work the same on this board as on the sender.

  USB commands (end with newline):
    bands 1 / bands 0   add / remove the per-band "bd" line (the test page sends this itself)
    stat                one line: # received <n> lost <n> blanked <n> mac <this board's MAC>

  Board: Arduino-ESP32 core 3.x. On S3/C3/C6 set USB CDC On Boot: Enabled.
*/

#include <WiFi.h>
#include <esp_now.h>
#include <esp_wifi.h>
#include "rf_structs.h"

#define WIFI_CHANNEL 1          // must match the sender

const int QN = 16;              // queue from the radio callback to loop(), so printing never blocks the radio
static RfPacket qbuf[QN];
static volatile uint32_t qw = 0, qr = 0;
static uint32_t nRx = 0, nLost = 0, nBlanked = 0, lastSeq = 0;
static bool haveSeq = false, sendBands = false;

static void onRecv(const esp_now_recv_info_t*, const uint8_t* data, int len) {
  if (len != (int)sizeof(RfPacket)) return;
  const RfPacket* p = (const RfPacket*)data;
  if (p->magic != RF_MAGIC || p->version != RF_VERSION) return;
  if (qw - qr >= (uint32_t)QN) return;
  memcpy(&qbuf[qw % QN], data, sizeof(RfPacket)); qw++;
}

void setup() {
  Serial.setTxBufferSize(8192);
  Serial.begin(921600);
  WiFi.mode(WIFI_STA);
  WiFi.disconnect();
  esp_wifi_set_ps(WIFI_PS_NONE);
  esp_wifi_set_channel(WIFI_CHANNEL, WIFI_SECOND_CHAN_NONE);
  if (esp_now_init() != ESP_OK) { delay(2000); Serial.println("# error: esp_now_init failed"); return; }
  esp_now_register_recv_cb(onRecv);
}

void loop() {
  static char line[640];
  while (qr != qw) {
    const RfPacket& p = qbuf[qr % QN];
    if (haveSeq && p.seq > lastSeq + 1 && p.seq - lastSeq < 100000) nLost += p.seq - lastSeq - 1;
    lastSeq = p.seq; haveSeq = true; nRx++;
    if (p.flags & 1) nBlanked++;
    int len = rfFormat(line, sizeof line, p, sendBands);
    qr++;
    if (Serial.availableForWrite() >= len) Serial.write((const uint8_t*)line, len);
  }
  static char cmd[24]; static int n = 0;
  while (Serial.available()) {
    char c = Serial.read();
    if (c == '\n' || c == '\r') {
      cmd[n] = 0;
      if (!strcmp(cmd, "bands 1")) sendBands = true;
      else if (!strcmp(cmd, "bands 0")) sendBands = false;
      else if (!strcmp(cmd, "stat")) Serial.printf("# received %lu lost %lu blanked %lu mac %s\n", (unsigned long)nRx,
                                                   (unsigned long)nLost, (unsigned long)nBlanked, WiFi.macAddress().c_str());
      n = 0;
    } else if (n < 23) cmd[n++] = c;
  }
  delay(1);
}
