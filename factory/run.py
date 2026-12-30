r"""
factory/run.py - the steps GitHub runs. Everything private (scripts, voice sample, music, videos)
comes from the private content repository or Drive and goes back to Drive; GitHub's public log
shows only the video number, step names and timings.

  python -m factory.run build 003                         build the video, save it to Drive/Ready/<id>
  python -m factory.run publish-youtube 003                     after the owner approves: public upload + captions
  python -m factory.run post-instagram                    post the next approved video as a Reel
  python -m factory.run refresh-instagram-token           print nothing; save a fresh token as a secret
  python -m factory.run preflight 003                     the checks before the voice, alone (opening, length, screens)

Environment (GitHub secrets): CONTENT_DIR (checkout of the private repo), GOOGLE_*, IG_*, POST_TIME_IST
(e.g. 18:23; empty = no publish time, the owner taps Public in YouTube Studio).
"""
from __future__ import annotations

import datetime as dt
import json
import re
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from factory import google_api as g  # noqa: E402
from factory import status as tracker  # noqa: E402

LOGS = ROOT / "logs" / "factory"
IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
STATE = ["ready", "approved", "youtube", "instagram"]


def say(msg: str) -> None:
    """The only thing that reaches GitHub's public log: step names, numbers and timings."""
    print(msg, flush=True)


def step(name: str, cmd: list[str], log_name: str) -> None:
    """Run one step with its own output kept in a private log file (it can contain script words)."""
    LOGS.mkdir(parents=True, exist_ok=True)
    t = time.time()
    with open(LOGS / f"{log_name}.log", "w", encoding="utf-8") as f:
        code = subprocess.run(cmd, cwd=ROOT, stdout=f, stderr=subprocess.STDOUT).returncode
    say(f"  {name}: {'ok' if code == 0 else 'FAILED'} in {(time.time() - t) / 60:.1f} min")
    if code:
        # Show only the error's kind (e.g. "ModuleNotFoundError: ..."), never script lines.
        import re
        lines = (LOGS / f"{log_name}.log").read_text(encoding="utf-8", errors="ignore").splitlines()
        err = next((l for l in reversed(lines) if re.match(r"^[A-Za-z_.]+(Error|Exception|Exit)\b", l)), "")
        if err:
            say(f"  reason: {err[:200]}")
        raise StepFailed(name)


class StepFailed(Exception):
    pass


def content_dir() -> Path:
    p = Path(os.environ.get("CONTENT_DIR", ROOT / "content"))
    if not p.is_dir():
        raise SystemExit("The private content folder isn't there. Check the CONTENT_TOKEN secret.")
    return p


def factory_folders() -> dict:
    root = g.drive_folder("Video Factory")
    return {"root": root, "ready": g.drive_folder("Ready", root), "posted": g.drive_folder("Posted", root)}


def video_folder(vid: str, f: dict) -> tuple[str, str]:
    """Find the video's Drive folder in Ready or Posted; return (folder id, parent id)."""
    for key in ("ready", "posted"):
        hit = g.drive_find(vid, f[key], folder=True)
        if hit:
            return hit["id"], f[key]
    raise SystemExit(f"Video {vid} isn't in Drive yet. Build it first.")


def read_state(folder: str) -> dict:
    f = g.drive_find("state.json", folder)
    if not f:
        return {}
    p = LOGS / "state.json"
    LOGS.mkdir(parents=True, exist_ok=True)
    return json.loads(g.drive_download(f["id"], p).read_text(encoding="utf-8"))


def write_state(folder: str, state: dict) -> None:
    p = LOGS / "state.json"
    p.write_text(json.dumps(state, indent=1), encoding="utf-8")
    g.drive_upload(p, folder, "state.json", "application/json")


# ----------------------------------------------------------------------------- voice
def fetch_voice() -> Path:
    """Put the voice sample and its settings in a private temporary folder for the voice step only.
    They are never in either GitHub repository: the settings come from the encrypted VOICE_SETTINGS
    secret, and the sample from Drive > Video Factory > Voice (uploaded once with setup/upload_voice.py)."""
    import tempfile
    raw = os.environ.get("VOICE_SETTINGS", "")
    if not raw:
        raise SystemExit("The VOICE_SETTINGS secret is missing. See setup/SETUP.md, step 4.")
    d = Path(tempfile.mkdtemp(prefix="v-", dir=os.environ.get("RUNNER_TEMP")))
    os.chmod(d, 0o700)
    (d / "settings.json").write_text(raw, encoding="utf-8")
    root = g.drive_folder("Video Factory")
    voice_folder = g.drive_find("Voice", root, folder=True)
    ref = g.drive_find("reference.wav", voice_folder["id"]) if voice_folder else None
    if not ref:
        shutil.rmtree(d, ignore_errors=True)
        raise SystemExit("The voice sample isn't in Drive > Video Factory > Voice. See setup/SETUP.md, step 4.")
    g.drive_download(ref["id"], d / "reference.wav")
    return d


# ----------------------------------------------------------------------------- build
MAX_LENGTH_SEC = 57   # the owner's rule (29 Dec 2026): every video is at most 57 seconds, from the very first frame


SAFE_PACE_WPS = 2.6   # words a second to assume when no earlier build can be measured (slower than the voice aims for)
PLAN_LIMIT_SEC = 55   # the estimate before a build must be at most this: 2 s of margin under MAX_LENGTH_SEC


def _spoken(scene: dict) -> tuple[int, int]:
    """(spoken words, [pause] marks) in one scene's narration."""
    text = scene.get("narration") or ""
    return len(text.replace("[pause]", " ").split()), text.count("[pause]")


def _fixed_sec(sb: dict) -> float:
    """The parts of the length that aren't speech: a breath after every scene, every [pause], and every silent
    scene (the cover, held screens) at its set length (3 s when none is set, as the voice step does)."""
    from brand.tokens import PAUSE_SEC, SCENE_GAP_SEC
    total = 0.0
    for sc in sb["scenes"]:
        words, marks = _spoken(sc)
        total += SCENE_GAP_SEC + marks * PAUSE_SEC
        if not words:
            total += float(sc.get("duration_sec") or 3.0)
    return total


def _held_rows(sc: dict) -> int:
    """Waterfall rows that appear in this scene. Each stays on screen at least MIN_HOLD_SEC, even past the voice."""
    if sc.get("template") != "waterfall_rows":
        return 0
    c = sc.get("content") or {}
    n = len(c.get("steps") or []) + 2                     # start bar, each step, end bar
    upto = c.get("upto") if c.get("upto") is not None else n
    return max(0, upto - (c.get("shown") or 0)) + (1 if c.get("tag") else 0)


def planned_seconds(sb: dict, pace: float) -> float:
    """The longest the video could run: each scene's words at `pace` plus its pauses (or its held waterfall rows
    when those take longer), a breath after every scene, and every silent scene at its full set length."""
    from brand.tokens import MIN_HOLD_SEC, PAUSE_SEC, SCENE_GAP_SEC
    total = 0.0
    for sc in sb["scenes"]:
        words, marks = _spoken(sc)
        voice = words / pace + marks * PAUSE_SEC if words else float(sc.get("duration_sec") or 3.0)
        total += max(voice, _held_rows(sc) * MIN_HOLD_SEC) + SCENE_GAP_SEC
    return total


def measured_builds() -> list[dict]:
    """Every built video in Drive (Ready and Posted) whose finished length is known: its number, spoken words,
    non-speech seconds, real length and effective pace. Numbers only."""
    f = factory_folders()
    found = []
    for parent in (f["ready"], f["posted"]):
        found += [i for i in g.drive_list(parent) if i["mimeType"] == g.FOLDER and i["name"].isdigit()]
    out = []
    for item in sorted(found, key=lambda i: i["name"]):
        try:
            length = float(read_state(item["id"]).get("length_sec") or 0)
            sbf = g.drive_find("storyboard.json", item["id"])
            if not length or not sbf:
                continue
            sb = json.loads(g.drive_download(sbf["id"], LOGS / "pace-storyboard.json").read_text(encoding="utf-8"))
            words, fixed = sum(_spoken(sc)[0] for sc in sb["scenes"]), _fixed_sec(sb)
            if words and length > fixed:
                out.append({"video": item["name"], "words": words, "fixed": fixed, "length": length,
                            "pace": words / (length - fixed), "storyboard": sb})
        except Exception:
            continue
    return out


def slowest_pace() -> tuple[float, str]:
    """The slowest effective pace (words a second) ever measured on a finished build. Anything that made a video
    longer than its voice (screens held longer, slow lines) counts as slower speech, so estimates err long."""
    builds = measured_builds()
    if not builds:
        return SAFE_PACE_WPS, "no earlier build measured; safe default used"
    slow = min(builds, key=lambda b: b["pace"])
    pace = min(slow["pace"], SAFE_PACE_WPS)
    return pace, f"slowest of {len(builds)} builds: video {slow['video']} at {slow['pace']:.2f} words a second"


def length_gate(vid: str, seconds: float, what: str, detail: str) -> None:
    """Stop the build before anything is made when the estimate is over PLAN_LIMIT_SEC."""
    if seconds <= PLAN_LIMIT_SEC:
        say(f"  length check ({what}): {seconds:.1f} s, within {PLAN_LIMIT_SEC} s (limit {MAX_LENGTH_SEC} s)")
        return
    over = seconds - PLAN_LIMIT_SEC
    tracker.record(vid, "built", "failed", f"{what}: {seconds:.1f} s, {over:.1f} s over {PLAN_LIMIT_SEC} s", say=say)
    raise SystemExit(f"Video {vid} could run up to {seconds:.1f} s ({what}). Builds start only when that is at most "
                     f"{PLAN_LIMIT_SEC} s (the {MAX_LENGTH_SEC}-second limit less 2 s of margin), so nothing was made. "
                     f"{detail} Shorten the script and build again.")


def preflight_length(vid: str, sb: dict) -> None:
    """Before anything is made: the longest the video could run, from the script at the slowest pace ever measured."""
    pace, note = slowest_pace()
    words = sum(_spoken(sc)[0] for sc in sb["scenes"])
    est = planned_seconds(sb, pace)
    say(f"  pace: {note}")
    cut = max(0, int((est - PLAN_LIMIT_SEC) * pace + 0.999))
    length_gate(vid, est, "estimate before the build",
                f"{words} spoken words at {pace:.2f} words a second, with every pause, breath, silent screen and held "
                f"waterfall row. About {cut} words need to go.")


def preflight_opening(vid: str, sb: dict) -> None:
    """Before anything is made: the video opens on its hook, spoken from the first frame, with no cover screen
    (owner's rule, 28 Dec 2026). Storyboards of videos made before the rule carry "legacy_cover": true."""
    scenes = sb.get("scenes") or []
    covers = [sc["id"] for sc in scenes if sc.get("template") == "cover_card"]
    problems = []
    if covers and not sb.get("legacy_cover"):
        problems.append(f"a cover screen ({', '.join(covers)}); the first frame must be the hook, so drop it")
    if scenes and not sb.get("legacy_cover") and not _spoken(scenes[0])[0]:
        problems.append(f"the first screen ({scenes[0]['id']}) has no spoken words; it must be the spoken hook")
    if problems:
        tracker.record(vid, "built", "failed", "opening: " + "; ".join(problems), say=say)
        raise SystemExit(f"Video {vid} doesn't open on its hook: " + "; ".join(problems) + ". Nothing was made.")
    say("  opening check: the first screen is the spoken hook, with no cover")


def estimated_storyboard(sb: dict, pace: float) -> dict:
    """A copy of the storyboard with each scene's length and word timings worked out from its text alone, at
    `pace` words a second plus PAUSE_SEC for every [pause], as the voice step would time them."""
    from brand.tokens import PAUSE_SEC
    out = json.loads(json.dumps(sb))
    for sc in out["scenes"]:
        tokens = (sc.get("narration") or "").replace("[pause]", " [pause] ").split()
        t, words = 0.0, []
        for tok in tokens:
            if tok == "[pause]":
                t += PAUSE_SEC
                continue
            words.append({"word": tok, "start": round(t, 3), "end": round(t + 1 / pace, 3)})
            t += 1 / pace
        sc["words"] = words
        sc["duration_sec"] = round(t, 3) if words else float(sc.get("duration_sec") or 3.0)
    return out


def preflight_screens(vid: str, vdir: Path, sb: dict, pace: float) -> None:
    """Before the voice: run every screen on the estimated timings (nothing is drawn, so it takes a minute or two)
    and stop if any screen would sit still longer than MAX_STILL_SEC, or breaks a layout or hold rule. Timings come
    from the script at `pace`, the slowest pace assumed, so a real screen runs no longer still than the estimate."""
    from brand.tokens import MAX_STILL_SEC
    tmp = ROOT / "logs" / "preflight" / vid
    shutil.rmtree(tmp, ignore_errors=True)
    shutil.copytree(vdir, tmp, ignore=shutil.ignore_patterns("renders", "final", "audio"))
    (tmp / "storyboard.json").write_text(json.dumps(estimated_storyboard(sb, pace), ensure_ascii=False, indent=1),
                                         encoding="utf-8")
    py = sys.executable
    subprocess.run([py, "pipeline/scenes_build.py", str(tmp)], cwd=ROOT, check=True, capture_output=True, text=True)
    from pipeline.common import scene_class_name
    classes = [scene_class_name(sc["id"]) for sc in sb["scenes"]]
    r = subprocess.run([py, "-m", "manim", "--dry_run", "-r", "1080,1920", "--media_dir", str(tmp / "media"),
                        "--progress_bar", "none", "-v", "WARNING", str(tmp / "scenes.py"), *classes],
                       cwd=ROOT, capture_output=True, text=True, env={**os.environ, "PREFLIGHT": "1"})
    found = [ln.split("] ", 1)[1] for ln in r.stdout.splitlines() if ln.startswith("[preflight] ")]
    shutil.rmtree(tmp, ignore_errors=True)
    if r.returncode != 0:
        tail = "\n".join((r.stderr or r.stdout).strip().splitlines()[-15:])
        raise SystemExit(f"Video {vid}: the screen check before the voice could not run:\n{tail}")
    if found:
        for f_ in found:
            say(f"  screen check: {f_}")
        tracker.record(vid, "built", "failed", f"screen check: {len(found)} problem(s)", say=say)
        raise SystemExit(f"Video {vid}: {len(found)} screen problem(s) found before the voice (see above; a screen may "
                         f"sit still at most {MAX_STILL_SEC:g} s). Nothing was made. Add a reveal cue or split the screen, "
                         f"then build again.")
    say(f"  screen check: every screen moves at least every {MAX_STILL_SEC:g} s; layout and holds pass")


def preflight(vid: str) -> None:
    """The checks a build runs before the voice, on their own (no Drive needed): opening, length at the safe pace,
    and every screen's movement and layout on estimated timings."""
    vdir = content_dir() / "videos" / vid
    sb = json.loads((vdir / "storyboard.json").read_text(encoding="utf-8"))
    preflight_opening(vid, sb)
    length_gate(vid, planned_seconds(sb, SAFE_PACE_WPS), f"estimate at {SAFE_PACE_WPS} words a second", "")
    preflight_screens(vid, vdir, sb, SAFE_PACE_WPS)


def length_audit() -> None:
    """Checks the estimate against every finished build: it must never come out shorter than the real video."""
    builds = measured_builds()
    pace, note = slowest_pace()
    say(f"Pace used: {pace:.2f} words a second ({note})")
    worst = None
    for b in builds:
        est = planned_seconds(b["storyboard"], pace)
        gap = est - b["length"]
        worst = gap if worst is None else min(worst, gap)
        say(f"  video {b['video']}: {b['words']} words, real {b['length']:.1f} s, estimate {est:.1f} s, "
            f"estimate minus real {gap:+.1f} s")
    if worst is None:
        say("No finished build could be measured")
    else:
        say(f"Smallest estimate minus real: {worst:+.1f} s "
            + ("(the estimate was never shorter than the real video)" if worst >= 0 else "(ESTIMATE TOO SHORT)"))


def build(vid: str, voice: str | None, draft: bool) -> None:
    say(f"Building video {vid}")
    src = content_dir() / "videos" / vid
    if not (src / "storyboard.json").exists():
        raise SystemExit(f"Video {vid} has no approved storyboard in the content repository.")
    vdir = ROOT / "videos" / vid
    vdir.mkdir(parents=True, exist_ok=True)
    for item in src.iterdir():
        dest = vdir / item.name
        if item.is_dir():
            shutil.copytree(item, dest, dirs_exist_ok=True)
        else:
            shutil.copy2(item, dest)
    music_src = content_dir() / "music"
    if music_src.is_dir():
        shutil.copytree(music_src, ROOT / "assets" / "music", dirs_exist_ok=True)
        sb_path = vdir / "storyboard.json"
        sb = json.loads(sb_path.read_text(encoding="utf-8"))
        if sb.get("music") == "rotate" or (sb.get("music") and not (ROOT / sb["music"]).exists()):
            pick, theme = rotated_track(ROOT / "assets" / "music", vid)
            if pick:
                sb["music"] = pick
                sb_path.write_text(json.dumps(sb, ensure_ascii=False, indent=1), encoding="utf-8")
                say(f"  music theme: {theme}")
        say(f"  music: {'yes' if sb.get('music') and (ROOT / sb['music']).exists() else 'none found'}")
    py = sys.executable
    q = [] if draft else ["--final"]
    # "instagram_version": "no_music" makes a second file without music for Instagram, where the owner
    # adds a track from Instagram's own library when posting.
    two_versions = json.loads((vdir / "storyboard.json").read_text(encoding="utf-8")).get("instagram_version") == "no_music"
    t0 = time.time()
    if not draft:
        sb_now = json.loads((vdir / "storyboard.json").read_text(encoding="utf-8"))
        preflight_opening(vid, sb_now)
        preflight_length(vid, sb_now)
        preflight_screens(vid, vdir, sb_now, min(slowest_pace()[0], SAFE_PACE_WPS))
    try:
        step("scenes", [py, "pipeline/scenes_build.py", str(vdir)], "1_scenes")
        vpy = os.environ.get("VOICE_PYTHON", py)  # the voice needs its own environment (older numpy)
        vdir_voice = fetch_voice()
        try:
            step("voice", [vpy, "pipeline/voice_clone.py", str(vdir), "--voice-dir", str(vdir_voice),
                           *(["--voice", voice] if voice else [])], "2_voice")
        finally:
            shutil.rmtree(vdir_voice, ignore_errors=True)  # the voice sample never outlives this step
        step("animation", [py, "pipeline/render.py", str(vdir), *q], "3_render")
        step("contact sheet", [py, "pipeline/contact_sheet.py", str(vdir), *q], "3b_sheet")
        step("captions and joining", [py, "pipeline/assemble.py", str(vdir), *q], "4_assemble")
        if two_versions:
            step("Instagram version (no music)", [py, "pipeline/assemble.py", str(vdir), *q, "--no-music",
                                                   "--out", "instagram_vertical.mp4"], "5_instagram")
    finally:
        # Save the private logs and whatever exists to Drive, even when a step failed.
        f = factory_folders()
        folder = g.drive_folder(vid, f["ready"])
        logs = shutil.make_archive(str(LOGS.parent / f"{vid}-logs"), "zip", LOGS)
        g.drive_upload(Path(logs), folder, "build-logs.zip", "application/zip")
    final = vdir / "final" / ("draft_vertical.mp4" if draft else "final_vertical.mp4")
    checks = quality_checks(vdir, final)
    if not draft and checks.get("length_sec") and float(checks["length_sec"]) > MAX_LENGTH_SEC:
        # The owner's rule (29 Dec 2026): every video is at most 57 seconds. A longer one is not saved to Ready,
        # so it can't be approved or posted; the checks and contact sheet go to Drive to show what ran long.
        sheet = vdir / "final" / "contact_sheet.png"
        if sheet.exists():
            g.drive_upload(sheet, folder, "contact_sheet.png", "image/png")
        (LOGS / "checks.json").write_text(json.dumps(checks, indent=1), encoding="utf-8")
        g.drive_upload(LOGS / "checks.json", folder, "checks.json", "application/json")
        tracker.record(vid, "built", "failed", f"{checks['length_sec']} s, over the {MAX_LENGTH_SEC} s limit", say=say)
        raise SystemExit(f"Video {vid} runs {checks['length_sec']} s, over the {MAX_LENGTH_SEC}-second limit. "
                         "It was not saved to Ready. Shorten the script and build again.")
    g.drive_upload(final, folder, f"{vid}.mp4", "video/mp4")
    insta = vdir / "final" / "instagram_vertical.mp4"
    if two_versions and insta.exists():
        g.drive_upload(insta, folder, f"{vid}-instagram.mp4", "video/mp4")
        say(f"  Instagram version (no music) saved as {vid}-instagram.mp4")
    sheet = vdir / "final" / "contact_sheet.png"
    if sheet.exists():
        g.drive_upload(sheet, folder, "contact_sheet.png", "image/png")
    for name in ("subtitles.srt", "storyboard.json"):
        if (vdir / name).exists():
            g.drive_upload(vdir / name, folder, name, "text/plain")
    (LOGS / "checks.json").write_text(json.dumps(checks, indent=1), encoding="utf-8")
    g.drive_upload(LOGS / "checks.json", folder, "checks.json", "application/json")
    write_state(folder, {"status": "ready", "built": dt.datetime.now(IST).isoformat(timespec="minutes"), **checks})
    say(f"Done in {(time.time() - t0) / 60:.1f} min: video {vid} is in Drive > Video Factory > Ready.")
    if not draft:
        tracker.record(vid, "built", "done", say=say)
    say(f"  length {checks['length_sec']}s, loudness {checks['loudness_lufs']} LUFS, "
        f"voice {checks['voice_speed']}, scenes to hear again: {checks['scenes_to_check'] or 'none'}")


AUDIO = (".mp3", ".wav", ".m4a")
ROTATION_START = 5   # video 005 gets the first track in the rotation


def rotation_order(music: Path) -> list[tuple[str, str]]:
    """All tracks as (theme, path), one theme at a time: track 1 of every theme folder, then track 2 of every
    theme, and so on, so back-to-back videos sound different. Loose files in the music folder form a theme of
    their own ("other"). Folders and files are taken in name order."""
    themes = {}
    for d in sorted(p for p in music.iterdir() if p.is_dir()):
        t = sorted(f for f in d.iterdir() if f.suffix.lower() in AUDIO)
        if t:
            themes[d.name] = t
    loose = sorted(f for f in music.iterdir() if f.is_file() and f.suffix.lower() in AUDIO)
    if loose and not themes:
        themes["other"] = loose
    order, r = [], 0
    while any(r < len(t) for t in themes.values()):
        order += [(name, t[r]) for name, t in themes.items() if r < len(t)]
        r += 1
    return [(name, f"assets/music/{p.relative_to(music).as_posix()}") for name, p in order]


def rotated_track(music: Path, vid: str) -> tuple[str | None, str | None]:
    """The track for this video: the video number picks its place in the rotation, so each new video gets the
    next track, none repeats until all have played, and a rebuild of the same video keeps its track."""
    order = rotation_order(music)
    if not order:
        return None, None
    theme, path = order[(int(vid) - ROTATION_START) % len(order)]
    return path, theme


def quality_checks(vdir: Path, final: Path) -> dict:
    """Measured checks that need no one watching. Numbers only, safe for the public log."""
    out = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(final), "-af", "ebur128", "-f", "null", "-"],
                         capture_output=True, text=True).stderr
    lufs = None
    for line in out.splitlines()[::-1]:
        if line.strip().startswith("I:"):
            lufs = float(line.split()[1])
            break
    dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                                str(final)], capture_output=True, text=True).stdout.strip() or 0)
    sb = json.loads((vdir / "storyboard.json").read_text(encoding="utf-8"))
    flagged = [s["id"] for s in sb["scenes"] if s.get("voice_check", {}).get("words_off", 0) > 0.15]
    speed = "unknown"
    vlog = LOGS / "2_voice.log"
    if vlog.exists():
        for line in vlog.read_text(encoding="utf-8").splitlines():
            if line.startswith("Voice done:"):
                speed = line.split("(")[-1].rstrip(").")
    return {"length_sec": round(dur, 1), "loudness_lufs": lufs, "scenes_to_check": flagged, "voice_speed": speed}


# ----------------------------------------------------------------------------- YouTube
def next_post_time(hhmm: str | None) -> str | None:
    """The next free daily slot in India time, as the UTC time YouTube wants."""
    if not hhmm:
        return None
    h, m = (int(x) for x in hhmm.split(":"))
    now = dt.datetime.now(IST)
    slot = now.replace(hour=h, minute=m, second=0, microsecond=0)
    if slot <= now + dt.timedelta(minutes=30):
        slot += dt.timedelta(days=1)
    return slot.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def publish_youtube(vid: str) -> None:
    say(f"YouTube: video {vid}")
    f = factory_folders()
    folder, _ = video_folder(vid, f)
    state = read_state(folder)
    if state.get("youtube_id"):
        say("  already uploaded; nothing to do")
        return
    meta = json.loads((content_dir() / "videos" / vid / "publish.json").read_text(encoding="utf-8"))
    LOGS.mkdir(parents=True, exist_ok=True)
    mp4 = g.drive_download(g.drive_find(f"{vid}.mp4", folder)["id"], LOGS / f"{vid}.mp4")
    srt_file = g.drive_find("subtitles.srt", folder)
    srt = g.drive_download(srt_file["id"], LOGS / "subtitles.srt") if srt_file else None
    when = next_post_time(os.environ.get("POST_TIME_IST"))
    yid = g.youtube_upload(mp4, meta["youtube_title"], meta["youtube_description"], meta.get("tags", []), when)
    # The sign-in allows uploading only. A separate caption file needs YouTube's broader "manage"
    # permission, so it is tried and skipped if not allowed: the captions are burned into the video anyway.
    cap = "no caption file"
    if srt:
        try:
            g.youtube_caption(yid, srt)
            cap = "with a caption file"
        except g.NotAllowed:
            cap = "no separate caption file (upload-only permission)"
    state.update(status="approved", youtube_id=yid, youtube_publish_at=when,
                 approved=dt.datetime.now(IST).isoformat(timespec="minutes"))
    write_state(folder, state)
    seen_as = youtube_privacy(yid)
    say(f"  uploaded, {cap}; YouTube shows it as {seen_as or 'unknown'}"
        + (f"; goes public at the set time" if when else ""))
    if when:
        tracker.record(vid, "youtube", "private",
                       f"goes public {dt.datetime.fromisoformat(when.replace('Z', '+00:00')).astimezone(IST):%d %b %H:%M}", say=say)
    elif seen_as == "public":
        tracker.record(vid, "youtube", "done", "public", say=say)
    else:
        tracker.record(vid, "youtube", "private",
                       f"asked for public, YouTube shows {seen_as or 'unknown'}; tap Public in YouTube Studio", say=say)


# ----------------------------------------------------------------------------- Instagram
def post_instagram() -> None:
    from factory import instagram_api as ig
    f = factory_folders()
    for item in g.drive_list(f["ready"]):
        if item["mimeType"] != g.FOLDER:
            continue
        state = read_state(item["id"])
        if state.get("status") != "approved" or state.get("instagram_id"):
            continue
        vid = item["name"]
        say(f"Instagram: video {vid}")
        meta = json.loads((content_dir() / "videos" / vid / "publish.json").read_text(encoding="utf-8"))
        if meta.get("instagram_posted_by_hand"):
            say("  already posted on Instagram by hand; skipped")
            continue
        mp4 = g.drive_find(f"{vid}-instagram.mp4", item["id"]) or g.drive_find(f"{vid}.mp4", item["id"])
        pid, link = g.drive_share_link_on(mp4["id"])
        try:
            post = ig.post_reel(link, meta["instagram_caption"])
        finally:
            g.drive_share_link_off(mp4["id"], pid)  # the link closes whatever happened
        state.update(status="posted", instagram_id=post, instagram_posted=dt.datetime.now(IST).isoformat(timespec="minutes"))
        write_state(item["id"], state)
        tracker.record(vid, "instagram", "done", say=say)
        g.drive_move(item["id"], f["ready"], f["posted"])
        say("  posted as a Reel; Drive link closed; moved to Posted")
        return
    say("Instagram: no approved video waiting")


# ----------------------------------------------------------------------------- scheduled posting
POST_WINDOW_IST = (8, 23)    # a post may start from 8 AM up to (not after) 11 PM India time
POST_GAP_MINUTES = 90        # at least this long between two posts (owner's choice, 31 Dec 2026; was 30)
POST_TEXT_FIELDS = ("youtube_title", "youtube_description", "tags", "instagram_caption")


def youtube_privacy(video_id: str) -> str | None:
    """What YouTube itself shows for an upload: public, private or unlisted. The sign-in may not be allowed to
    read it (upload-only), so YouTube's public embed check is the fallback: if viewers can see it, it is public.
    Right after upload YouTube may still be processing it; the hourly status check looks again later."""
    try:
        return g.youtube_status(video_id).get("privacyStatus")
    except Exception:
        pass
    try:
        from factory.check_posts import visible_on_youtube
        return "public" if visible_on_youtube(video_id) else "not visible yet (still processing, or kept private)"
    except Exception:
        return None


def post_text_fingerprint(meta: dict) -> str:
    """A short fingerprint of the exact post text (YouTube title, description, tags, Instagram caption).
    It is saved with the owner's yes, so the scheduler can tell if the text changed after he approved it."""
    import hashlib
    text = json.dumps({k: meta.get(k) for k in POST_TEXT_FIELDS}, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def approval_problem(meta: dict) -> str | None:
    """Why a video may not be posted yet, or None when the owner's yes covers exactly this text."""
    if meta.get("auto_post") is False:
        return "left for the owner to post"
    if meta.get("approved_to_post") is not True:
        return "not approved to post yet"
    if not meta.get("approved_text"):
        return "approved, but the yes isn't tied to its post text; approve it again"
    if meta["approved_text"] != post_text_fingerprint(meta):
        return "the post text changed after the owner's yes; approve it again"
    missing = [k for k in ("youtube_title", "youtube_description", "instagram_caption") if not meta.get(k)]
    if missing:
        return "post text missing: " + ", ".join(missing)
    return None


def approve(vid: str, by: str) -> None:
    """Records the owner's yes to posting one video with the post text in its publish.json, as it stands now.
    Run on a copy of the private content branch, then commit and push that file. Prints the text approved."""
    path = content_dir() / "videos" / vid / "publish.json"
    if not path.exists():
        raise SystemExit(f"No publish.json for video {vid}")
    meta = json.loads(path.read_text(encoding="utf-8"))
    missing = [k for k in ("youtube_title", "youtube_description", "instagram_caption") if not meta.get(k)]
    if missing:
        raise SystemExit("Can't approve: post text missing: " + ", ".join(missing))
    meta.update(approved_to_post=True, approved_text=post_text_fingerprint(meta),
                approved_at=dt.datetime.now(IST).isoformat(timespec="minutes"), approved_by=by)
    path.write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    say(f"Video {vid} approved to post ({meta['approved_text']}) with this text:")
    for k in POST_TEXT_FIELDS:
        say(f"--- {k}\n{meta.get(k)}")


def module_of(vid: str) -> str | None:
    """The module number of a video, e.g. "3.8", from its storyboard in the private content repository."""
    try:
        sb = json.loads((content_dir() / "videos" / vid / "storyboard.json").read_text(encoding="utf-8"))
    except Exception:
        sb = {}
    m = str(sb.get("module") or {"003": "1.1", "004": "1.2", "005": "1.3"}.get(vid, "")).strip()  # first three had no module field
    return m if re.fullmatch(r"\d+\.\d+", m) else None


def module_key(m: str | None) -> tuple:
    return tuple(int(x) for x in m.split(".")) if m else (9999, 9999)


def video_list() -> tuple[set, set] | None:
    """The master order of videos, from content/VIDEO-LIST.md in the private content repository: a table whose rows
    start with the video number (e.g. "| 3.8 | title | status |"). Returns (listed, dropped). None if there is no list."""
    path = content_dir() / "VIDEO-LIST.md"
    if not path.exists():
        return None
    listed, dropped = set(), set()
    for line in path.read_text(encoding="utf-8").splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if cells and re.fullmatch(r"\d+\.\d+", cells[0]):
            listed.add(cells[0])
            if any("dropped" in c.lower() for c in cells[1:]):
                dropped.add(cells[0])
    return listed, dropped


def earlier_unposted(m: str | None, posted: set, master: tuple[set, set] | None) -> list[str]:
    """Videos that must be posted before this one. Module order overrides readiness (owner's rule, 29 Dec 2026):
    every earlier video in the master list, plus every earlier number of the same module (3.8 waits for 3.1 to
    3.7 even if one is missing from the list). Videos marked dropped in the list are skipped."""
    if not m:
        return []
    mod, k = m.split(".")
    listed, dropped = master or (set(), set())
    need = {f"{mod}.{j}" for j in range(1, int(k))} | {x for x in listed if module_key(x) < module_key(m)}
    return sorted((x for x in need if x not in posted and x not in dropped), key=module_key)


def post_next(dry: bool = False) -> None:
    """Runs once an hour. Inside the posting window, and when at least 90 minutes have passed since the last post,
    the oldest built video not yet posted goes to YouTube and Instagram, then to Posted. A video counts as
    ready only once it is built and the owner has said yes to posting it ("approved_to_post": true in its
publish.json, set after his yes in chat). If none is ready, nothing happens.
    A video whose publish.json says "auto_post": false is left for the owner. The yes is tied to the exact post
    text ("approved_text"): if the text changed after it, the video waits for a new yes.
    With dry=True nothing is posted or moved: it only reports what the next real run would do.
    Plain code: no AI is used."""
    from factory import instagram_api as ig
    now = dt.datetime.now(IST)
    blocked = None
    if not (POST_WINDOW_IST[0] <= now.hour < POST_WINDOW_IST[1]):
        blocked = f"Outside the posting window ({now:%H:%M} India time); nothing to do"
        if not dry:
            say(blocked)
            return
    f = factory_folders()
    last_file = g.drive_find("last-post.json", f["root"])
    if last_file:
        LOGS.mkdir(parents=True, exist_ok=True)
        last = json.loads(g.drive_download(last_file["id"], LOGS / "last-post.json").read_text(encoding="utf-8"))
        gap = now - dt.datetime.fromisoformat(last["at"])
        if gap < dt.timedelta(minutes=POST_GAP_MINUTES - 2):   # 2 minutes' slack for GitHub's late starts
            blocked = blocked or f"Last post was {gap.total_seconds() / 60:.0f} min ago; waiting for the {POST_GAP_MINUTES} min gap"
            if not dry:
                say(blocked)
                return
    if dry:
        say("TEST RUN: nothing will be posted or moved")
        say(blocked or "Posting is allowed in this slot")
    # Module order overrides every other posting rule (owner's rule, 29 Dec 2026): videos go out strictly in module
    # order, never by readiness, taken from the master list content/VIDEO-LIST.md. Dropped videos are skipped.
    posted = {module_of(i["name"]) for i in g.drive_list(f["posted"]) if i["mimeType"] == g.FOLDER} - {None}
    ready = [i for i in g.drive_list(f["ready"]) if i["mimeType"] == g.FOLDER]
    ready.sort(key=lambda i: (module_key(module_of(i["name"])), i["name"]))
    queued_next = False
    master = video_list()
    if master is None:
        say("No VIDEO-LIST.md in the content repository: order checked within each module only")
    for item in ready:
        vid = item["name"]
        missing = earlier_unposted(module_of(vid), posted, master)
        if missing:
            say(f"Video {vid} (Module {module_of(vid)}) waits: Module {', '.join(missing)} not posted yet")
            continue
        state = read_state(item["id"])
        if state.get("status") not in ("ready", "approved"):
            continue
        meta_path = content_dir() / "videos" / vid / "publish.json"
        if not meta_path.exists():
            continue
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        problem = approval_problem(meta)
        if problem:
            say(f"Video {vid} in Ready: {problem}")
            continue   # only videos the owner said yes to, with the exact text he saw
        yt_done = bool(state.get("youtube_id"))
        ig_done = bool(state.get("instagram_id")) or bool(meta.get("instagram_posted_by_hand"))
        if yt_done and ig_done:
            continue
        if dry:
            say(f"Video {vid} (Module {module_of(vid)}) " + ("would follow later" if queued_next else
                "would be posted next" + ("" if not blocked else " once the slot allows")))
            queued_next = True
            continue
        say(f"Posting video {vid}")
        if yt_done:
            say("  YouTube: already uploaded")
        seen = tracker.latest()
        if seen.get((vid, "approved_to_post"), ("",))[0] != "done":
            tracker.record(vid, "approved_to_post", "done", "seen by the scheduler", say=say)
        tracker.record(vid, "picked_up", "done", say=say)
        LOGS.mkdir(parents=True, exist_ok=True)
        mp4 = g.drive_download(g.drive_find(f"{vid}.mp4", item["id"])["id"], LOGS / f"{vid}.mp4")
        if not yt_done:
            try:
                yid = g.youtube_upload(mp4, meta["youtube_title"], meta["youtube_description"], meta.get("tags", []), None)
            except Exception:
                tracker.record(vid, "youtube", "failed", say=say)
                raise
            state.update(youtube_id=yid, youtube_uploaded=dt.datetime.now(IST).isoformat(timespec="minutes"))
            write_state(item["id"], state)
            seen_as = youtube_privacy(yid)
            if seen_as == "public":
                say("  YouTube: uploaded, public")
                tracker.record(vid, "youtube", "done", "public", say=say)
            else:
                say(f"  YouTube: uploaded, but YouTube shows it as {seen_as or 'unknown'}")
                tracker.record(vid, "youtube", "private",
                               f"asked for public, YouTube shows {seen_as or 'unknown'}; tap Public in YouTube Studio", say=say)
        if not ig_done:
            try:
                try:
                    post = ig.post_reel_file(mp4, meta["instagram_caption"])
                except SystemExit as e:
                    if "file upload" not in str(e):
                        raise
                    # Meta refused the file itself: let it fetch the same video from a Drive link that is open
                    # only while Meta reads it, and closed again whatever happens.
                    say(f"  {e}; trying again with a short-lived Drive link")
                    fid = g.drive_find(f"{vid}.mp4", item["id"])["id"]
                    pid, link = g.drive_share_link_on(fid)
                    try:
                        post = ig.post_reel(link, meta["instagram_caption"])
                    finally:
                        g.drive_share_link_off(fid, pid)
                        say("  Drive link closed")
            except Exception:
                tracker.record(vid, "instagram", "failed", say=say)
                raise
            state.update(instagram_id=post, instagram_posted=dt.datetime.now(IST).isoformat(timespec="minutes"))
            write_state(item["id"], state)
            say("  Instagram: posted as a Reel")
            tracker.record(vid, "instagram", "done", say=say)
        state["status"] = "posted"
        write_state(item["id"], state)
        g.drive_move(item["id"], f["ready"], f["posted"])
        (LOGS / "last-post.json").write_text(json.dumps({"at": dt.datetime.now(IST).isoformat(), "video": vid}),
                                             encoding="utf-8")
        g.drive_upload(LOGS / "last-post.json", f["root"], "last-post.json", "application/json")
        say("  moved to Posted")
        return
    if not dry:
        say("Nothing ready to post in this slot")
    else:
        say("Test run finished")


def main() -> None:
    import argparse
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build")
    b.add_argument("video")
    b.add_argument("--voice", choices=["primary", "backup"])
    b.add_argument("--draft", action="store_true")
    sub.add_parser("publish-youtube").add_argument("video")
    sub.add_parser("post-instagram")
    sub.add_parser("refresh-instagram-token")
    sub.add_parser("check-instagram")
    sub.add_parser("length-audit")
    sub.add_parser("preflight").add_argument("video")
    sub.add_parser("post-next").add_argument("--dry", action="store_true", help="report only; post nothing")
    ap_ = sub.add_parser("approve")
    ap_.add_argument("video")
    ap_.add_argument("--by", default="owner, in chat")
    r = sub.add_parser("record-status")
    r.add_argument("video")
    r.add_argument("step", choices=tracker.STEPS)
    r.add_argument("result", nargs="?", default="done")
    a = ap.parse_args()
    try:
        if a.cmd == "build":
            try:
                build(a.video, a.voice, a.draft)
            except BaseException:
                if not a.draft:
                    tracker.record(a.video, "built", "failed", say=say)
                raise
        elif a.cmd == "record-status":
            if not tracker.record(a.video, a.step, a.result, say=say):
                raise SystemExit("The tracker line was not saved. See the reason above.")
        elif a.cmd == "publish-youtube":
            publish_youtube(a.video)
        elif a.cmd == "post-instagram":
            post_instagram()
        elif a.cmd == "post-next":
            post_next(a.dry)
        elif a.cmd == "preflight":
            preflight(a.video)
        elif a.cmd == "length-audit":
            length_audit()
        elif a.cmd == "approve":
            approve(a.video, a.by)
        elif a.cmd == "check-instagram":
            from factory import instagram_api as ig
            say(f"Instagram: {ig.check()}")
        elif a.cmd == "refresh-instagram-token":
            from factory import instagram_api as ig
            new = ig.refresh_token()
            subprocess.run(["gh", "secret", "set", "IG_ACCESS_TOKEN", "--body", new], check=True,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            say("Instagram sign-in renewed for another 60 days")
    except StepFailed as e:
        raise SystemExit(f"Stopped at the {e} step. The full log is in Drive > Video Factory > Ready > build-logs.zip.")


if __name__ == "__main__":
    main()
