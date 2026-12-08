"""Offline API tests. pip install -r requirements.txt; python -m unittest -v"""
import os
import unittest
from unittest.mock import patch, AsyncMock

os.environ.update(PHONE_TOKEN="p"*40, DEVICE_TOKEN="d"*40, APP_SECRET="s"*40, LOCAL_DEV="1")
import server


class ApiTests(unittest.TestCase):
    def setUp(self):
        server.app.config.update(TESTING=True)
        self.client = server.app.test_client()
        server.set_face("Ready")

    def login(self):
        self.assertEqual(self.client.post("/api/login",json={"token":"p"*40}).status_code,200)

    def test_authentication(self):
        self.assertEqual(self.client.post("/api/ask",json={"text":"hi"}).status_code,401)
        self.assertEqual(self.client.post("/api/login",json={"token":"wrong"}).status_code,401)
        self.login()
        self.assertTrue(self.client.get("/api/session").json["authenticated"])
        self.assertEqual(self.client.post("/api/logout",json={}).status_code,200)
        self.assertFalse(self.client.get("/api/session").json["authenticated"])

    def test_eyes(self):
        self.login()
        self.assertEqual(self.client.post("/api/state",json={"face":"Music"}).status_code,200)
        self.assertEqual(self.client.get("/api/device/state").status_code,401)
        self.assertEqual(self.client.get("/api/device/state",headers={"X-Device-Token":"d"*40}).data,b"Music")
        self.assertEqual(self.client.post("/api/state",json={"face":"invalid"}).status_code,400)

    def test_mocked_speech(self):
        self.login()
        with patch.object(server,"gemini_reply",return_value="Hello"), patch.object(server,"speech_mp3",new=AsyncMock(return_value=b"mp3")):
            result=self.client.post("/api/ask",json={"text":"hello","language":"en-IN"})
        self.assertEqual(result.status_code,200)
        self.assertEqual(result.json,{"reply":"Hello","audio":"bXAz"})

    def test_mocked_music_search(self):
        self.login()
        with patch.object(server,"resolve_track",return_value={"title":"Test","url":"https://example.invalid/audio","duration":100,"headers":{}}):
            result=self.client.post("/api/music/search",json={"query":"Test"})
        self.assertEqual(result.status_code,200)
        self.assertTrue(result.json["url"].startswith("/api/music/stream/"))
        self.assertEqual(self.client.get("/api/music/stream/no-ticket").status_code,410)

    def test_input(self):
        self.login()
        self.assertEqual(self.client.post("/api/ask",json={"text":""}).status_code,400)
        self.assertEqual(self.client.post("/api/music/search",json={"query":""}).status_code,400)

if __name__ == "__main__":
    unittest.main()
