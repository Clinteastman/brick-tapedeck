"""The Brick's buttons (and a PC keyboard, for testing) as button names, pressed and let go.

feed(event, now) and repeats(now) give (name, "down" | "up") pairs; presses() keeps only the downs, for apps that
only want names (the tape deck's way).

- Buttons: a b x y l1 r1 l2 r2 select start logo, and up down left right from the hat or the stick (past 0.6).
- Held buttons repeat (first after 0.4 s, then every 0.11 s). Which ones repeat is the app's choice; by default
  the d-pad, L2 and R2.
- Start and Select act when let go, so pressing both together (which quits) never also does what either does
  alone. Start + Select gives ("quit", "down").
- Logo: KNULLI uses logo + another button for its own things, so only a short tap (under 0.6 s, nothing else
  pressed meanwhile) is the app's: it comes as down then up when let go. Buttons pressed while logo is held go
  to KNULLI only; the app does not see them.
- A direction held on two of hat, stick and keys is let go only when the last one lets go.
- reset() forgets everything held (after a wake from sleep); settle() stops repeats (when the screen changes
  under a held button).

"""

from __future__ import annotations

import pygame

# "TRIMUI Brick Pro Controller", numbered as in KNULLI's own es_input.cfg. The plain "TRIMUI Brick Controller"
# numbers each one lower.
PRO = {5: "b", 6: "a", 7: "x", 8: "y", 9: "l1", 10: "r1", 11: "l2", 12: "r2", 13: "select", 14: "start",
       15: "logo"}
PLAIN = {n - 1: name for n, name in PRO.items()}

KEYS = {
    pygame.K_UP: "up", pygame.K_DOWN: "down", pygame.K_LEFT: "left", pygame.K_RIGHT: "right",
    pygame.K_RETURN: "a", pygame.K_BACKSPACE: "b", pygame.K_x: "x", pygame.K_y: "y",
    pygame.K_q: "l1", pygame.K_e: "r1", pygame.K_MINUS: "l2", pygame.K_EQUALS: "r2",
    pygame.K_TAB: "select", pygame.K_SPACE: "start", pygame.K_l: "logo", pygame.K_ESCAPE: "quit",
}
BUTTONS = ("a", "b", "x", "y", "l1", "r1", "l2", "r2", "select", "start", "logo", "up", "down", "left", "right")
DPAD = ("up", "down", "left", "right")
REPEATS = DPAD + ("l2", "r2")
CHORD = ("start", "select")
FIRST, NEXT = 0.4, 0.11
STICK = 0.6
TAP = 0.6


def button_map(name: str) -> dict:
    return PLAIN if name == "TRIMUI Brick Controller" else PRO


def presses(pairs) -> list[str]:
    """Only the names pressed down."""
    return [name for name, what in pairs if what == "down"]


class Inputs:
    def __init__(self, repeats=REPEATS):
        self.repeating = tuple(repeats)
        self.held: dict[str, float] = {}  # name -> when it next repeats
        self.joys = []
        self.map = PRO
        self.hat: set = set()
        self.stick: set = set()
        self.keys: set = set()  # d-pad directions held on a PC keyboard
        self.chorded = False  # Start and Select were down together: neither acts alone when let go
        self.tap: float | None = None  # when logo went down, if nothing else has been pressed since
        self.swallowed: set = set()  # buttons pressed while logo was held: KNULLI's, not the app's

    def open(self) -> None:
        if not pygame.joystick.get_init():
            pygame.joystick.init()
        self.joys = [pygame.joystick.Joystick(i) for i in range(pygame.joystick.get_count())]
        if self.joys:
            self.map = button_map(self.joys[0].get_name())

    def feed(self, event, now: float) -> list[tuple[str, str]]:
        t = event.type
        if t == pygame.QUIT:
            return [("quit", "down")]
        if t == pygame.JOYDEVICEADDED:
            self.open()
        elif t == pygame.JOYDEVICEREMOVED:
            self.reset()  # nothing stays held (and repeating) when the pad goes away
        elif t == pygame.JOYBUTTONDOWN:
            return self._down(self.map.get(event.button), now)
        elif t == pygame.JOYBUTTONUP:
            return self._up(self.map.get(event.button), now)
        elif t == pygame.KEYDOWN:
            name = KEYS.get(event.key)
            if name in DPAD:
                self.keys.add(name)
                if name in self.held:
                    return []
            return self._down(name, now)
        elif t == pygame.KEYUP:
            name = KEYS.get(event.key)
            if name in DPAD:
                self.keys.discard(name)
                if name in self.hat or name in self.stick:
                    return []
            return self._up(name, now)
        elif t == pygame.JOYHATMOTION:
            x, y = event.value
            old, self.hat = self.hat, _names(x, -y)
            return self._change(old, self.hat, now)
        elif t == pygame.JOYAXISMOTION and event.axis in (0, 1):
            pair = ("left", "right") if event.axis == 0 else ("up", "down")
            old = self.stick
            new = {n for n in old if n not in pair}
            if abs(event.value) > STICK:
                new.add(pair[1] if event.value > 0 else pair[0])
            self.stick = new
            return self._change(old, new, now)
        return []

    def repeats(self, now: float) -> list[tuple[str, str]]:
        out = []
        for name, due in list(self.held.items()):
            if name in self.repeating and now >= due:
                self.held[name] = now + NEXT
                out.append((name, "down"))
        return out

    @property
    def holding(self) -> bool:
        return bool(self.held)

    def settle(self) -> None:
        """No repeats carried onto a new screen."""
        for name in self.held:
            if name in self.repeating:
                self.held[name] = float("inf")

    def reset(self) -> None:
        """Forget everything held (after a wake from sleep)."""
        self.held.clear()
        self.hat, self.stick, self.keys, self.chorded, self.tap = set(), set(), set(), False, None
        self.swallowed = set()

    def _change(self, old: set, new: set, now: float) -> list:
        """The hat or the stick moved. A direction still held by the other one (or a key) is neither let go nor
        pressed again."""
        others = (self.hat | self.stick | self.keys) - new
        out = []
        for name in sorted(old - new):
            if name not in others:
                out += self._up(name, now)
        for name in sorted(new - old):
            if name not in self.held:
                out += self._down(name, now)
        return out

    def _down(self, name, now: float) -> list:
        self.tap = now if name == "logo" and not self.held else None
        if not name:
            return []
        if name == "quit":
            return [("quit", "down")]
        if "logo" in self.held and name != "logo":
            self.swallowed.add(name)  # logo + another button is KNULLI's
            return []
        self.held[name] = now + FIRST
        if name == "logo":
            return []
        if name in CHORD:
            if all(n in self.held for n in CHORD):
                self.chorded = True
                return [("quit", "down")]
            return []
        return [(name, "down")]

    def _up(self, name, now: float) -> list:
        if name in self.swallowed:
            self.swallowed.discard(name)
            return []
        if not name or self.held.pop(name, None) is None:
            return []
        if name == "logo":
            tapped, self.tap = self.tap is not None and now - self.tap < TAP, None
            return [("logo", "down"), ("logo", "up")] if tapped else []
        if name in CHORD:
            if self.chorded:
                if not any(n in self.held for n in CHORD):
                    self.chorded = False
                return []
            return [(name, "down"), (name, "up")]
        return [(name, "up")]


def _names(x: int, y: int) -> set:
    out = set()
    if x:
        out.add("right" if x > 0 else "left")
    if y:
        out.add("down" if y > 0 else "up")
    return out
