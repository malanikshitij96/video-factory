"""
brand/brand.py - the PayWise India look for Manim, plus reusable scene templates.

Every video's scenes.py starts with:
    from brand.brand import *

Templates take the scene, the content and the scene's target duration (seconds, from the
storyboard). Each plays its animations and then pads with a wait so the scene lasts exactly
as long as its voiceover. Nothing here needs LaTeX: all text is Pango Text.
"""
from __future__ import annotations

import sys
import textwrap
from pathlib import Path

_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from manim import *  # noqa: F401,F403
import manimpango

from brand.tokens import *  # noqa: F401,F403


# ----------------------------------------------------------------------------- fonts
def register_fonts() -> None:
    """Make the brand font available to Manim without installing it in Windows."""
    for ttf in sorted(FONT_DIR.glob("*.ttf")):
        manimpango.register_font(str(ttf))


register_fonts()


# ----------------------------------------------------------------------------- helpers
def wrap(s: str, width: int = 22) -> str:
    """Break a sentence into lines so it fits the 8-unit content width."""
    return textwrap.fill(s, width=width)


def txt(s: str, size: float = BODY_SIZE, color: str = TEXT, weight: str = BOLD, **kw) -> Text:
    """Brand text. Pass t2c={'one year': AMBER} to colour words. Weights: MEDIUM, BOLD, ULTRABOLD
    (each new weight costs about 5 s the first time it is drawn in a process, so SEMIBOLD maps to BOLD)."""
    if weight == SEMIBOLD:
        weight = BOLD
    return Text(s, font=FONT, font_size=size, color=color, weight=weight, **kw)


def panel(width: float, height: float, fill: str = SURFACE, stroke: str = BORDER) -> RoundedRectangle:
    """A card like the ones on the PayWise site."""
    return RoundedRectangle(
        corner_radius=0.25, width=width, height=height,
        fill_color=fill, fill_opacity=1.0, stroke_color=stroke, stroke_width=2,
    )


def fit(m, width: float = CONTENT_W):
    """Shrink a mobject if it is wider than the content area. Returns it for chaining."""
    if m.width > width:
        m.scale_to_fit_width(width)
    return m


def now(scene: Scene) -> float:
    """Seconds of video rendered so far in this scene."""
    t = getattr(scene, "time", None)
    if t is None:
        t = getattr(scene.renderer, "time", 0.0)
    return float(t)


def corner_mark() -> Text:
    """Small brand mark inside the top safe area (used on Shorts instead of an intro)."""
    m = txt(BRAND_NAME, size=SMALL_SIZE, color=MUTED, weight=BOLD)
    m.move_to([-FRAME_W / 2 + SIDE_MARGIN, SAFE_TOP_Y - 0.35, 0], aligned_edge=UL)
    return m


# ----------------------------------------------------------------------------- base scene
class BrandScene(Scene):
    """Base class for every scene. Adds the corner mark and knows how to pad to a duration."""

    show_corner_mark = True

    def setup(self):
        if self.show_corner_mark:
            self.add(corner_mark())

    def pad_to(self, seconds: float | None) -> None:
        """Wait until the scene is exactly `seconds` + SCENE_GAP_SEC long (voiceover plus a breath)."""
        if seconds is None:
            return
        remaining = seconds + SCENE_GAP_SEC - now(self)
        if remaining > 1 / 30:
            self.wait(remaining)
        elif remaining < -0.25:
            print(f"[brand] WARNING {type(self).__name__}: animations run {-remaining:.2f}s longer than the voiceover")


# ----------------------------------------------------------------------------- templates
def title_card(scene, title: str, subtitle: str | None = None, duration: float | None = None,
               accent: str = TEAL, t2c: dict | None = None):
    """One big statement, an accent underline, optional smaller line under it."""
    t = txt(wrap(title, 18), size=TITLE_SIZE, weight=ULTRABOLD, t2c=t2c or {}, line_spacing=0.9)
    fit(t).move_to([0, 1.2, 0])
    line = Line(LEFT * 1.2, RIGHT * 1.2, color=accent, stroke_width=8).next_to(t, DOWN, buff=0.5)
    scene.play(Write(t), run_time=min(1.4, 0.12 * len(title.split()) + 0.6))
    scene.play(Create(line), run_time=0.4)
    if subtitle:
        s = fit(txt(wrap(subtitle, 24), size=BODY_SIZE, color=MUTED, weight=MEDIUM, line_spacing=0.9)).next_to(line, DOWN, buff=0.5)
        scene.play(FadeIn(s, shift=UP * 0.2), run_time=0.5)
    scene.pad_to(duration)


def bullet_list(scene, heading: str | None, items: list[str], duration: float | None = None,
                marker_color: str = TEAL, t2c: dict | None = None):
    """Up to four short points that appear one after another."""
    rows = VGroup()
    for item in items:
        dot = Dot(radius=0.12, color=marker_color)
        label = txt(wrap(item, 24), size=BODY_SIZE, weight=SEMIBOLD, t2c=t2c or {}, line_spacing=0.9)
        row = VGroup(dot, label).arrange(RIGHT, buff=0.35, aligned_edge=UP)
        dot.shift(DOWN * 0.12)
        rows.add(row)
    rows.arrange(DOWN, buff=0.55, aligned_edge=LEFT)
    group = rows
    if heading:
        h = txt(wrap(heading, 20), size=TITLE_SIZE, weight=ULTRABOLD)
        group = VGroup(h, rows).arrange(DOWN, buff=0.8, aligned_edge=LEFT)
    fit(group).move_to([0, 1.0, 0])
    if heading:
        scene.play(FadeIn(h, shift=UP * 0.2), run_time=0.5)
    scene.play(LaggedStart(*[FadeIn(r, shift=RIGHT * 0.3) for r in rows], lag_ratio=0.35), run_time=0.6 + 0.4 * len(items))
    scene.pad_to(duration)


_GLYPHS: dict = {}


def _glyph(ch: str, size: float, color: str) -> Text:
    """One pre-drawn character. Drawing text is slow, so each character is drawn once and copied."""
    key = (ch, size, color)
    if key not in _GLYPHS:
        _GLYPHS[key] = txt(ch, size=size, color=color, weight=ULTRABOLD)
    return _GLYPHS[key]


def counter_text(s: str, size: float = NUMBER_SIZE, color: str = AMBER) -> VGroup:
    """A number such as '₹1,40,845' assembled from cached characters. Digits share one width so it does not jitter."""
    zero = _glyph("0", size, color)
    adv, base = zero.width * 1.08, zero.get_bottom()[1]
    parts, x = VGroup(), 0.0
    for ch in s:
        g = _glyph(ch, size, color).copy()
        w = adv if (ch.isdigit() or ch == "₹") else g.width + 0.12
        g.move_to([x + w / 2, 0, 0])
        if ch in ",.":
            g.align_to([0, base + 0.12 * zero.height, 0], UP)
        else:
            g.align_to([0, base, 0], DOWN)
        parts.add(g)
        x += w
    return parts.move_to(ORIGIN)


def big_number(scene, value: float, label: str | None = None, caption: str | None = None,
               duration: float | None = None, start: float = 0.0, color: str = AMBER,
               run_time: float = 1.5, fmt=inr):
    """A counter that runs from `start` to `value`, with a label above and a caption below."""
    tracker = ValueTracker(start)
    centre = np.array([0, 1.0, 0])
    final = counter_text(fmt(value), color=color)
    scale = min(1.0, CONTENT_W / final.width)
    final.scale(scale).move_to(centre)
    number = always_redraw(
        lambda: counter_text(fmt(int(round(tracker.get_value()))), color=color).scale(scale).move_to(centre)
    )
    if label:
        lab = fit(txt(wrap(label, 22), size=BODY_SIZE, color=MUTED, weight=MEDIUM, line_spacing=0.9))
        lab.next_to(final, UP, buff=0.6)
        scene.play(FadeIn(lab, shift=UP * 0.2), run_time=0.4)
    scene.add(number)
    scene.play(tracker.animate.set_value(value), run_time=run_time, rate_func=rate_functions.ease_out_cubic)
    if caption:
        cap = fit(txt(wrap(caption, 22), size=BODY_SIZE, weight=BOLD, line_spacing=0.9))
        cap.next_to(final, DOWN, buff=0.6)
        scene.play(FadeIn(cap, shift=UP * 0.2), run_time=0.4)
    scene.pad_to(duration)
    return number


def old_vs_new(scene, old: str, new: str, old_label: str = "Before", new_label: str = "Now",
               duration: float | None = None, hold: float = 1.0):
    """The old rule in coral turns into the new rule in teal."""
    ol = txt(old_label, size=SMALL_SIZE, color=CORAL, weight=BOLD)
    ot = txt(wrap(old, 18), size=TITLE_SIZE, color=CORAL, weight=ULTRABOLD, line_spacing=0.9)
    og = VGroup(ol, ot).arrange(DOWN, buff=0.4).move_to([0, 1.0, 0])
    nl = txt(new_label, size=SMALL_SIZE, color=TEAL, weight=BOLD)
    nt = txt(wrap(new, 18), size=TITLE_SIZE, color=TEAL, weight=ULTRABOLD, line_spacing=0.9)
    ng = VGroup(nl, nt).arrange(DOWN, buff=0.4).move_to([0, 1.0, 0])
    scene.play(FadeIn(og, shift=UP * 0.2), run_time=0.5)
    scene.wait(hold)
    scene.play(Transform(og, ng), run_time=0.8)
    scene.play(Indicate(og, color=TEAL, scale_factor=1.08), run_time=0.8)
    scene.pad_to(duration)


def formula_build(scene, steps: list[str], duration: float | None = None, highlight_last: bool = True,
                  t2c: dict | None = None):
    """Lines of a calculation appear one under another; the last one gets circled."""
    lines = VGroup(*[txt(s, size=BODY_SIZE, weight=SEMIBOLD, t2c=t2c or {}) for s in steps])
    fit(lines.arrange(DOWN, buff=0.6, aligned_edge=LEFT)).move_to([0, 1.0, 0])
    scene.play(LaggedStart(*[FadeIn(l, shift=UP * 0.2) for l in lines], lag_ratio=0.6), run_time=0.5 + 0.6 * len(steps))
    if highlight_last:
        scene.play(Circumscribe(lines[-1], color=AMBER, stroke_width=6, buff=0.2), run_time=1.0)
    scene.pad_to(duration)
    return lines


def two_column(scene, left_title: str, left_lines: list[str], right_title: str, right_lines: list[str],
               duration: float | None = None, left_color: str = CORAL, right_color: str = TEAL):
    """Two cards side by side, e.g. permanent vs fixed-term."""
    def card(title, lines, color):
        head = txt(title, size=BODY_SIZE, color=color, weight=ULTRABOLD)
        body = VGroup(*[txt(wrap(l, 14), size=SMALL_SIZE, weight=SEMIBOLD, line_spacing=0.9) for l in lines])
        body.arrange(DOWN, buff=0.35, aligned_edge=LEFT)
        inner = VGroup(head, body).arrange(DOWN, buff=0.5, aligned_edge=LEFT)
        box = panel(CONTENT_W / 2 - 0.15, inner.height + 1.0, stroke=color)
        if inner.width > box.width - 0.5:
            inner.scale_to_fit_width(box.width - 0.5)
        inner.move_to(box.get_corner(UL) + RIGHT * 0.3 + DOWN * 0.5, aligned_edge=UL)
        return VGroup(box, inner)

    l = card(left_title, left_lines, left_color)
    r = card(right_title, right_lines, right_color)
    h = max(l[0].height, r[0].height)
    for c in (l, r):
        c[0].stretch_to_fit_height(h)
    row = VGroup(l, r).arrange(RIGHT, buff=0.3).move_to([0, 1.0, 0])
    scene.play(FadeIn(l, shift=RIGHT * 0.3), run_time=0.5)
    scene.play(FadeIn(r, shift=LEFT * 0.3), run_time=0.5)
    scene.pad_to(duration)
    return row


def bar_chart(scene, labels: list[str], values: list[float], duration: float | None = None,
              colors: list[str] | None = None, fmt=inr, max_height: float = 3.4, title: str | None = None):
    """Simple bars that grow from a baseline. No axes, no LaTeX; the numbers sit on top."""
    colors = colors or [TEAL, AMBER, CORAL, INDIGO][: len(values)]
    top = max(values) or 1
    n = len(values)
    bar_w = min(2.0, (CONTENT_W - 0.4 * (n - 1)) / n)
    bars, nums, labs = VGroup(), VGroup(), VGroup()
    for lab, val, col in zip(labels, values, colors):
        b = RoundedRectangle(corner_radius=0.12, width=bar_w, height=max(0.05, max_height * val / top),
                             fill_color=col, fill_opacity=1.0, stroke_width=0)
        bars.add(b)
    bars.arrange(RIGHT, buff=0.4, aligned_edge=DOWN).move_to([0, -1.2, 0], aligned_edge=DOWN)
    base = Line(bars.get_left() + LEFT * 0.2, bars.get_right() + RIGHT * 0.2, color=BORDER, stroke_width=3)
    base.move_to(bars.get_bottom(), aligned_edge=UP)
    for b, lab, val, col in zip(bars, labels, values, colors):
        nums.add(txt(fmt(val), size=SMALL_SIZE, color=col, weight=ULTRABOLD).next_to(b, UP, buff=0.2))
        labs.add(txt(wrap(lab, 12), size=SMALL_SIZE, color=MUTED, weight=MEDIUM, line_spacing=0.9).next_to(b, DOWN, buff=0.3))
    if title:
        t = txt(wrap(title, 22), size=BODY_SIZE, weight=ULTRABOLD).move_to([0, 4.2, 0])
        scene.play(FadeIn(t, shift=UP * 0.2), run_time=0.4)
    scene.add(base, labs)
    scene.play(LaggedStart(*[GrowFromEdge(b, DOWN) for b in bars], lag_ratio=0.3), run_time=1.2)
    scene.play(FadeIn(nums, shift=UP * 0.15), run_time=0.4)
    scene.pad_to(duration)
    return VGroup(bars, nums, labs, base)


# ----------------------------------------------------------------------------- intro / outro
def outro(scene, duration: float | None = None):
    """Closing card: brand name, tagline, site address. Three seconds on Shorts."""
    name = txt(BRAND_NAME, size=TITLE_SIZE, weight=ULTRABOLD)
    tag = txt(wrap(TAGLINE, 30), size=SMALL_SIZE, color=MUTED, weight=MEDIUM, line_spacing=0.9)
    url = txt(BRAND_URL, size=BODY_SIZE, color=TEAL, weight=BOLD)
    free = txt("Free. No sign-up.", size=SMALL_SIZE, color=AMBER, weight=SEMIBOLD)
    g = fit(VGroup(name, tag, url, free).arrange(DOWN, buff=0.5)).move_to([0, 1.0, 0])
    scene.play(Write(name), run_time=0.8)
    scene.play(FadeIn(tag, shift=UP * 0.2), FadeIn(url, shift=UP * 0.2), FadeIn(free, shift=UP * 0.2), run_time=0.6)
    scene.pad_to(duration if duration is not None else 3.0)


def intro(scene, duration: float = 2.0):
    """Two-second sting for long-form videos only. Not used on Shorts."""
    name = txt(BRAND_NAME, size=TITLE_SIZE, weight=ULTRABOLD).move_to([0, 0.3, 0])
    line = Line(LEFT * 1.5, RIGHT * 1.5, color=TEAL, stroke_width=8).next_to(name, DOWN, buff=0.4)
    scene.play(Write(name), run_time=0.9)
    scene.play(Create(line), run_time=0.4)
    scene.pad_to(duration)
    scene.play(FadeOut(name), FadeOut(line), run_time=0.3)
