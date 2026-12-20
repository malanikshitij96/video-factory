r"""
pipeline/captions_tidy.py - apply the owner's caption rules to a talking-head kit job before it renders.

  1. One sentence per caption line: a line that runs across a full stop, question mark or
     exclamation mark is split there ("hold on. Hi" becomes "hold on." and "Hi").
  2. No subtitles while something else already shows the point: caption lines are removed
     under every kit card (lower third, versus, quote, CTA ...) and under our own brand slides
     and cards (<video>/slides.json). A line that only partly overlaps keeps its words outside.

Usage: .venv\Scripts\python.exe pipeline\captions_tidy.py videos\003-slug <kit job>
then:  npm run reel -- --rebuild --name <kit job>   (in tools/aigent-talking-head)
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from pipeline.common import log, video_dir  # noqa: E402
from pipeline.kit_words import KIT  # noqa: E402

CAPTION_MODES = {0, 1}
SENTENCE_END = re.compile(r"[.?!]$")


def load(path: Path) -> tuple[str, dict, str]:
    s = path.read_text(encoding="utf-8")
    a, b = s.index("{"), s.rindex("}")
    return s[:a], json.loads(s[a:b + 1]), s[b + 1:]


def split_sentences(flip: dict) -> list[dict]:
    words, out, cur = flip.get("words") or [], [], []
    for i, w in enumerate(words):
        cur.append(w)
        if SENTENCE_END.search(w[2]) and i < len(words) - 1:
            out.append(cur)
            cur = []
    if cur:
        out.append(cur)
    if len(out) == 1:
        return [flip]
    parts = []
    for ws in out:
        f = {k: v for k, v in flip.items() if k not in ("words", "hero", "text")}
        f.update(start=ws[0][0], end=ws[-1][1], words=ws, text=" ".join(w[2] for w in ws))
        parts.append(f)
    parts[-1]["end"] = flip["end"]
    return parts


def outside(flip: dict, windows: list[tuple[float, float]]) -> dict | None:
    def covered(s, e):
        return any(s < b - 0.1 and e > a + 0.1 for a, b in windows)  # ignore edge overlaps under 0.1 s
    words = flip.get("words") or []
    if not words:
        return None if covered(flip["start"], flip["end"]) else flip
    keep = [w for w in words if not covered(w[0], w[1])]
    if not keep:
        return None
    if len(keep) == len(words):
        return flip
    f = {k: v for k, v in flip.items() if k not in ("words", "hero", "text")}
    f.update(start=keep[0][0], end=keep[-1][1], words=keep, text=" ".join(w[2] for w in keep))
    return f


def tidy(vdir: Path, job: str) -> tuple[int, int, int]:
    path = KIT / "jobs" / job / "build" / "captions.js"
    head, caps, tail = load(path)
    flips = caps["flips"]
    windows = [(float(f["start"]), float(f["end"])) for f in flips if f.get("mode", 0) >= 9]
    slides_path = vdir / "slides.json"
    if slides_path.exists():
        for v in json.loads(slides_path.read_text(encoding="utf-8")).values():
            if isinstance(v, dict) and "start" in v:
                windows.append((float(v["start"]), float(v["end"])))
    before = sum(1 for f in flips if f.get("mode", 0) in CAPTION_MODES)
    out, splits = [], 0
    for f in flips:
        if f.get("mode", 0) not in CAPTION_MODES:
            out.append(f)
            continue
        parts = split_sentences(f)
        splits += len(parts) - 1
        for p in parts:
            kept = outside(p, windows)
            if kept:
                out.append(kept)
    out.sort(key=lambda f: f["start"])
    caps["flips"] = out
    path.write_text(head + json.dumps(caps, ensure_ascii=False, indent=1) + tail, encoding="utf-8")
    after = sum(1 for f in out if f.get("mode", 0) in CAPTION_MODES)
    return before, after, splits


if __name__ == "__main__":
    vdir = video_dir(sys.argv[1])
    b, a, s = tidy(vdir, sys.argv[2])
    log(f"captions: {b} lines -> {a} (split {s} at sentence ends, removed the rest under cards and slides)")
