"""Personal Jarvis cloud backend. Audio is played by the phone browser."""
import asyncio
import base64
import datetime
import hmac
import os
import secrets
import subprocess
import threading
import time
from functools import wraps
from pathlib import Path
from urllib.parse import urlsplit

from dotenv import load_dotenv
from flask import Flask, Response, jsonify, request, send_from_directory, session

load_dotenv()
ROOT = Path(__file__).resolve().parent
PHONE_TOKEN = os.getenv("PHONE_TOKEN", "")
DEVICE_TOKEN = os.getenv("DEVICE_TOKEN", "")
MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
VOICE = os.getenv("TTS_VOICE", "en-IN-NeerjaNeural")
LOCAL = os.getenv("LOCAL_DEV") == "1"
app = Flask(__name__, static_folder=None)
app.secret_key = os.getenv("APP_SECRET") or PHONE_TOKEN or secrets.token_hex(32)
app.config.update(MAX_CONTENT_LENGTH=16384, SESSION_COOKIE_HTTPONLY=True,
                  SESSION_COOKIE_SECURE=not LOCAL, SESSION_COOKIE_SAMESITE="Strict",
                  PERMANENT_SESSION_LIFETIME=datetime.timedelta(days=7))

lock = threading.RLock()
ask_lock = threading.Lock()
stream_slot = threading.BoundedSemaphore(2)
search_slot = threading.BoundedSemaphore(1)
history = []
face = "Ready"
face_until = 0
tickets = {}
FACES = {"Ready", "Listening", "Thinking", "Speaking", "Music"}


def matches(actual, expected):
    return bool(expected and len(expected) >= 24 and hmac.compare_digest(
        str(actual).encode(), expected.encode()))


def authenticated(fn):
    @wraps(fn)
    def wrapped(*args, **kwargs):
        if not session.get("authenticated"):
            return jsonify(error="Sign in first"), 401
        return fn(*args, **kwargs)
    return wrapped


def obj():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        raise ValueError("Expected JSON object")
    return data


def set_face(value):
    global face, face_until
    if value not in FACES:
        raise ValueError("Invalid face")
    with lock:
        face, face_until = value, time.monotonic() + 75


@app.errorhandler(ValueError)
def bad_input(error):
    return jsonify(error=str(error)), 400


@app.after_request
def protect(response):
    response.headers["Cache-Control"] = "no-store"
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["X-Frame-Options"] = "DENY"
    return response


@app.get("/")
def index():
    return send_from_directory(ROOT, "index.html")


@app.get("/health")
def health():
    return jsonify(ok=True)


@app.post("/api/login")
def login():
    if not PHONE_TOKEN or len(PHONE_TOKEN) < 24:
        return jsonify(error="Configure PHONE_TOKEN on the server (at least 24 characters)."), 503
    if not matches(obj().get("token", ""), PHONE_TOKEN):
        return jsonify(error="Incorrect access token"), 401
    session.clear()
    session["authenticated"] = True
    session.permanent = True
    return jsonify(ok=True)


@app.get("/api/session")
def current_session():
    return jsonify(authenticated=bool(session.get("authenticated")))


@app.post("/api/logout")
@authenticated
def logout():
    session.clear()
    set_face("Ready")
    return jsonify(ok=True)


@app.post("/api/state")
@authenticated
def state():
    set_face(str(obj().get("face", "")))
    return jsonify(ok=True)


@app.get("/api/device/state")
def device_state():
    # ESP32 makes outbound HTTPS requests. No port forwarding or LAN access.
    if not matches(request.headers.get("X-Device-Token", ""), DEVICE_TOKEN):
        return Response("Unauthorized", status=401, mimetype="text/plain")
    with lock:
        current = face if time.monotonic() < face_until else "Ready"
    return Response(current, mimetype="text/plain")


def gemini_reply(text, language):
    from google import genai
    from google.genai import types
    key = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
    if not key:
        raise RuntimeError("Gemini key has not been configured")
    client = genai.Client(api_key=key)
    try:
        with lock:
            context = history[-16:] + [types.Content(role="user", parts=[types.Part(text=text)])]
        lang = {"hi-IN": "Hindi", "mr-IN": "Marathi", "en-IN": "English"}.get(language, "English")
        result = client.models.generate_content(
            model=MODEL, contents=context,
            config=types.GenerateContentConfig(
                system_instruction=f"You are Jarvis, a friendly voice assistant. Answer in {lang} or the user's language. Keep answers short, conversational, and suitable for speech; no markdown or URLs. Do not claim device actions you cannot perform.",
                max_output_tokens=768,
            ),
        )
        reply = (result.text or "").strip()
        if not reply:
            raise RuntimeError("Gemini returned no response")
        with lock:
            history[:] = context + [types.Content(role="model", parts=[types.Part(text=reply)])]
        return reply
    finally:
        client.close()


async def speech_mp3(text, language):
    import edge_tts
    voice = {"hi-IN": os.getenv("TTS_HINDI", "hi-IN-SwaraNeural"),
             "mr-IN": os.getenv("TTS_MARATHI", "mr-IN-AarohiNeural")}.get(language, VOICE)
    data = bytearray()
    async for chunk in edge_tts.Communicate(text, voice).stream():
        if chunk["type"] == "audio":
            data.extend(chunk["data"])
        if len(data) > 4_000_000:
            raise RuntimeError("Speech is too long")
    if not data:
        raise RuntimeError("No speech audio")
    return bytes(data)


@app.post("/api/ask")
@authenticated
def ask():
    data = obj()
    text = str(data.get("text", "")).strip()
    language = str(data.get("language", "en-IN"))
    if not text or len(text) > 1500:
        raise ValueError("Enter 1 to 1500 characters")
    if not ask_lock.acquire(blocking=False):
        return jsonify(error="Jarvis is busy"), 429
    set_face("Thinking")
    try:
        reply = gemini_reply(text, language)
        try:
            raw = asyncio.run(asyncio.wait_for(speech_mp3(reply, language), timeout=30))
            return jsonify(reply=reply, audio=base64.b64encode(raw).decode())
        except Exception as exc:
            app.logger.warning("Speech synthesis failed: %s", type(exc).__name__)
            return jsonify(reply=reply, audio=None, warning="Cloud TTS unavailable; try browser speech.")
    except Exception as exc:
        app.logger.warning("Gemini error: %s", type(exc).__name__)
        return jsonify(error="AI request failed. Check Gemini key, model and quota in cloud logs."), 502
    finally:
        ask_lock.release()
        set_face("Ready")


@app.post("/api/reset")
@authenticated
def reset():
    if not ask_lock.acquire(blocking=False):
        return jsonify(error="Jarvis is busy"), 429
    try:
        with lock:
            history.clear()
    finally:
        ask_lock.release()
    return jsonify(ok=True)


def resolve_track(query):
    import yt_dlp
    # Resolve only search results, not arbitrary user-provided stream URLs.
    # Use only recordings for which this playback method is permitted.
    opts = dict(format="bestaudio[protocol^=http]/bestaudio/best", quiet=True,
                no_warnings=True, noplaylist=True, skip_download=True,
                socket_timeout=10, retries=1, extractor_retries=1, ignoreerrors=True)
    with yt_dlp.YoutubeDL(opts) as ydl:
        result = ydl.extract_info("ytsearch2:" + query, download=False)
    for song in (result or {}).get("entries") or []:
        if not song or song.get("is_live") or not song.get("url"):
            continue
        url = song["url"]
        if urlsplit(url).scheme != "https":
            continue
        return dict(title=song.get("title", query), url=url,
                    duration=song.get("duration"), headers=song.get("http_headers") or {})
    raise RuntimeError("No playable result")


@app.post("/api/music/search")
@authenticated
def music_search():
    query = str(obj().get("query", "")).strip()
    if not query or len(query) > 250:
        raise ValueError("Enter a song or artist (up to 250 characters)")
    if not search_slot.acquire(blocking=False):
        return jsonify(error="Another music search is running"), 429
    try:
        song = resolve_track(query)
        ticket = secrets.token_urlsafe(24)
        with lock:
            now = time.monotonic()
            for key in list(tickets):
                if tickets[key][0] <= now:
                    del tickets[key]
            while len(tickets) >= 24:
                del tickets[next(iter(tickets))]
            tickets[ticket] = (now + 1800, song)
        return jsonify(title=song["title"], duration=song["duration"],
                       url="/api/music/stream/" + ticket)
    except Exception as exc:
        app.logger.warning("Music lookup failed: %s", type(exc).__name__)
        return jsonify(error="No playable online audio found. Try another authorized recording."), 502
    finally:
        search_slot.release()


@app.get("/api/music/stream/<ticket>")
@authenticated
def stream_music(ticket):
    with lock:
        record = tickets.get(ticket)
    if not record or record[0] <= time.monotonic():
        return jsonify(error="Music link expired; search again"), 410
    if not stream_slot.acquire(blocking=False):
        return jsonify(error="Too many streams; stop another track"), 429
    song = record[1]
    process = None
    try:
        import imageio_ffmpeg
        args = [imageio_ffmpeg.get_ffmpeg_exe(), "-nostdin", "-loglevel", "error",
                "-rw_timeout", "15000000"]
        headers = "".join(f"{k}: {v}\r\n" for k, v in song["headers"].items()
                          if not any(c in str(k)+str(v) for c in "\r\n"))
        if headers:
            args += ["-headers", headers]
        args += ["-i", song["url"], "-vn", "-sn", "-dn", "-t", "600",
                 "-ar", "44100", "-ac", "2", "-b:a", "128k", "-f", "mp3", "pipe:1"]
        process = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
        initial = process.stdout.read(4096)
        if not initial:
            raise RuntimeError("Empty audio stream")
    except Exception:
        if process:
            process.kill()
            process.wait()
            process.stdout.close()
        stream_slot.release()
        return jsonify(error="Online audio could not be decoded"), 502
    # Register cleanup even if the response is closed before iteration starts.
    cleaned = False
    def cleanup():
        nonlocal cleaned
        if cleaned:
            return
        cleaned = True
        try:
            if process.poll() is None:
                process.kill()
            process.wait()
            process.stdout.close()
        finally:
            stream_slot.release()
    def generate():
        try:
            yield initial
            while True:
                block = process.stdout.read(16384)
                if not block:
                    break
                yield block
        finally:
            cleanup()
    response = Response(generate(), mimetype="audio/mpeg")
    response.call_on_close(cleanup)
    return response


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=int(os.getenv("PORT", "8000")), threaded=True)
