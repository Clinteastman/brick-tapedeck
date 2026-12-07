"""The on-screen keyboard (used on the Brick for search).

Rows 1-0, q-p, a-l ', z-m - . _, then Space, Delete, Clear and a done key. The d-pad moves (left and right go key
by key, so the wide keys are one step), A types, B deletes (or cancels when empty), X deletes, Y types a space,
Start is done. It can show live results under the keys.

KeyboardState holds the text and cursor and answers buttons; draw_keyboard() draws it. The app decides what done
and cancel do.
"""

from __future__ import annotations

from . import parts
from .painter import Painter
from .style import AMBER, DIM, INK, LEFT, LINE, RIGHT, TOP, W

KEY_ROWS = ("1234567890", "qwertyuiop", "asdfghjkl'", "zxcvbnm-._")
MAX_TEXT = 40
DONE, CANCEL = "done", "cancel"


class KeyboardState:
    def __init__(self, text: str = "", done_key: str = "Search", max_text: int = MAX_TEXT):
        self.text = text
        self.done_key = done_key
        self.max_text = max_text
        self.row, self.col = 1, 0
        # the bottom row: (key, columns it takes)
        self.special = (("Space", 4), ("Delete", 2), ("Clear", 2), (done_key, 2))

    def keys(self) -> list[list[tuple[str, int, int]]]:
        """Each row's keys as (key, first column, columns it takes)."""
        out = [[(ch, i, 1) for i, ch in enumerate(row)] for row in KEY_ROWS]
        col, last = 0, []
        for key, span in self.special:
            last.append((key, col, span))
            col += span
        return out + [last]

    def chosen(self) -> str:
        for key, col, span in self.keys()[self.row]:
            if col <= self.col < col + span:
                return key
        return ""

    def type(self, key: str) -> None:
        if key == "Space":
            key = " "
        if key == "Delete":
            self.text = self.text[:-1]
        elif key == "Clear":
            self.text = ""
        elif len(key) == 1 and len(self.text) < self.max_text:
            self.text += key

    def press(self, button: str) -> str | None:
        """Answers a button. Returns DONE when the text is finished, CANCEL when B is pressed with no text, else
        None."""
        rows = self.keys()
        if button in ("up", "down"):
            self.row = (self.row + (1 if button == "down" else -1)) % len(rows)
            last = rows[self.row][-1]
            self.col = min(self.col, last[1] + last[2] - 1)
        elif button in ("left", "right"):
            row = rows[self.row]
            at = next(i for i, (_k, col, span) in enumerate(row) if col <= self.col < col + span)
            at = (at + (1 if button == "right" else -1)) % len(row)
            self.col = row[at][1]
        elif button == "a":
            key = self.chosen()
            if key == self.done_key:
                return DONE
            self.type(key)
        elif button == "y":
            self.type("Space")
        elif button == "x":
            self.type("Delete")
        elif button == "start":
            return DONE
        elif button == "b":
            if not self.text:
                return CANCEL
            self.text = self.text[:-1]
        return None

    def hints(self) -> list:
        return [("a", "Type"), ("y", "Space"), ("b", "Delete" if self.text else "Cancel"),
                ("start", self.done_key)]


KEY_W, KEY_H, KEY_GAP = 88, 64, 8


def draw_keyboard(p: Painter, kb: KeyboardState, preview: list[str] | None = None) -> None:
    """"> text_", the keys as thin boxes (the chosen one amber), and up to three lines of results under them.
    Draw the header first."""
    p.text(LEFT, TOP + 10, ">", p.big, AMBER)
    text = kb.text
    room = RIGHT - LEFT - 40
    shown = text
    if p.width(text + "_", p.big) >= room:
        keep = 28  # the end of the text; fewer when the letters are wider (a dot grid)
        while keep > 1 and p.width("..." + text[-keep:] + "_", p.big) >= room:
            keep -= 1
        shown = "..." + text[-keep:]
    p.text(LEFT + 40, TOP + 10, shown + "_", p.big, INK)
    p.rule(TOP + 56)
    x0 = (W - (10 * KEY_W + 9 * KEY_GAP)) // 2
    y0 = TOP + 76
    for r, row in enumerate(kb.keys()):
        for key, col, span in row:
            x = x0 + col * (KEY_W + KEY_GAP)
            y = y0 + r * (KEY_H + KEY_GAP)
            w = span * KEY_W + (span - 1) * KEY_GAP
            chosen = r == kb.row and col <= kb.col < col + span
            if chosen:
                p.chosen((x, y, w, KEY_H), AMBER, 2, rest=LINE)
            else:
                p.rect(LINE, (x, y, w, KEY_H), 2)
            font = p.big if len(key) == 1 else p.body
            p.text(x + w // 2, y + (KEY_H - font.get_height()) // 2, key, font, AMBER if chosen else INK,
                   centre=True)
    if preview:
        y = y0 + 5 * (KEY_H + KEY_GAP) + 14
        for i, line in enumerate(preview[:3]):
            p.text(LEFT, y + i * parts.line_step(p, p.small, 26), p.fit(line, RIGHT - LEFT, p.small), p.small, DIM if i else INK)
