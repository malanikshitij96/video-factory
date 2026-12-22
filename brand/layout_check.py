"""
brand/layout_check.py - checks every screen's final frame and stops the build if the layout is wrong.

Called from BrandScene.tear_down (after a scene's animations, when all its text is on screen). The checks:
  text_shrunk      text drawn smaller than the size its template asked for (text never shrinks to fit)
  text_too_small   text below the note size
  off_grid         anything outside the side margins or the top/bottom safe zones
  card_overflow    text that sticks out of the card it sits in
  card_tight       text touching the edge of its card, with no breathing space
  text_overlap     two pieces of text on top of each other
  label_crowded    text closer than 0.45 units (54 px) to the PayWise India label
  brand_twice      the PayWise India name shown more than once
  orphan_word      a wrapped sentence (4 words or more) whose last line is a single word
  image_too_small  a screenshot shown at less than half its own size, too small to read on a phone
  unbalanced       content stuck in the top or bottom of the screen instead of centred
  too_full         the screen's content fills almost the whole safe area: cut words in the script
Set LAYOUT_CHECK=off to render without the checks (for drafts only). Plain code: no AI is used.
"""
from __future__ import annotations

import os

import numpy as np
CARD_PAD = 0.12     # text keeps at least this much space from a card's edge
MAX_BLOCK_H = 8.7   # all the height between the gap under the label and the content bottom
from manim import ImageMobject, Mobject, Polygram, Rectangle, RoundedRectangle, Text

from brand.tokens import (BRAND_NAME, CONTENT_MID_Y, GRID_LEFT, GRID_RIGHT, MIN_IMAGE_SCALE, MIN_TEXT_SIZE,
                          SAFE_BOTTOM_Y, SAFE_TOP_Y)

TOL = 0.04


class LayoutError(Exception):
    pass


def _box(m: Mobject):
    lo, hi = m.get_corner(np.array([-1, -1, 0])), m.get_corner(np.array([1, 1, 0]))
    return lo[0], lo[1], hi[0], hi[1]


def _overlap(a, b, pad=0.0):
    return a[0] < b[2] - pad and b[0] < a[2] - pad and a[1] < b[3] - pad and b[1] < a[3] - pad


def _inside(inner, outer, tol=TOL):
    return inner[0] >= outer[0] - tol and inner[1] >= outer[1] - tol and inner[2] <= outer[2] + tol and inner[3] <= outer[3] + tol


def _visible(m: Mobject) -> bool:
    try:
        return max(m.get_fill_opacity(), m.get_stroke_opacity()) > 0.05
    except Exception:
        return True


def check(scene) -> list[str]:
    if os.environ.get("LAYOUT_CHECK", "on") == "off":
        return []
    found: list[str] = []
    every = [m for top in scene.mobjects for m in top.get_family()]
    texts = [m for m in every if isinstance(m, Text) and _visible(m) and m.width > 0.01]
    # keep only outermost Text objects (glyph sub-objects of a Text are Text-free VMobjects anyway)
    cards = [m for m in every if isinstance(m, (RoundedRectangle, Rectangle)) and m.get_fill_opacity() > 0.5
             and m.width > 0.6 and m.height > 0.5 and m.width < 8.95]
    images = [m for m in every if isinstance(m, ImageMobject)]
    mark = getattr(scene, "mark", None)

    for t in texts:
        size = float(t.font_size)
        want = getattr(t, "declared_size", None)
        if want and size < want * 0.97:
            found.append("text_shrunk")
            if os.environ.get("LAYOUT_DEBUG"):
                print("[layout-debug] shrunk:", repr(getattr(t, "original_text", ""))[:40], round(size, 1), want)
        if size < MIN_TEXT_SIZE * 0.97:
            found.append("text_too_small")
        src = getattr(t, "original_text", "")
        lines = [l for l in src.split("\n") if l.strip()]
        if (len(lines) > 1 and len(src.split()) >= 4 and len(lines[-1].split()) == 1
                and not any(ch.isdigit() for ch in lines[-1])):
            found.append("orphan_word")

    for m in texts + images + cards:
        x0, y0, x1, y1 = _box(m)
        if x0 < GRID_LEFT - TOL or x1 > GRID_RIGHT + TOL or y1 > SAFE_TOP_Y + TOL or y0 < SAFE_BOTTOM_Y - TOL:
            found.append("off_grid")
            if os.environ.get("LAYOUT_DEBUG"):
                print("[layout-debug] off grid:", type(m).__name__, repr(getattr(m, "original_text", ""))[:30],
                      [round(v, 2) for v in (x0, y0, x1, y1)])

    for t in texts:
        tb = _box(t)
        cx, cy = (tb[0] + tb[2]) / 2, (tb[1] + tb[3]) / 2
        for c in cards:
            cb = _box(c)
            if cb[0] <= cx <= cb[2] and cb[1] <= cy <= cb[3] and not _inside(tb, cb):
                found.append("card_overflow")
                if os.environ.get("LAYOUT_DEBUG"):
                    print("[layout-debug] overflow:", repr(getattr(t, "original_text", ""))[:30],
                          [round(v, 2) for v in tb], [round(v, 2) for v in cb])
            elif (isinstance(c, RoundedRectangle) and cb[0] <= cx <= cb[2] and cb[1] <= cy <= cb[3]
                  and not _inside(tb, cb, tol=-CARD_PAD)):
                found.append("card_tight")
                if os.environ.get("LAYOUT_DEBUG"):
                    print("[layout-debug] tight:", repr(getattr(t, "original_text", ""))[:30])

    for i, a in enumerate(texts):
        for b in texts[i + 1:]:
            if _overlap(_box(a), _box(b), pad=0.02):
                found.append("text_overlap")

    if mark is not None:
        mb = _box(mark)
        near = (mb[0] - 0.45, mb[1] - 0.45, mb[2] + 0.45, mb[3] + 0.45)
        for t in texts:
            if t is not mark and _overlap(_box(t), near):
                found.append("label_crowded")

    brand = [t for t in texts if BRAND_NAME.lower() in getattr(t, "original_text", "").lower()]
    if len(brand) > 1:
        found.append("brand_twice")

    for im in images:
        src_w = im.pixel_array.shape[1]
        shown_px = im.width * 120
        if shown_px < src_w * MIN_IMAGE_SCALE:
            found.append("image_too_small")

    content = [m for m in texts + images + cards if m is not mark and m not in (mark.get_family() if mark else [])]
    if content:
        top = max(_box(m)[3] for m in content)
        bottom = min(_box(m)[1] for m in content)
        mid = (top + bottom) / 2
        if abs(mid - CONTENT_MID_Y) > 1.6:
            found.append("unbalanced")
        if top - bottom > (MAX_BLOCK_H if mark is not None else MAX_BLOCK_H + 1.4):
            found.append("too_full")
        if os.environ.get("LAYOUT_DEBUG"):
            print("[layout-debug] block height", round(top - bottom, 2))
    skip = getattr(scene, "layout_skip", set())
    return sorted(set(found) - set(skip))
