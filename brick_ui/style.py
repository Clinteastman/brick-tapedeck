"""The palette and spacing sheet: one place for every colour and measure the Brick apps share.

Change a value here and every app that takes the next
brick-ui version gets it.
"""

from __future__ import annotations

# ---- screen
W, H = 1024, 768

# ---- colours (RGB)
BG = (0, 0, 0)  # background, and inside boxes
INK = (242, 242, 242)  # normal text
DIM = (140, 140, 140)  # second lines, help text, "Off" values, button words
AMBER = (255, 150, 30)  # the one accent: chosen row, titles, values that are on, box edges, errors
LINE = (70, 70, 70)  # rules and unlit marks
ACCENT = AMBER
GOOD, BAD = INK, AMBER  # what goes well is said in white, what goes wrong in amber (one accent only)

# the picture colours (OP-1 style): for line pictures and the label over them, never for running text
BLUE = (70, 160, 255)
GREEN = (60, 200, 110)
RED = (240, 60, 45)
PICTURE_COLOURS = (BLUE, GREEN, AMBER, RED, INK)
# more colours for an item that has none of its own
MORE_COLOURS = (BLUE, GREEN, AMBER, RED, (190, 120, 255), (255, 110, 190))
# the tape deck's six tape colours, for variety in pictures, not for text
TAPES = ((255, 107, 94), (63, 184, 175), (244, 201, 93), (143, 122, 229), (90, 169, 230), (236, 127, 177))

# ---- letter sizes (pixel size of the 5 x 7 alphabet)
SMALL, BODY, BIG = 2, 3, 4

# ---- layout
LEFT, RIGHT = 40, 984  # margins; rules run between them
PAD = LEFT
TITLE_Y = 30  # the title's top
TITLE_BAR = 58  # the 4 px bar under the title word
TITLE_RULE = 74
TOP, BOTTOM = 96, 700  # where a screen's body may draw: under the title's rule, above the hints' rule
FOOT_RULE, FOOT = 712, 742  # the hints' rule, and the middle of the hints line
RULE_W = 2

# rows
ROW, BIG_ROW = 44, 72  # list rows; the chosen one is taller and shows a second line
SETTING_STEPS = ((6, 90), (7, 78), (8, 66))  # settings rows: (up to this many rows, step); more than 8: 60
SETTING_STEP_MIN = 60
LABEL_W = 210  # where a "label<tab>value" line's value starts

# boxes over the screen
SHADE_ALPHA = 190  # how dark the screen behind a box goes
MENU_W = 760
MENU_ROW = 66
TOAST_S = 5.0

# chips
CHIP_H, CHIP_PAD, CHIP_GAP = 24, 8, 8

# frame rates (tape deck power.py). FRAME_RATE is the one cap for moving screens: the Pacer's default. 30 keeps
# the CPU (and the battery) low; an app that wants the headroom sets brick_ui.style.FRAME_RATE = 60 before making
# its Pacer, or passes Pacer(fps=60). FPS_MOVING is the same number, kept for older apps.
FRAME_RATE = 30
FPS_MOVING, FPS_REELS, FPS_REST, FPS_DARK = FRAME_RATE, 24, 15, 6

# hold to confirm
HOLD_S = 2.0


def dim(colour, by: float = 0.38) -> tuple:
    """A colour at a fraction of its brightness."""
    return tuple(round(c * by) for c in colour[:3])


def lift(colour, floor: int = 170) -> tuple:
    """A colour lifted so its brightest channel is at least `floor`, so it shows on black."""
    rgb = tuple(colour[:3])
    top = max(rgb) or 1
    if top < floor:
        rgb = tuple(min(255, round(c * floor / top)) for c in rgb)
    return rgb


def item_colour(hexa: str | None = None, key: str = "") -> tuple:
    """An item's own colour from "#rrggbb", lifted to show on black. Without one: one of MORE_COLOURS picked from
    key, the same every time."""
    hexa = hexa or ""
    if len(hexa) == 7 and hexa.startswith("#"):
        try:
            return lift(tuple(int(hexa[i:i + 2], 16) for i in (1, 3, 5)))
        except ValueError:
            pass
    return MORE_COLOURS[sum(map(ord, key or "")) % len(MORE_COLOURS)]


def setting_step(rows: int) -> int:
    for most, step in SETTING_STEPS:
        if rows <= most:
            return step
    return SETTING_STEP_MIN
