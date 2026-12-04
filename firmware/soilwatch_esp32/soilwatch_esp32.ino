/*
 * SoilWatch ESP32 controller firmware — Iteration 1 draft.
 *
 * STATUS: draft — not yet compiled in the Arduino IDE or flashed to hardware; the Python simulator (simulator/controller_sim.py) is used for
 * Iteration 1 testing. Bench testing with real sensors is Iteration 2 work.
 *
 * Reads up to four capacitive soil-moisture sensors every 15 minutes and posts
 * one JSON message per sensor to the ingestion API:
 *   {"device_id","sensor_id","raw_value","recorded_at","message_id"}
 * Readings that cannot be sent are kept in a RAM ring buffer and re-sent,
 * oldest first, when Wi-Fi returns.  (Persisting the buffer to flash/LittleFS
 * so it survives a power cut is a planned improvement.)
 */
#include <WiFi.h>
#include <HTTPClient.h>
#include <WiFiClientSecure.h>
#include <time.h>
#include "secrets.h"   // WIFI_SSID, WIFI_PASS, API_URL, DEVICE_KEY, ROOT_CA (not committed)

const char* DEVICE_ID = "ctrl-01";
const int   NUM_SENSORS = 3;
const int   SENSOR_PINS[NUM_SENSORS] = {32, 33, 34};          // ADC1 pins (work with Wi-Fi on)
const char* SENSOR_IDS[NUM_SENSORS]  = {"z1", "z2", "z3"};
const unsigned long INTERVAL_MS = 15UL * 60UL * 1000UL;        // 15 minutes
const int   SAMPLES = 10;                                       // average to reduce noise
const int   BUFFER_SIZE = 96 * NUM_SENSORS;                     // ~24 h of readings

struct Reading { char sensorId[8]; int raw; char recordedAt[21]; char messageId[37]; };
Reading buffer[BUFFER_SIZE];
int bufHead = 0, bufCount = 0;
unsigned long lastRead = 0;
uint32_t seq = 0;

int readSensor(int pin) {
  long total = 0;
  for (int i = 0; i < SAMPLES; i++) { total += analogRead(pin); delay(20); }
  return (int)(total / SAMPLES);
}

void isoNow(char* out) {
  time_t now = time(nullptr);
  struct tm t; gmtime_r(&now, &t);
  strftime(out, 21, "%Y-%m-%dT%H:%M:%SZ", &t);
}

void enqueue(const char* sensorId, int raw) {
  int idx = (bufHead + bufCount) % BUFFER_SIZE;
  if (bufCount == BUFFER_SIZE) { bufHead = (bufHead + 1) % BUFFER_SIZE; bufCount--; } // drop oldest
  Reading& r = buffer[idx];
  strncpy(r.sensorId, sensorId, sizeof(r.sensorId));
  r.raw = raw;
  isoNow(r.recordedAt);
  snprintf(r.messageId, sizeof(r.messageId), "%s-%08lx-%06lu",
           DEVICE_ID, (unsigned long)time(nullptr), (unsigned long)(seq++ % 1000000));
  bufCount++;
}

bool sendReading(const Reading& r) {
  WiFiClientSecure client;
  client.setCACert(ROOT_CA);                       // TLS: verify the server certificate
  HTTPClient http;
  if (!http.begin(client, API_URL)) return false;
  http.addHeader("Content-Type", "application/json");
  http.addHeader("X-Device-Key", DEVICE_KEY);
  char body[200];
  snprintf(body, sizeof(body),
           "{\"device_id\":\"%s\",\"sensor_id\":\"%s\",\"raw_value\":%d,"
           "\"recorded_at\":\"%s\",\"message_id\":\"%s\"}",
           DEVICE_ID, r.sensorId, r.raw, r.recordedAt, r.messageId);
  int code = http.POST(body);
  http.end();
  // 2xx = stored or duplicate; 4xx = permanently rejected (don't retry forever).
  return code >= 200 && code < 500;
}

void flushBuffer() {
  while (bufCount > 0 && WiFi.status() == WL_CONNECTED) {
    if (!sendReading(buffer[bufHead])) return;     // network/server error: keep and retry later
    bufHead = (bufHead + 1) % BUFFER_SIZE;
    bufCount--;
  }
}

void setup() {
  Serial.begin(115200);
  analogReadResolution(12);                         // 0-4095, matches server validation
  WiFi.begin(WIFI_SSID, WIFI_PASS);
  configTime(0, 0, "pool.ntp.org");                 // UTC timestamps
  while (time(nullptr) < 1700000000) { delay(500); Serial.print("."); }
  lastRead = millis() - INTERVAL_MS;                // take first reading immediately
}

void loop() {
  if (millis() - lastRead >= INTERVAL_MS) {
    lastRead = millis();
    for (int i = 0; i < NUM_SENSORS; i++) {
      int raw = readSensor(SENSOR_PINS[i]);
      Serial.printf("%s raw=%d\n", SENSOR_IDS[i], raw);
      enqueue(SENSOR_IDS[i], raw);
    }
  }
  if (WiFi.status() != WL_CONNECTED) WiFi.reconnect();
  flushBuffer();
  delay(1000);
}
