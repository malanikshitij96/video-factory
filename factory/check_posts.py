r"""
factory/check_posts.py - read-only check of where each video stands on YouTube and Instagram.

Reads each video's state in Drive (Ready or Posted), asks YouTube for the upload's privacy status, and lists
recent Reels on the linked Instagram account. Posts, changes and deletes nothing. The public run log shows only
video numbers and statuses; the full detail (ids, links, times, caption starts) goes to a file that the workflow
encrypts to the reviewer's key, so only the reviewer can read it.

Usage (GitHub runs this):  python -m factory.check_posts 003 004 005
"""
from __future__ import annotations

import json
import sys

from factory import google_api as g
from factory import instagram_api as ig
from factory.run import factory_folders, read_state


def main(vids: list[str]) -> None:
    f = factory_folders()
    detail = {"videos": {}, "instagram_recent": []}
    for vid in vids:
        row = {}
        folder = None
        for key in ("ready", "posted"):
            hit = g.drive_find(vid, f[key], folder=True)
            if hit:
                folder, row["drive_folder"] = hit["id"], key
                break
        state = read_state(folder) if folder else {}
        row["state"] = {k: v for k, v in state.items() if k in ("status", "youtube_id", "instagram_id", "approved",
                                                                 "youtube_uploaded", "instagram_posted")}
        yid = state.get("youtube_id")
        if yid:
            try:
                st = g.youtube_status(yid)
                row["youtube"] = st.get("privacyStatus", "not found") if st else "not found on YouTube"
            except BaseException as e:
                # The sign-in may only allow uploads. YouTube's public embed check needs no sign-in: it answers
                # for public and unlisted videos, and refuses private or removed ones.
                import requests
                oe = requests.get("https://www.youtube.com/oembed", timeout=30,
                                  params={"format": "json", "url": f"https://www.youtube.com/watch?v={yid}"})
                row["youtube_api_error"] = f"{type(e).__name__}: {str(e)[:160]}"
                row["youtube"] = ("public or unlisted (seen without signing in)" if oe.status_code == 200
                                  else f"private or removed (not visible without signing in, {oe.status_code})")
        else:
            row["youtube"] = "no upload recorded by the factory"
        iid = state.get("instagram_id")
        if iid:
            try:
                row["instagram_permalink"] = ig.permalink(iid)
            except BaseException as e:
                row["instagram_permalink"] = f"can't read ({str(e)[:120]})"
        detail["videos"][vid] = row
        print(f"{vid}: drive {row.get('drive_folder', 'not found')}; youtube {row['youtube'].split(' (')[0]}; "
              f"instagram {'recorded' if iid else 'not recorded by the factory'}")
    try:
        import requests
        r = requests.get(f"{ig.GRAPH}/{ig.user_id()}/media", timeout=30,
                         params={"fields": "id,caption,permalink,timestamp,media_type", "limit": 25,
                                 "access_token": ig._token()})
        items = ig._check(r, "media list").get("data", [])
        detail["instagram_recent"] = [{"permalink": i.get("permalink"), "time": i.get("timestamp"),
                                       "type": i.get("media_type"), "caption_start": (i.get("caption") or "")[:90]}
                                      for i in items]
        print(f"instagram: {len(items)} recent posts read")
    except BaseException as e:
        detail["instagram_recent"] = f"can't read ({str(e)[:160]})"
        print("instagram: recent posts could not be read")
    with open("post-check.json", "w", encoding="utf-8") as fh:
        json.dump(detail, fh, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main(sys.argv[1:] or ["003", "004", "005"])
