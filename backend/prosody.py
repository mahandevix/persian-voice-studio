"""Map measured reference dynamics to editable sentence-level controls."""
import re

import numpy as np

from .reference_audio import FRAME, analyze, cut

DEFAULT_PAUSE_MS = 220
EXPRESSION_SHIFT = {"calm": -0.16, "neutral": 0.0, "expressive": 0.18}


def expression_strength(base, tag):
    if tag == "angry":
        # The Persian engine exposes expression strength, not a categorical
        # anger control. Use the high end of its supported range for this trial.
        return max(base, 0.68)
    return min(0.70, max(0.25, base + EXPRESSION_SHIFT[tag]))


def split_passage(text):
    parts = [part.strip() for part in re.split(r"(?<=[.!?؟؛،…])\s+|\n+", text.strip()) if part.strip()]
    return [*parts[:2], " ".join(parts[2:])] if len(parts) > 3 else parts


def reference_excerpt(audio, rate, held_out=None):
    if held_out:
        return held_out
    quality = analyze(audio, rate)[0]
    start, end = quality["trim_start"], quality["trim_end"]
    return [start, round(min(end, start + 8.0), 2)]


def suggest_segments(audio, rate, interval, parts):
    excerpt = cut(audio, rate, interval)
    # Keep softer voiced phrases in the style analysis.
    quality, active, start, end = analyze(excerpt, rate, noise_ceiling=0.18)
    if quality["speech_seconds"] < 1:
        raise ValueError("There is too little speech in the reference excerpt.")
    step = round(rate * FRAME)
    frames = np.pad(excerpt, (0, (-len(excerpt)) % step)).reshape(-1, step)
    rms = np.std(frames, axis=1)
    levels = 20 * np.log10(np.maximum(rms, 1e-6))
    quiet, lower, upper, loud = np.percentile(levels[active], [15, 30, 70, 85])
    typical = (lower + upper) / 2
    speech_frames = np.flatnonzero(active)
    gaps = np.diff(speech_frames) - 1
    pauses = [(left + gap / 2, int(round(gap * FRAME * 1000)))
              for left, gap in zip(speech_frames, gaps) if gap >= 9]
    # Carry the relative timing pattern over to the script. Prefer a real internal
    # pause near each boundary; text length is a proxy for where it will occur.
    lengths = np.array([max(1, len(part.split())) for part in parts])
    targets = start + (end - start) * np.cumsum(lengths) / lengths.sum()
    boundaries = [start]
    pauses_after = []
    for target in targets[:-1]:
        tolerance = min((end - start) / (2 * len(parts)), 1.0 / FRAME)
        eligible = [(at, ms) for at, ms in pauses if at > boundaries[-1] and abs(at - target) <= tolerance]
        if eligible:
            position, duration = min(eligible, key=lambda gap: abs(gap[0] - target))
            boundaries.append(round(position))
            pauses_after.append(min(900, max(120, round(duration / 10) * 10)))
        else:
            boundaries.append(max(boundaries[-1], round(target)))
            pauses_after.append(DEFAULT_PAUSE_MS)
    boundaries.append(end)
    pauses_after.append(0)
    segments = []
    for index, text in enumerate(parts):
        left, right = boundaries[index:index + 2]
        voiced_levels = levels[left:right][active[left:right]]
        difference = float(np.median(voiced_levels)) - typical if len(voiced_levels) else 0
        expression = "calm" if difference <= -2 else "expressive" if difference >= 2 else "neutral"
        if len(parts) == 1:
            expression = "expressive" if loud - quiet >= 14 else "calm" if loud - quiet <= 5 else "neutral"
        segments.append({"text": text, "expression": expression, "pause_ms": pauses_after[index]})
    return segments
