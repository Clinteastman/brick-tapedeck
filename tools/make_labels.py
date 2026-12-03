"""Draws the worn paper label textures in art/labels. Original art, made from noise.

Needs numpy and Pillow on the PC. The Brick only loads the finished pictures.
There are four stages, from a new label to a tatty one, with three of each.
Each has three layers, all 888x384, the size of the cassette's face:
  shape  white paper with its edges and cut-outs (its alpha is the label's outline)
  wear   worn edges, scuffs, creases and yellowing, laid over the artwork
  under  the soft shadow and glue marks left on the plastic
"""

from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

W, H = 888, 384
REELS = ((240, 224), (648, 224))
WINDOW = (324, 160, 564, 288)
OUT = Path(__file__).resolve().parent.parent / "art" / "labels"
PAPER = (240, 230, 208)
STAGES = (0.04, 0.3, 0.58, 0.88)  # how worn: new, light, worn, tatty
VARIANTS = 3


def noise(rng, cell, octaves=4):
    """Soft random field from about -1 to 1."""
    out, total, weight = np.zeros((H, W)), 0.0, 1.0
    for _ in range(octaves):
        c = max(1, int(cell))
        grid = rng.normal(size=(H // c + 3, W // c + 3)).astype("float32")
        big = Image.fromarray(grid).resize(((W // c + 3) * c, (H // c + 3) * c), Image.BICUBIC)
        out += np.asarray(big)[:H, :W] * weight
        total += weight
        cell, weight = cell / 2, weight * 0.55
    return out / total


def box(x, y, rect, radius):
    """Distance inside a rounded box: positive inside."""
    x0, y0, x1, y1 = rect
    dx = np.abs(x - (x0 + x1) / 2) - (x1 - x0) / 2 + radius
    dy = np.abs(y - (y0 + y1) / 2) - (y1 - y0) / 2 + radius
    outside = np.hypot(np.maximum(dx, 0), np.maximum(dy, 0))
    return radius - outside - np.minimum(np.maximum(dx, dy), 0)


def nick(rng, x, y, edge):
    """A small bite out of a random place on the edge."""
    x0, y0, x1, y1 = edge
    side = rng.integers(4)
    px = rng.uniform(x0, x1) if side < 2 else (x0, x1)[side - 2]
    py = (y0, y1)[side] if side < 2 else rng.uniform(y0, y1)
    size, deep = rng.uniform(6, 18), rng.uniform(4, 9)
    return deep * np.exp(-(((x - px) / size) ** 2 + ((y - py) / size) ** 2))


def line(rng, x, y, start, angle, length, bend):
    """Distance to a slightly curved crease, signed, and how far along it we are (0 to 1)."""
    dx, dy = x - start[0], y - start[1]
    along = dx * np.cos(angle) + dy * np.sin(angle)
    t = along / length
    off = -dx * np.sin(angle) + dy * np.cos(angle) - bend * np.sin(np.clip(t, 0, 1) * np.pi)
    return off, t


def layer(colour, alpha):
    out = np.zeros((H, W, 4))
    out[..., :3] = colour
    out[..., 3] = np.clip(alpha, 0, 1)
    return out


def over(top, base):
    a, b = top[..., 3:], base[..., 3:]
    alpha = a + b * (1 - a)
    rgb = (top[..., :3] * a + base[..., :3] * b * (1 - a)) / np.maximum(alpha, 1e-6)
    return np.concatenate([rgb, alpha], axis=2)


def save(name, arr):
    data = arr.copy()
    data[..., 3] *= 255
    Image.fromarray(np.clip(data, 0, 255).round().astype("uint8"), "RGBA").save(OUT / name, optimize=True)


def make(stage, n):
    worn = STAGES[stage]
    rough_edge = 0.2 + 0.8 * worn
    rng = np.random.default_rng(1979 + stage * 10 + n)
    y, x = np.mgrid[0:H, 0:W].astype(float)
    edge = (13, 13, W - 13, H - 13)

    rough, fine = noise(rng, 40), noise(rng, 7, 3)
    outline = box(x, y, edge, 16) + (rough * 1.8 + fine * 1.3) * rough_edge
    for _ in range(int(rng.integers(4, 8) * worn)):
        outline -= nick(rng, x, y, edge)
    cx, cy = ((edge[0], edge[1]), (edge[2], edge[3]), (edge[2], edge[1]), (edge[0], edge[3]))[n % 4]
    tear = (np.abs(x - cx) * 0.8 + np.abs(y - cy)) - rng.uniform(26, 44) + rough * 8 + fine * 5
    if worn < 0.7:  # only a tatty label has lost a corner
        tear = tear + 1000
    outline = np.minimum(outline, tear)

    holes = np.full((H, W), 1e9)
    for hx, hy in REELS:
        holes = np.minimum(holes, np.hypot(x - hx, y - hy) - 69)
    holes = np.minimum(holes, -box(x, y, (WINDOW[0] - 5, WINDOW[1] - 5, WINDOW[2] + 5, WINDOW[3] + 5), 24))
    holes = holes + (fine * 0.9 + rough * 0.5) * rough_edge
    inside = np.minimum(outline, holes)
    shape = np.clip(inside + 0.5, 0, 1)

    # ink rubbed off along the edges, more on the outside than round the cut-outs
    rub_out = 1 - np.clip((outline - (1.8 + fine * 2.6 + rough * 1.6) * worn) / 2, 0, 1)
    rub_in = 1 - np.clip((holes - (1.4 + fine * 1.6) * worn) / 1.5, 0, 1)
    torn = 1 - np.clip((tear - (9 + fine * 7)) / 3, 0, 1)
    wear = layer((120, 82, 34), worn * (0.08 + 0.22 * np.exp(-np.maximum(outline, 0) / 46) + 0.05 * np.clip(noise(rng, 120), 0, 1)))
    wear = over(layer(PAPER, np.full((H, W), 0.07 * worn)), wear)

    near = np.exp(-np.maximum(inside, 0) / 55)
    scuff = np.clip((noise(rng, 14, 4) - 0.68 + near * 0.3) * 3, 0, 0.6) * np.clip(noise(rng, 90, 2) + 0.45, 0, 1)
    speck = (rng.random((H, W)) > 0.9965) * 0.5
    wear = over(layer(PAPER, np.maximum(scuff, speck) * worn), wear)
    dirt = np.clip((noise(rng, 30, 4) - 0.85) * 0.9, 0, 0.13)
    wear = over(layer((74, 48, 22), dirt * worn), wear)

    for _ in range(round(3 * worn)):
        start = (rng.uniform(40, W - 40), (edge[1], edge[3])[rng.integers(2)])
        angle = rng.uniform(0.25, 0.8) * np.pi * (1 if start[1] < H / 2 else -1)
        off, t = line(rng, x, y, start, angle, rng.uniform(110, 260), rng.uniform(-10, 10))
        fade = np.clip(np.sin(np.clip(t, 0, 1) * np.pi) * 1.6, 0, 1) * np.clip(0.75 + fine * 0.7, 0, 1)
        wear = over(layer((30, 20, 12), 0.38 * np.exp(-((off - 1.8) ** 2) / 3.5) * fade), wear)
        wear = over(layer((255, 248, 232), 0.75 * np.exp(-(off**2) / 0.9) * fade), wear)
    if stage == 3 and n == 1:  # a mug was stood on this one
        ring = np.hypot((x - rng.uniform(690, 760)) * 1.0, y - rng.uniform(70, 110)) - 74
        wear = over(layer((92, 56, 22), 0.2 * np.exp(-((ring + rough * 2) ** 2) / 9) * np.clip(0.6 + rough, 0, 1)), wear)

    grain = layer((255, 255, 255), np.clip(fine, 0, 1) * 0.05)
    wear = over(grain, wear)
    fibre = layer(tuple(c + 8 for c in PAPER), np.clip(np.maximum.reduce([rub_out, rub_in * 0.75, torn]), 0, 1) * (0.86 + fine * 0.1))
    wear = over(fibre, wear)
    lip = np.clip(1 - np.abs(inside - 1.0) / 1.2, 0, 1) * 0.3
    wear = over(layer((70, 52, 34), lip), wear)

    soft = Image.fromarray((shape * 255).astype("uint8")).filter(ImageFilter.GaussianBlur(4))
    shadow = np.roll(np.asarray(soft).astype(float) / 255, (3, 1), (0, 1)) * 0.55
    under = layer((0, 0, 0), shadow)
    glue = worn * np.clip(0.28 + fine * 0.5, 0, 0.5) * np.clip(1 - np.abs(tear + 10) / 16, 0, 1) * (box(x, y, edge, 16) > 2)
    under = over(layer((150, 140, 120), glue * 0.5), under)

    save(f"shape{stage}{n}.png", layer((255, 255, 255), shape))
    save(f"wear{stage}{n}.png", wear)
    save(f"under{stage}{n}.png", under)


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    for old in OUT.glob("*.png"):
        old.unlink()
    for stage in range(len(STAGES)):
        for i in range(VARIANTS):
            make(stage, i)
    print("made", len(list(OUT.glob("*.png"))), "pictures,", sum(p.stat().st_size for p in OUT.glob("*.png")) // 1024, "KB")
