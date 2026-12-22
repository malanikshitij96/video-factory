r"""
factory/export_frames.py - one still from the middle of each screen of a built video, for review.

Downloads <id>.mp4 and storyboard.json from Drive > Video Factory > Ready (or Posted) > <id>, takes a
full-size PNG from the middle of each scene, and writes them to frames/<id>/ (00-cover.png, 01.png, ...).
The workflow encrypts the folder for the owner's review key before it leaves the runner, so nothing of the
video is readable in the public repository. Plain code: no AI is used.
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from factory import google_api as g  # noqa: E402

SCENE_GAP_SEC = 0.3   # each scene's video is its voice plus this breath (brand/tokens.py); the cover has none


def main(vid: str) -> None:
    root = g.drive_folder("Video Factory")
    folder = None
    for name in ("Ready", "Posted"):
        parent = g.drive_find(name, root, folder=True)
        hit = parent and g.drive_find(vid, parent["id"], folder=True)
        if hit:
            folder = hit["id"]
            break
    if not folder:
        raise SystemExit(f"Video {vid} isn't in Drive.")
    work = ROOT / "logs" / "frames"
    work.mkdir(parents=True, exist_ok=True)
    mp4 = g.drive_download(g.drive_find(f"{vid}.mp4", folder)["id"], work / f"{vid}.mp4")
    sb = json.loads(g.drive_download(g.drive_find("storyboard.json", folder)["id"], work / "sb.json").read_text(encoding="utf-8"))
    out = ROOT / "frames" / vid
    out.mkdir(parents=True, exist_ok=True)
    t = 0.0
    for i, s in enumerate(sb["scenes"]):
        length = float(s.get("duration_sec") or 0) + (0 if s.get("template") == "cover_card" else SCENE_GAP_SEC)
        mid = t + length / 2
        name = "00-cover.png" if s.get("template") == "cover_card" else f"{i:02d}.png"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{mid:.3f}", "-i", str(mp4), "-frames:v", "1", str(out / name)],
                       check=True)
        t += length
    print(f"{len(list(out.glob('*.png')))} stills", flush=True)


if __name__ == "__main__":
    main(sys.argv[1])
