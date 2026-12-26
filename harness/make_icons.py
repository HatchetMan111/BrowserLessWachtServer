#!/usr/bin/env python3
"""Erzeugt die PWA-Icons und das Favicon für ScrapeWacht (reproduzierbar)."""
from __future__ import annotations

import math
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
PUBLIC = ROOT / "app" / "frontend" / "public"
ICONS = PUBLIC / "icons"
BG = (10, 12, 15, 255)
YELLOW = (255, 210, 52, 255)


def draw_icon(size: int, maskable: bool = False) -> Image.Image:
    scale = 4
    s = size * scale
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    if maskable:
        d.rectangle([0, 0, s, s], fill=BG)
        inset = 0.24 * s
    else:
        radius = int(s * 0.22)
        d.rounded_rectangle([0, 0, s - 1, s - 1], radius=radius, fill=BG)
        inset = 0.14 * s

    # Lupe: Ring oben links, Griff unten rechts, Punkt im Zentrum
    cx, cy = inset + (s - 2 * inset) * 0.42, inset + (s - 2 * inset) * 0.42
    r = (s - 2 * inset) * 0.27
    ring_w = max(3, int(s * 0.055))
    d.ellipse([cx - r, cy - r, cx + r, cy + r], outline=YELLOW, width=ring_w)

    angle = math.radians(45)
    start_x = cx + r * math.cos(angle) * 0.92
    start_y = cy + r * math.sin(angle) * 0.92
    end_len = (s - 2 * inset) * 0.30
    end_x = start_x + end_len * math.cos(angle)
    end_y = start_y + end_len * math.sin(angle)
    handle_w = max(3, int(s * 0.085))
    d.line([start_x, start_y, end_x, end_y], fill=YELLOW, width=handle_w)
    cap = handle_w / 2
    d.ellipse([end_x - cap, end_y - cap, end_x + cap, end_y + cap], fill=YELLOW)

    dot = r * 0.30
    d.ellipse([cx - dot, cy - dot, cx + dot, cy + dot], fill=YELLOW)
    return img.resize((size, size), Image.LANCZOS)


def main() -> None:
    ICONS.mkdir(parents=True, exist_ok=True)
    PUBLIC.mkdir(parents=True, exist_ok=True)
    draw_icon(192).save(ICONS / "icon-192.png")
    draw_icon(512).save(ICONS / "icon-512.png")
    draw_icon(512, maskable=True).save(ICONS / "icon-maskable-512.png")
    draw_icon(180).save(ICONS / "apple-touch-icon-180.png")
    draw_icon(32).save(ICONS / "favicon-32.png")
    (PUBLIC / "favicon.svg").write_text(
        """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">
  <rect width="64" height="64" rx="14" fill="#0a0c0f"/>
  <circle cx="27" cy="27" r="13" fill="none" stroke="#ffd234" stroke-width="4.5"/>
  <line x1="36.5" y1="36.5" x2="49" y2="49" stroke="#ffd234" stroke-width="6.5" stroke-linecap="round"/>
  <circle cx="27" cy="27" r="4" fill="#ffd234"/>
</svg>
""",
        encoding="utf-8",
    )
    print("Icons erzeugt in", ICONS)


if __name__ == "__main__":
    main()
