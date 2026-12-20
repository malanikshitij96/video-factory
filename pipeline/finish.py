r"""
pipeline/finish.py - the one final step for every recorded video (replaces video 002's compose.py).

Takes the talking-head kit's rendered reel (captions and graphics already on it) and, in one FFmpeg
pass, adds: the cover image as the first half-second, the full-screen brand slides with fades,
captions on the slides (spoken words from the kit's transcript, at most 6 per line), a music bed
about 20 dB under the voice, a whoosh as each slide arrives, and loudness for phones (-14 LUFS).

Settings in <video>/finish.json, for example:
  {"job": "ctc-v2", "reel": "reel-v1.mp4", "music": "tools/aigent-talking-head/kit/music/vinyl-velocity.mp3",
   "music_under_voice_db": 20, "cover_seconds": 0.5,
   "slide_file": "work/manim_{id}/videos/slides/1920p24/{id}.mp4"}
Slide times come from <video>/slides.json ({"S1": {"start": 31.8, "end": 41.6}, ...}, on the reel's clock).

Usage:
  .venv\Scripts\python.exe pipeline\finish.py videos\003-slug            # final, 1080x1920
  .venv\Scripts\python.exe pipeline\finish.py videos\003-slug --preview  # quick 540x960 check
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
from brand import tokens  # noqa: E402
from pipeline.common import ROOT, ffmpeg_exe, log, media_duration, rel, video_dir  # noqa: E402
from pipeline.kit_words import KIT, reel_words  # noqa: E402

FADE = 0.3
WHOOSH = KIT / "kit" / "sfx" / "F-cinematic-woosh-648729.mp3"


def loudness(path: Path) -> float:
    r = subprocess.run([ffmpeg_exe(), "-hide_banner", "-nostats", "-i", str(path), "-vn", "-af",
                        "ebur128=framelog=quiet", "-f", "null", "-"], capture_output=True, text=True)
    m = re.findall(r"I:\s+(-?[\d.]+) LUFS", r.stderr)
    return float(m[-1]) if m else -16.0


def ass_time(t: float) -> str:
    cs = int(round(t * 100))
    h, cs = divmod(cs, 360000)
    m, cs = divmod(cs, 6000)
    s, cs = divmod(cs, 100)
    return f"{h}:{m:02}:{s:02}.{cs:02}"


def ass_colour(hex_rgb: str, alpha: str = "00") -> str:
    r, g, b = hex_rgb[1:3], hex_rgb[3:5], hex_rgb[5:7]
    return f"&H{alpha}{b}{g}{r}".upper()


def slide_subtitles(words, slides: dict, offset: float, out: Path) -> int:
    """Captions only while a slide is up (the kit's own captions are under the slide there)."""
    events = []
    for s in slides.values():
        a, b = float(s["start"]), float(s["end"])
        inside = [w for w in words if w[0] >= a - 0.05 and w[1] <= b + 0.3]
        line: list = []
        for w in inside + [None]:
            if w is not None:
                line.append(w)
            ends = w is None or len(line) == 6 or re.search(r"[.?!,]$", w[2])
            if line and ends:
                t0, t1 = max(line[0][0], a), min(line[-1][1], b)
                if t1 - t0 > 0.15:
                    events.append(f"Dialogue: 0,{ass_time(t0 + offset)},{ass_time(t1 + offset)},Default,,0,0,0,,"
                                  + " ".join(x[2] for x in line))
                line = []
    head = f"""[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,{tokens.FONT},{tokens.SUB_FONT_PX},{ass_colour(tokens.TEXT)},&H00FFFFFF,{ass_colour(tokens.BG)},&H80000000,-1,0,0,0,100,100,0,0,1,4,0,2,{tokens.SUB_MARGIN_SIDE_PX},{tokens.SUB_MARGIN_SIDE_PX},{tokens.SUB_MARGIN_V_PX},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    out.write_text(head + "\n".join(events) + "\n", encoding="utf-8")
    return len(events)


def main() -> None:
    ap = argparse.ArgumentParser(description="Final mix: cover, slides, slide captions, music, loudness.")
    ap.add_argument("video")
    ap.add_argument("--preview", action="store_true", help="quick 540x960 check instead of the full-quality file")
    args = ap.parse_args()
    t_start = time.perf_counter()

    vdir = video_dir(args.video)
    cfg = json.loads((vdir / "finish.json").read_text(encoding="utf-8"))
    slides = {k: v for k, v in json.loads((vdir / "slides.json").read_text(encoding="utf-8")).items()
              if isinstance(v, dict)}
    job = cfg["job"]
    reel = KIT / "jobs" / job / cfg.get("reel", "reel-v1.mp4")
    plan = vdir / "music.json"
    music = None if plan.exists() else ROOT / cfg["music"]
    cover = vdir / cfg.get("cover", "final/cover.png")
    cover_s = float(cfg.get("cover_seconds", 0.5)) if cover.exists() else 0.0
    work = vdir / "work"
    total = media_duration(reel)

    subs = work / "slide_subs.ass"
    n_subs = slide_subtitles(reel_words(job), slides, cover_s, subs) if cfg.get("slide_captions", True) else 0
    voice_i = loudness(reel)
    music_i = voice_i - float(cfg.get("music_under_voice_db", 20))
    if music is None:
        from pipeline.music_edit import build_stem
        music = build_stem(vdir)  # cut to the picture from music.json, on the reel's clock
    log(f"reel {total:.2f}s, cover {cover_s}s, {len(slides)} slides/cards, {n_subs} slide captions, "
        f"voice {voice_i:.1f} LUFS, music {'cut to the picture' if plan.exists() else f'{music_i:.1f} LUFS'}")

    fps = 24
    cmd = [ffmpeg_exe(), "-y", "-hide_banner", "-loglevel", "error", "-stats", "-i", str(reel)]
    xf = 0.3 if cover_s else 0.0  # the cover dissolves into the video (hides the kit's fade-in from black)
    cmd += ["-loop", "1", "-framerate", str(fps), "-t", f"{(cover_s + xf) or 0.04:.3f}", "-i", str(cover if cover_s else reel)]
    for sid, s in slides.items():
        f = cfg["slide_file"].format(id=sid)
        cmd += ["-i", str(vdir / (f[:-4] + ".mov" if s.get("overlay") else f))]  # transparent cards are .mov
    music_idx = 2 + len(slides)
    cmd += (["-i", str(music)] if plan.exists() else ["-stream_loop", "-1", "-i", str(music)])
    for _ in slides:
        cmd += ["-i", str(WHOOSH)]

    g = ["[0:v]fps=24,format=yuv420p,setsar=1[base]"]
    last = "[base]"
    for k, (sid, s) in enumerate(slides.items(), start=2):
        a, b = float(s["start"]), float(s["end"])
        g.append(f"[{k}:v]fps=24,format=yuva420p,trim=0:{b - a:.3f},setpts=PTS-STARTPTS+{a}/TB,"
                 f"fade=t=in:st={a}:d={FADE}:alpha=1,fade=t=out:st={b - FADE:.3f}:d={FADE}:alpha=1[s{k}]")
        g.append(f"{last}[s{k}]overlay=0:0:eof_action=pass:enable='between(t,{a},{b})'[v{k}]")
        last = f"[v{k}]"
    if cover_s:
        g.append(f"[1:v]scale=1080:1920,fps=24,format=yuv420p,setsar=1[cov]")
        g.append(f"{last}settb=AVTB[mainv]")
        g.append(f"[cov]settb=AVTB[covtb]")
        g.append(f"[covtb][mainv]xfade=transition=fade:duration={xf}:offset={cover_s}[joined]")
        last = "[joined]"
    fontsdir = (ROOT / "assets" / "fonts").as_posix().replace(":", "\\:")
    subs_path = subs.as_posix().replace(":", "\\:")
    scale = ",scale=540:960" if args.preview else ""
    if n_subs:
        g.append(f"{last}subtitles=filename='{subs_path}':fontsdir='{fontsdir}'{scale},format=yuv420p[vout]")
    else:
        g.append(f"{last}{scale[1:] or 'null'},format=yuv420p[vout]")

    ms = int(cover_s * 1000)
    if plan.exists():
        # the stem is already cut and levelled; it dips while the voice speaks (sidechain ducking)
        g.append(f"[0:a]aresample=48000,adelay={ms}|{ms},asplit=2[voice][sc]")
        g.append(f"[{music_idx}:a]aresample=48000,adelay={ms}|{ms}[mus]")
        g.append("[mus][sc]sidechaincompress=threshold=0.03:ratio=5:attack=15:release=350:makeup=1[music]")
    else:
        g.append(f"[0:a]aresample=48000,adelay={ms}|{ms}[voice]")
        g.append(f"[{music_idx}:a]atrim=0:{total + cover_s:.3f},aresample=48000,loudnorm=I={music_i:.1f}:TP=-8:LRA=11,"
                 f"afade=t=in:d=1.5,afade=t=out:st={total + cover_s - 3:.3f}:d=3[music]")
    labels = ["[voice]", "[music]"]
    for j, s in enumerate(slides.values()):
        t = int(max(0.0, float(s["start"]) - 0.15 + cover_s) * 1000)
        g.append(f"[{music_idx + 1 + j}:a]aresample=48000,volume=0.35,adelay={t}|{t}[fx{j}]")
        labels.append(f"[fx{j}]")
    g.append(f"{''.join(labels)}amix=inputs={len(labels)}:duration=first:normalize=0,"
             f"loudnorm=I=-14:TP=-1.5:LRA=11,aresample=48000[aout]")

    script = work / "finish_filters.txt"
    script.write_text(";\n".join(g), encoding="utf-8")
    out = vdir / "final" / ("preview.mp4" if args.preview else "final.mp4")
    out.parent.mkdir(exist_ok=True)
    preset, crf = ("veryfast", "23") if args.preview else ("medium", "19")
    cmd += ["-/filter_complex", str(script), "-map", "[vout]", "-map", "[aout]", "-t", f"{total + cover_s:.3f}",
            "-c:v", "libx264", "-preset", preset, "-crf", crf, "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(out)]
    subprocess.run(cmd, check=True)

    secs = round(time.perf_counter() - t_start, 1)
    log_path = work / "timings.json"
    hist = json.loads(log_path.read_text(encoding="utf-8")) if log_path.exists() else {}
    hist["finish_preview_s" if args.preview else "finish_final_s"] = secs
    log_path.write_text(json.dumps(hist, indent=2) + "\n", encoding="utf-8")
    log(f"Done: {rel(out)} ({media_duration(out):.1f}s, {out.stat().st_size / 1e6:.0f} MB, "
        f"{loudness(out):.1f} LUFS) in {secs / 60:.1f} min")


if __name__ == "__main__":
    main()
