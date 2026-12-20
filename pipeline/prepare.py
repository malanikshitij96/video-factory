r"""
pipeline/prepare.py - turn the owner's raw phone recording into a clean, standard take.

  1. Video: upright 1080x1920 at a steady frame rate. Optionally zooms in just enough to push
     a watermark strip at the top or bottom out of the frame (width is trimmed to keep 9:16).
  2. Audio: removes mains hum and rumble, then background noise (gentle or strong FFmpeg chain).
  3. Joins the two into recording/take1_prepared.mp4, ready for transcription and editing.

Settings live in <video>/prepare.json, for example:
  {"source": "recording/take1.mp4", "fps": 24,
   "crop": {"top": 186, "bottom": 180}, "audio": "gentle"}
"crop" is the number of pixels to remove from the top and bottom (after rotation); leave it out
when there is no watermark. "audio" is one of: none, gentle, strong. "speed" (optional, e.g. 1.033)
plays picture and voice that much faster, voice pitch unchanged, to fit a length limit.

Usage:
  .venv\Scripts\python.exe pipeline\prepare.py videos\003-slug            # everything
  .venv\Scripts\python.exe pipeline\prepare.py videos\003-slug --video    # video only
  .venv\Scripts\python.exe pipeline\prepare.py videos\003-slug --audio    # audio only, then join
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from pipeline.common import ffmpeg_exe, log, media_duration, rel, video_dir  # noqa: E402

W, H = 1080, 1920

# Mains hum in India is 50 Hz. Notch it, cut rumble under the voice, and roll off the
# high whine above speech. Then the noise remover works on what is left.
HUM_AND_RUMBLE = "bandreject=f=50:width_type=h:w=8,highpass=f=80,highpass=f=80,lowpass=f=9500"
AUDIO_CHAINS = {
    "none": "anull",
    "gentle": f"{HUM_AND_RUMBLE},afftdn=nr=12:nf=-42:tn=1",
    "strong": f"{HUM_AND_RUMBLE},afftdn=nr=24:nf=-38:tn=1,anlmdn=s=0.0005:p=0.002:r=0.006",
}


def run(cmd: list[str]) -> None:
    subprocess.run(cmd, check=True)


def crop_filter(crop: dict | None) -> str:
    """Zoom so the top/bottom strips fall outside the frame, keeping 9:16."""
    if not crop:
        return f"scale={W}:{H}:flags=lanczos"
    top, bottom = int(crop.get("top", 0)), int(crop.get("bottom", 0))
    kh = H - top - bottom
    kw = round(kh * 9 / 16 / 2) * 2
    kh = round(kw * 16 / 9 / 2) * 2
    x, y = (W - kw) // 2, top
    return f"crop={kw}:{kh}:{x}:{y},scale={W}:{H}:flags=lanczos"


def prepare_video(vdir: Path, cfg: dict, out: Path) -> None:
    src = vdir / cfg.get("source", "recording/take1.mp4")
    fps = int(cfg.get("fps", 30))
    speed = float(cfg.get("speed", 1.0))
    vf = f"{crop_filter(cfg.get('crop'))},setpts=PTS/{speed},fps={fps},setsar=1,format=yuv420p"
    run([ffmpeg_exe(), "-y", "-hide_banner", "-loglevel", "error", "-stats", "-i", str(src), "-an",
         "-vf", vf, "-c:v", "libx264", "-preset", "medium", "-crf", "17", str(out)])


def prepare_audio(vdir: Path, cfg: dict, out: Path) -> None:
    src = vdir / cfg.get("source", "recording/take1.mp4")
    mode = cfg.get("audio", "gentle")
    if mode not in AUDIO_CHAINS:
        sys.exit(f'Unknown "audio" setting "{mode}". Use one of: {", ".join(AUDIO_CHAINS)}')
    af = AUDIO_CHAINS[mode]
    speed = float(cfg.get("speed", 1.0))
    if speed != 1.0:
        af += f",atempo={speed}"  # faster without raising the pitch of the voice
    run([ffmpeg_exe(), "-y", "-hide_banner", "-loglevel", "error", "-i", str(src), "-vn",
         "-ac", "1", "-ar", "48000", "-af", af, "-c:a", "pcm_s16le", str(out)])


def join(video: Path, audio: Path, out: Path) -> None:
    run([ffmpeg_exe(), "-y", "-hide_banner", "-loglevel", "error", "-i", str(video), "-i", str(audio),
         "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-shortest",
         "-movflags", "+faststart", str(out)])


def main() -> None:
    ap = argparse.ArgumentParser(description="Prepare the raw recording: upright, steady, watermark out, noise down.")
    ap.add_argument("video")
    ap.add_argument("--video", dest="only_video", action="store_true", help="only make the prepared picture")
    ap.add_argument("--audio", dest="only_audio", action="store_true", help="only clean the sound, then join")
    args = ap.parse_args()

    vdir = video_dir(args.video)
    cfg_path = vdir / "prepare.json"
    if not cfg_path.exists():
        sys.exit(f"No prepare.json in {rel(vdir)} (see the top of this script for the format)")
    cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
    work = vdir / "work"
    work.mkdir(exist_ok=True)
    pic, voice = work / "prepared_video.mp4", work / "voice_clean.wav"
    final = vdir / "recording" / "take1_prepared.mp4"
    timings = {}

    if not args.only_audio:
        t = time.perf_counter()
        log(f"Video: {cfg.get('fps', 30)} fps, crop {cfg.get('crop') or 'none'} -> {rel(pic)}")
        prepare_video(vdir, cfg, pic)
        timings["video_s"] = round(time.perf_counter() - t, 1)
    if not args.only_video:
        t = time.perf_counter()
        log(f"Audio: {cfg.get('audio', 'gentle')} cleaning -> {rel(voice)}")
        prepare_audio(vdir, cfg, voice)
        timings["audio_s"] = round(time.perf_counter() - t, 1)
        if not pic.exists():
            sys.exit("No prepared picture yet; run without --audio first.")
        t = time.perf_counter()
        join(pic, voice, final)
        timings["join_s"] = round(time.perf_counter() - t, 1)
        log(f"Done: {rel(final)} ({media_duration(final):.1f} s)")

    log_path = work / "timings.json"
    history = json.loads(log_path.read_text(encoding="utf-8")) if log_path.exists() else {}
    history["prepare"] = {**history.get("prepare", {}), **timings}
    log_path.write_text(json.dumps(history, indent=2) + "\n", encoding="utf-8")
    log("Minutes: " + ", ".join(f"{k[:-2]} {v / 60:.1f}" for k, v in timings.items()))


if __name__ == "__main__":
    main()
