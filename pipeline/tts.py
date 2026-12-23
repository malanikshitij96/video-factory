r"""
pipeline/tts.py - storyboard narration -> one voice file per scene, with word timings.

For every scene it writes audio/scene_NN.wav (24 kHz mono), then writes back into
storyboard.json: duration_sec, the audio path, and a "words" list with each word's start and
end time. A joined preview (audio/voice_preview.wav) lets you listen to the whole voiceover.
Scenes whose narration has not changed since the last run are skipped unless --force.
A "[pause]" mark in the narration becomes PAUSE_SEC of silence (brand/tokens.py) and is never spoken.

Usage:
  .venv\Scripts\python.exe pipeline\tts.py videos\001-slug [--voice af_heart] [--speed 1.0] [--only scene_03] [--force]
"""
from __future__ import annotations

import argparse
import hashlib
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
sys.stdout.reconfigure(encoding="utf-8")

import numpy as np
import soundfile as sf

from brand.tokens import PAUSE_SEC, SCENE_GAP_SEC
from pipeline import pauses
from pipeline.common import SR, load_storyboard, log, rel, save_storyboard, video_dir

REPO = "hexgrad/Kokoro-82M"   # open weights, downloaded once into the Hugging Face cache


def lang_for(voice: str) -> str:
    """Kokoro voice names start with the language letter: af_/am_ American, bf_/bm_ British, hf_/hm_ Hindi."""
    return voice[0] if voice and voice[0] in "abhefjzip" else "a"


def synth(pipe, text: str, voice: str, speed: float):
    """Return (audio, words). Word times are offset so they are relative to the whole scene file."""
    parts, words, offset = [], [], 0.0
    for r in pipe(text, voice=voice, speed=speed):
        if r.audio is None:
            continue
        a = r.audio.numpy().astype(np.float32)
        for t in (r.tokens or []):
            st = None if t.start_ts is None else round(offset + float(t.start_ts), 3)
            en = None if t.end_ts is None else round(offset + float(t.end_ts), 3)
            words.append({"w": t.text, "ws": t.whitespace, "start": st, "end": en})
        parts.append(a)
        offset += len(a) / SR
    audio = np.concatenate(parts) if parts else np.zeros(0, dtype=np.float32)
    return audio, words


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("video")
    ap.add_argument("--voice", help="override the storyboard voice")
    ap.add_argument("--speed", type=float, default=1.0)
    ap.add_argument("--only", help="regenerate just this scene id, e.g. scene_03")
    ap.add_argument("--force", action="store_true", help="regenerate even if the narration is unchanged")
    args = ap.parse_args()

    vdir = video_dir(args.video)
    sb = load_storyboard(vdir)
    voice = args.voice or sb.get("voice") or "af_heart"
    sb["voice"] = voice
    audio_dir = vdir / "audio"
    audio_dir.mkdir(exist_ok=True)

    from kokoro import KPipeline  # slow import, so after the argument checks
    t0 = time.time()
    pipe = KPipeline(lang_code=lang_for(voice), repo_id=REPO)
    log(f"Kokoro ready ({voice}) in {time.time() - t0:.1f}s")

    total, made = 0.0, 0
    for scene in sb["scenes"]:
        sid = scene["id"]
        text = scene["narration"].strip()
        key = f"{voice}|{args.speed}|{text}" + (f"|pause {PAUSE_SEC}" if pauses.has_pauses(text) else "")
        h = hashlib.sha1(key.encode("utf-8")).hexdigest()[:12]
        wav = audio_dir / f"{sid}.wav"
        if args.only and sid != args.only:
            total += scene.get("duration_sec") or 0
            continue
        if not args.force and scene.get("narration_hash") == h and wav.exists():
            log(f"  {sid}: unchanged, kept ({scene['duration_sec']:.2f}s)")
            total += scene["duration_sec"]
            continue
        t1 = time.time()
        pieces, _ = pauses.check_split(text, text, sid)
        chunks, words, off = [], [], 0.0
        for k, piece in enumerate(pieces):
            if k:
                chunks.append(pauses.silence(SR, PAUSE_SEC))
                off += PAUSE_SEC
            if not piece:
                continue
            a, ws = synth(pipe, piece, voice, args.speed)
            if len(pieces) > 1:  # trim the piece's own leading/trailing silence so each pause is exactly PAUSE_SEC
                lo, hi = pauses.edges(a, SR)
                lo = lo if k > 0 else 0
                hi = hi if k < len(pieces) - 1 else len(a)
                a = a[lo:hi]
                cut = lo / SR
                ws = [{**w, "start": None if w["start"] is None else round(max(0.0, w["start"] - cut) + off, 3),
                       "end": None if w["end"] is None else round(max(0.0, w["end"] - cut) + off, 3)} for w in ws]
            if words and ws and not words[-1]["ws"]:
                words[-1]["ws"] = " "
            words += ws
            chunks.append(a)
            off += len(a) / SR
        audio = np.concatenate(chunks) if chunks else np.zeros(0, dtype=np.float32)
        pauses.check_words(words, sid)
        sf.write(wav, audio, SR)
        dur = round(len(audio) / SR, 3)
        scene.update({"duration_sec": dur, "audio": f"audio/{wav.name}", "words": words, "narration_hash": h})
        timed = sum(1 for w in words if w["start"] is not None)
        log(f"  {sid}: {dur:5.2f}s, {timed} timed words, generated in {time.time() - t1:.1f}s -> {rel(wav)}")
        total += dur
        made += 1

    save_storyboard(vdir, sb)

    # Joined preview with the same breath between scenes that the video will have.
    gap = np.zeros(int(SCENE_GAP_SEC * SR), dtype=np.float32)
    chunks = []
    for scene in sb["scenes"]:
        p = vdir / scene.get("audio", f"audio/{scene['id']}.wav")
        if p.exists():
            a, _ = sf.read(p, dtype="float32")
            chunks += [a, gap]
    if chunks:
        preview = audio_dir / "voice_preview.wav"
        sf.write(preview, np.concatenate(chunks), SR)
        log(f"Preview: {rel(preview)}")

    n = len(sb["scenes"])
    log(f"Done: {made} scene(s) generated, {n} total. Voice length {total:.1f}s + gaps {SCENE_GAP_SEC * n:.1f}s "
        f"= about {total + SCENE_GAP_SEC * n:.0f}s of video. Storyboard updated.")


if __name__ == "__main__":
    main()
