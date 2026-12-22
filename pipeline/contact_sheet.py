r"""
pipeline/contact_sheet.py - one image with every screen of a video, for a quick review.

Takes the last frame of each rendered scene (when all its text is on screen), saves them as
renders/stills/00-cover.png, 01.png, ... and lays them out six to a row in final/contact_sheet.png.

Usage:
  python pipeline/contact_sheet.py videos/005 [--final] [--out folder]   (--out also copies stills and sheet there)
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from PIL import Image, ImageDraw, ImageFont

from pipeline.common import ROOT, ffmpeg_exe, load_storyboard, log, rel, video_dir

THUMB_W, THUMB_H, PER_ROW, GAP = 360, 640, 6, 16


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("video")
    ap.add_argument("--final", action="store_true")
    ap.add_argument("--out")
    args = ap.parse_args()
    vdir = video_dir(args.video)
    sb = load_storyboard(vdir)
    quality = "final" if args.final else "draft"
    manifest = json.loads((vdir / "renders" / f"manifest_{quality}.json").read_text(encoding="utf-8"))
    stills = vdir / "renders" / "stills"
    stills.mkdir(parents=True, exist_ok=True)
    names = []
    for i, s in enumerate(sb["scenes"]):
        name = "00-cover.png" if s.get("template") == "cover_card" else f"{i:02d}.png"
        src = ROOT / manifest["scenes"][s["id"]]["file"]
        subprocess.run([ffmpeg_exe(), "-v", "error", "-y", "-sseof", "-0.1", "-i", str(src), "-frames:v", "1",
                        str(stills / name)], check=True)
        names.append(name)
    rows = (len(names) + PER_ROW - 1) // PER_ROW
    sheet = Image.new("RGB", (PER_ROW * THUMB_W + (PER_ROW + 1) * GAP, rows * (THUMB_H + 44) + (rows + 1) * GAP), "#05060d")
    draw = ImageDraw.Draw(sheet)
    try:
        font = ImageFont.truetype(str(ROOT / "assets" / "fonts" / "PlusJakartaSans-Bold.ttf"), 26)
    except OSError:
        font = ImageFont.load_default()
    for k, name in enumerate(names):
        im = Image.open(stills / name).convert("RGB").resize((THUMB_W, THUMB_H))
        x = GAP + (k % PER_ROW) * (THUMB_W + GAP)
        y = GAP + (k // PER_ROW) * (THUMB_H + 44 + GAP)
        draw.text((x, y), name.replace(".png", ""), fill="#a3a7c4", font=font)
        sheet.paste(im, (x, y + 40))
    out = vdir / "final"
    out.mkdir(exist_ok=True)
    sheet.save(out / "contact_sheet.png")
    log(f"Contact sheet: {rel(out / 'contact_sheet.png')} ({len(names)} screens)")
    if args.out:
        dest = Path(args.out)
        dest.mkdir(parents=True, exist_ok=True)
        for name in names:
            shutil.copy2(stills / name, dest / name)
        shutil.copy2(out / "contact_sheet.png", dest / "contact_sheet.png")


if __name__ == "__main__":
    main()
