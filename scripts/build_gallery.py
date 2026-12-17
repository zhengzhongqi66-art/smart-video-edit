"""Render a deterministic contact sheet per category from the built-in samples.

No creator project, decoded customer media, network call or external model.
"""
from pathlib import Path
import math
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT)]

from PIL import Image
from components import canvas, shotlib
from components.shotpaint import paint_shot
from motion import atmosphere

ACCENT = "#bcfa67"
BG = "#0b101c"
W, H = 1920, 1080


def thumbnail(item):
    seg = shotlib.segment(item["id"], fps=24, demo=True)
    n = seg["frames"]
    when = 0.49 if item["category"] == "transition" else 0.66
    plate = atmosphere(W, H, seg["bg"], ACCENT).copy()
    paint_shot(plate, seg["layers"][-1], round(when * (n-1)), n, ACCENT, None)
    # Crop demo-only clock rails. Retain the original, undistorted frame geometry.
    return plate.crop((0, 80, W, H-80)).resize((480, 230), Image.Resampling.LANCZOS)


def build():
    out = ROOT / "showcase" / "shots"
    out.mkdir(parents=True, exist_ok=True)
    for cat in shotlib.categories():
        records = shotlib.catalog(category=cat["id"])
        columns = 3
        sheet = Image.new("RGB", (columns*500+20, math.ceil(len(records)/columns)*308+20), BG)
        for j, item in enumerate(records):
            x, y = 20+j%columns*500, 20+j//columns*308
            sheet.paste(thumbnail(item), (x, y))
            canvas.text(sheet, f'{item["number"]:03d}', x+3, y+259, 25, ACCENT, 840)
            canvas.text(sheet, item["label"], x+80, y+259, 25, "#f4f6ff", 650, limit=390)
        file = out / (cat["id"] + ".jpg")
        sheet.save(file, quality=90, optimize=True)
        print(file.name, len(records), flush=True)


if __name__ == "__main__":
    build()
