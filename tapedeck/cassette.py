"""The moving cassette. Tape pictures come from SideB (Apache-2.0), see NOTICE.

The worn paper labels in art/labels and the turning parts in art/deck are our own,
made by tools/make_labels.py and tools/make_deck.py.
"""

import math
import time
import zlib

import pygame

NATIVE = (992, 584)
PLATE_AT = (52, 40)
REELS = ((292, 264), (700, 264))
HOLE = 60
WINDOW = (380, 203, 236, 124)
ROLL_MIN, ROLL_MAX = 84, 214
FACE = (888, 384)
STRIP = (34, 28, 820, 80)
LABELS = 3
AGES = (3, 15, 30)  # years old when a label turns light, worn, then tatty
FRAMES = 90
HEART = (".##.##.", "#+#####", "#######", "#######", ".#####.", "..###..", "...#...")
STICKER_AT, DOT = (792, 306), 9
RED, CREAM, INK = (196, 64, 52), (240, 232, 214), (38, 34, 32)


def stage_for(year, this_year):
    """How worn a label is, 0 for new to 3 for tatty. Lightly worn if we don't know the year."""
    if not year:
        return 1
    return sum(this_year - year >= age for age in AGES)


def look_for(text, stage):
    """Which worn label a tape has, and which way round. The same tape always looks the same."""
    n = zlib.crc32(text.encode())
    return stage, n % LABELS, bool(n >> 8 & 1)


def roll_sizes(progress):
    """Radius of the left and right tape rolls. Tape area is shared between them."""
    p = min(1.0, max(0.0, progress))
    lo, hi = ROLL_MIN**2, ROLL_MAX**2
    return math.sqrt(hi - p * (hi - lo)), math.sqrt(lo + p * (hi - lo))


class Cassette:
    def __init__(self, art, scale):
        self.k = scale
        self.size = (self._s(NATIVE[0]), self._s(NATIVE[1]))
        load = lambda n: pygame.image.load(str(art / "sideb" / f"{n}.png")).convert_alpha()  # noqa: E731
        self._roll_art = load("taperoll")
        turning = lambda n, size: pygame.transform.smoothscale(pygame.image.load(str(art / "deck" / f"{n}.png")).convert_alpha(), (self._s(size),) * 2)  # noqa: E731
        self._parts = {"spool": turning("spool", 120), "sprocket": turning("sprocket", 72), "light": turning("light", 120)}
        self._turned = {}
        self._rolls = {}
        self._labels = {}
        self._heart = None
        self._folder = art
        self.face = (self._s(FACE[0]), self._s(FACE[1]))
        full = pygame.Surface(NATIVE, pygame.SRCALPHA)
        full.blit(load("tapeA"), PLATE_AT)
        full.blit(load("tapeBase"), (0, 0))
        self._shell = pygame.transform.smoothscale(full, self.size)
        self.front = self._shell
        self.windows = [self._rect(cx - HOLE, cy - HOLE, HOLE * 2, HOLE * 2) for cx, cy in REELS]
        self.windows.append(self._rect(*WINDOW))
        self.angle = [0.0, 0.0]
        self._spun = {}
        self._shown = [None, None, None]

    def _s(self, v):
        return int(round(v * self.k))

    def _rect(self, x, y, w, h):
        return pygame.Rect(self._s(x), self._s(y), self._s(w), self._s(h))

    def _layers(self, look):
        """The shape, wear and shadow pictures for one label, loaded when first needed."""
        if look not in self._labels:
            if len(self._labels) > 2:
                self._labels.clear()
            stage, n, flip = look
            out = []
            for name in ("shape", "wear", "under"):
                img = pygame.image.load(str(self._folder / "labels" / f"{name}{stage}{n}.png")).convert_alpha()
                img = pygame.transform.smoothscale(img, self.face)
                out.append(pygame.transform.flip(img, flip, False) if flip else img)
            self._labels[look] = out
        return self._labels[look]

    def set_label(self, fonts, title, sub, colour, cover, fit, look_key="", year=None, liked=False):
        """Stick a worn paper label on a fresh copy of the shell.

        cover is a picture the size of self.face, or None for a plain printed label.
        The older the music, the more worn the label. A liked song has a heart stuck on it.
        """
        shape, wear, under = self._layers(look_for(look_key or title, stage_for(year, time.localtime().tm_year)))
        paper = pygame.Surface(self.face, pygame.SRCALPHA)
        paper.fill(CREAM)
        if cover:
            paper.blit(cover, (0, 0))
        else:
            self._printed(paper, colour)
        strip = self._rect(*STRIP)
        if cover:
            pygame.draw.rect(paper, CREAM, strip, border_radius=4)
            pygame.draw.rect(paper, (150, 136, 116), strip, 1, border_radius=4)
        paper.blit(wear, (0, 0))
        # written after the wear, so the words stay easy to read
        self._words(paper, strip, fonts, title, sub, fit)
        paper.blit(shape, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
        front = self._shell.copy()
        at = (self._s(PLATE_AT[0]), self._s(PLATE_AT[1]))
        front.blit(under, at)
        front.blit(paper, at)
        if liked:
            sticker = self._sticker()
            middle = (at[0] + self._s(STICKER_AT[0]), at[1] + self._s(STICKER_AT[1]))
            front.blit(sticker, sticker.get_rect(center=middle))
        self.front = front
        self._spun = {}

    def _sticker(self):
        """A chunky heart cut out with a white edge, stuck on a bit crooked."""
        if self._heart is None:
            dot = max(2, self._s(DOT))
            cells = {(x + 1, y + 1): c for y, line in enumerate(HEART) for x, c in enumerate(line) if c != "."}
            edge = {(x + dx, y + dy) for x, y in cells for dx in (-1, 0, 1) for dy in (-1, 0, 1)}
            flat = pygame.Surface((dot * 9 + 8, dot * 9 + 8), pygame.SRCALPHA)
            for shift, colour in ((5, (0, 0, 0, 90)), (2, (250, 246, 236))):
                for x, y in edge:
                    flat.fill(colour, (x * dot + shift, y * dot + shift, dot, dot))
            for (x, y), c in cells.items():
                flat.fill((250, 170, 160) if c == "+" else (214, 52, 60), (x * dot + 2, y * dot + 2, dot, dot))
            self._heart = pygame.transform.rotozoom(flat, -11, 1)
        return self._heart

    def _printed(self, paper, colour):
        """What a tape with no artwork looks like: stripes and ruled lines."""
        w, h = self.face
        for i, (y, deep) in enumerate(((0.40, 0.13), (0.55, 0.09), (0.66, 0.06), (0.74, 0.03))):
            shade = tuple(int(c + (CREAM[j] - c) * i * 0.2) for j, c in enumerate(colour))
            pygame.draw.rect(paper, shade, (0, int(h * y), w, int(h * deep)))
        for y in (0.86, 0.94):
            pygame.draw.line(paper, (176, 164, 144), (self._s(40), int(h * y)), (w - self._s(40), int(h * y)))

    @staticmethod
    def _words(paper, r, fonts, title, sub, fit):
        big, small, letter = fonts
        side = letter.render("A", True, RED)
        paper.blit(side, (r.right - 18 - side.get_width(), r.centery - side.get_height() // 2))
        x = r.x + 18
        room = r.right - 36 - side.get_width() - x
        if sub:
            paper.blit(big.render(fit(big, title, room), True, INK), (x, r.y + 4))
            paper.blit(small.render(fit(small, sub, room), True, (82, 68, 58)), (x, r.y + 46))
        else:
            line = big.render(fit(big, title, room), True, INK)
            paper.blit(line, (x, r.centery - line.get_height() // 2))

    def turn(self, seconds, progress):
        # both reels turn anticlockwise to play, as on a real deck; the emptier one turns faster
        left, right = roll_sizes(progress)
        for i, radius in enumerate((left, right)):
            self.angle[i] = (self.angle[i] + seconds * 17000 / radius) % 360

    def draw(self, screen, at, progress):
        """The whole tape."""
        screen.blit(self.front, at)
        self._shown = [None, None, None]
        self.move(screen, at, progress)

    def move(self, screen, at, progress):
        """Draw only the windows that have changed. Returns the places that did."""
        out = []
        for i in (0, 1):
            frame = self._frame(i)
            if self._shown[i] != frame:
                self._shown[i] = frame
                out.append(screen.blit(self._spinning(i, frame), self.windows[i].move(at)))
        left, right = (self._step(r) for r in roll_sizes(progress))
        if self._shown[2] != (left, right):
            self._shown[2] = (left, right)
            out.append(screen.blit(self._tape(left, right), self.windows[2].move(at)))
        return out

    def _spinning(self, i, frame):
        """A wheel in its hole, with the label round it, ready to copy."""
        if (i, frame) not in self._spun:
            area = self.windows[i]
            picture = pygame.Surface(area.size).convert() if pygame.display.get_surface() else pygame.Surface(area.size)
            picture.fill((14, 14, 15))
            for part in ("sprocket", "spool"):  # the deck's own, inside the tape's
                wheel = self._wheel(part, frame)
                picture.blit(wheel, wheel.get_rect(center=(self._s(REELS[i][0]) - area.x, self._s(REELS[i][1]) - area.y)))
            picture.blit(self.front, (0, 0), area)
            self._spun[i, frame] = picture
        return self._spun[i, frame]

    def _wheel(self, part, frame):
        """A spool or a sprocket turned this far. The light on it does not turn."""
        if (part, frame) not in self._turned:
            flat = self._parts[part]
            n = flat.get_width()
            picture = pygame.Surface((n, n), pygame.SRCALPHA)
            turned = pygame.transform.rotozoom(flat, frame * 360 / FRAMES, 1)
            picture.blit(turned, turned.get_rect(center=(n // 2, n // 2)))
            light = self._parts["light"]
            picture.blit(light, light.get_rect(center=(n // 2, n // 2)), special_flags=pygame.BLEND_RGB_MULT)
            self._turned[part, frame] = picture
        return self._turned[part, frame]

    def _frame(self, i):
        return int(self.angle[i] * FRAMES / 360) % FRAMES

    def whole(self, progress):
        """The tape by itself, with holes where the sprockets go."""
        out = pygame.Surface(self.size, pygame.SRCALPHA)
        for i, (cx, cy) in enumerate(REELS):
            spool = self._wheel("spool", self._frame(i))
            out.blit(spool, spool.get_rect(center=(self._s(cx), self._s(cy))))
        out.blit(self.front, (0, 0))
        out.blit(self._tape(*(self._step(r) for r in roll_sizes(progress))), self.windows[2])
        return out

    def sprockets(self, seek=0):
        """The deck's two sprockets as (picture, where on the tape they go), turned `seek` degrees out of line."""
        return [(self._wheel("sprocket", (self._frame(i) + round(seek * FRAMES / 360)) % FRAMES), REELS[i]) for i in (0, 1)]

    def _tape(self, left, right):
        area = self.windows[2]
        picture = pygame.Surface(area.size)
        picture.fill((70, 64, 62))
        for size, (cx, cy) in zip((left, right), REELS):
            roll = self._roll(size)
            half = roll.get_width() // 2
            picture.blit(roll, (self._s(cx) - half - area.x, self._s(cy) - half - area.y))
        picture.blit(self.front, (0, 0), area)
        return picture

    def _step(self, radius):
        return max(2, int(round(radius * 2 * self.k / 4)) * 4)

    def _roll(self, size):
        if size not in self._rolls:
            if len(self._rolls) > 12:
                self._rolls.clear()
            self._rolls[size] = pygame.transform.smoothscale(self._roll_art, (size, size))
        return self._rolls[size]
