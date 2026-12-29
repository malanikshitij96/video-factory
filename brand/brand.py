"""
brand/brand.py - the PayWise India look for Manim, plus reusable scene templates.

Every video's scenes.py starts with:
    from brand.brand import *

Templates take the scene, the content and the scene's target duration (seconds, from the
storyboard). Each plays its animations and then pads with a wait so the scene lasts exactly
as long as its voiceover. Nothing here needs LaTeX: all text is Pango Text.
"""
from __future__ import annotations

import os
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
def _fill(s: str, width: int) -> str:
    """Line breaks only between words: a word is never split across two lines."""
    return textwrap.fill(s, width=width, break_long_words=False, break_on_hyphens=False)


def wrap(s: str, width: int = 22) -> str:
    """Break a sentence into lines so it fits the 8-unit content width, never leaving a single word alone on the
    last line: if it would, the width is narrowed a little until the last line has at least two words."""
    out = _fill(s, width)
    w = width
    while "\n" in out and len(out.split("\n")[-1].split()) < 2 and w > max(8, width * 0.6):
        w -= 1
        out = _fill(s, w)
    if len(out.split("\n")[-1].split()) < 2 and "\n" in out:
        out = _fill(s, width)   # no better break exists; keep the original
    return out


def txt(s: str, size: float = BODY_SIZE, color: str = TEXT, weight: str = BOLD, **kw) -> Text:
    """Brand text. Pass t2c={'one year': AMBER} to colour words. Weights: MEDIUM, BOLD, ULTRABOLD
    (each new weight costs about 5 s the first time it is drawn in a process, so SEMIBOLD maps to BOLD)."""
    if weight == SEMIBOLD:
        weight = BOLD
    t = Text(s, font=FONT, font_size=size, color=color, weight=weight, **kw)
    t.declared_size = size   # the layout check fails a screen where this text was later shrunk
    return t


def panel(width: float, height: float, fill: str = SURFACE, stroke: str = BORDER) -> RoundedRectangle:
    """A card like the ones on the PayWise site."""
    return RoundedRectangle(
        corner_radius=0.25, width=width, height=height,
        fill_color=fill, fill_opacity=1.0, stroke_color=stroke, stroke_width=2,
    )


def fit(m, width: float = CONTENT_W):
    """Text never shrinks to fit (22 Dec 2026): this now leaves the mobject as it is, and the layout check
    fails the screen if it is too wide. Templates wrap their text to the width instead."""
    return m


def now(scene: Scene) -> float:
    """Seconds of video rendered so far in this scene."""
    t = getattr(scene, "time", None)
    if t is None:
        t = getattr(scene.renderer, "time", 0.0)
    return float(t)


def drop_mark(scene) -> None:
    """For screens that already show the PayWise India name (cover, ending): the label appears once."""
    if getattr(scene, "mark", None) is not None:
        scene.remove(scene.mark)
        scene.mark = None


def body_left(group):
    """Put a left-aligned block on the one body-text left edge of the grid."""
    group.shift(RIGHT * (BODY_LEFT - group.get_left()[0]))
    return group


_TOP = [CONTENT_TOP_Y - LABEL_GAP]   # where content may start; lower on a screen with a block label (block_tag)


def content_top() -> float:
    return _TOP[0]


def centre_y(group):
    """Centre a block vertically in the content area, kept between its top and bottom edges."""
    top = content_top()   # clear of the PayWise India label (and a block label, if any)
    group.set_y(CONTENT_MID_Y if top >= CONTENT_TOP_Y - LABEL_GAP else (top + CONTENT_BOTTOM_Y) / 2)
    if group.get_top()[1] > top:
        group.shift(DOWN * (group.get_top()[1] - top))
    elif group.get_bottom()[1] < CONTENT_BOTTOM_Y:
        group.shift(UP * (CONTENT_BOTTOM_Y - group.get_bottom()[1]))
    return group


def corner_mark() -> Text:
    """Small brand mark inside the top safe area (used on Shorts instead of an intro)."""
    m = txt(BRAND_NAME, size=SMALL_SIZE, color=MUTED, weight=BOLD)
    m.move_to([-FRAME_W / 2 + SIDE_MARGIN, SAFE_TOP_Y - 0.35, 0], aligned_edge=UL)
    return m


def mark_hold(scene, what: str) -> None:
    """Note the moment a waterfall row or a lit route-map stop is fully on screen. It counts as shown until the
    next mark in the same scene, or the scene's end; hold_problems() fails the build if that is under MIN_HOLD_SEC."""
    if not hasattr(scene, "holds"):
        scene.holds = []
    scene.holds.append((what, now(scene)))


def hold_problems(scene) -> list[str]:
    marks = getattr(scene, "holds", [])
    end = now(scene)
    out = []
    for i, (what, t) in enumerate(marks):
        until = marks[i + 1][1] if i + 1 < len(marks) else end
        if until - t < MIN_HOLD_SEC - 0.05:
            out.append(f"{what} shown only {until - t:.1f}s (needs {MIN_HOLD_SEC:g}s to read)")
    return out


def still_problems(scene) -> list[str]:
    """A stretch with no new screen and no visible movement longer than MAX_STILL_SEC."""
    m = getattr(scene, "still_max", 0.0)
    if m > MAX_STILL_SEC + 0.05:
        return [f"sits still {m:.1f}s from {scene.still_max_at:.1f}s (most is {MAX_STILL_SEC:g}s)"]
    return []


# ----------------------------------------------------------------------------- base scene
class BrandScene(Scene):
    """Base class for every scene. Adds the corner mark and knows how to pad to a duration.

    instant_open (set on a video's first scene by pipeline/scenes_build.py): everything the scene puts on screen
    before any time has passed appears at full size on the very first frame, with no fade-in, so the hook is
    readable from frame one (owner's rule, 28 Dec 2026). Later reveals still animate.
    The scene also records how long the screen sits still (only waits, no animation); still_problems() reports
    any stretch over MAX_STILL_SEC."""

    show_corner_mark = True
    instant_open = False

    def setup(self):
        _TOP[0] = CONTENT_TOP_Y - LABEL_GAP   # each scene starts with the full content area
        self.tag = None
        self.mark = None
        self.still_run, self.still_from, self.still_max, self.still_max_at = 0.0, 0.0, 0.0, 0.0
        if self.show_corner_mark:
            self.mark = corner_mark()
            self.add(self.mark)

    def play(self, *args, **kwargs):
        from manim.animation.animation import prepare_animation
        anims = [prepare_animation(a) for a in args]
        waiting = bool(anims) and all(isinstance(a, Wait) for a in anims)
        if self.instant_open and not waiting and now(self) < 1e-6:
            for a in anims:   # straight to each animation's end state: on screen, full size, at frame one
                a._setup_scene(self)
                a.begin()
                a.finish()
                a.clean_up_from_scene(self)
            return
        t0 = now(self)
        super().play(*anims, **kwargs)
        if waiting:
            if self.still_run == 0:
                self.still_from = t0
            self.still_run += now(self) - t0
            if self.still_run > self.still_max:
                self.still_max, self.still_max_at = self.still_run, self.still_from
        else:
            self.still_run = 0.0

    def tear_down(self):
        """After the scene's last frame: check the layout and stop the build if anything is wrong.
        PREFLIGHT=1 (the check before the voice): print every problem, stillness included, and don't stop."""
        from brand.layout_check import LayoutError, check
        problems = sorted(set(check(self)) | set(getattr(self, "mid_problems", [])) | set(hold_problems(self)))
        if os.environ.get("PREFLIGHT") == "1":
            for p in problems + still_problems(self):
                print(f"[preflight] {type(self).__name__}: {p}", flush=True)
            return
        for p in still_problems(self):   # judged before the voice; after it, only noted
            print(f"[movement] {type(self).__name__}: {p}", flush=True)
        if problems and os.environ.get("LAYOUT_CHECK") == "report":
            print(f"[layout] {type(self).__name__}: {', '.join(problems)}", flush=True)
        elif problems:
            raise LayoutError(f"{type(self).__name__}: {', '.join(problems)}")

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
               accent: str = TEAL, t2c: dict | None = None, note: str | None = None, subtitle_t2c: dict | None = None,
               subtitle_cue: str | None = None, words: list | None = None):
    """One big statement, an accent underline, optional smaller line under it. subtitle_cue: the narration word on
    which the subtitle appears (it waits until the voice says it); without it the subtitle follows at once."""
    t = txt(wrap(title, 15), size=HEAD_SIZE, weight=ULTRABOLD, t2c=t2c or {}, line_spacing=0.9)
    line = Line(LEFT * 1.2, RIGHT * 1.2, color=accent, stroke_width=8).next_to(t, DOWN, buff=0.5)
    parts = [t, line]
    if subtitle:
        s = txt(wrap(subtitle, 22), size=BODY_SIZE, color=MUTED, weight=MEDIUM, line_spacing=0.9,
                t2c=subtitle_t2c or {}).next_to(line, DOWN, buff=0.5)
        parts.append(s)
    nt = None
    if note:
        nt = txt(wrap(note, 32), size=NOTE_SIZE, color=MUTED, weight=MEDIUM, line_spacing=0.9).next_to(parts[-1], DOWN, buff=0.6)
        parts.append(nt)
    centre_y(VGroup(*parts)).set_x(0)
    scene.play(Write(t), run_time=min(1.4, 0.12 * len(title.split()) + 0.6))
    scene.play(Create(line), run_time=0.4)
    if subtitle:
        t_ = (_cue_times([subtitle_cue], words) or [None])[0] if subtitle_cue else None
        if t_ is not None and t_ - now(scene) > 1 / 30:
            scene.wait(t_ - now(scene))
        scene.play(FadeIn(s, shift=UP * 0.2), run_time=0.5)
    if nt:
        scene.play(FadeIn(nt), run_time=0.3)
    scene.pad_to(duration)


def bullet_list(scene, heading: str | None, items: list, duration: float | None = None,
                marker_color: str = TEAL, t2c: dict | None = None, note: str | None = None,
                cues: list | None = None, words: list | None = None):
    """Up to four short points that appear one after another. An item may be [text, kind] (see _item_text).
    cues: one narration word per item; each item appears as the voice says it (otherwise all follow at once)."""
    rows = VGroup()
    for item in items:
        dot = Dot(radius=0.12, color=marker_color)
        # an item may be [text, kind]: 'warn' (amber, warning sign), 'ok' (green, tick) or 'key' (amber words)
        label = (_item_text(item, CONTENT_W - 0.6) if not isinstance(item, str) else
                 txt(wrap(item, 20), size=BODY_SIZE, weight=SEMIBOLD, t2c=t2c or {}, line_spacing=0.9))
        row = VGroup(dot, label).arrange(RIGHT, buff=0.35, aligned_edge=UP)
        dot.shift(DOWN * 0.12)
        rows.add(row)
    rows.arrange(DOWN, buff=0.55, aligned_edge=LEFT)
    h = txt(wrap(heading, 15), size=HEAD_SIZE, weight=ULTRABOLD, line_spacing=0.9) if heading else None
    group = VGroup(h, rows).arrange(DOWN, buff=0.8, aligned_edge=LEFT) if h else VGroup(rows)
    n = txt(wrap(note, 32), size=NOTE_SIZE, color=MUTED, line_spacing=0.9) if note else None
    if n:
        group.add(n)
        n.next_to(rows, DOWN, buff=0.6, aligned_edge=LEFT)
    body_left(centre_y(group))
    if h:
        scene.play(FadeIn(h, shift=UP * 0.2), run_time=0.5)
    times = _cue_times(cues, words) if cues else None
    if times:
        for r, t_ in zip(rows, times):
            if t_ is not None and t_ - now(scene) > 1 / 30:
                scene.wait(t_ - now(scene))
            scene.play(FadeIn(r, shift=RIGHT * 0.3), run_time=0.45)
    else:
        scene.play(LaggedStart(*[FadeIn(r, shift=RIGHT * 0.3) for r in rows], lag_ratio=0.35), run_time=0.6 + 0.4 * len(items))
    if n:
        scene.play(FadeIn(n), run_time=0.4)
    scene.pad_to(duration)


_GLYPHS: dict = {}


def _glyph(ch: str, size: float, color: str) -> Text:
    """One pre-drawn character. Drawing text is slow, so each character is drawn once and copied."""
    key = (ch, size, color)
    if key not in _GLYPHS:
        _GLYPHS[key] = txt(ch, size=size, color=color, weight=ULTRABOLD)
        _GLYPHS[key].declared_size = None   # counter digits are sized as a whole number, not one by one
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
    centre = np.array([0, CONTENT_MID_Y + 0.6, 0])
    final = counter_text(fmt(value), color=color)
    scale = min(1.0, CONTENT_W / final.width)
    final.scale(scale).move_to(centre)
    number = always_redraw(
        lambda: counter_text(fmt(int(round(tracker.get_value()))), color=color).scale(scale).move_to(centre)
    )
    if label:
        lab = txt(wrap(label, 22), size=BODY_SIZE, color=MUTED, weight=MEDIUM, line_spacing=0.9)
        lab.next_to(final, UP, buff=0.6)
        scene.play(FadeIn(lab, shift=UP * 0.2), run_time=0.4)
    scene.add(number)
    scene.play(tracker.animate.set_value(value), run_time=run_time, rate_func=rate_functions.ease_out_cubic)
    if caption:
        cap = txt(wrap(caption, 32), size=NOTE_SIZE, color=MUTED, weight=MEDIUM, line_spacing=0.9)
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
                  t2c: dict | None = None, note=None, title: str | None = None, cues: list | None = None,
                  words: list | None = None, first_note=None):
    """A calculation built line by line. first_note: with "---", a note under the first sum. title: a heading above it. note: a smaller line under the sum (a list
    gives one line each). cues: for each step (not counting "---"), a word of the narration; that step appears
    when the voice says that word (the words are matched in order). Without the voice's word timings (e.g. for
    stills before the voice is made) the steps appear one after another as usual."""
    times = _cue_times(cues, words) if cues else None
    h = _heading(scene, title)
    if "---" in steps:   # two sums on one spoken line: the first is shown, then the second takes its place
        k = steps.index("---")
        first = _formula_part(scene, steps[:k], highlight_last, t2c, first_note, h, times[:k] if times else None)
        from brand.layout_check import check
        scene.mid_problems = check(scene)   # the first sum is checked too, before it leaves the screen
        if times and times[k] is not None:
            if times[k] - 0.4 - now(scene) > 1 / 30:
                scene.wait(times[k] - 0.4 - now(scene))
        else:
            scene.wait(0.6)
        scene.play(FadeOut(first), run_time=0.4)
        _formula_part(scene, steps[k + 1:], highlight_last, t2c, note, h, times[k:] if times else None)
        scene.pad_to(duration)
        return
    _formula_part(scene, steps, highlight_last, t2c, note, h, times)
    scene.pad_to(duration)


def _wrap_to(s: str, room: float, size: float, weight, hyphens: bool = False) -> str:
    """Wrap text so each line fits in `room` units, measured with the real font (not a guess per character).
    hyphens=True may also break a line after a hyphen (for narrow table cells)."""
    if txt(s, size=size, weight=weight).width <= room:
        return s
    fits = None
    for width in range(len(s) - 1, 5, -1):
        w = textwrap.fill(s, width=width, break_long_words=False, break_on_hyphens=True) if hyphens else wrap(s, width)
        if all(txt(line, size=size, weight=weight).width <= room for line in w.split("\n")):
            last = w.split("\n")[-1]
            if not hyphens or len(s.split()) < 4 or " " in last:
                return w
            fits = fits or w   # a single word on the last line: try narrower first
    if fits:
        return fits
    return wrap(s, 6)


def _cue_times(cues: list, words: list | None) -> list | None:
    """Start time of each cue word in the narration's word timings, matched in order; None if not found."""
    if not words:
        return None
    norm = lambda w: "".join(ch for ch in str(w).lower() if ch.isalnum())
    out, j = [], 0
    for c in cues:
        if not c:
            out.append(None)
            continue
        target = norm(c)
        for k in range(j, len(words)):
            if norm(words[k].get("w", words[k].get("word", ""))) == target:
                out.append(float(words[k]["start"]))
                j = k + 1
                break
        else:
            raise ValueError(f"cue word {c!r} not found in the narration after word {j}")
    return out


def _formula_part(scene, steps: list[str], highlight_last: bool = True, t2c: dict | None = None,
                  note=None, heading=None, times: list | None = None):
    """Lines of a calculation appear one under another; the last one gets circled. A note (e.g. where a figure
    comes from) sits under the sum in the smaller note size."""
    if any("  " in s for s in steps):
        # "label  amount" steps: labels wrap on the left, amounts line up on the right edge of the grid
        lines = VGroup()
        amt_w = max(txt(s.partition("  ")[2].strip() or "0", size=BODY_SIZE, weight=ULTRABOLD).width for s in steps)
        room = GRID_RIGHT - 0.25 - BODY_LEFT - amt_w - 0.35
        for s in steps:
            lab, _, amt = s.partition("  ")
            l = txt(_wrap_to(lab.strip(), room, BODY_SIZE, SEMIBOLD), size=BODY_SIZE, weight=SEMIBOLD, t2c=t2c or {}, line_spacing=0.9)
            row = VGroup(l)
            if amt.strip():
                a = txt(amt.strip(), size=BODY_SIZE, weight=ULTRABOLD, t2c=t2c or {})
                a.move_to([GRID_RIGHT - 0.25 - a.width / 2, l.get_top()[1] - a.height / 2, 0])
                l.move_to([BODY_LEFT + l.width / 2, l.get_y(), 0])
                row.add(a)
            else:
                l.move_to([BODY_LEFT + l.width / 2, l.get_y(), 0])
            lines.add(row)
        lines.arrange(DOWN, buff=0.5, aligned_edge=LEFT)
        for row in lines:
            row[0].set_x(BODY_LEFT + row[0].width / 2)
            if len(row) > 1:
                row[1].set_x(GRID_RIGHT - 0.25 - row[1].width / 2)
    else:
        lines = VGroup(*[txt(s, size=BODY_SIZE, weight=SEMIBOLD, t2c=t2c or {}) for s in steps])
        lines.arrange(DOWN, buff=0.6, aligned_edge=LEFT)
    group = VGroup(lines)
    n = None
    if note:
        notes = note if isinstance(note, list) else [note]
        n = txt("\n".join(_wrap_to(x, CONTENT_W - 0.25, NOTE_SIZE, MEDIUM) for x in notes), size=NOTE_SIZE, color=MUTED, weight=MEDIUM, line_spacing=0.9)
        group.add(n)
        group.arrange(DOWN, buff=0.7, aligned_edge=LEFT)
    if heading is not None:
        _place(group, heading)
    else:
        centre_y(group)
    if not any("  " in s for s in steps):
        body_left(group)
    elif n is not None:
        n.set_x(BODY_LEFT + n.width / 2)
    if times and any(t is not None for t in times):
        for l, t in zip(lines, times):
            if t is not None and t - now(scene) > 1 / 30:
                scene.wait(t - now(scene))
            scene.play(FadeIn(l, shift=UP * 0.2), run_time=0.3)
    else:
        scene.play(LaggedStart(*[FadeIn(l, shift=UP * 0.2) for l in lines], lag_ratio=0.6), run_time=0.5 + 0.6 * len(steps))
    if highlight_last:
        box = SurroundingRectangle(lines[-1], color=AMBER, stroke_width=5, buff=0.15, corner_radius=0.15)
        group.add(box)
        scene.play(Create(box), run_time=0.6)
    if n:
        scene.play(FadeIn(n, shift=UP * 0.15), run_time=0.4)
    return group


def two_column(scene, left_title: str, left_lines: list[str], right_title: str, right_lines: list[str],
               duration: float | None = None, left_color: str = CORAL, right_color: str = TEAL, note: str | None = None,
               reveal: str | None = None, side: bool | None = None, title: str | None = None,
               cues: list | None = None, words: list | None = None, dim: list | None = None):
    """Two matched cards, e.g. wages vs outside wages. Both cards use the same heading size (one line), the same item
    size and the same height. Side by side when everything fits on half the width; otherwise one above the other at
    full width, so nothing wraps unevenly or shrinks. side=True keeps them side by side, each item wrapped to its card.
    reveal: "left" shows only the left card (the right one stays empty, in its place); "right" shows the left card
    at once and brings in the right one, so two screens can build one comparison. title: a heading above the cards.
    cues: [left cue, right cue], narration words on which each card appears. dim: ["right"] shows that card dimmed
    (the side the voice sets aside, e.g. "not your job")."""
    half_w = CONTENT_W / 2 - 0.15
    inner = lambda w: w - 0.6

    def fits(width):
        heads_ok = all(txt(t, size=BODY_SIZE, weight=ULTRABOLD).width <= inner(width) for t in (left_title, right_title))
        items_ok = all(txt(l, size=BODY_SIZE, weight=MEDIUM).width <= inner(width) for l in left_lines + right_lines)
        return heads_ok and items_ok

    side = fits(half_w) if side is None else side
    card_w = half_w if side else CONTENT_W

    def card(title, lines, color):
        head = txt(_wrap_to(title, inner(card_w), BODY_SIZE, ULTRABOLD), size=BODY_SIZE, color=color, weight=ULTRABOLD,
                   line_spacing=0.9)
        body = VGroup(*[txt(_wrap_to(l, inner(card_w), BODY_SIZE, MEDIUM), size=BODY_SIZE, weight=MEDIUM, line_spacing=0.9)
                        for l in lines])
        if len(body):
            body.arrange(DOWN, buff=0.3, aligned_edge=LEFT)
        return head, body

    lh, lb = card(left_title, left_lines, left_color)
    rh, rb = card(right_title, right_lines, right_color)
    head_h = max(lh.height, rh.height)
    body_h = max(lb.height if len(lb) else 0, rb.height if len(rb) else 0)
    box_h = 0.45 + head_h + (0.4 + body_h if body_h else 0) + 0.5
    cols = VGroup()
    for head, body, color in ((lh, lb, left_color), (rh, rb, right_color)):
        hh = head_h if side else head.height   # one above the other: each card fits its own words
        bh_ = body.height if len(body) else 0
        box = panel(card_w, box_h if side else 0.45 + hh + (0.4 + bh_ if bh_ else 0) + 0.5, stroke=color)
        head.move_to(box.get_corner(UL) + RIGHT * 0.3 + DOWN * 0.45, aligned_edge=UL)
        if len(body):
            body.move_to(box.get_corner(UL) + RIGHT * 0.3 + DOWN * (0.85 + hh), aligned_edge=UL)
        cols.add(VGroup(box, head, body))
    if side:
        cols.arrange(RIGHT, buff=0.3, aligned_edge=UP)
    else:
        cols.arrange(DOWN, buff=0.4)
    cols.set_x(0)
    group = VGroup(cols)
    n = None
    if note:
        n = txt(wrap(note, 32), size=NOTE_SIZE, color=MUTED, weight=MEDIUM, line_spacing=0.9)
        n.next_to(cols, DOWN, buff=0.5).align_to(cols, LEFT)
        group.add(n)
    if title:
        h = _heading(scene, title)
        _place(group, h)
    else:
        centre_y(group)
    for k, nm in enumerate(("left", "right")):
        if dim and nm in dim:
            cols[k].set_opacity(0.45)
            cols[k][0].set_fill(SURFACE, opacity=1)
    times = _cue_times(cues, words) if cues else [None, None]

    def wait_cue(k):
        t_ = times[k]
        if t_ is not None and t_ - now(scene) > 1 / 30:
            scene.wait(t_ - now(scene))
    if reveal == "left":   # the right card waits as an empty outline, so the screen stays balanced
        scene.add(cols[1][0].copy().set_fill(BG, opacity=1).set_stroke(opacity=0.35))
    if reveal == "right":
        scene.add(cols[0])
    else:
        wait_cue(0)
        scene.play(FadeIn(cols[0], shift=RIGHT * 0.3 if side else DOWN * 0.2), run_time=0.5)
    if reveal != "left":
        wait_cue(1)
        scene.play(FadeIn(cols[1], shift=LEFT * 0.3 if side else UP * 0.2), run_time=0.5)
    if n:
        scene.play(FadeIn(n), run_time=0.3)
    scene.pad_to(duration)
    return cols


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


# ----------------------------------------------------------------------------- more templates (Dec 2026)
def _heading(scene, title: str | None):
    """A bold heading at the top of the content area, faded in. Returns it (or None)."""
    if not title:
        return None
    h = fit(txt(wrap(title, 24), size=BODY_SIZE, weight=ULTRABOLD, line_spacing=0.9))
    h.move_to(ORIGIN).align_to([0, content_top(), 0], UP)
    scene.play(FadeIn(h, shift=UP * 0.2), run_time=0.4)
    return h


def _place(group, heading=None, gap: float = 0.6):
    """Put content under the heading (or the top of the content area) and above the subtitles,
    shrinking it if it is too tall, and centring it in the space left when it is short."""
    top = (heading.get_bottom()[1] - gap) if heading is not None else content_top()
    bottom = CONTENT_BOTTOM_Y + 0.3
    room = top - bottom
    # Nothing is shrunk to fit any more (22 Dec 2026): a block too big for the space fails the layout check.
    spare = max(0.0, room - group.height)
    group.shift(UP * (top - min(1.2, spare / 2) - group.get_top()[1]))
    group.set_x(0)
    return group


def equation(scene, terms: list, ops: list, result: str, values: list | None = None, result_value: str | None = None,
             duration: float | None = None, title: str | None = None, per_row: int = 2):
    """A real equation, written left to right: tiles joined by big amber operators, then '= result' in an amber tile.
    terms=['Monthly wages', 'Working days', 'Days a year', 'Years of service'], ops=['÷', '×', '×'].
    values (optional) put a worked number big inside each tile, with the term as a small label above it.
    Tiles wrap per_row to a line, so the text stays large on a vertical screen."""
    h = _heading(scene, title)
    op_w = 0.95
    tile_w = (CONTENT_W - op_w * per_row) / per_row
    tile_h = 2.3 if values else 1.9

    def tile(label, value, fill=SURFACE_2, stroke=TEAL, vcol=TEXT, lcol=MUTED):
        box = RoundedRectangle(corner_radius=0.25, width=tile_w, height=tile_h, fill_color=fill, fill_opacity=1,
                               stroke_color=stroke, stroke_width=5)
        if value is None:
            t = txt(wrap(label, 12), size=BODY_SIZE + 6, color=vcol, weight=ULTRABOLD, line_spacing=0.85)
            if t.width > tile_w - 0.4:
                t.scale_to_fit_width(tile_w - 0.4)
            return VGroup(box, t.move_to(box))
        l = txt(label, size=SMALL_SIZE + 2, color=lcol, weight=BOLD)
        v = txt(value, size=TITLE_SIZE + 10, color=vcol, weight=ULTRABOLD)
        for m in (l, v):
            if m.width > tile_w - 0.4:
                m.scale_to_fit_width(tile_w - 0.4)
        inner = VGroup(l, v).arrange(DOWN, buff=0.2).move_to(box)
        return VGroup(box, inner)

    def op(sym, col=AMBER):
        return txt(sym, size=TITLE_SIZE + 30, color=col, weight=ULTRABOLD)

    tiles = [tile(t, values[i] if values else None) for i, t in enumerate(terms)]
    opms = [op(o) for o in ops]
    lines, line, count = [], VGroup(), 0
    for i, tl in enumerate(tiles):
        if count == per_row:
            lines.append(line)
            line, count = VGroup(), 0
        if i > 0:
            line.add(opms[i - 1])
        line.add(tl)
        count += 1
    lines.append(line)
    for ln in lines:
        ln.arrange(RIGHT, buff=0.18)
    rows = VGroup(*lines).arrange(DOWN, buff=0.5, aligned_edge=RIGHT)
    eq = op("=")
    rt = tile(result, result_value, fill=AMBER, stroke=AMBER, vcol=BG, lcol=BG)
    rt[0].stretch_to_fit_width(tile_w * 2 - 0.4 + op_w)
    rt[1].move_to(rt[0])
    if result_value is None:
        rt[1].scale(1.15)
    res = VGroup(eq, rt).arrange(RIGHT, buff=0.18)
    whole = VGroup(rows, res).arrange(DOWN, buff=0.6, aligned_edge=RIGHT)
    _place(whole, h, gap=0.45)
    for i, tl in enumerate(tiles):
        scene.play(FadeIn(tl, shift=UP * 0.2), *([FadeIn(opms[i - 1], scale=0.6)] if i else []), run_time=0.45)
    scene.play(FadeIn(eq, scale=0.6), run_time=0.3)
    scene.play(GrowFromCenter(rt), run_time=0.6)
    scene.play(Indicate(rt, color=AMBER, scale_factor=1.05), run_time=0.6)
    scene.pad_to(duration)


def waterfall(scene, start: tuple, steps: list, end: tuple, title: str | None = None, base: float = 0,
              duration: float | None = None, fmt=inr, short=None):
    """A true waterfall chart: a tall starting column, floating red steps down (each starting where the last ended,
    joined by thin connectors), and a green end column. base > 0 starts the axis above zero, shown with a break mark,
    so small steps stay visible. short(value) formats the amounts on the bars (defaults to fmt)."""
    h = _heading(scene, title)
    short = short or fmt
    cols = [(start[0], base, start[1], AMBER, "")]
    level = start[1]
    for lab, amt in steps:
        cols.append((lab, level - amt, level, CORAL, "\u2212"))
        level -= amt
    cols.append((end[0], base, end[1], GREEN, ""))
    n = len(cols)
    gap = 0.16
    cw = (CONTENT_W - gap * (n - 1)) / n
    H = 5.6
    Y = lambda v: H * (v - base) / ((start[1] - base) or 1)
    bars, amts, names, links = VGroup(), VGroup(), VGroup(), VGroup()
    for i, (lab, lo, hi, col, sign) in enumerate(cols):
        x = -CONTENT_W / 2 + cw / 2 + i * (cw + gap)
        hgt = max(0.08, Y(hi) - Y(lo))
        b = Rectangle(width=cw, height=hgt, fill_color=col, fill_opacity=1, stroke_width=0).move_to([x, Y(lo) + hgt / 2, 0])
        bars.add(b)
        a = txt(sign + short(hi if col != CORAL else hi - lo), size=BODY_SIZE - 6, color=col, weight=ULTRABOLD)
        if a.width > cw + gap * 0.6:
            a.scale_to_fit_width(cw + gap * 0.6)
        a.next_to(b, DOWN if col == CORAL else UP, buff=0.12)
        amts.add(a)
        nm = txt(wrap(lab, 9), size=SMALL_SIZE + 2, color=TEXT if col != CORAL else MUTED, weight=BOLD, line_spacing=0.85)
        if nm.width > cw - 0.04:
            nm.scale_to_fit_width(cw - 0.04)
        nm.move_to([x, -0.55, 0], aligned_edge=UP)
        names.add(nm)
    for i in range(n - 1):
        y = Y(cols[i][1] if cols[i][3] == CORAL else cols[i][2])
        if i == n - 2:
            y = Y(cols[i][1])
        links.add(DashedLine(bars[i].get_right() * [1, 0, 0] + [0, y, 0], bars[i + 1].get_left() * [1, 0, 0] + [0, y, 0],
                             color=MUTED, stroke_width=3, dash_length=0.08))
    axis = Line([-CONTENT_W / 2 - 0.1, 0, 0], [CONTENT_W / 2 + 0.1, 0, 0], color=BORDER, stroke_width=4)
    extra = VGroup()
    if base > 0:
        zig = VMobject(color=MUTED, stroke_width=4).set_points_as_corners(
            [[-CONTENT_W / 2 - 0.1, -0.12, 0], [-CONTENT_W / 2 + 0.05, 0.08, 0], [-CONTENT_W / 2 + 0.2, -0.12, 0], [-CONTENT_W / 2 + 0.35, 0.08, 0]])
        note = txt("Scale starts at " + fmt(base), size=SMALL_SIZE - 4, color=MUTED, weight=MEDIUM).next_to(names, DOWN, buff=0.3)
        extra.add(zig, note)
    whole = VGroup(bars, amts, names, links, axis, extra)
    _place(whole, h, gap=0.45)
    scene.add(axis, extra)
    scene.play(GrowFromEdge(bars[0], DOWN), FadeIn(names[0]), run_time=0.6)
    scene.play(FadeIn(amts[0], shift=UP * 0.1), run_time=0.3)
    for i in range(1, n):
        scene.play(Create(links[i - 1]), run_time=0.2)
        scene.play(GrowFromEdge(bars[i], UP if cols[i][3] == CORAL else DOWN), FadeIn(names[i]), run_time=0.45)
        scene.play(FadeIn(amts[i], shift=UP * 0.1), run_time=0.2)
    scene.play(Indicate(VGroup(bars[-1], amts[-1]), color=GREEN, scale_factor=1.05), run_time=0.6)
    scene.pad_to(duration)


def _note_text(note) -> str:
    """A note as text: a string is wrapped; a list gives one wrapped line (or more) per item."""
    return "\n".join(_wrap_to(x, CONTENT_W - 0.25, NOTE_SIZE, MEDIUM) for x in (note if isinstance(note, list) else [note]))


def _schedule(cue_t: list, start: float, voice_end: float, step: float) -> list:
    """When each item appears: at its cue word where it has one, spread evenly between known times where it has
    none, and never sooner than `step` after the item before (so each stays on screen long enough to read)."""
    n = len(cue_t)
    cue_t = list(cue_t)
    if n and cue_t[0] is None:
        cue_t[0] = start   # the first item comes at once
    known = [(-1, start)] + [(i, t) for i, t in enumerate(cue_t) if t is not None] + [(n, max(voice_end, start))]
    out = list(cue_t)
    for (i0, t0), (i1, t1) in zip(known, known[1:]):
        gap = i1 - i0
        for k in range(i0 + 1, i1):
            out[k] = t0 + (t1 - t0) * (k - i0) / gap
    out[0] = max(out[0], start)
    for k in range(1, n):
        out[k] = max(out[k], out[k - 1] + step)
    return out


def waterfall_rows(scene, start: tuple, steps: list, end: tuple, upto: int | None = None, shown: int = 0,
                   base: float = 0, tag=None, duration: float | None = None, fmt=inr, tag_t2c: dict | None = None,
                   row_gap: float = 0.2, cues: list | None = None, words: list | None = None):
    """A waterfall laid out in rows for a phone screen: a starting bar, then red steps down, then the end bar.
    Every row starts at the same left edge: a step's red part sits on a faint bar showing what is left after it.
    Each row is named above its bar, with the amount beside it. Rows 1..shown are already on screen (from the
    screen before); rows up to `upto` appear now, so one waterfall can build across several spoken lines. The layout
    is worked out from all rows, so nothing moves between those screens. base > 0 starts the scale above zero so
    small steps stay visible.
    Pacing (23 Dec 2026): rows appear one at a time, each as the voice says its cue word (cues: one word or None per
    row that appears now, then one for the tag), spread evenly where a row has no cue; the newest row stays lit
    until the next one comes, and every row holds at least MIN_HOLD_SEC, so the screen may run past the voice.
    `tag` is the screen's result line, shown as the last item in body size (no small notes under the bars)."""
    rows_data = [(start[0], base, start[1], AMBER, "")]
    level = start[1]
    for lab, amt in steps:
        rows_data.append((lab, level - amt, level, CORAL, "\u2212"))
        level -= amt
    rows_data.append((end[0], base, end[1], GREEN, ""))
    n = len(rows_data)
    upto = n if upto is None else upto
    left, bar_w, bar_h = GRID_LEFT + 0.25, 3.9, 0.42
    name_size, amt_size = BODY_SIZE - 10, BODY_SIZE   # names 34 px (were 30), amounts 44 px, bars as wide as the screen allows
    X = lambda v: left + bar_w * (v - base) / ((start[1] - base) or 1)
    rows, y = VGroup(), 0.0
    for i, (lab, lo, hi, col, sign) in enumerate(rows_data):
        name = txt(_wrap_to(lab, CONTENT_W - 0.4, name_size, BOLD), size=name_size, color=TEXT, weight=BOLD, line_spacing=0.9)
        x0 = X(lo)
        w = max(0.18, X(hi) - x0)
        if col == CORAL and X(hi) - x0 < 0.18:
            x0 = X(hi) - w   # a very small step is drawn just wide enough to see, ending at the right level
        bar = Rectangle(width=w, height=bar_h, fill_color=col, fill_opacity=1, stroke_width=0)
        ghost = Rectangle(width=max(0.001, x0 - left), height=bar_h, fill_color=SURFACE_2, fill_opacity=1 if col == CORAL else 0, stroke_opacity=0,
                          stroke_width=0)
        amt = txt(sign + fmt(hi - lo if col == CORAL else hi), size=amt_size, color=col, weight=ULTRABOLD)
        name.move_to([left + name.width / 2, y - name.height / 2, 0])
        y = name.get_bottom()[1] - 0.08
        row_h = max(bar_h, amt.height)
        bar.move_to([x0 + w / 2, y - row_h / 2, 0])
        ghost.move_to([left + ghost.width / 2, bar.get_y(), 0])
        amt.next_to(bar, RIGHT, buff=0.25)
        y = y - row_h - row_gap
        rows.add(VGroup(name, bar, amt, ghost))

    def axis_for(k):
        """A plain line down the left edge of the first k rows (no label: no small notes under the bars)."""
        if base <= 0:
            return VGroup()
        vis = VGroup(*rows[:k])
        return VGroup(Line([left - 0.08, vis.get_top()[1] + 0.1, 0], [left - 0.08, vis.get_bottom()[1] - 0.1, 0],
                           color=BORDER, stroke_width=4))

    t = None
    if tag:
        tag_s = " ".join(tag) if isinstance(tag, list) else tag
        t = txt(_wrap_to(tag_s, CONTENT_W - 0.4, name_size, BOLD), size=name_size, color=TEXT, weight=BOLD,
                line_spacing=0.9, t2c=tag_t2c or {})

    def offset(k):
        """How far to move the rows so that the first k rows (and the result line) sit centred on the screen."""
        block = VGroup(*rows[:k], axis_for(k))
        if t is not None:
            block.add(t.copy().next_to(block, DOWN, buff=0.35))
        target = block.copy()
        centre_y(target)
        return target.get_center()[1] - block.get_center()[1]

    def frame(mob, col):
        return SurroundingRectangle(mob, color=col, buff=0.14, corner_radius=0.12, stroke_width=5)

    before, after = (offset(shown) if shown else None), offset(upto)
    if shown:
        rows.shift(UP * before)
        old_axis = axis_for(shown)
        scene.add(*rows[:shown], old_axis)
        rows.shift(UP * (after - before))
        new_axis = axis_for(upto)
        rows.shift(UP * (before - after))
        scene.play(*[r.animate.shift(UP * (after - before)) for r in rows[:shown]], ReplacementTransform(old_axis, new_axis),
                   run_time=0.5)
        rows[shown:].shift(UP * (after - before))
    else:
        rows.shift(UP * after)
        new_axis = axis_for(upto)
        scene.add(new_axis)
    if t is not None:
        t.next_to(VGroup(*rows[:upto], new_axis), DOWN, buff=0.35).set_x(left + t.width / 2)

    items = list(range(shown, upto)) + (["tag"] if t is not None else [])
    cue_list = list(cues or [])
    cue_list = (cue_list + [None] * len(items))[: len(items)]
    try:
        cue_t = _cue_times(cue_list, words) if words and any(cue_list) else [None] * len(items)
    except ValueError:
        cue_t = [None] * len(items)
    appear = 0.35
    when = _schedule(cue_t, now(scene), float(duration or 0) - 0.3, MIN_HOLD_SEC + appear)
    lit = None
    for k, it in enumerate(items):
        if when[k] - now(scene) > 1 / 30:
            scene.wait(when[k] - now(scene))
        if it == "tag":
            mob, col, anims = t, AMBER, [FadeIn(t, shift=UP * 0.1)]
        else:
            r, col = rows[it], rows_data[it][3]
            mob = VGroup(r[0], r[1], r[2])
            anims = [FadeIn(VGroup(r[0], r[3])), GrowFromEdge(r[1], LEFT if col != CORAL else RIGHT), FadeIn(r[2], shift=LEFT * 0.1)]
        box = frame(mob, col)
        anims.append(Create(box) if lit is None else ReplacementTransform(lit, box))
        scene.play(*anims, run_time=appear)
        lit = box
        mark_hold(scene, "waterfall row" if it != "tag" else "waterfall result line")
    # the last item also holds long enough to read, even if the voice has already finished
    scene.pad_to(max(float(duration or 0), now(scene) + MIN_HOLD_SEC - SCENE_GAP_SEC))


def fan_out(scene, top: str, children: list, title: str | None = None, color: str = TEAL,
            child_color: str = AMBER, duration: float | None = None, top_from: str | None = None,
            cues: list | None = None, words: list | None = None):
    """One thing feeding several others: a card on top with arrows down to a card for each child,
    e.g. wages -> Provident Fund, gratuity. top_from: a larger title shown first that turns into the top card
    (e.g. "Competency-based pay" -> "Competency"). cues: with top_from, the word on which it turns, then one word
    per child; without it, one word per child. Each child (with its arrow) appears as the voice says its word."""
    if top_from or cues:
        return _fan_out_cued(scene, top, children, top_from, color, child_color, duration, cues, words)
    def card(s, col):
        t = txt(wrap(s, 10), size=BODY_SIZE, color=col, weight=ULTRABOLD, line_spacing=0.9)
        return t
    k = len(children)
    w = (CONTENT_W - 0.3 * (k - 1)) / k
    kids_t = [card(c, child_color) for c in children]
    h_k = max(t.height for t in kids_t) + 0.8
    kids = VGroup(*[VGroup(panel(w, h_k, stroke=child_color), t) for t in kids_t]).arrange(RIGHT, buff=0.3)
    for g in kids:
        g[1].move_to(g[0])
    tt = card(top, color)
    topc = VGroup(panel(min(CONTENT_W, tt.width + 1.0), tt.height + 0.8, stroke=color), tt)
    topc[1].move_to(topc[0])
    topc.next_to(kids, UP, buff=1.6).set_x(0)
    arrows = VGroup(*[Arrow(topc[0].get_bottom(), g[0].get_top(), buff=0.12, color=MUTED, stroke_width=5,
                            max_tip_length_to_length_ratio=0.12) for g in kids])
    group = VGroup(topc, arrows, kids)
    h = None
    if title:
        h = txt(wrap(title, 22), size=BODY_SIZE, weight=ULTRABOLD, line_spacing=0.9)
        h.next_to(topc, UP, buff=0.8).set_x(0)
        group.add(h)
    group.set_x(0)
    centre_y(group)
    if h:
        scene.play(FadeIn(h), run_time=0.4)
    scene.play(FadeIn(topc, shift=DOWN * 0.2), run_time=0.5)
    scene.play(LaggedStart(*[GrowArrow(a) for a in arrows], lag_ratio=0.3), run_time=0.6)
    scene.play(LaggedStart(*[FadeIn(g, shift=UP * 0.2) for g in kids], lag_ratio=0.3), run_time=0.6)
    scene.pad_to(duration)


def _fan_out_cued(scene, top, children, top_from, color, child_color, duration, cues, words):
    """The cued fan-out: the top card, then one card per child stacked under it, each joined to a trunk line on
    the left by its own arrow, so every child gets the full width and the body text size."""
    tt = txt(_wrap_to(top, CONTENT_W - 1.0, HEAD_SIZE, ULTRABOLD), size=HEAD_SIZE, color=color, weight=ULTRABOLD,
             line_spacing=0.9)
    topc = VGroup(panel(CONTENT_W, tt.height + 0.8, stroke=color), tt)
    topc[1].move_to(topc[0])
    indent = 1.1
    kid_w = CONTENT_W - indent
    kids = VGroup()
    for c in children:
        t = txt(_wrap_to(c, kid_w - 0.6, BODY_SIZE, ULTRABOLD), size=BODY_SIZE, color=child_color, weight=ULTRABOLD,
                line_spacing=0.9)
        box = panel(kid_w, t.height + 0.7, stroke=child_color)
        t.move_to(box).align_to(box, LEFT).shift(RIGHT * 0.3)
        kids.add(VGroup(box, t))
    kids.arrange(DOWN, buff=0.35)
    group = VGroup(topc, kids).arrange(DOWN, buff=0.6)
    topc.set_x(0)
    kids.set_x(GRID_RIGHT - kid_w / 2)
    x = GRID_LEFT + 0.45
    trunk = Line([x, topc.get_bottom()[1], 0], [x, kids[-1].get_y(), 0], color=MUTED, stroke_width=5)
    arrows = VGroup(*[Arrow([x, g.get_y(), 0], [g.get_left()[0], g.get_y(), 0], buff=0.05, color=MUTED, stroke_width=5,
                            max_tip_length_to_length_ratio=0.35) for g in kids])
    whole = VGroup(topc, kids, trunk, arrows)
    centre_y(whole)
    times = _cue_times(cues, words) if cues else None
    times = list(times or [None] * ((1 if top_from else 0) + len(kids)))

    def wait_to(t_):
        if t_ is not None and t_ - now(scene) > 1 / 30:
            scene.wait(t_ - now(scene))
    if top_from:
        big = txt(_wrap_to(top_from, CONTENT_W, HEAD_SIZE, ULTRABOLD, hyphens=True), size=HEAD_SIZE, color=color, weight=ULTRABOLD,
                  line_spacing=0.9).move_to(topc)
        card = topc[0]
        card.save_state()
        card.set_fill(opacity=0).set_stroke(opacity=0)
        scene.add(card)   # the card sits behind the words from the start, so it never covers them
        scene.play(FadeIn(big, shift=UP * 0.2), run_time=0.5)
        wait_to(times.pop(0))
        scene.play(ReplacementTransform(big, tt), Restore(card), run_time=0.6)
    else:
        scene.play(FadeIn(topc, shift=DOWN * 0.2), run_time=0.5)
    for i, g in enumerate(kids):
        wait_to(times[i])
        grow = [Create(Line(trunk.get_start(), [x, g.get_y(), 0], color=MUTED, stroke_width=5))] if i == 0 else \
               [Create(Line([x, kids[i - 1].get_y(), 0], [x, g.get_y(), 0], color=MUTED, stroke_width=5))]
        scene.play(*grow, GrowArrow(arrows[i]), FadeIn(g, shift=RIGHT * 0.2), run_time=0.45)
    scene.pad_to(duration)


def row_steps(scene, items: list, title: str | None = None, cues: list | None = None, under: str | None = None,
              under_cue: str | None = None, mark: str | None = None, mark_on: list | None = None,
              mark_cue: str | None = None, words: list | None = None, duration: float | None = None,
              color: str = TEAL):
    """Up to three short steps side by side, joined by arrows, left to right (e.g. Machine 1 -> 2 -> 3), each as
    the voice says its cue word. A step ending in a number ("Machine 1") shows the name at the note size over the
    number at the headline size. under: a line under all the boxes, joined to them by a bracket (e.g. "Same job"),
    shown on under_cue. mark: an amber label under some of the boxes (mark_on: box numbers from 1, e.g. [2, 3]),
    shown on mark_cue (e.g. "Pay rises")."""
    h = _heading(scene, title)
    k = len(items)
    gap = 0.55
    w = (CONTENT_W - gap * (k - 1)) / k
    def label(s):
        # "Machine 1": the name small on top, the number large under it, so three boxes fit side by side
        head, _, last = s.rpartition(" ")
        if head and last.isdigit():
            return VGroup(txt(head, size=NOTE_SIZE, color=MUTED, weight=BOLD),
                          txt(last, size=HEAD_SIZE, color=color, weight=ULTRABOLD)).arrange(DOWN, buff=0.15)
        return txt(_wrap_to(s, w - 0.3, BODY_SIZE, BOLD), size=BODY_SIZE, weight=BOLD, line_spacing=0.85)
    ts = [label(s) for s in items]
    bh = max(t.height for t in ts) + 0.7
    boxes = VGroup(*[VGroup(panel(w, bh, stroke=color), t) for t in ts]).arrange(RIGHT, buff=gap)
    for b in boxes:
        b[1].move_to(b[0])
    arrows = VGroup(*[Arrow(boxes[i].get_right(), boxes[i + 1].get_left(), buff=0.04, color=AMBER, stroke_width=6,
                            max_tip_length_to_length_ratio=0.5) for i in range(k - 1)])
    parts = [boxes, arrows]
    marks = VGroup()
    if mark:
        for i in mark_on or []:
            m = txt(_wrap_to(mark, w, NOTE_SIZE, BOLD), size=NOTE_SIZE, color=AMBER, weight=BOLD, line_spacing=0.85)
            up = Arrow(DOWN * 0.35, UP * 0.35, buff=0, color=AMBER, stroke_width=6, max_tip_length_to_length_ratio=0.4)
            g = VGroup(up, m).arrange(DOWN, buff=0.12)
            g.next_to(boxes[i - 1], DOWN, buff=0.25)
            marks.add(g)
        parts.append(marks)
    ug = None
    if under:
        below = marks if len(marks) else boxes
        left, right = boxes.get_left()[0] + 0.1, boxes.get_right()[0] - 0.1
        y = below.get_bottom()[1] - 0.45
        br = VGroup(Line([left, y + 0.25, 0], [left, y, 0]), Line([left, y, 0], [right, y, 0]),
                    Line([right, y, 0], [right, y + 0.25, 0])).set_stroke(TEXT, width=5)
        ut = txt(under, size=BODY_SIZE, weight=ULTRABOLD).next_to(br, DOWN, buff=0.3)
        ug = VGroup(br, ut)
        parts.append(ug)
    _place(VGroup(*parts), h)
    times = _cue_times(cues, words) if cues else [None] * k

    def wait_to(word):
        t_ = (_cue_times([word], words) or [None])[0] if word else None
        if t_ is not None and t_ - now(scene) > 1 / 30:
            scene.wait(t_ - now(scene))
    for i, b in enumerate(boxes):
        t_ = times[i] if times else None
        if t_ is not None and t_ - now(scene) > 1 / 30:
            scene.wait(t_ - now(scene))
        scene.play(*([GrowArrow(arrows[i - 1])] if i else []), FadeIn(b, shift=RIGHT * 0.2), run_time=0.45)
    if ug is not None:
        wait_to(under_cue)
        scene.play(FadeIn(ug, shift=UP * 0.15), run_time=0.45)
    if len(marks):
        wait_to(mark_cue)
        scene.play(*[FadeIn(m, shift=UP * 0.15) for m in marks], run_time=0.45)
        scene.play(*[Indicate(m[1], color=AMBER, scale_factor=1.12) for m in marks], run_time=0.6)
    scene.pad_to(duration)


def breakup(scene, total_label: str, parts: list, title: str | None = None, duration: float | None = None, fmt=inr,
            highlight: list | None = None):
    """One total split into parts, as a ring with a legend: parts=[(label, value, colour)]."""
    h = txt(wrap(title, 22), size=BODY_SIZE, weight=ULTRABOLD, line_spacing=0.9) if title else None
    total = sum(p[1] for p in parts) or 1
    centre = np.array([0, 1.9, 0])
    ring, angle = VGroup(), PI / 2
    for lab, val, col in parts:
        a = TAU * val / total
        ring.add(AnnularSector(inner_radius=1.5, outer_radius=2.05, angle=-a, start_angle=angle,
                               fill_color=col, fill_opacity=1, stroke_color=BG, stroke_width=4).move_arc_center_to(centre))
        angle -= a
    mid = VGroup(txt(fmt(total), size=BODY_SIZE, color=TEXT, weight=ULTRABOLD),
                 txt(total_label, size=NOTE_SIZE, color=MUTED, weight=MEDIUM)).arrange(DOWN, buff=0.12).move_to(centre)
    # the total and its label sit inside the ring's hole (3.2 units across)
    legend = VGroup()
    for lab, val, col in parts:
        sw = RoundedRectangle(corner_radius=0.06, width=0.36, height=0.36, fill_color=col, fill_opacity=1, stroke_width=0)
        name = txt(wrap(lab, 18), size=NOTE_SIZE, weight=MEDIUM, line_spacing=0.9)
        amt = txt(fmt(val), size=BODY_SIZE, color=col, weight=ULTRABOLD)
        row = VGroup(sw, name, amt)
        sw.move_to([GRID_LEFT + 0.4, 0, 0]).align_to(name, UP).shift(DOWN * 0.05)
        name.next_to(sw, RIGHT, buff=0.3, aligned_edge=UP)
        amt.move_to([GRID_RIGHT - 0.2 - amt.width / 2, name.get_top()[1] - amt.height / 2, 0])
        legend.add(row)
    legend.arrange(DOWN, buff=0.4, aligned_edge=LEFT)
    for row in legend:
        row[2].set_x(GRID_RIGHT - 0.2 - row[2].width / 2)
    legend.next_to(ring, DOWN, buff=0.55)
    legend.set_x((GRID_LEFT + GRID_RIGHT) / 2 + (legend.get_x() - (legend.get_left()[0] + legend.get_right()[0]) / 2))
    whole = VGroup(ring, mid, legend)
    if h:
        whole.add(h)
        h.next_to(ring, UP, buff=0.5).set_x(0)
    note = None
    if highlight:
        note = txt(wrap(highlight[1], 32), size=NOTE_SIZE, color=parts[int(highlight[0])][2], weight=BOLD, line_spacing=0.9)
        note.next_to(legend, DOWN, buff=0.45).align_to(legend, LEFT)
        whole.add(note)
    centre_y(whole)
    if h:
        scene.play(FadeIn(h, shift=UP * 0.2), run_time=0.4)
    # parts appear one at a time, each with its legend row, as the voice names them
    scene.play(FadeIn(mid), run_time=0.4)
    for k in range(len(parts)):
        scene.play(FadeIn(ring[k], scale=0.9), FadeIn(legend[k], shift=RIGHT * 0.2), run_time=0.7)
        scene.wait(0.5)
    if highlight:
        # one part lights up (the others dim) with a short label under the legend, e.g. what is worked out on it
        k = int(highlight[0])
        others = [ring[i] for i in range(len(parts)) if i != k] + [legend[i] for i in range(len(parts)) if i != k]
        scene.play(*[o.animate.set_opacity(0.3) for o in others], ring[k].animate.scale(1.06, about_point=ring[k].get_arc_center()),
                   FadeIn(note, shift=UP * 0.1), run_time=0.6)
    scene.pad_to(duration)


def _grid(cells: list[list[str]], col_w: list[float], row_h: float = 0.8, head_color: str = MUTED,
          highlight: tuple | None = None, hl_color: str = AMBER, size: float = SMALL_SIZE,
          label_size: float | None = None):
    """A table of text cells on cards. Row 0 is the header. Returns (group, highlight box or None)."""
    g, hl = VGroup(), None
    y = 0.0
    for r, row in enumerate(cells):
        x = 0.0
        for c, cell in enumerate(row):
            w = col_w[c]
            box = Rectangle(width=w, height=row_h, fill_color=SURFACE if r else SURFACE_2, fill_opacity=1,
                            stroke_color=BORDER, stroke_width=2).move_to([x + w / 2, -y - row_h / 2, 0])
            col = head_color if r == 0 else (TEXT if c == 0 else TEXT)
            # one line per cell, never wrapped or shrunk; a cell too narrow fails the layout check
            label = r == 0 or c == 0
            t = txt(cell, size=(label_size if label and label_size else size), color=col,
                    weight=BOLD if label else MEDIUM, line_spacing=0.85)
            t.move_to(box)
            cell_g = VGroup(box, t)
            g.add(cell_g)
            if highlight and (r, c) == tuple(highlight):
                hl = SurroundingRectangle(box, color=hl_color, stroke_width=6, buff=0)
                t.set_color(hl_color)
            x += w
        y += row_h
    return g, hl


def slab_table(scene, rows: list, title: str | None = None, headers: tuple = ("Income a year", "Tax rate"),
               highlight: int | None = None, duration: float | None = None):
    """Bands and their rate, e.g. tax slabs. rows=[(band, rate)]; highlight = row number from 1."""
    h = _heading(scene, title)
    cells = [list(headers)] + [list(r) for r in rows]
    g, hl = _grid(cells, [CONTENT_W * 0.62, CONTENT_W * 0.38], row_h=0.72,
                  highlight=(highlight, 1) if highlight else None)
    _place(g, h)
    if hl:
        hl = SurroundingRectangle(g[highlight * 2 + 1][0], color=AMBER, stroke_width=6, buff=0)
    scene.play(LaggedStart(*[FadeIn(c) for c in g], lag_ratio=0.04), run_time=0.4 + 0.12 * len(cells))
    if hl:
        scene.play(Create(hl), run_time=0.5)
    scene.pad_to(duration)


def comparison_table(scene, headers: list, rows: list, title: str | None = None, highlight: tuple | None = None,
                     duration: float | None = None):
    """Up to 3 columns after the row labels, up to 5 rows; one cell can light up: highlight=(row from 1, column from 0)."""
    h = _heading(scene, title)
    n = len(headers)
    cells = [list(headers)] + [list(r) for r in rows]
    sz = lambda r, c: NOTE_SIZE if (r == 0 or c == 0) else BODY_SIZE
    need = [max(txt(str(row[c]), size=sz(k, c), weight=BOLD).width for k, row in enumerate(cells)) + 0.3 for c in range(n)]
    if sum(need) > CONTENT_W:   # row labels may take two lines before anything else gives
        for row in cells[1:]:
            row[0] = wrap(str(row[0]), max(4, len(str(row[0])) // 2 + 1))
        need[0] = max(txt(str(row[0]), size=NOTE_SIZE, weight=BOLD, line_spacing=0.85).width for row in cells) + 0.3
    spare = max(0.0, CONTENT_W - sum(need))
    col_w = [w + spare / n for w in need]   # wider than the screen only if the text is: the check then fails it
    # highlight: one (row, column) or a list of them, e.g. both "same result" cells
    marks = [] if not highlight else ([tuple(highlight)] if not isinstance(highlight[0], (list, tuple)) else [tuple(x) for x in highlight])
    wrapped = any("\n" in str(row[0]) for row in cells)
    g, _ = _grid(cells, col_w, row_h=1.3 if wrapped else 1.0, highlight=marks[0] if marks else None,
                 size=BODY_SIZE, label_size=NOTE_SIZE)
    for r, c in marks[1:]:
        g[r * n + c][1].set_color(AMBER)
    _place(g, h)
    hls = VGroup(*[SurroundingRectangle(g[r * n + c][0], color=AMBER, stroke_width=6, buff=0) for r, c in marks])
    scene.play(LaggedStart(*[FadeIn(c) for c in g], lag_ratio=0.03), run_time=1.0)
    if marks:
        scene.play(Create(hls), run_time=0.5)
    scene.pad_to(duration)


def range_bar(scene, ranges: list, marker: tuple | None = None, title: str | None = None,
              duration: float | None = None, fmt=inr):
    """Pay ranges as bars on one scale: ranges=[(label, min, mid, max)]; marker=(range number from 0, value, label)."""
    h = _heading(scene, title)
    lo = min(r[1] for r in ranges)
    hi = max(r[3] for r in ranges)
    span = (hi - lo) or 1
    left_x, w_all = -CONTENT_W / 2 + 1.1, CONTENT_W - 1.2
    X = lambda v: left_x + w_all * (v - lo) / span
    rows = VGroup()
    for i, (lab, mn, md, mx) in enumerate(ranges):
        y = -i * 2.6
        bar = RoundedRectangle(corner_radius=0.15, width=X(mx) - X(mn), height=0.55, fill_color=TEAL, fill_opacity=0.35,
                               stroke_color=TEAL, stroke_width=3).move_to([(X(mn) + X(mx)) / 2, y, 0])
        tick = Line([X(md), y - 0.4, 0], [X(md), y + 0.4, 0], color=TEXT, stroke_width=6)
        name = txt(lab, size=SMALL_SIZE + 4, color=MUTED, weight=ULTRABOLD).move_to([-CONTENT_W / 2 + 0.4, y, 0])
        a = txt(fmt(mn), size=SMALL_SIZE - 6, color=MUTED, weight=MEDIUM).next_to(bar, DOWN, buff=0.15).align_to(bar, LEFT)
        b = txt(fmt(mx), size=SMALL_SIZE - 6, color=MUTED, weight=MEDIUM).next_to(bar, DOWN, buff=0.15).align_to(bar, RIGHT)
        m = txt("mid " + fmt(md), size=SMALL_SIZE - 6, color=TEXT, weight=BOLD).next_to(tick, UP, buff=0.08)
        rows.add(VGroup(bar, tick, name, a, b, m))
    mark = VGroup()
    if marker:
        i, v, lab = marker
        y = -i * 2.6
        tri = Triangle(color=AMBER, fill_color=AMBER, fill_opacity=1).scale(0.2).move_to([X(v), y - 1.05, 0])
        t = txt(lab, size=SMALL_SIZE, color=AMBER, weight=ULTRABOLD).next_to(tri, DOWN, buff=0.1)
        if t.get_left()[0] < -CONTENT_W / 2:
            t.shift(RIGHT * (-CONTENT_W / 2 - t.get_left()[0]))
        mark = VGroup(tri, t)
    whole = VGroup(rows, mark)
    _place(whole, h)
    for t in [r[5] for r in rows] + ([mark[1]] if marker else []):
        if t.get_right()[0] > CONTENT_W / 2:
            t.shift(LEFT * (t.get_right()[0] - CONTENT_W / 2))
    scene.play(LaggedStart(*[FadeIn(r, shift=RIGHT * 0.2) for r in rows], lag_ratio=0.3), run_time=0.6 + 0.3 * len(rows))
    if marker:
        scene.play(FadeIn(mark, shift=UP * 0.2), run_time=0.5)
    scene.pad_to(duration)


def line_chart(scene, points: list, x_label: str, y_label: str, marks: list | None = None,
               title: str | None = None, duration: float | None = None, color: str = TEAL):
    """A line through points (x, y) with labelled marks: marks=[(point number, label)]. No LaTeX axes."""
    h = _heading(scene, title)
    xs, ys = [p[0] for p in points], [p[1] for p in points]
    x0, x1, y0, y1 = min(xs), max(xs), 0, (max(ys) * 1.15) or 1
    ox, oy, W, H = -CONTENT_W / 2 + 0.7, 0.0, CONTENT_W - 1.0, 5.0
    P = lambda x, y: np.array([ox + W * (x - x0) / ((x1 - x0) or 1), oy + H * (y - y0) / (y1 - y0), 0])
    axes = VGroup(Line(P(x0, 0), P(x1, 0) + RIGHT * 0.2, color=BORDER, stroke_width=3),
                  Line(P(x0, 0), P(x0, y1), color=BORDER, stroke_width=3))
    xl = txt(x_label, size=SMALL_SIZE - 2, color=MUTED, weight=MEDIUM).next_to(axes[0], DOWN, buff=0.25)
    yl = txt(y_label, size=SMALL_SIZE - 2, color=MUTED, weight=MEDIUM).rotate(PI / 2).next_to(axes[1], LEFT, buff=0.2)
    path = VMobject(color=color, stroke_width=8).set_points_as_corners([P(*p) for p in points])
    dots, labs = VGroup(), VGroup()
    for i, lab in (marks or []):
        d = Dot(P(*points[i]), radius=0.14, color=AMBER)
        t = txt(lab, size=SMALL_SIZE, color=AMBER, weight=BOLD).next_to(d, LEFT, buff=0.2).shift(UP * 0.25)
        if t.get_left()[0] < ox + 0.2:
            t.next_to(d, RIGHT, buff=0.2).shift(DOWN * 0.25)
        dots.add(d)
        labs.add(t)
    whole = VGroup(axes, xl, yl, path, dots, labs)
    _place(whole, h)
    scene.add(axes, xl, yl)
    scene.play(Create(path), run_time=1.2)
    for d, t in zip(dots, labs):
        scene.play(FadeIn(d, scale=0.6), FadeIn(t), run_time=0.35)
    scene.pad_to(duration)


def dot_lineup(scene, values: list, marks: dict, title: str | None = None, duration: float | None = None, fmt=inr):
    """Pay figures as dots, lowest to highest, with percentiles marked: marks={'P50': index}."""
    h = _heading(scene, title)
    vals = sorted(values)
    lo, hi = vals[0], vals[-1]
    n = len(vals)
    dots = VGroup()
    for i, v in enumerate(vals):
        x = -CONTENT_W / 2 + 0.3 + (CONTENT_W - 0.6) * i / (n - 1)
        ht = 0.4 + 3.6 * (v - lo) / ((hi - lo) or 1)
        dots.add(VGroup(Line([x, 0, 0], [x, ht, 0], color=BORDER, stroke_width=4), Dot([x, ht, 0], radius=0.1, color=MUTED)))
    labs = VGroup()
    cols = {"P25": INDIGO, "P50": TEAL, "P75": AMBER}
    for k, i in marks.items():
        col = cols.get(k, AMBER)
        dots[i][1].set_color(col).scale(1.6)
        dots[i][0].set_color(col).set_stroke(width=6)
        t = VGroup(txt(k, size=SMALL_SIZE + 2, color=col, weight=ULTRABOLD),
                   txt(fmt(vals[i]), size=SMALL_SIZE - 6, color=col, weight=BOLD)).arrange(DOWN, buff=0.06)
        t.move_to([dots[i][1].get_x(), 4.6, 0])
        labs.add(t)
    note = txt("Lowest to highest", size=SMALL_SIZE - 4, color=MUTED, weight=MEDIUM).move_to([0, -0.45, 0])
    whole = VGroup(dots, labs, note)
    _place(whole, h)
    scene.play(LaggedStart(*[FadeIn(d, shift=UP * 0.1) for d in dots], lag_ratio=0.05), FadeIn(note), run_time=1.2)
    scene.play(FadeIn(labs, shift=DOWN * 0.15), run_time=0.6)
    scene.pad_to(duration)


def year_strip(scene, lit: list, labels: list | None = None, values: dict | None = None,
               title: str | None = None, note: str | None = None, duration: float | None = None, color: str = AMBER):
    """Twelve month cells, some lit: lit=[month numbers from 1], values={month: 'text under it'}."""
    h = _heading(scene, title)
    labels = labels or ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
    cells = VGroup()
    for i, m in enumerate(labels, 1):
        on = i in lit
        box = RoundedRectangle(corner_radius=0.12, width=1.8, height=1.25, fill_color=color if on else SURFACE,
                               fill_opacity=1, stroke_color=color if on else BORDER, stroke_width=3)
        t = txt(m, size=SMALL_SIZE + 2, color=BG if on else MUTED, weight=BOLD).move_to(box)
        cell = VGroup(box, t)
        if values and i in values:
            v = txt(values[i], size=SMALL_SIZE - 6, color=BG if on else TEXT, weight=ULTRABOLD)
            VGroup(t, v).arrange(DOWN, buff=0.08).move_to(box)
            cell.add(v)
        cells.add(cell)
    cells.arrange_in_grid(rows=3, cols=4, buff=0.2)
    fit(cells)
    whole = VGroup(cells)
    n = None
    if note:
        n = fit(txt(wrap(note, 26), size=BODY_SIZE - 8, color=TEXT, weight=MEDIUM, line_spacing=0.9)).next_to(cells, DOWN, buff=0.6)
        whole.add(n)
    _place(whole, h)
    scene.play(LaggedStart(*[FadeIn(c, scale=0.9) for c in cells], lag_ratio=0.06), run_time=1.2)
    if n:
        scene.play(FadeIn(n, shift=UP * 0.2), run_time=0.4)
    scene.pad_to(duration)


def loop(scene, nodes: list, title: str | None = None, note: str | None = None, duration: float | None = None):
    """Up to 4 steps that feed each other in a loop, laid out in a square with arrows going round."""
    h = _heading(scene, title)
    pos = [UL, UR, DR, DL][: len(nodes)]
    boxes = VGroup()
    for s, p in zip(nodes, pos):
        t = txt(wrap(s, 12), size=SMALL_SIZE + 2, weight=BOLD, line_spacing=0.85)
        b = panel(3.4, 1.9, stroke=TEAL)
        boxes.add(VGroup(b, t.move_to(b)).move_to(np.array([p[0] * 2.05, p[1] * 1.55, 0])))
    arrows = VGroup()
    k = len(boxes)
    for i in range(k):
        a, b = boxes[i], boxes[(i + 1) % k]
        d = b.get_center() - a.get_center()
        if abs(d[0]) > abs(d[1]):
            st = a.get_right() if d[0] > 0 else a.get_left()
            en = b.get_left() if d[0] > 0 else b.get_right()
        else:
            st = a.get_bottom() if d[1] < 0 else a.get_top()
            en = b.get_top() if d[1] < 0 else b.get_bottom()
        arrows.add(Arrow(st, en, buff=0.12, color=AMBER, stroke_width=7, max_tip_length_to_length_ratio=0.35))
    whole = VGroup(boxes, arrows)
    nt = None
    if note:
        nt = fit(txt(wrap(note, 26), size=BODY_SIZE - 8, color=GREEN, weight=BOLD, line_spacing=0.9)).next_to(boxes, DOWN, buff=0.6)
        whole.add(nt)
    _place(whole, h)
    scene.play(LaggedStart(*[FadeIn(b, scale=0.9) for b in boxes], lag_ratio=0.25), run_time=1.0)
    scene.play(LaggedStart(*[GrowArrow(a) for a in arrows], lag_ratio=0.3), run_time=1.0)
    if nt:
        scene.play(FadeIn(nt, shift=UP * 0.2), run_time=0.4)
    scene.pad_to(duration)


def timeline(scene, events: list, title: str | None = None, duration: float | None = None, color: str = TEAL):
    """Dates or stages down a vertical line: events=[(when, what)]."""
    h = _heading(scene, title)
    n = len(events)
    gap = 1.35
    x = -CONTENT_W / 2 + 1.0
    spine = Line([x, 0, 0], [x, -gap * (n - 1), 0], color=BORDER, stroke_width=5)
    items = VGroup()
    for i, (when, what) in enumerate(events):
        y = -gap * i
        d = Dot([x, y, 0], radius=0.18, color=color)
        w = txt(when, size=SMALL_SIZE + 2, color=color, weight=ULTRABOLD)
        t = txt(wrap(what, 24), size=SMALL_SIZE + 2, weight=MEDIUM, line_spacing=0.85)
        lab = VGroup(w, t).arrange(DOWN, buff=0.08, aligned_edge=LEFT).next_to(d, RIGHT, buff=0.4)
        items.add(VGroup(d, lab))
    _place(VGroup(spine, items), h)
    scene.play(Create(spine), run_time=0.5)
    scene.play(LaggedStart(*[FadeIn(it, shift=RIGHT * 0.2) for it in items], lag_ratio=0.35), run_time=0.5 + 0.35 * n)
    scene.pad_to(duration)


def steps(scene, items: list, title: str | None = None, duration: float | None = None, color: str = TEAL,
          highlight: int | None = None, highlight_color: str = AMBER, cues: list | None = None,
          words: list | None = None, size: int | None = None, compact: bool = False):
    """Numbered steps joined by arrows, top to bottom (up to 5). highlight = a step number (from 1) drawn in
    highlight_color: its number, its words and its card's outline. size: the text size (e.g. 44, body size, for
    short steps; default the small step size). compact: shorter cards and arrows, so five one-line steps fit
    under a two-line heading."""
    h = _heading(scene, title)
    boxes = VGroup()
    for i, s in enumerate(items, 1):
        c = highlight_color if i == highlight else color
        num = Circle(radius=0.34, color=c, fill_color=c, fill_opacity=1)
        nt = txt(str(i), size=SMALL_SIZE, color=BG, weight=ULTRABOLD).move_to(num)
        t = (txt(_wrap_to(s, CONTENT_W - 1.4, size, BOLD), size=size, weight=BOLD, line_spacing=0.85,
                 color=c if i == highlight else TEXT) if size else
             txt(wrap(s, 22), size=SMALL_SIZE + 2, weight=BOLD, line_spacing=0.85, color=c if i == highlight else TEXT))
        row = VGroup(VGroup(num, nt), t).arrange(RIGHT, buff=0.35)
        b = panel(CONTENT_W, max(0.8, row.height + 0.35) if compact else max(1.1, row.height + 0.45), stroke=c if i == highlight else BORDER)
        if i == highlight:
            b.set_stroke(width=5)
        row.move_to(b).align_to(b, LEFT).shift(RIGHT * 0.3)
        boxes.add(VGroup(b, row))
    boxes.arrange(DOWN, buff=0.33 if compact else 0.55)
    arrows = VGroup(*[Arrow(boxes[i].get_bottom(), boxes[i + 1].get_top(), buff=0.03, color=AMBER, stroke_width=6,
                            max_tip_length_to_length_ratio=0.6) for i in range(len(boxes) - 1)])
    _place(VGroup(boxes, arrows), h)
    times = _cue_times(cues, words) if cues else None
    if times:   # each step (and the arrow into it) appears as the voice says its cue word
        for i, b in enumerate(boxes):
            t = times[i]
            if t is not None and t - now(scene) > 1 / 30:
                scene.wait(t - now(scene))
            anims = [FadeIn(b, shift=DOWN * 0.15)] + ([GrowArrow(arrows[i - 1])] if i else [])
            scene.play(*anims, run_time=0.4)
    else:
        scene.play(LaggedStart(*[FadeIn(b, shift=DOWN * 0.15) for b in boxes], lag_ratio=0.35), run_time=0.5 + 0.35 * len(items))
        scene.play(LaggedStart(*[GrowArrow(a) for a in arrows], lag_ratio=0.2), run_time=0.5)
    scene.pad_to(duration)


def flow(scene, question: str, yes: tuple, no: tuple, duration: float | None = None):
    """A yes/no path: question, then yes=(label, result) on the left and no=(label, result) on the right."""
    q = txt(wrap(question, 22), size=BODY_SIZE, weight=ULTRABOLD, line_spacing=0.9)
    qb = panel(CONTENT_W, q.height + 0.8, stroke=AMBER)
    qg = VGroup(qb, q.move_to(qb)).move_to([0, 0, 0])

    def branch(lab, res, col, x):
        l = txt(lab, size=BODY_SIZE, color=col, weight=ULTRABOLD).move_to([x, qg.get_bottom()[1] - 1.6, 0])
        a = Arrow(qg.get_bottom() + RIGHT * x * 0.6, l.get_top(), buff=0.15, color=col, stroke_width=6,
                  max_tip_length_to_length_ratio=0.3)
        r = txt(wrap(res, 12), size=BODY_SIZE - 6, weight=BOLD, line_spacing=0.9)
        rb = panel(CONTENT_W / 2 - 0.2, r.height + 0.8, stroke=col)
        rg = VGroup(rb, r.move_to(rb)).next_to(l, DOWN, buff=0.35).set_x(x)
        return VGroup(a, l, rg)

    L = branch(yes[0], yes[1], GREEN, -CONTENT_W / 4)
    R = branch(no[0], no[1], CORAL, CONTENT_W / 4)
    _place(VGroup(qg, L, R))
    scene.play(FadeIn(qg, shift=DOWN * 0.2), run_time=0.5)
    scene.play(FadeIn(L, shift=DOWN * 0.2), run_time=0.5)
    scene.play(FadeIn(R, shift=DOWN * 0.2), run_time=0.5)
    scene.pad_to(duration)


def checklist(scene, items: list, title: str | None = None, results: list | None = None, duration: float | None = None,
              cues: list | None = None, words: list | None = None):
    """Items ticked one by one. results: 'pass' (default), 'fail' or 'n/a' for each item. cues: one narration word
    for each item, on which that item appears and is ticked."""
    h = _heading(scene, title)
    results = results or ["pass"] * len(items)
    rows = VGroup()
    for s, r in zip(items, results):
        col = {"pass": GREEN, "fail": CORAL}.get(r, MUTED)
        box = RoundedRectangle(corner_radius=0.1, width=0.6, height=0.6, stroke_color=col, stroke_width=4, fill_opacity=0)
        if r == "pass":
            mark = VMobject(color=col, stroke_width=8).set_points_as_corners([[-0.17, 0, 0], [-0.04, -0.15, 0], [0.2, 0.16, 0]])
        elif r == "fail":
            mark = VGroup(Line([-0.16, -0.16, 0], [0.16, 0.16, 0], color=col, stroke_width=8),
                          Line([-0.16, 0.16, 0], [0.16, -0.16, 0], color=col, stroke_width=8))
        else:
            mark = Line([-0.16, 0, 0], [0.16, 0, 0], color=col, stroke_width=8)
        mark.move_to(box)
        t = txt(wrap(s, 24), size=BODY_SIZE - 6, weight=BOLD, line_spacing=0.85)
        rows.add(VGroup(VGroup(box, mark), t).arrange(RIGHT, buff=0.4))
    rows.arrange(DOWN, buff=0.5, aligned_edge=LEFT)
    fit(rows)
    rows.set_x(0)
    if h is None:
        centre_y(rows)
    else:
        _place(rows, h)
    times = _cue_times(cues, words) if cues else None
    for k, r in enumerate(rows):
        t = times[k] if times else None
        if t is not None and t - now(scene) > 1 / 30:
            scene.wait(t - now(scene))
        scene.play(FadeIn(r[0][0], r[1]), run_time=0.25)
        scene.play(Create(r[0][1]), run_time=0.2)
    scene.pad_to(duration)


def myth_fact(scene, myth: str, fact: str, duration: float | None = None):
    """The myth in coral, crossed out; the fact in teal below it."""
    ml = txt("Myth", size=SMALL_SIZE, color=CORAL, weight=BOLD)
    mt = txt(wrap(myth, 20), size=BODY_SIZE + 4, color=CORAL, weight=ULTRABOLD, line_spacing=0.9)
    mg = VGroup(ml, mt).arrange(DOWN, buff=0.3, aligned_edge=LEFT)
    fl = txt("Fact", size=SMALL_SIZE, color=TEAL, weight=BOLD)
    ft = txt(wrap(fact, 22), size=BODY_SIZE, color=TEXT, weight=BOLD, line_spacing=0.9)
    fg = VGroup(fl, ft).arrange(DOWN, buff=0.3, aligned_edge=LEFT)
    both = fit(VGroup(mg, fg).arrange(DOWN, buff=1.0, aligned_edge=LEFT)).move_to([0, 1.0, 0])
    strike = VGroup(*[Line(l.get_left() + LEFT * 0.1, l.get_right() + RIGHT * 0.1, color=CORAL, stroke_width=7)
                      for l in _lines_of(mt)])
    scene.play(FadeIn(mg, shift=UP * 0.2), run_time=0.5)
    scene.play(LaggedStart(*[Create(s) for s in strike], lag_ratio=0.3), run_time=0.6)
    scene.play(FadeIn(fg, shift=UP * 0.2), run_time=0.5)
    scene.pad_to(duration)


def _lines_of(t: Text) -> list:
    """Split a multi-line Text into one rectangle-sized group per visual line (for strike-throughs)."""
    chars = [c for c in t.submobjects if c.width > 0]
    lines: list = []
    for ch in sorted(chars, key=lambda c: -c.get_center()[1]):
        for ln in lines:
            if abs(ln[0].get_center()[1] - ch.get_center()[1]) < t.height / (2 * max(1, t.text.count("\n") + 1)):
                ln.append(ch)
                break
        else:
            lines.append([ch])
    return [VGroup(*ln) for ln in lines]


def key_line(scene, quote: str, source: str, duration: float | None = None, color: str = TEAL):
    """One rule from the law, large, with a coloured bar beside it and the source under it."""
    room = CONTENT_W - 0.65   # the bar and its gap take the rest
    qw = wrap(quote, 22)
    if any(txt(l, size=BODY_SIZE + 2, weight=BOLD).width > room for l in qw.split("\n")):
        qw = _wrap_to(quote, room, BODY_SIZE + 2, BOLD)
    q = txt(qw, size=BODY_SIZE + 2, weight=BOLD, line_spacing=1.0)
    s = txt(_wrap_to(source, room, SMALL_SIZE, MEDIUM), size=SMALL_SIZE, color=MUTED, weight=MEDIUM, line_spacing=0.9)
    body = VGroup(q, s).arrange(DOWN, buff=0.5, aligned_edge=LEFT)
    fit(body, CONTENT_W - 0.6)
    bar = Rectangle(width=0.14, height=body.height + 0.3, fill_color=color, fill_opacity=1, stroke_width=0)
    g = VGroup(bar, body).arrange(RIGHT, buff=0.45, aligned_edge=UP).move_to([0, 1.0, 0])
    mark = txt("\u201c", size=TITLE_SIZE * 2, color=color, weight=ULTRABOLD).next_to(g, UP, buff=0.1).align_to(g, LEFT)
    if g.height > 3.0:   # a long quote: centre it with its mark, so the screen isn't top-heavy
        centre_y(VGroup(mark, g))
    scene.play(FadeIn(mark), GrowFromEdge(bar, UP), run_time=0.5)
    scene.play(Write(q), run_time=min(2.0, 0.08 * len(quote.split()) + 0.6))
    scene.play(FadeIn(s, shift=UP * 0.15), run_time=0.4)
    scene.pad_to(duration)


def question_card(scene, question: str, answer: str | None = None, duration: float | None = None,
                  choices: list | None = None, cue: str | None = None, cues: list | None = None,
                  words: list | None = None, lead: str | None = None, question_cue: str | None = None,
                  ok_line: str | None = None, ok_cue: str | None = None, instant: bool = False,
                  lights: list | None = None, then: str | None = None, then_cue: str | None = None):
    """A question to the viewer in a card, then the answer under it. The question already ends with its own
    question mark, so there is no separate big "?" above the card; the card eases in alone.
    choices: in place of one answer, two or three options, each in its own outlined card (for a question the
    viewer answers). cue: the narration word on which the answer appears; cues: one word for each choice.
    lead: a statement above the card, shown first; question_cue: the narration word on which the card appears.
    ok_line: a green line with a tick under the answer (the better approach), shown when the voice says ok_cue.
    instant: the card is on screen, full size, from the very first frame (the hook that opens a video).
    lights: [[phrase, cue], ...] words of the question that turn amber, one phrase at a time, as the voice says
    each cue word (the phrase lit before goes back to white). then: a white line under the ok line, shown when the
    voice says then_cue."""
    w = wrap(question, 15)
    lines = w.split("\n")
    if len(lines) <= 2 and (len(lines) == 1 or " " in lines[-1]):
        q = txt(w, size=HEAD_SIZE, weight=ULTRABOLD, line_spacing=0.9)
    else:   # too long for the large size: the next size on the scale, never an in-between size
        q = txt(wrap(question, 20), size=BODY_SIZE, weight=ULTRABOLD, line_spacing=0.9)
    card = panel(CONTENT_W, q.height + 1.0, stroke=AMBER)
    qg = VGroup(card, q.move_to(card))
    after = []
    if choices:
        for c in choices:
            t = txt(_wrap_to(c, CONTENT_W - 1.0, BODY_SIZE, BOLD), size=BODY_SIZE, color=TEAL, weight=BOLD, line_spacing=0.9)
            b_ = panel(CONTENT_W - 0.6, t.height + 0.6, fill=BG, stroke=TEAL)
            after.append(VGroup(b_, t.move_to(b_)))
    elif answer:
        after.append(txt(wrap(answer, 22), size=BODY_SIZE, color=TEAL, weight=BOLD, line_spacing=0.9))
    ok = None
    if ok_line:
        ot = txt(_wrap_to(ok_line, CONTENT_W - 1.2, BODY_SIZE, BOLD), size=BODY_SIZE, color=GREEN, weight=BOLD,
                 line_spacing=0.9)
        ic = _icon("ok", 0.6)
        ok = VGroup(ic, ot).arrange(RIGHT, buff=0.3)
        ic.align_to(ot, UP).shift(DOWN * 0.05)
    th = None
    if then:
        th = txt(_wrap_to(then, CONTENT_W, BODY_SIZE, BOLD), size=BODY_SIZE, color=TEXT, weight=BOLD, line_spacing=0.9)
    ld = None
    if lead:
        ld = txt(_wrap_to(lead, CONTENT_W, BODY_SIZE, BOLD), size=BODY_SIZE, color=MUTED, weight=BOLD, line_spacing=0.9)
    g = VGroup(*([ld] if ld else []), qg, *after, *([ok] if ok else []), *([th] if th else [])).arrange(DOWN, buff=0.4)
    if ld:
        ld.shift(UP * 0.2)
    g.set_x(0)
    centre_y(g)

    def wait_for(word):
        t = (_cue_times([word], words) or [None])[0] if word else None
        if t is not None and t - now(scene) > 1 / 30:
            scene.wait(t - now(scene))

    times = _cue_times(cues if choices else ([cue] if cue else None), words) if (cues or cue) else None
    if instant:   # the lead (if any) and the card are both there from the first frame
        scene.add(*([ld] if ld else []), qg)
    elif ld:
        scene.play(FadeIn(ld, shift=UP * 0.2), run_time=0.5)
        wait_for(question_cue)
    if not instant:
        scene.play(FadeIn(qg, shift=UP * 0.25), run_time=0.8, rate_func=smooth)
    if lights:
        lit, lit_col = None, TEXT
        for phrase, cue_word in lights:
            key = "".join(phrase.split())
            for src in ([q, ld] if ld else [q]):   # the question first, then the lead line
                flat = "".join(src.text.split())   # a Text keeps one glyph per character that isn't white space
                i = flat.lower().find(key.lower())
                if i >= 0:
                    break
            else:
                raise ValueError(f"question_card: '{phrase}' is not in the question or the lead")
            part = VGroup(*src.submobjects[i:i + len(key)])
            wait_for(cue_word)
            anims = [part.animate.set_color(AMBER)] + ([lit.animate.set_color(lit_col)] if lit is not None else [])
            lit_col = MUTED if src is ld else TEXT
            scene.play(*anims, run_time=0.3)
            lit = part
    for k, a_ in enumerate(after):
        t = times[k] if times else None
        if t is not None and t - now(scene) > 1 / 30:
            scene.wait(t - now(scene))
        scene.play(FadeIn(a_, shift=UP * 0.2), run_time=0.5)
    if ok:
        wait_for(ok_cue)
        scene.play(FadeIn(ok, shift=UP * 0.2), run_time=0.5)
    if th:
        wait_for(then_cue)
        scene.play(FadeIn(th, shift=UP * 0.2), run_time=0.5)
    scene.pad_to(duration)


def chat_bubbles(scene, messages: list, duration: float | None = None):
    """A short text conversation: messages=[('left' or 'right', text)]. No faces, no names needed."""
    bubbles = VGroup()
    for side, s in messages:
        right = side == "right"
        t = txt(wrap(s, 20), size=SMALL_SIZE + 2, color=BG if right else TEXT, weight=BOLD, line_spacing=0.9)
        b = RoundedRectangle(corner_radius=0.3, width=t.width + 0.6, height=t.height + 0.5,
                             fill_color=TEAL if right else SURFACE_2, fill_opacity=1, stroke_width=0)
        g = VGroup(b, t.move_to(b))
        bubbles.add(g)
    bubbles.arrange(DOWN, buff=0.35)
    for g, (side, _) in zip(bubbles, messages):
        if side == "right":
            g.align_to([CONTENT_W / 2, 0, 0], RIGHT)
        else:
            g.align_to([-CONTENT_W / 2, 0, 0], LEFT)
    bubbles.move_to([0, 1.0, 0], coor_mask=[0, 1, 0])
    for g in bubbles:
        scene.play(FadeIn(g, shift=UP * 0.25), run_time=0.4)
        scene.wait(0.3)
    scene.pad_to(duration)


def _icon(kind: str, size: float = 0.5):
    """A drawn warning sign (amber triangle with '!') or tick (green disc with a check): no font glyph needed."""
    if kind == "warn":
        tri = Triangle(fill_color=AMBER, fill_opacity=1, stroke_color=AMBER, stroke_width=2).scale_to_fit_height(size)
        bar = RoundedRectangle(corner_radius=0.02, width=size * 0.11, height=size * 0.32, fill_color=BG, fill_opacity=1,
                               stroke_width=0).move_to(tri.get_center() + UP * size * 0.04)
        dot = Circle(radius=size * 0.09, fill_color=BG, fill_opacity=1, stroke_width=0).next_to(bar, DOWN, buff=size * 0.06)
        return VGroup(tri, bar, dot)
    disc = Circle(radius=size / 2, fill_color=GREEN, fill_opacity=1, stroke_width=0)
    tick = VMobject(color=BG, stroke_width=6).set_points_as_corners(
        [[-0.2 * size, 0, 0], [-0.05 * size, -0.16 * size, 0], [0.22 * size, 0.17 * size, 0]]).move_to(disc)
    return VGroup(disc, tick)


def block_tag(scene, text: str, kind: str = "warn"):
    """A label under the PayWise India label that says which part of a video a screen belongs to, e.g. an amber
    warning sign with "Risk: Labour Codes not checked yet", or a green tick with "Labour Codes checked first".
    The content area starts below it. kind: 'warn' (amber), 'ok' (green) or 'note' (grey, no sign, e.g. "Illustration")."""
    col = {"warn": AMBER, "ok": GREEN}.get(kind, MUTED)
    t = txt(text, size=NOTE_SIZE, color=col, weight=BOLD)
    g = VGroup(_icon(kind), t).arrange(RIGHT, buff=0.2) if kind in ("warn", "ok") else VGroup(t)
    top = scene.mark.get_bottom()[1] - 0.5 if getattr(scene, "mark", None) is not None else CONTENT_TOP_Y
    g.move_to([GRID_LEFT + g.width / 2, top - g.height / 2, 0])
    scene.tag = g
    scene.add(g)
    _TOP[0] = g.get_bottom()[1] - LABEL_GAP
    return g


def block_map(scene, blocks: list, current: int, kind: str = "warn", duration: float | None = None):
    """A wordless map that opens each block of a video: the blocks as stacked bars, numbered. Earlier blocks are
    ticked and greyed, the current bar is lit in the block's colour (amber 'warn' or green 'ok'), later bars dim."""
    col = AMBER if kind == "warn" else GREEN
    bars = VGroup()
    for i, name in enumerate(blocks, 1):
        state = "done" if i < current else ("now" if i == current else "next")
        r = 0.4
        if state == "done":
            disc = Circle(radius=r, fill_color=MUTED, fill_opacity=1, stroke_width=0)
            mark = VMobject(color=BG, stroke_width=9).set_points_as_corners([[-0.17, 0, 0], [-0.04, -0.14, 0], [0.2, 0.16, 0]])
        elif state == "now":
            disc = Circle(radius=r, fill_color=col, fill_opacity=1, stroke_width=0)
            mark = txt(str(i), size=BODY_SIZE, color=BG, weight=ULTRABOLD)
        else:
            disc = Circle(radius=r, fill_color=BG, fill_opacity=1, stroke_color=MUTED, stroke_width=4)
            mark = txt(str(i), size=BODY_SIZE, color=MUTED, weight=ULTRABOLD)
        mark.move_to(disc)
        t = txt(wrap(name, 18), size=BODY_SIZE, color=TEXT if state == "now" else MUTED,
                weight=ULTRABOLD if state == "now" else BOLD, line_spacing=0.85)
        row = VGroup(VGroup(disc, mark), t).arrange(RIGHT, buff=0.4)
        b = RoundedRectangle(corner_radius=0.25, width=CONTENT_W, height=max(1.45, row.height + 0.6),
                             fill_color=SURFACE_2 if state == "now" else SURFACE, fill_opacity=1,
                             stroke_color=col if state == "now" else BORDER, stroke_width=6 if state == "now" else 2)
        row.move_to(b).align_to(b, LEFT).shift(RIGHT * 0.35)
        g = VGroup(b, row)
        if state == "next":
            row.set_opacity(0.5)
        bars.add(g)
    bars.arrange(DOWN, buff=0.35)
    bars.set_x(0)
    centre_y(bars)
    scene.add(bars)
    scene.play(Indicate(bars[current - 1], color=col, scale_factor=1.03), run_time=0.5)
    scene.pad_to(duration)


def market_levels(scene, levels: list, line_label: str = "Market rate", tag: str | None = None,
                  color: str = TEAL, cues: list | None = None, words: list | None = None, duration: float | None = None,
                  shown: int = 0, upto: int | None = None):
    """Pay levels against one level line, with no amounts: levels=[(name, height)] with height 1.0 = on the line
    (e.g. Lead 1.2, Match 1.0, Lag 0.8). Each bar appears as the voice says its cue word.
    Split over two scenes: upto=1 shows only the first bar (the layout keeps room for all of them); the next scene
    passes shown=1 to start with that bar already up, and the line and its label already drawn."""
    base_y, unit = -2.6, 4.0              # bar bottoms and the height of the line above them
    n = len(levels)
    slot = CONTENT_W / n
    bars, names = VGroup(), VGroup()
    for i, (name, hgt) in enumerate(levels):
        x = -CONTENT_W / 2 + slot * (i + 0.5)
        b = Rectangle(width=slot * 0.55, height=unit * hgt, fill_color=color, fill_opacity=1, stroke_width=0)
        b.move_to([x, base_y + unit * hgt / 2, 0])
        nm = txt(name, size=BODY_SIZE, weight=ULTRABOLD).next_to(b, DOWN, buff=0.3)
        bars.add(b)
        names.add(nm)
    ly = base_y + unit
    line = DashedLine([-CONTENT_W / 2, ly, 0], [CONTENT_W / 2, ly, 0], color=AMBER, stroke_width=6, dash_length=0.18)
    lab = txt(line_label, size=NOTE_SIZE, color=AMBER, weight=BOLD).next_to(line, UP, buff=0.2).align_to(line, RIGHT)
    parts = [line, lab, bars, names]
    note = txt(tag, size=NOTE_SIZE, color=MUTED, weight=MEDIUM) if tag else None
    if note is not None:
        note.next_to(names, DOWN, buff=0.45).align_to(line, LEFT)
        parts.append(note)
    whole = VGroup(*parts)
    shift = whole.copy()
    centre_y(shift)
    whole.shift(UP * (shift.get_center()[1] - whole.get_center()[1]))
    if shown:
        scene.add(line, lab, *([note] if note is not None else []))
    else:
        scene.play(Create(line), FadeIn(lab), *([FadeIn(note)] if note is not None else []), run_time=0.5)
    times = _cue_times(cues, words) if cues else None
    for i in range(n if upto is None else min(n, upto)):
        if i < shown:
            scene.add(bars[i], names[i])
            continue
        t = times[i] if times else None
        if t is not None and t - now(scene) > 1 / 30:
            scene.wait(t - now(scene))
        scene.play(GrowFromEdge(bars[i], DOWN), FadeIn(names[i]), run_time=0.5)
    scene.pad_to(duration)


def wrap_table(scene, headers: list, rows: list, title: str | None = None, duration: float | None = None,
               widths: list | None = None, size: int = NOTE_SIZE, hide: list | None = None, fill: list | None = None,
               cues: list | None = None, words: list | None = None, instant: bool = False):
    """A table whose cells wrap inside their columns (for words, not figures), at the note size so three columns
    fit a phone screen. The first column holds the row names in bold.
    size=BODY_SIZE for a short table whose cells hold a word or two, read from a distance.
    To build one table over several screens: give every screen the full rows (so the layout never changes) and
    hide = [[row, col], ...] cells left empty on this screen (row from 1, col from 0); fill = cells that start empty
    and appear in order, each when the voice says its cue word (cues: one per cell; None = straight after the one
    before). instant: the table is already on screen when the scene starts (a later screen of the same table)."""
    h = _heading(scene, title)
    n = len(headers)
    cells = [list(headers)] + [list(r) for r in rows]
    pad = 0.4
    full = [max(txt(str(r[c]), size=size, weight=BOLD).width for r in cells) + pad for c in range(n)]
    import re as _re
    least = [max(txt(wd, size=size, weight=BOLD).width for r in cells for wd in _re.findall(r"[^\s-]+-?", str(r[c]))) + pad
             for c in range(n)]
    w = list(full)
    while sum(w) > CONTENT_W and any(w[c] > least[c] + 0.05 for c in range(n)):
        c = max(range(n), key=lambda k: w[k] - least[k])
        w[c] -= 0.05
    spare = max(0.0, CONTENT_W - sum(w))
    w = [x + spare / n for x in w]
    if widths:   # shares of the width, e.g. [0.32, 0.28, 0.4]
        w = [CONTENT_W * f / sum(widths) for f in widths]
    g = VGroup()
    y = 0.0
    for r, row in enumerate(cells):
        ts = [txt(_wrap_to(str(cell), w[c] - pad, size, BOLD, hyphens=True), size=size,
                  color=MUTED if r == 0 else TEXT, weight=BOLD if (r == 0 or c == 0) else MEDIUM, line_spacing=0.85)
              for c, cell in enumerate(row)]
        for t in ts:
            t.table_cell = True   # a narrow cell may end on one word: not an orphaned sentence
        row_h = max(t.height for t in ts) + 0.45
        x = -CONTENT_W / 2
        for c, t in enumerate(ts):
            box = Rectangle(width=w[c], height=row_h, fill_color=SURFACE_2 if r == 0 else SURFACE, fill_opacity=1,
                            stroke_color=BORDER, stroke_width=2).move_to([x + w[c] / 2, y - row_h / 2, 0])
            t.move_to(box).align_to(box, LEFT).shift(RIGHT * pad / 2)
            g.add(VGroup(box, t))
            x += w[c]
        y -= row_h
    _place(g, h)
    g.set_x(0)
    cell = lambda rc: g[rc[0] * n + rc[1]][1]
    later = [cell(rc) for rc in (hide or [])] + [cell(rc) for rc in (fill or [])]
    for t in later:
        t.set_opacity(0)
    if instant:
        if h is not None:
            scene.add(h)
        scene.add(g)
    else:
        scene.play(LaggedStart(*[FadeIn(c) for c in g], lag_ratio=0.03), run_time=1.0)
    for t in later:
        t.set_opacity(0)
    times = _cue_times(cues, words) if cues else None
    for k, rc in enumerate(fill or []):
        t = times[k] if times else None
        if t is not None and t - now(scene) > 1 / 30:
            scene.wait(t - now(scene))
        m = cell(rc)
        m.set_opacity(1)
        scene.play(FadeIn(m, shift=RIGHT * 0.2), run_time=0.45)
    scene.pad_to(duration)


def route_map(scene, stops: list, current: int, title: str | None = None, duration: float | None = None,
              label: str = "Layer", color: str = AMBER, example: str | None = None, cue: str | None = None,
              words: list | None = None, caption: list | None = None, caption_cues: list | None = None,
              recap_cues: list | None = None, caption_plain: bool = False):
    """Progress through a multi-part video as a winding route: stops=[(name, line)] or [name], current = stop
    number from 1 (0: none lit yet). Finished stops are greyed with a tick, the current stop is lit in `color`,
    later stops are dim. label="" shows the names alone (the number is in the disc). example: a line under the
    current stop's words, shown when the voice says `cue`. The route fills the content area under the PayWise
    India label (and a block label, if any); the road between two stops drops further where the upper stop's
    words hang lower, so it never runs through them. caption: lines about the lit stop in a card under the
    road, at body size (in place of small words beside the disc); caption_cues: the narration word on which
    each caption line appears (None: at once). A stop's line may be a list: one short label per line (sub-points).
    current = len(stops) + 1 is the recap: every stop starts unlit and is ticked in teal, with the road into it,
    as the voice names it (recap_cues: one word per stop)."""
    recap = current > len(stops)
    h = _heading(scene, title)
    cap = None
    if caption:
        style = (lambda k: (TEXT, BOLD)) if caption_plain else (lambda k: (TEAL, BOLD) if k else (TEXT, MEDIUM))
        lines_ = VGroup(*[txt(_wrap_to(c, CONTENT_W - 0.3, BODY_SIZE, style(k)[1]), size=BODY_SIZE,
                              color=style(k)[0], weight=style(k)[1], line_spacing=0.9)
                          for k, c in enumerate(caption)]).arrange(DOWN, buff=0.3, aligned_edge=LEFT)
        body_left(lines_)
        lines_.set_y(CONTENT_BOTTOM_Y + 0.2 + lines_.height / 2)
        cap = VGroup(VGroup(), lines_)   # no card: the road needs the height
    n = len(stops)
    xs = [(-3.15 if i % 2 == 0 else 3.15) for i in range(n)]
    states = ["next"] * n if recap else ["done" if i < current else ("now" if i == current else "next") for i in range(1, n + 1)]
    labs, exs, names = [], [], []
    for i, stop in enumerate(stops, 1):
        stop = [stop] if isinstance(stop, str) else list(stop)
        name, line = stop[0], (stop[1] if len(stop) > 1 else "")
        state = states[i - 1]
        tcol = {"done": MUTED, "now": TEXT, "next": MUTED}[state]
        room = abs(xs[i - 1]) + 4.0 - (0.9 if state == "now" else 0.48) - 0.3 - 0.05
        head = f"{label} {i}: {name}" if label else name
        nm = txt(_wrap_to(head, room, BODY_SIZE, ULTRABOLD), size=BODY_SIZE, color=color if state == "now" else tcol,
                 weight=ULTRABOLD, line_spacing=0.85)
        parts = [nm]
        if line:
            ltxt = "\n".join(line) if isinstance(line, list) else wrap(line, 18)
            parts.append(txt(ltxt, size=SMALL_SIZE, color=tcol, weight=MEDIUM, line_spacing=0.85))
        ex = None
        if example and state == "now":
            ex = txt(_wrap_to(example, room, NOTE_SIZE, MEDIUM), size=NOTE_SIZE, color=MUTED, weight=MEDIUM, line_spacing=0.85)
            parts.append(ex)
        lab = VGroup(*parts).arrange(DOWN, buff=0.12, aligned_edge=LEFT if xs[i - 1] < 0 else RIGHT)
        labs.append(lab)
        exs.append(ex)
        names.append(nm)
    # how far each stop's words hang below its disc's centre (the name sits level with the disc)
    hang = [max(0.0, (nm.get_y() - lab.get_bottom()[1]) - 0.35) for nm, lab in zip(names, labs)]
    top = (h.get_bottom()[1] - 0.6 if h is not None else content_top()) - (1.05 if current == 1 or cap is None else 0.7)   # the lit disc's ring stays clear
    bottom = (cap.get_top()[1] + 1.05 if cap is not None else CONTENT_BOTTOM_Y + 0.6) + hang[-1]
    extra = [hang[i] * 2.5 for i in range(n - 1)]   # the road falls ~40% of a gap by the time it passes the words
    base = (top - bottom - sum(extra)) / max(1, n - 1)
    ys = [top]
    for i in range(n - 1):
        ys.append(ys[-1] - base - extra[i])
    pts = [np.array([x, y, 0]) for x, y in zip(xs, ys)]
    segs = VGroup()
    for i in range(n - 1):
        a, b = pts[i], pts[i + 1]
        bend = (a[1] - b[1]) * 0.8
        path = CubicBezier(a, a + DOWN * bend, b + UP * bend, b)
        if i + 2 < current and not recap:   # roads already travelled; the one into the lit stop is drawn in below
            path.set_stroke(TEAL, width=14)
        else:
            path = DashedVMobject(path.set_stroke(BORDER, width=10), num_dashes=18)
        segs.add(path)
    stops_g, labels = VGroup(), VGroup()
    for i, p in enumerate(pts, 1):
        state = states[i - 1]
        r = 0.62 if state == "now" else 0.48
        col = {"done": MUTED, "now": color, "next": BORDER}[state]
        disc = Circle(radius=r, fill_color=col if state != "next" else BG, fill_opacity=1,
                      stroke_color=col if state != "next" else MUTED, stroke_width=6).move_to(p)
        if state == "done":
            mark = VMobject(color=BG, stroke_width=10).set_points_as_corners([[-0.2, 0, 0], [-0.05, -0.17, 0], [0.24, 0.2, 0]]).move_to(p)
        else:
            mark = txt(str(i), size=BODY_SIZE + (8 if state == "now" else 0), color=BG if state == "now" else MUTED, weight=ULTRABOLD).move_to(p)
        g = VGroup(disc, mark)
        if state == "now":
            g.add_to_back(Circle(radius=r + 0.28, stroke_color=color, stroke_width=4, stroke_opacity=0.5).move_to(p))
        stops_g.add(g)
        lab = labs[i - 1]
        if p[0] < 0:
            lab.next_to(g, RIGHT, buff=0.3)
        else:
            lab.next_to(g, LEFT, buff=0.3)
        lab.shift(UP * (p[1] - names[i - 1].get_y()))
        if state != "now":
            lab.set_opacity(0.6 if state == "done" else 0.45)
        labels.add(lab)
    ex = exs[current - 1] if current and not recap else None
    if ex is not None:
        labels[current - 1].remove(ex)
    road = None
    if 2 <= current <= n:   # the road into the lit stop is drawn slowly, so the eye follows it to the new stop
        a, b = pts[current - 2], pts[current - 1]
        bend = (a[1] - b[1]) * 0.8
        road = CubicBezier(a, a + DOWN * bend, b + UP * bend, b).set_stroke(TEAL, width=14)
    scene.add(segs, stops_g, labels)
    if road is not None:
        scene.bring_to_back(road)
        scene.bring_to_back(segs)
        scene.play(Create(road), run_time=1.0, rate_func=smooth)
    lit_at = None
    if recap:
        times = _cue_times(recap_cues, words) if recap_cues else None
        for i, p in enumerate(pts):
            t = times[i] if times else None
            if t is not None and t - now(scene) > 1 / 30:
                scene.wait(t - now(scene))
            disc = Circle(radius=0.48, fill_color=TEAL, fill_opacity=1, stroke_color=TEAL, stroke_width=6).move_to(p)
            tick = VMobject(color=BG, stroke_width=10).set_points_as_corners(
                [[-0.2, 0, 0], [-0.05, -0.17, 0], [0.24, 0.2, 0]]).move_to(p)
            anims = [FadeOut(stops_g[i]), FadeIn(VGroup(disc, tick), scale=0.8), labels[i].animate.set_color(TEXT).set_opacity(1)]
            if i:
                a, b = pts[i - 1], p
                bend = (a[1] - b[1]) * 0.8
                rd = CubicBezier(a, a + DOWN * bend, b + UP * bend, b).set_stroke(TEAL, width=14)
                scene.add(rd)
                scene.bring_to_back(rd)
                scene.bring_to_back(segs)
                anims.append(Create(rd))
            scene.play(*anims, run_time=0.45)
            scene.add(disc, tick)
    elif current:
        mark_hold(scene, f"route-map stop {current}")
        lit_at = now(scene)
        scene.play(Indicate(stops_g[current - 1], color=color, scale_factor=1.15), run_time=0.6)
    if ex is not None:
        t = (_cue_times([cue], words) or [None])[0] if cue else None
        if t is not None and t - now(scene) > 1 / 30:
            scene.wait(t - now(scene))
        scene.play(FadeIn(ex, shift=UP * 0.15), run_time=0.4)
    if cap is not None:
        ctimes = _cue_times(caption_cues, words) if caption_cues else None
        for k, ln in enumerate(cap[1]):
            t = ctimes[k] if ctimes else None
            if t is not None and t - now(scene) > 1 / 30:
                scene.wait(t - now(scene))
            scene.play(FadeIn(ln, shift=UP * 0.15), run_time=0.4)
    # the lit stop stays for the whole spoken line, and at least MIN_HOLD_SEC
    scene.pad_to(max(float(duration or 0), (lit_at or 0) + MIN_HOLD_SEC - SCENE_GAP_SEC)
                 if (duration or lit_at is not None) else None)   # a silent first stop holds too


def cover_card(scene, title: str, duration: float | None = 0.3, t2c: dict | None = None, accent: str = AMBER):
    """The opening cover frame (a fraction of a second): the video's title, large, shown at once with no
    animation, so the first frame works as the thumbnail on YouTube and Instagram. No breath is added."""
    drop_mark(scene)
    for size, width in ((HEAD_SIZE + 14, 12), (HEAD_SIZE, 15)):
        w = wrap(title.upper(), width)
        last = w.split("\n")[-1]
        if w.count("\n") <= 2 and (" " in last or "\n" not in w):
            break
    t = txt(w, size=size, weight=ULTRABOLD, t2c=t2c or {}, line_spacing=0.85)
    line = Line(LEFT * 1.6, RIGHT * 1.6, color=accent, stroke_width=12).next_to(t, DOWN, buff=0.55)
    name = txt(BRAND_NAME, size=BODY_SIZE, color=TEAL, weight=ULTRABOLD).next_to(line, DOWN, buff=0.55)
    centre_y(VGroup(t, line, name)).set_x(0)
    scene.add(t, line, name)
    scene.wait(duration if duration else 0.3)


def app_cta(scene, image: str, title: str = "Learn it free on PayWise India", url: str = BRAND_URL,
            note: str = "Free. No sign-up.", duration: float | None = None):
    """Closing call to action with a screenshot of the PayWise app in a phone-shaped frame, the site address
    under it. The same screenshot is used at the end of every video."""
    drop_mark(scene)
    h = _heading(scene, title)
    from PIL import Image as _Im
    src = _Im.open(image).convert("RGB")
    w = src.width
    crop = src.crop((0, 0, w, min(src.height, int(w * 1.05))))   # the top of the app, big enough to read
    shot = ImageMobject(np.array(crop))
    shot.width = 7.4 if crop.width > crop.height * 1.3 else 5.6   # a wide crop (one control) is shown larger
    frame = RoundedRectangle(corner_radius=0.35, width=shot.width + 0.3, height=shot.height + 0.3,
                             fill_color=SURFACE, fill_opacity=1, stroke_color=TEAL, stroke_width=5).move_to(shot)
    u = txt(url, size=BODY_SIZE, color=TEAL, weight=ULTRABOLD)
    n = txt(note, size=NOTE_SIZE, color=AMBER, weight=BOLD)
    words = VGroup(u, n).arrange(DOWN, buff=0.3)
    box = VGroup(frame, words).arrange(DOWN, buff=0.5)
    _place(box, h, gap=0.45)
    shot.move_to(frame)
    scene.play(FadeIn(frame, shift=UP * 0.3), FadeIn(shot, shift=UP * 0.3), run_time=0.6)
    scene.play(FadeIn(u, shift=UP * 0.2), run_time=0.4)
    scene.play(FadeIn(n, shift=UP * 0.2), Indicate(u, color=TEAL, scale_factor=1.06), run_time=0.6)
    scene.pad_to(duration)


def part_bar(scene, parts: list, lit: int, title: str | None = None, duration: float | None = None):
    """One bar split into equal parts, with no amounts (for an idea, not a sum): parts=[(name, line, colour)].
    lit = the part number (from 1) being spoken: it is filled in its colour and its words show under the bar.
    Earlier parts stay, dimmed, with their words; later parts are an empty outline with no words yet."""
    h = _heading(scene, title)
    n = len(parts)
    gap = 0.12
    seg_w = (CONTENT_W - gap * (n - 1)) / n
    bar = VGroup()
    for i, (_, _, col) in enumerate(parts, 1):
        state = "done" if i < lit else ("now" if i == lit else "next")
        seg = RoundedRectangle(corner_radius=0.18, width=seg_w, height=1.2, stroke_color=col if state != "next" else BORDER,
                               stroke_width=5, fill_color=col if state != "next" else BG,
                               fill_opacity={"done": 0.3, "now": 1.0, "next": 0.0}[state])
        bar.add(seg)
    bar.arrange(RIGHT, buff=gap)
    rows = VGroup()
    for i, (name, line, col) in enumerate(parts[:lit], 1):
        sw = RoundedRectangle(corner_radius=0.06, width=0.4, height=0.4, fill_color=col, fill_opacity=1, stroke_width=0)
        room = CONTENT_W - 0.4 - 0.35
        nm = txt(_wrap_to(name, room, BODY_SIZE, ULTRABOLD), size=BODY_SIZE, color=col, weight=ULTRABOLD, line_spacing=0.9)
        words_ = VGroup(nm)
        if line:
            words_.add(txt(_wrap_to(line, room, BODY_SIZE, MEDIUM), size=BODY_SIZE, weight=MEDIUM, line_spacing=0.9))
        words_.arrange(DOWN, buff=0.15, aligned_edge=LEFT)
        row = VGroup(sw, words_).arrange(RIGHT, buff=0.35, aligned_edge=UP)
        sw.shift(DOWN * 0.1)
        if i < lit:
            row.set_opacity(0.5)
        rows.add(row)
    rows.arrange(DOWN, buff=0.5, aligned_edge=LEFT)
    whole = VGroup(bar, rows).arrange(DOWN, buff=0.7)
    rows.align_to(bar, LEFT)
    _place(whole, h)
    old = [bar[i] for i in range(lit - 1)] + [rows[i] for i in range(lit - 1)]
    scene.add(*old, *[bar[i] for i in range(lit, n)])
    mark_hold(scene, f"part {lit}")
    scene.play(FadeIn(bar[lit - 1], scale=0.95), FadeIn(rows[lit - 1], shift=RIGHT * 0.2), run_time=0.6)
    scene.pad_to(duration)


def _item_text(item, room: float, size: float = BODY_SIZE):
    """One card or list item: a plain string, or [text, kind] with kind 'warn' (amber, warning sign),
    'ok' (green, tick) or 'key' (amber words, no sign)."""
    text, kind = (item, None) if isinstance(item, str) else (item[0], item[1])
    col = {"warn": AMBER, "ok": GREEN, "key": AMBER}.get(kind, TEXT)
    if kind in ("warn", "ok"):
        ic = _icon(kind, 0.45)
        t = txt(_wrap_to(text, room - 0.65, size, BOLD), size=size, color=col, weight=BOLD, line_spacing=0.8)
        g = VGroup(ic, t).arrange(RIGHT, buff=0.2, aligned_edge=UP)
        ic.shift(DOWN * 0.06)
        return g
    return txt(_wrap_to(text, room, size, MEDIUM if kind is None else BOLD), size=size, color=col,
               weight=MEDIUM if kind is None else BOLD, line_spacing=0.8)


def cards_build(scene, left: dict, right: dict, shown: list | None = None, upto: list | None = None,
                cues: list | None = None, words: list | None = None, dim: list | None = None,
                duration: float | None = None):
    """Two matched cards, one above the other at full width, that fill in over several screens (e.g. tall vs flat
    structures). left/right = {"title", "items": [text or [text, kind]], "color"}; "left" is the upper card.
    Elements of a side are its title, then its items. shown = [left, right] elements already on screen when the
    scene starts (drawn at once); upto = how many are on screen when it ends (default: all). New elements appear in
    order, upper card first, each when the voice says its cue word (cues: one per new element; None = straight
    after the one before). Each card keeps the size of its full contents on every screen, so nothing moves between
    screens. A card with nothing shown yet waits as an empty outline. dim = ["right"] fades that card (a separate
    topic, e.g. the market). Both headings and items use one size each, as in two_column."""
    sides = [left, right]
    shown = list(shown or [0, 0])
    upto = list(upto or [1 + len(left.get("items", [])), 1 + len(right.get("items", []))])
    card_w = CONTENT_W
    room = card_w - 0.6
    cols = VGroup()
    for s in sides:
        col = s.get("color", TEAL)
        head = txt(_wrap_to(s["title"], room, BODY_SIZE, ULTRABOLD), size=BODY_SIZE, color=col, weight=ULTRABOLD,
                   line_spacing=0.9)
        body = VGroup(*[_item_text(it, room) for it in s.get("items", [])])
        if len(body):
            body.arrange(DOWN, buff=0.15, aligned_edge=LEFT)
        box = panel(card_w, 0.3 + head.height + (0.2 + body.height if len(body) else 0) + 0.3, stroke=col)
        head.move_to(box.get_corner(UL) + RIGHT * 0.3 + DOWN * 0.3, aligned_edge=UL)
        if len(body):
            body.move_to(box.get_corner(UL) + RIGHT * 0.3 + DOWN * (0.5 + head.height), aligned_edge=UL)
        cols.add(VGroup(box, head, body))
    cols.arrange(DOWN, buff=0.3).set_x(0)
    centre_y(cols)
    elems = [[c[1]] + list(c[2]) for c in cols]
    for k in range(2):
        if upto[k] == 0:   # nothing on this card yet: an empty outline keeps the screen balanced
            scene.add(cols[k][0].copy().set_fill(BG, opacity=1).set_stroke(opacity=0.35))
        elif shown[k] > 0:
            scene.add(cols[k][0], *elems[k][:shown[k]])
        if dim and ("left", "right")[k] in dim:
            cols[k].set_opacity(0.45)
            cols[k][0].set_fill(SURFACE, opacity=1)
    new = [(k, i) for k in range(2) for i in range(shown[k], upto[k])]
    times = _cue_times(cues, words) if cues else None
    for n, (k, i) in enumerate(new):
        t = times[n] if times else None
        if t is not None and t - now(scene) > 1 / 30:
            scene.wait(t - now(scene))
        anims = [FadeIn(elems[k][i], shift=UP * 0.15)]
        if i == 0 and shown[k] == 0:
            anims.insert(0, FadeIn(cols[k][0]))
        scene.play(*anims, run_time=0.45)
    scene.pad_to(duration)


def focus_list(scene, items: list, heading: str | None = None, upto: int | None = None, shown: int = 0,
               highlight: int | None = None, subs: list | None = None, subs_upto: list | None = None,
               subs_shown: list | None = None, cues: list | None = None, words: list | None = None,
               duration: float | None = None):
    """A short list built over several screens, the item being spoken lit in amber and the earlier ones dimmed.
    items: up to four short points; upto = items on screen at the end; shown = items already there at the start.
    highlight = the lit item (from 1). subs: for each item, None or lines shown under it at the note size; a line
    may be {"flow": ["Job", "Job", "Customer"]}, drawn as words joined by arrows. subs_upto / subs_shown: how many
    of each item's sub-lines are on screen at the end / at the start. The layout keeps room for every item and
    sub-line on every screen, so nothing moves. cues: one per new item, then one per new sub-line."""
    n = len(items)
    upto = n if upto is None else upto
    subs = subs or [None] * n
    subs_upto = subs_upto or [len(s or []) for s in subs]
    subs_shown = subs_shown or [0] * n
    room = CONTENT_W - 0.6
    rows, sublines = VGroup(), []
    for i, item in enumerate(items, 1):
        lit = highlight == i
        col = AMBER if lit else TEXT
        dot = Dot(radius=0.13, color=AMBER if lit else TEAL)
        label = txt(_wrap_to(item, room - 0.4, BODY_SIZE, BOLD), size=BODY_SIZE, color=col, weight=BOLD, line_spacing=0.9)
        head = VGroup(dot, label).arrange(RIGHT, buff=0.35, aligned_edge=UP)
        dot.shift(DOWN * 0.14)
        sl = []
        for s in subs[i - 1] or []:
            if isinstance(s, dict) and "flow" in s:
                parts = [txt(w, size=NOTE_SIZE, color=MUTED, weight=BOLD) for w in s["flow"]]
                g = VGroup()
                for k, p in enumerate(parts):
                    if k:
                        g.add(Arrow(LEFT * 0.3, RIGHT * 0.3, buff=0, color=TEAL, stroke_width=5,
                                    max_tip_length_to_length_ratio=0.35))
                    g.add(p)
                g.arrange(RIGHT, buff=0.15)
            else:
                g = txt(_wrap_to(s, room - 0.5, NOTE_SIZE, MEDIUM), size=NOTE_SIZE, color=MUTED, weight=MEDIUM,
                        line_spacing=0.9)
            sl.append(g)
        sublines.append(sl)
        block = VGroup(head, *sl).arrange(DOWN, buff=0.25, aligned_edge=LEFT)
        for g in sl:
            g.shift(RIGHT * 0.48)
        rows.add(block)
    rows.arrange(DOWN, buff=0.6, aligned_edge=LEFT)
    h = txt(_wrap_to(heading, CONTENT_W, HEAD_SIZE, ULTRABOLD), size=HEAD_SIZE, weight=ULTRABOLD,
            line_spacing=0.9) if heading else None
    group = VGroup(h, rows).arrange(DOWN, buff=0.7, aligned_edge=LEFT) if h else VGroup(rows)
    body_left(centre_y(group))
    for i, block in enumerate(rows, 1):
        if highlight and i != highlight:
            block[0].set_opacity(0.5)
    if h:
        (scene.add(h) if shown else scene.play(FadeIn(h, shift=UP * 0.2), run_time=0.4))
    for i in range(min(shown, upto)):
        scene.add(rows[i][0], *sublines[i][:subs_shown[i]])
    new = [rows[i][0] for i in range(shown, upto)]
    new += [sublines[i][j] for i in range(upto) for j in range(subs_shown[i] if i < shown else 0, subs_upto[i] or 0)]
    if upto < n:   # room is kept for the items still to come, so nothing moves between screens
        scene.layout_skip = {"unbalanced"}
    times = _cue_times(cues, words) if cues else None
    for k, m in enumerate(new):
        t = times[k] if times else None
        if t is not None and t - now(scene) > 1 / 30:
            scene.wait(t - now(scene))
        scene.play(FadeIn(m, shift=RIGHT * 0.25), run_time=0.45)
    scene.pad_to(duration)


def job_ladder(scene, gap_label: str = "How much more", joined: bool = False, label: str = "Pay structure",
               box_label: str = "Job", cue: str | None = None, words: list | None = None, duration: float | None = None,
               color: str = INDIGO):
    """Three plain job boxes at rising heights with the gap between each marked (no names, no figures).
    joined=True starts with them drawn and joins them into one ladder under `label` (the pay structure).
    cue: the narration word on which the gap marks appear (first screen)."""
    w, hgt = 3.0, 1.05
    xs, ys = [-2.3, -1.65, -1.0], [-2.3, -0.1, 2.1]
    boxes = VGroup(*[VGroup(panel(w, hgt, stroke=color), txt(box_label, size=BODY_SIZE, weight=BOLD)).move_to([x, y, 0])
                     for x, y in zip(xs, ys)])
    for b in boxes:
        b[1].move_to(b[0])
    ax = 0.95
    gaps = VGroup()
    for i in range(2):
        lo, hi = boxes[i][0], boxes[i + 1][0]
        y0, y1 = lo.get_top()[1], hi.get_bottom()[1]
        d0 = DashedLine([lo.get_right()[0] - 0.3, y0, 0], [ax + 0.2, y0, 0], color=MUTED, stroke_width=3, dash_length=0.1)
        d1 = DashedLine([hi.get_right()[0] - 0.3, y1, 0], [ax + 0.2, y1, 0], color=MUTED, stroke_width=3, dash_length=0.1)
        arr = DoubleArrow([ax, y0, 0], [ax, y1, 0], buff=0, color=AMBER, stroke_width=6, tip_length=0.22)
        lab = txt(_wrap_to(gap_label, GRID_RIGHT - ax - 0.45, NOTE_SIZE, BOLD), size=NOTE_SIZE, color=AMBER, weight=BOLD,
                  line_spacing=0.9).next_to(arr, RIGHT, buff=0.25)
        gaps.add(VGroup(d0, d1, arr, lab))
    group = VGroup(boxes, gaps)
    head = None
    if joined:
        head = txt(label, size=HEAD_SIZE, color=color, weight=ULTRABOLD)
        group.add(head)
        head.next_to(VGroup(boxes, gaps), UP, buff=0.6).align_to(boxes, LEFT)
    centre_y(group)
    if joined:
        scene.add(boxes, gaps)
        spine = Line(boxes[0][0].get_center(), boxes[2][0].get_center(), color=color, stroke_width=12)
        rail = VMobject(color=color, stroke_width=12).set_points_as_corners([b[0].get_left() + LEFT * 0.25 for b in boxes])
        rail2 = VMobject(color=color, stroke_width=12).set_points_as_corners([b[0].get_right() + RIGHT * 0.05 + LEFT * 0.3 * 0
                                                                             for b in boxes])
        scene.bring_to_back(spine)
        scene.play(Create(rail), Create(rail2), Create(spine), run_time=0.8)
        scene.bring_to_back(spine)
        scene.play(FadeIn(head, shift=DOWN * 0.2), *[b[0].animate.set_stroke(color, width=5) for b in boxes], run_time=0.5)
    else:
        scene.play(LaggedStart(*[FadeIn(b, shift=UP * 0.3) for b in boxes], lag_ratio=0.3), run_time=1.0)
        t = (_cue_times([cue], words) or [None])[0] if cue else None
        if t is not None and t - now(scene) > 1 / 30:
            scene.wait(t - now(scene))
        scene.play(LaggedStart(*[FadeIn(g) for g in gaps], lag_ratio=0.4), run_time=0.8)
    scene.pad_to(duration)


# ----------------------------------------------------------------------------- Module 3.5 screens (29 Dec 2026)
def _wait_cue(scene, word, words):
    """Wait until the voice says `word` (matched after the scene's earlier cues), if it is still to come."""
    t = (_cue_times([word], words) or [None])[0] if word else None
    if t is not None and t - now(scene) > 1 / 30:
        scene.wait(t - now(scene))


def hook_rise(scene, question: str, rise_label: str, still_label: str, rise_cue: str | None = None,
              light_cue: str | None = None, words: list | None = None, duration: float | None = None):
    """An opening hook: the question in a card, full size from the first frame. Under it, an arrow marked
    rise_label rises (as the voice says rise_cue) while a box marked still_label stays level beside it; the
    box lights amber as the voice says light_cue."""
    w = wrap(question, 15)
    lines = w.split("\n")
    if len(lines) <= 2 and (len(lines) == 1 or " " in lines[-1]):
        q = txt(w, size=HEAD_SIZE, weight=ULTRABOLD, line_spacing=0.9)
    else:
        q = txt(wrap(question, 20), size=BODY_SIZE, weight=ULTRABOLD, line_spacing=0.9)
    card = panel(CONTENT_W, q.height + 1.0, stroke=AMBER)
    qg = VGroup(card, q.move_to(card))
    half = CONTENT_W / 2 - 0.2
    st = txt(_wrap_to(still_label, half - 0.7, BODY_SIZE, BOLD), size=BODY_SIZE, weight=BOLD, line_spacing=0.9)
    box = panel(half, st.height + 0.8, stroke=BORDER)
    still = VGroup(box, st.move_to(box))
    base_y = 0.0
    arrow = Arrow([0, 0, 0], [0, 2.6, 0], buff=0, color=GREEN, stroke_width=12, max_tip_length_to_length_ratio=0.18)
    rl = txt(rise_label, size=BODY_SIZE, color=GREEN, weight=ULTRABOLD)
    rise = VGroup(arrow, rl)
    rl.next_to(arrow, DOWN, buff=0.25)
    rise.move_to([-CONTENT_W / 4, base_y, 0])
    still.move_to([CONTENT_W / 4, 0, 0]).align_to(arrow, DOWN)
    lower = VGroup(rise, still)
    g = VGroup(qg, lower).arrange(DOWN, buff=0.8)
    rise.set_x(-CONTENT_W / 4)
    still.set_x(CONTENT_W / 4).align_to(arrow, DOWN)
    g.set_x(0)
    centre_y(g)
    scene.add(qg)
    _wait_cue(scene, rise_cue, words)
    scene.play(GrowArrow(arrow), FadeIn(rl, shift=UP * 0.2), FadeIn(still), run_time=0.9)
    if light_cue:
        _wait_cue(scene, light_cue, words)
        scene.play(box.animate.set_stroke(AMBER, width=5), st.animate.set_color(AMBER), run_time=0.4)
    scene.pad_to(duration)


def split_tree(scene, top: str, parts: list, cues: list | None = None, words: list | None = None,
               lit: int | None = None, lit_cue: str | None = None, top_light: list | None = None,
               duration: float | None = None):
    """One thing split into its parts (10. Breakup, for words, not money): a card on top, and under it one card for
    each part, joined to it by a line, each appearing as the voice says its cue word. top_light = [phrase, cue]:
    a phrase of the top card turns amber on its cue. lit (from 1) with lit_cue: that part lights amber and the
    others dim, as the voice says lit_cue."""
    tt = txt(_wrap_to(top, CONTENT_W - 0.8, BODY_SIZE, ULTRABOLD), size=BODY_SIZE, weight=ULTRABOLD, line_spacing=0.9)
    topc = VGroup(panel(CONTENT_W, tt.height + 0.8, stroke=INDIGO), tt)
    tt.move_to(topc[0])
    indent = 0.9
    kids = VGroup()
    for p in parts:
        t = txt(_wrap_to(p, CONTENT_W - indent - 0.8, BODY_SIZE, BOLD), size=BODY_SIZE, weight=BOLD, line_spacing=0.9)
        b = panel(CONTENT_W - indent, t.height + 0.55, stroke=TEAL)
        t.move_to(b).align_to(b, LEFT).shift(RIGHT * 0.35)
        kids.add(VGroup(b, t))
    kids.arrange(DOWN, buff=0.3)
    group = VGroup(topc, kids).arrange(DOWN, buff=0.45)
    kids.align_to(topc, RIGHT)
    group.set_x(0)
    centre_y(group)
    spine_x = topc[0].get_left()[0] + indent / 2
    spine = Line([spine_x, topc[0].get_bottom()[1], 0], [spine_x, kids[-1].get_center()[1], 0], color=MUTED, stroke_width=5)
    ticks = [Line([spine_x, k.get_center()[1], 0], [k[0].get_left()[0], k.get_center()[1], 0], color=MUTED, stroke_width=5)
             for k in kids]
    scene.play(FadeIn(topc, shift=DOWN * 0.2), run_time=0.5)
    times = _cue_times(cues, words) if cues else None
    if top_light:
        phrase, cue_word = top_light
        key = "".join(phrase.split())
        flat = "".join(tt.text.split())
        i = flat.lower().find(key.lower())
        if i < 0:
            raise ValueError(f"split_tree: '{phrase}' is not in the top card")
        _wait_cue(scene, cue_word, words)
        scene.play(VGroup(*tt.submobjects[i:i + len(key)]).animate.set_color(AMBER), run_time=0.3)
    seg_from = topc[0].get_bottom()[1]
    for k, kid in enumerate(kids):
        t = times[k] if times else None
        if t is not None and t - now(scene) > 1 / 30:
            scene.wait(t - now(scene))
        seg = Line([spine_x, seg_from, 0], [spine_x, kid.get_center()[1], 0], color=MUTED, stroke_width=5)
        seg_from = kid.get_center()[1]
        scene.play(Create(seg), Create(ticks[k]), FadeIn(kid, shift=RIGHT * 0.2), run_time=0.4)
    if lit:
        _wait_cue(scene, lit_cue, words)
        k = lit - 1
        others = [kids[i] for i in range(len(kids)) if i != k]
        scene.play(kids[k][0].animate.set_stroke(AMBER, width=5), kids[k][1].animate.set_color(AMBER),
                   *[o[1].animate.set_opacity(0.35) for o in others],
                   *[o[0].animate.set_stroke(opacity=0.35) for o in others], run_time=0.4)
    scene.pad_to(duration)


def degree_scale(scene, heading: str, count: int, lit: int, label: str, note: str, step_cue: str | None = None,
                 note_cue: str | None = None, words: list | None = None, duration: float | None = None):
    """A factor's degrees as numbered steps rising left to right (1 lowest). As the voice says step_cue, the light
    climbs the steps from 1 and stops on `lit`; as it says note_cue, the label (e.g. "Degree 3 of 5:") and the
    note under it appear. The same layout serves every factor; only the heading, count, lit step and note change."""
    h = txt(_wrap_to(heading, CONTENT_W, BODY_SIZE, ULTRABOLD), size=BODY_SIZE, weight=ULTRABOLD, line_spacing=0.9)
    w, gap, rise_h, base_h = 1.3, 0.25, 0.38, 0.95
    steps_ = VGroup()
    for i in range(1, count + 1):
        b = Rectangle(width=w, height=base_h + rise_h * (i - 1), fill_color=SURFACE, fill_opacity=1, stroke_color=BORDER,
                      stroke_width=4)
        n = txt(str(i), size=BODY_SIZE, color=MUTED, weight=ULTRABOLD)
        steps_.add(VGroup(b, n))
    steps_.arrange(RIGHT, buff=gap, aligned_edge=DOWN)
    for s in steps_:
        s[1].move_to(s[0].get_top() + DOWN * 0.45)
    lab = txt(label, size=BODY_SIZE, color=AMBER, weight=ULTRABOLD)
    nt = txt(_wrap_to(note, CONTENT_W, BODY_SIZE, MEDIUM), size=BODY_SIZE, weight=MEDIUM, line_spacing=0.9)
    below = VGroup(lab, nt).arrange(DOWN, buff=0.2, aligned_edge=LEFT)
    group = VGroup(h, steps_, below).arrange(DOWN, buff=0.6)
    h.set_x(0)
    steps_.set_x(0)
    below.set_x(0)
    centre_y(group)
    scene.play(FadeIn(h, shift=UP * 0.2), LaggedStart(*[FadeIn(s, shift=UP * 0.15) for s in steps_], lag_ratio=0.15),
               run_time=0.7)
    _wait_cue(scene, step_cue, words)
    for i in range(lit):
        s = steps_[i]
        anims = [s[0].animate.set_fill(AMBER, opacity=1).set_stroke(AMBER), s[1].animate.set_color(BG)]
        if i:
            p = steps_[i - 1]
            anims += [p[0].animate.set_fill(SURFACE, opacity=1).set_stroke(BORDER), p[1].animate.set_color(MUTED)]
        scene.play(*anims, run_time=0.3)
    _wait_cue(scene, note_cue, words)
    scene.play(FadeIn(lab, shift=UP * 0.15), FadeIn(nt, shift=UP * 0.15), run_time=0.45)
    scene.pad_to(duration)


def score_this(scene, left_title: str, left_line: str, right_title: str, right_line: str, right_cue: str | None = None,
               tick_cue: str | None = None, words: list | None = None, duration: float | None = None):
    """6. Two columns, one lit and one dimmed: the left card lit green, its green tick appearing in its top right
    corner as the voice says tick_cue (what to do); then the right card dimmed, as the voice says right_cue (what
    is not part of it). Both cards use one heading size and one text size, and their headings wrap to the same
    number of lines."""
    card_w = CONTENT_W / 2 - 0.15
    pad = 0.22
    room = card_w - 2 * pad

    def head(s, n=None):
        if n is None:
            return _wrap_to(s, room, BODY_SIZE, ULTRABOLD)
        ws = s.split()
        k = max(1, -(-len(ws) // n))
        return "\n".join(" ".join(ws[i:i + k]) for i in range(0, len(ws), k))

    lh_s, rh_s = head(left_title), head(right_title)
    n = max(lh_s.count("\n"), rh_s.count("\n")) + 1
    if lh_s.count("\n") + 1 < n:
        lh_s = head(left_title, n)
    if rh_s.count("\n") + 1 < n:
        rh_s = head(right_title, n)
    lh = txt(lh_s, size=BODY_SIZE, color=GREEN, weight=ULTRABOLD, line_spacing=0.9)
    rh = txt(rh_s, size=BODY_SIZE, color=MUTED, weight=ULTRABOLD, line_spacing=0.9)
    ll = txt(_wrap_to(left_line, room, BODY_SIZE, BOLD), size=BODY_SIZE, color=GREEN, weight=BOLD, line_spacing=0.9)
    rl = txt(_wrap_to(right_line, room, BODY_SIZE, MEDIUM), size=BODY_SIZE, weight=MEDIUM, line_spacing=0.9)
    head_h = max(lh.height, rh.height)
    box_h = 0.45 + head_h + 0.45 + max(ll.height, rl.height) + 0.5
    cols = VGroup()
    for hd, body, col in ((lh, ll, GREEN), (rh, rl, BORDER)):
        box = panel(card_w, box_h, stroke=col)
        if col == GREEN:
            box.set_stroke(width=5)
        hd.move_to(box.get_corner(UL) + RIGHT * pad + DOWN * 0.45, aligned_edge=UL)
        body.move_to(box.get_corner(UL) + RIGHT * pad + DOWN * (0.9 + head_h), aligned_edge=UL)
        cols.add(VGroup(box, hd, body))
    cols.arrange(RIGHT, buff=0.3, aligned_edge=UP).set_x(0)
    centre_y(cols)
    tick = _icon("ok", 0.6).move_to(cols[0][0].get_corner(UR) + LEFT * 0.55 + DOWN * 0.55)
    scene.play(FadeIn(cols[0], shift=RIGHT * 0.3), run_time=0.5)
    _wait_cue(scene, tick_cue, words)
    scene.play(FadeIn(tick, scale=0.6), run_time=0.3)
    _wait_cue(scene, right_cue, words)
    cols[1][1].set_opacity(0.5)
    cols[1][2].set_opacity(0.5)
    scene.play(FadeIn(cols[1], shift=LEFT * 0.3), run_time=0.5)
    scene.pad_to(duration)
