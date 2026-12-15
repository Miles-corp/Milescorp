#!/usr/bin/env python3
"""Reconstruit l'icone MILES a partir du logo source.

Le logo source est carre avec un fond opaque : on le recadre sur la tuile
arrondie, on applique un masque alpha arrondi anti-aliase (coins transparents)
puis on exporte un ICO multi-tailles et des PNG pour l'interface.

Necessite Pillow uniquement pour la generation (pas a l'execution de l'app).

Usage :
    python tools/build_miles_icons.py
"""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent
SOURCE = ROOT / "assets" / "miles-logo-source.png"
ICO = ROOT / "miles-iso-drop.ico"
ASSETS = ROOT / "assets"

# Recadrage de la tuile arrondie dans l'image source 256x256 :
# la tuile occupe x 13..240, y 20.5..239.5 ; on garde une marge autour pour
# la lueur, puis on applique un masque arrondi qui coupe les coins noirs.
CROP_BOX = (9, 12, 245, 248)  # 236x236, centre (127, 130)
FINAL_SIZE = 256
TILE_SIZE = 240  # tuile finale 240x240, marge transparente de 8 px
CORNER_RADIUS_RATIO = 54 / 236  # rayon mesure sur la tuile source (54 px / 236)


def rounded_mask(size: int, radius: float, scale: int = 4) -> Image.Image:
    """Masque L arrondi anti-aliasé par suréchantillonnage."""
    big = Image.new("L", (size * scale, size * scale), 0)
    draw = ImageDraw.Draw(big)
    r = radius * scale
    draw.rounded_rectangle(
        (0, 0, size * scale - 1, size * scale - 1),
        radius=r,
        fill=255,
    )
    return big.resize((size, size), Image.Resampling.LANCZOS)


def build_master() -> Image.Image:
    source = Image.open(SOURCE).convert("RGB")
    tile = source.crop(CROP_BOX).convert("RGBA")
    mask = rounded_mask(tile.width, CORNER_RADIUS_RATIO * tile.width)
    tile.putalpha(mask)
    tile = tile.resize((TILE_SIZE, TILE_SIZE), Image.Resampling.LANCZOS)
    canvas = Image.new("RGBA", (FINAL_SIZE, FINAL_SIZE), (0, 0, 0, 0))
    offset = (FINAL_SIZE - TILE_SIZE) // 2
    canvas.alpha_composite(tile, (offset, offset))
    return canvas


def main() -> int:
    if not SOURCE.is_file():
        raise SystemExit(f"source absente : {SOURCE}")
    master = build_master()
    ASSETS.mkdir(parents=True, exist_ok=True)
    master.save(ASSETS / "miles-logo-256.png")
    for size in (128, 96, 64, 48, 40, 32, 24):
        resized = master.resize((size, size), Image.Resampling.LANCZOS)
        resized.save(ASSETS / f"miles-logo-{size}.png")
    # ICO multi-résolutions (PNG compressé dans l'ICO, supporté depuis Vista)
    master.save(
        ICO,
        format="ICO",
        sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)],
    )
    # Copie dans les assets de l'interface (utilisée aussi par le paquet autonome)
    master.save(
        ASSETS / "miles-logo.ico",
        format="ICO",
        sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)],
    )
    print(f"icone ecrite : {ICO} ({ICO.stat().st_size} octets)")
    print(f"PNG ecrits dans : {ASSETS}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
