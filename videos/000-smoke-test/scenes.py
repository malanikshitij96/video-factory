"""Scenes for the pipeline smoke test. One class per storyboard scene, named Scene01, Scene02..."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from brand.brand import *  # noqa
from pipeline.common import load_storyboard

SB = load_storyboard(Path(__file__).parent)
D = {s["id"]: s["duration_sec"] for s in SB["scenes"]}


class Scene01(BrandScene):
    def construct(self):
        title_card(self, "Fixed-term job? Gratuity after one year.", duration=D["scene_01"], t2c={"one year": AMBER})


class Scene02(BrandScene):
    def construct(self):
        big_number(self, 30000, label="Wages ₹26,000 a month, two years served", duration=D["scene_02"])
