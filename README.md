# JARVIS CLOUD — Laptop-free ESP32-S3 assistant

Your phone handles speech recognition and plays audio through its paired
Bluetooth speaker. The cloud backend calls Gemini, synthesizes speech and
streams permitted online recordings. The ESP32-S3 connects to the cloud to
receive face states over authenticated HTTPS. It no longer handles I2S sound.

## What's included

- server.py: Flask backend, private login, Gemini, Edge TTS, music search/stream, ESP32 state.
- index.html: mobile voice and music controller with native audio playback.
- requirements.txt, render.yaml: deployment configuration.
- firmware/JarvisCloud/JarvisCloud.ino: ESP32-S3 firmware, existing OLED eyes.
- firmware/JarvisCloud/config.example.h: Wi-Fi and cloud token template.
- make_ca_header.py: get your cloud HTTPS trust anchor (Python 3.13+).
- test_server.py: offline tests using mocked AI/TTS and music search.

## 1. Deploy the backend

The cloud project is not already deployed. Use your Render and GitHub
accounts. A Windows laptop is useful for this one-time setup only.

1. Extract the ZIP into a new folder. Create a **private** GitHub repo and
   upload the project files, including index.html, server.py, requirements.txt
   and render.yaml. Do not upload real .env or firmware config.h files.
2. Open https://dashboard.render.com and choose New > Web Service. Connect
   the repo. Choose Python and set:
   - Build command: `pip install -r requirements.txt`
   - Start command: `gunicorn --workers 1 --threads 8 --timeout 120 --bind 0.0.0.0:$PORT server:app`
   - Health check: /health
   - One instance, one worker: this personal prototype keeps eye state and
     conversation history in memory, not a database.
3. In Render Environment, add GEMINI_API_KEY (your actual key), GEMINI_MODEL
   (use the model available for your key), PHONE_TOKEN, DEVICE_TOKEN and
   APP_SECRET. Generate THREE DIFFERENT random secrets with PowerShell:

   ```powershell
   python -c "import secrets; print(secrets.token_hex(32)); print(secrets.token_hex(32)); print(secrets.token_hex(32))"
   ```

   Assign the lines respectively to PHONE_TOKEN, DEVICE_TOKEN and APP_SECRET.
   Keep them private. Do **not** set LOCAL_DEV on Render.
4. Deploy and open the generated HTTPS URL on your phone. Check /health
   returns {"ok":true}. Sign in using PHONE_TOKEN.
5. On your phone, pair the Bluetooth speaker and choose it as media output.
   Tap Speak to Jarvis or type a question. If the browser blocks autoplay,
   tap Play/Resume in the audio panel. Use a Chrome/Android browser that
   supports Web Speech recognition. Typed commands work without recognition.

Render free services may sleep/restart, have bandwidth limits and restrict
external traffic. For reliable always-on use, choose paid hosting if needed.
AI provider pricing/quotas still apply. Keep secrets out of code and screenshots.
This is a single-owner prototype, not a multi-user production service.

## 2. Flash ESP32-S3

Use Arduino IDE with the ESP32 3.x board core and U8g2 library.
Keep OLED wiring: SDA GPIO 8, SCL GPIO 9, VCC 3.3 V, GND GND.
Use SH1106 constructor by default or switch to SSD1306 if that is your OLED.
The MAX98357A is no longer necessary. Disconnect its power before removing it.

1. From the extracted project directory, run (substitute your live URL):

   ```powershell
   python -m pip install certifi
   python make_ca_header.py https://YOUR-SERVICE.onrender.com
   ```

   This requires Python 3.13+ and produces firmware/JarvisCloud/ca_cert.h.
   It verifies the real server TLS certificate rather than disabling
   certificate verification. Regenerate/reflash if your host changes CAs.
2. Copy firmware/JarvisCloud/config.example.h to config.h in the same folder.
   Set WIFI_SSID and WIFI_PASSWORD to a home Wi-Fi network or your phone's
   hotspot, NOT your laptop hotspot. Set CLOUD_URL to the deployed HTTPS
   origin without a trailing slash. Set DEVICE_TOKEN to the device secret
   from Render (different from PHONE_TOKEN).
3. Open firmware/JarvisCloud/JarvisCloud.ino in Arduino IDE. Select your
   ESP32-S3 board and COM port, then upload. Keep the ESP32 powered via a
   USB adapter or power bank after disconnecting the laptop.
4. Arduino Serial Monitor at 115200 reports HTTP errors. If OLED shows:
   Wi-Fi = not connected; Sync = waiting for NTP; Token error = wrong device
   secret; Offline = cannot contact HTTPS server. Ready = working.

No local ESP32 IP is required, and no router port forwarding is used.
Phone and ESP32 may use separate internet connections. ESP32 polls the cloud
about every 2.5 seconds, so animations are approximate, not audio synchronized.

## 3. Voice/music examples

- Jarvis, what is AI?
- Jarvis, play Kesariya
- Play Gulabi Sadi
- Play Believer
- गुलाबी साडी गाणं लाव
- Add Shape of You to queue
- Pause music / Resume music / Stop music
- Next song / Previous song
- Repeat this song / Repeat all / Repeat off
- Shuffle on / Shuffle off
- Set volume to 50 percent / Mute / Unmute
- Now playing / Show queue / Clear queue

Music uses a streamed MP3 response, not a local downloaded song collection.
The browser handles media playback. Music controls apply to that phone.
Pause may continue buffering. Full seeking/range requests are not supported.
Each stream is capped at 10 minutes. Queue stores search terms in the open
page and is lost when the page reloads. Next song requires a queued track.
Artist queries choose a matching result rather than an automatic playlist.
A microphone button pauses music to reduce echo. This version does not
listen continuously in the background or after the browser is closed. Tap
the mic before each command, or type. iOS/browser restrictions may require
manual Play and hardware volume controls, and some browsers may not handle
streaming MP3 responses. Android Chrome is the suggested first test.

The music search uses yt-dlp and FFmpeg for supported authorized sources.
It is not an official commercial music service. Cloud IPs and provider
restrictions can prevent song playback; every commercial track is not
guaranteed. Only stream recordings you are permitted to use. Skip ads reports
unsupported; no ad-blocking or DRM bypass is implemented. TTS falls back to
browser speech synthesis if Edge TTS fails.

## 4. Local developer test (optional)

Install dependencies, copy .env.example to .env, fill in values and set
LOCAL_DEV=1 only for local testing. Start `python server.py`. Visit
http://127.0.0.1:8000 on the same PC to test typing. Do not make LOCAL_DEV
public; production uses HTTPS and secure session cookies.
Run `python -m unittest -v test_server.py` for offline mocked API tests.

Live cloud deployment, Bluetooth audio on your phone, and Arduino hardware
must be verified on your devices; no provider accounts or device access
are included in this code package.
