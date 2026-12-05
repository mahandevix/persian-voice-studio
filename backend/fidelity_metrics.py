"""Optional, local speaker and Persian transcription metrics for calibration."""
import argparse
import hashlib
import os
import unicodedata
from pathlib import Path
from uuid import uuid4

import numpy as np

from .storage import data_directory

ECAPA = "speechbrain/spkrec-ecapa-voxceleb"
ECAPA_REVISION = "0f99f2d0ebe89ac095bcc5903c4dd8f72b367286"
ECAPA_FILES = ("hyperparams.yaml", "embedding_model.ckpt", "classifier.ckpt",
               "mean_var_norm_emb.ckpt", "label_encoder.txt")
WHISPER = "Systran/faster-whisper-base"
WHISPER_REVISION = "ebe41f70d5b6dfa9166e2c581c45c9c0cfc57b66"
WHISPER_FILES = ("config.json", "model.bin", "tokenizer.json", "vocabulary.txt")


def scoring_model(directory, repo, revision, files, download=False):
    from huggingface_hub import snapshot_download

    path = Path(snapshot_download(repo_id=repo, revision=revision, allow_patterns=files,
                                  cache_dir=directory, local_files_only=not download, token=False))
    if not all((path / name).is_file() for name in files):
        raise FileNotFoundError(f"The pinned files for {repo} are incomplete.")
    return str(path)


def as_16k(audio, rate):
    if rate == 16000:
        return audio
    from math import gcd
    from scipy.signal import resample_poly

    factor = gcd(rate, 16000)
    return resample_poly(audio, 16000 // factor, rate // factor).astype(np.float32, copy=False)


def cosine(first, second):
    denominator = np.linalg.norm(first) * np.linalg.norm(second)
    if not denominator or not np.isfinite(denominator):
        raise ValueError("The speaker embedding was invalid.")
    return float(np.clip(np.dot(first, second) / denominator, -1, 1))


def normalized_persian(text):
    text = unicodedata.normalize("NFKC", text).translate(str.maketrans("يكۀة", "یکهه"))
    return "".join(char for char in text if char.isalnum())


def character_error_rate(expected, actual):
    expected, actual = map(normalized_persian, (expected, actual))
    row = list(range(len(actual) + 1))
    for index, character in enumerate(expected, 1):
        next_row = [index]
        for column, heard in enumerate(actual, 1):
            next_row.append(min(row[column] + 1, next_row[-1] + 1, row[column - 1] + (character != heard)))
        row = next_row
    return row[-1] / len(expected)


class SpeakerScorer:
    def __init__(self, models):
        import torch
        from speechbrain.inference.classifiers import EncoderClassifier

        source = scoring_model(models, ECAPA, ECAPA_REVISION, ECAPA_FILES)
        self.encoder = EncoderClassifier.from_hparams(
            source=source, overrides={"pretrained_path": source}, run_opts={"device": "cpu"},
        )
        self.torch = torch

    def embedding(self, audio, cache=None):
        target = None
        if cache is not None:
            digest = hashlib.sha256(audio.astype("<f4", copy=False).tobytes()).hexdigest()
            target = cache / f"ecapa-{ECAPA_REVISION}-16k-v1-{digest}.npy"
            try:
                saved = np.load(target, allow_pickle=False)
                if saved.shape == (192,) and np.isfinite(saved).all() and np.linalg.norm(saved) > 0:
                    return saved
            except (OSError, ValueError, EOFError):
                pass
        with self.torch.inference_mode():
            result = self.encoder.encode_batch(self.torch.from_numpy(audio.copy()).unsqueeze(0))
            result = result.cpu().numpy().reshape(-1)
        if result.shape != (192,) or not np.isfinite(result).all() or not np.linalg.norm(result):
            raise ValueError("The speaker encoder returned an invalid embedding.")
        if target is not None:
            cache.mkdir(parents=True, exist_ok=True)
            staging = cache / f"{uuid4().hex}.npy"
            try:
                np.save(staging, result, allow_pickle=False)
                staging.replace(target)
            finally:
                staging.unlink(missing_ok=True)
        return result


class IntelligibilityScorer:
    def __init__(self, models):
        from faster_whisper import WhisperModel

        path = scoring_model(models, WHISPER, WHISPER_REVISION, WHISPER_FILES)
        self.model = WhisperModel(path, device="cpu", compute_type="int8", cpu_threads=2)

    def transcript(self, audio):
        segments, _ = self.model.transcribe(audio, language="fa", beam_size=3,
                                            condition_on_previous_text=False)
        return " ".join(segment.text.strip() for segment in segments)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Download the pinned Vajin calibration models for offline use.")
    parser.add_argument("--data-dir", type=Path, default=data_directory())
    args = parser.parse_args()
    # Avoid the optional Xet client. Regular HTTPS also works on Windows.
    os.environ.setdefault("HF_HUB_DISABLE_XET", "1")
    directory = args.data_dir.expanduser() / "models" / "fidelity"
    scoring_model(directory, ECAPA, ECAPA_REVISION, ECAPA_FILES, download=True)
    scoring_model(directory, WHISPER, WHISPER_REVISION, WHISPER_FILES, download=True)
    print(f"Calibration models are ready in {directory}")
