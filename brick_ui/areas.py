"""Small helpers for parts of the screen (rects): merging them, growing them, lining them up on a grid, and growing
a small layer back up to size one part at a time.

Used by the looks' partial finish (look.finish(s, changed)) and by Screen's texture updates.
"""

from __future__ import annotations

import pygame


def clipped(rects, bounds: pygame.Rect) -> list[pygame.Rect]:
    """The rects inside bounds, empty ones left out."""
    out = []
    for r in rects:
        r = pygame.Rect(r).clip(bounds)
        if r.w and r.h:
            out.append(r)
    return out


def merge(rects, tight: bool = False) -> list[pygame.Rect]:
    """Rects that overlap or touch joined into the box round them, until none do. Fewer, bigger rects: one blit or
    one texture upload each instead of many. tight: only join two when the box round them is no bigger than the
    two together, so no work is spent on the space between them."""
    out = [pygame.Rect(r) for r in rects if r[2] > 0 and r[3] > 0]
    joined = True
    while joined:
        joined = False
        for i in range(len(out)):
            a = out[i]
            for j in range(i + 1, len(out)):
                # touching counts as overlapping, so neighbours become one
                b = out[j]
                if a.inflate(2, 2).colliderect(b) and (not tight or _area(a.union(b)) <= _area(a) + _area(b)):
                    out[i] = a.union(out[j])
                    del out[j]
                    joined = True
                    break
            if joined:
                break
    return out


def _area(r: pygame.Rect) -> int:
    return r.w * r.h


def minus(r: pygame.Rect, others) -> list[pygame.Rect]:
    """The parts of r outside every rect in others (up to four pieces for each one cut out)."""
    pieces = [pygame.Rect(r)] if r.w > 0 and r.h > 0 else []
    for o in others:
        out = []
        for p in pieces:
            cut = p.clip(o)
            if not (cut.w and cut.h):
                out.append(p)
                continue
            if cut.y > p.y:
                out.append(pygame.Rect(p.x, p.y, p.w, cut.y - p.y))
            if cut.bottom < p.bottom:
                out.append(pygame.Rect(p.x, cut.bottom, p.w, p.bottom - cut.bottom))
            if cut.x > p.x:
                out.append(pygame.Rect(p.x, cut.y, cut.x - p.x, cut.h))
            if cut.right < p.right:
                out.append(pygame.Rect(cut.right, cut.y, p.right - cut.right, cut.h))
        pieces = out
    return pieces


def aligned(r: pygame.Rect, step: int, bounds: pygame.Rect) -> pygame.Rect:
    """r grown out to whole cells of a grid `step` px wide (from 0, 0), then clipped to bounds."""
    x0, y0 = r.x // step * step, r.y // step * step
    x1, y1 = -(-r.right // step) * step, -(-r.bottom // step) * step
    return pygame.Rect(x0, y0, x1 - x0, y1 - y0).clip(bounds)


def grown(r: pygame.Rect, by: int, bounds: pygame.Rect) -> pygame.Rect:
    """r grown by `by` on every side, clipped to bounds."""
    return r.inflate(2 * by, 2 * by).clip(bounds)


def scaled(r: pygame.Rect, k: int) -> pygame.Rect:
    """r in a layer k times smaller (r must be lined up on k)."""
    return pygame.Rect(r.x // k, r.y // k, r.w // k, r.h // k)


def up(small: pygame.Surface, n: int, at: int, area: pygame.Rect) -> pygame.Surface:
    """Part `area` of `small` grown n times smoothly, small pixel i landing on big pixel at + n * i, black where
    nothing lands (before `at`, and past the last small pixel).

    Any part comes out exactly as the same part of the whole grown at once, so a look can redo only what changed:
    smoothscale from k pixels to n * (k - 1) puts big pixel x at small pixel x / n with weights that depend only on
    x mod n, not on k (pygame's expand filter works out x * (k - 1) / (n * (k - 1)))."""
    sw, sh = small.get_size()
    out = pygame.Surface(area.size)
    x0, x1 = _cells(area.x, area.right, n, at, sw)
    y0, y1 = _cells(area.y, area.bottom, n, at, sh)
    if x1 <= x0 or y1 <= y0:
        return out
    kw, kh = x1 - x0 + 1, y1 - y0 + 1
    big = pygame.transform.smoothscale(small.subsurface((x0, y0, kw, kh)), (n * (kw - 1), n * (kh - 1)))
    out.blit(big, (at + n * x0 - area.x, at + n * y0 - area.y))
    return out


def _cells(a: int, b: int, n: int, at: int, size: int) -> tuple[int, int]:
    """The first and last small pixel needed for big pixels a..b-1 (at least 3 of them where the layer has 3, so
    smoothscale never sees a same-size copy)."""
    lo = max(0, (a - at) // n)
    hi = min(size - 1, (b - 1 - at) // n + 1)
    while hi - lo < 2 and (lo > 0 or hi < size - 1):
        if hi < size - 1:
            hi += 1
        else:
            lo -= 1
    return lo, hi
