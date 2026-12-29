r"""
pipeline/scenes_build.py - write videos/<id>/scenes.py from the storyboard, so no scene code is hand-written.

Each storyboard scene names a template from brand/brand.py and gives its content as data:
  title_card  {title, subtitle?, t2c?, accent?, note?, subtitle_t2c?}
  bullets     {heading?, items, t2c?, note?}
  big_number  {value, label?, caption?}
  old_vs_new  {old, new, old_label?, new_label?}
  formula     {steps, t2c?, highlight_last?, note?}  "label  amount" steps (two spaces) line the amounts up
              on the right; a "---" step shows the first sum, then the second sum in its place
  two_column  {left_title, left_lines, right_title, right_lines, left_color?, right_color?}
  bar_chart   {labels, values, title?, colors?, unit? ("lakh" shows 18 as ₹18L)}
  outro       {}
Any other template in brand/brand.py can be named directly (route_map, question_card, steps, myth_fact,
comparison_table, equation, waterfall, waterfall_rows, fan_out, cover_card, app_cta ...); its content keys are that template's
arguments. A scene may carry "tag": {"text": ..., "kind": "warn" | "ok"}, an amber warning or green tick label at the top
right that says which block of the video the screen is in. A formula's "cues" (one narration word per step) make
each step appear as the voice says that word. A content key named "image" is a file inside the video folder (e.g. assets/paywise-home.png).
Colour names are brand names: TEAL, AMBER, CORAL, INDIGO, GREEN, VIOLET, TEXT, MUTED.

Usage:
  python pipeline/scenes_build.py videos/003-slug
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pipeline.common import load_storyboard, log, rel, scene_class_name, video_dir

COLOURS = {"TEAL", "AMBER", "CORAL", "INDIGO", "GREEN", "VIOLET", "TEXT", "MUTED"}
TEMPLATES = {
    "title_card": ("title_card", ["title", "subtitle", "accent", "t2c", "note", "subtitle_t2c", "subtitle_cue"]),
    "bullets": ("bullet_list", ["heading", "items", "marker_color", "t2c", "note", "cues"]),
    "big_number": ("big_number", ["value", "label", "caption", "start", "color"]),
    "old_vs_new": ("old_vs_new", ["old", "new", "old_label", "new_label", "hold"]),
    "formula": ("formula_build", ["steps", "highlight_last", "t2c", "note", "title", "cues", "first_note"]),
    "two_column": ("two_column", ["left_title", "left_lines", "right_title", "right_lines", "left_color", "right_color", "note",
                                  "reveal", "side", "title", "cues", "dim"]),
    "bar_chart": ("bar_chart", ["labels", "values", "title", "colors", "max_height"]),
    "outro": ("outro", []),
}

HEADER = '''"""Built by pipeline/scenes_build.py from storyboard.json. Do not edit by hand; edit the storyboard."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from brand.brand import *  # noqa
from pipeline.common import load_storyboard

SB = load_storyboard(Path(__file__).parent)
D = {s["id"]: s["duration_sec"] for s in SB["scenes"]}
W = {s["id"]: s.get("words") or [] for s in SB["scenes"]}


def lakh(v):
    return f"\\u20b9{v:g}L"
'''


def value(v):
    """Python source for a content value; brand colour names become the colour constants."""
    if isinstance(v, str) and v in COLOURS:
        return v
    if isinstance(v, list):
        return "[" + ", ".join(value(x) for x in v) + "]"
    if isinstance(v, dict):
        return "{" + ", ".join(f"{k!r}: {value(x)}" for k, x in v.items()) + "}"
    return repr(v)


def template_for(t: str) -> tuple[str, list[str]]:
    """(brand function, allowed content keys) for a template name: the named ones above, or any template
    function in brand/brand.py, whose arguments (after the scene) are the content keys."""
    if t in TEMPLATES:
        return TEMPLATES[t]
    import inspect
    from brand import brand
    fn = getattr(brand, t, None)
    if t.startswith("_") or not inspect.isfunction(fn) or fn.__module__ != brand.__name__:
        return None, []
    params = list(inspect.signature(fn).parameters)
    if not params or params[0] != "scene":
        return None, []
    return t, [p for p in params[1:] if p != "duration"]


def scene_source(scene: dict, first: bool = False) -> str:
    t = scene.get("template")
    func, allowed = template_for(t)
    if func is None:
        sys.exit(f"{scene['id']}: unknown template '{t}'.")
    content = scene.get("content") or {}
    extra = set(content) - set(allowed) - {"unit"}
    if extra:
        sys.exit(f"{scene['id']}: template '{t}' does not take: {', '.join(sorted(extra))}")
    args = [f"{k}=str(Path(__file__).parent / {v!r})" if k == "image" else f"{k}={value(v)}"
            for k, v in content.items() if k != "unit"]
    if t == "bar_chart" and content.get("unit") == "lakh":
        args.append("fmt=lakh")
    if any(k in ("cue", "cues", "lights") or k.endswith("_cue") or k.endswith("_cues") for k in content):
        args.append(f"words=W[{scene['id']!r}]")
    args.append(f"duration=D[{scene['id']!r}]")
    tag = scene.get("tag")
    pre = f"block_tag(self, {tag['text']!r}, {tag.get('kind', 'warn')!r})\n        " if tag else ""
    # The video's first scene opens at full size on frame one, with no fade-in (owner's rule, 28 Dec 2026).
    opening = "    instant_open = True\n\n" if first else ""
    return (f"\n\nclass {scene_class_name(scene['id'])}(BrandScene):\n{opening}    def construct(self):\n"
            f"        {pre}{func}(self, {', '.join(args)})\n")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("video")
    args = ap.parse_args()
    vdir = video_dir(args.video)
    sb = load_storyboard(vdir)
    out = vdir / "scenes.py"
    out.write_text(HEADER + "".join(scene_source(s, i == 0) for i, s in enumerate(sb["scenes"])), encoding="utf-8")
    log(f"Wrote {rel(out)}: {len(sb['scenes'])} scenes.")


if __name__ == "__main__":
    main()
