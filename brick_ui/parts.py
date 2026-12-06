"""The screen parts apps use, each drawn from plain data (no app objects), so any app can use them.

Lists, sections, chips, item rows and cards, a first screen (home), confirm, work, flash map, menu, settings rows,
question box, toast and loading dots. Text is placed by its top. Every colour goes through the Painter, so the
parts show in any look.
"""

from __future__ import annotations

from dataclasses import dataclass, field

import pygame

from .painter import Painter
from .pictures import big_number, big_number_width, pictogram
from .style import (AMBER, BG, BIG_ROW, BOTTOM, CHIP_GAP, CHIP_H, CHIP_PAD, DIM, GREEN, H, INK, LABEL_W, LEFT, LINE,
                    MENU_ROW, MENU_W, RIGHT, ROW, TOP, W, dim, setting_step)


# ---------------------------------------------------------------------------------- text blocks ---
def sections(p: Painter, parts, x: int, y: int, width: int, bottom: int, first: int = 0) -> tuple[int, int]:
    """Blocks of text, each (text, colour), a small gap between them. A "label<tab>value" line has its label DIM
    on the left and the value in a column. Starts at line `first`. Returns (lines shown, lines in all)."""
    lines = []  # (label or None, text, colour, gap above)
    for n, (text, colour) in enumerate(parts):
        top = True
        for para in text.split("\n"):
            label, tab, value = para.partition("\t")
            if tab:
                for i, line in enumerate(p.wrap(value, width - LABEL_W)):
                    lines.append((label if i == 0 else "", line, colour, 12 if top and n else 0))
                    top = False
            else:
                for line in p.wrap(para, width):
                    lines.append((None, line, colour, 12 if top and n else 0))
                    top = False
    shown = 0
    for label, line, colour, gap in lines[first:]:
        y += gap if shown else 0
        if y + 32 > bottom:
            break
        if label is None:
            p.text(x, y, line, p.body, colour)
        else:
            p.text(x, y, label, p.body, DIM)
            p.text(x + LABEL_W, y, line, p.body, colour)
        y += 34
        shown += 1
    return shown, len(lines)


def empty(p: Painter, text: str, right_edge: int = RIGHT, error: bool = False) -> None:
    """Why a list is empty, in plain words (DIM), or an error in amber with "Press A to try again"."""
    lines = p.wrap(text, right_edge - LEFT)
    for i, line in enumerate(lines):
        p.text(LEFT, TOP + 12 + i * 34, line, p.body, AMBER if error else DIM)
    if error:
        p.text(LEFT, TOP + 12 + len(lines) * 34 + 20, "Press A to try again", p.small, DIM)


def loading(p: Painter, x: int, y: int, t: float, word: str = "Loading") -> None:
    """"Loading..." in DIM, the dots counting up."""
    p.text(x, y, word + "." * (int(t * 3) % 4), p.body, DIM)


def more_note(p: Painter, above: int, below: int, y: int = BOTTOM - 14, x: int = LEFT) -> None:
    """"3 more above, 2 more below" when a list does not fit."""
    words = [w for w in ("%d more above" % above if above else "", "%d more below" % below if below else "") if w]
    if words:
        p.text(x, y, ", ".join(words), p.small, DIM)


# ---------------------------------------------------------------------------------------- lists ---
@dataclass
class Row:
    """One list row: the label, a DIM second line shown when chosen, a small tag on the right."""
    label: str
    sub: str = ""
    right: str = ""
    colour: tuple = INK
    right_colour: tuple = DIM
    data: object = None


def window(sel: int, count: int, fits: int) -> tuple[int, int]:
    """The rows to show (first, last) so the cursor stays in the middle: `fits` short rows plus the chosen one."""
    first = min(max(0, sel - fits // 2), max(0, count - fits - 1))
    return first, min(count, first + fits + 1)


def list_rows(p: Painter, rows: list[Row], sel: int, top: int = TOP, bottom: int = BOTTOM - 34,
              right_edge: int = RIGHT) -> int:
    """Rows: the chosen one in amber with ">" and its second line (taller), the list kept around the cursor, and
    "N more above, N more below". Returns how many short rows fit (what L1 and R1 page by)."""
    fits = max(1, (bottom - top - BIG_ROW) // ROW)
    if not rows:
        return fits
    sel = max(0, min(sel, len(rows) - 1))
    first, last = window(sel, len(rows), fits)
    y = top
    for i in range(first, last):
        row, on = rows[i], i == sel
        room = right_edge - LEFT - 34
        if row.right:
            room -= p.text(right_edge, y + 15, row.right, p.small, AMBER if on else row.right_colour,
                           right=True) + 20
        if on:
            p.text(LEFT, y + 12, ">", p.body, AMBER)
        p.text(LEFT + 34, y + 12, p.fit(row.label, room), p.body, AMBER if on else row.colour)
        if on and row.sub:
            p.text(LEFT + 34, y + 44, p.fit(row.sub, right_edge - LEFT - 34, p.small), p.small, DIM)
        y += BIG_ROW if on and row.sub else ROW
    more_note(p, first, len(rows) - last, bottom + 20)
    return fits


OFF_WORDS = ("Off", "Open", "Never", "off", "")


def settings(p: Painter, rows, cursor: int, top: int = TOP) -> None:
    """Settings rows (tape deck): name in size 4 (amber when chosen, ">" before it), the value right-aligned in
    size 4 (amber when on, DIM for Off/Never/Open), one line of help in size 2 DIM under it. rows: (name, value,
    what it does)."""
    step = setting_step(len(rows))
    for i, (name, value, what) in enumerate(rows):
        on = i == cursor
        y = top + i * step
        if on:
            p.text(LEFT, y, ">", p.big, AMBER)
        p.text(LEFT + 44, y, name, p.big, AMBER if on else INK)
        p.text(RIGHT, y, value, p.big, DIM if value in OFF_WORDS else AMBER, right=True)
        p.text(LEFT + 44, y + (38 if step < 78 else 43), what, p.small, DIM)


# --------------------------------------------------------------------------- boxes over the screen ---
def menu(p: Painter, title: str, rows, sel: int) -> pygame.Rect:
    """A box over the screen (darkened behind): title in DIM, rows in big letters with ">" for the chosen one, a
    value on the right (amber, DIM when off). rows: (label, value). Draw the screen under it first."""
    p.darken()
    box = pygame.Rect(0, 0, MENU_W, 100 + MENU_ROW * len(rows))
    box.center = (W // 2, (TOP + BOTTOM) // 2)
    p.box(box)
    p.text(box.x + 32, box.y + 28, title, p.body, DIM)
    y = box.y + 76
    for i, (label, value) in enumerate(rows):
        on = i == sel
        if on:
            p.text(box.x + 32, y, ">", p.big, AMBER)
        p.text(box.x + 72, y, label, p.big, AMBER if on else INK)
        p.text(box.right - 32, y, value, p.big, DIM if value in OFF_WORDS + ("all",) else AMBER, right=True)
        y += MENU_ROW
    return box


def question(p: Painter, text: str, yes: str = "Yes", no: str = "No") -> pygame.Rect:
    """A question box (tape deck): the screen darkened, wrapped text, then "A Yes   B No"."""
    p.darken()
    lines = p.wrap(text, 740)
    box = pygame.Rect(0, 0, 860, 150 + len(lines) * 38)
    box.center = (W // 2, H // 2)
    p.box(box)
    for i, line in enumerate(lines):
        p.text(box.x + 48, box.y + 44 + i * 38, line, p.body, INK)
    x = box.x + 48
    for key, word in (("A", yes), ("B", no)):
        x += p.text(x, box.bottom - 58, key, p.body, AMBER) + 18
        x += p.text(x, box.bottom - 58, word, p.body, INK) + 70
    return box


def toast(p: Painter, message: str) -> pygame.Rect:
    """A short message in an amber-edged box at the top of the screen, amber text, wrapped if long."""
    lines = p.wrap(message, RIGHT - LEFT - 48)
    w = min(RIGHT - LEFT, max(p.width(line) for line in lines) + 48)
    box = pygame.Rect((W - w) // 2, 12, w, 20 + 32 * len(lines))
    p.box(box)
    for i, line in enumerate(lines):
        p.text(box.centerx, box.y + 16 + i * 32, line, p.body, AMBER, centre=True)
    return box


# ---------------------------------------------------------------------------------------- chips ---
@dataclass
class Chip:
    """A tag. Filled (black text on colour) says something true of this item now: new (GREEN), new version
    (BLUE), link only (RED), beta (AMBER), saved (INK). Outlined (LINE box, coloured text) says what it is."""
    word: str
    colour: tuple = DIM
    filled: bool = False


def chip_width(p: Painter, chip: Chip) -> int:
    return p.width(chip.word, p.small) + 2 * CHIP_PAD


def draw_chips(p: Painter, x: int, y: int, right: int, chips) -> int:
    """Chips in a row from x; they stop at the edge rather than wrap. Returns how many were drawn."""
    n = 0
    for chip in chips:
        chip = chip if isinstance(chip, Chip) else Chip(*chip)
        w = chip_width(p, chip)
        if x + w > right:
            break
        if chip.filled:
            p.rect(chip.colour, (x, y, w, CHIP_H))
            p.text(x + CHIP_PAD, y + 5, chip.word, p.small, BG)
        else:
            p.rect(LINE, (x, y, w, CHIP_H), 2)
            p.text(x + CHIP_PAD, y + 5, chip.word, p.small, chip.colour)
        x += w + CHIP_GAP
        n += 1
    return n


# ----------------------------------------------------------------------------- items: rows, cards ---
@dataclass
class Item:
    """Something to show as a row or a card (after The Firmware Hub's list): its name, colour and facts."""
    name: str
    colour: tuple = INK
    version: str = ""
    by: str = ""
    chips: list = field(default_factory=list)
    what: str = ""
    link: str = ""  # shown under it, e.g. "github.com/owner/repo"
    count: str = ""  # e.g. "18,333"
    count_word: str = "installs"
    trend: str = ""  # e.g. "+2,425 this week", in GREEN
    picture: object = None  # a PIL image or pygame surface, or None for the stand-in
    faded: bool = False  # e.g. a link-only item: its name a little darker
    starred: bool = False  # a favourite: "* by maker" in amber


ROW_SHUT, ROW_OPEN = 104, 196  # an item's row, and the chosen one with what it does under it
THUMB_W, THUMB_H = 136, 88


def thumb(p: Painter, item: Item, box: pygame.Rect) -> None:
    """The item's picture fitted in box with a 1 px LINE edge or, with none, its name on a dark field of its
    colour (22%)."""
    if item.picture is not None:
        p.rect(BG, box)
        p.picture(item.picture, box)
    else:
        p.rect(dim(item.colour, .22), box)
        font = p.letters(p.body if box.w > 200 else p.small)  # as the look draws it (dot-matrix letters are taller)
        step = font.get_height() + 6
        lines = p.wrap(item.name, box.w - 16, font)[:max(1, min(2, (box.h - 8) // step))]
        top = box.centery - len(lines) * step // 2
        for i, line in enumerate(lines):
            p.text(box.centerx, top + i * step, p.fit(line, box.w - 16, font), font, item.colour, centre=True)
    p.rect(LINE, box, 1)


def item_row(p: Painter, item: Item, y: int, on: bool) -> int:
    """One item as a row: picture, a stripe and its name in its colour, version, maker, chips, count on the
    right. The chosen one is edged in amber and grows to say what it does and its link. Returns its height."""
    h = ROW_OPEN if on else ROW_SHUT
    if on:
        p.rect(AMBER, (LEFT - 6, y, RIGHT - LEFT + 12, h - 8), 2)
    thumb(p, item, pygame.Rect(LEFT + 4, y + 6, THUMB_W, THUMB_H))
    sx = LEFT + THUMB_W + 18
    p.rect(item.colour, (sx, y + 6, 4, THUMB_H))
    x = sx + 18
    right = RIGHT - (max(p.width(item.count, p.body), p.width(item.trend, p.small),
                         p.width(item.count_word, p.small)) + 24 if item.count else 0)
    w = p.text(x, y + 8, p.fit(item.name, right - x - 120, p.big), p.big,
               dim(item.colour, .7) if item.faded else item.colour)
    p.text(x + w + 14, y + 16, p.fit(item.version, 140, p.small), p.small, DIM)
    star = "* " if item.starred else ""
    if item.by or star:
        p.text(x, y + 44, p.fit(star + "by " + (item.by or "?"), right - x, p.small), p.small,
               AMBER if star else DIM)
    draw_chips(p, x, y + 68, right, item.chips)
    if item.count:
        p.text(RIGHT - 4, y + 10, item.count, p.body, INK, right=True)
        p.text(RIGHT - 4, y + 38, item.count_word, p.small, DIM, right=True)
        if item.trend:
            p.text(RIGHT - 4, y + 62, item.trend, p.small, GREEN, right=True)
    if on:
        for i, line in enumerate(p.lines_cut(item.what, RIGHT - x - 10, p.small, 2)):
            p.text(x, y + 106 + i * 24, line, p.small, INK)
        if item.link:
            p.text(x, y + 156, p.fit(item.link, RIGHT - x - 10, p.small), p.small, DIM)
    return h


def item_rows(p: Painter, items: list[Item], sel: int, top: int = TOP, bottom: int = BOTTOM, first: int = 0,
              total: int | None = None) -> int:
    """Items as rows, the chosen one open, the list kept near the cursor. Returns how many fit (for paging).

    A long list need not be made whole each frame: pass only a window of it, with first (the window's place in the
    whole list) and total (the whole list's size). sel is then a place in the whole list, and the window should
    reach `fits` rows either side of it. The "more above / below" note counts the whole list."""
    fits = max(1, (bottom - 30 - top - ROW_OPEN) // ROW_SHUT + 1)
    n = first + len(items) if total is None else max(total, first + len(items))
    if not items or n <= 0:
        return fits
    sel = max(0, min(sel, n - 1))
    start = min(max(0, sel - (1 if fits > 1 else 0)), max(0, n - fits))
    start = max(start, sel - fits + 1, first)  # the chosen item is always one of the rows drawn
    y, last = top, start
    for i in range(start, min(n, start + fits, first + len(items))):
        on = i == sel
        if y + (ROW_OPEN if on else ROW_SHUT) > bottom - 26:
            break
        y += item_row(p, items[i - first], y, on)
        last = i + 1
    more_note(p, start, n - last, bottom - 14)
    return fits


def item_card(p: Painter, item: Item, box: pygame.Rect, on: bool) -> None:
    """One item as a card: picture, a colour bar, name, maker, chips, as much of what it does as fits, count and
    link at the foot. The chosen card has a 3 px amber edge, the others 2 px LINE."""
    p.rect(AMBER if on else LINE, box, 3 if on else 2)
    pic = pygame.Rect(box.x + 12, box.y + 12, box.w - 24, min(236, box.h // 2))
    thumb(p, item, pic)
    p.rect(item.colour, (pic.x, pic.bottom + 6, pic.w, 4))
    x, y, w_all = pic.x, pic.bottom + 22, pic.w
    w = p.text(x, y, p.fit(item.name, w_all - 100, p.big), p.big, item.colour)
    p.text(x + w + 12, y + 8, p.fit(item.version, 90, p.small), p.small, DIM)
    star = "* " if item.starred else ""
    if item.by or star:
        p.text(x, y + 36, p.fit(star + "by " + (item.by or "?"), w_all, p.small), p.small, AMBER if star else DIM)
    draw_chips(p, x, y + 62, x + w_all, item.chips)
    ty = y + 100
    for line in p.lines_cut(item.what, w_all, p.small, max(0, (box.bottom - 72 - ty) // 24)):
        p.text(x, ty, line, p.small, INK if on else DIM)
        ty += 24
    if item.count:
        w = p.text(x, box.bottom - 60, item.count + " " + item.count_word, p.small, INK)
        if item.trend:
            p.text(x + w + 16, box.bottom - 60, item.trend, p.small, GREEN)
    if item.link:
        p.text(x, box.bottom - 34, p.fit(item.link, w_all, p.small), p.small, DIM)


def item_cards(p: Painter, items: list[Item], sel: int, cols: int = 2, rows: int = 1, top: int = TOP,
               bottom: int = BOTTOM, first: int = 0, total: int | None = None) -> None:
    """Cards side by side, a page at a time, in the list's order; "3 of 201" pages bottom right.

    As with item_rows, items may be only a window of a long list: first is its place in the whole list, total the
    whole list's size, sel a place in the whole list. The window should hold sel's page."""
    n = first + len(items) if total is None else max(total, first + len(items))
    if not items or n <= 0:
        return
    sel = max(0, min(sel, n - 1))
    per = cols * rows
    page = sel // per * per
    gap = 24
    cw = (RIGHT - LEFT - gap * (cols - 1)) // cols
    ch = (bottom - 30 - top) // rows
    for i in range(max(page, first), min(page + per, n, first + len(items))):
        k = i - page
        box = pygame.Rect(LEFT + (k % cols) * (cw + gap), top + (k // cols) * ch, cw, ch - 8)
        item_card(p, items[i - first], box, i == sel)
    pages = (n + per - 1) // per
    p.text(RIGHT, bottom - 14, "%d of %d" % (page // per + 1, pages), p.small, DIM, right=True)


# ------------------------------------------------------------------------------------ first screen ---
@dataclass
class Tile:
    """One thing on the first screen: its name, its line picture, colour, what it does, and a count."""
    label: str
    picture: str
    colour: tuple = INK
    about: str = ""  # what it does, under the grid
    value: str = ""  # a count (drawn big) or a short word
    counts: str = ""  # what the count counts, small under it
    data: object = None  # given to the picture (e.g. how full a card is)


STRIP = 572  # where the chosen tile's name and number go, under the grid


def home(p: Painter, tiles: list[Tile], sel: int, t: float = 0.0, cols: int = 3, strip: int = STRIP) -> None:
    """The first screen: the names in a list down the left, big, the chosen one boxed in its
    colour; the line pictures three by three to the right, no boxes or labels, the chosen one bright and moving,
    the rest dim and still. Under a rule: the chosen name big in its colour, what it does, its count big on the
    right. Draw the header first."""
    if not tiles:
        p.rule(strip)
        return
    sel = max(0, min(sel, len(tiles) - 1))
    rows = max(1, -(-len(tiles) // cols))
    step = (strip - 10 - TOP) // len(tiles)
    list_w = max(p.width(i.label, p.big) for i in tiles) + 36
    for n, tile in enumerate(tiles):
        on = n == sel
        y = TOP + n * step
        if on:
            p.rect(tile.colour, (LEFT - 2, y + 2, list_w, step - 4), 2)
        p.text(LEFT + 14, y + (step - 28) // 2, tile.label, p.big, tile.colour if on else DIM)
    gx = LEFT + list_w + 30
    tw = (RIGHT - gx) // cols
    th = (strip - 10 - TOP) // rows
    for n, tile in enumerate(tiles):
        x = gx + (n % cols) * tw
        y = TOP + (n // cols) * th
        pictogram(p, tile.picture, x + tw // 2, y + th // 2, min(th - 18, tw - 18), tile.colour, tile.data,
                  n == sel, t)
    p.rule(strip)
    tile = tiles[sel]
    value = tile.value
    room = RIGHT - LEFT - (big_number_width(p, value, 84) + 40 if value.isdigit() else 0)
    p.text(LEFT, strip + 22, p.fit(tile.label, room, p.big), p.big, tile.colour)
    for i, line in enumerate(p.wrap(tile.about, room, p.body)[:3]):
        p.text(LEFT, strip + 66 + i * 30, line, p.body, INK)
    if value.isdigit():
        big_number(p, RIGHT, strip + 24, value, 84, tile.colour, right=True)
        if tile.counts:
            p.text(RIGHT, strip + 116, tile.counts, p.small, DIM, right=True)
    elif value:
        p.text(RIGHT, strip + 26, p.fit(value, 360, p.body), p.body, DIM, right=True)


# -------------------------------------------------------------------------- hold, work, the map ---
def hold_bar(p: Painter, held: float, verb: str = "go ahead", y: int = BOTTOM - 120, seconds: float = 2.0) -> None:
    """Hold to confirm: "Hold A for 2 seconds to <verb>", and a bar that fills while A is held (held 0 to 1)."""
    p.text(LEFT, y, "Keep holding A..." if held else "Hold A for %g seconds to %s" % (seconds, verb), p.big,
           AMBER if held else INK)
    p.rect(LINE, (LEFT, y + 56, RIGHT - LEFT, 26), 2)
    if held:
        p.rect(AMBER, (LEFT, y + 56, int((RIGHT - LEFT) * min(1.0, held)), 26))


def progress(p: Painter, x: int, y: int, width: int, done: int, total: int, note: str = "") -> int:
    """A bar filling in amber, the percentage (and a note) under it in DIM. Returns the height it took."""
    if not total:
        return 0
    p.rect(LINE, (x, y, width, 26), 2)
    p.rect(AMBER, (x, y, width * min(done, total) // total, 26))
    text = "%d%%" % (100 * min(done, total) // total)
    p.text(x, y + 40, text + ("    " + note if note else ""), p.body, DIM)
    return 100


# a cell's look by state: (colour, line width), 0 = filled. The flash map's: nothing yet, read, wrote, already the
# same, differs, retrying. One accent: amber is written.
CELL_MARKS = [(LINE, 2), (DIM, 0), (AMBER, 0), (LINE, 0), (DIM, 2), (AMBER, 2)]
CELL_LEGEND = ((1, "read"), (2, "wrote"), (3, "same"), (5, "retry"))


def cell_map(p: Painter, states, x0: int | None = None, y0: int = TOP + 8, cols: int = 16, size: int = 22,
             gap: int = 4, marks=CELL_MARKS, legend=CELL_LEGEND) -> None:
    """A map of cells (the FM-1 flash: 16 x 16 sectors), each marked by its state, with a legend under it."""
    if x0 is None:
        x0 = RIGHT - cols * (size + gap) + gap
    for n, state in enumerate(states):
        x, y = x0 + (n % cols) * (size + gap), y0 + (n // cols) * (size + gap)
        colour, width = marks[min(state, len(marks) - 1)]
        p.rect(colour, (x, y, size, size), width)
    rows = -(-len(states) // cols)
    x, y = x0, y0 + rows * (size + gap) + 14
    for state, word in legend:
        colour, width = marks[state]
        p.rect(colour, (x, y, 14, 14), width)
        x += 24 + p.text(x + 24, y, word, p.small, DIM) + 22


def work(p: Painter, status: str, done: int = 0, total: int = 0, warning: str = "", note: str = "",
         width: int = RIGHT - LEFT) -> int:
    """A work screen's left side: what it is doing (big), a bar, and a warning in amber. No buttons until it is
    done. Returns where it stopped (y)."""
    y = TOP + 8
    for line in p.wrap(status, width, p.big)[:4]:
        p.text(LEFT, y, line, p.big, INK)
        y += 40
    y = max(y + 16, TOP + 140)
    y += progress(p, LEFT, y, width, done, total, note)
    for line in p.wrap(warning, width, p.big) if warning else []:
        p.text(LEFT, y, line, p.big, AMBER)
        y += 40
    return y
