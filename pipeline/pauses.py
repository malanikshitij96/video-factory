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


def _rms(audio: np.ndarray, sr: int) -> tuple[np.ndarray, int]:
    win = max(1, int(sr * 0.01))
    n = len(audio) // win
    return (np.sqrt(np.mean(audio[: n * win].reshape(n, win) ** 2, axis=1)) if n else np.zeros(0)), win


def quiet_span(audio: np.ndarray, sr: int, t_end: float, t_start: float, floor_db: float = -40.0,
               margin: float = 0.02) -> tuple[int, int]:
    """The silent stretch between a word that ends near t_end and the next that starts near t_start (seconds,
    from the listener's word times, which can be off by a little): returns (a, b) samples to cut out, keeping
    `margin` of the quiet on each side so no word is touched. If the words run together, a zero-length cut at the
    quietest 10 ms in between."""
    rms, win = _rms(audio, sr)
    if not len(rms):
        return 0, 0
    lo = max(0, int((min(t_end, t_start) - 0.08) / 0.01))
    hi = min(len(rms), int((max(t_end, t_start) + 0.08) / 0.01) + 1)
    if hi <= lo:
        k = min(len(rms) - 1, lo)
        return k * win, k * win
    seg = rms[lo:hi]
    k = lo + int(np.argmin(seg))                       # quietest window in the gap
    quiet = rms <= rms.max() * 10 ** (floor_db / 20)
    if not quiet[k]:
        return k * win, k * win
    a, b = k, k
    while a > 0 and quiet[a - 1]:
        a -= 1
    while b + 1 < len(quiet) and quiet[b + 1]:
        b += 1
    pad = int(sr * margin)
    a_s, b_s = a * win + pad, (b + 1) * win - pad
    return (a_s, b_s) if b_s > a_s else (k * win, k * win)


def fade(audio: np.ndarray, sr: int, seconds: float, at: str) -> np.ndarray:
    """A short linear fade at the start ("in") or end ("out") of a piece, so a cut never clicks."""
    n = min(len(audio), int(sr * seconds))
    if n <= 1:
        return audio
    out = audio.copy()
    ramp = np.linspace(0.0, 1.0, n, dtype=np.float32)
    if at == "in":
        out[:n] *= ramp
    else:
        out[-n:] *= ramp[::-1]
    return out


def insert_pauses(audio: np.ndarray, sr: int, cuts: list[tuple[int, int]], seconds: float, fade_sec: float):
    """Replace each (a, b) stretch of one take with `seconds` of silence. Every piece fades out before a pause
    and in after it, so no cut clicks. Returns the new audio and a function that moves a time in the take to its
    time in the new audio."""
    cuts = sorted(cuts)
    edges = [0] + [x for ab in cuts for x in ab] + [len(audio)]
    pieces = [audio[edges[2 * i]:edges[2 * i + 1]] for i in range(len(cuts) + 1)]
    out = []
    for i, piece in enumerate(pieces):
        if i > 0:
            piece = fade(piece, sr, fade_sec, "in")
            out.append(silence(sr, seconds))
        if i < len(pieces) - 1:
            piece = fade(piece, sr, fade_sec, "out")
        out.append(piece)
    new = np.concatenate(out) if out else audio
    spans = [(a / sr, b / sr) for a, b in cuts]

    def move(t: float, is_start: bool = False) -> float:
        """A word's end that falls inside a cut lands where its pause starts; a word's start inside a cut
        lands where the pause ends (the listener's word times can run a little into the quiet)."""
        d = 0.0
        for a, b in spans:
            if t >= b:
                d += seconds - (b - a)
            elif t > a:
                return a + d + (seconds if is_start else 0.0)
        return t + d
    return new, move
