r"""
pipeline/cover.py - a designed cover (thumbnail) in the style of popular reels covers.

Layers, back to front: the room behind the speaker, blurred, darkened and tinted; a strong colour glow
behind the head; a soft rim light around the person; the person cut out (brightened, crisper); then
huge condensed two-line text - a white line and a yellow-to-orange gradient line, both with thick
outlines and a drop shadow - and an optional small chip. Main text stays inside the centre 1080x1440
so Instagram's 3:4 grid crop keeps it. finish.py also shows the cover as the first half-second.

The cut-out (person with a transparent background) is made first with the talking-head kit's rembg
(BiRefNet portrait, MIT): see cut_person() - it runs in the kit's Python, which has rembg.

Settings in <video>/cover.json:
  {"frame": 63.0, "source": "recording/take2.mp4", "glow": "TEAL", "tint": "#0b3b3a",
   "lines": ["HIGHER CTC", "≠ MORE SALARY"], "chip": "21 LPA vs 18 LPA", "out": "final/cover.png"}
"variants": [ {...}, {...} ] makes several covers from the same file (each overrides the top level).

Usage: .venv\Scripts\python.exe pipeline\cover.py videos\003-slug                       # draft covers
       .venv\Scripts\python.exe pipeline\cover.py videos\003-slug --import <image>      # owner's final cover
See brand/thumbnail_guide.md for what a strong cover has and how we make them.
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageEnhance, ImageFilter, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from brand import tokens  # noqa: E402
from pipeline.common import ROOT, ffmpeg_exe, log, rel, video_dir  # noqa: E402

W, H = 1080, 1920
KIT = ROOT / "tools" / "aigent-talking-head"
DISPLAY = KIT / "kit" / "fonts" / "Anton-Regular.ttf"          # SIL OFL, tall condensed display face
SYMBOL = tokens.FONT_DIR / "PlusJakartaSans-ExtraBold.ttf"      # for glyphs Anton lacks (e.g. the not-equal sign)
CUT_SCRIPT = """
import sys
from rembg import new_session, remove
from PIL import Image
s = new_session("birefnet-portrait")
remove(Image.open(sys.argv[1]).convert("RGB"), session=s).save(sys.argv[2])
"""


def colour(v: str) -> tuple[int, int, int]:
    v = getattr(tokens, v, v)
    return tuple(int(v[i:i + 2], 16) for i in (1, 3, 5))


def grab_frame(src: Path, t: float, out: Path) -> None:
    subprocess.run([ffmpeg_exe(), "-v", "error", "-y", "-ss", str(t), "-i", str(src), "-frames:v", "1", str(out)],
                   check=True)


def cut_person(frame: Path, out: Path) -> None:
    py = KIT / ".venv" / "Scripts" / "python.exe"
    subprocess.run([str(py), "-c", CUT_SCRIPT, str(frame), str(out)], check=True)


def radial(size, centre, radius, rgb, strength=1.0) -> Image.Image:
    yy, xx = np.mgrid[0:size[1], 0:size[0]]
    d = np.sqrt((xx - centre[0]) ** 2 + (yy - centre[1]) ** 2) / radius
    a = np.clip(1 - d, 0, 1) ** 1.6 * strength
    img = np.zeros((size[1], size[0], 4), dtype=np.uint8)
    img[..., :3] = rgb
    img[..., 3] = (a * 255).astype(np.uint8)
    return Image.fromarray(img, "RGBA")


def font_for(ch: str, size: int) -> ImageFont.FreeTypeFont:
    f = ImageFont.truetype(str(DISPLAY), size)
    if ch == "≠":
        return f  # drawn by hand in text_layer

    missing = bytes(f.getmask("\U000F0000"))
    return f if bytes(f.getmask(ch)) != missing else ImageFont.truetype(str(SYMBOL), int(size * 0.82))


def text_layer(line: str, size: int, fill, stroke_rgb, stroke: int, max_w: int) -> Image.Image:
    """One line of display text as an RGBA image: per-glyph font fallback, outline, gradient or flat fill."""
    while True:
        glyphs = [(ch, font_for(ch, size)) for ch in line]
        widths = [size * 0.6 if ch == "≠" else f.getlength(ch) for ch, f in glyphs]
        if sum(widths) + 2 * stroke <= max_w or size < 60:
            break
        size -= 6
    tw, th = int(sum(widths) + 2 * stroke + 20), int(size * 1.3 + 2 * stroke)
    mask = Image.new("L", (tw, th), 0)
    edge = Image.new("L", (tw, th), 0)
    dm, de = ImageDraw.Draw(mask), ImageDraw.Draw(edge)
    x = stroke + 10
    base = int(size * 1.05) + stroke
    for (ch, f), w in zip(glyphs, widths):
        if ch == "≠":  # not-equal, drawn by hand: display faces lack it or draw it thin and narrow
            cap = -f.getbbox("H", anchor="ls")[1]
            mid, gap, bar = base - cap / 2, cap * 0.17, max(8, int(cap * 0.13))
            gx0, gx1 = x + w * 0.08, x + w * 0.86
            for yb in (mid - gap, mid + gap):
                for d, extra in ((de, stroke), (dm, 0)):
                    d.rectangle([gx0 - extra, yb - bar / 2 - extra, gx1 + extra, yb + bar / 2 + extra], fill=255)
            slash = [(gx0 + (gx1 - gx0) * 0.22, mid + cap * 0.42), (gx0 + (gx1 - gx0) * 0.78, mid - cap * 0.42)]
            de.line(slash, fill=255, width=bar + 2 * stroke)
            dm.line(slash, fill=255, width=bar)
        else:
            de.text((x, base), ch, font=f, fill=255, anchor="ls", stroke_width=stroke, stroke_fill=255)
            dm.text((x, base), ch, font=f, fill=255, anchor="ls")
        x += w
    if isinstance(fill, tuple) and isinstance(fill[0], tuple):  # vertical gradient (top colour, bottom colour)
        top, bottom = np.array(fill[0], float), np.array(fill[1], float)
        rows = np.linspace(0, 1, th)[:, None]
        grad = (top + (bottom - top) * rows[..., None]).repeat(tw, axis=1).astype(np.uint8)
        face = Image.fromarray(grad, "RGB")
    else:
        face = Image.new("RGB", (tw, th), fill)
    out = Image.new("RGBA", (tw, th), stroke_rgb + (0,))
    out.putalpha(edge)
    out.paste(face, (0, 0), mask)
    return out.crop(out.getbbox())


def shadowed(layer: Image.Image, offset=(0, 14), blur=10, alpha=170) -> Image.Image:
    pad = blur * 3 + max(offset)
    canvas = Image.new("RGBA", (layer.width + 2 * pad, layer.height + 2 * pad), (0, 0, 0, 0))
    sh = Image.new("RGBA", layer.size, (0, 0, 0, 0))
    sh.putalpha(layer.getchannel("A").point(lambda a: a * alpha // 255))
    canvas.alpha_composite(sh.filter(ImageFilter.GaussianBlur(blur)) if False else sh, (pad + offset[0], pad + offset[1]))
    canvas = canvas.filter(ImageFilter.GaussianBlur(blur))
    canvas.alpha_composite(layer, (pad, pad))
    return canvas


def make_cover(vdir: Path, cfg: dict) -> Path:
    work = vdir / "work"
    t = float(cfg["frame"])
    frame = work / f"cover_src_{t}.png"
    cut = work / f"cover_cut_{t}.png"
    if not frame.exists():
        grab_frame(vdir / cfg.get("source", "recording/take1.mp4"), t, frame)
    if not cut.exists():
        cut_person(frame, cut)
    room = Image.open(frame).convert("RGB").resize((W, H))
    person = Image.open(cut).convert("RGBA").resize((W, H))

    glow_rgb, tint_rgb = colour(cfg.get("glow", "TEAL")), colour(cfg.get("tint", "#0b2a3a"))
    bg = room.filter(ImageFilter.GaussianBlur(28))
    bg = Image.blend(ImageEnhance.Brightness(bg).enhance(0.45), Image.new("RGB", (W, H), tint_rgb), 0.55).convert("RGBA")
    bg.alpha_composite(radial((W, H), (540, 560), 760, glow_rgb, 0.85))
    bg.alpha_composite(radial((W, H), (540, 420), 380, (255, 255, 255), 0.25))

    # person: a little larger, brighter and crisper; rim light from its own outline
    scale = float(cfg.get("person_scale", 1.12))
    pw, ph = int(W * scale), int(H * scale)
    p = person.resize((pw, ph), Image.LANCZOS)
    rgb = ImageEnhance.Contrast(ImageEnhance.Brightness(p.convert("RGB")).enhance(1.12)).enhance(1.12)
    rgb = ImageEnhance.Color(rgb).enhance(1.1).filter(ImageFilter.UnsharpMask(radius=2, percent=80, threshold=2))
    alpha = p.getchannel("A")
    p = rgb.convert("RGBA")
    p.putalpha(alpha)
    px, py = (W - pw) // 2, int(cfg.get("person_y", 120))
    rim_mask = alpha.filter(ImageFilter.MaxFilter(17)).filter(ImageFilter.GaussianBlur(14))
    rim = Image.new("RGBA", (pw, ph), tuple(min(255, c + 90) for c in glow_rgb) + (0,))
    rim.putalpha(rim_mask.point(lambda a: a * 210 // 255))
    bg.alpha_composite(rim, (px, py))
    bg.alpha_composite(p, (px, py))

    # vignette at the bottom so the text block reads
    shade = np.zeros((H, W, 4), dtype=np.uint8)
    shade[..., 3] = (np.clip((np.arange(H) - 1000) / 700, 0, 1) ** 1.3 * 200).astype(np.uint8)[:, None]
    bg.alpha_composite(Image.fromarray(shade, "RGBA"))

    lines = cfg["lines"]
    l1 = shadowed(text_layer(lines[0], 200, (255, 255, 255), (10, 10, 18), 10, 980))
    l2 = shadowed(text_layer(lines[1], 230, ((255, 226, 70), (255, 132, 0)), (28, 12, 0), 12, 1000))
    y = int(cfg.get("text_y", 1150))
    bg.alpha_composite(l1, ((W - l1.width) // 2, y))
    bg.alpha_composite(l2, ((W - l2.width) // 2, y + l1.height - 70))
    if cfg.get("chip"):
        f = ImageFont.truetype(str(SYMBOL), 50)
        box = f.getbbox(cfg["chip"])
        cw, ch = box[2] - box[0] + 70, 92
        x0, y0 = (W - cw) // 2, y - ch + 10
        d = ImageDraw.Draw(bg)
        d.rounded_rectangle([x0, y0, x0 + cw, y0 + ch], radius=46, fill=glow_rgb)
        d.text((x0 + 35 - box[0], y0 + (ch - (box[3] - box[1])) / 2 - box[1]), cfg["chip"], font=f, fill=tokens.BG)

    out = vdir / cfg.get("out", "final/cover.png")
    out.parent.mkdir(exist_ok=True)
    bg.convert("RGB").save(out)
    return out


MARK_SCRIPT = """
import sys, cv2, numpy as np
im = cv2.imread(sys.argv[1], cv2.IMREAD_COLOR)
h, w = im.shape[:2]
x0, y0 = int(w * 0.80), int(h * 0.88)          # the image tool's mark sits in the bottom-right corner
roi = im[y0:, x0:].astype(int)
grey = (roi.min(axis=2) > 115) & ((roi.max(axis=2) - roi.min(axis=2)) < 28)
mask = np.zeros((h, w), np.uint8)
mask[y0:, x0:][grey] = 255
mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((3, 3), np.uint8))
mask = cv2.dilate(mask, np.ones((9, 9), np.uint8))
print(int((mask > 0).sum()))
cv2.imwrite(sys.argv[2], cv2.inpaint(im, mask, 11, cv2.INPAINT_TELEA) if mask.any() else im)
"""


def import_cover(vdir: Path, src: Path) -> Path:
    """An externally designed cover: remove the image tool's corner mark, fit 1080x1920, save final/cover.png."""
    work = vdir / "work"
    work.mkdir(exist_ok=True)
    clean = work / "cover_import_clean.png"
    py = KIT / ".venv" / "Scripts" / "python.exe"
    r = subprocess.run([str(py), "-c", MARK_SCRIPT, str(src), str(clean)], capture_output=True, text=True, check=True)
    log(f"corner mark pixels filled: {r.stdout.strip()}")
    im = Image.open(clean).convert("RGB")
    scale = max(W / im.width, H / im.height)
    im = im.resize((round(im.width * scale), round(im.height * scale)), Image.LANCZOS)
    left, top = (im.width - W) // 2, (im.height - H) // 2
    out = vdir / "final" / "cover.png"
    out.parent.mkdir(exist_ok=True)
    im.crop((left, top, left + W, top + H)).save(out)
    return out


if __name__ == "__main__":
    vdir = video_dir(sys.argv[1])
    if len(sys.argv) > 3 and sys.argv[2] == "--import":
        log(f"Cover: {rel(import_cover(vdir, Path(sys.argv[3])))}")
        sys.exit(0)
    base = json.loads((vdir / "cover.json").read_text(encoding="utf-8"))
    for v in base.pop("variants", None) or [{}]:
        log(f"Cover: {rel(make_cover(vdir, {**base, **v}))}")
