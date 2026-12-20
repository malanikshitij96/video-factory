r"""
pipeline/kit_words.py - every spoken word with its time in the edited reel, from a talking-head kit job.

The kit cuts the take into sentence clips (jobs/<job>/clips/clips.json, word times relative to each
clip) and plays the "keep" clips back to back. This turns that into one list on the reel's clock, so
graphics, brand slides and subtitles can be placed on the word they belong to.

  from pipeline.kit_words import reel_words, find
  words = reel_words("ctc-v2")              # [(start, end, word), ...]
  t0, t1 = find(words, "fixed pay")          # first time that phrase is said

Command line: .venv\Scripts\python.exe pipeline\kit_words.py <job> [phrase ...]
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
KIT = ROOT / "tools" / "aigent-talking-head"


def kept_clips(job: str) -> list[dict]:
    d = json.loads((KIT / "jobs" / job / "clips" / "clips.json").read_text(encoding="utf-8"))
    return [c for c in d["clips"] if str(c.get("status", "")).startswith("keep")]


def reel_words(job: str) -> list[tuple[float, float, str]]:
    out, t = [], 0.0
    for c in kept_clips(job):
        for s, e, w in c["words"]:
            out.append((round(t + max(0.0, s), 3), round(t + min(e, c["dur"]), 3), w))
        t += c["dur"]
    return out


def reel_length(job: str) -> float:
    return round(sum(c["dur"] for c in kept_clips(job)), 3)


def _norm(w: str) -> str:
    return re.sub(r"[^a-z0-9]", "", w.lower())


def find(words, phrase: str, after: float = 0.0) -> tuple[float, float]:
    """Start of the phrase's first word and end of its last, first time it is said after `after`."""
    target = [_norm(x) for x in phrase.split()]
    flat = [_norm(w) for _, _, w in words]
    for i in range(len(flat) - len(target) + 1):
        if words[i][0] >= after and flat[i:i + len(target)] == target:
            return words[i][0], words[i + len(target) - 1][1]
    raise ValueError(f'"{phrase}" is not said (after {after} s)')


if __name__ == "__main__":
    job, phrases = sys.argv[1], sys.argv[2:]
    ws = reel_words(job)
    print(f"{len(ws)} words, reel {reel_length(job)} s")
    for p in phrases:
        try:
            a, b = find(ws, p)
            print(f"{a:7.2f} - {b:7.2f}  {p}")
        except ValueError as e:
            print("   missing:", e)
