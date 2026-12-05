import io
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import numpy as np
import soundfile as sf

from backend.calibration import PASSAGE, calibration_result
from backend.fidelity_metrics import character_error_rate, cosine
from backend.reference_audio import cut, reference_plan
from backend.storage import Storage

RATE = 16000


def signal(seconds):
    time = np.arange(round(seconds * RATE)) / RATE
    return (0.25 * np.sin(2 * np.pi * 183 * time)).astype(np.float32)


class ReferenceTests(unittest.TestCase):
    def test_windows_preserve_samples_and_exclude_holdout(self):
        audio = np.concatenate((np.zeros(RATE), signal(10), np.zeros(RATE), signal(8), np.zeros(RATE)))
        quality, windows, heldout = reference_plan(audio, RATE, reserve=True)
        self.assertEqual(len(windows), 2)
        self.assertIsNotNone(heldout)
        self.assertGreater(quality["trim_start"], 0)
        self.assertLess(quality["trim_end"], len(audio) / RATE)
        for start, end in windows:
            self.assertIn(round(end - start), (6, 8, 10))
            self.assertLess(end, heldout[0])
            np.testing.assert_array_equal(cut(audio, RATE, (start, end)), audio[round(start * RATE):round(end * RATE)])

    def test_short_and_clipped_recordings_are_reported(self):
        audio = np.sign(signal(5))
        quality, windows, heldout = reference_plan(audio, RATE, reserve=True)
        self.assertIn("clipping", quality["warnings"])
        self.assertIn("short_recording", quality["warnings"])
        self.assertEqual(windows, [])
        self.assertIsNone(heldout)

    def test_cosine_keeps_negative_values_and_persian_error_rate_normalizes_script(self):
        self.assertEqual(cosine(np.array([1.0, 0.0]), np.array([-1.0, 0.0])), -1)
        self.assertEqual(character_error_rate("یکی می‌رود.", "يكي ميرود"), 0)
        self.assertEqual(character_error_rate("سلام", ""), 1)


class SweepTests(unittest.TestCase):
    def test_recommendation_requires_intelligible_and_independent_sample(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            reference = root / "reference.wav"
            sf.write(reference, signal(20), RATE)
            progress = []
            job = {"reference": reference, "work": root, "scoring_models": root,
                   "embedding_cache": root / "cache",
                   "settings": {"default": {"temperature": 0.6}, "conservative": {"temperature": 0.45}}}

            def synthesize(text, path, options, output):
                self.assertEqual(text, PASSAGE)
                self.assertEqual(options["seed"], 1842)
                self.assertTrue(Path(path).is_file())
                sf.write(output, signal(6), RATE)

            with patch("backend.calibration.SpeakerScorer") as speaker, patch("backend.calibration.IntelligibilityScorer") as asr:
                speaker.return_value.embedding.return_value = np.array([1., 0.])
                asr.return_value.transcript.side_effect = [PASSAGE, PASSAGE, "", PASSAGE, "", PASSAGE]
                result = calibration_result(job, synthesize, lambda *status: progress.append(status))

            self.assertEqual(result["scope"], "held_out_excerpt")
            self.assertEqual(len(result["candidates"]), 6)
            self.assertEqual(result["recommended"], 3)
            self.assertIsNone(result["candidates"][0]["cosine"])
            self.assertEqual(result["candidates"][2]["intelligibility"], "failed")
            self.assertEqual(progress[0], ("scoring_setup", 0, 6))

    def test_optional_scorers_can_be_absent_and_samples_are_available(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            reference = root / "reference.wav"
            sf.write(reference, signal(6), RATE)
            job = {"reference": reference, "work": root, "scoring_models": root,
                   "embedding_cache": root / "cache", "settings": {"default": {}}}

            def synthesize(text, path, options, output):
                sf.write(output, signal(6), RATE)

            with patch("backend.calibration.SpeakerScorer", side_effect=ImportError), \
                    patch("backend.calibration.IntelligibilityScorer", side_effect=ImportError):
                result = calibration_result(job, synthesize, lambda *status: None)

            self.assertEqual(result["scope"], "same_recording")
            self.assertIsNone(result["recommended"])
            self.assertEqual(set(result["metric_warnings"]), {"speaker", "transcription"})
            self.assertTrue(result["candidates"][0]["usable_audio"])
            self.assertTrue((root / "sample-0.wav").exists())


class FidelityApiTests(unittest.TestCase):
    def test_archive_and_profile_selection_survive_restart_and_feed_generation(self):
        from fastapi.testclient import TestClient
        from backend.app import Options, create_app
        from backend.runtime import Runtime

        real_init = Runtime.__init__

        def ready_runtime(runtime):
            real_init(runtime)
            runtime.job = {"state": "ready", "devices": ["cpu"]}

        with tempfile.TemporaryDirectory() as directory, patch.dict(os.environ, {"PVS_DATA_DIR": directory}):
            root = Path(directory).resolve()
            audio = io.BytesIO()
            sf.write(audio, signal(10), RATE, format="FLAC")
            test_audio = audio.getvalue()

            def make_client():
                return TestClient(create_app(), base_url="http://127.0.0.1:8000")

            with patch.object(Runtime, "__init__", ready_runtime), patch("backend.app.Runtime.start"), \
                    patch("backend.app.Provisioner.start"), make_client() as client:
                headers = {"x-studio-token": client.get("/api/status").json()["token"]}
                store = Storage(root)
                # A profile produced by an older Vajin version has only a normalized WAV.
                old = uuid4().hex
                store.put("voices", {"id": old, "name": "Legacy", "duration": 8})
                sf.write(root / "voices" / f"{old}.wav", signal(8), RATE)
                self.assertEqual(client.get(f"/api/voices/{old}/fidelity").status_code, 200)

                response = client.post("/api/voices", headers=headers, data={"name": "Test", "consent": "true"},
                                       files={"audio": ("input.flac", test_audio, "audio/flac")})
                self.assertEqual(response.status_code, 200, response.text)
                voice = response.json()["id"]
                endpoint = f"/api/voices/{voice}"
                self.assertEqual(client.get(endpoint + "/original").content, test_audio)

                run = uuid4().hex
                folder = root / "fidelity" / voice / "runs" / run
                folder.mkdir(parents=True)
                sf.write(folder / "reference-1.wav", signal(6), RATE)
                options = Options(exaggeration=0.4).model_dump()
                store.put("calibration", {"id": voice, "run": run, "candidates": [{
                    "id": 0, "reference": 1, "interval": [1, 7], "options": options, "usable_audio": True,
                }]})
                applied = client.put(endpoint + "/fidelity", headers=headers, json={"run": run, "candidate": 0})
                self.assertEqual(applied.status_code, 200, applied.text)
                selected = root / "fidelity" / voice / applied.json()["fidelity"]["file"]
                self.assertEqual(selected.read_bytes(), (folder / "reference-1.wav").read_bytes())

                with make_client() as reopened, patch("backend.app.Provisioner.status", return_value={"ready": True}), \
                        patch("backend.app.Generator.start", return_value={"state": "running"}) as generator:
                    generated = reopened.post("/api/generate", headers=headers, json={
                        "voice_id": voice, "text": "سلام", "options": {"seed": 123},
                    })
                    self.assertEqual(generated.status_code, 200, generated.text)
                    self.assertEqual(generator.call_args.args[0]["reference"], str(selected))
                    self.assertEqual(generator.call_args.args[0]["options"], {**options, "seed": 123})
                self.assertEqual(client.delete(endpoint + "/fidelity", headers=headers).status_code, 200)
                self.assertFalse(selected.exists())
                self.assertEqual(client.get(endpoint + "/original").content, test_audio)
                self.assertEqual(client.delete(endpoint, headers=headers).status_code, 200)
                self.assertIsNone(store.get("calibration", voice))
                self.assertFalse(folder.exists())
                self.assertEqual(client.get(endpoint + "/original").status_code, 404)
