#include <WiFi.h>
#include <WiFiClientSecure.h>
#include <HTTPClient.h>
#include <WebServer.h>
#include <Wire.h>
#include <U8g2lib.h>
#include <time.h>
#include "config.h"
#include "ca_cert.h"
#include "intent_model.h"
#include "local_page.h"

U8G2_SH1106_128X64_NONAME_F_HW_I2C oled(U8G2_R0, U8X8_PIN_NONE);
// SSD1306: replace constructor with U8G2_SSD1306_128X64_NONAME_F_HW_I2C.
WebServer localServer(80);
portMUX_TYPE faceMux = portMUX_INITIALIZER_UNLOCKED;
char cloudFace[16] = "Wi-Fi", localFace[16] = "Ready";
unsigned long overrideUntil = 0, lastFrame = 0;
String face = "Wi-Fi";
bool timeConfigured = false;

void publishCloud(const String &value)
{
    portENTER_CRITICAL(&faceMux);
    value.toCharArray(cloudFace, sizeof(cloudFace));
    portEXIT_CRITICAL(&faceMux);
}
void publishLocal(const String &value, unsigned long ms = 12000)
{
    portENTER_CRITICAL(&faceMux);
    value.toCharArray(localFace, sizeof(localFace));
    overrideUntil = millis() + ms;
    portEXIT_CRITICAL(&faceMux);
}
void drawEyes()
{
    unsigned long now = millis();
    if (lastFrame && now - lastFrame < 75)
        return;
    lastFrame = now;
    int h = 24, w = 29, y = 12, shift = 0;
    bool offline = (face == "Wi-Fi" || face == "Offline" || face == "Sync");
    if (face == "Listening" || face == "Surprised")
    {
        h = 35;
        y = 6;
    }
    if (face == "Thinking")
    {
        h = 16;
        shift = (now / 450) % 2 ? 6 : -3;
    }
    if (face == "Speaking" || face == "Music")
    {
        h = 17 + 5 * ((now / 120) % 4);
        y = 24 - h / 2;
    }
    if (face == "Happy")
    {
        h = 18;
        y = 12;
    }
    if (face == "Sad")
    {
        h = 14;
        y = 21;
    }
    if (face == "Sleep")
    {
        h = 4;
        y = 23;
    }
    if (offline)
    {
        shift = (int((now / 1700) % 3) - 1) * 4;
    }
    if ((face == "Ready" || offline) && now % 3300 < 150)
    {
        h = 4;
        y = 23;
    }
    oled.clearBuffer();
    const int xs[] = {22, 77};
    for (int x : xs)
    {
        oled.drawRBox(x + shift, y, w, h, h < 8 ? 2 : 6);
        if (face == "Listening")
        {
            oled.setDrawColor(0);
            oled.drawDisc(x + 15, y + 16, 5);
            oled.setDrawColor(1);
        }
        if (face == "Happy")
        {
            oled.setDrawColor(0);
            oled.drawDisc(x + 15, y + h + 3, 12);
            oled.setDrawColor(1);
        }
    }
    oled.setFont(u8g2_font_6x10_tf);
    String caption = face;
    if (face == "Wi-Fi")
        caption = "Connect Wi-Fi";
    if (face == "Offline")
        caption = "Offline mode";
    oled.drawStr((128 - oled.getStrWidth(caption.c_str())) / 2, 59, caption.c_str());
    oled.sendBuffer();
}
void wifiEvent(WiFiEvent_t event, WiFiEventInfo_t info)
{
    if (event == ARDUINO_EVENT_WIFI_STA_GOT_IP)
    {
        Serial.print("Wi-Fi connected. IP: ");
        Serial.println(WiFi.localIP());
    }
    else if (event == ARDUINO_EVENT_WIFI_STA_DISCONNECTED)
    {
        Serial.printf("Wi-Fi disconnected: %d\n", info.wifi_sta_disconnected.reason);
        publishCloud("Wi-Fi");
    }
}
void pollingTask(void *)
{
    unsigned long lastGood = millis(), syncStarted = 0;
    bool wasConnected = false;
    for (;;)
    {
        if (WiFi.status() != WL_CONNECTED)
        {
            publishCloud("Wi-Fi");
            wasConnected = false;
            vTaskDelay(pdMS_TO_TICKS(5000));
            continue;
        }
        if (!wasConnected)
        {
            syncStarted = millis();
            wasConnected = true;
        }
        if (!timeConfigured)
        {
            configTime(0, 0, "pool.ntp.org", "time.google.com");
            timeConfigured = true;
        }
        if (time(nullptr) < 1700000000)
        {
            publishCloud(millis() - syncStarted > 30000 ? "Offline" : "Sync");
            vTaskDelay(pdMS_TO_TICKS(2500));
            continue;
        }
        WiFiClientSecure tls;
        tls.setCACert(ROOT_CA);
        HTTPClient http;
        http.setConnectTimeout(10000);
        http.setTimeout(20000);
        bool ok = false;
        int code = 0;
        if (http.begin(tls, String(CLOUD_URL) + "/api/device/state"))
        {
            http.addHeader("X-Device-Token", DEVICE_TOKEN);
            code = http.GET();
            if (code == 200)
            {
                String v = http.getString();
                v.trim();
                if (v == "Ready" || v == "Listening" || v == "Thinking" || v == "Speaking" || v == "Music" || v == "Happy" || v == "Sad" || v == "Sleep" || v == "Surprised")
                {
                    publishCloud(v);
                    lastGood = millis();
                    ok = true;
                }
            }
            http.end();
        }
        if (!ok)
        {
            Serial.printf("Cloud HTTP: %d\n", code);
            if (code == 401)
                publishCloud("Token error");
            else if (millis() - lastGood > 15000)
                publishCloud("Offline");
        }
        vTaskDelay(pdMS_TO_TICKS(2500));
    }
}
String escaped(const String &s)
{
    String out;
    out.reserve(s.length() + 10);
    for (size_t i = 0; i < s.length(); i++)
    {
        char c = s[i];
        if (c == '"' || c == '\\')
        {
            out += '\\';
            out += c;
        }
        else if (c == '\n')
            out += "\\n";
        else if (c == '\r')
            out += "\\r";
        else if (c == '\t')
            out += "\\t";
        else if ((uint8_t)c >= 32)
            out += c;
    }
    return out;
}
String tr(const String &lang, const char *en, const char *hi, const char *mr)
{
    return String(lang == "mr-IN" ? mr : lang == "hi-IN" ? hi
                                                         : en);
}
bool fromOfflineAP()
{
    IPAddress ip = localServer.client().remoteIP();
    IPAddress ap = WiFi.softAPIP();
    return ip[0] == ap[0] && ip[1] == ap[1] && ip[2] == ap[2];
}
bool allowLocal()
{
    if (fromOfflineAP())
        return true;
    // LAN access requires an independent local password, NOT the cloud token.
    if (localServer.authenticate("jarvis", OFFLINE_AP_PASSWORD))
        return true;
    localServer.requestAuthentication();
    return false;
}
String cleanCommand(String q)
{
    q.trim();
    if (q.length() >= 6)
    {
        String prefix = q.substring(0, 6);
        prefix.toLowerCase();
        if (prefix == "jarvis")
        {
            q.remove(0, 6);
            q.trim();
            if (q.startsWith(","))
                q.remove(0, 1);
        }
    }
    q.trim();
    return q;
}
bool musicCommand(const String &q)
{
    String lower = q;
    lower.toLowerCase();
    return lower.startsWith("play ") || lower.indexOf("गाना बजाओ") >= 0 || lower.indexOf("गाना चलाओ") >= 0 || lower.indexOf("गाणं लाव") >= 0 || lower.indexOf("गाणे लाव") >= 0 || lower.indexOf("song laga") >= 0;
}
bool calculation(String q, String &result)
{
    q.toLowerCase();
    if (q.startsWith("calculate "))
        q.remove(0, 10);
    else if (q.startsWith("what is "))
        q.remove(0, 8);
    double a, b;
    char op, extra;
    if (sscanf(q.c_str(), " %lf %c %lf %c", &a, &op, &b, &extra) != 3)
        return false;
    double value = 0;
    if (op == '+')
        value = a + b;
    else if (op == '-')
        value = a - b;
    else if (op == '*')
        value = a * b;
    else if (op == '/')
    {
        if (b == 0)
        {
            result = "Cannot divide by zero.";
            return true;
        }
        value = a / b;
    }
    else
        return false;
    if (!isfinite(value))
        return false;
    result = String(value, 3);
    while (result.endsWith("0"))
        result.remove(result.length() - 1);
    if (result.endsWith("."))
        result.remove(result.length() - 1);
    return true;
}
bool cloudAsk(const String &q, const String &lang, String &reply)
{
    if (WiFi.status() != WL_CONNECTED || time(nullptr) < 1700000000)
        return false;
    WiFiClientSecure tls;
    tls.setCACert(ROOT_CA);
    HTTPClient http;
    http.setConnectTimeout(10000);
    http.setTimeout(45000);
    if (!http.begin(tls, String(CLOUD_URL) + "/api/device/ask"))
        return false;
    http.addHeader("X-Device-Token", DEVICE_TOKEN);
    http.addHeader("X-Language", lang);
    http.addHeader("Content-Type", "text/plain; charset=utf-8");
    int code = http.POST(q);
    if (code == 200)
        reply = http.getString();
    http.end();
    if (code != 200)
        Serial.printf("Device ask HTTP: %d\n", code);
    return code == 200 && reply.length() > 0;
}
void localAsk()
{
    if (!allowLocal())
        return;
    String q = cleanCommand(localServer.arg("text")), lang = localServer.arg("lang");
    if (lang != "hi-IN" && lang != "mr-IN")
        lang = "en-IN";
    if (!q.length() || q.length() > 500)
    {
        localServer.send(400, "application/json", "{\"reply\":\"Enter a short command\"}");
        return;
    }
    IntentResult model = predictIntent(q.c_str());
    String intent = model.label, reply, expression = "Speaking";
    bool handoff = false;
    if (musicCommand(q))
    {
        intent = "music";
        handoff = true;
        expression = "Ready";
        reply = tr(lang, "Online music needs internet. Open online Jarvis to play this song.", "गाने के लिए इंटरनेट चाहिए। ऑनलाइन जार्विस खोलें।", "गाण्यासाठी इंटरनेट लागेल. ऑनलाइन जार्विस उघड.");
    }
    else if (calculation(q, reply))
    {
        intent = "arithmetic";
    }
    else if (intent == "greet")
        reply = tr(lang, "Hello Atharva! How can I help?", "नमस्ते अथर्व! मैं आपकी क्या मदद करूँ?", "नमस्कार अथर्व! मी काय मदत करू?");
    else if (intent == "identity")
        reply = tr(lang, "I am Jarvis, running a small AI model on your ESP32.", "मैं जार्विस हूँ, ESP32 पर चल रहा हूँ।", "मी जार्विस, ESP32 वर चालणारा छोटा AI आहे.");
    else if (intent == "feeling")
    {
        reply = tr(lang, "I am doing great!", "मैं बढ़िया हूँ!", "मी मस्त आहे!");
        expression = "Happy";
    }
    else if (intent == "thanks")
    {
        reply = tr(lang, "You are welcome!", "आपका स्वागत है!", "काही हरकत नाही!");
        expression = "Happy";
    }
    else if (intent == "joke")
    {
        reply = tr(lang, "Why did the computer go to the doctor? It had a virus!", "कंप्यूटर डॉक्टर के पास क्यों गया? उसे वायरस हो गया था!", "कॉम्प्युटर डॉक्टरकडे का गेला? त्याला व्हायरस झाला होता!");
        expression = "Happy";
    }
    else if (intent == "fact")
        reply = tr(lang, "An octopus has three hearts.", "ऑक्टोपस के तीन दिल होते हैं।", "ऑक्टोपसला तीन हृदये असतात.");
    else if (intent == "time" || intent == "date")
    {
        reply = localServer.arg(intent);
        if (reply.length() > 120)
            reply = "";
        if (!reply.length())
            reply = tr(lang, "Clock unavailable.", "समय उपलब्ध नहीं है।", "वेळ उपलब्ध नाही.");
    }
    else if (intent == "help")
        reply = tr(lang, "I can greet, tell jokes or facts, show time or date, do simple arithmetic and change my eyes.", "मैं समय, तारीख, चुटकुले और आसान गणित बता सकता हूँ।", "मी वेळ, तारीख, विनोद, साधी गणिते आणि डोळ्यांचे भाव दाखवू शकतो.");
    else if (intent == "happy" || intent == "sad" || intent == "sleep" || intent == "wake" || intent == "surprise")
    {
        expression = intent == "happy" ? "Happy" : intent == "sad" ? "Sad"
                                               : intent == "sleep" ? "Sleep"
                                               : intent == "wake"  ? "Ready"
                                                                   : "Surprised";
        reply = expression;
    }
    else if (intent == "network")
        reply = WiFi.status() == WL_CONNECTED ? tr(lang, "Wi-Fi is connected. Internet availability is checked when needed.", "वाई-फाई जुड़ा है।", "वाय-फाय जोडलेला आहे.") : tr(lang, "Not connected. Please connect me to Wi-Fi.", "कृपया मुझे वाई-फाई से जोड़ें।", "कृपया मला वाय-फायशी कनेक्ट करा.");
    else
    {
        publishLocal("Thinking", 60000);
        if (cloudAsk(q, lang, reply))
            intent = "gemini";
        else
        {
            intent = "needs internet";
            expression = "Offline";
            handoff = true;
            reply = tr(lang, "This question needs Gemini. Connect to the internet or open online Jarvis.", "इसके लिए इंटरनेट और Gemini चाहिए।", "या प्रश्नासाठी इंटरनेट आणि Gemini लागेल.");
        }
    }
    publishLocal(expression);
    String response = "{\"reply\":\"" + escaped(reply) + "\",\"intent\":\"" + escaped(intent) + "\",\"score\":" + String(model.confidence, 3) + ",\"face\":\"" + expression + "\",\"handoff\":" + (handoff ? "true" : "false") + ",\"cloud\":\"" + escaped(CLOUD_URL) + "\"}";
    localServer.sendHeader("Cache-Control", "no-store");
    localServer.send(200, "application/json; charset=utf-8", response);
}
void localTask(void *)
{
    for (;;)
    {
        localServer.handleClient();
        vTaskDelay(pdMS_TO_TICKS(10));
    }
}
void setup()
{
    Serial.begin(115200);
    delay(1000);
    Wire.begin(8, 9);
    oled.begin();
    drawEyes();
    WiFi.onEvent(wifiEvent);
    WiFi.mode(WIFI_AP_STA);
    WiFi.setAutoReconnect(true);
    WiFi.setSleep(false);
    bool ap = WiFi.softAP("Jarvis-Offline", OFFLINE_AP_PASSWORD);
    if (ap)
    {
        Serial.print("Offline network: Jarvis-Offline at http://");
        Serial.println(WiFi.softAPIP());
    }
    else
        Serial.println("Offline AP failed: check password length (8 to 63).");
    WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
    localServer.on("/", HTTP_GET, []
                   {if(allowLocal())localServer.send_P(200,"text/html; charset=utf-8",LOCAL_PAGE); });
    localServer.on("/ask", HTTP_POST, localAsk);
    localServer.begin();
    if (xTaskCreate(localTask, "Local AI", 16384, nullptr, 1, nullptr) != pdPASS)
        Serial.println("Local task failed");
    if (xTaskCreate(pollingTask, "Cloud state", 16384, nullptr, 1, nullptr) != pdPASS)
        publishCloud("Task error");
    Serial.println("Jarvis AI ready. Local model: 115 labeled examples.");
}
void loop()
{
    char copy[16];
    unsigned long now = millis();
    portENTER_CRITICAL(&faceMux);
    bool active = overrideUntil && (int32_t)(overrideUntil - now) > 0;
    memcpy(copy, active ? localFace : cloudFace, sizeof(copy));
    portEXIT_CRITICAL(&faceMux);
    if (face != copy)
    {
        face = copy;
        lastFrame = 0;
    }
    drawEyes();
    delay(10);
}
