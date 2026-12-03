"""Rebuild the dashboard's two background images.

Usage:  python scripts/make-app-backgrounds.py

Writes frontend/apps/dashboard/public/textures/app-bg-{light,dark}.webp: a
neutral page colour, a few faint brand glows at the edges and a fine grain,
baked into one image per theme (ADR-078, ADR-081). Change the numbers in
THEMES and run it again to tune the look. Needs Pillow and NumPy.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
from PIL import Image

OUT = Path(__file__).resolve().parent.parent / "frontend/apps/dashboard/public/textures"
WIDTH, HEIGHT = 1600, 1000

BRAND_BLUE = (40, 100, 204)
TEAL = (14, 165, 190)
FLAME = (232, 98, 26)

# Each glow: colour, centre (x, y as a share of the image), radius (x, y as a
# share of the image) and strength (how much of the colour shows at the centre).
THEMES = {
    "light": {
        "base": (242, 244, 248),
        "glow": 0.11,
        "grain": 3.0,  # standard deviation, in 0-255 levels
        "seed": 7,
        # WebP smooths fine grain away; these keep most of it at ~120 KB.
        "quality": 88,
    },
    # Quieter than light: the owner asked for less colour in dark mode.
    "dark": {
        "base": (10, 15, 22),
        "glow": 0.04,
        "grain": 2.0,
        "seed": 11,
        "quality": 92,
    },
}

GLOWS = (
    (BRAND_BLUE, (0.0, 0.0), (0.62, 0.68), 1.0),
    (TEAL, (1.0, 0.0), (0.45, 0.55), 0.8),
    (FLAME, (1.0, 1.0), (0.52, 0.6), 0.7),
    (BRAND_BLUE, (0.08, 1.0), (0.42, 0.48), 0.5),
)


def render(base: tuple[int, int, int], glow: float, grain: float, seed: int) -> Image.Image:
    ys, xs = np.mgrid[0:HEIGHT, 0:WIDTH].astype(np.float64)
    xs /= WIDTH
    ys /= HEIGHT
    image = np.empty((HEIGHT, WIDTH, 3))
    image[:] = base
    for colour, (cx, cy), (rx, ry), share in GLOWS:
        distance = np.sqrt(((xs - cx) / rx) ** 2 + ((ys - cy) / ry) ** 2)
        # Smoothstep fall-off to nothing at the radius, so there is no visible edge.
        t = np.clip(1.0 - distance, 0.0, 1.0)
        weight = t * t * (3 - 2 * t)
        alpha = (glow * share * weight)[..., None]
        image = image * (1 - alpha) + np.array(colour) * alpha
    noise = np.random.default_rng(seed).normal(0.0, grain, (HEIGHT, WIDTH, 1))
    image = np.clip(np.rint(image + noise), 0, 255).astype(np.uint8)
    return Image.fromarray(image, "RGB")


def main() -> None:
    for name, theme in THEMES.items():
        path = OUT / f"app-bg-{name}.webp"
        render(theme["base"], theme["glow"], theme["grain"], theme["seed"]).save(
            path, "WEBP", quality=theme["quality"], method=6
        )
        print(f"{path.name}: {path.stat().st_size // 1024} KB")


if __name__ == "__main__":
    main()
