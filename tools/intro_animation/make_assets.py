"""Génère les textures de l'animation d'intro (badge circulaire du médaillon)."""
from __future__ import annotations

import math
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
LOGO = REPO / "tools" / "assets" / "miles-logo-256.png"
OUT = HERE / "badge.png"
SIZE = 512


def main() -> int:
    yy, xx = np.mgrid[0:SIZE, 0:SIZE].astype(np.float32)
    cx = cy = (SIZE - 1) / 2.0
    dx = xx - cx
    dy = yy - cy
    r = np.sqrt(dx * dx + dy * dy)
    angle = np.arctan2(dy, dx)

    img = np.zeros((SIZE, SIZE, 4), dtype=np.float32)
    # Disque extérieur acier brossé (dégradé angulaire + radial).
    ring_outer = 254.0
    ring_inner = 232.0
    tex_r = 0.62 + 0.16 * np.cos(angle + 0.7) + 0.10 * np.cos(2 * angle - 0.4) + 0.06 * (r / SIZE)
    steel = np.stack(
        [
            0.58 * tex_r + 0.10,
            0.66 * tex_r + 0.11,
            0.78 * tex_r + 0.12,
            np.ones_like(tex_r),
        ],
        axis=-1,
    )
    # Enamel bleu nuit avec léger vignettage.
    t = np.clip((r - 20.0) / 220.0, 0.0, 1.0)
    core = np.stack(
        [
            0.030 - 0.018 * t,
            0.070 - 0.040 * t,
            0.145 - 0.085 * t,
            np.ones_like(t),
        ],
        axis=-1,
    )
    # Liseré cyan lumineux.
    cyan_glow = np.exp(-((r - 223.0) / 7.0) ** 2)
    cyan_line = np.exp(-((r - 224.0) / 1.6) ** 2)
    core[..., 0:3] += cyan_glow[..., None] * np.array([0.02, 0.42, 0.55], dtype=np.float32)
    core[..., 0:3] += cyan_line[..., None] * np.array([0.15, 0.75, 0.90], dtype=np.float32)

    outer_mask = np.clip((ring_outer - r) / 1.5, 0.0, 1.0)
    inner_mask = np.clip((ring_inner - r) / 1.5, 0.0, 1.0)
    img[..., 0:4] = steel * outer_mask[..., None]
    core_rgb = np.clip(core[..., 0:3], 0.0, 4.0)
    img[..., 0:3] = img[..., 0:3] * (1.0 - inner_mask[..., None]) + core_rgb * inner_mask[..., None]
    img[..., 3] = outer_mask

    # Emblème central : tuile MILES recadrée en disque (supprime le cadre carré).
    logo = Image.open(LOGO).convert("RGBA")
    emblem_size = 416
    logo = logo.resize((emblem_size, emblem_size), Image.LANCZOS)
    lx = np.arange(SIZE)[:, None] - (SIZE - emblem_size) / 2.0
    ly = np.arange(SIZE)[None, :] - (SIZE - emblem_size) / 2.0
    # Coordonnées du logo redimensionné.
    lyy, lxx = np.mgrid[0:SIZE, 0:SIZE].astype(np.float32)
    sx = (lxx - (SIZE - emblem_size) / 2.0) * (logo.width / emblem_size)
    sy = (lyy - (SIZE - emblem_size) / 2.0) * (logo.height / emblem_size)
    valid = (sx >= 0) & (sx < logo.width - 1) & (sy >= 0) & (sy < logo.height - 1)
    rgba = np.asarray(logo, dtype=np.float32) / 255.0
    xi = np.clip(sx.astype(np.int32), 0, logo.width - 2)
    yi = np.clip(sy.astype(np.int32), 0, logo.height - 2)
    fx = np.clip(sx - xi, 0.0, 1.0)[..., None]
    fy = np.clip(sy - yi, 0.0, 1.0)[..., None]
    c00 = rgba[yi, xi]
    c10 = rgba[yi, xi + 1]
    c01 = rgba[yi + 1, xi]
    c11 = rgba[yi + 1, xi + 1]
    sampled = (
        c00 * (1 - fx) * (1 - fy)
        + c10 * fx * (1 - fy)
        + c01 * (1 - fx) * fy
        + c11 * fx * fy
    )
    # Masque circulaire doux pour ne garder que l'emblème lumineux.
    mask_emblem = np.clip((207.0 - r) / 8.0, 0.0, 1.0) * valid
    # On garde la luminance émise du logo (fond sombre transparent).
    logo_rgb = sampled[..., 0:3]
    # Éclaircit légèrement les zones cyan et ajoute un halo.
    lum = logo_rgb.max(axis=-1, keepdims=True)
    logo_rgb = logo_rgb * (0.92 + 0.12 * lum)
    a = mask_emblem[..., None]
    img[..., 0:3] = img[..., 0:3] * (1.0 - a) + np.clip(logo_rgb, 0.0, 2.0) * a

    # Reflet vitreux discret en haut à gauche.
    glare = np.exp(-(((dx + 90.0) / 130.0) ** 2 + ((dy + 120.0) / 60.0) ** 2)) * inner_mask
    img[..., 0:3] += glare[..., None] * np.array([0.06, 0.09, 0.12], dtype=np.float32)

    # Assombrissement du bord intérieur du disque pour donner du relief.
    inner_shadow = np.clip((r - 205.0) / 28.0, 0.0, 1.0) * (1.0 - inner_mask)
    img[..., 0:3] *= (1.0 - 0.25 * inner_shadow[..., None])

    rgb = np.clip(img[..., 0:3], 0.0, 1.0)
    # Conversion sRGB (les valeurs sont pensées en sRGB pour le rendu Standard).
    out = np.concatenate([rgb, img[..., 3:4]], axis=-1)
    image = Image.fromarray(np.uint8(np.clip(out, 0.0, 1.0) * 255.0 + 0.5), mode="RGBA")
    image = image.filter(ImageFilter.GaussianBlur(0.3))
    image.save(OUT)
    print("BADGE:", OUT, OUT.stat().st_size)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
