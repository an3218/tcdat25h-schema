#!/usr/bin/env python3
"""Ritar app-ikonen (ett litet veckoschema) till static/. Körs bara när ikonen ska ändras."""
from pathlib import Path
from PIL import Image, ImageDraw

OUT = Path(__file__).resolve().parent / "static"
S = 2048  # ritas stort och skalas ned för mjuka kanter

WHITE, GREEN, YELLOW, LINE = "#ffffff", "#336633", "#fed700", "#d6d6d6"
BLOCKS = {  # (fyllning, kant) i samma färger som sidans block
    "g": ("#e4f1e1", "#6f9f69"), "b": ("#e2ecf7", "#6a93bf"),
    "o": ("#fbeedc", "#cf9450"), "y": ("#fff3a6", "#d4b000"),
}
# kolumn (0-4), start, slut (i "timmar" 0-6), färg
LAYOUT = [(0, 0, 2, "g"), (0, 2.2, 4, "g"), (1, 0, 2, "g"), (2, 1, 4, "y"),
          (3, 0, 3, "b"), (3, 3.2, 5.2, "g"), (4, 0, 3, "b"), (4, 3.2, 5.2, "o")]


def draw() -> Image.Image:
    im = Image.new("RGB", (S, S), WHITE)
    d = ImageDraw.Draw(im)
    # Rubrikband och gul linje, som sidans sidhuvud
    d.rectangle([0, 0, S, int(S * 0.25)], fill=GREEN)
    d.rectangle([0, int(S * 0.25), S, int(S * 0.27)], fill=YELLOW)
    # Rutnät inom säker zon (maskerbara ikoner beskärs till ~80 %)
    x0, x1, y0, y1 = S * 0.14, S * 0.86, S * 0.34, S * 0.86
    cols, hours = 5, 6
    cw, hh = (x1 - x0) / cols, (y1 - y0) / hours
    for h in range(hours + 1):
        y = y0 + h * hh
        d.line([x0, y, x1, y], fill=LINE, width=8)
    for c in range(cols + 1):
        x = x0 + c * cw
        d.line([x, y0, x, y1], fill=LINE, width=8)
    pad, bw = S * 0.012, 14
    for c, a, b, k in LAYOUT:
        fill, edge = BLOCKS[k]
        d.rectangle([x0 + c * cw + pad, y0 + a * hh + pad, x0 + (c + 1) * cw - pad, y0 + b * hh - pad],
                    fill=fill, outline=edge, width=bw)
    # Tre "veckodagsmarkeringar" i rubriken
    for i in range(cols):
        cx = x0 + (i + 0.5) * cw
        d.rectangle([cx - cw * 0.22, S * 0.12, cx + cw * 0.22, S * 0.16], fill="#ffffff" if i != 2 else YELLOW)
    return im


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    big = draw()
    for name, size in [("icon-512.png", 512), ("icon-192.png", 192), ("apple-touch-icon.png", 180), ("favicon-32.png", 32)]:
        big.resize((size, size), Image.LANCZOS).save(OUT / name, optimize=True)
        print(OUT / name)
