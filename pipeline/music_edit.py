r"""
pipeline/music_edit.py - cut the music to the picture.

Builds one music track ("stem") for the whole video from a plan of pieces of the song, so its drops,
breaks and quiet parts land on the moments in the talk: a drop on the introduction, silence on a
dramatic pause, a breakdown under a question. Pieces are cut on the song's beats (see the beat grid
from the kit's kit/beats.py) and joined with tiny crossfades so it still sounds like one song.

Plan in <video>/music.json, times in seconds on the edited reel's clock (before the cover frame):
  {"track": "music/night-drive.mp3", "gain_db": -15,
   "pieces": [{"at": 0.0, "from": 6.543, "len": 40.0}, {"at": 40.0, "from": 85.03, "len": 12.2}],
   "stops":  [[9.95, 10.50]],                       # music silent here (a dramatic pause)
   "hits":   [{"at": 10.50, "sfx": "boom.wav", "gain": 0.6}]}   # from the kit's kit/sfx folder
finish.py mixes the stem under the voice and ducks it while you speak.

Usage: .venv\Scripts\python.exe pipeline\music_edit.py videos\003-slug [--until 32]
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from pipeline.common import ffmpeg_exe, log, rel, video_dir  # noqa: E402
from pipeline.kit_words import KIT  # noqa: E402

XF = 0.04  # crossfade at each join, short enough to keep the beat tight
SR = 48000


def build_stem(vdir: Path, until: float | None = None) -> Path:
    plan = json.loads((vdir / "music.json").read_text(encoding="utf-8"))
    track = vdir / plan["track"]
    pieces = [p for p in plan["pieces"] if until is None or p["at"] < until]
    end = max(p["at"] + p["len"] for p in pieces)
    if until is not None:
        end = min(end, until)

    cmd = [ffmpeg_exe(), "-y", "-hide_banner", "-loglevel", "error"]
    g, labels = [], []
    for i, p in enumerate(pieces):
        cmd += ["-ss", f"{p['from']:.3f}", "-t", f"{p['len'] + XF:.3f}", "-i", str(track)]
        ms = int(p["at"] * 1000)
        fades = f"afade=t=in:d={XF}" + (f",afade=t=out:st={p['len']:.3f}:d={XF}" if i < len(pieces) - 1 else "")
        g.append(f"[{i}:a]aresample={SR},aformat=channel_layouts=stereo,{fades},adelay={ms}|{ms}[p{i}]")
        labels.append(f"[p{i}]")
    n = len(pieces)
    hits = [h for h in plan.get("hits", []) if until is None or h["at"] < until]
    for j, h in enumerate(hits):
        cmd += ["-i", str(KIT / "kit" / "sfx" / h["sfx"])]
        ms = int(h["at"] * 1000)
        g.append(f"[{n + j}:a]aresample={SR},aformat=channel_layouts=stereo,volume={h.get('gain', 0.6)},adelay={ms}|{ms}[h{j}]")
    stops = "".join(f",volume=0:enable='between(t,{a},{b})'" for a, b in plan.get("stops", []))
    fade = float(plan.get("end_fade", 0)) if until is None else 0
    tail = f",afade=t=out:st={end - fade:.3f}:d={fade}" if fade else ""
    g.append(f"{''.join(labels)}amix=inputs={n}:normalize=0:duration=longest,volume={plan.get('gain_db', -15)}dB{stops},"
             f"atrim=0:{end:.3f}{tail}[mus]")
    if hits:
        g.append(f"[mus]{''.join(f'[h{j}]' for j in range(len(hits)))}amix=inputs={1 + len(hits)}:normalize=0:duration=first[out]")
    else:
        g.append("[mus]anull[out]")
    out = vdir / "work" / "music_stem.wav"
    cmd += ["-filter_complex", ";".join(g), "-map", "[out]", "-c:a", "pcm_s16le", "-ar", str(SR), str(out)]
    subprocess.run(cmd, check=True)
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Cut the music to the picture from music.json.")
    ap.add_argument("video")
    ap.add_argument("--until", type=float, help="only build the first N seconds (for a quick test)")
    a = ap.parse_args()
    vdir = video_dir(a.video)
    log(f"Music stem: {rel(build_stem(vdir, a.until))}")
