import hashlib
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from backend.models import Provisioner


class Response(io.BytesIO):
    def __init__(self, body, status, headers):
        super().__init__(body)
        self.status = status
        self.headers = headers


class DownloadResumeTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name)
        self.checkpoint = b"checkpoint bytes"
        self.vocoder = b"vocoder bytes from the origin"
        self.artifacts = {
            name: ("publisher/model", "revision", len(body), hashlib.sha256(body).hexdigest())
            for name, body in (("checkpoint", self.checkpoint), ("vocoder", self.vocoder))
        }
        patcher = patch("backend.models.ARTIFACTS", self.artifacts)
        patcher.start()
        self.addCleanup(patcher.stop)
        (self.path / "checkpoint").write_bytes(self.checkpoint)

    def test_interrupted_download_resumes_after_restart_and_counts_both_files(self):
        cutoff = 8
        model = Provisioner(self.path)
        first = Response(self.vocoder[:cutoff], 200, {"Content-Length": str(len(self.vocoder))})
        with patch("backend.models.urlopen", return_value=first):
            model._run("install", None)
        self.assertEqual(model.job["state"], "error")
        self.assertEqual((self.path / "vocoder.part").read_bytes(), self.vocoder[:cutoff])
        resumed = Provisioner(self.path)
        resumed.validate()
        total = len(self.checkpoint) + len(self.vocoder)
        self.assertEqual(resumed.status()["download_progress"],
                         {"saved": len(self.checkpoint) + cutoff, "total": total})
        self.assertEqual(resumed._known_size("vocoder"), len(self.vocoder))
        partial = Response(self.vocoder[cutoff:], 206, {
            "Content-Range": f"bytes {cutoff}-{len(self.vocoder) - 1}/{len(self.vocoder)}",
        })
        with patch("backend.models.urlopen", return_value=partial) as get:
            resumed._run("install", None)
        self.assertEqual(get.call_args.args[0].get_header("Range"), f"bytes={cutoff}-")
        self.assertTrue(resumed.status()["ready"])
        self.assertEqual(resumed.status()["download_progress"], {"saved": total, "total": total})
        self.assertEqual((self.path / "vocoder").read_bytes(), self.vocoder)
        self.assertFalse((self.path / "vocoder.part").exists())

    def test_full_response_preserves_existing_prefix_and_appends_new_bytes(self):
        prefix = self.vocoder[:9]
        partial = self.path / "vocoder.part"
        partial.write_bytes(prefix)
        model = Provisioner(self.path)
        # Server ignores Range, then drops the connection after serving new bytes.
        interrupted = Response(self.vocoder[:15], 200, {"Content-Length": str(len(self.vocoder))})
        with patch("backend.models.urlopen", return_value=interrupted):
            model._run("install", None)
        self.assertEqual(partial.read_bytes(), self.vocoder[:15])
        full = Response(self.vocoder, 200, {"Content-Length": str(len(self.vocoder))})
        with patch("backend.models.urlopen", return_value=full):
            model._run("install", None)
        self.assertTrue(model.status()["ready"])
        self.assertEqual((self.path / "vocoder").read_bytes(), self.vocoder)

    def test_server_prefix_conflict_preserves_saved_data(self):
        partial = self.path / "vocoder.part"
        partial.write_bytes(self.vocoder[:9])
        model = Provisioner(self.path)
        conflict = Response(b"X" + self.vocoder[1:], 200, {"Content-Length": str(len(self.vocoder))})
        with patch("backend.models.urlopen", return_value=conflict):
            model._run("install", None)
        self.assertEqual(model.job["state"], "error")
        self.assertEqual(partial.read_bytes(), self.vocoder[:9])
        self.assertFalse((self.path / "vocoder").exists())

    def test_checksum_failure_preserves_bad_copy_without_marking_it_ready(self):
        model = Provisioner(self.path)
        wrong = self.vocoder[:-1] + b"!"
        with patch("backend.models.urlopen", return_value=Response(wrong, 200, {"Content-Length": str(len(wrong))})):
            model._run("install", None)
        self.assertEqual(model.job["state"], "error")
        self.assertFalse(model.status()["ready"])
        self.assertEqual(next(self.path.glob("vocoder.rejected-*")).read_bytes(), wrong)
        self.assertFalse((self.path / "vocoder").exists())
