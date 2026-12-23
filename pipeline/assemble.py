r"""
pipeline/assemble.py - join the rendered scenes, lay the voice (and optional music) under them,
burn the subtitles in, and export one MP4.

Sync: each scene's voice file is placed at the measured start of that scene's video clip, so
frame rounding in one scene never drifts into the next. The voice is loudness-normalised to
about -16 LUFS; music sits 20 dB under it (or the storyboard's music_db) with a fade in and out.

Usage:
  .venv\Scripts\python.exe pipeline\assemble.py videos\001-slug [--final] [--no-subs] [--no-music] [--out name.mp4]
A storyboard with "captions": false gets no subtitles drawn on the video.
Outputs: final/draft_vertical.mp4 or final/final_vertical.mp4
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np
import soundfile as sf

from pipeline.common import ROOT, SR, ffmpeg_exe, load_storyboard, log, media_duration, rel, video_dir
from pipeline.subtitles import write_subtitles

VOICE_LUFS = -16
MUSIC_LUFS = -36   # default: 20 dB under the voice; a storyboard's "music_db" (e.g. -17) sets it per video


def build_voice_track(vdir: Path, sb: dict, manifest: dict) -> tuple[Path, dict, float]:
    """Place each scene's wav at its clip's start; return (path, timeline, total_sec)."""
    timeline, t = {}, 0.0
    for s in sb["scenes"]:
        d = manifest["scenes"][s["id"]]["duration"]
        timeline[s["id"]] = d
        t += d
    total = t
    track = np.zeros(int(round(total * SR)) + SR, dtype=np.float32)
    start = 0.0
    for s in sb["scenes"]:
        a, sr = sf.read(vdir / s["audio"], dtype="float32")
        if sr != SR:
            sys.exit(f"{s['audio']} is {sr} Hz, expected {SR}")
        if a.ndim > 1:
            a = a.mean(axis=1)
        i0 = int(round(start * SR))
        n = min(len(a), len(track) - i0)
        track[i0:i0 + n] += a[:n]
        start += timeline[s["id"]]
    track = track[: int(round(total * SR))]
    path = vdir / "audio" / "voice_track.wav"
    sf.write(path, track, SR)
    return path, timeline, total


def measured_lufs(path: Path) -> float:
    """Integrated loudness of a file (EBU R128), measured over the whole file."""
    r = subprocess.run([ffmpeg_exe(), "-hide_banner", "-nostats", "-i", str(path), "-af", "loudnorm=print_format=json",
                        "-f", "null", "-"], capture_output=True, text=True)
    m = re.search(r"\{[^{}]*\"input_i\"[^{}]*\}", r.stderr)
    if not m:
        sys.exit("Could not measure the voice loudness.")
    return float(json.loads(m.group(0))["input_i"])


def _looped(music: Path, total: float, out_dir: Path) -> Path:
    """A track shorter than the video is joined to itself with a 2-second crossfade, so it carries on smoothly
    instead of jumping back to its start."""
    import math
    import subprocess
    probe = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(music)],
                           capture_output=True, text=True).stdout.strip()
    d = float(probe or 0)
    if not d or d >= total + 1:
        return music
    n = math.ceil((total + 1 - d) / (d - 2)) + 1
    ins, chain = [], "[0:a]"
    for k in range(n):
        ins += ["-i", str(music)]
    parts = []
    for k in range(1, n):
        parts.append(f"{chain}[{k}:a]acrossfade=d=2:c1=tri:c2=tri[x{k}]")
        chain = f"[x{k}]"
    out = out_dir / "music_looped.wav"
    subprocess.run([ffmpeg_exe(), "-y", "-hide_banner", "-loglevel", "error", *ins, "-filter_complex", ";".join(parts),
                    "-map", chain, str(out)], check=True)
    log(f"Music is {d:.0f} s for a {total:.0f} s video: joined to itself {n} times with 2 s crossfades")
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("video")
    ap.add_argument("--final", action="store_true")
    ap.add_argument("--no-subs", action="store_true")
    ap.add_argument("--no-music", action="store_true")
    ap.add_argument("--out", help="output file name inside final/ (default: <quality>_vertical.mp4)")
    args = ap.parse_args()

    vdir = video_dir(args.video)
    sb = load_storyboard(vdir)
    quality = "final" if args.final else "draft"
    manifest_path = vdir / "renders" / f"manifest_{quality}.json"
    if not manifest_path.exists():
        sys.exit(f"{rel(manifest_path)} missing. Run render.py{' --final' if args.final else ''} first.")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    missing = [s["id"] for s in sb["scenes"] if s["id"] not in manifest["scenes"]]
    if missing:
        sys.exit(f"Not rendered yet at {quality} quality: {', '.join(missing)}")

    voice, timeline, total = build_voice_track(vdir, sb, manifest)
    (vdir / "renders" / "timeline.json").write_text(json.dumps(timeline, indent=2), encoding="utf-8")
    log(f"Voice track {total:.1f}s -> {rel(voice)}")

    concat = vdir / "renders" / f"concat_{quality}.txt"
    concat.write_text("".join(f"file '{(ROOT / manifest['scenes'][s['id']]['file']).as_posix()}'\n" for s in sb["scenes"]),
                      encoding="utf-8")

    subs = None
    if not args.no_subs:
        _, subs = write_subtitles(vdir, timeline)
        if sb.get("captions") is False:
            subs = None  # subtitles.srt is still written for the record, but nothing is drawn on the video

    music = None
    if not args.no_music and sb.get("music"):
        m = ROOT / sb["music"]
        if m.exists():
            music = m
        else:
            log(f"Music file not found, continuing without it: {sb['music']}")

    out_dir = vdir / "final"
    out_dir.mkdir(exist_ok=True)
    out = out_dir / (args.out or f"{quality}_vertical.mp4")

    cmd = [ffmpeg_exe(), "-y", "-hide_banner", "-loglevel", "error", "-stats",
           "-f", "concat", "-safe", "0", "-i", str(concat), "-i", str(voice)]
    # One fixed gain for the whole voice track (23 Dec 2026): measured first, then applied evenly, with a limiter
    # that only touches peaks. The old one-pass loudnorm rode the level up in every gap and down when speech came back.
    gain = VOICE_LUFS - measured_lufs(voice)
    log(f"Voice levelled as one track: {gain:+.1f} dB")
    filters = [f"[1:a]volume={gain:.2f}dB,alimiter=limit=0.84:level=false,aresample=48000[voice]"]
    if music:
        music_lufs = VOICE_LUFS + float(sb.get("music_db", MUSIC_LUFS - VOICE_LUFS))   # music_db: dB under the voice
        log(f"Music at {music_lufs:g} LUFS, {VOICE_LUFS - music_lufs:g} dB under the voice")
        music = _looped(music, total, out_dir)
        cmd += ["-stream_loop", "-1", "-i", str(music)]
        fade_out = max(0.0, total - 3.0)
        filters.append(f"[2:a]atrim=0:{total:.3f},loudnorm=I={music_lufs}:TP=-6:LRA=11,aresample=48000,"
                       f"afade=t=in:d=2,afade=t=out:st={fade_out:.3f}:d=3[music]")
        filters.append("[voice][music]amix=inputs=2:duration=first:normalize=0[a]")
    else:
        filters.append("[voice]anull[a]")
    vf = "[0:v]format=yuv420p"
    if subs:
        # Run from the video folder so the subtitle path has no drive letter or backslashes to escape.
        vf += f",subtitles=filename={subs.name}:fontsdir=../../assets/fonts"
    vf += "[v]"
    filters.insert(0, vf)
    preset, crf = ("medium", "18") if args.final else ("veryfast", "26")
    cmd += ["-filter_complex", ";".join(filters), "-map", "[v]", "-map", "[a]",
            "-c:v", "libx264", "-preset", preset, "-crf", crf, "-c:a", "aac", "-b:a", "192k",
            "-movflags", "+faststart", "-shortest", str(out)]

    log(f"Encoding {quality} video...")
    t0 = time.time()
    result = subprocess.run(cmd, cwd=vdir)
    if result.returncode != 0:
        sys.exit(f"FFmpeg failed (exit {result.returncode}).")
    dur = media_duration(out)
    log(f"Done in {time.time() - t0:.0f}s: {rel(out)} ({dur:.1f}s, {out.stat().st_size / 1e6:.1f} MB)"
        f"{'' if subs else ', no subtitles'}{', with music' if music else ', no music'}")


if __name__ == "__main__":
    main()
