#include <WiFi.h>
#include <WiFiClientSecure.h>
#include <HTTPClient.h>
#include <Wire.h>
#include <U8g2lib.h>
#include <time.h>
#include "config.h"
#include "ca_cert.h"

// Same OLED connections as your original firmware: SDA 8, SCL 9.
U8G2_SH1106_128X64_NONAME_F_HW_I2C oled(U8G2_R0, U8X8_PIN_NONE);
// For an SSD1306 module, replace the constructor above with:
// U8G2_SSD1306_128X64_NONAME_F_HW_I2C oled(U8G2_R0, U8X8_PIN_NONE);

String face = "Wi-Fi";
unsigned long lastFrame = 0, lastPoll = 0, lastGood = 0;
bool timeConfigured = false;
bool pollingTaskStarted = false;
char sharedFace[16] = "Wi-Fi";
portMUX_TYPE faceMux = portMUX_INITIALIZER_UNLOCKED;

void publishFace(const String& value) {
  portENTER_CRITICAL(&faceMux);
  value.toCharArray(sharedFace, sizeof(sharedFace));
  portEXIT_CRITICAL(&faceMux);
}

void drawEyes() {
  unsigned long now = millis();
  if (lastFrame && now - lastFrame < 75) return;
  lastFrame = now;
  int h = 24, w = 29, y = 12, shift = 0;
  if (face == "Listening") { h = 34; y = 6; }
  if (face == "Thinking") { h = 16; y = 12; shift = ((now / 450) % 2) ? 6 : -3; }
  if (face == "Speaking" || face == "Music") { h = 17 + 5 * ((now / 120) % 4); y = 24 - h / 2; }
  if (face == "Ready" && now % 3300 < 150) { h = 4; y = 23; }
  oled.clearBuffer();
  const int xs[] = {22, 77};
  for (int x : xs) {
    oled.drawRBox(x + shift, y, w, h, h < 8 ? 2 : 6);
    if (face == "Listening") {
      oled.setDrawColor(0);
      oled.drawDisc(x + 15, y + 16, 5);
      oled.setDrawColor(1);
    }
  }
  oled.setFont(u8g2_font_6x10_tf);
  oled.drawStr((128 - oled.getStrWidth(face.c_str())) / 2, 59, face.c_str());
  oled.sendBuffer();
}

void pollingTask(void*) {
  for (;;) {
    if (WiFi.status() != WL_CONNECTED) {
      publishFace("Wi-Fi");
      WiFi.reconnect();
      vTaskDelay(pdMS_TO_TICKS(5000));
      continue;
    }
    if (!timeConfigured) {
      configTime(0, 0, "pool.ntp.org", "time.google.com");
      timeConfigured = true;
    }
    if (time(nullptr) < 1700000000) {
      publishFace("Sync");
      vTaskDelay(pdMS_TO_TICKS(2500));
      continue;
    }
    WiFiClientSecure tls;
    tls.setCACert(ROOT_CA);
    HTTPClient http;
    http.setConnectTimeout(5000);
    http.setTimeout(5000);
    String url = String(CLOUD_URL) + "/api/device/state";
    if (http.begin(tls, url)) {
      http.addHeader("X-Device-Token", DEVICE_TOKEN);
      int code = http.GET();
      if (code == 200) {
        String value = http.getString();
        value.trim();
        if (value == "Ready" || value == "Listening" || value == "Thinking" ||
            value == "Speaking" || value == "Music") {
          publishFace(value);
          lastGood = millis();
        }
      } else {
        Serial.printf("Cloud HTTP: %d\n", code);
        if (code == 401) publishFace("Token error");
        else if (millis() - lastGood > 15000) publishFace("Offline");
      }
      http.end();
    } else if (millis() - lastGood > 15000) {
      publishFace("Offline");
    }
    vTaskDelay(pdMS_TO_TICKS(2500));
  }
}

void setup() {
  Serial.begin(115200);
  Wire.begin(8, 9);
  oled.begin();
  drawEyes();
  WiFi.mode(WIFI_STA);
  WiFi.setAutoReconnect(true);
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
  pollingTaskStarted = xTaskCreate(pollingTask, "Cloud state", 12288, nullptr, 1, nullptr) == pdPASS;
  if (!pollingTaskStarted) publishFace("Task error");
}
void loop() {
  char copy[16];
  portENTER_CRITICAL(&faceMux);
  memcpy(copy, sharedFace, sizeof(copy));
  portEXIT_CRITICAL(&faceMux);
  if (face != copy) { face = copy; lastFrame = 0; }
  drawEyes();
  delay(10);
}
