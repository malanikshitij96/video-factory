"""Instagram Reels through Meta's Instagram API with Unified Login (no Facebook Page needed).

Since late 2026 new Meta apps can't use the older "Instagram Login"; they use Unified Login, which
needs the app to belong to a business portfolio. Its token (a business system user token, set to
never expire) goes in the IG_ACCESS_TOKEN secret. The Instagram account number is looked up from the
token, so IG_USER_ID is optional.

Meta fetches the video from a public address, so the caller opens a Drive share link only for
the minutes Meta needs it, then closes it.
"""
from __future__ import annotations

import os
import time

import requests

GRAPH = "https://graph.facebook.com/v26.0"


def _check(r: requests.Response, what: str) -> dict:
    if r.status_code >= 300:
        try:
            msg = r.json().get("error", {}).get("message", "")
        except ValueError:
            msg = ""
        msg = msg or r.text   # the upload address answers in its own format: show what it said
        raise SystemExit(f"Instagram {what} failed ({r.status_code}): {msg[:200]}")
    return r.json()


def _token() -> str:
    tok = os.environ.get("IG_ACCESS_TOKEN", "").strip()
    if not tok:
        raise SystemExit("The IG_ACCESS_TOKEN secret is missing.")
    return tok


def accounts() -> list[str]:
    """Instagram account numbers this token was given."""
    r = requests.get(f"{GRAPH}/me/assigned_instagram_accounts", params={"access_token": _token()}, timeout=30)
    return [str(a["id"]) for a in _check(r, "account lookup").get("data", []) if a.get("id")]


def user_id() -> str:
    uid = os.environ.get("IG_USER_ID", "").strip()
    if uid:
        return uid
    ids = accounts()
    if len(ids) != 1:
        raise SystemExit(f"The token has {len(ids)} Instagram accounts; save the one to post to as IG_USER_ID.")
    return ids[0]


def post_reel_file(video: "os.PathLike", caption: str, share_to_feed: bool = True) -> str:
    """Post a Reel by sending the file itself to Meta (resumable upload), so no public link is needed."""
    user, tok = user_id(), _token()
    r = requests.post(f"{GRAPH}/{user}/media", data={"media_type": "REELS", "upload_type": "resumable",
                                                      "caption": caption[:2200], "share_to_feed": str(share_to_feed).lower(),
                                                      "access_token": tok}, timeout=60)
    started = _check(r, "upload start")
    container = started["id"]
    # Meta returns the upload address with the container; the address carries the API version
    # (https://rupload.facebook.com/ig-api-upload/<version>/<container>). Without the version Meta answers 400.
    upload_url = started.get("uri") or f"https://rupload.facebook.com/ig-api-upload/{GRAPH.rsplit('/', 1)[-1]}/{container}"
    data = open(video, "rb").read()
    r = requests.post(upload_url, data=data, timeout=600,
                      headers={"Authorization": f"OAuth {tok}", "offset": "0", "file_size": str(len(data))})
    _check(r, "file upload")
    return _finish(user, tok, container)


def post_reel(video_url: str, caption: str, share_to_feed: bool = True) -> str:
    """Post a Reel that Meta fetches from a public address."""
    user, tok = user_id(), _token()
    r = requests.post(f"{GRAPH}/{user}/media", data={"media_type": "REELS", "video_url": video_url,
                                                      "caption": caption[:2200], "share_to_feed": str(share_to_feed).lower(),
                                                      "access_token": tok}, timeout=60)
    container = _check(r, "upload")["id"]
    return _finish(user, tok, container)


def _finish(user: str, tok: str, container: str) -> str:
    # Check once a minute until Meta has processed the video.
    for _ in range(8):
        time.sleep(60)
        s = _check(requests.get(f"{GRAPH}/{container}", params={"fields": "status_code", "access_token": tok},
                                timeout=30), "status")
        code = s.get("status_code")
        if code == "FINISHED":
            break
        if code in ("ERROR", "EXPIRED"):
            raise SystemExit(f"Instagram couldn't process the video ({code}). The video may be in a format Instagram rejects.")
    else:
        raise SystemExit("Instagram was still processing after 8 minutes; the next slot will try again.")
    r = requests.post(f"{GRAPH}/{user}/media_publish", data={"creation_id": container, "access_token": tok}, timeout=60)
    return _check(r, "publish")["id"]


def permalink(media_id: str) -> str:
    """The public address of a published post (read only)."""
    r = requests.get(f"{GRAPH}/{media_id}", params={"fields": "permalink", "access_token": _token()}, timeout=30)
    return _check(r, "permalink").get("permalink", "")


def check() -> str:
    """Read-only check that the token works and reaches one Instagram account. Posts nothing."""
    ids = accounts()
    set_id = os.environ.get("IG_USER_ID", "").strip()
    note = f"{len(ids)} Instagram account(s) linked"
    if set_id:
        note += "; IG_USER_ID " + ("matches" if set_id in ids else "does NOT match")
    acc = user_id()
    info = _check(requests.get(f"{GRAPH}/{acc}", params={"fields": "id", "access_token": _token()}, timeout=30), "account read")
    return f"token works; {note}; account readable: {'yes' if info.get('id') else 'no'}"


def refresh_token() -> str:
    raise SystemExit("Unified Login tokens set to never expire need no renewal.")
