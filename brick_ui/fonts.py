"""Fonts: the pixel letters at a size, and DejaVuSans for text they can't show (other scripts).

Letters has the parts of pygame's Font the screens use: size(text), get_height() and render(text, colour).
"""

from __future__ import annotations

from pathlib import Path

import pygame

from . import pixelfont

FONT_DIRS = ("/usr/share/fonts/dejavu", "/usr/share/fonts/truetype/dejavu", "/usr/share/fonts/TTF",
             "/usr/share/fonts")

_fonts: dict = {}


def find_font(bold: bool = False) -> str | None:
    """DejaVuSans (or bold) on the Brick; on a PC whatever is close."""
    name = "DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf"
    for folder in FONT_DIRS:
        if (Path(folder) / name).exists():
            return str(Path(folder) / name)
    return pygame.font.match_font("dejavusans,verdana,arial", bold=bold)


def font(px: int, bold: bool = False) -> pygame.font.Font:
    """A DejaVuSans font at px, made once."""
    key = (px, bold)
    if key not in _fonts:
        if not pygame.font.get_init():
            pygame.font.init()
        _fonts[key] = pygame.font.Font(find_font(bold), px)
    return _fonts[key]


class Letters:
    """The pixel alphabet at one size (2 small, 3 normal, 4 big). Text it can't show falls back to DejaVuSans at
    size x 8. grid: the look's dot grid in px (1: none); on a grid the letters land on whole dots (pixelfont.py).
    Painter gives each look's grid by itself (Letters.on)."""

    def __init__(self, scale: int, grid: int = 1):
        self.scale = scale
        self.grid = grid
        self._on: dict = {}

    def on(self, grid: int) -> "Letters":
        """These letters on a dot grid of this many px."""
        if grid == self.grid:
            return self
        got = self._on.get(grid)
        if got is None:
            got = self._on[grid] = Letters(self.scale, grid)
        return got

    def fallback(self) -> pygame.font.Font:
        return font(self.scale * 8)

    def size(self, text: str) -> tuple[int, int]:
        words = pixelfont.plain(text)
        if words is None:
            return self.fallback().size(text)
        return pixelfont.width(words, self.scale, self.grid), pixelfont.height(self.scale, self.grid)

    def get_height(self) -> int:
        return pixelfont.height(self.scale, self.grid)

    def render(self, text: str, colour) -> pygame.Surface:
        words = pixelfont.plain(text)
        if words is None:
            return self.fallback().render(text, True, colour)
        return pixelfont.render(words, self.scale, colour, self.grid)
