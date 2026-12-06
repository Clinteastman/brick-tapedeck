"""The dot-matrix look: an early-2000s car-stereo LCD, in a "deep" blue (Dec 2026).


- 256 x 192 dots, one every 4 px: about a real car-stereo dot on the Brick's screen.
- Deep blue: lit (170, 240, 255), unlit (6, 24, 74), gap (1, 4, 18). Unlit dots are a deeper blue so lit dots pop.
- Rounded-square dots, a small glow, a backlight a little brighter in the middle.
- Dim text is lifted so it stays readable at every DIMMER step.
- Only what the real display could do: dots, a few shades. Colour pictures sit on top (Painter.picture).

How it stays fast: screens draw in grey levels (colour() maps each colour to how lit its dots are). finish()
shrinks the frame to the dot grid, colours the dots (unlit to lit) and the backlight there, grows it back by
nearest pixels and multiplies by a dot mask made once. Text is placed on the dot grid (snap = 4), so the 4 px
pixel letters land one letter pixel per dot.
"""

from __future__ import annotations

import pygame

from .base import DIMMER_TOP, NEEDS, READABLE, ROLES, Look, Preset, contrast

PITCH = 4  # screen px per dot
DOT_GAP = 0.22  # how much of the dot's light the gap between dots shows (gap ~ unlit x 0.22)
GLOW = 0.175
BACKLIGHT_EDGE = 0.16  # the backlight is this much darker at the corners than in the middle
TEXT_MAX = 0.9  # white text; the accent and strong colours light fully
DIM_FLOOR = 0.7  # dim text (grey) lit at least this much, so it stays readable
LIFT_FROM = 0.4  # greys from this brightness up are text and get the lift; darker ones are rules and marks
DIMMER_CURVE = 0.6  # a backlight dims everything; factor = step ** 0.6 keeps contrast at the lowest step


def dot_level(rgb) -> float:
    """How lit the dots for a colour are, 0 to 1."""
    r, g, b = (v / 255 for v in rgb[:3])
    top = max(r, g, b)
    if top <= 0.02:
        return 0.0
    strong = top - min(r, g, b) > 0.35 * top
    level = min(1.0, max(0.0, (top - 0.1) / 0.85)) ** 0.6
    if strong:
        return level
    level = min(level, TEXT_MAX)
    return max(level, DIM_FLOOR) if top >= LIFT_FROM else level


def dot_tile() -> pygame.Surface:
    """One dot as a grey tile to multiply by: a rounded square (inset 1/16, corner radius 3/16 of the dot),
    worked out at 4x and averaged; the gap lets DOT_GAP through."""
    s = 4
    n = PITCH * s
    inset, radius = n / 16, 3 * n / 16
    tile = pygame.Surface((PITCH, PITCH))
    for ty in range(PITCH):
        for tx in range(PITCH):
            inside = 0
            for sy in range(s):
                for sx in range(s):
                    x, y = tx * s + sx + 0.5, ty * s + sy + 0.5
                    lo, hi = inset + radius, n - inset - radius
                    dx = max(lo - x, 0, x - hi)
                    dy = max(lo - y, 0, y - hi)
                    inside += dx * dx + dy * dy <= radius * radius and inset <= x <= n - inset and \
                        inset <= y <= n - inset
            v = round(255 * (DOT_GAP + (1 - DOT_GAP) * inside / (s * s)))
            tile.set_at((tx, ty), (v, v, v))
    return tile


def backlight(w: int, h: int) -> pygame.Surface:
    """Brightest in the middle: 1 - EDGE x (dx^2 + dy^2), dx and dy -1..1 from the middle. Made small, then
    smoothed up to the dot grid."""
    sw, sh = 32, 24
    small = pygame.Surface((sw, sh))
    for y in range(sh):
        for x in range(sw):
            dx, dy = (x + 0.5) / sw * 2 - 1, (y + 0.5) / sh * 2 - 1
            v = round(255 * (1 - BACKLIGHT_EDGE * (dx * dx + dy * dy) / 2))
            small.set_at((x, y), (v, v, v))
    return pygame.transform.smoothscale(small, (w, h))


_MASKS: dict = {}


def mask_for(w: int, h: int) -> pygame.Surface:
    if (w, h) not in _MASKS:
        from .vfd import tiled

        _MASKS[(w, h)] = tiled(dot_tile(), w, h)
    return _MASKS[(w, h)]


class DotMatrix(Look):
    name = "dotmatrix"
    title = "Dot-matrix"
    digits = "lines"
    snap = PITCH
    ghost = (0, 0, 0)
    PRESETS = (
        Preset("blue", "Blue", (170, 240, 255), (170, 240, 255), unlit=(6, 24, 74), gap=(1, 4, 18)),
        Preset("green", "Green", (190, 255, 150), (190, 255, 150), unlit=(8, 38, 10), gap=(2, 8, 2)),
        Preset("amber", "Amber", (255, 205, 110), (255, 205, 110), unlit=(48, 22, 2), gap=(10, 4, 0)),
        Preset("red", "Red", (255, 120, 100), (255, 120, 100), unlit=(52, 6, 8), gap=(10, 1, 2)),
    )

    def __init__(self, dimmer: int = DIMMER_TOP, colour: str | None = None):
        super().__init__(dimmer, colour)
        self._size = None
        self.mask = None
        self.back = None
        self._bright = (None, 1.0)

    def map_colour(self, rgb: tuple) -> tuple:
        v = round(255 * dot_level(rgb))
        return (v, v, v)

    def bright(self) -> float:
        """How bright the backlight is at this DIMMER step: step ** 0.6, raised if need be so every text role
        keeps READABLE contrast (a backlight dims the unlit dots too, so contrast falls only a little)."""
        key = (self.preset, self.dimmer)
        if self._bright[0] == key:
            return self._bright[1]
        f = self.light ** DIMMER_CURVE
        while f < 1.0 and any(contrast(self.dot(dot_level(ROLES[r]), f), self.dot(0.0, f)) < READABLE
                              for r in NEEDS):
            f = min(1.0, f + 0.01)
        self._bright = (key, f)
        return f

    def dot(self, level: float, f: float | None = None) -> tuple:
        """The colour of a dot lit this much, at this DIMMER step (middle of the backlight)."""
        lit, unlit = self.preset.lit, self.preset.unlit
        f = self.bright() if f is None else f
        return tuple(min(255, round(f * (u + level * (c - u)))) for c, u in zip(lit, unlit))

    def shown(self, rgb) -> tuple:
        return self.dot(dot_level(rgb))

    def background(self) -> tuple:
        return self.dot(0.0)

    def picture(self, img):
        """A PIL picture as part of the display: grey, 6 shades (picture_as_dots does dots properly)."""
        grey = img.convert("L").point(lambda v: round(v / 51) * 51)
        return grey.convert("RGB")

    def surface(self, surf: pygame.Surface) -> pygame.Surface:
        return pygame.transform.grayscale(surf.convert(24) if surf.get_bitsize() < 24 else surf)

    def prepare(self, size) -> None:
        w, h = size
        self.mask = mask_for(w, h)
        self.back = backlight(w // PITCH, h // PITCH)
        self._size = (w, h)

    def finish(self, s: pygame.Surface) -> None:
        w, h = s.get_size()
        if self._size != (w, h):
            self.prepare((w, h))
        dw, dh = w // PITCH, h // PITCH
        dots = pygame.transform.smoothscale(pygame.transform.scale(s, (w // 2, h // 2)), (dw, dh))
        glow = pygame.transform.smoothscale(dots, (dw // 2, dh // 2))
        g = round(255 * GLOW)
        glow.fill((g, g, g), special_flags=pygame.BLEND_MULT)
        from .vfd import grow

        grow(dots, glow, 2)
        lit, unlit = self.preset.lit, self.preset.unlit
        f = self.bright()
        dots.fill(tuple(max(0, c - u) for c, u in zip(lit, unlit)), special_flags=pygame.BLEND_MULT)
        dots.fill(unlit, special_flags=pygame.BLEND_ADD)
        dots.blit(self.back, (0, 0), special_flags=pygame.BLEND_MULT)
        if f < 1.0:
            v = round(255 * f)
            dots.fill((v, v, v), special_flags=pygame.BLEND_MULT)
        pygame.transform.scale(dots, (w, h), s)
        s.blit(self.mask, (0, 0), special_flags=pygame.BLEND_MULT)
