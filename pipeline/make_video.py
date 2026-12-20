r"""
pipeline/make_video.py - one command from an approved storyboard to a video.

Runs tts.py -> render.py -> assemble.py in order. Draft by default (fast, 540x960 with voice
and subtitles, for checking flow); --final for the full-quality export.

Usage:
  .venv\Scripts\python.exe pipeline\make_video.py videos\001-slug [--final] [--skip-tts] [--no-music]
"""
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pipeline.common import ROOT, log, video_dir


def run(script: str, *args: str) -> None:
    cmd = [sys.executable, str(ROOT / "pipeline" / script), *args]
    log(f"\n=== {script} {' '.join(args)} ===")
    if subprocess.run(cmd, cwd=ROOT).returncode != 0:
        sys.exit(f"Stopped: {script} failed.")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("video")
    ap.add_argument("--final", action="store_true")
    ap.add_argument("--skip-tts", action="store_true", help="reuse existing audio")
    ap.add_argument("--no-music", action="store_true")
    args = ap.parse_args()
    v = str(video_dir(args.video))
    q = ["--final"] if args.final else []
    if not args.skip_tts:
        run("tts.py", v)
    run("render.py", v, *q)
    run("assemble.py", v, *q, *(["--no-music"] if args.no_music else []))
    log("\nAll steps finished.")


if __name__ == "__main__":
    main()
