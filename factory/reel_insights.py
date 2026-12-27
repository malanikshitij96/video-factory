r"""
factory/reel_insights.py - reads the numbers Instagram keeps for every Reel on the linked account, and saves them.

Read only: it never posts, edits or deletes anything on Instagram, Drive or YouTube. Plain code: no AI is used.

What it collects (names as in Meta's Instagram API docs, v26):
  per Reel      views, reach, likes, comments, shares, saved, reposts, total_interactions,
                ig_reels_avg_watch_time, ig_reels_video_view_total_time, reels_skip_rate
                (and facebook_views / crossposted_views, which Meta only gives when a Reel was shared to Facebook)
                plus the post time, caption and link, and from the factory: module, title, cover line, first spoken
                line, music track, number of screens and words, and the video's length (from its Drive record)
  per day       account views split by follower / non-follower and by Reels / feed / stories, reach split the same
                way, accounts engaged, interactions, likes, comments, shares, saves, profile link taps, follows
                (Meta gives no follower split for a single Reel, so the daily split is the way to see who watched)
  audience      follower and engaged-audience age, gender, city and country, which Meta only gives from 100
                followers (or 100 engagements); until then the file says so instead of failing

Every metric Meta refuses is listed with Meta's reason under "unavailable", so nothing is guessed.
The numbers stay in the owner's private repository; the public log shows only counts.

Usage (GitHub runs this once a day):  python -m factory.reel_insights --out <folder>
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import re
from pathlib import Path

import requests

from factory import google_api as g
from factory import instagram_api as ig
from factory.run import IST, content_dir, factory_folders, read_state

REEL_METRICS = ["views", "reach", "likes", "comments", "shares", "saved", "reposts", "total_interactions",
                "ig_reels_avg_watch_time", "ig_reels_video_view_total_time", "reels_skip_rate"]
FACEBOOK_METRICS = ["facebook_views", "crossposted_views"]     # Meta errors on these unless shared to Facebook
DAY_TOTALS = ["accounts_engaged", "total_interactions", "likes", "comments", "shares", "saves", "replies",
              "reposts", "profile_links_taps", "follows_and_unfollows"]
DAY_SPLITS = [("views", "follower_type"), ("views", "media_product_type"),
              ("reach", "follow_type"), ("reach", "media_product_type")]
DEMOGRAPHICS = ["follower_demographics", "engaged_audience_demographics"]
DEMO_SPLITS = ["age", "gender", "city", "country"]
LOOKBACK_DAYS = 30


def get(path: str, **params) -> tuple[dict | None, str | None]:
    """One read from Meta. Returns (answer, None) or (None, Meta's reason). The token goes in a header, never a URL."""
    url = path if path.startswith("http") else f"{ig.GRAPH}/{path}"
    try:
        r = requests.get(url, params=params, headers={"Authorization": f"OAuth {ig._token()}"}, timeout=60)
    except requests.RequestException as e:
        return None, f"no answer from Meta ({type(e).__name__})"
    try:
        body = r.json()
    except ValueError:
        return None, f"unreadable answer ({r.status_code})"
    if r.status_code >= 300 or "error" in body:
        err = body.get("error", {})
        return None, f"{err.get('message', 'error')} (code {err.get('code', r.status_code)})"[:240]
    return body, None


def values(answer: dict) -> dict:
    """{metric: number} from an insights answer (lifetime or total_value)."""
    out = {}
    for m in answer.get("data", []):
        if "total_value" in m:
            out[m["name"]] = m["total_value"].get("value")
        elif m.get("values"):
            out[m["name"]] = m["values"][-1].get("value")
    return out


def reel_insights(media_id: str, unavailable: list) -> dict:
    """All Reel metrics: asked together first, then one by one if Meta refuses the set, so one bad metric costs nothing."""
    ans, err = get(f"{media_id}/insights", metric=",".join(REEL_METRICS))
    if ans:
        got = values(ans)
    else:
        got = {}
        for m in REEL_METRICS:
            a, e = get(f"{media_id}/insights", metric=m)
            if a:
                got.update(values(a))
            else:
                unavailable.append({"what": m, "media": media_id, "reason": e})
    for m in FACEBOOK_METRICS:
        a, _ = get(f"{media_id}/insights", metric=m)
        if a:
            got.update(values(a))
    return got


def list_media(user: str) -> tuple[list[dict], str | None]:
    fields = "id,caption,media_type,media_product_type,timestamp,permalink,like_count,comments_count"
    out, url, params = [], f"{user}/media", {"fields": fields, "limit": 50}
    while url:
        ans, err = get(url, **params)
        if not ans:
            return out, err
        out += ans.get("data", [])
        url, params = ans.get("paging", {}).get("next"), {}
    return out, None


def day_window(day: dt.date) -> tuple[int, int]:
    start = dt.datetime.combine(day, dt.time(), IST)
    return int(start.timestamp()), int((start + dt.timedelta(days=1)).timestamp())


def daily_account(user: str, first_day: dt.date, unavailable: list) -> list[dict]:
    """One row per India day from the first post (at most 30 days back) to yesterday."""
    today = dt.datetime.now(IST).date()
    start = max(first_day, today - dt.timedelta(days=LOOKBACK_DAYS))
    rows, skip = [], set()
    day = start
    while day < today:
        since, until = day_window(day)
        row = {"date": day.isoformat()}
        ans, err = get(f"{user}/insights", metric=",".join(DAY_TOTALS), period="day", metric_type="total_value",
                       since=since, until=until)
        if ans:
            row.update(values(ans))
        else:
            for m in DAY_TOTALS:
                if m in skip:
                    continue
                a, e = get(f"{user}/insights", metric=m, period="day", metric_type="total_value", since=since, until=until)
                if a:
                    row.update(values(a))
                else:
                    skip.add(m)
                    unavailable.append({"what": f"daily {m}", "reason": e})
        for metric, split in DAY_SPLITS:
            key = f"{metric}_by_{split}"
            if key in skip:
                continue
            a, e = get(f"{user}/insights", metric=metric, period="day", metric_type="total_value", breakdown=split,
                       since=since, until=until)
            if not a:
                skip.add(key)
                unavailable.append({"what": f"daily {key}", "reason": e})
                continue
            for m in a.get("data", []):
                tv = m.get("total_value", {})
                row[f"{metric}_total"] = tv.get("value")
                parts = {}
                for b in tv.get("breakdowns", []):
                    for r in b.get("results", []):
                        parts["/".join(r.get("dimension_values", []))] = r.get("value")
                row[key] = parts
        rows.append(row)
        day += dt.timedelta(days=1)
    return rows


def audience(user: str, unavailable: list) -> dict:
    out = {}
    for metric in DEMOGRAPHICS:
        out[metric] = {}
        for split in DEMO_SPLITS:
            a, e = get(f"{user}/insights", metric=metric, period="lifetime", metric_type="total_value",
                       timeframe="this_month", breakdown=split)
            parts = {}
            for m in (a or {}).get("data", []):
                for b in m.get("total_value", {}).get("breakdowns", []):
                    for r in b.get("results", []):
                        parts["/".join(r.get("dimension_values", []))] = r.get("value")
            if parts:
                out[metric][split] = parts
            else:
                out[metric][split] = None
                unavailable.append({"what": f"{metric} by {split}",
                                    "reason": e or "Meta returned nothing (usually fewer than 100 followers or engagements)"})
    return out


def norm(s: str) -> str:
    return re.sub(r"\W+", " ", (s or "").lower()).strip()[:60]


def factory_videos(errors: list) -> list[dict]:
    """What the factory knows about each video: script details from the private content, length from Drive."""
    vids = []
    try:
        folders = factory_folders()
    except SystemExit as e:
        folders = None
        errors.append(f"Drive could not be read ({str(e)[:80]})")
    for d in sorted(p for p in (content_dir() / "videos").iterdir() if p.is_dir() and re.match(r"\d{3}$", p.name)):
        try:
            sb = json.loads((d / "storyboard.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        try:
            pub = json.loads((d / "publish.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            pub = {}
        spoken = [s.get("narration", "") for s in sb.get("scenes", []) if s.get("narration")]
        first = re.sub(r"\s*\[pause\]\s*", " ", spoken[0]).strip() if spoken else ""
        words = sum(len(re.sub(r"\[pause\]", " ", t).split()) for t in spoken)
        music = sb.get("music") or ""
        v = {"video": d.name, "module": sb.get("module"), "title": sb.get("title"), "cover_line": sb.get("cover_title"),
             "first_spoken_line": first, "screens": len(sb.get("scenes", [])), "spoken_words": words,
             "music": Path(music).stem if music and music != "rotate" else music or None,
             "music_theme": Path(music).parent.name if music.count("/") > 2 else None,
             "instagram_caption": pub.get("instagram_caption", ""), "length_sec": None, "instagram_id": None}
        if folders:
            for key in ("ready", "posted"):
                try:
                    hit = g.drive_find(d.name, folders[key], folder=True)
                    if hit:
                        st = read_state(hit["id"])
                        v["length_sec"] = st.get("length_sec")
                        v["instagram_id"] = st.get("instagram_id")
                        v["music_used"] = st.get("music")
                        break
                except SystemExit as e:
                    errors.append(f"Drive record for {d.name} could not be read ({str(e)[:60]})")
        vids.append(v)
    return vids


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True, help="folder to write insights.json and reels.csv into")
    out_dir = Path(ap.parse_args().out)
    out_dir.mkdir(parents=True, exist_ok=True)
    unavailable, errors = [], []
    now = dt.datetime.now(IST)

    user = ig.user_id()
    perms, _ = get("me/permissions")
    granted = sorted(p["permission"] for p in (perms or {}).get("data", []) if p.get("status") == "granted")
    acct, err = get(user, fields="username,followers_count,follows_count,media_count")
    if err:
        errors.append(f"account details: {err}")
    media, err = list_media(user)
    if err:
        errors.append(f"media list: {err}")
    reels = [m for m in media if m.get("media_product_type") == "REELS"]

    vids = factory_videos(errors)
    by_id = {v["instagram_id"]: v for v in vids if v.get("instagram_id")}
    by_caption = {norm(v["instagram_caption"]): v for v in vids if v.get("instagram_caption")}

    rows, matched = [], set()
    for m in sorted(reels, key=lambda x: x.get("timestamp", "")):
        v = by_id.get(m["id"]) or by_caption.get(norm(m.get("caption", ""))) or {}
        if v:
            matched.add(v["video"])
        posted = dt.datetime.fromisoformat(m["timestamp"].replace("+0000", "+00:00")).astimezone(IST)
        ins = reel_insights(m["id"], unavailable)
        length = v.get("length_sec")
        avg_ms = ins.get("ig_reels_avg_watch_time")
        row = {
            "module": v.get("module") or ({"003": "1.1", "004": "1.2", "005": "1.3"}.get(v.get("video", ""))),
            "video": v.get("video"), "title": v.get("title"), "cover_line": v.get("cover_line"),
            "first_spoken_line": v.get("first_spoken_line"), "music": v.get("music_used") or v.get("music"),
            "music_theme": v.get("music_theme"), "screens": v.get("screens"), "spoken_words": v.get("spoken_words"),
            "length_sec": length, "posted_ist": posted.strftime("%Y-%m-%d %H:%M"), "weekday": posted.strftime("%a"),
            "days_live": round((now - posted).total_seconds() / 86400, 1),
            "instagram_id": m["id"], "link": m.get("permalink"), "caption": m.get("caption", ""),
            "like_count": m.get("like_count"), "comments_count": m.get("comments_count"),
            **ins,
        }
        if avg_ms is not None and length:
            row["avg_watch_sec"] = round(avg_ms / 1000, 1)
            row["watched_share_of_length"] = round(avg_ms / 1000 / length, 3)
        views = ins.get("views")
        if views:
            for k in ("likes", "comments", "shares", "saved"):
                if ins.get(k) is not None:
                    row[f"{k}_per_1000_views"] = round(ins[k] * 1000 / views, 1)
            if ins.get("reach"):
                row["views_per_person"] = round(views / ins["reach"], 2)
        rows.append(row)

    first_day = min((dt.date.fromisoformat(r["posted_ist"][:10]) for r in rows), default=now.date())
    days = daily_account(user, first_day, unavailable)
    aud = audience(user, unavailable)

    data = {
        "checked_at_ist": now.strftime("%Y-%m-%d %H:%M"),
        "note": "Read only. Meta's numbers can lag up to 48 hours; 'reach' and 'reels_skip_rate' are Meta's estimates. "
                "Watch time is in milliseconds. reels_skip_rate is the share of views that left within 3 seconds. "
                "Meta gives no follower / non-follower split for a single Reel: see daily views_by_follower_type.",
        "token_permissions": granted or "could not be read",
        "account": {k: (acct or {}).get(k) for k in ("username", "followers_count", "follows_count", "media_count")},
        "reels": rows,
        "daily": days,
        "audience": aud,
        "factory_videos_not_found_on_instagram": [v["video"] for v in vids if v["video"] not in matched],
        "unavailable": unavailable,
        "errors": errors,
    }
    (out_dir / "insights.json").write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")

    cols = ["module", "title", "posted_ist", "weekday", "days_live", "length_sec", "like_count", "comments_count", "views", "reach", "views_per_person",
            "avg_watch_sec", "watched_share_of_length", "reels_skip_rate", "likes", "comments", "shares", "saved",
            "reposts", "total_interactions", "shares_per_1000_views", "saved_per_1000_views", "music", "cover_line",
            "first_spoken_line", "link"]
    with open(out_dir / "reels.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)

    # Public log: counts and metric names only, never numbers, titles or captions.
    print(f"{len(rows)} Reels read, {len(days)} days of account numbers, "
          f"{sum(1 for x in aud.values() for y in x.values() if y)} audience splits available.")
    print("Token permissions: " + (", ".join(granted) if granted else "could not be read"))
    if rows and all(r.get("views") is None and r.get("reach") is None for r in rows):
        print("No Reel numbers: Meta refused them. The Instagram token needs the instagram_manage_insights permission.")
    refused = sorted({u['what'].split(' by ')[0] for u in unavailable})
    if refused:
        print("Not given by Meta: " + ", ".join(refused))
    for e in errors:
        print("Problem: " + re.sub(r"\d{6,}", "#", e))
    if not rows and errors:
        raise SystemExit("Nothing was read.")


if __name__ == "__main__":
    main()
