r"""
factory/alerts.py - adds one alert to the owner's private alerts list, for the pipeline's alerts website.

The list is alerts.jsonl on the "alerts" branch of the PRIVATE content repository (never this public one), one JSON
line per event, newest last, the last 300 kept:

    {"at": "2026-12-29 20:31", "kind": "built", "module": "3.4", "title": "...", "text": "Module 3.4 is in Drive > Ready"}

Kinds: built, build_failed, posted, post_failed, problem. The alerts website reads this file in the owner's own
browser with his own read-only key; nothing is emailed. Writing an alert never stops or changes the factory's work:
if it can't be saved, the run carries on and the log says "alert: not saved". The public log shows only the kind.

Environment: STATUS_REPO and STATUS_TOKEN (as for the tracker), ALERTS_BRANCH (default "alerts").
Usage from a workflow:  python -m factory.alerts add build_failed 013 "The build stopped before the video was saved"
"""
from __future__ import annotations

import base64
import datetime as dt
import json
import os
import sys
import time

from factory import status as tracker

IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
KINDS = ("built", "build_failed", "posted", "post_failed", "problem")
KEEP = 300
PATH = "alerts.jsonl"


def _branch() -> str:
    return os.environ.get("ALERTS_BRANCH", "").strip() or "alerts"


def _module_title(vid: str) -> tuple[str, str]:
    """Module number and title from the video's storyboard in the private content folder, if it is here."""
    try:
        from pathlib import Path
        base = Path(os.environ.get("CONTENT_DIR", "").strip() or "content")
        sb = json.loads((base / "videos" / vid / "storyboard.json").read_text(encoding="utf-8"))
        return str(sb.get("module") or ""), str(sb.get("title") or "")
    except Exception:  # noqa: BLE001
        return "", ""


def _read() -> tuple[list[str], str | None, int]:
    repo, token, _, _ = tracker._cfg()
    code, data = tracker._call("GET", f"{tracker.API}/repos/{repo}/contents/{PATH}?ref={_branch()}", token)
    if code == 200:
        return base64.b64decode(data.get("content", "")).decode("utf-8").splitlines(), data.get("sha"), code
    return [], None, code


def _ensure_branch(repo: str, token: str) -> None:
    """Make the alerts branch from the default branch's first commit if it doesn't exist yet."""
    code, _ = tracker._call("GET", f"{tracker.API}/repos/{repo}/branches/{_branch()}", token)
    if code != 404:
        return
    code, info = tracker._call("GET", f"{tracker.API}/repos/{repo}", token)
    base = info.get("default_branch", "main")
    code, ref = tracker._call("GET", f"{tracker.API}/repos/{repo}/git/ref/heads/{base}", token)
    sha = (ref.get("object") or {}).get("sha")
    if sha:
        tracker._call("POST", f"{tracker.API}/repos/{repo}/git/refs", token, {"ref": f"refs/heads/{_branch()}", "sha": sha})


def add(kind: str, vid: str = "", text: str = "", dedupe_hours: float = 0, say=print) -> bool:
    """Add one alert. Never raises; returns True if saved. With dedupe_hours, the same text isn't repeated within it."""
    repo, token, _, _ = tracker._cfg()
    if not (repo and token):
        say("  alert: not saved (no STATUS_REPO or STATUS_TOKEN)")
        return False
    module, title = _module_title(vid) if vid else ("", "")
    now = dt.datetime.now(IST)
    entry = {"at": f"{now:%Y-%m-%d %H:%M}", "kind": kind, "module": module, "title": title, "text": text.strip()}
    try:
        _ensure_branch(repo, token)
        for attempt in range(5):
            lines, sha, code = _read()
            if code not in (200, 404):
                break
            if dedupe_hours:
                for old in reversed(lines):
                    try:
                        o = json.loads(old)
                    except ValueError:
                        continue
                    age = now - dt.datetime.strptime(o.get("at", "2000-01-01 00:00"), "%Y-%m-%d %H:%M").replace(tzinfo=IST)
                    if age > dt.timedelta(hours=dedupe_hours):
                        break
                    if o.get("text") == entry["text"] and o.get("kind") == kind:
                        say(f"  alert: {kind} already sent")
                        return True
            lines = (lines + [json.dumps(entry, ensure_ascii=False)])[-KEEP:]
            body = {"message": f"Alert: {kind}", "branch": _branch(),
                    "content": base64.b64encode(("\n".join(lines) + "\n").encode("utf-8")).decode()}
            if sha:
                body["sha"] = sha
            code, _ = tracker._call("PUT", f"{tracker.API}/repos/{repo}/contents/{PATH}", token, body)
            if code in (200, 201):
                say(f"  alert: {kind} saved")
                return True
            if code in (409, 422):
                time.sleep(2 + attempt * 3)
                continue
            break
        say(f"  alert: not saved (HTTP {code})")
    except Exception as e:  # noqa: BLE001 - an alert must never stop the factory
        say(f"  alert: not saved ({type(e).__name__})")
    return False


def from_step(vid: str, step: str, result: str, note: str = "", say=print) -> None:
    """The alert, if any, for a step the factory has just recorded in the tracker."""
    name = lambda: f"Module {_module_title(vid)[0]}" if _module_title(vid)[0] else "A video"  # noqa: E731
    if step == "test":
        add("problem", "", "Test alert from the setup: the alerts list works. Nothing needs doing.", say=say)
    elif step == "built" and result == "done":
        add("built", vid, f"{name()} is in Drive > Video Factory > Ready. Watch it and say yes to post when ready.", say=say)
    elif step == "built" and result == "failed":
        add("build_failed", vid, f"{name()} was not built: {note}" if note else f"{name()} was not built.", say=say)
    elif step == "youtube" and result in ("done", "private"):
        add("posted", vid, f"{name()} is on YouTube" + (" (public)." if result == "done" else ", but not public yet."), say=say)
    elif step == "instagram" and result == "done":
        add("posted", vid, f"{name()} is live on Instagram as a Reel.", say=say)
    elif step in ("youtube", "instagram") and result == "failed":
        add("post_failed", vid, f"{name()} could not be posted to {'YouTube' if step == 'youtube' else 'Instagram'}.", say=say)


if __name__ == "__main__":
    if len(sys.argv) >= 3 and sys.argv[1] == "add" and sys.argv[2] in KINDS:
        ok = add(sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else "", sys.argv[4] if len(sys.argv) > 4 else "")
        sys.exit(0)
    sys.exit("Usage: python -m factory.alerts add <kind> [video] [text]")
