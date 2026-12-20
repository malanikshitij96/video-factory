r"""
pipeline/common.py - small helpers shared by every pipeline script.
"""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

SR = 24000  # Kokoro's sample rate


def video_dir(arg: str) -> Path:
    """Accept 'videos/001-slug', '001-slug' or a full path; return the video folder."""
    p = Path(arg)
    if not p.is_absolute():
        p = (ROOT / p) if p.parts and p.parts[0] == "videos" else (ROOT / "videos" / p)
    if not p.is_dir():
        sys.exit(f"Video folder not found: {p}")
    return p


def load_storyboard(vdir: Path) -> dict:
    path = Path(vdir) / "storyboard.json"
    if not path.exists():
        sys.exit(f"No storyboard.json in {vdir}")
    return json.loads(path.read_text(encoding="utf-8"))


def save_storyboard(vdir: Path, sb: dict) -> None:
    (Path(vdir) / "storyboard.json").write_text(json.dumps(sb, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def scene_class_name(scene_id: str) -> str:
    """'scene_01' -> 'Scene01'. The class in scenes.py must use this name."""
    return "".join(part.capitalize() for part in scene_id.split("_"))


def ffmpeg_exe(tool: str = "ffmpeg") -> str:
    """Prefer the portable copy in tools/ffmpeg, else whatever is on PATH."""
    local = ROOT / "tools" / "ffmpeg" / "bin" / f"{tool}.exe"
    if local.exists():
        return str(local)
    found = shutil.which(tool)
    if found:
        return found
    sys.exit(f"{tool} not found. Expected {local} or {tool} on PATH (see README).")


def media_duration(path: Path) -> float:
    """Length of a video or audio file in seconds, read with PyAV (no ffprobe needed)."""
    import av
    with av.open(str(path)) as c:
        if c.duration:
            return c.duration / 1_000_000
        s = c.streams[0]
        return float(s.duration * s.time_base)


def rel(path: Path) -> str:
    try:
        return str(Path(path).resolve().relative_to(ROOT))
    except ValueError:
        return str(path)


def log(msg: str) -> None:
    print(msg, flush=True)
