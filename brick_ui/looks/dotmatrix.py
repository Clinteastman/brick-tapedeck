"""The dot-matrix look: an early-2000s car-stereo LCD, in a "deep" blue (Dec 2026, coarser dots in 0.5.0).

- One dot every 5 px: 204 x 153 dots on the Brick. The Brick's screen is about 400 ppi, so at 4 px with soft
  edges the dots ran together and the screen read as flat blue. 5 px dots with a hard dark gap read as dots
  (mock-ups in Dec 2026; 4 and 6 px were tried too; pitch= still takes 4, not 6: the layouts assume letters
  no taller than 5 px dots).
- Each dot is a square of 4 px with a 1 px dark gap (DOT_SIZE), its corners half lit. No glow: light stays in its
  own dot, as on a real LCD.
- Deep blue: lit (170, 240, 255), unlit (6, 24, 74), gap (1, 4, 18). Unlit dots stay faintly visible.
- A backlight 1.06 in the middle falling to 0.74 at the corners.
- Three steps of text: the chosen thing and the accent fully lit, white text 80%, dim text 60% (lifted so it stays
  readable at every DIMMER step). The chosen row, item or key has no edge round it (on the Brick an edge covered
  letters): it is a fully lit bar with its letters' dots fully off, a dot of bar round every line (mark "inverse",
  the default), or with mark="bright" its text lights fully.
- Off is darker than unlit: an unlit dot shows faintly, an off one is as dark as the gaps. Screens draw unlit
  (the background) as a low level per channel (unlit_drawn()), so a drawn 0 is off; only the inverse bar's letters
  use it.
- The DIMMER dims the backlight, so everything (lit, unlit, gaps) dims by the same step.
- Only what the real display could do: dots, a few shades. Colour pictures sit on top (Painter.picture).

How it stays cheap: screens draw in grey levels (colour() maps each colour to how lit its dots are), and the
Painter puts text, lines, boxes and rings on whole dots (snap). finish() takes one pixel from the middle of each
dot (a nearest-pixel shrink, no averaging), colours the dots (unlit to lit) and the backlight there, grows them
back by nearest pixels and lays the gaps over them. The dots cover whole dots from the top left; the few pixels
left at the right and bottom (1024 and 768 are not whole 5s) are gap, like the edge of a real panel.
"""

from __future__ import annotations

import pygame

from .. import areas
from ..smooth import smoothscale
from .base import DIMMER_TOP, NEEDS, READABLE, ROLES, Look, Preset, blend_fill, contrast

PITCH = 5  # screen px per dot
PITCHES = (4, 5)  # the pitches the look takes; PITCH is the agreed one (6 px letters run into each other)
DOT_SIZE = {4: 3, 5: 4}  # px of each dot that light, by pitch; the rest is the dark gap
BACKLIGHT_MID, BACKLIGHT_EDGE = 1.06, 0.16  # backlight = MID - EDGE x (dx^2 + dy^2), dx and dy -1..1
CORNER = 0.45  # how lit a dot's corner pixels are (dots of 4 px and more), so they look a little round
TEXT_MAX = 0.8  # white text: a step under fully lit, which is for the chosen thing and the accent
DIM_FLOOR = 0.6  # dim text (grey) lit at least this much, so it stays readable (3:1 in red at the top DIMMER)
MARKS = ("inverse", "bright")  # how the chosen row, item or key is marked (Painter.chosen); the first is the default
# (Chris on the Brick, Dec 2026: inverse)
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
    level = level * TEXT_MAX
    return max(level, DIM_FLOOR) if top >= LIFT_FROM else level


def grid_size(w: int, h: int, pitch: int = PITCH) -> tuple[int, int]:
    """How many whole dots across and down fit a w x h screen (204 x 153 at 5 px on the Brick, 256 x 192 at 4)."""
    return max(1, w // pitch), max(1, h // pitch)


def dot_cover(pitch: int = PITCH) -> list[list[float]]:
    """How much of each pixel of one dot is dot (0 or 1, CORNER at the corners): a square of DOT_SIZE px with a
    hard gap round it."""
    size = DOT_SIZE.get(pitch, max(1, pitch - 1))
    gap = pitch - size
    o = gap // 2 + gap % 2
    cover = [[0.0] * pitch for _ in range(pitch)]
    for y in range(o, o + size):
        for x in range(o, o + size):
            cover[y][x] = 1.0
    if size >= 4:
        for y, x in ((o, o), (o, o + size - 1), (o + size - 1, o), (o + size - 1, o + size - 1)):
            cover[y][x] = CORNER
    return cover


def dot_tile(gap: bool = False, pitch: int = PITCH) -> pygame.Surface:
    """One dot as a grey tile: how much is dot (to multiply the dot colours by), or with gap=True how much is gap
    (to multiply the gap colour by and add)."""
    tile = pygame.Surface((pitch, pitch))
    for ty, row in enumerate(dot_cover(pitch)):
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
    return smoothscale(small, (w, h))


_MASKS: dict = {}


def mask_for(w: int, h: int, gap: bool = False, pitch: int = PITCH) -> pygame.Surface:
    """The dot mask (or with gap=True the gap mask) over w x h px of dots, made once."""
    key = (w, h, gap, pitch)
    if key not in _MASKS:
        from .vfd import tiled

        _MASKS[key] = tiled(dot_tile(gap, pitch), w, h)
    return _MASKS[key]


def mid(colour) -> tuple:
    """A colour in the middle of the backlight (MID times brighter)."""
    return tuple(min(255, round(c * BACKLIGHT_MID)) for c in colour)


class DotMatrix(Look):
    name = "dotmatrix"
    title = "Dot-matrix"
    digits = "lines"
    snap = PITCH
    GRID = PITCH
    PRESETS = (
        Preset("blue", "Blue", (170, 240, 255), (170, 240, 255), unlit=(6, 24, 74), gap=(1, 4, 18)),
        Preset("green", "Green", (190, 255, 150), (190, 255, 150), unlit=(8, 38, 10), gap=(2, 8, 2)),
        Preset("amber", "Amber", (255, 205, 110), (255, 205, 110), unlit=(48, 22, 2), gap=(10, 4, 0)),
        Preset("red", "Red", (255, 120, 100), (255, 120, 100), unlit=(52, 6, 8), gap=(10, 1, 2)),
    )

    mark = MARKS[0]

    def __init__(self, dimmer: int = DIMMER_TOP, colour: str | None = None, pitch: int = PITCH,
                 mark: str | None = None):
        super().__init__(dimmer, colour)
        if pitch not in PITCHES:
            raise ValueError("dot pitch %r: the dot-matrix look takes %s px" % (pitch, ", ".join(map(str, PITCHES))))
        if mark is not None:
            if mark not in MARKS:
                raise ValueError("mark %r: the dot-matrix look marks with %s" % (mark, " or ".join(MARKS)))
            self.mark = mark
        self.pitch = self.snap = self.GRID = self.REACH = pitch
        self._size = None
        self._grid = (0, 0)
        self.mask = None
        self.back = None
        self._bright = (None, 1.0)
        self._unlit = (None, (0, 0, 0))
        self._gap = (None, None)
        # kept between frames for partial finishes: the dots as drawn (grey) and in their finished colours
        self._dots = self._lit = None

    def unlit_drawn(self) -> tuple:
        """How an unlit dot is drawn (per channel, as the finish runs from off to lit): a drawn 0 is off."""
        key = self.preset
        if self._unlit[0] != key:
            lit, unlit, off = mid(self.preset.lit), mid(self.preset.unlit), mid(self.preset.gap)
            self._unlit = (key, tuple(round(255 * max(0, u - o) / max(1, c - o)) for c, u, o in zip(lit, unlit, off)))
        return self._unlit[1]

    def map_colour(self, rgb: tuple) -> tuple:
        level = dot_level(rgb)
        return tuple(round(u + level * (255 - u)) for u in self.unlit_drawn())

    @property
    def ghost(self) -> tuple:
        return self.unlit_drawn()  # unlit segments: unlit dots

    def marked(self, shown: tuple, dark: bool) -> tuple:
        """Text in the chosen thing: dark dots on the lit bar, or lit fully if it is text (white text and up; dim
        text stays dim)."""
        if dark:
            return (0, 0, 0)  # off
        return (255, 255, 255) if shown[0] >= self.colour((242, 242, 242))[0] else shown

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
        """The colour of a dot lit this much, at this DIMMER step (middle of the backlight)."""
        lit, unlit = mid(self.preset.lit), mid(self.preset.unlit)
        f = self.bright() if f is None else f
        return tuple(min(255, round(f * (u + level * (c - u)))) for c, u in zip(lit, unlit))

    def shown(self, rgb) -> tuple:
        return self.dot(dot_level(rgb))

    def background(self) -> tuple:
        return self.dot(0.0)

    def picture(self, img):
        """A PIL picture as part of the display: grey, 6 shades (picture_as_dots does dots properly)."""
        from PIL import Image

        grey = img.convert("L").point(lambda v: round(v / 51) * 51)
        return Image.merge("RGB", [grey.point(lambda v, u=u: round(u + v * (255 - u) / 255)) for u in self.unlit_drawn()])

    def surface(self, surf: pygame.Surface) -> pygame.Surface:
        out = pygame.transform.grayscale(surf.convert(24) if surf.get_bitsize() < 24 else surf)
        u = self.unlit_drawn()
        blend_fill(out, tuple(255 - c for c in u), pygame.BLEND_MULT)  # black is unlit, not off
        blend_fill(out, u, pygame.BLEND_ADD)
        return out

    def grid(self, size) -> tuple[int, int]:
        """Dots across and down for a screen size."""
        return grid_size(size[0], size[1], self.pitch)

    def area(self) -> pygame.Rect:
        """The px the dots cover (from the top left); the rest of the screen is gap."""
        dw, dh = self._grid
        return pygame.Rect(0, 0, dw * self.pitch, dh * self.pitch)

    def prepare(self, size) -> None:
        w, h = size
        dw, dh = self._grid = self.grid(size)
        p = self.pitch
        self.mask = mask_for(dw * p, dh * p, pitch=p)
        self.back = backlight(dw, dh)
        self._dots = self._lit = None  # made in finish(), in the frame's own pixel format
        self._layers_ok = False
        self._size = (w, h)

    REACH = PITCH  # a partial finish writes up to a dot past the cells of its rects (things move onto whole dots)

    def partial_ok(self, w: int, h: int) -> bool:
        return True  # the dots need not fill the screen: the edge left over is gap

    def finish(self, s: pygame.Surface, changed=None) -> None:
        """The dots taken from the frame (one pixel each, from its middle), coloured, the backlight, grown back by
        nearest pixels, the gaps laid over. With changed (see Look.finish), only the dots those rects touch are
        redone."""
        w, h = s.get_size()
        if self._size != (w, h):
            self.prepare((w, h))
        if self._dots is None or self._dots.get_bitsize() != s.get_bitsize() or                 self._dots.get_flags() & pygame.SRCALPHA != s.get_flags() & pygame.SRCALPHA:
            # the frame's own format, so the dots grown back into it keep its alpha (a GPU frame has one)
            alpha = s.get_flags() & pygame.SRCALPHA
            self._dots = pygame.Surface(self._grid, alpha, s)
            self._lit = pygame.Surface(self._grid, alpha, s)
            self._lit.fill((0, 0, 0, 255))  # blits onto it keep its alpha: opaque, as the frame grown from it
            self._layers_ok = False
        rects = self.start(s, changed)
        p, o = self.pitch, self.pitch // 2
        dw, dh = self._grid
        dots = pygame.Rect(0, 0, dw, dh)
        if rects is None:
            self._sample(s, self.area(), dots)
            self._lit.blit(self._coloured(dots), (0, 0))
            self._layers_ok = True
            self._show(s, dots)
            self._edge(s, [s.get_rect()])
            return
        area, bounds = self.area(), s.get_rect()
        # the Painter puts things on whole dots, up to half a dot from where they were asked for: so the dots half a
        # dot round each rect are redone too (what was drawn there is on screen as drawn, not yet as dots)
        rects = [areas.grown(r, o, bounds) for r in rects]
        cells = areas.merge((areas.aligned(r, p, area) for r in rects), tight=True)
        for a in cells:
            if not (a.w and a.h):
                continue
            d = areas.scaled(a, p)
            self._sample(self._raw, a, d)
            self._lit.blit(self._coloured(d), d)
            self._show(s, d)
        self._edge(s, rects)

    def _sample(self, src: pygame.Surface, a: pygame.Rect, d: pygame.Rect) -> None:
        """The middle pixel of each dot of a (px, on whole dots) into self._dots at d (dots). Nearest scaling takes
        the first pixel of each dot, so the source is moved half a dot; where that runs past the frame (a last dot
        column or row that reaches its edge, as at 4 px on the Brick) those dots are taken on their own."""
        p, o = self.pitch, self.pitch // 2
        moved, bounds = a.move(o, o), src.get_rect()
        if bounds.contains(moved):
            pygame.transform.scale(src.subsurface(moved), d.size, self._dots.subsurface(d))
            return
        cw = d.w - (1 if moved.right > bounds.right else 0)
        ch = d.h - (1 if moved.bottom > bounds.bottom else 0)
        scale = pygame.transform.scale
        if cw and ch:
            scale(src.subsurface(moved.x, moved.y, cw * p, ch * p), (cw, ch), self._dots.subsurface(d.x, d.y, cw, ch))
        if cw < d.w and ch:  # the last column, a pixel wide
            scale(src.subsurface(moved.x + cw * p, moved.y, 1, ch * p), (1, ch),
                  self._dots.subsurface(d.x + cw, d.y, 1, ch))
        if ch < d.h and cw:  # the last row
            scale(src.subsurface(moved.x, moved.y + ch * p, cw * p, 1), (cw, 1),
                  self._dots.subsurface(d.x, d.y + ch, cw, 1))
        if cw < d.w and ch < d.h:  # the corner
            self._dots.set_at((d.x + cw, d.y + ch), src.get_at((moved.x + cw * p, moved.y + ch * p)))

    def _coloured(self, d: pygame.Rect) -> pygame.Surface:
        """Dots d (in dots) in their colours: off to lit (unlit is drawn a little above off), the backlight and the
        DIMMER."""
        lit, off = mid(self.preset.lit), mid(self.preset.gap)
        out = self._dots.subsurface(d).copy()
        blend_fill(out, tuple(max(0, c - o) for c, o in zip(lit, off)), pygame.BLEND_MULT)
        blend_fill(out, off, pygame.BLEND_ADD)
        out.blit(self.back, (0, 0), d, special_flags=pygame.BLEND_MULT)
        f = self.bright()
        if f < 1.0:
            v = round(255 * f)
            blend_fill(out, (v, v, v), pygame.BLEND_MULT)
        return out

    def _gap_colour(self) -> tuple:
        return tuple(round(c * self.bright()) for c in self.preset.gap)

    def _show(self, s: pygame.Surface, d: pygame.Rect) -> None:
        """The finished pixels of dots d: grown by nearest pixels, then the gaps over them."""
        p = self.pitch
        g = pygame.Rect(d.x * p, d.y * p, d.w * p, d.h * p)
        pygame.transform.scale(self._lit.subsurface(d), g.size, s.subsurface(g))
        gap = self._gap_colour()
        if any(gap):
            # dots x cover + gap colour x (1 - cover) is an alpha blend of the gap colour, alpha 1 - cover: one
            # pass instead of a multiply and an add
            s.blit(self._gap_layer(gap), g, g)
        else:
            s.blit(self.mask, g, g, special_flags=pygame.BLEND_MULT)

    def _edge(self, s: pygame.Surface, rects) -> None:
        """The px past the last whole dot (right and bottom), in the gap colour, where rects touch them."""
        area, bounds = self.area(), s.get_rect()
        right = pygame.Rect(area.right, 0, bounds.w - area.right, bounds.h)
        bottom = pygame.Rect(0, area.bottom, area.right, bounds.h - area.bottom)
        gap = self._gap_colour()
        for edge in (right, bottom):
            if edge.w and edge.h:
                for r in rects:
                    part = edge.clip(r)
                    if part.w and part.h:
                        s.fill(gap, part)

    def _gap_layer(self, gap) -> pygame.Surface:
        """The gap colour with alpha = how much of each pixel is gap, over the dots, to blend over them; made once
        per gap colour (COLOUR and DIMMER)."""
        area = self.area()
        key = (gap, area.size, self.pitch)
        if self._gap[0] != key:
            p = self.pitch
            tile = pygame.Surface((p, p), pygame.SRCALPHA, 32)
            for ty, row in enumerate(dot_cover(p)):
                for tx, c in enumerate(row):
                    tile.set_at((tx, ty), gap + (round(255 * (1 - c)),))
            # tiled by copying (BLEND_RGBA_MAX onto clear pixels), not blending, so the alpha is kept as it is
            strip = pygame.Surface((area.w, p), pygame.SRCALPHA, 32)
            for x in range(0, area.w, p):
                strip.blit(tile, (x, 0), special_flags=pygame.BLEND_RGBA_MAX)
            layer = pygame.Surface(area.size, pygame.SRCALPHA, 32)
            for y in range(0, area.h, p):
                layer.blit(strip, (0, y), special_flags=pygame.BLEND_RGBA_MAX)
            self._gap = (key, layer)
        return self._gap[1]
