"""Instagram Reels through Meta's Instagram API with Instagram Login (no Facebook Page needed).

Meta fetches the video from a public address, so the caller opens a Drive share link only for
the minutes Meta needs it, then closes it. Environment: IG_USER_ID, IG_ACCESS_TOKEN.
"""
from __future__ import annotations

import os
import time

import requests

GRAPH = "https://graph.instagram.com"


def _check(r: requests.Response, what: str) -> dict:
    if r.status_code >= 300:
        try:
            msg = r.json().get("error", {}).get("message", "")
        except ValueError:
            msg = ""
        raise SystemExit(f"Instagram {what} failed ({r.status_code}): {msg[:200]}")
    return r.json()


def post_reel(video_url: str, caption: str, share_to_feed: bool = True) -> str:
    user, tok = os.environ["IG_USER_ID"], os.environ["IG_ACCESS_TOKEN"]
    r = requests.post(f"{GRAPH}/{user}/media", data={"media_type": "REELS", "video_url": video_url,
                                                      "caption": caption[:2200], "share_to_feed": str(share_to_feed).lower(),
                                                      "access_token": tok}, timeout=60)
    container = _check(r, "upload")["id"]
    # Meta's guide: check once a minute, for no more than 5 minutes.
    for _ in range(6):
        time.sleep(60)
        s = _check(requests.get(f"{GRAPH}/{container}", params={"fields": "status_code", "access_token": tok},
                                timeout=30), "status")
        code = s.get("status_code")
        if code == "FINISHED":
            break
        if code in ("ERROR", "EXPIRED"):
            raise SystemExit(f"Instagram couldn't process the video ({code}). Check the Drive link reached Meta.")
    else:
        raise SystemExit("Instagram was still processing after 6 minutes; the run will try again tomorrow.")
    r = requests.post(f"{GRAPH}/{user}/media_publish", data={"creation_id": container, "access_token": tok}, timeout=60)
    return _check(r, "publish")["id"]


def check() -> str:
    """Read-only check that the token works and belongs to IG_USER_ID. Posts nothing."""
    me = _check(requests.get(f"{GRAPH}/me", params={"fields": "user_id,account_type",
                                                     "access_token": os.environ["IG_ACCESS_TOKEN"]}, timeout=30), "sign-in check")
    same = str(me.get("user_id")) == os.environ.get("IG_USER_ID", "").strip()
    return f"token works; account type {me.get('account_type', 'unknown')}; IG_USER_ID {'matches' if same else 'does NOT match'}"


def refresh_token() -> str:
    """Instagram sign-in tokens last 60 days; this returns a fresh one (the caller saves it)."""
    r = requests.get(f"{GRAPH}/refresh_access_token",
                     params={"grant_type": "ig_refresh_token", "access_token": os.environ["IG_ACCESS_TOKEN"]}, timeout=30)
    return _check(r, "token refresh")["access_token"]
