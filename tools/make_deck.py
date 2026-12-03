"""Draws the deck behind the tape, and the spools and the steel sprockets that turn them.

    python tools/make_deck.py art/deck

All of it is made here from sums and noise: no photographs and nobody else's art. Needs numpy and Pillow.
"""

import math
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

W, H = 1024, 600
TAPE = (16, 10, 992, 584)
REELS = ((292, 264), (700, 264))
PINS, CAPSTANS = ((280, 561), (744, 561)), ((376, 545), (648, 545))  # behind holes in the tape
BIG = 3  # shapes are cut out this much bigger, so their edges are smooth
FLOOR = 598  # the bottom of the hollow, which hides the rest of the heads
HEADS = -36  # how far up they are, to be seen over it
FACE_W, FACE_H = 1300, 900
OFF = ((FACE_W - W) // 2, 130)


def noise(h, w, blur_x, blur_y, seed):
    g = np.random.default_rng(seed).normal(0, 1, (h, w)).astype(np.float32)
    for axis, n in ((1, blur_x), (0, blur_y)):
        if n > 1:
            k = np.ones(n, np.float32) / n
            g = np.apply_along_axis(lambda m: np.convolve(m, k, "same"), axis, g)
    return g / (g.std() + 1e-6)


def img(a):
    return Image.fromarray(np.clip(a, 0, 255).astype(np.uint8))


def rounded(size, box, r, blur=0):
    m = Image.new("L", size, 0)
    ImageDraw.Draw(m).rounded_rectangle(box, r, fill=255)
    return np.asarray(m.filter(ImageFilter.GaussianBlur(blur)) if blur else m, np.float32) / 255



def face():
    """The hollow the tape sits in, and its rim."""
    w, h = FACE_W, FACE_H
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    base = np.zeros((h, w, 3), np.float32)  # black, like the rest of the screen
    box = (OFF[0] + TAPE[0] - 14, OFF[1] + TAPE[1] - 12, OFF[0] + TAPE[0] + TAPE[2] + 14, OFF[1] + FLOOR)

    def ring(grow, thick, r):
        a = rounded((w, h), (box[0] - grow, box[1] - grow, box[2] + grow, box[3] + grow), r)
        g = grow - thick
        return a - rounded((w, h), (box[0] - g, box[1] - g, box[2] + g, box[3] + g), r - thick / 2)

    up = np.clip(1.1 - yy / h, 0, 1)
    base += (ring(6, 3, 38) * (14 + 46 * (1 - up)))[..., None]  # the bottom edge of the bevel faces the light
    hole = rounded((w, h), box, 34)[..., None]
    return base * (1 - hole) + hollow(w, h, box, xx, yy) * hole


def hollow(w, h, box, xx, yy):
    """The works. Laid out like a real two way deck, with the heads below where the tape goes."""
    a = np.zeros((h, w, 3), np.float32)
    a += (13 + noise(h, w, 2, 2, 3) * 1.2)[..., None]
    sheet(a, chassis(), 122, seed=11)
    for cx, cy in HUBS:
        gear(a, cx, cy)
    sheet(a, brakes(), 150, seed=12, lift=5)
    sheet(a, slide(), 138, seed=13, lift=6)
    details(a)
    for side in (-1, 1):
        roller(a, side)
    head(a)
    casing(a)
    for x, y in PINS:
        cone(a, x, y, 15, 5)
    for x, y in CAPSTANS:
        capstan(a, x, y)
    # the walls throw shade in from the top and the sides, and a lamp is up on the left
    inner = rounded((w, h), (box[0] + 30, box[1] + 44, box[2] - 20, box[3] + 6), 50, 30)
    a *= (0.16 + 0.84 * inner)[..., None]
    a *= (0.74 + 0.40 * np.exp(-(((xx - w * 0.36) / 420) ** 2 + ((yy - h * 0.42) / 420) ** 2)))[..., None]
    return a + (noise(h, w, 1, 1, 4) * 1.0)[..., None]


HUBS = tuple((TAPE[0] + x, TAPE[1] + y) for x, y in REELS)


class Shape:
    """A flat piece, drawn in screen places. What is cut from it shows what is behind."""

    def __init__(self, up=0):
        self.up = up
        self.im = Image.new("L", (FACE_W * BIG, FACE_H * BIG), 0)
        self.d = ImageDraw.Draw(self.im)

    def _at(self, x, y):
        return ((x + OFF[0]) * BIG, (y + self.up + OFF[1]) * BIG)

    def poly(self, points, on=True, soft=0):
        points = [self._at(*q) for q in points]
        if not soft:
            self.d.polygon(points, fill=255 if on else 0)
            return
        one = Image.new("L", self.im.size, 0)
        ImageDraw.Draw(one).polygon(points, fill=255)
        one = one.filter(ImageFilter.GaussianBlur(soft * BIG)).point(lambda v: 255 if v > 127 else 0)
        self.im = ImageChops.lighter(self.im, one) if on else ImageChops.subtract(self.im, one)
        self.d = ImageDraw.Draw(self.im)

    def box(self, x0, y0, x1, y1, r=0, on=True):
        self.d.rounded_rectangle((*self._at(x0, y0), *self._at(x1, y1)), r * BIG, fill=255 if on else 0)

    def disc(self, x, y, r, on=True):
        self.d.ellipse((*self._at(x - r, y - r), *self._at(x + r, y + r)), fill=255 if on else 0)

    def slot(self, x0, y0, x1, y1, r, on=True):
        self.d.line((*self._at(x0, y0), *self._at(x1, y1)), fill=255 if on else 0, width=int(2 * r * BIG))
        self.disc(x0, y0, r, on)
        self.disc(x1, y1, r, on)

    def mask(self):
        return np.asarray(self.im.resize((FACE_W, FACE_H), Image.LANCZOS), np.float32) / 255


def blur(m, n):
    return np.asarray(Image.fromarray((m * 255).astype(np.uint8)).filter(ImageFilter.GaussianBlur(n)), np.float32) / 255


def sheet(a, shape, tone, seed=0, lift=3, tint=(1, 1, 1.01), rough=1.0):
    """Lay a piece down: its shade, its face, and the light on its edges."""
    m = shape if isinstance(shape, np.ndarray) else shape.mask()
    shade = np.roll(blur(m, 2 + lift), (int(lift * 1.2), int(lift * 0.8)), (0, 1))
    a *= (1 - 0.72 * shade * (1 - m))[..., None]
    h, w = m.shape
    v = tone + rough * (noise(h, w, 3, 3, seed) * 2.2 + noise(h, w, 60, 1, seed + 1) * 2.0)
    specks = noise(h, w, 2, 2, seed + 2)
    v -= rough * np.clip(specks - 2.5, 0, 3) * 26  # dust and little marks
    gy, gx = np.gradient(blur(m, 1.1))
    v += np.clip((gy * 0.85 + gx * 0.55) * 210, -70, 95)
    a *= (1 - m)[..., None]
    a += np.dstack([v * tint[0], v * tint[1], v * tint[2]]) * m[..., None]


def chassis():
    s = Shape()
    s.box(44, 26, 980, 664, 16)
    for x, y in HUBS:
        s.disc(x, y, 122, False)
        s.slot(x - 92, y + 96, x - 128, y + 118, 13, False)
        s.slot(x + 92, y + 96, x + 128, y + 118, 13, False)
    s.box(478, 60, 546, 120, 6, False)
    s.box(402, 70, 420, 132, 5, False)
    s.box(604, 70, 622, 132, 5, False)
    for x, y, r in ((92, 96, 22), (932, 96, 22), (92, 470, 24), (932, 470, 24), (200, 470, 9), (824, 470, 9), (150, 180, 7), (874, 180, 7),
                    (80, 300, 8), (944, 300, 8), (430, 250, 6), (594, 250, 6), (512, 190, 12), (240, 60, 8), (784, 60, 8), (172, 590, 10), (852, 590, 10),
                    (440, 470, 6), (584, 470, 6), (118, 620, 7), (906, 620, 7), (330, 60, 5), (694, 60, 5)):  # fmt: skip
        s.disc(x, y, r, False)
    for x0, y0, x1, y1 in ((398, 440, 398, 500), (626, 440, 626, 500), (118, 356, 118, 408), (906, 356, 906, 408)):
        s.slot(x0, y0, x1, y1, 6, False)
    s.box(70, 520, 118, 566, 4, False)
    s.box(906, 520, 954, 566, 4, False)
    s.poly([(236, 664), (256, 600 + HEADS), (768, 600 + HEADS), (788, 664)], False, 6)
    return s


def gear(a, cx, cy):
    """A cream plastic gear that a sprocket stands on."""
    R, teeth = 108, 84
    ox, oy = cx + OFF[0], cy + OFF[1]
    n = 2 * R + 21
    yy, xx = np.mgrid[0:n, 0:n].astype(np.float32) - n // 2
    r, th = np.hypot(xx, yy), np.arctan2(yy, xx)
    edge = R - 4 + 3.4 * np.clip(np.sin(th * teeth) * 2.2, -1, 1)
    m = np.clip(edge - r, 0, 1)
    lit = 0.5 + 0.5 * np.cos(th + math.radians(130))
    v = 176 + noise(n, n, 2, 2, 31) * 1.6
    v = np.where(r > R - 12, 150 + 26 * lit, v)
    for ring, gain in ((R - 13, -46), (R - 15, 34), (78, -34), (76, 26), (52, 30), (50, -44)):
        v = v + gain * np.exp(-(((r - ring) / 1.5) ** 2)) * (0.55 + 0.6 * lit)
    v = np.where((r > 51) & (r < 77), v - 12, v)
    for k in range(3):  # moulded ribs
        ang = math.radians(120 * k + 30)
        across, along = -xx * math.sin(ang) + yy * math.cos(ang), xx * math.cos(ang) + yy * math.sin(ang)
        rib = (along > 52) & (along < 92)
        v = np.where(rib, v + 44 * np.exp(-(((across + 5) / 1.6) ** 2)) - 46 * np.exp(-(((across - 5) / 1.8) ** 2)), v)
    v -= 40 * np.exp(-((np.hypot(xx - 12, yy - 15) / 56) ** 4))  # the shade of the sprocket
    spot = a[oy - n // 2 : oy + n // 2 + 1, ox - n // 2 : ox + n // 2 + 1]
    far = np.clip((R + 12 - np.hypot(xx - 5, yy - 8)) / 14, 0, 1)
    spot *= (1 - 0.6 * far)[..., None]
    spot[...] = spot * (1 - m[..., None]) + np.dstack([v, v * 0.965, v * 0.86]) * m[..., None]
    disc(a, ox, oy, 40, lambda k, t: 16 + 26 * sheen(t) * np.clip((k - 0.8) * 5, 0, 1))
    disc(a, ox, oy, 34, lambda k, t: 22 + 12 * sheen(t))


def brakes():
    s = Shape()
    for side in (-1, 1):
        x = lambda v: 512 + side * v  # noqa: E731
        s.poly([(x(84), 420), (x(84), 446), (x(168), 452), (x(236), 470), (x(316), 452), (x(360), 418), (x(372), 396), (x(352), 388), (x(318), 412), (x(236), 420), (x(160), 414)], True, 5)
        s.disc(x(232), 440, 8, False)
    return s


def slide():
    """The plate that carries the head up into the tape and back."""
    s = Shape(HEADS)
    s.poly([(474, 318), (550, 318), (558, 470), (640, 560), (660, 640), (364, 640), (384, 560), (466, 470)], True, 10)
    s.slot(512, 366, 512, 430, 13, False)
    s.slot(512, 506, 512, 560, 9, False)
    s.disc(512, 340, 7, False)
    for x in (430, 594):
        s.slot(x, 590, x, 612, 6, False)
    return s


def casing(a):
    """The black moulded cover. It leaves out only what has to reach the tape."""

    def holes(s, more=0):
        for x, y in HUBS:
            s.disc(x, y, 58 + more, False)
        for x, y in CAPSTANS:
            s.disc(x, y, 30 + more, False)
        for x, y in PINS:
            s.disc(x, y, 19 + more, False)
        top = 588 + HEADS - more
        s.poly([(206, 720), (238, top), (330, top - 4), (420, top - 4), (448, top - 22), (576, top - 22), (604, top - 4), (694, top - 4), (786, top), (818, 720)], False, 8)
        return s

    s = Shape()
    s.box(20, 4, 1004, 672, 24)
    sheet(a, holes(s), 45, seed=71, lift=12, rough=0.45)
    s = Shape()  # a raised panel round the sprockets
    s.poly([(150, 84), (874, 84), (900, 120), (900, 470), (860, 516), (164, 516), (124, 470), (124, 120)], True, 10)
    sheet(a, holes(s, 10), 53, seed=74, lift=3, rough=0.45)
    s = Shape()  # moulded ribs
    for i in range(9):
        for side in (-1, 1):
            s.box(512 + side * (446 - 0) - 22, 150 + i * 22, 512 + side * 446 + 22, 158 + i * 22, 4)
    sheet(a, s, 50, seed=77, lift=2, rough=0.4)
    for x, y in HUBS:  # collars
        ring = Shape()
        ring.disc(x, y, 72)
        ring.disc(x, y, 58, False)
        sheet(a, ring, 40, seed=79, lift=4, rough=0.4)
    for x, y in CAPSTANS:
        ring = Shape()
        ring.disc(x, y, 35)
        ring.disc(x, y, 28, False)
        sheet(a, ring, 38, seed=80, lift=3, rough=0.4)
    for i in range(3):  # fingers that feel for the tabs on a tape
        s = Shape()
        s.box(420 + i * 78, 36, 448 + i * 78, 66, 5)
        sheet(a, s, 30, seed=82 + i, lift=6, rough=0.3)
    pic = img(a)
    d = ImageDraw.Draw(pic)
    for x, y in ((66, 48), (958, 48), (66, 628), (958, 628), (512, 290)):
        screw(d, x + OFF[0], y + OFF[1], 11)
    font = ImageFont.load_default(19)
    for words, x, y in (("STEREO TAPE DECK", 512, 486), ("AUTO REVERSE", 512, 124)):
        wide = d.textlength(words, font) + 4 * (len(words) - 1)
        at = x - wide / 2
        for c in words:
            d.text((at + OFF[0], y + OFF[1]), c, font=font, fill=(150, 150, 152), anchor="lm")
            at += d.textlength(c, font) + 4
    a[...] = np.asarray(pic, np.float32)


def brass(d, x, y, r=9):
    x, y = x + OFF[0], y + OFF[1]
    d.ellipse((x - r - 1, y - r + 1, x + r + 4, y + r + 5), fill=(34, 33, 30))
    for i in range(r, 0, -1):
        c = 0.62 + (r - i) * 0.055
        d.ellipse((x - i, y - i, x + i, y + i), fill=(int(196 * c), int(166 * c), int(96 * c)))
    for dx, dy in ((0.55, 0), (0, 0.55)):
        d.line((x - r * dx, y - r * dy, x + r * dx, y + r * dy), fill=(52, 42, 20), width=3)


def details(a):
    pic = img(a)
    d = ImageDraw.Draw(pic)
    for x, y in ((66, 48), (958, 48), (66, 640), (958, 640), (160, 420), (864, 420), (466, 250), (558, 250), (330, 486), (694, 486), (214, 520), (810, 520)):
        brass(d, x, y)
    for x in (-232, 232):
        screw(d, 512 + x + OFF[0], 440 + OFF[1], 15)
    screw(d, 512 + OFF[0], 470 + OFF[1], 14)
    # the spring in the slide
    for i in range(13):
        y = 368 + i * 5 + OFF[1]
        d.line((512 - 8 + OFF[0], y, 512 + 8 + OFF[0], y + 4), fill=(188, 188, 190), width=3)
        d.line((512 - 8 + OFF[0], y + 2, 512 + 8 + OFF[0], y + 6), fill=(60, 60, 62), width=1)
    a[...] = np.asarray(pic, np.float32)
    for side in (-1, 1):  # the black clips the tape rests against
        s = Shape()
        x = lambda v: 512 + side * v  # noqa: E731
        s.poly([(x(398), 470), (x(440), 464), (x(448), 520), (x(424), 534), (x(428), 600), (x(402), 604)], True, 4)
        sheet(a, s, 34, seed=41 + side, lift=8, rough=0.5)


def sheen(th, turn=130):
    return 0.5 + 0.5 * np.cos(th + math.radians(turn))


def disc(a, cx, cy, r, value):
    R = int(r) + 2
    yy, xx = np.mgrid[-R : R + 1, -R : R + 1].astype(np.float32)
    far = np.hypot(xx, yy)
    v = value(far / r, np.arctan2(yy, xx))
    v = v if isinstance(v, tuple) else (v, v, v * 1.02)
    m = np.clip(r - far, 0, 1)[..., None]
    spot = a[cy - R : cy + R + 1, cx - R : cx + R + 1]
    spot[...] = spot * (1 - m) + np.dstack([np.broadcast_to(c, far.shape) for c in v]) * m


def dim(a, cx, cy, r, strength=0.6):
    R = int(r * 2)
    yy, xx = np.mgrid[-R : R + 1, -R : R + 1].astype(np.float32)
    a[cy - R : cy + R + 1, cx - R : cx + R + 1] *= (1 - strength * np.exp(-((np.hypot(xx - r * 0.35, yy - r * 0.5) / (r * 1.25)) ** 4)))[..., None]


def cone(a, x, y, r, tip):
    """A black plastic pin that comes to a point, so a tape finds its way on."""
    x, y = x + OFF[0], y + OFF[1]
    dim(a, x, y, r, 0.7)
    disc(a, x, y, r, lambda k, th: 15 + 30 * sheen(th) * k)
    disc(a, x - 1, y - 2, r * 0.66, lambda k, th: 26 + 46 * sheen(th) * k)
    disc(a, x - 2, y - 3, tip, lambda k, th: 78 - 34 * k)


def capstan(a, x, y):
    """The thin steel shaft that pulls the tape along, coming out of its black bearing."""
    x, y = x + OFF[0], y + OFF[1]
    dim(a, x, y, 24, 0.7)
    disc(a, x, y, 24, lambda k, th: 20 + 30 * sheen(th) * np.clip((k - 0.75) * 4, 0, 1))
    disc(a, x, y, 17, lambda k, th: 34 + 26 * sheen(th))
    disc(a, x, y, 11, lambda k, th: 12.0)
    for i in range(7):  # it stands out towards you
        disc(a, x - i, y - i, 7, lambda k, th: 92 + 100 * sheen(th, 100))
    disc(a, x - 7, y - 7, 6.5, lambda k, th: 236 - 60 * k**2)


def roller(a, side):
    """A rubber pinch roller on its steel arm, swung down out of the way."""
    x = lambda v: 512 + side * v  # noqa: E731
    cx, cy = x(184) + OFF[0], 616 + HEADS + OFF[1]
    dim(a, cx, cy, 36, 0.75)
    disc(a, cx, cy, 34, lambda k, th: 46 + 44 * sheen(th) * np.clip((k - 0.62) * 3, 0, 1) + 8 * np.sin(k * 40) * 0.2)
    disc(a, cx, cy, 18, lambda k, th: 120 + 70 * sheen(th))
    s = Shape(HEADS)
    s.poly([(x(172), 596), (x(204), 600), (x(268), 606), (x(276), 634), (x(250), 648), (x(196), 636), (x(170), 624)], True, 5)
    s.disc(x(236), 624, 5, False)
    sheet(a, s, 168, seed=51 + side, lift=7)
    disc(a, cx, cy - 2, 9, lambda k, th: 92 + 96 * sheen(th))
    disc(a, x(258) + OFF[0], 622 + HEADS + OFF[1], 9, lambda k, th: 92 + 96 * sheen(th))


def head(a):
    """The play head in its steel can, on a yellow mount."""
    s = Shape(HEADS)
    s.poly([(404, 612), (446, 604), (578, 604), (620, 612), (620, 650), (404, 650)], True, 3)
    s.box(414, 590, 428, 620, 4)
    s.box(596, 590, 610, 620, 4)
    sheet(a, s, 186, seed=61, lift=6, tint=(1, 0.80, 0.34), rough=0.7)
    pic = img(a)
    d = ImageDraw.Draw(pic)
    for x in (421, 603):
        brass(d, x, 634 + HEADS, 9)
    a[...] = np.asarray(pic, np.float32)
    s = Shape(HEADS)
    s.poly([(462, 640), (462, 600), (472, 588), (494, 582), (530, 582), (552, 588), (562, 600), (562, 640)], True, 3)
    m = s.mask()
    sheet(a, m, 150, seed=63, lift=9, rough=0.6)
    h, w = m.shape
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    x, y = xx - OFF[0], yy - OFF[1] - HEADS
    round_ = 62 * np.exp(-(((x - 496) / 17) ** 2)) - 46 * np.clip(abs(x - 512) / 50, 0, 1) ** 3 + 20 * np.exp(-(((y - 590) / 6) ** 2))
    gap = -120 * np.exp(-(((x - 512) / 1.4) ** 2)) * (y < 616)
    shield = -34 * ((abs(x - 512) < 15) & (y < 616)) + 46 * np.exp(-(((abs(x - 512) - 15.5) / 1.1) ** 2)) * (y < 617)
    seam = -50 * np.exp(-(((y - 618) / 1.2) ** 2)) + 26 * np.exp(-(((y - 620.5) / 1.2) ** 2))
    a += ((round_ + gap + shield + seam) * m)[..., None]


def screw(d, x, y, r):
    d.ellipse((x - r - 2, y - r - 1, x + r + 4, y + r + 5), fill=(24, 24, 25))
    for i in range(r, 0, -1):
        c = 74 + (r - i) * 6
        d.ellipse((x - i, y - i, x + i, y + i), fill=(c, c, c + 2))
    for dx, dy in ((0.6, 0.0), (0.0, 0.6)):
        d.line((x - r * dx, y - r * dy, x + r * dx, y + r * dy), fill=(20, 20, 21), width=4)


# the turning parts. Drawn big, pointing up; the app turns them and lays the light on after


def polar(n, over=4):
    c = n * over / 2 - 0.5
    yy, xx = np.mgrid[0 : n * over, 0 : n * over].astype(np.float32)
    x, y = (xx - c) / over, (yy - c) / over
    return x, y, np.hypot(x, y), np.arctan2(y, x), over


def small(col, a, over):
    n = a.shape[0] // over
    pre = (col * a[..., None]).reshape(n, over, n, over, 3).mean((1, 3))
    a = a.reshape(n, over, n, over).mean((1, 3))
    return img(np.dstack([pre / np.maximum(a, 1e-4)[..., None], a * 255]))


def wedge(x, y, ang, inner, outer, half_in, half_out, soft):
    """1 inside a tooth pointing along ang, with rounded ends."""
    along, across = x * math.cos(ang) + y * math.sin(ang), -x * math.sin(ang) + y * math.cos(ang)
    k = np.clip((along - inner) / (outer - inner), 0, 1)
    return np.minimum(np.minimum(half_in + (half_out - half_in) * k - abs(across), along - inner), outer - along) / soft, across, along


def spool(n=120):
    """The white hub of a tape: a ring with six teeth pointing in, and a hole."""
    x, y, r, th, over = polar(n)
    a = np.clip((52 - r) * 4, 0, 1) * np.clip((r - 37) * 4, 0, 1)
    v = 205 - 34 * np.exp(-(((r - 37.5) / 1.6) ** 2)) - 60 * np.exp(-(((r - 52) / 1.7) ** 2)) + 14 * np.exp(-(((r - 45) / 4) ** 2))
    for i in range(6):
        t, across, along = wedge(x, y, math.radians(60 * i), 25, 40, 4.6, 6.6, 0.25)
        m = np.clip(t, 0, 1)
        a = np.maximum(a, m)
        v = np.where((m > 0) & (r < 37.5), 196 + 5 * across / 6 - 40 * np.exp(-(((along - 25.2) / 1.1) ** 2)), v)
    return small(np.dstack([v, v * 0.985, v * 0.95]), a, over)


def sprocket(n=72):
    """The deck's steel drive: a hub with three fins and a polished tip."""
    x, y, r, th, over = polar(n)
    a = np.clip((19 - r) * 4, 0, 1)
    v = 168 + 52 * np.cos(2 * th + 0.8) * np.clip((r - 9) / 4, 0, 1) - 60 * np.exp(-(((r - 18.6) / 1.2) ** 2))
    for i in range(3):
        t, across, along = wedge(x, y, math.radians(120 * i - 90), 8, 32, 6.4, 4.6, 0.25)
        m = np.clip(t, 0, 1)
        a = np.maximum(a, m)
        ridge = 206 + 60 * np.exp(-(((across + 2.3) / 1.2) ** 2)) - 58 * np.clip((across - 1) / 4, 0, 1) - 50 * np.exp(-(((along - 31.5) / 1.1) ** 2))
        v = np.where((m > 0) & (r > 13), ridge, v)
    v = np.where(r < 13, 150 + 60 * np.cos(3 * th + 1) * 0.25 + 46 * (r / 13), v)
    v = np.where(r < 10, 246 - 60 * (r / 10) ** 2, v)
    v = np.where(r < 4.2, 26 + 10 * r, v)
    return small(np.dstack([v, v, v * 1.025]), a, over)


def light(n=120):
    """Multiplied over a turned wheel, so the light stays where it is while the wheel goes round."""
    x, y, r, th, over = polar(n, 2)
    v = 222 - 1.1 * x * 0.6 - 1.25 * y + 33 * np.exp(-(np.hypot(x + 16, y + 20) / 26) ** 2)
    v = v.reshape(n, over, n, over).mean((1, 3))
    return img(np.dstack([v, v, v]))


def sharp(deck):
    return deck[OFF[1] : OFF[1] + H, OFF[0] : OFF[0] + W]


def main(out):
    out.mkdir(parents=True, exist_ok=True)
    deck = face()
    img(sharp(deck)).save(out / "deck.jpg", quality=92, subsampling=0)
    spool().save(out / "spool.png")
    sprocket().save(out / "sprocket.png")
    light().save(out / "light.png")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
