"""The dot-matrix look: an early-2000s car-stereo LCD, in a "deep" blue (Dec 2026).


- 256 x 192 dots, one every 4 px: about a real car-stereo dot on the Brick's screen.
- Deep blue: lit (170, 240, 255), unlit (6, 24, 74), gap (1, 4, 18). Unlit dots are a deeper blue so lit dots pop.
- Rounded-square dots with dark gaps between them (the gap colour, not a share of the dot's light, so lit dots
  stand out as dots), a glow added after the dots are coloured (so the brightest dots go past the lit colour and
  pop), a backlight 1.06 in the middle falling to 0.74 at the corners. All as the agreed mock-up
  (brick-notes tools/lcd_mockup.py, "deep").
- White text lights its dots fully; dim text is lifted so it stays readable at every DIMMER step.
- The DIMMER dims the backlight, so everything (lit, unlit, gaps) dims by the same step.
- Only what the real display could do: dots, a few shades. Colour pictures sit on top (Painter.picture).

How it stays fast: screens draw in grey levels (colour() maps each colour to how lit its dots are). finish()
shrinks the frame to the dot grid, colours the dots (unlit to lit), adds the glow and the backlight there, grows
it back by nearest pixels, multiplies by a dot mask made once and adds the gaps. Text is placed on the dot grid (snap = 4), so the 4 px
pixel letters land one letter pixel per dot.
"""

from __future__ import annotations

import pygame

from .base import DIMMER_TOP, NEEDS, READABLE, ROLES, Look, Preset, contrast

PITCH = 4  # screen px per dot
GLOW = 0.175  # the glow of lit dots, in the lit colour, added after the dots are coloured
BACKLIGHT_MID, BACKLIGHT_EDGE = 1.06, 0.16  # backlight = MID - EDGE x (dx^2 + dy^2), dx and dy -1..1
TEXT_MAX = 1.0  # white text lights fully, as in the mock-up
DIM_FLOOR = 0.7  # dim text (grey) lit at least this much, so it stays readable
LIFT_FROM = 0.4  # greys from this brightness up are text and get the lift; darker ones are rules and marks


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


def dot_cover() -> list[list[float]]:
    """How much of each pixel of one dot is dot (0..1): the mock-up's rounded square, from 1/16 to 14/16 of the
    dot with corners of radius 3/16, worked out at 4x and averaged."""
    s = 4
    n = PITCH * s
    lo_edge, hi_edge, radius = n / 16, 14 * n / 16, 3 * n / 16
    lo, hi = lo_edge + radius, hi_edge - radius
    cover = []
    for ty in range(PITCH):
        row = []
        for tx in range(PITCH):
            inside = 0
            for sy in range(s):
                for sx in range(s):
                    x, y = tx * s + sx + 0.5, ty * s + sy + 0.5
                    dx = max(lo - x, 0, x - hi)
                    dy = max(lo - y, 0, y - hi)
                    inside += dx * dx + dy * dy <= radius * radius and lo_edge <= x <= hi_edge and \
                        lo_edge <= y <= hi_edge
            row.append(inside / (s * s))
        cover.append(row)
    return cover


def dot_tile(gap: bool = False) -> pygame.Surface:
    """One dot as a grey tile: how much is dot (to multiply the dot colours by), or with gap=True how much is gap
    (to multiply the gap colour by and add)."""
    tile = pygame.Surface((PITCH, PITCH))
    for ty, row in enumerate(dot_cover()):
        for tx, c in enumerate(row):
            v = round(255 * (1 - c if gap else c))
            tile.set_at((tx, ty), (v, v, v))
    return tile


def backlight(w: int, h: int) -> pygame.Surface:
    """Brightest in the middle: (MID - EDGE x (dx^2 + dy^2)) / MID, dx and dy -1..1 from the middle (the colours
    are made MID times brighter, so the middle is MID). Made small, then smoothed up to the dot grid."""
    sw, sh = 32, 24
    small = pygame.Surface((sw, sh))
    for y in range(sh):
        for x in range(sw):
            dx, dy = (x + 0.5) / sw * 2 - 1, (y + 0.5) / sh * 2 - 1
            v = round(255 * (BACKLIGHT_MID - BACKLIGHT_EDGE * (dx * dx + dy * dy)) / BACKLIGHT_MID)
            small.set_at((x, y), (v, v, v))
    return pygame.transform.smoothscale(small, (w, h))


_MASKS: dict = {}


def mask_for(w: int, h: int, gap: bool = False) -> pygame.Surface:
    """The dot mask (or with gap=True the gap mask) over a whole screen, made once."""
    if (w, h, gap) not in _MASKS:
        from .vfd import tiled

        _MASKS[(w, h, gap)] = tiled(dot_tile(gap), w, h)
    return _MASKS[(w, h, gap)]


def mid(colour) -> tuple:
    """A colour in the middle of the backlight (MID times brighter)."""
    return tuple(min(255, round(c * BACKLIGHT_MID)) for c in colour)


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
        self.gaps = None
        self.back = None
        self._bright = (None, 1.0)
        self._gap = (None, None)

    def map_colour(self, rgb: tuple) -> tuple:
        v = round(255 * dot_level(rgb))
        return (v, v, v)

    def bright(self) -> float:
        """How bright the backlight is at this DIMMER step: the step, raised if need be so every text role keeps
        READABLE contrast (the backlight dims the unlit dots too, so contrast falls only a little)."""
        key = (self.preset, self.dimmer)
        if self._bright[0] == key:
            return self._bright[1]
        f = self.light
        while f < 1.0 and any(contrast(self.dot(dot_level(ROLES[r]), f), self.dot(0.0, f), self.flare) < READABLE
                              for r in NEEDS):
            f = min(1.0, f + 0.01)
        self._bright = (key, f)
        return f

    def dot(self, level: float, f: float | None = None) -> tuple:
        """The colour of a dot lit this much, at this DIMMER step (middle of the backlight; the glow left out)."""
        lit, unlit = mid(self.preset.lit), mid(self.preset.unlit)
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
        self.gaps = mask_for(w, h, gap=True)
        self.back = backlight(w // PITCH, h // PITCH)
        self._size = (w, h)

    def finish(self, s: pygame.Surface) -> None:
        w, h = s.get_size()
        if self._size != (w, h):
            self.prepare((w, h))
        dw, dh = w // PITCH, h // PITCH
        dots = pygame.transform.smoothscale(pygame.transform.scale(s, (w // 2, h // 2)), (dw, dh))
        glow = pygame.transform.smoothscale(dots, (dw // 2, dh // 2))
        lit, unlit = mid(self.preset.lit), mid(self.preset.unlit)
        glow.fill(tuple(round(c * GLOW) for c in lit), special_flags=pygame.BLEND_MULT)
        f = self.bright()
        dots.fill(tuple(max(0, c - u) for c, u in zip(lit, unlit)), special_flags=pygame.BLEND_MULT)
        dots.fill(unlit, special_flags=pygame.BLEND_ADD)
        from .vfd import grow

        grow(dots, glow, 2)  # after the colour, so the brightest dots go past lit
        dots.blit(self.back, (0, 0), special_flags=pygame.BLEND_MULT)
        if f < 1.0:
            v = round(255 * f)
            dots.fill((v, v, v), special_flags=pygame.BLEND_MULT)
        pygame.transform.scale(dots, (w, h), s)
        s.blit(self.mask, (0, 0), special_flags=pygame.BLEND_MULT)
        gap = tuple(round(c * f) for c in self.preset.gap)
        if any(gap):
            s.blit(self._gap_layer(gap), (0, 0), special_flags=pygame.BLEND_ADD)

    def _gap_layer(self, gap) -> pygame.Surface:
        """The gaps in their colour, full size, made once per gap colour (COLOUR and DIMMER)."""
        if self._gap[0] != (gap, self._size):
            layer = self.gaps.copy()
            layer.fill(gap, special_flags=pygame.BLEND_MULT)
            self._gap = ((gap, self._size), layer)
        return self._gap[1]
