import sys
import unittest
from pathlib import Path
from flask import Flask
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from remote_auth import configure_remote


class RemoteAuthTests(unittest.TestCase):
    TOKEN = "test_only_012345678901234567890123456789"

    def test_cloud_mode_fails_closed_without_token(self):
        with self.assertRaises(RuntimeError):
            configure_remote(Flask(__name__), {"DUB_REMOTE": "1"})

    def test_token_protects_health_uploads_and_video_paths(self):
        app = Flask(__name__)
        configure_remote(app, {"DUB_REMOTE": "1", "DUB_API_TOKEN": self.TOKEN})
        client = app.test_client()
        for route in ["/api/upload", "/api/file/test/output/video.mp4", "/api/remote/health"]:
            self.assertEqual(client.get(route).status_code, 401)
        self.assertEqual(client.get("/api/remote/health?token="+self.TOKEN).status_code, 401)
        response = client.get("/api/remote/health", headers={"Authorization": "Bearer "+self.TOKEN})
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.json["authenticated"])
        self.assertNotIn(self.TOKEN, response.get_data(as_text=True))

    def test_port_page_shows_url_and_token_until_the_app_connects(self):
        app = Flask(__name__)
        configure_remote(app, {"DUB_REMOTE": "1", "DUB_API_TOKEN": self.TOKEN})
        client = app.test_client()
        page = client.get("/", headers={"X-Forwarded-Host": "abc123-5000.proxy.runpod.net"})
        self.assertEqual(page.status_code, 200)
        text = page.get_data(as_text=True)
        self.assertIn("https://abc123-5000.proxy.runpod.net", text)
        self.assertIn(self.TOKEN, text)
        self.assertEqual(page.headers["Cache-Control"], "no-store")
        self.assertEqual(client.post("/").status_code, 401)
        client.get("/api/remote/health", headers={"Authorization": "Bearer "+self.TOKEN})
        hidden = client.get("/").get_data(as_text=True)
        self.assertNotIn(self.TOKEN, hidden)
        self.assertIn("CHAVE DO LUMINADUB", hidden)

    def test_port_page_hides_token_after_an_hour_and_escapes_host(self):
        now = [0.0]
        app = Flask(__name__)
        configure_remote(app, {"DUB_REMOTE": "1", "DUB_API_TOKEN": self.TOKEN}, clock=lambda: now[0])
        client = app.test_client()
        evil = client.get("/", headers={"X-Forwarded-Host": "<script>x</script>"}).get_data(as_text=True)
        self.assertNotIn("<script>x", evil)
        now[0] = 3601
        self.assertNotIn(self.TOKEN, client.get("/").get_data(as_text=True))

    def test_local_mode_does_not_require_cloud_credentials(self):
        app = Flask(__name__)
        configure_remote(app, {})
        self.assertEqual(app.test_client().get("/missing").status_code, 404)
