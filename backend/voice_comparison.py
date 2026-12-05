"""Generate three matched reads and score them against the audible source excerpt."""
import numpy as np
import soundfile as sf

from .calibration import SEED
from .fidelity_metrics import IntelligibilityScorer, SpeakerScorer, as_16k, character_error_rate, cosine
from .prosody import DEFAULT_PAUSE_MS, EXPRESSION_SHIFT
from .reference_audio import cut, read_reference


def generate_comparison(job, synthesize, progress):
    work = job["work"]
    source, rate = read_reference(job["reference"])
    excerpt = cut(source, rate, job["interval"])
    sf.write(work / "original.wav", excerpt, rate, subtype="PCM_16")
    segments = job["segments"]
    passage = " ".join(segment["text"] for segment in segments)
    choices = [
        ("baseline", job["reference"], job["baseline"]),
        ("calibrated", job["selected_reference"], job["settings"]),
        ("tagged", job["selected_reference"], job["settings"]),
    ]
    total = len(choices)
    rows = []
    # Keep text, sentence boundaries and per-segment seed identical across arms.
    # An unchanged tagged segment can reuse the identical calibrated render.
    calibrated = {}
    for index, (name, reference, settings) in enumerate(choices):
        progress("synthesizing", index, total)
        audio_parts = []
        sample_rate = None
        tagged = name == "tagged"
        for segment_index, segment in enumerate(segments):
            settings_for_segment = {**settings, "seed": SEED + segment_index}
            shift = EXPRESSION_SHIFT[segment["expression"]] if tagged else 0
            if shift:
                settings_for_segment["exaggeration"] = min(0.70, max(0.25, settings["exaggeration"] + shift))
            audio, part_rate = calibrated.get(segment_index, (None, None)) if tagged and not shift else (None, None)
            if audio is None:
                temporary = work / "segment.wav"
                synthesize(segment["text"], str(reference), settings_for_segment, temporary)
                audio, part_rate = read_reference(temporary)
                temporary.unlink()
            if len(audio) < part_rate / 4 or np.max(np.abs(audio)) < 0.005:
                raise ValueError(f"{name} produced an empty or silent speech segment.")
            if sample_rate is not None and sample_rate != part_rate:
                raise ValueError("The engine changed sample rate during a comparison.")
            sample_rate = part_rate
            if name == "calibrated":
                calibrated[segment_index] = (audio, part_rate)
            audio_parts.append(audio)
            if segment_index < len(segments) - 1:
                pause_ms = segment["pause_ms"] if tagged else DEFAULT_PAUSE_MS
                audio_parts.append(np.zeros(round(pause_ms * sample_rate / 1000), dtype=np.float32))
        rendered = np.concatenate(audio_parts)
        sf.write(work / f"{name}.wav", rendered, sample_rate, subtype="PCM_16")
        rows.append({"variant": name, "duration": round(len(rendered) / sample_rate, 4),
                     "cosine": None, "cer": None, "transcript": None})

    progress("scoring", total, total)
    missing = {}
    try:
        scorer = SpeakerScorer(job["scoring_models"])
        reference_vector = scorer.embedding(as_16k(excerpt, rate), job["embedding_cache"])
        for row in rows:
            samples = as_16k(*read_reference(work / f"{row['variant']}.wav"))
            row["cosine"] = round(cosine(reference_vector, scorer.embedding(samples)), 6)
    except Exception as error:
        missing["speaker"] = f"{type(error).__name__}: {error}"
    try:
        asr = IntelligibilityScorer(job["scoring_models"])
        for row in rows:
            samples = as_16k(*read_reference(work / f"{row['variant']}.wav"))
            row["transcript"] = asr.transcript(samples)
            row["cer"] = round(character_error_rate(passage, row["transcript"]), 4)
    except Exception as error:
        missing["transcription"] = f"{type(error).__name__}: {error}"
    return {"segments": segments, "interval": job["interval"], "samples": rows, "metric_warnings": missing,
            "calibration": job["calibration_version"]}


if __name__ == "__main__":
    import json
    import sys
    from pathlib import Path

    reference, models, start, end = sys.argv[1:]
    audio, sample_rate = read_reference(reference)
    scorer = IntelligibilityScorer(Path(models))
    print(json.dumps(scorer.transcript(as_16k(cut(audio, sample_rate, (float(start), float(end))), sample_rate))))
