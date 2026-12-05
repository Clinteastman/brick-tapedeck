"""Turns controller and keyboard events into button names, with repeat when held."""

import pygame

# Button numbers for "TRIMUI Brick Pro Controller", from KNULLI's own es_input.cfg.
PRO = {5: "b", 6: "a", 7: "x", 8: "y", 9: "l1", 10: "r1", 11: "l2", 12: "r2", 13: "select", 14: "start", 15: "logo"}
PLAIN = {n - 1: name for n, name in PRO.items()}

KEYS = {
    pygame.K_UP: "up",
    pygame.K_DOWN: "down",
    pygame.K_LEFT: "left",
    pygame.K_RIGHT: "right",
    pygame.K_RETURN: "a",
    pygame.K_BACKSPACE: "b",
    pygame.K_x: "x",
    pygame.K_y: "y",
    pygame.K_q: "l1",
    pygame.K_e: "r1",
    pygame.K_MINUS: "l2",
    pygame.K_EQUALS: "r2",
    pygame.K_TAB: "select",
    pygame.K_SPACE: "start",
    pygame.K_l: "logo",
    pygame.K_ESCAPE: "quit",
}
REPEATS = {"up", "down", "left", "right", "l2", "r2"}
CHORD = ("start", "select")
FIRST, NEXT = 0.4, 0.11
STICK = 0.6
TAP = 0.6  # KNULLI has its own uses for the logo button when it is held with another


def button_map(name):
    return PLAIN if name == "TRIMUI Brick Controller" else PRO


class Inputs:
    def __init__(self):
        self._held = {}
        self._joy = []
        self._map = PRO
        self._hat = set()
        self._stick = set()
        self._tap = None  # when the logo button went down, if nothing else has since

    def open(self):
        pygame.joystick.init()
        self._joy = [pygame.joystick.Joystick(i) for i in range(pygame.joystick.get_count())]
        if self._joy:
            self._map = button_map(self._joy[0].get_name())

    def feed(self, event, now):
        """Return the button names this event presses."""
        t = event.type
        if t == pygame.QUIT:
            return ["quit"]
        if t == pygame.JOYDEVICEADDED:
            self.open()
        elif t == pygame.JOYBUTTONDOWN:
            return self._down(self._map.get(event.button), now)
        elif t == pygame.JOYBUTTONUP:
            return self._up(self._map.get(event.button), now)
        elif t == pygame.KEYDOWN:
            return self._down(KEYS.get(event.key), now)
        elif t == pygame.KEYUP:
            return self._up(KEYS.get(event.key), now)
        elif t == pygame.JOYHATMOTION:
            x, y = event.value
            old, self._hat = self._hat, _names(x, -y)
            return self._change(old, self._hat, now)
        elif t == pygame.JOYAXISMOTION and event.axis in (0, 1):
            names = ("left", "right") if event.axis == 0 else ("up", "down")
            old = self._stick
            new = {n for n in old if n not in names}
            if abs(event.value) > STICK:
                new.add(names[1] if event.value > 0 else names[0])
            self._stick = new
            return self._change(old, new, now)
        return []

    def repeats(self, now):
        out = []
        for name, due in list(self._held.items()):
            if name in REPEATS and now >= due:
                self._held[name] = now + NEXT
                out.append(name)
        return out

    def _change(self, old, new, now):
        for name in old - new:
            self._held.pop(name, None)
        out = []
        for name in sorted(new - old):
            out += self._down(name, now)
        return out

    def _down(self, name, now):
        self._tap = now if name == "logo" and not self._held else None
        if not name:
            return []
        self._held[name] = now + FIRST
        if name == "logo":
            return []
        if name in CHORD:
            # these act when let go, so START+SELECT never also mutes or refreshes
            return ["quit"] if all(n in self._held for n in CHORD) else []
        return [name]

    def _up(self, name, now):
        held = self._held.pop(name, None) is not None
        if name == "logo":
            tapped, self._tap = self._tap is not None and now - self._tap < TAP, None
            return [name] if held and tapped else []
        return [name] if held and name in CHORD else []

    @property
    def holding(self):
        return bool(self._held)

    def settle(self):
        """Stop repeats, for when the screen changes under a held button."""
        self._held = {n: due for n, due in self._held.items() if n in CHORD}

    def reset(self):
        """Nothing is held, for after a sleep whose button-ups were not seen."""
        self._held, self._hat, self._stick, self._tap = {}, set(), set(), None


def _names(x, y):
    out = set()
    if x:
        out.add("right" if x > 0 else "left")
    if y:
        out.add("down" if y > 0 else "up")
    return out
