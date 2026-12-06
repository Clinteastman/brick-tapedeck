"""Line pictures (OP-1 style), big numbers, gauges and meters.

Line pictures are drawn from lines and circles in -1..1 around a middle point, 2 to 3 px wide: white, with one part
in a picture colour. on = bright and moving with time t; off = about 40% and still. Each picture has a name; an app
maps its own tiles to them (the FM-1 Manager's "Back up" tile shows "reels"). Add a picture with @picture("name").
"""

from __future__ import annotations

import math
from typing import Callable

from .painter import Painter
from .style import AMBER, BLUE, DIM, GREEN, INK, LINE, RED, dim


# ------------------------------------------------------------------------------------------ the pen ---
class Pen:
    """Draws in -1..1 around (cx, cy), size about as wide as the picture. Colours go through the look."""

    def __init__(self, p: Painter, cx: int, cy: int, size: int, colour, on: bool = True, t: float = 0.0):
        self.p, self.cx, self.cy, self.k = p, cx, cy, size / 2
        self.on = on
        self.t = t if on else 0.0
        self.ink = INK if on else dim(INK, 0.45)
        self.soft = DIM if on else dim(INK, 0.3)
        self.tint = colour if on else dim(colour)
        self.colour = colour

    def shade(self, colour) -> tuple:
        """A colour as bright as this picture is: itself when on, dimmed when off."""
        return colour if self.on else dim(colour)

    def at(self, x: float, y: float) -> tuple[int, int]:
        return (round(self.cx + x * self.k), round(self.cy + y * self.k))

    def line(self, points, c=None, width: int = 3) -> None:
        self.p.lines(c or self.ink, [self.at(x, y) for x, y in points], width)

    def ring(self, x: float, y: float, r: float, c=None, width: int = 3) -> None:
        self.p.circle(c or self.ink, self.at(x, y), max(2, round(r * self.k)), width)

    def box(self, x0: float, y0: float, x1: float, y1: float, c=None, width: int = 3) -> None:
        self.line([(x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)], c, width)

    def fill(self, x: float, y: float, w: float, h: float, c=None, width: int = 0) -> None:
        """A rectangle from (x, y), w and h in picture units; filled unless width is given."""
        x0, y0 = self.at(x, y)
        self.p.rect(c or self.tint, (x0, y0, max(1, round(w * self.k)), max(1, round(h * self.k))), width)

    def spoke(self, x: float, y: float, r0: float, r1: float, deg: float, c=None, width: int = 2) -> None:
        a = math.radians(deg)
        self.line([(x + r0 * math.cos(a), y + r0 * math.sin(a)), (x + r1 * math.cos(a), y + r1 * math.sin(a))],
                  c, width)


def arc(cx: float, cy: float, rx: float, ry: float, a0: float, a1: float, steps: int = 24) -> list:
    """Points along an ellipse from angle a0 to a1, in degrees, clockwise from three o'clock."""
    return [(cx + rx * math.cos(math.radians(a0 + (a1 - a0) * i / steps)),
             cy + ry * math.sin(math.radians(a0 + (a1 - a0) * i / steps))) for i in range(steps + 1)]


# ------------------------------------------------------------------------------------ line pictures ---
PICTURES: dict[str, Callable[[Pen, object], None]] = {}


def picture(name: str):
    """Adds a line picture: @picture("name") on a function (pen, data)."""
    def add(fn):
        PICTURES[name] = fn
        return fn
    return add


_STILL: dict = {}


def pictogram(p: Painter, name: str, cx: int, cy: int, size: int, colour=INK, data=None, on: bool = True,
              t: float = 0.0) -> None:
    """A line picture by name. Unknown names draw nothing. An off picture is still, so it is drawn once into a
    layer (per look, COLOUR, DIMMER, size, colour and data) and only blitted after that: on the first screen that
    is 8 of the 9 pictures, most of its drawing time."""
    fn = PICTURES.get(name)
    if not fn:
        return
    if on:
        fn(Pen(p, cx, cy, size, colour, on, t), data)
        return
    look = p.look
    key = (name, size, tuple(colour[:3]), repr(data), look.name, look.preset.name, look.dimmer, id(look))
    got = _STILL.get(key)
    if got is None:
        if len(_STILL) > 64:
            _STILL.clear()
        import pygame

        half = size  # pictures reach a little past -1..1
        layer = pygame.Surface((2 * half + 1, 2 * half + 1))
        layer.fill(_KEY)
        fn(Pen(Painter(layer, look), half, half, size, colour, False, 0.0), data)
        layer.set_colorkey(_KEY)
        box = layer.get_bounding_rect()
        # cut to what was drawn, and blitted as a colour key with RLE: on the Brick's CPU that is a quick copy of
        # the drawn pixels, where a whole alpha layer cost more than drawing the lines again
        tight = layer.subsurface(box).copy()
        tight.set_colorkey(_KEY, pygame.RLEACCEL)
        got = _STILL[key] = (tight, box.x - half, box.y - half)
    p.s.blit(got[0], (cx + got[1], cy + got[2]))


_KEY = (255, 0, 254)  # a colour no look draws, for the see-through part of a still picture


@picture("lens")  # cards in a list; the lens moves along them (FM-1: Discover)
def _lens(pen: Pen, data) -> None:
    t = pen.t
    for i, y in enumerate((-.75, -.3, .15, .6)):
        pen.box(-.95, y, .25, y + .3, pen.soft, 2)
        pen.line([(-.82, y + .15), (-.2 - .15 * (i % 2), y + .15)], pen.soft, 2)
    lx, ly = .35 + .12 * math.sin(t * 1.6), -.1 + .35 * math.sin(t * .8)
    pen.ring(lx, ly, .38, pen.tint)
    pen.ring(lx, ly, .3, pen.tint, 1)
    pen.line([(lx + .27, ly + .27), (lx + .7, ly + .7)], pen.ink, 7)


@picture("box")  # a package drops into the open box (FM-1: Saved)
def _box(pen: Pen, data) -> None:
    pen.line([(-.85, .0), (-.85, .85), (.85, .85), (.85, .0)])
    pen.line([(-.85, .0), (-1.05, -.25)])
    pen.line([(.85, .0), (1.05, -.25)])
    pen.line([(-.85, .0), (-.3, .0)], pen.soft, 2)
    pen.line([(.3, .0), (.85, .0)], pen.soft, 2)
    drop = (pen.t * .7) % 1.0 if pen.on else .35
    y = -.95 + drop * .95
    pen.box(-.22, y, .22, y + .38, pen.tint)
    pen.line([(-.22, y + .19), (.22, y + .19)], pen.tint, 2)
    for i, yy in enumerate((.35, .5, .65)):
        pen.line([(-.6 + .1 * i, yy), (.6 - .1 * i, yy)], pen.soft, 2)


@picture("synth")  # a little synth: a screen, four knobs that turn, keys that light in turn (FM-1: My FM-1)
def _synth(pen: Pen, data) -> None:
    t = pen.t
    pen.box(-1, -.62, 1, .62)
    pen.box(-.85, -.48, -.25, -.12, pen.soft, 2)
    pen.line([(-.78, -.24), (-.62, -.38), (-.48, -.26), (-.32, -.4)], pen.tint if pen.on else pen.soft, 2)
    for i, (x, c) in enumerate(zip((-.05, .25, .55, .82), (BLUE, GREEN, INK, AMBER))):
        c = pen.shade(c)
        pen.ring(x, -.3, .12, c)
        pen.spoke(x, -.3, 0, .12, 250 + 40 * math.sin(t * 1.3 + i), c, 2)
    pen.line([(-1, .02), (1, .02)])
    lit = int(t * 4) % 12 if pen.on else -1
    for i in range(12):
        x0 = -1 + i * 2 / 12
        if i == lit:
            x, y = pen.at(x0 + .02, .06)
            pen.p.rect(pen.tint, (x, y, round(2 / 12 * pen.k) - 3, round(.5 * pen.k)))
        if i:
            pen.line([(x0, .02), (x0, .62)], pen.soft, 2)


@picture("reels")  # two reels turning, the tape running past the head (FM-1: Back up)
def _reels(pen: Pen, data) -> None:
    t = pen.t
    turn = -t * 90
    for x, pack in ((-.52, .36), (.52, .24)):
        pen.ring(x, -.2, .48)
        pen.ring(x, -.2, pack, pen.tint, 2)
        pen.ring(x, -.2, .1)
        for a in (0, 120, 240):
            pen.spoke(x, -.2, .1, .3, a + turn)
    pen.line([(-.52, .16), (-.2, .62), (.2, .62), (.52, .04)], pen.tint)
    pen.box(-.15, .66, .15, .86, pen.soft, 2)
    pen.line([(-.85, .95), (.85, .95)], pen.soft, 2)
    x = -.85 + 1.7 * ((t * .15) % 1.0) if pen.on else -.3
    pen.line([(x, .89), (x, 1.01)], pen.tint, 3)


@picture("shelf")  # copies on a shelf; the front one's reels turn (FM-1: Backups)
def _shelf(pen: Pen, data) -> None:
    for i, y in enumerate((-.75, -.3)):
        pen.box(-.8 + i * .06, y, .8 - i * .06, y + .38, pen.soft, 2)
        pen.line([(-.6, y + .19), (.6 - .2 * i, y + .19)], pen.soft, 2)
    pen.box(-.9, .15, .9, .85)
    pen.box(-.55, .32, .55, .68, pen.soft, 2)
    for x in (-.3, .3):
        pen.ring(x, .5, .12, pen.tint)
        for a in (0, 120, 240):
            pen.spoke(x, .5, .03, .11, a - pen.t * 120, pen.tint, 2)


@picture("refresh")  # round again, turning on a dial of ticks (FM-1: Refresh)
def _refresh(pen: Pen, data) -> None:
    for i in range(24):
        pen.spoke(0, 0, .82, .97 if i % 6 == 0 else .9, i * 15, pen.soft if i % 6 else pen.ink, 2)
    base = (pen.t * 90) % 360
    pen.line(arc(0, 0, .58, .58, base - 40, base + 250, 28), pen.tint, 4)
    a = math.radians(base + 250)
    ex, ey = .58 * math.cos(a), .58 * math.sin(a)
    tx, ty = -math.sin(a), math.cos(a)
    head = [(ex + .32 * (tx * math.cos(math.radians(r)) - ty * math.sin(math.radians(r))),
             ey + .32 * (tx * math.sin(math.radians(r)) + ty * math.cos(math.radians(r)))) for r in (150, -150)]
    pen.line([head[0], (ex, ey), head[1]], pen.tint, 4)
    pen.ring(0, 0, .08, pen.tint, 0)


@picture("card")  # an SD card and a meter of how full it is; data = how full, 0 to 1 (FM-1: Storage)
def _card(pen: Pen, data) -> None:
    pen.line([(-.85, -.9), (.15, -.9), (.45, -.6), (.45, .9), (-.85, .9), (-.85, -.9)])
    for x in (-.62, -.42, -.22, -.02):
        pen.box(x, -.9, x + .1, -.62, pen.soft, 2)
    pen.line([(-.65, .2), (.25, .2)], pen.soft, 2)
    pen.line([(-.65, .45), (.05, .45)], pen.soft, 2)
    bar_meter(pen, .65, .78, .32, .22, float(data or 0))


@picture("gauge")  # ticks round, the needle swinging (FM-1: History)
def _gauge(pen: Pen, data) -> None:
    for i in range(13):
        a = 135 + i * 22.5
        pen.spoke(0, .15, .72, .95 if i % 3 == 0 else .85, a, pen.ink if i < 9 else pen.soft, 2)
    needle = 135 + 180 + 40 * math.sin(pen.t * 1.1)
    pen.spoke(0, .15, 0, .68, needle, pen.tint, 4)
    pen.ring(0, .15, .1, pen.tint, 0)
    pen.line([(-.4, .7), (.4, .7)], pen.soft, 2)


@picture("power")  # off (FM-1: Quit)
def _power(pen: Pen, data) -> None:
    pen.line(arc(0, .05, .66, .66, -60, 240, 30), pen.tint, 4)
    pen.line([(0, -.8), (0, .05)], pen.tint, 4)
    if pen.on and int(pen.t * 1.5) % 2:
        pen.ring(0, .05, .85, dim(pen.colour, .5), 2)


def bar_meter(pen: Pen, x: float, bottom: float, w: float, step: float, full: float, bars: int = 8,
              red_from: int = 6) -> None:
    """Stacked bars that light from the bottom, amber then red at the top. The top lit bar blinks when on."""
    used = round(bars * max(0.0, min(1.0, full)))
    blink = pen.on and int(pen.t * 2) % 2
    for i in range(bars):
        y = bottom - i * step
        lit = i < used and not (blink and i == used - 1)
        c = (RED if i >= red_from else AMBER) if i < used else LINE
        pen.fill(x, y - .1, w, max(3 / pen.k, .13), pen.shade(c), 0 if lit else 2)


# ---------------------------------------------------------------------------------- big numbers ---
# each digit as strokes on a box 0..1 wide and 0..1 high: thin, rounded, like a synth's screen
DIGITS = {
    "0": [arc(.5, .5, .5, .5, 0, 360, 32)],
    "1": [[(.2, .15), (.55, 0), (.55, 1)]],
    "2": [arc(.5, .27, .47, .27, 190, 360, 12) + arc(.5, .27, .47, .27, 0, 40, 4) + [(0, 1), (1, 1)]],
    "3": [arc(.5, .25, .44, .25, 200, 450, 16), arc(.5, .72, .5, .28, 270, 520, 16)],
    "4": [[(.75, 1), (.75, 0), (0, .7), (1, .7)]],
    "5": [[(.95, 0), (.12, 0), (.05, .45)] + arc(.48, .67, .5, .33, 220, 500, 20)[1:]],
    "6": [arc(.5, .7, .5, .3, 0, 360, 24), [(.02, .66), (.55, 0)]],
    "7": [[(0, 0), (1, 0), (.35, 1)]],
    "8": [arc(.5, .24, .4, .24, 0, 360, 20), arc(.5, .71, .5, .29, 0, 360, 24)],
    "9": [arc(.5, .3, .5, .3, 0, 360, 24), [(.98, .34), (.45, 1)]],
}


def number_width(text: str, height: int) -> int:
    """How wide line_number() draws text."""
    return len(text) * (height * 7 // 10)


def line_number(p: Painter, x: int, y: int, text: str, height: int, colour, right: bool = False) -> None:
    """A number in thin lines, its top at y. Digits only: anything else is skipped."""
    text = "".join(ch for ch in text if ch in DIGITS)
    w = height // 2
    if right:
        x -= number_width(text, height) - (height * 7 // 10 - w)
    for ch in text:
        for stroke in DIGITS[ch]:
            p.lines(colour, [(x + px * w, y + py * height) for px, py in stroke], 3)
        x += height * 7 // 10


SEGMENTS = {"0": "abcdef", "1": "bc", "2": "abged", "3": "abgcd", "4": "fgbc", "5": "afgcd", "6": "afgedc",
            "7": "abc", "8": "abcdefg", "9": "abcdfg", "-": "g", " ": ""}


def segment_shapes(x: float, y: float, w: float, h: float, t: float) -> dict:
    """A slanted seven-segment digit's segments as polygons: each a long hexagon t thick, pointed at both ends,
    with a small gap where segments meet, as on a real counter. (The first shapes were cut square to the box,
    which left the across segments as small diamonds and made small counters unreadable.)"""
    m = y + h / 2
    k = .10 * w
    g = max(0.6, t * 0.18)

    def P(px, py):
        return (px + k * (1 - (py - y) / h), py)

    def across(cy):
        x0, x1 = x + t / 2 + g, x + w - t / 2 - g
        return [P(x0, cy), P(x0 + t / 2, cy - t / 2), P(x1 - t / 2, cy - t / 2), P(x1, cy), P(x1 - t / 2, cy + t / 2),
                P(x0 + t / 2, cy + t / 2)]

    def down(cx, y0, y1):
        y0, y1 = y0 + g, y1 - g
        return [P(cx, y0), P(cx + t / 2, y0 + t / 2), P(cx + t / 2, y1 - t / 2), P(cx, y1), P(cx - t / 2, y1 - t / 2),
                P(cx - t / 2, y0 + t / 2)]

    top, bottom, left, right = y + t / 2, y + h - t / 2, x + t / 2, x + w - t / 2
    return {"a": across(top), "g": across(m), "d": across(bottom), "f": down(left, top, m), "b": down(right, top, m),
            "e": down(left, m, bottom), "c": down(right, m, bottom)}


DIGIT_W, DIGIT_GAP, SEGMENT_T = 25 / 56, 10 / 56, 7 / 56  # of the counter's height


def counter_width(text: str, height: int, places: int = 3) -> int:
    """How wide seven_segments() draws text at this height."""
    places = max(places, len(text))
    h = height * 2 // 3
    return round(places * h * DIGIT_W + (places - 1) * h * DIGIT_GAP)


def seven_segments(p: Painter, x: int, y: int, text: str, height: int, colour, right: bool = False,
                   places: int = 3) -> None:
    """Digits as a VFD counter, in the same box as line_number at this height: at least `places` digits, the
    unused places and unlit segments as grey ghost "8"s."""
    text = "".join(ch for ch in text if ch in SEGMENTS)
    text = text.rjust(max(places, len(text)))
    if right:
        x -= counter_width(text, height, places)
    y += height // 6
    h = height * 2 // 3  # counters are wider, so shorter, than the thin-line numbers
    dw, gap, t = h * DIGIT_W, h * DIGIT_GAP, max(3.0, h * SEGMENT_T)
    for n, ch in enumerate(text):
        for name, poly in segment_shapes(x + n * (dw + gap), y, dw, h, t).items():
            if name in SEGMENTS[ch]:
                p.polygon(colour, poly)
            else:
                p.ghost_polygon(poly)


def big_number(p: Painter, x: int, y: int, text: str, height: int, colour, right: bool = False) -> None:
    """A big readout in the look's own digits: thin lines, or a 7-segment counter in the VFD look."""
    if p.look.digits == "segments":
        seven_segments(p, x, y, text, height, colour, right)
    else:
        line_number(p, x, y, text, height, colour, right)


def big_number_width(p: Painter, text: str, height: int) -> int:
    if p.look.digits == "segments":
        return counter_width("".join(ch for ch in text if ch in SEGMENTS), height)
    return number_width("".join(ch for ch in text if ch in DIGITS), height)


# ------------------------------------------------------------------------------- gauges and dials ---
def dial(p: Painter, x: int, y: int, r: int, level: float | None, colour=AMBER) -> None:
    """A volume knob (tape deck): 11 dots from seven o'clock round to five o'clock, lit up to level (0 to 100),
    and a pointer. level None: no pointer, nothing lit."""
    for i in range(11):
        a = math.radians(120 + i * 30)
        at = (round(x + math.cos(a) * (r + 8)), round(y + math.sin(a) * (r + 8)))
        lit = level is not None and i * 10 <= level
        p.circle(colour if lit else LINE, at, 2)
    p.circle(colour, (x, y), r, 2)
    if level is not None:
        a = math.radians(120 + min(100, max(0, level)) * 3)
        end = (x + math.cos(a) * (r - 5), y + math.sin(a) * (r - 5))
        p.line(colour, (x + math.cos(a) * 5, y + math.sin(a) * 5), end, 3)


def reel(p: Painter, x: int, y: int, r: int, angle: float, colour=AMBER) -> None:
    """A small line drawing of a reel (tape deck), turned to angle in degrees."""
    p.circle(colour, (x, y), r, 2)
    for i in range(3):
        a = math.radians(angle + i * 120)
        tip = (x + math.cos(a) * (r - 4), y + math.sin(a) * (r - 4))
        p.line(colour, (x + math.cos(a) * 4, y + math.sin(a) * 4), tip, 3)


def tick_gauge(p: Painter, x: int, y: int, r: int, value: float, colour=AMBER, ticks: int = 13) -> None:
    """Ticks round an arc from seven to five o'clock, lit (white) up to value (0 to 1), the rest LINE, with a
    needle in colour."""
    value = max(0.0, min(1.0, value))
    for i in range(ticks):
        a = math.radians(135 + i * 270 / (ticks - 1))
        r0 = r * (.75 if i % 3 == 0 else .85)
        p.line(INK if i / (ticks - 1) <= value else LINE, (x + r0 * math.cos(a), y + r0 * math.sin(a)),
               (x + r * math.cos(a), y + r * math.sin(a)), 2)
    a = math.radians(135 + 270 * value)
    p.line(colour, (x, y), (x + r * .7 * math.cos(a), y + r * .7 * math.sin(a)), 4)
    p.circle(colour, (x, y), max(3, r // 10))
