"""Shapes made of dots, and pictures as dots: a cassette drawn in dots inside a normal screen
(a tape deck's playing screen, for example). They draw through the Painter, so they show in every look.

    dots.line(p, (x0, y0), (x1, y1))          # dots every STEP px along it
    dots.ring(p, cx, cy, r)
    dots.round_rect(p, rect, radius)
    dots.path(p, points, closed=True)         # a polygon's outline
    dots.fill(p, rect, inside=None)           # a looser grid of dim dots; inside(x, y) picks where
    dots.block(p, x, y, rows, AMBER)          # pixel art: rows of "0"/"1", one dot per "1"
    dots.picture(p, img, rect)                # a picture as dots: 6 shades, or bits=1 for Floyd-Steinberg

Each dot is a small round stamp made once per size and colour (anti-aliased), then blitted: nothing is worked
out per pixel per frame. Still shapes and pictures: draw them once with dots.layer() and blit that each frame
(a picture as dots is one blit per dot, thousands for a big one; too many to redo every frame on the Brick).
"""

from __future__ import annotations

import math

import pygame

from .painter import Painter
from .style import AMBER, DIM, INK

STEP = 8  # px between dots along a line
GRID = 10  # px between dots in a filled part
R = 2.6  # dot radius
FILL = (50, 50, 50)  # the dim dots of a filled part
SHADES = 6  # grey levels for a picture as dots

__all__ = ["AMBER", "DIM", "FILL", "GRID", "INK", "R", "SHADES", "STEP", "block", "dot", "fill", "layer", "line",
           "path", "picture", "ring", "round_rect"]

_STAMPS: dict = {}


def stamp(r: float, colour) -> pygame.Surface:
    """One round dot of radius r in a colour (already as the look shows it), anti-aliased by drawing it 4x big."""
    key = (round(r, 2), tuple(colour[:3]))
    got = _STAMPS.get(key)
    if got is None:
        if len(_STAMPS) > 256:
            _STAMPS.clear()
        size = math.ceil(r * 2) + 2
        big = pygame.Surface((size * 4, size * 4), pygame.SRCALPHA)
        big.fill((*key[1], 0))  # see-through pixels in the dot's own colour: no dark fringe when smoothed
        pygame.draw.circle(big, (*key[1], 255), (size * 2, size * 2), r * 4)
        got = _STAMPS[key] = pygame.transform.smoothscale(big, (size, size))
    return got


def dot(p: Painter, x: float, y: float, colour=INK, r: float = R) -> None:
    n = p.look.snap
    if n > 1:  # on a dot grid: the display's own dot under (x, y)
        p.s.fill(p.c(colour), (int(x // n) * n, int(y // n) * n, n, n))
        return
    s = stamp(r, p.c(colour))
    p.s.blit(s, (round(x - s.get_width() / 2), round(y - s.get_height() / 2)))


def line(p: Painter, a, b, colour=INK, step: float = STEP, r: float = R) -> None:
    n = max(1, round(math.dist(a, b) / step))
    for i in range(n + 1):
        dot(p, a[0] + (b[0] - a[0]) * i / n, a[1] + (b[1] - a[1]) * i / n, colour, r)


def path(p: Painter, points, colour=INK, closed: bool = True, step: float = STEP, r: float = R) -> None:
    points = list(points)
    if not points:
        return
    pts = points + ([points[0]] if closed else [])
    for a, b in zip(pts, pts[1:]):
        line(p, a, b, colour, step, r)


def ring(p: Painter, cx: float, cy: float, radius: float, colour=INK, step: float = STEP, r: float = R) -> None:
    n = max(6, round(2 * math.pi * radius / step))
    for i in range(n):
        a = 2 * math.pi * i / n
        dot(p, cx + radius * math.cos(a), cy + radius * math.sin(a), colour, r)


def round_rect(p: Painter, rect, radius: float, colour=INK, step: float = STEP, r: float = R) -> None:
    x0, y0, w, h = pygame.Rect(rect)
    x1, y1 = x0 + w, y0 + h
    k = radius
    line(p, (x0 + k, y0), (x1 - k, y0), colour, step, r)
    line(p, (x0 + k, y1), (x1 - k, y1), colour, step, r)
    line(p, (x0, y0 + k), (x0, y1 - k), colour, step, r)
    line(p, (x1, y0 + k), (x1, y1 - k), colour, step, r)
    n = max(2, round(math.pi * k / 2 / step))
    for cx, cy, a0 in ((x1 - k, y0 + k, -90), (x1 - k, y1 - k, 0), (x0 + k, y1 - k, 90), (x0 + k, y0 + k, 180)):
        for i in range(1, n):
            a = math.radians(a0 + 90 * i / n)
            dot(p, cx + k * math.cos(a), cy + k * math.sin(a), colour, r)


def fill(p: Painter, rect, inside=None, colour=FILL, grid: float = GRID, r: float = R * 0.8) -> None:
    """A loose grid of dim dots over rect; inside(x, y) -> bool keeps only some (a body with holes)."""
    x0, y0, w, h = pygame.Rect(rect)
    y = y0 + grid / 2
    while y < y0 + h:
        x = x0 + grid / 2
        while x < x0 + w:
            if inside is None or inside(x, y):
                dot(p, x, y, colour, r)
            x += grid
        y += grid


def block(p: Painter, x: float, y: float, rows, colour=AMBER, step: float = 9, r: float = 3.2) -> None:
    """Pixel art as dots: rows of "0"/"1" (or " "/"#"), one dot per lit cell, step px apart."""
    for j, row in enumerate(rows):
        for i, ch in enumerate(row):
            if ch in "1#":
                dot(p, x + i * step, y + j * step, colour, r)


def picture(p: Painter, img, rect, step: float = GRID, r: float | None = None, bits: int | None = None,
            colour=INK) -> None:
    """A picture (PIL image or pygame surface) as dots on a grid step px apart, fitted in rect: grey, then SHADES
    levels of colour (dark cells left out), or bits=1 for lit-or-not dots by Floyd-Steinberg dithering. This is
    the "dot-matrix object": one picture shown as the display's own dots inside a normal screen. A pygame
    surface needs only pygame; a PIL image needs Pillow."""
    rect = pygame.Rect(rect)
    cols, rows = max(1, int(rect.w // step)), max(1, int(rect.h // step))
    if isinstance(img, pygame.Surface):
        iw, ih = img.get_size()
    else:
        iw, ih = img.width, img.height
    scale = min(cols / iw, rows / ih)
    size = (max(1, round(iw * scale)), max(1, round(ih * scale)))
    grey = _grey(img, size)  # grey[j][i], 0..255
    x0 = rect.x + (rect.w - size[0] * step) / 2 + step / 2
    y0 = rect.y + (rect.h - size[1] * step) / 2 + step / 2
    r = R if r is None else r
    if bits == 1:
        for j, row in enumerate(_dither(grey)):
            for i, on in enumerate(row):
                if on:
                    dot(p, x0 + i * step, y0 + j * step, colour, r)
        return
    top = SHADES - 1
    for j, row in enumerate(grey):
        for i, v in enumerate(row):
            level = round(v / 255 * top)
            if level:
                shade = tuple(round(c * level / top) for c in colour[:3])
                dot(p, x0 + i * step, y0 + j * step, shade, r)


def _grey(img, size) -> list[list[float]]:
    """The picture shrunk to size, as rows of grey levels 0..255 (Rec. 601 weights)."""
    w, h = size
    if isinstance(img, pygame.Surface):
        src = img.convert(24) if img.get_bitsize() < 24 else img
        small = pygame.transform.smoothscale(src, size) if src.get_size() != size else src
        out = []
        for j in range(h):
            row = []
            for i in range(w):
                c = small.get_at((i, j))
                row.append(0.299 * c[0] + 0.587 * c[1] + 0.114 * c[2])
            out.append(row)
        return out
    from PIL import Image

    data = img.convert("L").resize(size, Image.LANCZOS).load()
    return [[float(data[i, j]) for i in range(w)] for j in range(h)]


def _dither(grey) -> list[list[bool]]:
    """Lit or not for each cell, by Floyd-Steinberg error diffusion (the small grid keeps this cheap)."""
    g = [row[:] for row in grey]
    h, w = len(g), len(g[0]) if g else 0
    out = [[False] * w for _ in range(h)]
    for j in range(h):
        for i in range(w):
            old = g[j][i]
            on = old >= 128
            out[j][i] = on
            err = old - (255 if on else 0)
            if i + 1 < w:
                g[j][i + 1] += err * 7 / 16
            if j + 1 < h:
                if i > 0:
                    g[j + 1][i - 1] += err * 3 / 16
                g[j + 1][i] += err * 5 / 16
                if i + 1 < w:
                    g[j + 1][i + 1] += err * 1 / 16
    return out


def layer(size, look, draw) -> pygame.Surface:
    """A shape that does not move, drawn once onto its own transparent surface in the look's colours: blit it
    each frame instead of drawing every dot again. draw(p) draws it with a Painter on that surface."""
    surf = pygame.Surface(size, pygame.SRCALPHA)
    draw(Painter(surf, look))
    return surf
