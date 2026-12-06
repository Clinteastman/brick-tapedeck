"""The TAPE option's other two tapes, made of brick-ui's dots, so they show in every LOOK.

Dots: the cassette drawn in dots (dots along its outlines, a looser grid of dim dots for its shell, clean pixel
letters on its label), with turning reels. Icon + cover: a small tape in dots, the song in words, and the cover as
dots on the right. The still parts are drawn once per look (dots.layer) and copied each frame.
"""

import math

import pygame
from brick_ui import dots
from brick_ui.style import AMBER, BG, DIM, INK

AREA = pygame.Rect(0, 0, 1024, 600)  # where the real tape would be
BODY = (34, 14, 990, 590)
LABEL = (84, 64, 940, 418)
STRIP = (104, 82, 920, 156)
REELS = ((306, 272), (716, 272))
WINDOW = (390, 206, 634, 338)
BOTTOM = [(214, 452), (810, 452), (840, 590), (184, 590)]
BOTTOM_BOX = (184, 452, 840, 590)
SCREWS = ((60, 40), (964, 40), (60, 562), (964, 562))
HUB = 44  # the turning part of a reel fits in this radius
HEART = ("01100110", "11111111", "11111111", "11111111", "01111110", "00111100", "00011000")
LABEL_FILL = (72, 72, 72)


def _box(x0, y0, x1, y1):
    return pygame.Rect(x0, y0, x1 - x0, y1 - y0)


def _in(box, x, y, pad=0):
    return box[0] + pad < x < box[2] - pad and box[1] + pad < y < box[3] - pad


def _shell(x, y):
    if not _in(BODY, x, y, 6) or _in(LABEL, x, y, -8) or _in(BOTTOM_BOX, x, y, -6):
        return False
    return all(math.dist((x, y), s) > 22 for s in SCREWS)


def _label(x, y):
    if not _in(LABEL, x, y, 6) or _in(STRIP, x, y, -6) or _in(WINDOW, x, y, -8):
        return False
    return all(math.dist((x, y), c) > 76 for c in REELS)


def _still(p):
    """The cassette's parts that never move."""
    dots.fill(p, _box(*BODY), _shell)
    dots.fill(p, _box(*LABEL), _label, LABEL_FILL)
    dots.round_rect(p, _box(*BODY), 34)
    dots.round_rect(p, _box(*LABEL), 14, DIM)
    for x, y in SCREWS:
        dots.ring(p, x, y, 13, DIM, 7)
        dots.line(p, (x - 6, y), (x + 6, y), DIM, 6)
        dots.line(p, (x, y - 6), (x, y + 6), DIM, 6)
    for x, y in REELS:
        dots.ring(p, x, y, 64, INK)
    dots.round_rect(p, _box(*WINDOW), 18)
    for x in range(WINDOW[0] + 30, WINDOW[2] - 20, 46):  # the tape seen through the window
        dots.line(p, (x, WINDOW[1] + 22), (x, WINDOW[3] - 22), dots.FILL, 9)
    dots.path(p, BOTTOM, DIM)
    dots.ring(p, 512, 492, 16, DIM, 7)
    for x in (282, 742):
        dots.ring(p, x, 560, 15, DIM, 7)
    for x in (360, 630):
        dots.round_rect(p, (x, 530, 38, 36), 8, DIM)
    dots.round_rect(p, _box(*STRIP), 10, DIM)


def _hub(p, x, y, angle):
    """The turning middle of a reel: its hub and three spokes."""
    dots.ring(p, x, y, 40, DIM)
    dots.ring(p, x, y, 14, INK, 7)
    for k in range(3):
        a = math.radians(angle + k * 120)
        dots.line(p, (x + 16 * math.cos(a), y + 16 * math.sin(a)), (x + 36 * math.cos(a), y + 36 * math.sin(a)), INK, 7)


def _key(look):
    return look.name, look.preset.name, look.dimmer


class DotTape:
    """The cassette in dots."""

    def __init__(self):
        self._made = None  # (look, picture of the still parts)

    def _layer(self, look):
        if not self._made or self._made[0] != _key(look):
            self._made = (_key(look), dots.layer(AREA.size, look, _still))
        return self._made[1]

    def draw(self, p, title, sub, liked, angles):
        p.s.fill(p.c(BG), AREA)
        p.s.blit(self._layer(p.look), AREA)
        title = p.fit(title, STRIP[2] - STRIP[0] - 110, 4)
        p.text(124, 96, title, 4, INK)
        p.text(124, 134, p.fit(sub, STRIP[2] - STRIP[0] - 40, 2), 2, DIM)
        p.text(872, 102, "A", 5, AMBER)
        if liked:
            dots.block(p, 842, 330, HEART, AMBER)
        self.move(p, angles)

    def move(self, p, angles):
        """The reels, turned. Returns the places drawn."""
        out = []
        layer = self._layer(p.look)
        for (x, y), angle in zip(REELS, angles):
            box = pygame.Rect(x - HUB, y - HUB, HUB * 2, HUB * 2)
            p.s.fill(p.c(BG), box)
            p.s.blit(layer, box, box)
            _hub(p, x, y, -angle)  # the same way round as the real tape's reels
            out.append(box)
        return out


ICON = pygame.Rect(40, 40, 260, 168)
COVER = pygame.Rect(520, 24, 464, 552)


def _icon(p):
    """A small cassette in dots."""
    x, y, w, h = ICON
    dots.round_rect(p, ICON, 14, INK, 6, 2.2)
    dots.round_rect(p, (x + 18, y + 14, w - 36, 92), 8, DIM, 6, 2.2)
    for cx in (x + 78, x + w - 78):
        dots.ring(p, cx, y + 60, 24, INK, 6, 2.2)
        dots.ring(p, cx, y + 60, 7, INK, 5, 2.2)
    dots.round_rect(p, (x + 112, y + 44, w - 224, 32), 6, DIM, 6, 2.2)
    dots.path(p, [(x + 46, y + h - 2), (x + 62, y + 120), (x + w - 62, y + 120), (x + w - 46, y + h - 2)], DIM, False, 6,
              2.2)


class IconTape:
    """A small tape, the song in words, and its cover as dots."""

    def __init__(self):
        self._made = None  # (look, cover, picture)

    def _layer(self, look, cover):
        if not self._made or self._made[:2] != (_key(look), id(cover)):
            def draw(p):
                _icon(p)
                if cover is not None:
                    dots.picture(p, cover, COVER, 8, 3.2)
            self._made = (_key(look), id(cover), dots.layer(AREA.size, look, draw), cover)
        return self._made[2]

    def draw(self, p, title, artist, album, liked, cover):
        p.s.fill(p.c(BG), AREA)
        p.s.blit(self._layer(p.look, cover), AREA)
        width = COVER.x - ICON.x - 40
        y = 250
        for line in p.lines_cut(title, width, 4, 3):
            p.text(ICON.x, y, line, 4, INK)
            y += 40
        y += 16
        for words, colour in ((artist, INK), (album, DIM)):
            for line in p.lines_cut(words, width, 3, 2):
                p.text(ICON.x, y, line, 3, colour)
                y += 32
            y += 8
        p.text(ICON.x, 540, "Side A", 2, DIM)
        if liked:
            dots.block(p, ICON.right + 30, ICON.y + 56, HEART, AMBER)
        if cover is None:
            p.text(COVER.centerx, COVER.centery, "No picture", 2, DIM, centre=True, middle=True)
