r"""
pipeline/pauses.py - deliberate pauses inside a scene's spoken words.

Scripts mark a pause as "[pause]" inside the narration (and inside "speak", if the scene has one).
The voice step splits the line at every mark, voices each piece on its own and joins the pieces with
PAUSE_SEC of silence (brand/tokens.py). The mark itself is never spoken and never reaches the captions:
these checks stop the build if it would.
"""
from __future__ import annotations

import re

import numpy as np

PAUSE_RE = re.compile(r"\[\s*pause\s*\]", re.IGNORECASE)
# A broken or differently bracketed mark that the splitter would miss, e.g. "[pause", "pause]", "(pause)".
LEAK_RE = re.compile(r"[\[\(\{<]\s*pause|pause\s*[\]\)\}>]", re.IGNORECASE)


def has_pauses(text: str) -> bool:
    return bool(PAUSE_RE.search(text or ""))


def split(text: str) -> list[str]:
    """The pieces between marks, in order. Empty pieces (a mark at the start or end, or two marks together)
    are kept, so each mark still gives one pause."""
    return [re.sub(r"\s+", " ", p).strip() for p in PAUSE_RE.split(text or "")]


def check_clean(text: str, where: str, scene_id: str) -> None:
    """Stop the build if a pause mark, whole or broken, would reach the voice or the captions."""
    if PAUSE_RE.search(text) or LEAK_RE.search(text):
        raise SystemExit(f"Build stopped: a pause mark would reach the {where} in {scene_id}. "
                         f"Write pauses exactly as [pause].")


def check_split(say: str, text: str, scene_id: str) -> tuple[list[str], list[str]]:
    """Split the spoken words and the caption words at the same marks; both must have the same number."""
    a, b = split(say), split(text)
    if len(a) != len(b):
        raise SystemExit(f"Build stopped: {scene_id} has {len(a) - 1} pause mark(s) in what is spoken but "
                         f"{len(b) - 1} in the captions. They must match.")
    for x in a:
        check_clean(x, "voice", scene_id)
    for x in b:
        check_clean(x, "captions", scene_id)
    return a, b


def edges(audio: np.ndarray, sr: int, margin: float = 0.02, floor_db: float = -40.0) -> tuple[int, int]:
    """First and last sample of sound (10 ms windows louder than floor_db below the peak), with a small margin."""
    if not len(audio):
        return 0, 0
    win = max(1, int(sr * 0.01))
    n = len(audio) // win
    if n == 0:
        return 0, len(audio)
    rms = np.sqrt(np.mean(audio[: n * win].reshape(n, win) ** 2, axis=1))
    loud = np.where(rms > rms.max() * 10 ** (floor_db / 20))[0]
    if not len(loud):
        return 0, len(audio)
    pad = int(sr * margin)
    return max(0, loud[0] * win - pad), min(len(audio), (loud[-1] + 1) * win + pad)


def silence(sr: int, seconds: float) -> np.ndarray:
    return np.zeros(int(round(sr * seconds)), dtype=np.float32)


def check_words(words: list[dict], scene_id: str) -> None:
    """Stop the build if the timed caption words hold a pause mark."""
    check_clean(" ".join(str(w.get("w", "")) for w in words), "captions", scene_id)
