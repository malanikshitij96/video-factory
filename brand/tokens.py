"""
brand/tokens.py - colours, font, sizes and safe-area numbers for PayWise India videos.

No Manim import here, so the audio, subtitle and assembly scripts can use it too.
"""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FONT_DIR = ROOT / "assets" / "fonts"

# --- Colours: PayWise India dark mode (from the site's app/src/styles.css) ---
BG = "#0f1020"
SURFACE = "#181a2e"
SURFACE_2 = "#20233a"
BORDER = "#2c3050"
TEXT = "#e8e9f5"
MUTED = "#a3a7c4"
TEAL = "#2dd4bf"      # the new rule, mechanics, links
AMBER = "#fbbf24"     # key numbers, employer cost
CORAL = "#f87171"     # the old rule, warnings
INDIGO = "#8b8bff"    # strategy
GREEN = "#34d399"     # good outcomes, net pay
VIOLET = "#b9a2ff"    # outside payroll

# --- Brand text ---
FONT = "Plus Jakarta Sans"
BRAND_NAME = "PayWise India"
BRAND_URL = "paywiseindia.vercel.app"
TAGLINE = "Compensation, wages and payroll in India, end to end."

# --- Frame geometry (vertical): 1080 x 1920 px = 9 x 16 Manim units ---
FRAME_W, FRAME_H = 9.0, 16.0
PX_PER_UNIT = 120
UNSAFE_TOP_PX, UNSAFE_BOTTOM_PX = 250, 400          # where YouTube/Instagram draw their buttons
SAFE_TOP_Y = FRAME_H / 2 - UNSAFE_TOP_PX / PX_PER_UNIT          # 5.92
SAFE_BOTTOM_Y = -FRAME_H / 2 + UNSAFE_BOTTOM_PX / PX_PER_UNIT   # -4.67
SIDE_MARGIN = 0.5
CONTENT_W = FRAME_W - 2 * SIDE_MARGIN                              # 8.0 units wide
CONTENT_TOP_Y = 5.0          # below the corner mark
CONTENT_BOTTOM_Y = -4.2      # no subtitles (rule 11, 21 Dec 2026): content runs down to the bottom safe area

# --- Text sizes (Manim font_size). Calibrated on the smoke-test render. ---
TITLE_SIZE = 64
BODY_SIZE = 44
SMALL_SIZE = 30
NUMBER_SIZE = 110

# --- Layout grid and type scale (22 Dec 2026: every screen uses these; brand/layout_check.py enforces them) ---
HEAD_SIZE = TITLE_SIZE       # headlines
NOTE_SIZE = SMALL_SIZE       # notes and labels; also the smallest text allowed
MIN_TEXT_SIZE = NOTE_SIZE
GRID_LEFT = -FRAME_W / 2 + SIDE_MARGIN      # -4.0: nothing may start left of this
GRID_RIGHT = FRAME_W / 2 - SIDE_MARGIN      # 4.0: nothing may end right of this
BODY_LEFT = GRID_LEFT + 0.2                 # the one left edge for left-aligned body text
LABEL_GAP = 0.5   # space kept free under the PayWise India label
CONTENT_MID_Y = (CONTENT_TOP_Y + CONTENT_BOTTOM_Y) / 2   # 0.4: content blocks are centred on this
MIN_IMAGE_SCALE = 0.5        # a screenshot is shown at no less than half its own pixel size, so it reads on a phone

# --- Burned-in subtitles (pixels; used by pipeline/subtitles.py to write the .ass file) ---
SUB_FONT_PX = 72
SUB_MARGIN_V_PX = 480        # from the bottom edge up to the subtitle block (keeps it out of the unsafe zone)
SUB_MARGIN_SIDE_PX = 80
SUB_MAX_WORDS = 6
SUB_TEXT = TEXT
SUB_OUTLINE = BG
SUB_HIGHLIGHT = AMBER

# --- Timing ---
SCENE_GAP_SEC = 0.3          # breath between scenes, applied to audio and video alike
PAUSE_SEC = 0.5              # silence for each "[pause]" mark inside a scene's spoken words
MAX_STILL_SEC = 3.0          # no screen sits still longer than this: a new screen or a visible movement every 2 to 3 s (28 Dec 2026)
MIN_HOLD_SEC = 1.5           # a waterfall row or a lit route-map stop stays on screen at least this long (23 Dec 2026)
VOICE_WORDS_PER_SEC = 3.0    # reading pace to aim for (Module 1.3 spoke at about 3.0 words a second, pauses left out)
MAX_SLOWDOWN = 0.05         # a line reading faster than that is slowed by at most 5%, so the voice stays natural
FADE_SEC = 0.025             # fade at every cut in the voice, so a cut never clicks or clips a word


def inr(n: float, decimals: int = 0) -> str:
    """Format a number the Indian way with a rupee sign: 140845 -> '₹1,40,845'."""
    n = round(float(n), decimals)
    neg = n < 0
    whole, _, frac = f"{abs(n):.{decimals}f}".partition(".")
    if len(whole) > 3:
        head, tail = whole[:-3], whole[-3:]
        parts = []
        while len(head) > 2:
            parts.insert(0, head[-2:])
            head = head[:-2]
        if head:
            parts.insert(0, head)
        whole = ",".join(parts + [tail])
    out = "₹" + whole + (("." + frac) if decimals else "")
    return ("-" if neg else "") + out
