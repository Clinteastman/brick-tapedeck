"""A 5 by 7 pixel alphabet, in capitals. Each number is one row, top to bottom. From the tape deck (pixelfont.py),
shared by every Brick app through brick-ui.

On a dot grid (the dot-matrix look, grid = 4 px a dot) a letter pixel must cover whole dots, or dots come out half
lit and the letters turn to mush. So on a grid:
- sizes at least the grid keep their size, with each letter pixel stretched or shrunk to whole dots;
- smaller sizes (2 and 3 on the 4 px grid) use a 3 by 5 alphabet (DOT_GLYPHS), one dot a pixel: 16 px a letter
  and 20 px tall (size 3 is 18 and 21, so it shrinks a little; size 2 is 12 and 14, so it grows).
"""

import unicodedata

import pygame

GLYPHS = {
    "A": (14, 17, 17, 31, 17, 17, 17), "B": (30, 17, 17, 30, 17, 17, 30), "C": (14, 17, 16, 16, 16, 17, 14),
    "D": (30, 17, 17, 17, 17, 17, 30), "E": (31, 16, 16, 30, 16, 16, 31), "F": (31, 16, 16, 30, 16, 16, 16),
    "G": (14, 17, 16, 23, 17, 17, 14), "H": (17, 17, 17, 31, 17, 17, 17), "I": (14, 4, 4, 4, 4, 4, 14),
    "J": (7, 2, 2, 2, 2, 18, 12), "K": (17, 18, 20, 24, 20, 18, 17), "L": (16, 16, 16, 16, 16, 16, 31),
    "M": (17, 27, 21, 21, 17, 17, 17), "N": (17, 25, 21, 19, 17, 17, 17), "O": (14, 17, 17, 17, 17, 17, 14),
    "P": (30, 17, 17, 30, 16, 16, 16), "Q": (14, 17, 17, 17, 21, 18, 13), "R": (30, 17, 17, 30, 20, 18, 17),
    "S": (15, 16, 16, 14, 1, 1, 30), "T": (31, 4, 4, 4, 4, 4, 4), "U": (17, 17, 17, 17, 17, 17, 14),
    "V": (17, 17, 17, 17, 17, 10, 4), "W": (17, 17, 17, 21, 21, 27, 17), "X": (17, 17, 10, 4, 10, 17, 17),
    "Y": (17, 17, 10, 4, 4, 4, 4), "Z": (31, 1, 2, 4, 8, 16, 31),
    "0": (14, 17, 17, 21, 17, 17, 14), "1": (4, 12, 4, 4, 4, 4, 14), "2": (14, 17, 1, 6, 8, 16, 31),
    "3": (30, 1, 1, 14, 1, 1, 30), "4": (2, 6, 10, 18, 31, 2, 2), "5": (31, 16, 30, 1, 1, 17, 14),
    "6": (6, 8, 16, 30, 17, 17, 14), "7": (31, 1, 2, 4, 8, 8, 8), "8": (14, 17, 17, 14, 17, 17, 14),
    "9": (14, 17, 17, 15, 1, 2, 12),
    " ": (0, 0, 0, 0, 0, 0, 0), ".": (0, 0, 0, 0, 0, 12, 12), ",": (0, 0, 0, 0, 12, 4, 8),
    ":": (0, 12, 12, 0, 12, 12, 0), ";": (0, 12, 12, 0, 12, 4, 8), "'": (12, 4, 8, 0, 0, 0, 0),
    '"': (10, 10, 10, 0, 0, 0, 0), "-": (0, 0, 0, 14, 0, 0, 0), "_": (0, 0, 0, 0, 0, 0, 31),
    "+": (0, 4, 4, 31, 4, 4, 0), "/": (1, 1, 2, 4, 8, 16, 16), "\\": (16, 16, 8, 4, 2, 1, 1),
    "&": (12, 18, 20, 8, 21, 18, 13), "!": (4, 4, 4, 4, 4, 0, 4), "?": (14, 17, 1, 2, 4, 0, 4),
    "(": (2, 4, 8, 8, 8, 4, 2), ")": (8, 4, 2, 2, 2, 4, 8), "[": (14, 8, 8, 8, 8, 8, 14),
    "]": (14, 2, 2, 2, 2, 2, 14), ">": (8, 4, 2, 1, 2, 4, 8), "<": (2, 4, 8, 16, 8, 4, 2),
    "#": (10, 10, 31, 10, 31, 10, 10), "%": (24, 25, 2, 4, 8, 19, 3), "*": (0, 4, 21, 14, 21, 4, 0),
    "=": (0, 0, 31, 0, 31, 0, 0), "@": (14, 17, 1, 13, 21, 21, 14), "$": (4, 15, 20, 14, 5, 30, 4),
    "|": (4, 4, 4, 4, 4, 4, 4), "~": (0, 0, 8, 21, 2, 0, 0), "^": (4, 10, 17, 0, 0, 0, 0), "`": (8, 4, 2, 0, 0, 0, 0),
}  # fmt: skip
DOT_GLYPHS = {
    "A": (2, 5, 7, 5, 5), "B": (6, 5, 6, 5, 6), "C": (3, 4, 4, 4, 3), "D": (6, 5, 5, 5, 6), "E": (7, 4, 6, 4, 7),
    "F": (7, 4, 6, 4, 4), "G": (3, 4, 5, 5, 3), "H": (5, 5, 7, 5, 5), "I": (7, 2, 2, 2, 7), "J": (1, 1, 1, 5, 2),
    "K": (5, 5, 6, 5, 5), "L": (4, 4, 4, 4, 7), "M": (5, 7, 7, 5, 5), "N": (6, 5, 5, 5, 5), "O": (2, 5, 5, 5, 2),
    "P": (6, 5, 6, 4, 4), "Q": (2, 5, 5, 6, 3), "R": (6, 5, 6, 5, 5), "S": (3, 4, 2, 1, 6), "T": (7, 2, 2, 2, 2),
    "U": (5, 5, 5, 5, 7), "V": (5, 5, 5, 5, 2), "W": (5, 5, 7, 7, 5), "X": (5, 5, 2, 5, 5), "Y": (5, 5, 2, 2, 2),
    "Z": (7, 1, 2, 4, 7), "0": (7, 5, 5, 5, 7), "1": (2, 6, 2, 2, 7), "2": (6, 1, 2, 4, 7), "3": (6, 1, 2, 1, 6),
    "4": (5, 5, 7, 1, 1), "5": (7, 4, 6, 1, 6), "6": (3, 4, 7, 5, 7), "7": (7, 1, 2, 2, 2), "8": (7, 5, 7, 5, 7),
    "9": (7, 5, 7, 1, 6), " ": (0, 0, 0, 0, 0), ".": (0, 0, 0, 0, 2), ",": (0, 0, 0, 2, 4), ":": (0, 2, 0, 2, 0),
    ";": (0, 2, 0, 2, 4), "'": (2, 2, 0, 0, 0), '"': (5, 5, 0, 0, 0), "-": (0, 0, 7, 0, 0), "_": (0, 0, 0, 0, 7),
    "+": (0, 2, 7, 2, 0), "/": (1, 1, 2, 4, 4), "\\": (4, 4, 2, 1, 1), "&": (2, 5, 2, 5, 3), "!": (2, 2, 2, 0, 2),
    "?": (6, 1, 2, 0, 2), "(": (1, 2, 2, 2, 1), ")": (4, 2, 2, 2, 4), "[": (3, 2, 2, 2, 3), "]": (6, 2, 2, 2, 6),
    ">": (4, 2, 1, 2, 4), "<": (1, 2, 4, 2, 1), "#": (5, 7, 5, 7, 5), "%": (5, 1, 2, 4, 5), "*": (0, 5, 2, 5, 0),
    "=": (0, 7, 0, 7, 0), "@": (7, 5, 7, 4, 7), "$": (3, 6, 2, 3, 6), "|": (2, 2, 2, 2, 2), "~": (0, 3, 6, 0, 0),
    "^": (2, 5, 0, 0, 0), "`": (4, 2, 0, 0, 0),
}  # fmt: skip
SWAP = str.maketrans({"‘": "'", "’": "'", "“": '"', "”": '"', "–": "-", "—": "-"})
SWAP.update(str.maketrans({"…": "...", "×": "X", "·": "-", "ø": "O", "Ø": "O"}))


def plain(text):
    """The text in letters this alphabet has, or None when it can not be written with it."""
    text = unicodedata.normalize("NFKD", text.translate(SWAP))
    text = "".join(c for c in text if not unicodedata.combining(c)).upper()
    return text if all(c in GLYPHS for c in text) else None


def _on(n, scale, grid):
    """Where letter pixel n starts, in px, on a grid (whole grid steps)."""
    return round(n * scale / grid) * grid


def width(text, scale, grid=1):
    if grid > 1 and scale < grid:
        return max(0, len(text) * 4 - 1) * grid
    if grid > 1:
        return _on(max(0, len(text) * 6 - 1), scale, grid)
    return max(0, len(text) * 6 - 1) * scale


def height(scale, grid=1):
    if grid > 1 and scale < grid:
        return 5 * grid
    if grid > 1:
        return _on(7, scale, grid)
    return 7 * scale


def render(text, scale, colour, grid=1):
    """Draw text already passed through plain(), on a grid of `grid` px (1: none)."""
    out = pygame.Surface((max(1, width(text, scale, grid)), height(scale, grid)), pygame.SRCALPHA)
    if grid > 1 and scale < grid:
        for i, ch in enumerate(text):
            for y, row in enumerate(DOT_GLYPHS[ch]):
                for x in range(3):
                    if row >> (2 - x) & 1:
                        out.fill(colour, ((i * 4 + x) * grid, y * grid, grid, grid))
        return out
    for i, ch in enumerate(text):
        for y, row in enumerate(GLYPHS[ch]):
            for x in range(5):
                if row >> (4 - x) & 1:
                    n = i * 6 + x
                    if grid > 1:
                        x0, y0 = _on(n, scale, grid), _on(y, scale, grid)
                        out.fill(colour, (x0, y0, _on(n + 1, scale, grid) - x0, _on(y + 1, scale, grid) - y0))
                    else:
                        out.fill(colour, (n * scale, y * scale, scale, scale))
    return out
