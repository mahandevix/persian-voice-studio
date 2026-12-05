"""Analyze reference audio and extract contiguous speech windows without filtering it."""
import math

import numpy as np
import soundfile as sf


FRAME = 0.02
MAX_WINDOWS = 2


def activity(audio, rate, *, noise_ceiling=0.30):
    """Energy-based voice activity estimate with conservative edge padding."""
    if not audio.size or not np.isfinite(audio).all():
        raise ValueError("The recording contains no usable audio samples.")
    step = round(rate * FRAME)
    padding = (-len(audio)) % step
    frames = np.pad(audio, (0, padding)).reshape(-1, step)
    # Measure signal energy after excluding DC bias. The saved audio remains untouched.
    rms = np.std(frames, axis=1)
    # The lower bound catches near-silence. Cap the noise-floor contribution so
    # a continuous voiced recording cannot raise the threshold above itself.
    quiet, loud = np.percentile(rms, [15, 90])
    active = rms >= max(0.0015, min(quiet * 3, loud * noise_ceiling), loud * 0.08)
    persistent = np.convolve(active.astype(int), np.ones(5, dtype=int), mode="same") >= 3
    return persistent, rms


def analyze(audio, rate, *, noise_ceiling=0.30):
    active, rms = activity(audio, rate, noise_ceiling=noise_ceiling)
    voiced = np.flatnonzero(active)
    # Keep 200 ms around the first and last detected speech. Internal pauses stay intact.
    start = max(0, voiced[0] - 10) if len(voiced) else 0
    end = min(len(active), voiced[-1] + 11) if len(voiced) else len(active)
    peak = float(np.max(np.abs(audio)))
    clipped = float(np.mean(np.abs(audio) >= 0.999))
    active_rms = float(np.sqrt(np.mean(rms[active] ** 2))) if active.any() else 0
    quiet_rms = float(np.median(rms[~active])) if not active.all() else None
    contrast_db = (20 * math.log10(active_rms / max(quiet_rms, 1e-6))
                   if active_rms and quiet_rms is not None else None)
    warnings = []
    if active.sum() * FRAME < 3:
        warnings.append("little_speech")
    if len(audio) < rate * 6:
        warnings.append("short_recording")
    if peak < 0.05 or active_rms < 0.008:
        warnings.append("quiet_recording")
    if clipped >= 0.001:
        warnings.append("clipping")
    if contrast_db is not None and contrast_db < 12:
        warnings.append("low_contrast")
    return {
        "duration": len(audio) / rate, "speech_seconds": round(float(active.sum()) * FRAME, 2),
        "trim_start": round(start * FRAME, 2), "trim_end": round(min(end * FRAME, len(audio) / rate), 2),
        "clipped_fraction": clipped, "warnings": warnings,
    }, active, start, end


def reference_plan(audio, rate, reserve):
    quality, active, start, end = analyze(audio, rate)
    step = round(rate * FRAME)
    end = min(end, len(audio) // step)
    frames = np.pad(audio, (0, (-len(audio)) % step)).reshape(-1, step)
    clipped = (np.abs(frames) >= 0.999).mean(axis=1)
    speech_sum = np.concatenate(([0], np.cumsum(active)))
    clipping_sum = np.concatenate(([0], np.cumsum(clipped)))

    ranked = []
    prefix_frames = round(6 / FRAME)
    for seconds in (6, 8, 10):
        length = round(seconds / FRAME)
        for left in range(start, end - length + 1):
            right = left + length
            speech = (speech_sum[right] - speech_sum[left]) / length
            first_six = (speech_sum[left + prefix_frames] - speech_sum[left]) / prefix_frames
            clipping = (clipping_sum[right] - clipping_sum[left]) / length
            if first_six < 0.60 or speech < 0.60 or not active[left:left + 15].any():
                continue
            # Favor speech in the first six seconds and edges near natural pauses.
            # A continuous clip may still need a cut inside speech.
            cuts = int(active[max(0, left - 5):left].any()) + int(active[right:right + 5].any())
            score = 0.7 * first_six + 0.3 * speech - 8 * clipping - 0.025 * cuts
            ranked.append((score, left, right))
    ranked.sort(key=lambda row: (-row[0], row[1], -row[2]))

    def windows(limit):
        chosen = []
        for _, left, right in ranked:
            if right > limit:
                continue
            if all(abs(left - other) >= 75 for other, _ in chosen):
                chosen.append((left, right))
            if len(chosen) == MAX_WINDOWS:
                break
        return chosen

    heldout = None
    if reserve:
        length = round(5 / FRAME)
        earliest = start + round(6.3 / FRAME)
        # Prefer the last usable evaluation window, maximizing the space for conditioning.
        for left in range(end - length, earliest - 1, -1):
            if speech_sum[left + length] - speech_sum[left] < 0.60 * length:
                continue
            candidates = windows(left - round(0.30 / FRAME))
            if candidates:
                heldout = (left, left + length)
                break
    if heldout is None:
        candidates = windows(end)
    return quality, [seconds_for(window) for window in candidates], seconds_for(heldout)


def seconds_for(window):
    return [round(frame * FRAME, 2) for frame in window] if window else None


def cut(audio, rate, interval):
    start, end = (round(second * rate) for second in interval)
    return audio[start:end]


def read_reference(path):
    audio, rate = sf.read(path, dtype="float32", always_2d=True)
    return audio.mean(axis=1), rate
