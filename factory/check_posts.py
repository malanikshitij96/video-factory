r"""
factory/check_posts.py - checks every step of every video by itself and writes status.json for the tracker page.

For each video in the private content folder it works out seven steps from the sources themselves:
  drafted, approved      the script: the tracker's line for it, else the storyboard's own status
  built                  the finished video file in Drive (Ready or Posted)
  approved_to_post       the owner's yes in publish.json, or the video having been posted by hand
  sent                   an upload recorded by the factory, or a post found on the platforms
  youtube                whether viewers can see the upload (YouTube's public embed check, no sign-in needed)
  instagram              the Reel found on the linked account (by the id the factory saved, else by its caption)
Each step is "done", "not" or "failed" (could not be checked), with an India time where one is known. Steps that
could not be checked are listed under "errors", so nothing is guessed.

A video posted by hand that is found live on both platforms is also marked as posted in its Drive record and moved
to Posted, so the scheduler can never post it again.

With --page it also writes the tracker page (factory/status_page.py), which adds each video's title.

status.json holds only video numbers, title numbers, step results, times and Instagram links: no titles, captions,
YouTube ids or anything else from the private content. Plain code: no AI is used.

Usage (GitHub runs this every hour):  python -m factory.check_posts [--out status.json]
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import re
from pathlib import Path

import requests

from factory import google_api as g
from factory import instagram_api as ig
from factory import status as tracker
from factory.run import IST, content_dir, factory_folders, read_state, write_state

STEPS = ["drafted", "approved", "built", "approved_to_post", "sent", "youtube", "instagram"]


def ist(text: str | None) -> str | None:
    """Any ISO time (or a tracker time) as 'YYYY-MM-DD HH:MM' India time; None if empty."""
    if not text:
        return None
    t = str(text).strip()
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}( \d{2}:\d{2})?", t):
        return t                                    # tracker lines are already India time
    try:
        d = dt.datetime.fromisoformat(t.replace("Z", "+00:00").replace("+0000", "+00:00"))
    except ValueError:
        return t[:16]
    if d.tzinfo is None:
        d = d.replace(tzinfo=IST)
    return d.astimezone(IST).strftime("%Y-%m-%d %H:%M")


def norm(s: str) -> str:
    return re.sub(r"\W+", " ", (s or "").lower()).strip()[:60]


def drive_created(file_id: str) -> str | None:
    """When the file was made. A rebuild replaces the file, so this is the latest build; moving it doesn't change it."""
    r = requests.get(f"{g.DRIVE}/files/{file_id}", headers=g._h(), params={"fields": "createdTime"}, timeout=30)
    return r.json().get("createdTime") if r.ok else None


def visible_on_youtube(yid: str) -> bool:
    r = requests.get("https://www.youtube.com/oembed", timeout=30,
                     params={"format": "json", "url": f"https://www.youtube.com/watch?v={yid}"})
    if r.status_code == 200:
        return True
    if r.status_code in (401, 403, 404):
        return False
    raise RuntimeError(f"YouTube answered {r.status_code}")


def main(out: str, page: str | None = None) -> None:
    errors: list[str] = []
    titles: dict[str, tuple[str, str]] = {}
    seen = tracker.latest()
    f = factory_folders()
    try:
        r = requests.get(f"{ig.GRAPH}/{ig.user_id()}/media", timeout=30,
                         params={"fields": "id,caption,permalink,timestamp", "limit": 50, "access_token": ig._token()})
        reels = ig._check(r, "media list").get("data", [])
    except BaseException as e:
        reels = None
        errors.append(f"all instagram: account could not be read ({str(e)[:80]})")
    by_id = {m["id"]: m for m in (reels or [])}

    videos = {}
    for vdir in sorted(p for p in (content_dir() / "videos").iterdir() if p.is_dir() and p.name.isdigit()):
        vid = vdir.name
        steps = {s: {"result": "not", "at": None} for s in STEPS}
        sb = json.loads((vdir / "storyboard.json").read_text(encoding="utf-8")) if (vdir / "storyboard.json").exists() else {}
        meta = json.loads((vdir / "publish.json").read_text(encoding="utf-8")) if (vdir / "publish.json").exists() else {}
        by_hand = bool(meta.get("instagram_posted_by_hand")) or meta.get("auto_post") is False

        def mark(step, result="done", at=None):
            steps[step] = {"result": result, "at": ist(at)}

        # the script
        for step in ("drafted", "approved"):
            if seen.get((vid, step), ("",))[0] == "done":
                mark(step, at=seen[(vid, step)][1])
        if steps["drafted"]["result"] != "done" and sb:
            mark("drafted")
        if steps["approved"]["result"] != "done" and "approved" in str(sb.get("status", "")).lower():
            m = re.search(r"\d{4}-\d{2}-\d{2}", str(sb.get("status", "")))
            mark("approved", at=m.group(0) if m else None)

        # Drive: the built video and the factory's record of what was posted
        state, folder, parent = {}, None, None
        try:
            for key in ("ready", "posted"):
                hit = g.drive_find(vid, f[key], folder=True)
                if hit:
                    folder, parent = hit["id"], key
                    break
            if folder:
                state = read_state(folder)
                mp4 = g.drive_find(f"{vid}.mp4", folder)
                if mp4:
                    mark("built", at=drive_created(mp4["id"]))
        except BaseException as e:
            mark("built", "failed")
            errors.append(f"{vid} built: Drive could not be read ({str(e)[:80]})")

        # Instagram: the saved id first, else the Reel whose caption matches this video's caption
        reel = by_id.get(state.get("instagram_id") or "") if reels is not None else None
        if reels is not None and not reel and meta.get("instagram_caption"):
            want = norm(meta["instagram_caption"])
            reel = next((m for m in reels if want and norm(m.get("caption", "")) == want), None)
        if reels is None:
            mark("instagram", "failed")
        elif reel:
            mark("instagram", at=reel.get("timestamp"))

        # YouTube: can viewers see the upload?
        yid = state.get("youtube_id")
        if yid:
            try:
                if visible_on_youtube(yid):
                    mark("youtube", at=state.get("youtube_uploaded") or seen.get((vid, "youtube"), (None, None))[1])
            except BaseException as e:
                mark("youtube", "failed")
                errors.append(f"{vid} youtube: could not be checked ({str(e)[:80]})")

        # sent and the owner's yes to post
        posted_at = [t for t in (state.get("youtube_uploaded"), state.get("instagram_posted"),
                                 seen.get((vid, "youtube"), (None, None))[1] if yid else None,
                                 reel.get("timestamp") if reel else None) if t]
        if yid or reel or state.get("instagram_id"):
            mark("sent", at=min((ist(t) for t in posted_at), default=None))
        if meta.get("approved_to_post") is True:
            mark("approved_to_post", at=meta.get("approved_at") or seen.get((vid, "approved_to_post"), (None, None))[1])
        elif by_hand and steps["sent"]["result"] == "done":
            mark("approved_to_post", at=seen.get((vid, "approved_to_post"), (None, state.get("approved")))[1])

        # A video posted by hand and live on both platforms: record it as posted so the scheduler never posts it.
        if folder and by_hand and reel and steps["youtube"]["result"] == "done" and state.get("status") != "posted":
            try:
                state.update(status="posted", instagram_id=reel["id"], instagram_posted=reel.get("timestamp"),
                             posted_by_hand=True)
                write_state(folder, state)
                if parent == "ready":
                    g.drive_move(folder, f["ready"], f["posted"])
            except BaseException as e:
                errors.append(f"{vid} record: could not mark as posted ({str(e)[:80]})")

        # Nothing is built without the owner's approval of the script, so a built video's script counts as approved.
        if steps["approved"]["result"] != "done" and steps["built"]["result"] == "done":
            mark("approved")

        module = str(sb.get("module") or "").strip() or seen.get((vid, "title"), (None,))[0]
        titles[vid] = (module, str(sb.get("title") or "").strip())
        videos[vid] = {"title_number": module, "steps": steps,
                       "instagram_link": (reel or {}).get("permalink")}

    doc = {"checked_at": dt.datetime.now(IST).strftime("%Y-%m-%d %H:%M"), "time_zone": "India (IST)",
           "steps": STEPS, "videos": videos, "errors": errors}
    Path(out).write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")
    if page and errors:  # a problem found by the check goes to the alerts website, at most once in 12 hours
        from factory import alerts
        from factory.status_page import plain_error
        for e in errors:
            alerts.add("problem", "", plain_error(e), dedupe_hours=12, say=lambda m: None)
    if page:  # the tracker page: private repository only, never printed here
        try:
            from factory.status_page import build
            text = build(doc, titles)
        except Exception as e:  # noqa: BLE001 - a page fault must never stop status.json being saved
            text = f"# Video Factory tracker\n\nThe page couldn't be built at this check ({type(e).__name__}).\n"
            print(f"tracker page: not built ({type(e).__name__})")
        Path(page).write_text(text, encoding="utf-8")
    print(f"{len(videos)} videos checked, {len(errors)} errors")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="status.json")
    ap.add_argument("--page", help="also write the tracker page (README.md) here")
    a = ap.parse_args()
    main(a.out, a.page)
