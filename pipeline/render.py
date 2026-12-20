r"""
pipeline/render.py - render every scene of a video with Manim.

Draft = 540x960 at 15 fps (fast, for checking flow). Final = 1080x1920 at 30 fps.
Manim's -ql/-qh presets force landscape sizes, so this script passes the resolution itself.
Output goes to videos/<id>/renders/, and renders/manifest_<quality>.json records each scene's
file and its exact length for assemble.py.

Usage:
  .venv\Scripts\python.exe pipeline\render.py videos\001-slug [--final] [--scenes scene_01 scene_02]
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pipeline.common import ROOT, load_storyboard, log, media_duration, rel, scene_class_name, video_dir

QUALITY = {
    "draft": {"resolution": "540,960", "fps": 15, "folder": "960p15"},
    "final": {"resolution": "1080,1920", "fps": 30, "folder": "1920p30"},
}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("video")
    ap.add_argument("--final", action="store_true", help="full quality 1080x1920 @ 30 fps (default: draft)")
    ap.add_argument("--scenes", nargs="*", help="only these scene ids")
    ap.add_argument("--workers", type=int, help="parallel Manim processes (default: half the CPU threads)")
    args = ap.parse_args()

    vdir = video_dir(args.video)
    sb = load_storyboard(vdir)
    if sb.get("format", "vertical") != "vertical":
        sys.exit("Only the vertical format is supported in v1.")
    scenes_py = vdir / "scenes.py"
    if not scenes_py.exists():
        sys.exit(f"{rel(scenes_py)} is missing. Write the Manim scenes first (one class per storyboard scene).")
    missing = [s["id"] for s in sb["scenes"] if s.get("duration_sec") is None]
    if missing:
        sys.exit(f"These scenes have no duration yet, run tts.py first: {', '.join(missing)}")

    quality = "final" if args.final else "draft"
    q = dict(QUALITY[quality])
    if quality == "final" and sb.get("fps"):
        # Match the owner's recording (e.g. 24 fps) so animations and footage share one frame rate.
        q["fps"] = int(sb["fps"])
    q["folder"] = f"{q['resolution'].split(',')[1]}p{q['fps']}"
    ids = args.scenes or [s["id"] for s in sb["scenes"]]
    classes = [scene_class_name(i) for i in ids]
    renders = vdir / "renders"
    renders.mkdir(exist_ok=True)

    # Each Manim process pays about 25 s to start (imports, font set-up), so scenes are split into
    # as many batches as there are workers, and each batch runs in its own process and media folder.
    workers = max(1, min(args.workers or (os.cpu_count() or 4) // 2, len(classes)))
    batches = [list(zip(ids, classes))[i::workers] for i in range(workers)]
    procs = []
    log(f"Rendering {len(classes)} scene(s) at {quality} quality ({q['resolution'].replace(',', 'x')} @ {q['fps']} fps) "
        f"in {workers} parallel process(es)...")
    t0 = time.time()
    for w, batch in enumerate(batches):
        cmd = [sys.executable, "-m", "manim", "-r", q["resolution"], "--fps", str(q["fps"]),
               "--media_dir", str(renders / f"w{w}"), "--progress_bar", "none", "-v", "WARNING",
               str(scenes_py), *[c for _, c in batch]]
        procs.append(subprocess.Popen(cmd, cwd=ROOT))
    codes = [p.wait() for p in procs]
    if any(codes):
        sys.exit(f"Manim failed in {sum(1 for c in codes if c)} worker(s). See the messages above.")
    log(f"Rendered in {time.time() - t0:.0f}s")

    where = {}
    for w, batch in enumerate(batches):
        for sid, cls in batch:
            where[sid] = renders / f"w{w}" / "videos" / scenes_py.stem / q["folder"] / f"{cls}.mp4"
    manifest_path = renders / f"manifest_{quality}.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8")) if manifest_path.exists() else {}
    manifest.update({"quality": quality, "fps": q["fps"], "resolution": q["resolution"]})
    files = manifest.setdefault("scenes", {})
    for sid, cls in zip(ids, classes):
        mp4 = where[sid]
        if not mp4.exists():
            sys.exit(f"Expected output missing: {rel(mp4)}")
        dur = media_duration(mp4)
        target = next(s["duration_sec"] for s in sb["scenes"] if s["id"] == sid)
        flag = "" if abs(dur - target) < 0.6 else "   <-- check: differs from the voice length"
        files[sid] = {"file": rel(mp4), "duration": round(dur, 3)}
        log(f"  {sid}: {dur:6.2f}s video for {target:6.2f}s voice{flag}")
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    log(f"Manifest: {rel(manifest_path)}")


if __name__ == "__main__":
    main()
