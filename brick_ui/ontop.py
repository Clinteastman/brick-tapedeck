"""Things drawn on top of the look, after it is finished: colour pictures, and a picture turned in 3D.

A look only does what its real display could do, so a full-colour picture (a real tape, cover art) is never put
through it: it sits on top, like a label in front of the display. The Painter keeps a list of these (p.over) and
draws them after the look, on the CPU (Painter.finish) or the GPU (Screen.show), the same way on both.

- Picture: a picture as it is, at a place.
- Warp: a picture as a flat card turned in 3D about a level line. Each row of the card stays a level row on the
  screen, so it is drawn as horizontal strips, each scaled to its own width and put at its own height. The app
  works out the strips (its camera and timing); this draws them. On the GPU each strip is one texture draw.
- Quad: a flat 4-point shape in one colour (a card's thickness edge).
- Shadow: a soft dark patch over what is behind, stretched over the box round its points.

    rows = [(src_y0, src_y1, dst_x0, dst_x1, dst_y0, dst_y1), ...]     # one per strip, top to bottom
    p.shadow(points, softness=24, darkness=0.5)
    p.warp(card, rows, brightness=0.9)
    p.quad(edge_points, (40, 40, 40))
"""

from __future__ import annotations

import pygame

from .smooth import smoothscale


class Picture:
    def __init__(self, surf: pygame.Surface, at: pygame.Rect):
        self.surf, self.at = surf, at

    def bounds(self) -> pygame.Rect:
        return pygame.Rect(self.at)

    def soft(self, s: pygame.Surface) -> None:
        s.blit(self.surf, self.at)

    def gpu(self, screen) -> None:
        screen.texture_of(self.surf).draw(dstrect=self.at)


_DIMMED: dict = {}


def dimmed(surf: pygame.Surface, brightness: float) -> pygame.Surface:
    """surf made darker (brightness 0..1, in 32 steps), kept for the next frame."""
    step = max(0, min(32, round(brightness * 32)))
    if step == 32:
        return surf
    key = (id(surf), step)
    got = _DIMMED.get(key)
    if got is None or got[0] is not surf:
        if len(_DIMMED) > 128:
            _DIMMED.clear()
        out = surf.copy()
        v = round(255 * step / 32)
        out.fill((v, v, v, 255), special_flags=pygame.BLEND_RGBA_MULT)
        got = _DIMMED[key] = (surf, out)
    return got[1]


def strip_rects(row):
    sy0, sy1, dx0, dx1, dy0, dy1 = row
    sy0, sy1 = int(round(sy0)), int(round(sy1))
    x0, x1, y0, y1 = (int(round(v)) for v in (dx0, dx1, dy0, dy1))
    if x1 < x0:
        x0, x1 = x1, x0
    return sy0, sy1, pygame.Rect(x0, y0, x1 - x0, y1 - y0)


class Warp:
    def __init__(self, surf: pygame.Surface, rows, brightness: float = 1.0):
        self.surf, self.rows, self.brightness = surf, list(rows), brightness

    def _strips(self):
        h = self.surf.get_height()
        for row in self.rows:
            sy0, sy1, dst = strip_rects(row)
            sy0, sy1 = max(0, sy0), min(h, sy1)
            if sy1 > sy0 and dst.w > 0 and dst.h > 0:
                yield pygame.Rect(0, sy0, self.surf.get_width(), sy1 - sy0), dst

    def bounds(self) -> pygame.Rect:
        dst = [d for _s, d in self._strips()]
        return dst[0].unionall(dst[1:]) if dst else pygame.Rect(0, 0, 0, 0)

    def soft(self, s: pygame.Surface) -> None:
        src = dimmed(self.surf, self.brightness)
        for srect, dst in self._strips():
            s.blit(pygame.transform.scale(src.subsurface(srect), dst.size), dst)

    def gpu(self, screen) -> None:
        t = screen.texture_of(self.surf)
        v = max(0, min(255, round(255 * self.brightness)))
        t.color = (v, v, v)
        for srect, dst in self._strips():
            t.draw(srcrect=srect, dstrect=dst)
        t.color = (255, 255, 255)


def spans(points):
    """For a convex shape: (y, x0, x1) for each screen row it covers."""
    pts = [(float(x), float(y)) for x, y in points]
    ys = [y for _x, y in pts]
    out = []
    for y in range(int(min(ys)), int(max(ys)) + 1):
        yc = y + 0.5
        xs = []
        for (ax, ay), (bx, by) in zip(pts, pts[1:] + pts[:1]):
            if (ay <= yc < by) or (by <= yc < ay):
                xs.append(ax + (yc - ay) * (bx - ax) / (by - ay))
        if len(xs) >= 2:
            x0, x1 = int(round(min(xs))), int(round(max(xs)))
            if x1 > x0:
                out.append((y, x0, x1))
    return out


class Quad:
    def __init__(self, points, colour):
        self.points, self.colour = [tuple(p) for p in points], tuple(colour[:3])

    def bounds(self) -> pygame.Rect:
        rows = [pygame.Rect(x0, y, x1 - x0, 1) for y, x0, x1 in spans(self.points)]
        return rows[0].unionall(rows[1:]) if rows else pygame.Rect(0, 0, 0, 0)

    def soft(self, s: pygame.Surface) -> None:
        for y, x0, x1 in spans(self.points):
            s.fill(self.colour, (x0, y, x1 - x0, 1))

    def gpu(self, screen) -> None:
        r = screen.renderer
        r.draw_blend_mode = 0
        r.draw_color = self.colour + (255,)
        for y, x0, x1 in spans(self.points):
            r.fill_rect((x0, y, x1 - x0, 1))


_BLOBS: dict = {}


def blob(darkness: float, soft: float) -> pygame.Surface:
    """A small grey patch to multiply by: white at the edge, 1 - darkness in the middle, the edge soft over `soft`
    of its size (0..0.5). Made once per (darkness, softness) to 1/20."""
    d, f = round(max(0.0, min(1.0, darkness)) * 20), round(max(0.0, min(0.5, soft)) * 20)
    key = (d, f)
    got = _BLOBS.get(key)
    if got is None:
        n = 64
        out = pygame.Surface((n, n))
        edge = max(1e-6, f / 20 * n)
        for y in range(n):
            for x in range(n):
                inside = min(x + 0.5, n - x - 0.5, y + 0.5, n - y - 0.5) / edge
                k = max(0.0, min(1.0, inside))
                k = k * k * (3 - 2 * k)  # smooth
                v = round(255 * (1 - d / 20 * k))
                out.set_at((x, y), (v, v, v))
        got = _BLOBS[key] = out
    return got


class Shadow:
    def __init__(self, points, softness: float = 24, darkness: float = 0.5):
        xs, ys = [p[0] for p in points], [p[1] for p in points]
        box = pygame.Rect(int(min(xs)), int(min(ys)), int(max(xs) - min(xs)) + 1, int(max(ys) - min(ys)) + 1)
        self.box = box.inflate(2 * softness, 2 * softness)
        self.soft_part = softness / max(1, min(self.box.w, self.box.h)) * 2
        self.darkness = darkness

    def bounds(self) -> pygame.Rect:
        return pygame.Rect(self.box)

    def soft(self, s: pygame.Surface) -> None:
        if self.box.w > 0 and self.box.h > 0:
            patch = smoothscale(blob(self.darkness, self.soft_part), self.box.size)
            s.blit(patch, self.box, special_flags=pygame.BLEND_MULT)

    def gpu(self, screen) -> None:
        if self.box.w > 0 and self.box.h > 0:
            t = screen.texture_of(blob(self.darkness, self.soft_part))
            t.blend_mode = 4  # MOD
            t.draw(dstrect=self.box)
            t.blend_mode = 1
