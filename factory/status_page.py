r"""
factory/status_page.py - turns the hourly status check into the tracker page.

The page is README.md on the "status" branch of the owner's PRIVATE content repository, next to status.json.
GitHub shows it as a readable page (on a phone too) at github.com/<owner>/<repo>/tree/status, for anyone signed
in who can open that private repository. It is rebuilt from scratch on every check, so it can't go stale or drift
from status.json.

It names videos by their module number (for example "Module 1.3"), never by the factory's internal video number.
Titles come from each video's storyboard in the private content. The page is written only to the private
repository and never printed to the public log. Plain code: no AI is used.

Usage (check_posts.py calls build() itself):  python -m factory.status_page status.json README.md
"""
from __future__ import annotations

import datetime as dt
import json
import re
import sys

MON = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
COLUMNS = [("approved", "Script"), ("built", "Built"), ("approved_to_post", "OK to post"),
           ("youtube", "YouTube"), ("instagram", "Instagram")]
DETAIL = [("drafted", "Script drafted"), ("approved", "Script approved"), ("built", "Video built (in Drive)"),
          ("approved_to_post", "Your yes to post"), ("sent", "Sent by the factory"),
          ("youtube", "Visible on YouTube"), ("instagram", "Reel live on Instagram")]
ICON = {"done": "✅", "failed": "⚠️"}
NOT_YET = "⬜"


def when(text: str | None) -> str:
    """'2026-12-29 20:32' -> '29 Dec, 8:32 PM'; '2026-12-29' -> '29 Dec'; '' if empty."""
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})(?:[ T](\d{2}):(\d{2}))?", text or "")
    if not m:
        return ""
    day = f"{int(m[3])} {MON[int(m[2]) - 1]}"
    if not m[4]:
        return day
    h = int(m[4])
    return f"{day}, {h % 12 or 12}:{m[5]} {'AM' if h < 12 else 'PM'}"


def module_key(code: str | None) -> tuple:
    try:
        return (0, *(int(p) for p in str(code).split(".")))
    except ValueError:
        return (1, str(code))


def cell(text: str) -> str:
    return str(text or "").replace("|", "/").replace("\n", " ").strip()


def plain_error(e: str) -> str:
    """The check's error line in plain words, by module number, without internal video numbers."""
    m = re.match(r"(\S+) (\w+): (.*)", e)
    if not m:
        return e
    who, step, why = m.groups()
    if who == "all" and step == "instagram":
        said = re.search(r"\((\d{3})\): (.+?)\.?\)?$", why)
        return ("Instagram couldn't be read at this check" +
                (f" (Instagram answered: \"{said[2]}\")" if said else "") +
                ", so every Instagram cell shows ⚠️ until a check gets through. Posting may be blocked too.")
    return f"{who}, {step}: {why}"


def build(status: dict, titles: dict[str, tuple[str, str]]) -> str:
    """status: the status.json dict. titles: {video number: (module, title)} from the storyboards."""
    rows = []
    for vid, v in status.get("videos", {}).items():
        module, title = titles.get(vid, (None, None))
        module = module or v.get("title_number") or ""
        rows.append((module_key(module), module, title or "(title not in the storyboard)", v))
    rows.sort(key=lambda r: r[0])

    steps = lambda v, k: (v.get("steps") or {}).get(k) or {}  # noqa: E731
    live_yt = sum(steps(r[3], "youtube").get("result") == "done" for r in rows)
    live_ig = sum(steps(r[3], "instagram").get("result") == "done" for r in rows)
    waiting = [r[1] for r in rows if steps(r[3], "built").get("result") == "done"
               and steps(r[3], "approved_to_post").get("result") != "done"]
    ig_unread = any(steps(r[3], "instagram").get("result") == "failed" for r in rows)

    out = ["# Video Factory tracker", "",
           f"Checked {when(status.get('checked_at'))} India time. The factory checks every step itself, every hour, "
           "and rebuilds this page each time. Nothing here is typed by hand.", ""]
    summary = f"**{len(rows)} videos made. {live_yt} visible on YouTube, " + (
        "Instagram not readable at this check.**" if ig_unread else f"{live_ig} live on Instagram.**")
    out += [summary, ""]
    if waiting:
        out += ["Built and waiting for your yes to post: " + ", ".join(f"Module {m}" for m in waiting) + ".", ""]
    for e in status.get("errors") or []:
        out += [f"> ⚠️ {cell(plain_error(e))}", ""]

    out += ["| Module | Title | " + " | ".join(name for _, name in COLUMNS) + " |",
            "|---|---|" + "---|" * len(COLUMNS)]
    for _, module, title, v in rows:
        icons = [ICON.get(steps(v, k).get("result"), NOT_YET) for k, _ in COLUMNS]
        out.append(f"| {cell(module)} | {cell(title)} | " + " | ".join(icons) + " |")
    out += ["", "✅ done · ⬜ not yet · ⚠️ couldn't be checked at this check", "",
            "## Dates and links", ""]
    for _, module, title, v in rows:
        out += [f"<details><summary>Module {cell(module)}: {cell(title)}</summary>", ""]
        for k, name in DETAIL:
            s = steps(v, k)
            icon = ICON.get(s.get("result"), NOT_YET)
            extra = f", {when(s['at'])}" if s.get("result") == "done" and when(s.get("at")) else ""
            if s.get("result") == "failed":
                extra = ", couldn't be checked"
            out.append(f"- {icon} {name}{extra}")
        link = v.get("instagram_link") or ""
        if link.startswith("https://www.instagram.com/"):
            out.append(f"- [Open the Reel]({link})")
        out += ["", "</details>", ""]
    out += ["---", "",
            "How each step is checked: the script from the factory's record and the storyboard; built from the video "
            "file in Drive; your yes from the video's post file; YouTube from whether viewers can open the video; "
            "Instagram from the Reel on your account. A script counts as approved once its video is built, because "
            "nothing is built without your approval.", ""]
    return "\n".join(out)


if __name__ == "__main__":
    data = json.load(open(sys.argv[1], encoding="utf-8"))
    titles = json.load(open(sys.argv[3], encoding="utf-8")) if len(sys.argv) > 3 else {}
    open(sys.argv[2], "w", encoding="utf-8").write(build(data, {k: tuple(v) for k, v in titles.items()}))
