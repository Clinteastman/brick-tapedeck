"""The tape coming out of the deck, and going back in.

There is no lid. The top of the tape springs up towards you, off the sprockets, and then it
slides out. It goes back in bottom edge first, lays back, and is pressed home.
The pictures in art/deck are our own, made by tools/make_deck.py.
"""

import math
import threading

import pygame

from .pixels import ready

W, H = 1024, 600  # the part of the screen that moves
AT, SIZE = (16, 10), (992, 584)
ANGLE, AWAY = math.radians(19), 1250.0
MIDDLE = (512, 300)  # straight in front of you
HINGE = AT[1] + SIZE[1]  # the tape tips on its bottom edge
BAND = 4  # rows drawn at a time: about 21 ms a frame on a Brick, 29 with 2
OUT, IN = "out", "in"
POP, WAIT, SLIDE = 0.26, 0.10, 0.44  # seconds, coming out: sprung up, a beat, then away
SPRUNG = 34  # how far it pops up
DROP, LAY, PRESS = 0.42, 0.40, 0.20  # going in: down, back, and a push onto the sprockets
STEEP = 1.7  # held more on edge as it goes in
FADE = 0.24  # between the deck and the lists
FAST = 1.6  # how much quicker it goes for a new song
SEEK = 40  # degrees the sprockets turn to find their place
CLEAR = 700  # how far it has to go to be out of sight
AREA = pygame.Rect(0, 0, W, H)


def place(up, tipped):
    """Where a point this far up the tape is, as (y, size), with the tape tipped this much (1 is when it stands out).

    The deck never moves. The tape's bottom edge stays where it is, and its top comes towards you.
    """
    angle = ANGLE * tipped
    size = AWAY / (AWAY - up * math.sin(angle))
    return MIDDLE[1] - (up * math.cos(angle) - (HINGE - MIDDLE[1])) * size, size


def spring(x):
    """Up fast, a bit too far, and back to rest at 1."""
    return 1 - (1 - x) * math.exp(-3.2 * x) * math.cos(7.5 * x)


def stance(kind, seconds):
    """(how tipped, how far lifted, how hard pressed), or None when it is over."""
    if kind == OUT:
        seconds = max(0.0, seconds)  # waiting to start: as it sits
        if seconds < POP:
            k = spring(seconds / POP)
            return k, SPRUNG * k, 0.0
        if seconds < POP + WAIT:
            return 1.0, float(SPRUNG), 0.0
        if seconds < POP + WAIT + SLIDE:
            k = max(0.0, seconds - POP - WAIT) / SLIDE  # never a hair below nothing
            return 1.0, SPRUNG + (CLEAR - SPRUNG) * k**1.8, 0.0
        return None
    if seconds < DROP:
        k = 1 - max(0.0, seconds) / DROP
        return STEEP, CLEAR * k**1.8, 0.0
    seconds -= DROP
    if seconds < LAY:  # its bottom edge is in, and the rest goes back
        k = seconds / LAY
        return STEEP * (1 - k**1.6), 0.0, 0.0
    seconds -= LAY
    if seconds < PRESS:
        k = seconds / PRESS
        return 0.0, 0.0, math.sin(math.pi * k) * (1 - 0.35 * k)
    return None


class Eject:
    def __init__(self, art):
        self._loaded = self._deck = None
        self._shade = shade()
        self.kind = None
        self._began = 0.0
        self._tape = self._front = None
        self._speed = 1.0
        # read off the card ahead of time, as it is slow
        threading.Thread(target=self._load, args=(art / "deck" / "deck.jpg",), daemon=True).start()

    def _load(self, path):
        try:
            self._loaded = pygame.image.load(str(path))
        except (OSError, pygame.error):
            pass  # then there is nothing to show, and the tape just goes

    @property
    def ready(self):
        return bool(self._loaded or self._deck)

    @property
    def deck(self):
        """The deck picture, or None while it is still being read."""
        self.prepare()
        return self._deck

    def prepare(self):
        """Get the picture into the screen's own form, so that starting is quick."""
        if self._loaded:
            self._deck, self._loaded = ready(self._loaded, alpha=False), None

    def start(self, kind, now, speed=1.0, tape=None):
        """tape: (the cassette's front, its whole picture) made ahead, so the first frame has nothing to make."""
        if self.ready:
            self.kind, self._began, self._speed = kind, now, speed
            self._front, self._tape = tape or (None, self._tape)

    def waiting(self, now):
        """Started, to begin later (after a fade): as it sits until then."""
        return self.kind is not None and now < self._began

    def stop(self):
        self.kind = self._tape = self._front = None

    def step(self, screen, now, cassette, progress):
        """Draw where it has got to. Returns the place drawn, or None when it is over."""
        at = stance(self.kind, (now - self._began) * self._speed)
        if at is None:
            self.stop()
            return None
        self.prepare()
        if self._front is not cassette.front:  # new, or its label has changed
            self._front = cassette.front
            self._tape = cassette.whole(progress)
        tipped, lifted, pressed = at
        clip = screen.get_clip()
        screen.set_clip(AREA)
        screen.blit(self._deck, (0, 0))
        seek = SEEK * min(1.0, tipped * 2) if self.kind == IN else 0
        for picture, (x, y) in cassette.sprockets(seek):
            screen.blit(picture, picture.get_rect(center=(AT[0] + x, AT[1] + y)))
        self._draw(screen, tipped, lifted, pressed)
        screen.set_clip(clip)
        return AREA

    def _push(self, screen, pressed):
        """Flat, and pushed in a little."""
        w, h = SIZE
        k = 1 - 0.014 * pressed
        small = pygame.transform.scale(self._tape, (int(w * k), int(h * k)))
        screen.blit(small, small.get_rect(center=(AT[0] + w // 2, AT[1] + h // 2)))

    def _draw(self, screen, tipped, lifted, pressed):
        if lifted:
            y, _ = place(lifted, tipped)
            screen.blit(self._shade, (0, int(y)))
        if pressed > 0.02:
            self._push(screen, pressed)
            return
        w, h = SIZE
        if not tipped and not lifted:  # as it sits: flat, so whole (not in 146 strips, which cost a Brick 40 ms)
            screen.blit(self._tape, ((W - w) // 2, round(place(h, 0.0)[0])))
            return
        for v in range(0, h, BAND):
            up = h - v + lifted
            top, size = place(up, tipped)
            bottom, next_size = place(up - BAND, tipped)
            if bottom < 0 or top >= H:
                continue
            top, bottom = math.floor(top), math.ceil(bottom)
            wide = int(w * (size + next_size) / 2)
            strip = pygame.transform.scale(self._tape.subsurface((0, v, w, BAND)), (wide, max(1, bottom - top)))
            screen.blit(strip, ((W - wide) // 2, top))


def shade():
    """What the tape shades just below itself on its way out."""
    s = pygame.Surface((W, 56), pygame.SRCALPHA)
    for y in range(56):
        for i in range(30):  # it fades away at the sides too
            x = 78 + i * 3
            s.fill((0, 0, 0, int(150 * (1 - y / 56) ** 2 * (i + 1) / 30)), (x, y, W - 2 * x, 1))
    return s
