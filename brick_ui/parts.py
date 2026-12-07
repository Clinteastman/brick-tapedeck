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
from .style import (AMBER, BG, BIG_ROW, BOTTOM, CHIP_GAP, CHIP_H, CHIP_PAD, DIM, FOOT_RULE, GREEN, H, INK, LABEL_W,
                    LEFT, LINE, MENU_ROW, MENU_W, RIGHT, ROW, SETTING_STEP_MIN, TOP, W, dim, setting_step)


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
        p.text(x, clear_of_foot(p, y, p.small), ", ".join(words), p.small, DIM)


def line_step(p: Painter, font, step: int) -> int:
    """step px between lines of text, or on a dot grid at least the letters' height and a dot (dot-matrix
    letters are taller, so lines a plain step apart would touch)."""
    n = p.look.snap
    return step if n <= 1 else max(step, p.letters(font).get_height() + n)


def clear_of_foot(p: Painter, y: int, font) -> int:
    """y, moved up if need be so text there ends a dot clear of the hints' rule (dot-matrix letters are taller)."""
    n = p.look.snap
    if n <= 1:
        return y
    return min(y, FOOT_RULE - 2 * n - p.letters(font).get_height())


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
        if on:  # the mark first: in dot-matrix it is a bar that would cover what was drawn before it
            p.chosen((LEFT - 10, y + 4, right_edge - LEFT + 20, (BIG_ROW if row.sub else ROW) - 4), AMBER, 0)
            p.text(LEFT, y + 12, ">", p.body, AMBER)
        if row.right:
            room -= p.text(right_edge, y + 15, row.right, p.small, AMBER if on else row.right_colour,
                           right=True) + 20
        p.text(LEFT + 34, y + 12, p.fit(row.label, room), p.body, AMBER if on else row.colour)
        if on and row.sub:
            p.text(LEFT + 34, y + 44, p.fit(row.sub, right_edge - LEFT - 34, p.small), p.small, DIM)
        y += BIG_ROW if on and row.sub else ROW
    more_note(p, first, len(rows) - last, bottom + 20)
    return fits


OFF_WORDS = ("Off", "Open", "Never", "off", "")


def settings(p: Painter, rows, cursor: int, top: int = TOP, bottom: int = BOTTOM) -> None:
    """Settings rows (tape deck): name in size 4 (amber when chosen, ">" before it), the value right-aligned in
    size 4 (amber when on, DIM for Off/Never/Open), one line of help in size 2 DIM under it. rows: (name, value,
    what it does). bottom: where the rows must end, if the app draws something under them: the rows close up to
    fit (no closer than SETTING_STEP_MIN), and on a dot grid, rows that do not all fit with their help show only
    the chosen row's."""
    step = max(SETTING_STEP_MIN, min(setting_step(len(rows)), (bottom - top) // max(1, len(rows))))  # closer to fit
    n = p.look.snap
    helps = True  # every row shows its help line
    if n > 1:  # on a dot grid: from the letters' real heights, a dot between name and help and round the chosen bar
        big, small = p.letters(p.big).get_height(), p.letters(p.small).get_height()
        full = -(-(big + small + 3 * n) // n) * n
        if len(rows) * full <= bottom - top:  # the usual spacing if it fits above bottom, else the least
            step = max(step, full) if len(rows) * max(step, full) <= bottom - top else full
        else:  # no room for every help line (bigger dots): only the chosen row shows its help
            step, helps = big + 2 * n, False
    for i, (name, value, what) in enumerate(rows):
        on = i == cursor
        y = top + i * step
        if not helps and i > cursor:
            y += small + n
        help_y = y + big + n if n > 1 else y + (38 if step < 78 else 43)
        if on:
            if n > 1:  # the bar holds the help line too, a dot round both
                p.chosen((LEFT - 10, y - n, RIGHT - LEFT + 20, big + small + 3 * n), AMBER, 0)
            else:
                p.chosen((LEFT - 10, y - 8, RIGHT - LEFT + 20, p.letters(p.big).get_height() + 16), AMBER, 0)
            p.text(LEFT, y, ">", p.big, AMBER)
        p.text(LEFT + 44, y, name, p.big, AMBER if on else INK)
        p.text(RIGHT, y, value, p.big, DIM if value in OFF_WORDS else AMBER, right=True)
        if helps or on:
            p.text(LEFT + 44, help_y, p.fit(what, RIGHT - LEFT - 44, p.small), p.small, DIM)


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
            p.chosen((box.x + 20, y - 8, box.w - 40, p.letters(p.big).get_height() + 16), AMBER, 0)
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
        dot = p.look.snap
        if dot > 1:  # on a dot grid the letters are taller than a chip: a bar a dot round them, or the word alone
            if chip.filled:
                p.rect(chip.colour, (x, y, w, p.letters(p.small).get_height() + 2 * dot))
                p.text(x + CHIP_PAD, y + dot, chip.word, p.small, BG, shown=p.look.marked(p.c(BG), True))  # off
            else:  # no room for an edge a dot clear of the letters
                p.text(x + CHIP_PAD, y + dot, chip.word, p.small, chip.colour)
        elif chip.filled:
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


def row_heights(p: Painter) -> tuple[int, int]:
    """(shut, open) heights of an item row as this look draws it. On a dot grid the letters are taller: name, maker,
    chips and the open row's lines each a dot apart, so the rows are taller than ROW_SHUT and ROW_OPEN."""
    n = p.look.snap
    if n <= 1:
        return ROW_SHUT, ROW_OPEN
    lay = _row_layout(p, 0)
    return lay["shut"], lay["open"]


def _row_layout(p: Painter, y: int) -> dict:
    """Where an item row's parts go on a dot grid, from the letters' real heights (whole dots, a dot apart)."""
    n = p.look.snap
    snap = lambda v: round(v / n) * n  # noqa: E731
    big, small = p.letters(p.big).get_height(), p.letters(p.small).get_height()
    name = snap(y + 8)
    by = name + big + n
    chips = by + small + n
    shut = max(ROW_SHUT, chips + small + 2 * n + 2 * n - y)  # a chip is its letters and a dot round them
    what = chips + small + 2 * n + n
    step = line_step(p, p.small, 24)
    open_ = max(ROW_OPEN, what + 2 * step + small + 2 * n - y)  # two lines of what it does, then its link
    return {"name": name, "by": by, "chips": chips, "what": what, "step": step, "shut": shut, "open": open_}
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
    grid = p.look.snap > 1
    lay = _row_layout(p, y) if grid else None
    h = (lay["open"] if on else lay["shut"]) if grid else ROW_OPEN if on else ROW_SHUT
    if on:
        p.chosen((LEFT - 6, y, RIGHT - LEFT + 12, h if grid else h - 8), AMBER, 2, bar=False)  # a dot clear of the link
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
        p.text(x, lay["by"] if grid else y + 44, p.fit(star + "by " + (item.by or "?"), right - x, p.small), p.small,
               AMBER if star else DIM)
    draw_chips(p, x, lay["chips"] if grid else y + 68, right, item.chips)
    if item.count:
        cy, wy, ty = y + 10, y + 38, y + 62
        if grid:  # each a dot under the one above (the dot letters are taller)
            n = p.look.snap
            cy = round(cy / n) * n
            wy = cy + p.letters(p.body).get_height() + n
            ty = wy + p.letters(p.small).get_height() + n
        p.text(RIGHT - 4, cy, item.count, p.body, INK, right=True)
        p.text(RIGHT - 4, wy, item.count_word, p.small, DIM, right=True)
        if item.trend:
            p.text(RIGHT - 4, ty, item.trend, p.small, GREEN, right=True)
    if on:
        top, step = (lay["what"], lay["step"]) if grid else (y + 106, 24)
        for i, line in enumerate(p.lines_cut(item.what, RIGHT - x - 10, p.small, 2)):
            p.text(x, top + i * step, line, p.small, INK)
        if item.link:
            p.text(x, top + 2 * (step if grid else 25), p.fit(item.link, RIGHT - x - 10, p.small), p.small, DIM)
    return h


def item_rows(p: Painter, items: list[Item], sel: int, top: int = TOP, bottom: int = BOTTOM, first: int = 0,
              total: int | None = None) -> int:
    """Items as rows, the chosen one open, the list kept near the cursor. Returns how many fit (for paging).

    A long list need not be made whole each frame: pass only a window of it, with first (the window's place in the
    whole list) and total (the whole list's size). sel is then a place in the whole list, and the window should
    reach `fits` rows either side of it. The "more above / below" note counts the whole list."""
    shut, open_ = row_heights(p)
    fits = max(1, (bottom - 30 - top - open_) // shut + 1)
    n = first + len(items) if total is None else max(total, first + len(items))
    if not items or n <= 0:
        return fits
    sel = max(0, min(sel, n - 1))
    start = min(max(0, sel - (1 if fits > 1 else 0)), max(0, n - fits))
    start = max(start, sel - fits + 1, first)  # the chosen item is always one of the rows drawn
    y, last = top, start
    for i in range(start, min(n, start + fits, first + len(items))):
        on = i == sel
        if y + (open_ if on else shut) > bottom - 26:
            break
        y += item_row(p, items[i - first], y, on)
        last = i + 1
    more_note(p, start, n - last, bottom - 14)
    return fits


def item_card(p: Painter, item: Item, box: pygame.Rect, on: bool) -> None:
    """One item as a card: picture, a colour bar, name, maker, chips, as much of what it does as fits, count and
    link at the foot. The chosen card has a 3 px amber edge, the others 2 px LINE."""
    if on:
        p.chosen(box, AMBER, 3, rest=LINE, bar=False)
    else:
        p.rect(LINE, box, 2)
    pic = pygame.Rect(box.x + 12, box.y + 12, box.w - 24, min(236, box.h // 2))
    thumb(p, item, pic)
    p.rect(item.colour, (pic.x, pic.bottom + 6, pic.w, 4))
    x, y, w_all = pic.x, pic.bottom + 22, pic.w
    w = p.text(x, y, p.fit(item.name, w_all - 100, p.big), p.big, item.colour)
    p.text(x + w + 12, y + 8, p.fit(item.version, 90, p.small), p.small, DIM)
    n = p.look.snap
    by_y, chips_y, ty = y + 36, y + 62, y + 100
    if n > 1:  # a dot between lines: dot-matrix letters are taller than these plain steps
        small = p.letters(p.small).get_height()
        by_y = y + p.letters(p.big).get_height() + n
        chips_y = by_y + small + n
        ty = chips_y + small + 3 * n  # a chip is a dot taller than its word above and below, then a dot gap
    star = "* " if item.starred else ""
    if item.by or star:
        p.text(x, by_y, p.fit(star + "by " + (item.by or "?"), w_all, p.small), p.small, AMBER if star else DIM)
    draw_chips(p, x, chips_y, x + w_all, item.chips)
    step = line_step(p, p.small, 24)
    for line in p.lines_cut(item.what, w_all, p.small, max(0, (box.bottom - 72 - ty) // step)):
        p.text(x, ty, line, p.small, INK if on else DIM)
        ty += step
    link_y, count_y = box.bottom - 34, box.bottom - 60
    if n > 1:  # a dot clear of the card's edge, and a dot between count and link (dot-matrix letters are taller)
        link_y = min(link_y, box.bottom - 2 * n - p.letters(p.small).get_height())
        count_y = min(count_y, link_y - p.letters(p.small).get_height() - n)
    if item.count:
        w = p.text(x, count_y, p.fit(item.count + " " + item.count_word, w_all, p.small), p.small, INK)
        if item.trend and w + 16 + p.width(item.trend, p.small) <= w_all:
            p.text(x + w + 16, count_y, item.trend, p.small, GREEN)
    if item.link:
        p.text(x, link_y, p.fit(item.link, w_all, p.small), p.small, DIM)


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
    p.text(RIGHT, clear_of_foot(p, bottom - 14, p.small), "%d of %d" % (page // per + 1, pages), p.small, DIM,
           right=True)


# ------------------------------------------------------------------------------------ picture grid ---
@dataclass
class Pic:
    """One tile of a picture grid: its name and a picture (a PIL image or pygame surface) or, with none, a line
    picture by name (pictures.PICTURES)."""
    label: str
    image: object = None
    picture: str = ""
    colour: tuple = AMBER  # the chosen tile's edge and name
    data: object = None  # given to the line picture


def picture_grid(p: Painter, pics: list[Pic], sel: int, cols: int = 6, rows: int = 3, top: int = TOP,
                 bottom: int = BOTTOM, t: float = 0.0) -> None:
    """Pictures in a grid, a page at a time, each with its name small under it: pick one (Tape Deck's tapes).
    The chosen tile is edged in its colour, its name bright; the rest are edged in LINE, names dim. A name too
    wide for its tile goes on two lines, broken at spaces; then every tile keeps room for two, so the pictures stay
    one size. "..." only for a word too wide for the tile. "1 of 2" pages bottom right when there is more than one
    page. Move sel with grid_move()."""
    n = len(pics)
    if not n:
        return
    sel = max(0, min(sel, n - 1))
    per = max(1, cols * rows)
    page = sel // per * per
    gap = 16
    cw = (RIGHT - LEFT - gap * (cols - 1)) // cols
    ch = (bottom - 30 - top) // rows
    font = p.letters(p.small)
    pad = max(8, 2 * p.look.snap)  # on a dot grid, two dots clear of the edge
    room = cw - 2 * pad
    names = [_name_lines(p, pic.label, room, font) for pic in pics]
    step = line_step(p, font, font.get_height() + 2)
    two = any(len(lines) > 1 for lines in names)  # one name on two lines: room for two in every tile
    for i in range(page, min(page + per, n)):
        k, pic = i - page, pics[i]
        on = i == sel
        box = pygame.Rect(LEFT + (k % cols) * (cw + gap), top + (k // cols) * ch, cw, ch - gap)
        if on:
            p.chosen(box, pic.colour, 3, rest=LINE, bar=False)
        else:
            p.rect(LINE, box, 2)
        name_y = box.bottom - pad - font.get_height() - (step if two else 0)
        art = pygame.Rect(box.x + pad, box.y + pad, box.w - 2 * pad, name_y - pad - box.y - pad)
        if min(art.w, art.h) <= 8:  # a tile too small for a picture (many rows): only its name
            pass
        elif pic.image is not None:
            p.picture(pic.image, art)
        elif pic.picture:
            pictogram(p, pic.picture, art.centerx, art.centery, min(art.w, art.h) - 8, pic.colour, pic.data, on, t)
        lines = names[i]
        y = name_y + (step if two and len(lines) == 1 else 0)  # one line sits on the bottom one
        for line in lines:
            p.text(box.centerx, y, line, font, pic.colour if on else DIM, centre=True)
            y += step
    pages = (n + per - 1) // per
    if pages > 1:
        p.text(RIGHT, clear_of_foot(p, bottom - 14, p.small), "%d of %d" % (page // per + 1, pages), p.small, DIM,
               right=True)


def _name_lines(p: Painter, label: str, width: int, font) -> list[str]:
    """A tile's name in one or two lines no wider than width, broken at spaces only; what is left past the
    second line goes on it, and a line still too wide (one long word) ends in "..."."""
    lines: list[str] = []
    for word in label.split():
        trial = (lines[-1] + " " + word) if lines else word
        if lines and (p.width(trial, font) <= width or len(lines) == 2):
            lines[-1] = trial
        else:
            lines.append(word)
    return [p.fit(line, width, font) for line in lines] or [""]


def grid_move(sel: int, n: int, cols: int, button: str) -> int:
    """Where sel goes in a grid of n tiles, cols across, for "left", "right", "up" or "down" (other buttons leave
    it). Left and right step one tile, on to the row before or after at the ends of a row; up and down a row, and
    no further than the first or last tile. Pages follow sel (picture_grid draws sel's page)."""
    if n <= 0:
        return 0
    sel = max(0, min(sel, n - 1))
    step = {"left": -1, "right": 1, "up": -max(1, cols), "down": max(1, cols)}.get(button, 0)
    if step in (-1, 1):
        return max(0, min(n - 1, sel + step))
    to = sel + step
    if to < 0 or to >= n:  # no row there: down to the last tile if it is on a row below, else stay
        return n - 1 if step > 0 and (n - 1) // max(1, cols) > sel // max(1, cols) else sel
    return to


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
    th, dot = p.letters(p.big).get_height(), p.look.snap
    for n, tile in enumerate(tiles):
        on = n == sel
        y = TOP + n * step
        ty = y + (step - th) // 2
        if on:  # an edge round the row, or on a dot grid a bar a dot round the letters
            p.chosen((LEFT - 2, y + 2, list_w, step - 4) if dot <= 1 else
                     (LEFT + 14 - 2 * dot, ty - dot, list_w - 12 + 2 * dot, th + 2 * dot), tile.colour, 2)
        p.text(LEFT + 14, ty, tile.label, p.big, tile.colour if on else DIM)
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
    n = p.look.snap
    if n > 1:  # on a dot grid: cells and gaps of whole dots, so every cell comes out the same
        size, gap = max(n, round(size / n) * n), max(n, round(gap / n) * n)
    if x0 is None:
        x0 = RIGHT - cols * (size + gap) + gap
    for i, state in enumerate(states):
        x, y = x0 + (i % cols) * (size + gap), y0 + (i // cols) * (size + gap)
        colour, width = marks[min(state, len(marks) - 1)]
        p.rect(colour, (x, y, size, size), width)
    rows = -(-len(states) // cols)
    x, y = x0, y0 + rows * (size + gap) + 14
    for state, word in legend:
        colour, width = marks[state]
        if x > x0 and x + 24 + p.width(word, p.small) > RIGHT:  # no room left on this line (wider dot letters)
            x, y = x0, y + line_step(p, p.small, 24)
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
