r"""
pipeline/voice_clone.py - storyboard narration -> one voice file per scene in the owner's cloned voice,
with word timings, for the animated videos.

Voice: Chatterbox 0.1.7 (open source, MIT), cloned from a short reference clip, using the settings
chosen by ear (voice/settings.json: "primary" = Voice 4, "backup" = Voice 1). Each scene is checked
by listening back with faster-whisper: if too many words came out wrong, the scene is made again
with a new seed (up to --tries times) and the best take is kept.

Word timings: faster-whisper times the spoken words, and those times are laid onto the exact
script words, so captions always show the approved text. A scene may have "speak" (what the voice
says, e.g. "Shitij" so the name is pronounced right) beside "narration" (what the captions show).
Scenes with no narration (the outro) get silence of their set duration.

Pauses (changed 23 Dec 2026): a line is always voiced in ONE take, so the voice never restarts mid-line with
another pitch or pace. A "[pause]" mark (in the narration and in "speak") is then cut into that take at the
word break: the quiet between the two words is replaced by PAUSE_SEC of silence, with a short fade (FADE_SEC)
on each side, and the word timings are moved to match. The mark is never spoken or captioned (pauses.py).

Pace: a line that reads faster than VOICE_WORDS_PER_SEC is slowed gently (at most MAX_SLOWDOWN) with
FFmpeg's atempo, which keeps the pitch.

Usage:
  python pipeline/voice_clone.py videos/003-slug --voice-dir <folder with reference.wav and settings.json>
         [--voice primary|backup] [--only scene_03] [--force] [--tries 3] [--device cpu|cuda]
"""
from __future__ import annotations

import argparse
import difflib
import hashlib
import json
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np
import soundfile as sf

from brand.tokens import FADE_SEC, MAX_SLOWDOWN, PAUSE_SEC, VOICE_WORDS_PER_SEC
from pipeline import pauses
from pipeline.common import SR, load_storyboard, log, save_storyboard, video_dir

MAX_WRONG = 0.15        # share of words allowed to come back different before a retake
TAIL_SEC = 0.25         # silence kept after the last word of a scene


def norm(word: str) -> str:
    return re.sub(r"[^a-z0-9]", "", word.lower().replace("₹", ""))


def wrong_share(said: list[str], heard: list[str]) -> float:
    a, b = [norm(w) for w in said if norm(w)], [norm(w) for w in heard if norm(w)]
    if not a:
        return 0.0
    m = difflib.SequenceMatcher(a=a, b=b, autojunk=False)
    same = sum(bl.size for bl in m.get_matching_blocks())
    return 1 - same / len(a)


def lay_times(script: str, heard: list[dict], duration: float) -> list[dict]:
    """Give every script word a start and end, taken from the matching heard word or spread between neighbours."""
    tokens = script.split()
    a = [norm(t) for t in tokens]
    b = [norm(h["word"]) for h in heard]
    times: list = [None] * len(tokens)
    for blk in difflib.SequenceMatcher(a=a, b=b, autojunk=False).get_matching_blocks():
        for k in range(blk.size):
            h = heard[blk.b + k]
            times[blk.a + k] = (h["start"], h["end"])
    # Fill gaps (words heard differently, numbers said as words) by spreading them evenly.
    i = 0
    while i < len(tokens):
        if times[i] is not None:
            i += 1
            continue
        j = i
        while j < len(tokens) and times[j] is None:
            j += 1
        t0 = times[i - 1][1] if i > 0 else 0.0
        t1 = times[j][0] if j < len(tokens) else max(t0 + 0.3 * (j - i), duration - TAIL_SEC)
        step = max(0.05, (t1 - t0) / (j - i))
        for k in range(i, j):
            times[k] = (round(t0 + step * (k - i), 3), round(t0 + step * (k - i + 1), 3))
        i = j
    return [{"w": t, "ws": " ", "start": round(s, 3), "end": round(e, 3)} for t, (s, e) in zip(tokens, times)]


def slow_down(audio: np.ndarray, factor: float) -> np.ndarray:
    """Stretch the audio `factor` times longer (1.0-1.05) without changing its pitch (FFmpeg atempo)."""
    if factor <= 1.001:
        return audio
    with tempfile.TemporaryDirectory() as d:
        src, dst = Path(d) / "in.wav", Path(d) / "out.wav"
        sf.write(src, audio, SR)
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(src), "-filter:a", f"atempo={1 / factor:.4f}",
                        "-ar", str(SR), "-ac", "1", str(dst)], check=True)
        out, _ = sf.read(dst, dtype="float32")
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("video")
    ap.add_argument("--voice-dir", required=True)
    ap.add_argument("--voice", default=None, help="primary or backup (default: the storyboard's choice)")
    ap.add_argument("--only")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--tries", type=int, default=3)
    ap.add_argument("--device", default="cpu")
    args = ap.parse_args()

    vdir = video_dir(args.video)
    sb = load_storyboard(vdir)
    vd = Path(args.voice_dir)
    settings_all = json.loads((vd / "settings.json").read_text(encoding="utf-8"))
    which = args.voice or sb.get("voice") or "primary"
    st = settings_all[which]
    ref = str(vd / "reference.wav") if (vd / "reference.wav").exists() else None  # None: the model's own stock voice (tests)
    audio_dir = vdir / "audio"
    audio_dir.mkdir(exist_ok=True)

    import torch
    from chatterbox.tts import ChatterboxTTS
    from faster_whisper import WhisperModel
    torch.set_num_threads(max(1, torch.get_num_threads()))
    t0 = time.time()
    tts = ChatterboxTTS.from_pretrained(device=args.device)
    asr = WhisperModel("small.en", device="cpu", compute_type="int8")
    log(f"Voice and listener ready in {time.time() - t0:.0f}s ({which})")

    spoken_total, made, gen_total = 0.0, 0, 0.0
    for idx, scene in enumerate(sb["scenes"]):
        sid = scene["id"]
        if args.only and sid != args.only:
            continue
        text = scene.get("narration", "").strip()
        say = scene.get("speak", text).strip()
        wav = audio_dir / f"{sid}.wav"
        key = f"{which}|{st}|{say}|{text}|one take, pace {VOICE_WORDS_PER_SEC}" + (f"|pause {PAUSE_SEC}" if pauses.has_pauses(say + text) else "")
        h = hashlib.sha1(key.encode("utf-8")).hexdigest()[:12]
        if not args.force and scene.get("narration_hash") == h and wav.exists():
            log(f"  {sid}: unchanged, kept")
            continue
        if not say:
            dur = float(scene.get("duration_sec") or 3.0)
            sf.write(wav, np.zeros(int(dur * SR), dtype=np.float32), SR)
            scene.update({"duration_sec": dur, "audio": f"audio/{wav.name}", "words": [], "narration_hash": h})
            continue
        say_pieces, text_pieces = pauses.check_split(say, text, sid)
        n_pauses = len(say_pieces) - 1
        say_all = " ".join(p for p in say_pieces if p)
        text_all = " ".join(p for p in text_pieces if p)
        best = None
        for attempt in range(args.tries):
            seed = int(st["seed"]) + 7919 * idx + 104729 * attempt
            torch.manual_seed(seed)
            t1 = time.time()
            out = tts.generate(say_all, audio_prompt_path=ref, temperature=st["temperature"],
                               exaggeration=st["exaggeration"], cfg_weight=st["cfg_weight"])
            gen_total += time.time() - t1
            audio = out.squeeze(0).numpy().astype(np.float32)
            if tts.sr != SR:
                import librosa
                audio = librosa.resample(audio, orig_sr=tts.sr, target_sr=SR)
            import librosa  # installed with Chatterbox; faster-whisper expects 16 kHz audio
            segs, _ = asr.transcribe(librosa.resample(audio, orig_sr=SR, target_sr=16000), language="en",
                                     word_timestamps=True, beam_size=1)
            heard = [{"word": w.word.strip(), "start": w.start, "end": w.end} for s_ in segs for w in (s_.words or [])]
            wrong = wrong_share(say_all.split(), [x["word"] for x in heard])
            # The word "pause" heard where the script has none means a mark was spoken: never keep that take.
            spoke_mark = (sum(norm(x["word"]) == "pause" for x in heard)
                          > sum(norm(w) == "pause" for w in say_all.split()))
            if spoke_mark:
                wrong = max(wrong, 1.0)
            if best is None or wrong < best[0]:
                best = (wrong, audio, heard, attempt + 1, spoke_mark)
            if wrong <= MAX_WRONG:
                break
        wrong, audio, heard, takes, spoke_mark = best
        if spoke_mark:
            raise SystemExit(f"Build stopped: the voice said 'pause' in {sid}; a pause mark reached the voice.")
        # Pace: slow a fast line gently, and move the heard word times with it.
        factor = 1.0
        if heard and heard[-1]["end"] - heard[0]["start"] > 0.5:
            rate = len(say_all.split()) / (heard[-1]["end"] - heard[0]["start"])
            factor = min(1 + MAX_SLOWDOWN, max(1.0, rate / VOICE_WORDS_PER_SEC))
        if factor > 1.001:
            audio = slow_down(audio, factor)
            heard = [{**x, "start": x["start"] * factor, "end": x["end"] * factor} for x in heard]
        # The end of the line: keep a short tail after the last word, and fade it out so nothing is chopped.
        if heard:
            audio = audio[: min(len(audio), int((heard[-1]["end"] + TAIL_SEC) * SR))]
        audio = pauses.fade(audio, SR, FADE_SEC, "out")
        dur_take = len(audio) / SR
        say_times = lay_times(say_all, heard, dur_take)
        text_times = lay_times(text_all, heard, dur_take)
        # Pauses: cut the silence in at each word break of the one take.
        cuts, si = [], 0
        for kk in range(n_pauses):
            si += len(say_pieces[kk].split())
            if 0 < si < len(say_times):
                cuts.append(pauses.quiet_span(audio, SR, say_times[si - 1]["end"], say_times[si]["start"]))
        audio, move = pauses.insert_pauses(audio, SR, cuts, PAUSE_SEC, FADE_SEC)
        words = [{**w, "start": round(move(w["start"], True), 3), "end": round(move(w["end"]), 3)} for w in text_times]
        pauses.check_words(words, sid)
        sf.write(wav, audio, SR)
        dur = round(len(audio) / SR, 3)
        scene.update({"duration_sec": dur, "audio": f"audio/{wav.name}", "words": words,
                      "narration_hash": h, "voice_check": {"takes": takes, "words_off": round(wrong, 2)}})
        if n_pauses:
            scene["voice_check"]["pauses"] = n_pauses
        if factor > 1.001:
            scene["voice_check"]["slowed"] = round(factor - 1, 3)
        spoken_total += dur
        made += 1
        flag = "  CHECK BY EAR" if wrong > MAX_WRONG else ""
        log(f"  {sid}: {dur:5.1f}s, take {takes}, {round(wrong * 100)}% words off, "
            f"slowed {round((factor - 1) * 100)}%{flag}")
    save_storyboard(vdir, sb)
    if spoken_total:
        log(f"Voice done: {made} scene(s), {spoken_total:.0f}s of speech in {gen_total / 60:.1f} min "
            f"({gen_total / spoken_total:.1f}x the speech length).")


if __name__ == "__main__":
    main()
