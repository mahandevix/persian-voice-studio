import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
import soundfile as sf

from backend.prosody import split_passage, suggest_segments
from backend.voice_comparison import generate_comparison

RATE = 16000


def tone(level, seconds):
    return (level * np.sin(np.arange(round(RATE * seconds)) * 0.1)).astype(np.float32)


class ComparisonTests(unittest.TestCase):
    def test_suggests_relative_expression_and_measured_pause(self):
        parts = split_passage("هوا سرد است. امروز به خانه می‌روم.")
        audio = np.concatenate((tone(.08, 2), np.zeros(round(RATE * .38)), tone(.30, 2)))
        plan = suggest_segments(audio, RATE, (0, len(audio) / RATE), parts)
        self.assertEqual([item["text"] for item in plan], parts)
        self.assertEqual([item["expression"] for item in plan], ["calm", "expressive"])
        self.assertAlmostEqual(plan[0]["pause_ms"], 380, delta=40)
        self.assertEqual(plan[-1]["pause_ms"], 0)

    def test_all_reads_share_script_and_seed_and_only_tagged_read_changes_pause(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            original = root / "reference.wav"
            selected = root / "selected.wav"
            sf.write(original, tone(.12, 6), RATE)
            sf.write(selected, tone(.12, 6), RATE)
            calls = []
            job = {
                "work": root, "reference": original, "selected_reference": selected, "interval": [1, 5],
                "segments": [{"text": "هوا سرد است.", "expression": "calm", "pause_ms": 400},
                             {"text": "به خانه می‌روم.", "expression": "neutral", "pause_ms": 0}],
                "settings": {"exaggeration": 0.4}, "baseline": {"exaggeration": 0.55},
                "scoring_models": root, "embedding_cache": root, "calibration_version": {"candidate": 3},
            }

            def synthesize(text, path, options, output):
                calls.append((text, path, options))
                sf.write(output, tone(.12, 1), RATE)

            with patch("backend.voice_comparison.SpeakerScorer", side_effect=ImportError), \
                    patch("backend.voice_comparison.IntelligibilityScorer", side_effect=ImportError):
                result = generate_comparison(job, synthesize, lambda *status: None)

            self.assertEqual([row["variant"] for row in result["samples"]], ["baseline", "calibrated", "tagged"])
            self.assertEqual([row["duration"] for row in result["samples"]], [2.22, 2.22, 2.4])
            self.assertEqual([entry[0] for entry in calls], ["هوا سرد است.", "به خانه می‌روم."] * 2 + ["هوا سرد است."])
            self.assertEqual([entry[2]["seed"] for entry in calls], [1842, 1843, 1842, 1843, 1842])
            self.assertEqual([entry[1] for entry in calls], [str(original)] * 2 + [str(selected)] * 3)
            self.assertEqual(calls[-1][2]["exaggeration"], 0.25)
            self.assertEqual(len(sf.read(root / "original.wav")[0]), 4 * RATE)

    def test_edited_tags_keep_a_matched_read_with_the_original_suggestions(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            original = root / "reference.wav"
            audio = np.concatenate((tone(.08, 2), np.zeros(round(RATE * .38)), tone(.30, 2)))
            sf.write(original, audio, RATE)
            parts = ["آسمان ابری است.", "به خانه می‌روم."]
            interval = (0, len(audio) / RATE)
            suggested = suggest_segments(audio, RATE, interval, parts)
            edited = [{**suggested[0], "expression": "angry"}, {**suggested[1], "expression": "neutral"}]
            calls = []

            def synthesize(text, path, options, output):
                calls.append((text, options["seed"], options["exaggeration"]))
                sf.write(output, tone(options["exaggeration"], 1), RATE)

            with patch("backend.voice_comparison.SpeakerScorer", side_effect=ImportError), \
                    patch("backend.voice_comparison.IntelligibilityScorer", side_effect=ImportError):
                result = generate_comparison({
                    "work": root, "reference": original, "selected_reference": original, "interval": interval,
                    "segments": edited, "settings": {"exaggeration": 0.4}, "baseline": {"exaggeration": 0.55},
                    "scoring_models": root, "embedding_cache": root, "calibration_version": {"candidate": 3},
                }, synthesize, lambda *status: None)

            self.assertEqual([row["variant"] for row in result["samples"]],
                             ["baseline", "calibrated", "suggested", "tagged"])
            self.assertEqual(result["suggested_segments"], suggested)
            self.assertIn((parts[0], 1842, 0.25), calls)
            self.assertIn((parts[0], 1842, 0.68), calls)
            suggested_audio, _ = sf.read(root / "suggested.wav")
            tagged_audio, _ = sf.read(root / "tagged.wav")
            self.assertEqual(len(suggested_audio), len(tagged_audio))
            self.assertFalse(np.array_equal(suggested_audio, tagged_audio))
