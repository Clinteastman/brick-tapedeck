"""Small helpers for parts of the screen (rects): merging them, growing them, lining them up on a grid, and growing
a small layer back up to size one part at a time.

Used by the looks' partial finish (look.finish(s, changed)) and by Screen's texture updates.
"""

from __future__ import annotations

import zlib

import pygame

from .smooth import smoothscale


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


def sums(s: pygame.Surface, band: int = 16) -> list:
    """A checksum of each band of `band` rows of s (zlib.crc32 of its bytes, read in place). Kept from one frame
    to the next, they show which bands changed while reading only the new frame (on the Brick reading memory is
    the cost: one whole-frame blit is 3.7 ms)."""
    pitch, h = s.get_pitch(), s.get_height()
    buf = s.get_buffer()
    m = memoryview(buf).cast("B")
    try:
        return [zlib.crc32(m[y * pitch:min(h, y + band) * pitch]) for y in range(0, h, band)]
    finally:
        m.release()
        del buf


def diff(a: pygame.Surface, b: pygame.Surface, band: int = 16, chunk: int = 64, bands=None) -> list[pygame.Rect]:
    """Where two surfaces of the same size and layout differ: bands `band` rows tall, each cut down to the
    columns (in steps of `chunk` px) that differ. Compared as bytes a band at a time (memcmp): about 0.2 ms for a
    whole 1024 x 768 frame on a PC. bands: only these bands (by index) are compared, the others taken as the same
    (from sums())."""
    w, h = a.get_size()
    pitch = a.get_pitch()
    if b.get_size() != (w, h) or b.get_pitch() != pitch or a.get_bytesize() != b.get_bytesize():
        return [a.get_rect()]
    size = a.get_bytesize()
    ba, bb = a.get_buffer(), b.get_buffer()
    ma, mb = memoryview(ba).cast("B"), memoryview(bb).cast("B")
    step = chunk * size  # bytes in a chunk
    wide = w * size  # bytes of pixels in a row (the rest of the pitch is padding)
    out = []
    try:
        for y0 in (range(0, h, band) if bands is None else [i * band for i in bands]):
            y1 = min(h, y0 + band)
            da, db = ma[y0 * pitch:y1 * pitch].tobytes(), mb[y0 * pitch:y1 * pitch].tobytes()
            if da == db:
                continue
            lo, hi = wide, 0
            for at in range(0, (y1 - y0) * pitch, pitch):
                if da[at:at + wide] == db[at:at + wide]:
                    continue
                for c in range(0, min(lo, wide), step):
                    if da[at + c:at + c + step] != db[at + c:at + c + step]:
                        lo = c
                        break
                for c in range((wide - 1) // step * step, hi - 1, -step):
                    if da[at + c:at + c + step] != db[at + c:at + c + step]:
                        hi = min(wide, c + step)
                        break
            if hi <= lo:  # only the padding differs
                continue
            x0, x1 = lo // size, -(-hi // size)
            out.append(pygame.Rect(x0, y0, x1 - x0, y1 - y0))
    finally:
        ma.release()
        mb.release()
        del ba, bb
    return merge(out, tight=True)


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
    big = smoothscale(small.subsurface((x0, y0, kw, kh)), (n * (kw - 1), n * (kh - 1)))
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
