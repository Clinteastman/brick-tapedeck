"""What every look has: COLOUR presets, a DIMMER, a colour map, and a finish laid over the frame.

How a look works, so it is quick enough for every frame on the Brick:
- While a screen draws, every colour goes through look.colour(c). That is a dictionary lookup after the first
  time, so it costs nothing per pixel.
- Once the frame is drawn, look.finish(surface) lays the look's texture over it: surfaces made once at start
  (mesh, wires, glass, dots) blitted with blend modes, and glow made by shrinking and growing the frame with
  smoothscale. Nothing works pixel by pixel in Python per frame.
- DIMMER steps 1..TOP. TOP is the agreed level. Lower steps dim the whole display evenly, as a real VFD or
  backlight dimmer does: text, marks, glass, unlit segments and dots all by the same factor (step 1 is 30%, for a
  dark room). No text colour is dimmed below 3:1 contrast with the background as it is shown at that step
  (floored()), so every look, colour and step stays readable by construction; tests check it. At TOP the contrast
  is WCAG's; below TOP it is worked out for a dark room (DARK_FLARE): WCAG adds 0.05 for the room's light falling
  on the screen, which no dimmed screen can beat, and is why a dimmer would otherwise do nothing.
- COLOUR: each look has presets (a small palette each). The first is the agreed one.

The rule for every look: a look only does what the real display could do. A full-colour
picture is never forced through a look; it sits on top in its true colours, like a printed label or a window in
front of the display (Painter.picture does this by default).
"""

from __future__ import annotations

from dataclasses import dataclass

import pygame

# like the DIMMER button on an old hi-fi: TOP is the agreed level, the others dim the light
DIMMER_STEPS = {1: 0.3, 2: 0.5, 3: 0.72, 4: 1.0}
DIMMER_TOP = max(DIMMER_STEPS)

# the house palette, as screens draw it (style.py); a look maps these to what it shows
_INK, _DIM, _AMBER, _LINE, _BG = (242, 242, 242), (140, 140, 140), (255, 150, 30), (70, 70, 70), (0, 0, 0)
ROLES = {"text": _INK, "dim text": _DIM, "accent": _AMBER, "rule": _LINE}
# the least contrast each role keeps against the background, at every DIMMER step and COLOUR. 3:1 is the WCAG
# ratio for large text; our pixel letters are large and bold (size 3 is 21 px with 3 px strokes). Even the agreed
# VFD level has its amber accent at about 4:1, so 4.5 cannot be the bar.
READABLE = 3.0
NEEDS = {"text": READABLE, "dim text": READABLE, "accent": READABLE}
WCAG_FLARE = 0.05  # WCAG's allowance for room light on the screen (a lit room)
DARK_FLARE = 0.005  # the same in a dark room, where the lower DIMMER steps are for
TEXT_FROM = 100  # colours at least this bright (their brightest channel) are text and kept readable; darker ones
# (rules, unlit marks) may dim further


def next_dimmer(step: int) -> int:
    """The step after this one, round from TOP back to 1, as the hi-fi button does."""
    step = step if step in DIMMER_STEPS else DIMMER_TOP
    return step % DIMMER_TOP + 1


@dataclass(frozen=True)
class Preset:
    """One COLOUR choice for a look. What each colour means depends on the look:
    lit: the main light (plain: text); accent: the chosen item and warm colours; unlit: off segments or dots;
    gap: between dots; glass: the background."""
    name: str
    title: str
    lit: tuple
    accent: tuple
    unlit: tuple = (0, 0, 0)
    gap: tuple = (0, 0, 0)
    glass: tuple = (0, 0, 0)


def luminance(rgb) -> float:
    def lin(v):
        v /= 255
        return v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4
    r, g, b = (lin(v) for v in rgb[:3])
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


_SOLID: dict = {}


def blend_fill(surf: pygame.Surface, colour, flags: int, rect=None) -> None:
    """surf.fill(colour, rect, special_flags=flags), done as a blit of a kept surface of that colour: on the
    Brick's CPU a blended fill is about 8 times slower than a blended blit (256 x 192: 3.4 ms against 0.4)."""
    rect = surf.get_rect() if rect is None else pygame.Rect(rect).clip(surf.get_rect())
    if rect.w <= 0 or rect.h <= 0:
        return
    key = (rect.size, tuple(colour))
    solid = _SOLID.get(key)
    if solid is None:
        if len(_SOLID) > 64:
            _SOLID.clear()
        solid = _SOLID[key] = pygame.Surface(rect.size)
        solid.fill(colour)
    surf.blit(solid, rect, special_flags=flags)


def contrast(a, b, flare: float = WCAG_FLARE) -> float:
    """The WCAG contrast ratio of two colours, 1 to 21. flare: the room's light on the screen (DARK_FLARE for a
    dark room)."""
    la, lb = sorted((luminance(a), luminance(b)), reverse=True)
    return (la + flare) / (lb + flare)


class Look:
    """The plain look: the house colours (the accent swapped by the COLOUR preset), dimmed by the DIMMER. Other
    looks change map_colour() and finish()."""

    name = "plain"
    title = "Plain"
    ghost = (22, 22, 22)  # how unlit segments are drawn (only looks with ghosts use it)
    digits = "lines"  # big numbers: "lines" (thin strokes, OP-1 style) or "segments" (7-segment counter)
    snap = 1  # text is placed on a grid this many px wide (a dot-matrix look puts letters on its dots)
    mark = "box"  # how Painter.chosen() marks the chosen row, item or key: "box" an edge (dot-matrix: see there)
    MESHES: tuple[str, ...] = ()  # the meshes over the light this look offers (the MESH setting); none here
    mesh_name = None
    PRESETS = (
        Preset("amber", "Amber", _INK, _AMBER),
        Preset("blue", "Blue", _INK, (90, 170, 255)),
        Preset("green", "Green", _INK, (80, 220, 120)),
        Preset("red", "Red", _INK, (255, 90, 70)),
    )

    def __init__(self, dimmer: int = DIMMER_TOP, colour: str | None = None):
        self.dimmer = dimmer if dimmer in DIMMER_STEPS else DIMMER_TOP
        self.preset = self.find_preset(colour)
        self._map: dict = {}
        self._raw = None  # the frame as drawn, kept once partial finishes start (finish(s, changed))
        self._layers_ok = False  # the look's kept layers match _raw, so a partial finish can use them
        self._partial = False  # finish() has been given changed rects: keep every layer up to date
        self.redone = None  # the changed rects the last partial finish redid; None: it finished the whole frame

    @classmethod
    def find_preset(cls, name: str | None) -> Preset:
        """The preset by name; the first (the agreed one) for an unknown name."""
        for p in cls.PRESETS:
            if p.name == name:
                return p
        return cls.PRESETS[0]

    @classmethod
    def colours(cls) -> tuple[str, ...]:
        return tuple(p.name for p in cls.PRESETS)

    @property
    def light(self) -> float:
        """How bright the light is at this DIMMER step, 0 to 1 (for the brightest parts)."""
        return DIMMER_STEPS[self.dimmer]

    @property
    def flare(self) -> float:
        """The room light contrast is worked out with: a lit room at TOP, a dark one at the lower steps."""
        return WCAG_FLARE if self.dimmer >= DIMMER_TOP else DARK_FLARE

    def factor(self, brightness: float) -> float:
        """How much the DIMMER takes a part of this brightness (0 to 1) down: every part by the same step, as a
        real dimmer does (floored() then keeps text readable)."""
        return self.light

    def set_dimmer(self, step: int) -> None:
        step = step if step in DIMMER_STEPS else DIMMER_TOP
        if step != self.dimmer:
            self.dimmer = step
            self._map.clear()
            self._layers_ok = False
            self.changed()

    def set_colour(self, name: str) -> None:
        preset = self.find_preset(name)
        if preset != self.preset:
            self.preset = preset
            self._map.clear()
            self._layers_ok = False
            self.changed()

    def colour(self, colour) -> tuple:
        """The colour as this look draws it."""
        key = tuple(colour[:3])
        got = self._map.get(key)
        if got is None:
            if len(self._map) > 4096:  # a fade through many colours: start again rather than grow
                self._map.clear()
            got = self._map[key] = self.map_colour(key)
        return got

    def floored(self, make, f: float, text: bool = True) -> float:
        """The DIMMER factor f, raised just enough that make(f) (a drawn colour) still shows at READABLE contrast
        against the background. Only for text colours; marks and rules may dim further."""
        if not text or f >= 1.0:
            return f
        bg = self.background()
        if contrast(self.through(make(f)), bg, self.flare) >= READABLE:
            return f
        lo, hi = f, 1.0
        for _ in range(12):
            mid = (lo + hi) / 2
            if contrast(self.through(make(mid)), bg, self.flare) >= READABLE:
                hi = mid
            else:
                lo = mid
        return hi

    def map_colour(self, rgb: tuple) -> tuple:
        if rgb == _AMBER:
            rgb = self.preset.accent

        def make(f):
            return tuple(min(255, round(v * f)) for v in rgb)

        return make(self.floored(make, self.factor(max(rgb) / 255), max(rgb) >= TEXT_FROM))

    def through(self, drawn) -> tuple:
        """About how a drawn colour ends up on screen once finished (for contrast checks)."""
        return tuple(drawn[:3])

    def shown(self, rgb) -> tuple:
        """About how a colour of the house palette ends up on screen once finished."""
        return self.through(self.colour(rgb))

    def background(self) -> tuple:
        """About how the background ends up on screen."""
        return (0, 0, 0)

    def readability(self) -> list[tuple[str, float, float]]:
        """(role, contrast against the background, least it needs) for text, dim text and accent."""
        bg = self.background()
        return [(role, contrast(self.shown(ROLES[role]), bg, self.flare), need) for role, need in NEEDS.items()]

    def readable(self) -> bool:
        return all(ratio >= need for _role, ratio, need in self.readability())

    def picture(self, img):
        """A PIL picture drawn in this look (only for pictures that are part of the display; colour pictures sit
        on top instead)."""
        if self.light >= 1.0:
            return img
        from PIL import Image

        d = self.light
        return Image.eval(img.convert("RGB"), lambda v: round(v * d))

    def surface(self, surf: pygame.Surface) -> pygame.Surface:
        """A pygame picture drawn in this look (a new surface; the one given is left alone)."""
        out = surf.copy()
        if self.light < 1.0:
            v = round(255 * self.light)
            out.fill((v, v, v), special_flags=pygame.BLEND_MULT)
        return out

    def changed(self) -> None:
        """Call when the screen or the chosen item changes: a look that keeps work between frames (the VFD's
        glow) redoes it on the next finish()."""

    def prepare(self, size) -> None:
        """Make what the look needs for a screen size (finish() does it on the first frame if not done)."""

    def finish(self, s: pygame.Surface, changed=None) -> None:
        """Laid over the frame once it is drawn, before display.flip().

        changed: None (the default) finishes the whole frame, which must all be drawn. Or the rects drawn since
        the last finish: then only what they affect is redone, which costs about what plain costs when little
        changes. The app must have drawn every pixel of each changed rect since the last frame (the same contract
        as Screen.show(p, changed)); everything outside them must be left as the last finish left it. The first
        frame, and the first after a COLOUR or DIMMER change, is finished whole from the kept frame by itself;
        the app should draw that frame whole too, as colours are mapped when drawn.
        The plain look has nothing to do either way."""

    # ---- for looks that rewrite the frame (VFD, dot-matrix): partial finishes

    GRID = 0  # a partial finish works on cells this many px wide; 0: the look has no partial finish
    REACH = 0  # how far past those cells a partial finish writes on the frame (its glow's reach), in px

    def written(self, bounds: pygame.Rect) -> list | None:
        """Where the last finish() wrote on the frame: rects (none for plain, which leaves the frame as drawn),
        or None for all of it. Used to put things on top back only where the look wrote over them."""
        if type(self).finish is Look.finish:
            return []
        if self.redone is None:
            return None
        from .. import areas

        return areas.merge((areas.grown(areas.aligned(r, self.GRID, bounds), self.REACH, bounds)
                            for r in self.redone), tight=True)

    def start(self, s: pygame.Surface, changed) -> list | None:
        """The first step of finish(s, changed) for a look that rewrites the frame. Keeps the frame as drawn (only
        the changed rects are copied each frame) and returns the rects to redo, or None to finish the whole frame
        (then s holds the whole frame as drawn)."""
        from .. import areas

        self.redone = None
        if changed is None:
            if not self._partial:
                self._raw = None  # no partial frames: nothing kept, a whole frame costs what it did
            elif self._raw is None or self._raw.get_size() != s.get_size():
                self._raw = s.copy()  # one copy a frame (3.6 ms on the Brick), only once partial frames are in use
            else:
                self._raw.blit(s, (0, 0))
            return None
        self._partial = True
        bounds = s.get_rect()
        rects = areas.clipped(changed, bounds)
        if self._raw is None or self._raw.get_size() != s.get_size():
            self._raw = s.copy()  # the first frame: all of it must be as drawn
            self._layers_ok = False
            return None
        if any(r == bounds for r in rects):  # all of it drawn again
            self._raw.blit(s, (0, 0))
            return None
        for r in rects:
            self._raw.blit(s, r, r)
        w, h = s.get_size()
        if not self._layers_ok or not self.GRID or not self.partial_ok(w, h):
            s.blit(self._raw, (0, 0))  # what is outside the rects was finished: back to as drawn
            return None
        self.redone = rects
        return rects

    def rest(self) -> None:
        """Stop keeping layers for partial finishes: whole finishes then cost what they cost without partial frames
        (for changed="auto" while most of the frame changes each frame). A later finish(s, changed) starts them
        again, from a whole finish."""
        self._partial = False
        self._raw = None
        self._layers_ok = False

    def can_redo(self, size) -> bool:
        """True when finish(s, changed) on a frame of this size will redo only what the rects affect (each lined
        up on GRID and grown by REACH), not the whole frame: the look has a partial finish and its kept layers are
        up to date."""
        w, h = size
        return (bool(self.GRID) and self._layers_ok and self._raw is not None and self._raw.get_size() == (w, h)
                and self.partial_ok(w, h))

    def marked(self, shown: tuple, dark: bool) -> tuple:
        """A colour as drawn (shown) for text inside a Painter.chosen() mark: dark=True on a lit bar. Looks that
        mark with an edge keep it as it is."""
        return shown

    def partial_ok(self, w: int, h: int) -> bool:
        """Whether a partial finish can work on a w x h frame: by default only when it is whole GRID cells."""
        return not (w % self.GRID or h % self.GRID)

    def raw(self) -> pygame.Surface | None:
        """The frame as last drawn, kept by a look that rewrites the frame (None for plain, or before the first
        finish)."""
        return self._raw if self.GRID else None
