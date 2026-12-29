r"""
factory/status.py - adds one line to the tracker's status file each time the factory finishes a step.

The status file is status.txt on the "tracker" branch of the private content repository. One line per event:

    when (India time) | video | step | result | note
    2026-12-21 23:08  | 004   | built | done  |

Steps: title, drafted, approved, built, approved_to_post, picked_up, youtube, instagram.
Results: done, failed, undone, private (YouTube upload that isn't public yet). For "title" the result is the
title's number in the titles list (e.g. 1.3) and the note is its name. The newest line for a video and step wins.

Recording never stops or changes the factory's work: if the line can't be written (no token, no write access,
GitHub busy), the run carries on and the log says "tracker: not recorded". The log shows only the video number,
the step and the result.

Environment: STATUS_REPO (owner/repo of the private content repository), STATUS_TOKEN (a token that may write
to it), STATUS_BRANCH (default "tracker"), STATUS_FILE (default "status.txt").
"""
from __future__ import annotations

import base64
import datetime as dt
import json
import os
import time
import urllib.error
import urllib.request

IST = dt.timezone(dt.timedelta(hours=5, minutes=30))
STEPS = ("title", "drafted", "approved", "built", "approved_to_post", "picked_up", "youtube", "instagram", "test")
API = "https://api.github.com"


def _cfg() -> tuple[str, str, str, str]:
    return (os.environ.get("STATUS_REPO", "").strip(), os.environ.get("STATUS_TOKEN", "").strip(),
            os.environ.get("STATUS_BRANCH", "").strip() or "tracker", os.environ.get("STATUS_FILE", "").strip() or "status.txt")


def _call(method: str, url: str, token: str, body: dict | None = None) -> tuple[int, dict]:
    req = urllib.request.Request(url, method=method, data=json.dumps(body).encode() if body else None, headers={
        "Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "video-factory-tracker"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read() or b"{}")
        except ValueError:
            return e.code, {}


def _read() -> tuple[str, str | None, int]:
    """(file text, file sha, HTTP status). Empty text and no sha when the file doesn't exist yet."""
    repo, token, branch, path = _cfg()
    code, data = _call("GET", f"{API}/repos/{repo}/contents/{path}?ref={branch}", token)
    if code == 200:
        return base64.b64decode(data.get("content", "")).decode("utf-8"), data.get("sha"), code
    return "", None, code


def latest() -> dict[tuple[str, str], tuple[str, str]]:
    """{(video, step): (result, when)} from the status file; empty if it can't be read."""
    repo, token, _, _ = _cfg()
    out: dict[tuple[str, str], tuple[str, str]] = {}
    if not (repo and token):
        return out
    try:
        text, _, _ = _read()
    except Exception:
        return out
    for line in text.splitlines():
        if line.startswith("#") or line.count("|") < 3:
            continue
        cells = [c.strip() for c in line.split("|")]
        out[(cells[1], cells[2])] = (cells[3], cells[0])
    return out


def record(video: str, step: str, result: str = "done", note: str = "", say=print) -> bool:
    """Add one line to the status file, and the matching alert for the alerts website (factory/alerts.py).
    Never raises; returns True if the tracker line was saved."""
    saved = _record(video, step, result, note, say)
    try:
        from factory import alerts
        alerts.from_step(video, step, result, note, say=say)
    except Exception as e:  # noqa: BLE001 - an alert must never stop the factory
        say(f"  alert: not saved ({type(e).__name__})")
    return saved


def _record(video: str, step: str, result: str, note: str, say) -> bool:
    repo, token, branch, path = _cfg()
    if not (repo and token):
        say("  tracker: not recorded (no STATUS_REPO or STATUS_TOKEN)")
        return False
    note = note.replace("|", "/").replace("\n", " ").strip()
    line = f"{dt.datetime.now(IST):%Y-%m-%d %H:%M} | {video} | {step} | {result} | {note}".rstrip()
    try:
        for attempt in range(5):
            text, sha, code = _read()
            if code not in (200, 404):
                break
            new = (text if text.endswith("\n") or not text else text + "\n") + line + "\n"
            body = {"message": f"Tracker: {video} {step} {result}", "branch": branch,
                    "content": base64.b64encode(new.encode("utf-8")).decode()}
            if sha:
                body["sha"] = sha
            code, _ = _call("PUT", f"{API}/repos/{repo}/contents/{path}", token, body)
            if code in (200, 201):
                say("  tracker: line recorded")
                return True
            if code in (409, 422):      # someone else wrote first: read again and retry
                time.sleep(2 + attempt * 3)
                continue
            break
        why = {401: "token not accepted", 403: "token can only read", 404: "repository or branch not found"}.get(code, f"HTTP {code}")
        say(f"  tracker: not recorded ({why})")
    except Exception as e:  # noqa: BLE001 - recording must never stop the factory
        say(f"  tracker: not recorded ({type(e).__name__})")
    return False
