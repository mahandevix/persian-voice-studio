"""Bounded reference and sampling sweep using one fixed Persian passage."""
import numpy as np
import soundfile as sf

from .fidelity_metrics import (
    IntelligibilityScorer, SpeakerScorer, as_16k, character_error_rate, cosine,
)
from .reference_audio import analyze, cut, read_reference, reference_plan

PASSAGE = "امروز هوا خنک است. بعد از صبحانه به کتابخانه می‌روم و یک کتاب تازه می‌گیرم."
SEED = 1842
MAX_CER = 0.25


def calibration_result(job, synthesize, progress):
    work = job["work"]
    source, rate = read_reference(job["reference"])
    evaluation, evaluation_rate = (read_reference(job["evaluation"])
                                   if job.get("evaluation") else (None, rate))
    scope = "same_recording"
    warning = None
    if evaluation is not None:
        quality = analyze(evaluation, evaluation_rate)[0]
        if (rate == evaluation_rate and np.array_equal(source, evaluation)
                or quality["speech_seconds"] < 3 or "clipping" in quality["warnings"]
                or "quiet_recording" in quality["warnings"]):
            evaluation = None
            warning = "evaluation_unusable"
        else:
            scope = "separate_recording"
            evaluation = cut(evaluation, evaluation_rate, (quality["trim_start"], quality["trim_end"]))
    quality, windows, heldout = reference_plan(source, rate, reserve=evaluation is None)
    if heldout is not None:
        scope = "held_out_excerpt"
        evaluation, evaluation_rate = cut(source, rate, heldout), rate
    if evaluation is None:
        evaluation = cut(source, rate, (quality["trim_start"], quality["trim_end"]))
    references = [(job["reference"], None)]
    for index, interval in enumerate(windows, 1):
        path = work / f"reference-{index}.wav"
        sf.write(path, cut(source, rate, interval), rate, subtype="PCM_16")
        references.append((path, interval))
    sweep = [(index, name, options) for index in range(len(references))
             for name, options in job["settings"].items()]
    total = len(sweep)
    progress("scoring_setup", 0, total)
    scorer = recognizer = reference_embedding = None
    metric_warnings = {}
    try:
        if analyze(evaluation, evaluation_rate)[0]["speech_seconds"] < 2.5:
            raise ValueError("The evaluation audio has too little usable speech.")
        scorer = SpeakerScorer(job["scoring_models"])
        reference_embedding = scorer.embedding(as_16k(evaluation, evaluation_rate), job["embedding_cache"])
    except Exception as error:
        metric_warnings["speaker"] = f"{type(error).__name__}: {error}"
    try:
        recognizer = IntelligibilityScorer(job["scoring_models"])
    except Exception as error:
        metric_warnings["transcription"] = f"{type(error).__name__}: {error}"

    candidates = []
    for index, (reference, name, options) in enumerate(sweep):
        progress("synthesizing", index, total)
        path, interval = references[reference]
        output = work / f"sample-{index}.wav"
        candidate = {"id": index, "reference": reference, "interval": interval, "setting": name,
                     "options": options, "cosine": None, "cer": None, "transcript": None,
                     "intelligibility": "unchecked", "usable_audio": False}
        candidates.append(candidate)
        try:
            synthesize(PASSAGE, str(path), {**options, "seed": SEED}, output)
            audio, sample_rate = read_reference(output)
            output_quality = analyze(audio, sample_rate)[0]
            usable = output_quality["speech_seconds"] >= 2.5 and "clipping" not in output_quality["warnings"]
            candidate.update({"usable_audio": usable, "duration": output_quality["duration"]})
            if not usable:
                candidate["intelligibility"] = "failed"
                continue
        except Exception as error:
            output.unlink(missing_ok=True)
            candidate["error"] = f"{type(error).__name__}: {error}"
            continue

        progress("scoring", index, total)
        if reference_embedding is not None or recognizer is not None:
            try:
                audio16 = as_16k(audio, sample_rate)
            except Exception as error:
                metric_warnings["audio"] = f"{type(error).__name__}: {error}"
                continue
            if reference_embedding is not None and not (scope == "held_out_excerpt" and interval is None):
                try:
                    candidate["cosine"] = round(cosine(reference_embedding, scorer.embedding(audio16)), 6)
                except Exception as error:
                    metric_warnings["speaker"] = f"{type(error).__name__}: {error}"
            if recognizer is not None:
                try:
                    transcript = recognizer.transcript(audio16)
                    cer = character_error_rate(PASSAGE, transcript)
                    candidate.update({"transcript": transcript, "cer": round(cer, 4),
                                      "intelligibility": "passed" if cer <= MAX_CER else "failed"})
                except Exception as error:
                    metric_warnings["transcription"] = f"{type(error).__name__}: {error}"

    if not any(candidate["usable_audio"] for candidate in candidates):
        details = next((candidate["error"] for candidate in candidates if "error" in candidate),
                       "The engine produced no usable speech.")
        raise ValueError(details)
    eligible = [candidate for candidate in candidates
                if candidate["cosine"] is not None and candidate["intelligibility"] == "passed"]
    best = max(eligible, key=lambda candidate: candidate["cosine"], default=None)
    return {
        "passage": PASSAGE, "quality": quality, "scope": scope, "held_out": heldout, "warning": warning,
        "metric_warnings": metric_warnings, "candidates": candidates,
        "recommended": best["id"] if best is not None and scope != "same_recording" else None,
    }
