"""Personal Jarvis cloud backend. Audio is played by the phone browser."""
import asyncio
import base64
import datetime
import hmac
import os
import secrets
import json
import html
import re
import threading
import time
from functools import wraps
from pathlib import Path
from urllib.parse import urlsplit, parse_qs, urlencode
from urllib.request import urlopen
from urllib.error import HTTPError, URLError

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
search_slot = threading.BoundedSemaphore(1)
history = []
face = "Ready"
face_until = 0
FACES = {"Ready", "Listening", "Thinking", "Speaking", "Music", "Happy", "Sad", "Sleep", "Surprised"}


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
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["X-Frame-Options"] = "DENY"
    return response


@app.get("/")
def index():
    return send_from_directory(ROOT, "index.html")


@app.get("/agent.js")
@app.get("/sw.js")
def public_script():
    return send_from_directory(ROOT, request.path.lstrip("/"))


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
            history[:] = (context + [types.Content(role="model", parts=[types.Part(text=reply)])])[-16:]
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


@app.post("/api/device/ask")
def device_ask():
    """ESP32-only text handoff. No API keys leave the cloud."""
    if not matches(request.headers.get("X-Device-Token", ""), DEVICE_TOKEN):
        return Response("Unauthorized", status=401, mimetype="text/plain")
    text = request.get_data(as_text=True).strip()
    language = request.headers.get("X-Language", "en-IN")
    if not text or len(text) > 500:
        return Response("Enter up to 500 characters.", status=400, mimetype="text/plain")
    if not ask_lock.acquire(blocking=False):
        return Response("Jarvis is busy. Try again.", status=429, mimetype="text/plain")
    set_face("Thinking")
    try:
        return Response(gemini_reply(text, language), mimetype="text/plain")
    except Exception as exc:
        app.logger.warning("Device Gemini error: %s", type(exc).__name__)
        return Response("Gemini is unavailable. Check internet, model or quota.", status=502, mimetype="text/plain")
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


VIDEO_ID = re.compile(r"^[A-Za-z0-9_-]{11}$")


def youtube_id(text):
    """Only recognize standard YouTube video URLs, never fetch arbitrary URLs."""
    parsed = urlsplit(text)
    if parsed.scheme not in ("https", "http"):
        return None
    host = parsed.hostname or ""
    if host == "youtu.be":
        value = parsed.path.strip("/")
    elif host in ("youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com"):
        if parsed.path == "/watch":
            value = parse_qs(parsed.query).get("v", [""])[0]
        elif parsed.path.startswith(("/shorts/", "/embed/")):
            value = parsed.path.split("/")[2]
        else:
            value = ""
    else:
        value = ""
    return value if VIDEO_ID.fullmatch(value) else None


def search_tracks(query, language):
    video = youtube_id(query)
    if video:
        return [{"id": video, "title": "YouTube video"}]
    key = os.getenv("YOUTUBE_API_KEY", "").strip()
    if not key:
        raise RuntimeError("Music search needs YOUTUBE_API_KEY. Use Open in YouTube for now.")
    params = urlencode({
        "part": "snippet", "type": "video", "q": query,
        "videoEmbeddable": "true", "videoSyndicated": "true",
        "maxResults": 5, "regionCode": "IN", "key": key,
        "relevanceLanguage": {"mr-IN": "mr", "hi-IN": "hi"}.get(language, "en"),
    })
    try:
        with urlopen("https://www.googleapis.com/youtube/v3/search?" + params, timeout=12) as response:
            result = json.load(response)
    except HTTPError as exc:
        app.logger.warning("YouTube search HTTP %s", exc.code)
        raise RuntimeError("YouTube search is unavailable. Check API enablement, key or quota.") from None
    except (URLError, TimeoutError, ValueError):
        raise RuntimeError("YouTube search is temporarily unavailable.") from None
    tracks = []
    for item in result.get("items", []):
        id_ = item.get("id", {}).get("videoId", "")
        title = item.get("snippet", {}).get("title", "")
        if VIDEO_ID.fullmatch(id_) and title:
            tracks.append({"id": id_, "title": html.unescape(title)})
    return tracks


@app.post("/api/music/search")
@authenticated
def music_search():
    data = obj()
    query = str(data.get("query", "")).strip()
    if not query or len(query) > 250:
        raise ValueError("Enter a song or artist (up to 250 characters)")
    if not search_slot.acquire(blocking=False):
        return jsonify(error="Another music search is running"), 429
    try:
        tracks = search_tracks(query, str(data.get("language", "en-IN")))
        if not tracks:
            return jsonify(error="No embeddable videos found. Try a different title or Open in YouTube."), 404
        return jsonify(tracks=tracks)
    except RuntimeError as exc:
        return jsonify(error=str(exc)), 503
    finally:
        search_slot.release()

if __name__ == "__main__":
    app.run(host="127.0.0.1", port=int(os.getenv("PORT", "8000")), threaded=True)
