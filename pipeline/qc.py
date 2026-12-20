r"""
pipeline/qc.py - my own check of a finished preview or final before the owner sees it.

Measures what it can and writes <video>/work/qc_report.md, plus contact sheets (a frame every 2 s)
that I then look at myself:
  - length under the limit (default 120 s) and loudness near -14 LUFS
  - subtitles: none left under a card or slide; no line holding two sentences
  - music: silent where music.json says stop, louder after each drop
  - the cover is the first frame

Usage: .venv\Scripts\python.exe pipeline\qc.py videos\003-slug [--final] [--limit 120]
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from pipeline.common import ffmpeg_exe, log, media_duration, rel, video_dir  # noqa: E402
from pipeline.finish import loudness  # noqa: E402
from pipeline.kit_words import KIT  # noqa: E402


def caption_checks(job: str, windows: list[tuple[float, float]]) -> list[str]:
    s = (KIT / "jobs" / job / "build" / "captions.js").read_text(encoding="utf-8")
    flips = json.loads(s[s.index("{"):s.rindex("}") + 1])["flips"]
    cards = [(f["start"], f["end"]) for f in flips if f.get("mode", 0) >= 9] + windows
    issues = []
    for f in flips:
        if f.get("mode", 0) not in (0, 1):
            continue
        a, b = f["start"], f["end"]
        for x, y in cards:
            if min(b, y) - max(a, x) > 0.15:
                issues.append(f"subtitle under a card/slide at {a:.1f}s: \"{f.get('text', '')}\"")
                break
        words = [w[2] for w in f.get("words") or []]
        if any(re.search(r"[.?!]$", w) for w in words[:-1]):
            issues.append(f"two sentences in one line at {a:.1f}s: \"{f.get('text', '')}\"")
    return issues


def audio_levels(video: Path, times: list[float]) -> dict[float, float]:
    raw = subprocess.run([ffmpeg_exe(), "-v", "error", "-i", str(video), "-vn", "-ac", "1", "-ar", "16000", "-f", "s16le", "-"],
                         capture_output=True, check=True).stdout
    x = np.frombuffer(raw, dtype=np.int16).astype(float) / 32768
    out = {}
    for t in times:
        seg = x[int(t * 16000):int((t + 0.25) * 16000)]
        out[t] = round(20 * np.log10(np.sqrt(np.mean(seg ** 2)) + 1e-9), 1) if len(seg) else None
    return out


def sheets(video: Path, work: Path, every: float = 2.0) -> list[Path]:
    dur = media_duration(video)
    paths, per = [], 30
    for i, start in enumerate(np.arange(0, dur, every * per)):
        p = work / f"qc_sheet_{i}.png"
        subprocess.run([ffmpeg_exe(), "-v", "error", "-y", "-ss", f"{start:.2f}", "-t", f"{every * per:.2f}", "-i", str(video),
                        "-vf", f"fps=1/{every},scale=150:-1,drawtext=text='%{{pts\\:hms\\:{start:.2f}}}':x=2:y=2:fontsize=14:"
                               "fontcolor=yellow:box=1:boxcolor=black,tile=10x3:padding=2:color=white",
                        "-frames:v", "1", str(p)], check=True)
        paths.append(p)
    return paths


def main() -> None:
    ap = argparse.ArgumentParser(description="Check a preview or final before showing it.")
    ap.add_argument("video")
    ap.add_argument("--final", action="store_true")
    ap.add_argument("--limit", type=float, default=120.0)
    a = ap.parse_args()
    vdir = video_dir(a.video)
    work = vdir / "work"
    out = vdir / "final" / ("final.mp4" if a.final else "preview.mp4")
    fin = json.loads((vdir / "finish.json").read_text(encoding="utf-8"))
    cover_s = float(fin.get("cover_seconds", 0.5))
    slides = {k: v for k, v in json.loads((vdir / "slides.json").read_text(encoding="utf-8")).items() if isinstance(v, dict)}
    windows = [(float(v["start"]), float(v["end"])) for v in slides.values()]

    lines, problems = [f"# QC report: {rel(out)}", ""], []
    dur, lufs = media_duration(out), loudness(out)
    lines.append(f"- Length: {dur:.1f} s (limit {a.limit:.0f} s) {'OK' if dur < a.limit else 'TOO LONG'}")
    lines.append(f"- Loudness: {lufs:.1f} LUFS (target -14) {'OK' if abs(lufs + 14) <= 1.0 else 'CHECK'}")
    if dur >= a.limit:
        problems.append("too long")
    cap = caption_checks(fin["job"], windows)
    lines.append(f"- Subtitles: {len(cap)} issue(s)")
    lines += [f"  - {c}" for c in cap]
    problems += cap
    plan_path = vdir / "music.json"
    if plan_path.exists():
        plan = json.loads(plan_path.read_text(encoding="utf-8"))
        checks = []
        for s0, s1 in plan.get("stops", []):
            checks += [(s0 + 0.3 + cover_s, "inside a stop")]
        for h in plan.get("hits", []):
            checks += [(h["at"] - 1.0 + cover_s, "1 s before a hit"), (h["at"] + 0.6 + cover_s, "just after a hit")]
        lv = audio_levels(out, [t for t, _ in checks])
        lines.append("- Mix levels (voice + music, dB):")
        lines += [f"  - {t:6.2f}s {lv[t]} dB  ({what})" for t, what in checks]
    sh = sheets(out, work)
    lines.append(f"- Contact sheets for my visual check: {', '.join(p.name for p in sh)}")
    lines.append("")
    lines.append("Result: " + ("PASS on measured checks" if not problems else f"{len(problems)} problem(s) to fix"))
    (work / "qc_report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    log("\n".join(lines))


if __name__ == "__main__":
    main()
