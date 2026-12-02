import os
import tempfile
import unittest
from types import SimpleNamespace
from pathlib import Path
from unittest.mock import patch

from backend.models import ARTIFACTS, Provisioner
from backend.storage import Storage


class StorageTests(unittest.TestCase):
    def test_persistence_and_deletion_by_kind(self):
        with tempfile.TemporaryDirectory() as folder:
            store = Storage(Path(folder))
            store.put("voices", {"id": "test", "name": "آزمایش"})
            store.put("history", {"id": "test", "text": "سلام"})
            reopened = Storage(Path(folder))
            self.assertEqual(reopened.get("history", "test")["text"], "سلام")
            reopened.delete("history", "test")
            self.assertIsNone(reopened.get("history", "test"))
            self.assertEqual(reopened.get("voices", "test")["name"], "آزمایش")

    def test_model_rejects_partial_and_missing_weights(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)
            model = Provisioner(path)
            name = next(iter(ARTIFACTS))
            (path / name).write_bytes(b"unfinished")
            model.validate()
            self.assertFalse(model.status()["ready"])
            self.assertIn(name, model.status()["missing"])


class RuntimeDetailsTests(unittest.TestCase):
    def test_estimates_follow_operating_system(self):
        from backend.runtime import installation_details
        for system, machine, expected in (
            ("Darwin", "arm64", [250, 400]),
            ("Windows", "AMD64", [400, 600]),
            ("Linux", "x86_64", None),
        ):
            with self.subTest(system=system), patch("platform.system", return_value=system), \
                    patch("platform.machine", return_value=machine):
                details = installation_details()
                estimate = details["estimate"]
                self.assertEqual(estimate and estimate["download_mb"], expected)
                self.assertIn("torch==2.6.0", details["packages"])


class ApiTests(unittest.TestCase):
    def setUp(self):
        from fastapi.testclient import TestClient
        from backend.app import create_app
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        with patch.dict(os.environ, {"PVS_DATA_DIR": self.temp.name}):
            self.client = TestClient(create_app(), base_url="http://127.0.0.1:8000")
        self.addCleanup(self.client.close)
        status = self.client.get("/api/status")
        self.assertEqual(status.status_code, 200)
        self.headers = {"x-studio-token": status.json()["token"]}

    def test_health_and_origin_guard(self):
        self.assertEqual(self.client.get("/api/health").json()["app"], "persian-voice-studio")
        self.assertEqual(self.client.get("/api/status", headers={"Origin": "https://example.com"}).status_code, 403)
        self.assertEqual(self.client.get("/api/status", headers={"Host": "example.com"}).status_code, 400)
        self.assertEqual(self.client.post("/api/model/cancel").status_code, 403)

    def test_request_limits_apply_before_audio_parsing(self):
        response = self.client.post("/api/voices", headers={**self.headers, "Content-Length": str(27 * 1024 * 1024)})
        self.assertEqual(response.status_code, 413)
        response = self.client.post("/api/generate", headers={**self.headers, "Transfer-Encoding": "chunked"})
        self.assertEqual(response.status_code, 411)

    def test_generation_requires_setup(self):
        self.assertEqual(self.client.post("/api/generate", headers=self.headers, json={"text": "سلام"}).status_code, 409)
        self.assertEqual(self.client.post("/api/generate", headers=self.headers, json={"text": " "}).status_code, 422)
        self.assertEqual(self.client.get("/api/history").json(), [])

    def test_startup_waits_for_both_checks(self):
        from fastapi.testclient import TestClient
        from backend.app import create_app
        runtime = SimpleNamespace(job={"state": "checking"})
        model = {"ready": False, "job": {"state": "validate"}}
        with patch.dict(os.environ, {"PVS_DATA_DIR": self.temp.name}), \
                patch("backend.app.Runtime", return_value=runtime), \
                patch.object(Provisioner, "status", return_value=model):
            client = TestClient(create_app(), base_url="http://127.0.0.1:8000")
            self.addCleanup(client.close)
            self.assertIsNone(client.get("/api/status").json()["startup_page"])
            runtime.job = {"state": "ready"}
            self.assertIsNone(client.get("/api/status").json()["startup_page"])
            model["job"]["state"] = "done"
            self.assertEqual(client.get("/api/status").json()["startup_page"], "setup")
            model["ready"] = True
            self.assertEqual(client.get("/api/status").json()["startup_page"], "studio")
            runtime.job = {"state": "missing"}
            self.assertEqual(client.get("/api/status").json()["startup_page"], "setup")

    def test_settings_round_trip(self):
        payload = {"language": "en", "theme": "light", "device": "cpu"}
        self.assertEqual(self.client.put("/api/preferences", headers=self.headers, json=payload).status_code, 200)
        self.assertEqual(self.client.get("/api/status").json()["preferences"]["language"], "en")

    def test_production_frontend(self):
        if not Path("frontend/dist/index.html").exists():
            self.skipTest("Production assets are not present")
        response = self.client.get("/")
        self.assertIn("<title>واجین – استودیوی هوشمند گفتار فارسی</title>", response.text)
        self.assertIn('name="application-name" content="Vajin"', response.text)
        self.assertIn("frame-ancestors 'none'", response.headers["Content-Security-Policy"])
        self.assertIn("media-src 'self' blob:", response.headers["Content-Security-Policy"])
        self.assertEqual(self.client.get("/openapi.json").json()["info"]["title"], "Vajin – Persian AI Voice Studio")
