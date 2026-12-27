"""Google Drive and YouTube, called with the owner's own Google sign-in (a refresh token made once
with tools/get_google_token.py). A robot (service) account can't be used: it has no Drive storage.

Environment: GOOGLE_CLIENT_ID, GOOGLE_CLIENT_SECRET, GOOGLE_REFRESH_TOKEN.
"""
from __future__ import annotations

import json
import os
import time
from pathlib import Path

import requests

TOKEN_URL = "https://oauth2.googleapis.com/token"
DRIVE = "https://www.googleapis.com/drive/v3"
DRIVE_UP = "https://www.googleapis.com/upload/drive/v3/files"
YT_UP = "https://www.googleapis.com/upload/youtube/v3"
YT = "https://www.googleapis.com/youtube/v3"
FOLDER = "application/vnd.google-apps.folder"

_token: dict = {}


def token() -> str:
    if _token.get("exp", 0) > time.time() + 60:
        return _token["access"]
    r = requests.post(TOKEN_URL, data={
        "client_id": os.environ["GOOGLE_CLIENT_ID"], "client_secret": os.environ["GOOGLE_CLIENT_SECRET"],
        "refresh_token": os.environ["GOOGLE_REFRESH_TOKEN"], "grant_type": "refresh_token"}, timeout=30)
    if r.status_code != 200:
        raise SystemExit(f"Google sign-in failed ({r.status_code}). The sign-in may have expired: run "
                         "tools/get_google_token.py again and update the GOOGLE_REFRESH_TOKEN secret.")
    d = r.json()
    _token.update(access=d["access_token"], exp=time.time() + d.get("expires_in", 3600))
    return _token["access"]


def _h(extra: dict | None = None) -> dict:
    return {"Authorization": f"Bearer {token()}", **(extra or {})}


class NotAllowed(Exception):
    """The sign-in doesn't include the permission this call needs."""


def _check(r: requests.Response, what: str) -> dict:
    if r.status_code == 403 and "insufficient" in r.text.lower():
        raise NotAllowed(what)
    if r.status_code >= 300:
        # Google's error text names the problem but not the file contents, so it is safe to show.
        try:
            msg = r.json().get("error", {}).get("message", "")
        except ValueError:
            msg = ""
        raise SystemExit(f"{what} failed ({r.status_code}): {msg[:200]}")
    return r.json() if r.content else {}


def _resumable(url: str, meta: dict, path: Path, mime: str, what: str) -> dict:
    size = path.stat().st_size
    r = requests.post(url, headers=_h({"Content-Type": "application/json; charset=UTF-8",
                                       "X-Upload-Content-Type": mime, "X-Upload-Content-Length": str(size)}),
                      data=json.dumps(meta), timeout=60)
    if r.status_code >= 300:
        _check(r, what)
    loc = r.headers["Location"]
    with open(path, "rb") as f:
        for attempt in range(5):
            r = requests.put(loc, headers={"Content-Type": mime, "Content-Length": str(size)}, data=f, timeout=1800)
            if r.status_code in (200, 201):
                return r.json()
            if r.status_code < 500:
                _check(r, what)
            time.sleep(5 * (attempt + 1))
            f.seek(0)
    raise SystemExit(f"{what} failed after retries.")


# ----------------------------------------------------------------------------- Drive
def drive_find(name: str, parent: str | None = None, folder: bool | None = None) -> dict | None:
    q = [f"name = '{name.replace(chr(39), chr(92) + chr(39))}'", "trashed = false"]
    if parent:
        q.append(f"'{parent}' in parents")
    if folder is True:
        q.append(f"mimeType = '{FOLDER}'")
    r = requests.get(f"{DRIVE}/files", headers=_h(), params={"q": " and ".join(q), "fields": "files(id,name)",
                                                             "pageSize": 10}, timeout=30)
    files = _check(r, "Drive search").get("files", [])
    return files[0] if files else None


def drive_folder(name: str, parent: str | None = None) -> str:
    """Return the id of a folder, making it if it isn't there."""
    f = drive_find(name, parent, folder=True)
    if f:
        return f["id"]
    meta = {"name": name, "mimeType": FOLDER, **({"parents": [parent]} if parent else {})}
    r = requests.post(f"{DRIVE}/files", headers=_h(), json=meta, params={"fields": "id"}, timeout=30)
    return _check(r, "Drive folder")["id"]


def drive_upload(path: Path, folder_id: str, name: str | None = None, mime: str = "application/octet-stream") -> str:
    name = name or path.name
    old = drive_find(name, folder_id)
    if old:  # replace, so a rebuilt video keeps one copy
        requests.delete(f"{DRIVE}/files/{old['id']}", headers=_h(), timeout=30)
    meta = {"name": name, "parents": [folder_id]}
    return _resumable(f"{DRIVE_UP}?uploadType=resumable&fields=id", meta, path, mime, f"Drive upload")["id"]


def drive_download(file_id: str, dest: Path) -> Path:
    with requests.get(f"{DRIVE}/files/{file_id}", headers=_h(), params={"alt": "media"}, stream=True, timeout=600) as r:
        if r.status_code >= 300:
            _check(r, "Drive download")
        with open(dest, "wb") as f:
            for chunk in r.iter_content(1 << 20):
                f.write(chunk)
    return dest


def drive_list(folder_id: str) -> list[dict]:
    r = requests.get(f"{DRIVE}/files", headers=_h(), params={
        "q": f"'{folder_id}' in parents and trashed = false", "fields": "files(id,name,mimeType)",
        "orderBy": "name", "pageSize": 100}, timeout=30)
    return _check(r, "Drive list").get("files", [])


def drive_move(file_id: str, old_parent: str, new_parent: str) -> None:
    r = requests.patch(f"{DRIVE}/files/{file_id}", headers=_h(),
                       params={"addParents": new_parent, "removeParents": old_parent}, timeout=30)
    _check(r, "Drive move")


def drive_share_link_on(file_id: str) -> tuple[str, str]:
    """Let anyone with the link read this one file; return (permission id, direct download address)."""
    r = requests.post(f"{DRIVE}/files/{file_id}/permissions", headers=_h(),
                      json={"role": "reader", "type": "anyone"}, params={"fields": "id"}, timeout=30)
    pid = _check(r, "Drive share")["id"]
    return pid, f"https://drive.google.com/uc?export=download&id={file_id}"


def drive_share_link_off(file_id: str, permission_id: str) -> None:
    r = requests.delete(f"{DRIVE}/files/{file_id}/permissions/{permission_id}", headers=_h(), timeout=30)
    if r.status_code not in (204, 404):
        _check(r, "Drive unshare")


# ----------------------------------------------------------------------------- YouTube
def youtube_upload(video: Path, title: str, description: str, tags: list[str], publish_at: str | None,
                   synthetic: bool = True, category: str = "27") -> str:
    """Upload as public (the owner's rule, 27 Dec 2026: posting happens only after his yes, so no private step).
    With publish_at (ISO time, e.g. 2026-12-24T12:53:00Z) it goes up private and YouTube makes it public at that
    time. YouTube may still keep an upload private for an app it hasn't reviewed: check with youtube_status.
    Category 27 = Education."""
    status = {"privacyStatus": "private" if publish_at else "public", "selfDeclaredMadeForKids": False,
              "containsSyntheticMedia": synthetic}
    if publish_at:
        status["publishAt"] = publish_at
    meta = {"snippet": {"title": title[:100], "description": description[:5000], "tags": tags[:30],
                        "categoryId": category, "defaultLanguage": "en", "defaultAudioLanguage": "en"},
            "status": status}
    url = f"{YT_UP}/videos?uploadType=resumable&part=snippet,status"
    return _resumable(url, meta, video, "video/mp4", "YouTube upload")["id"]


def youtube_caption(video_id: str, srt: Path, name: str = "English") -> None:
    meta = {"snippet": {"videoId": video_id, "language": "en", "name": name, "isDraft": False}}
    url = f"{YT_UP}/captions?uploadType=resumable&part=snippet"
    _resumable(url, meta, srt, "application/octet-stream", "YouTube captions")


def youtube_status(video_id: str) -> dict:
    r = requests.get(f"{YT}/videos", headers=_h(), params={"part": "status", "id": video_id}, timeout=30)
    items = _check(r, "YouTube status").get("items", [])
    return items[0]["status"] if items else {}
