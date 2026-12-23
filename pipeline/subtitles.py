r"""
pipeline/subtitles.py - word timings from the storyboard -> subtitles.srt and subtitles.ass

The words come from Kokoro (written by tts.py), so the text is exactly the approved script.
.srt is for uploading to YouTube; .ass is burned into the video by assemble.py, with the
subtitle block positioned above the phone-app button zone.

Usage:
  .venv\Scripts\python.exe pipeline\subtitles.py videos\001-slug
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from brand.tokens import (FONT, SCENE_GAP_SEC, SUB_FONT_PX, SUB_MARGIN_SIDE_PX, SUB_MARGIN_V_PX, SUB_MAX_WORDS,
                          SUB_OUTLINE, SUB_TEXT)
from pipeline import pauses
from pipeline.common import load_storyboard, log, rel, video_dir

MAX_CUE_SEC = 3.5
MIN_CUE_SEC = 0.7
SENTENCE_END = ".?!"
SOFT_BREAK = ",;:"
QUOTES = "\"')"


def scene_starts(sb: dict, timeline: dict | None = None) -> dict:
    """Start time of each scene in the final video. Uses measured clip lengths when given."""
    starts, t = {}, 0.0
    for s in sb["scenes"]:
        starts[s["id"]] = t
        if timeline and s["id"] in timeline:
            t += timeline[s["id"]]
        else:
            t += (s.get("duration_sec") or 0) + SCENE_GAP_SEC
    return starts


def timed_words(sb: dict, starts: dict) -> list[dict]:
    """Flatten all scenes into display words with absolute times. Punctuation sticks to the previous word."""
    out = []
    for s in sb["scenes"]:
        base = starts[s["id"]]
        for w in s.get("words", []):
            text = w["w"]
            is_punct = not any(ch.isalnum() for ch in text)
            if is_punct or w.get("start") is None or w.get("end") is None:
                if out and not text.isspace():
                    out[-1]["text"] += text
                    if w.get("end") is not None:
                        out[-1]["end"] = max(out[-1]["end"], base + w["end"])
                continue
            out.append({"text": text, "start": base + w["start"], "end": base + w["end"]})
    return out


def build_cues(words: list[dict]) -> list[dict]:
    cues, cur = [], []

    def flush():
        if cur:
            cues.append({"text": " ".join(x["text"] for x in cur), "start": cur[0]["start"], "end": cur[-1]["end"]})
            cur.clear()

    # Words remaining until the end of the sentence, for each word.
    to_end, n = [0] * len(words), 0
    for i in range(len(words) - 1, -1, -1):
        t = words[i]["text"].rstrip(QUOTES)
        n = 0 if (t and t[-1] in SENTENCE_END) else n + 1
        to_end[i] = n

    for i, w in enumerate(words):
        cur.append(w)
        text = w["text"].rstrip(QUOTES)
        ends_sentence = bool(text) and text[-1] in SENTENCE_END
        soft = bool(text) and text[-1] in SOFT_BREAK
        # Avoid leaving one or two orphan words: stretch a cue slightly to finish the sentence.
        limit = SUB_MAX_WORDS + 2 if to_end[i] <= 2 else SUB_MAX_WORDS
        if (ends_sentence
                or len(cur) >= limit
                or (soft and len(cur) >= 3)
                or (cur[-1]["end"] - cur[0]["start"] > MAX_CUE_SEC)):
            flush()
    flush()

    # Give each cue a little hang time, but never overlap the next one.
    for i, c in enumerate(cues):
        c["end"] = max(c["end"] + 0.15, c["start"] + MIN_CUE_SEC)
        if i + 1 < len(cues):
            c["end"] = min(c["end"], cues[i + 1]["start"] - 0.02)
    return cues


def srt_time(t: float) -> str:
    ms = int(round(t * 1000))
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02}:{m:02}:{s:02},{ms:03}"


def ass_time(t: float) -> str:
    cs = int(round(t * 100))
    h, cs = divmod(cs, 360_000)
    m, cs = divmod(cs, 6_000)
    s, cs = divmod(cs, 100)
    return f"{h}:{m:02}:{s:02}.{cs:02}"


def ass_color(hex_color: str, alpha: int = 0) -> str:
    h = hex_color.lstrip("#")
    return f"&H{alpha:02X}{h[4:6]}{h[2:4]}{h[0:2]}".upper()


def write_subtitles(vdir: Path, timeline: dict | None = None) -> tuple[Path, Path]:
    sb = load_storyboard(vdir)
    words = timed_words(sb, scene_starts(sb, timeline))
    if not words:
        sys.exit("No word timings in the storyboard. Run tts.py first.")
    cues = build_cues(words)
    for c in cues:  # a pause mark must never be captioned
        pauses.check_clean(c["text"], "captions", "the subtitles")

    srt = vdir / "subtitles.srt"
    srt.write_text("".join(f"{i}\n{srt_time(c['start'])} --> {srt_time(c['end'])}\n{c['text']}\n\n"
                           for i, c in enumerate(cues, 1)), encoding="utf-8")

    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
WrapStyle: 0
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,{FONT},{SUB_FONT_PX},{ass_color(SUB_TEXT)},&H00FFFFFF,{ass_color(SUB_OUTLINE)},&H80000000,-1,0,0,0,100,100,0,0,1,4,0,2,{SUB_MARGIN_SIDE_PX},{SUB_MARGIN_SIDE_PX},{SUB_MARGIN_V_PX},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    events = "".join(f"Dialogue: 0,{ass_time(c['start'])},{ass_time(c['end'])},Default,,0,0,0,,{c['text']}\n" for c in cues)
    ass = vdir / "subtitles.ass"
    ass.write_text(header + events, encoding="utf-8")

    longest = max(len(c["text"].split()) for c in cues)
    log(f"Subtitles: {len(cues)} cues, longest {longest} words -> {rel(srt)}, {rel(ass)}")
    return srt, ass


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("video")
    ap.add_argument("--timeline", help="renders/timeline.json from assemble.py (measured scene lengths)")
    args = ap.parse_args()
    vdir = video_dir(args.video)
    timeline = json.loads(Path(args.timeline).read_text(encoding="utf-8")) if args.timeline else None
    write_subtitles(vdir, timeline)


if __name__ == "__main__":
    main()
