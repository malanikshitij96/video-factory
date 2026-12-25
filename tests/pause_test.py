r"""
tests/pause_test.py - checks that "[pause]" marks become silence and are never spoken or captioned.

Run by .github/workflows/test-pauses.yml with the voice model's own stock voice (no private voice sample).
1. Broken marks ("[pause", "(pause)", "pause]") and mismatched marks stop the build.
2. A short test line with two marks is voiced by pipeline/voice_clone.py.
3. The silences inside the line are measured, the line is transcribed again, and the captions are built.
It fails if a pause is shorter than PAUSE_SEC, if "pause" is heard, or if a mark reaches the captions.
Since 23 Dec 2026 the line is voiced in one take and the pauses are cut in afterwards: it also fails if a
cut clicks (sound right at the edge of a pause) or if the line was slowed by more than MAX_SLOWDOWN.
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import numpy as np
import soundfile as sf

from brand.tokens import MAX_SLOWDOWN, PAUSE_SEC
from pipeline import pauses

LINE = "Basic pay is the base of your salary. [pause] Most other parts are worked out from it. [pause] So it matters."


def broken_marks_stop() -> None:
    for bad in ("One [pause two", "One (pause) two", "One pause] two"):
        try:
            pauses.check_split(bad, bad, "test")
        except SystemExit:
            continue
        raise SystemExit(f"FAIL: '{bad}' was not stopped")
    try:
        pauses.check_split("One [pause] two", "One two", "test")
        raise SystemExit("FAIL: mismatched marks were not stopped")
    except SystemExit as e:
        if str(e).startswith("FAIL"):
            raise
    print("broken or mismatched marks stop the build: yes")


def silences(audio: np.ndarray, sr: int, min_sec: float = 0.25) -> list[float]:
    """Lengths of quiet stretches (10 ms windows 40 dB below the peak) inside the line, not at its ends."""
    win = int(sr * 0.01)
    n = len(audio) // win
    rms = np.sqrt(np.mean(audio[: n * win].reshape(n, win) ** 2, axis=1))
    quiet = rms <= rms.max() * 10 ** (-40 / 20)
    runs, start = [], None
    for i, q in enumerate(quiet):
        if q and start is None:
            start = i
        if not q and start is not None:
            if start > 0:  # ignore silence at the very start
                runs.append((i - start) * 0.01)
            start = None
    return [round(r, 2) for r in runs if r >= min_sec]


def main() -> None:
    broken_marks_stop()
    vdir = ROOT / "videos" / "998-pause-test"
    (vdir / "audio").mkdir(parents=True, exist_ok=True)
    sb = {"video_id": "998-pause-test", "title": "Pause test", "format": "vertical",
          "scenes": [{"id": "scene_01", "narration": LINE, "template": "title_card", "content": {"title": "Test"}}]}
    (vdir / "storyboard.json").write_text(json.dumps(sb, indent=1), encoding="utf-8")
    vd = Path("/tmp/stock-voice")
    vd.mkdir(exist_ok=True)
    (vd / "settings.json").write_text(json.dumps(
        {"primary": dict(seed=11, temperature=0.8, exaggeration=0.5, cfg_weight=0.5)}), encoding="utf-8")  # stock defaults
    subprocess.run([sys.executable, "pipeline/voice_clone.py", str(vdir), "--voice-dir", str(vd), "--tries", "2"],
                   cwd=ROOT, check=True)

    sb = json.loads((vdir / "storyboard.json").read_text(encoding="utf-8"))
    scene = sb["scenes"][0]
    audio, sr = sf.read(vdir / scene["audio"], dtype="float32")
    gaps = silences(audio, sr)
    print(f"line length {len(audio) / sr:.2f}s; pause setting {PAUSE_SEC}s; silences measured inside the line: {gaps}")

    import librosa
    from faster_whisper import WhisperModel
    segs, _ = WhisperModel("small.en", device="cpu", compute_type="int8").transcribe(
        librosa.resample(audio, orig_sr=sr, target_sr=16000), language="en")
    heard = " ".join(s.text.strip() for s in segs)
    print(f"heard: {heard}")

    caption_words = " ".join(w["w"] for w in scene["words"])
    print(f"caption words: {caption_words}")
    gap_after = []
    for i in range(1, len(scene["words"])):
        g = scene["words"][i]["start"] - scene["words"][i - 1]["end"]
        if g >= 0.3:
            gap_after.append((scene["words"][i - 1]["w"], round(g, 2)))
    print(f"gaps in word timings: {gap_after}")

    from pipeline.subtitles import write_subtitles
    srt_path, _ = write_subtitles(vdir)
    srt_text = srt_path.read_text(encoding="utf-8")
    print("subtitles:\n" + srt_text.strip())

    # A cut must not click: the sound just before and just after each pause is faded to (near) nothing.
    peak = float(np.abs(audio).max()) or 1.0
    z = np.abs(audio) <= peak * 1e-4
    edges = [i for i in range(1, len(z)) if z[i] != z[i - 1]]
    runs = [(edges[k], edges[k + 1]) for k in range(len(edges) - 1) if z[edges[k]] and edges[k + 1] - edges[k] >= int(sr * 0.4)]
    loud_edges = [round(max(abs(audio[a - 1]), abs(audio[b])) / peak, 3) for a, b in runs if a > 0 and b < len(audio)]
    print(f"pauses cut in: {len(runs)}; sound at their edges (share of peak): {loud_edges}")
    slowed = scene["voice_check"].get("slowed", 0)
    print(f"takes: {scene['voice_check']['takes']}; slowed by {round(slowed * 100)}%")

    problems = []
    if any(x > 0.02 for x in loud_edges):
        problems.append("a cut at a pause clicks")
    if slowed > MAX_SLOWDOWN + 1e-6:
        problems.append("the line was slowed by more than the limit")
    if "pause" in srt_text.lower():
        problems.append("a mark reached the subtitles")
    if len([g for g in gaps if g >= PAUSE_SEC - 0.02]) < 2:
        problems.append("fewer than two pauses of the set length")
    if "pause" in heard.lower():
        problems.append("the word 'pause' was heard")
    if "pause" in caption_words.lower() or "[" in caption_words:
        problems.append("a mark reached the caption words")
    if len(gap_after) < 2 or [w for w, _ in gap_after][:2] != ["salary.", "it."]:
        problems.append("word timings don't show the two pauses after 'salary.' and 'it.'")
    print("RESULT: " + ("pass" if not problems else "FAIL: " + "; ".join(problems)))
    if problems:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
