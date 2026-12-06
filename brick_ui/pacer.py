"""Draw only when something changed, at the lowest smooth rate, and sleep in between: easy on the battery.

    pacer = Pacer(look)
    while running:
        for event in pacer.events(moving=playing):     # waits here: briefly when moving, longer when still
            ... handle it; if it changes the screen: pacer.wake()
        if pacer.due(moving=playing):                  # True on a change, or every frame while moving
            ... draw the screen ...
            p.finish()
            pygame.display.flip()

- Nothing moving and nothing changed: no frame is drawn at all, and events() blocks in pygame.event.wait() for up
  to 1/idle s (default FPS_REST), so the CPU sleeps. Held-button repeats and clocks still get a turn that often.
- Moving (a playing tape, a moving picture): frames at fps (default FPS_MOVING; pass FPS_REELS for reels), never
  faster, whatever the display could do.
- wake() also tells the look (look.changed()), so a look that keeps work between frames (the VFD's glow) redoes
  it on the very next frame instead of up to two frames late.
"""

from __future__ import annotations

import time

import pygame

from .style import FPS_MOVING, FPS_REST


class Pacer:
    def __init__(self, look=None, fps: float = FPS_MOVING, idle: float = FPS_REST, clock=time.monotonic):
        self.look = look
        self.fps = fps
        self.idle = idle
        self.clock = clock
        self.dirty = True  # the first frame is always drawn
        self.next = 0.0  # when the next moving frame is due
        self.drawn = 0

    def wake(self) -> None:
        """The screen changed: draw it on the next due()."""
        self.dirty = True
        if self.look is not None:
            self.look.changed()

    def set_look(self, look) -> None:
        self.look = look
        self.wake()

    def due(self, moving: bool = False) -> bool:
        """True if a frame should be drawn now (and counts it as drawn)."""
        now = self.clock()
        if self.dirty or (moving and now >= self.next):
            self.dirty = False
            step = 1 / self.fps
            self.next = self.next + step if moving and self.next + step > now else now + step  # no burst to catch up
            self.drawn += 1
            return True
        return False

    def timeout(self, moving: bool = False) -> float:
        """How long events() may wait, in seconds."""
        if self.dirty:
            return 0.0
        if moving:
            return max(0.0, self.next - self.clock())
        return 1 / self.idle

    def events(self, moving: bool = False) -> list:
        """The events waiting, waiting first for up to timeout() if there are none (sleeping, not spinning)."""
        got = pygame.event.get()
        if got:
            return got
        ms = int(self.timeout(moving) * 1000)
        if ms <= 0:
            return []
        first = pygame.event.wait(ms)
        return [first] + pygame.event.get() if first.type != pygame.NOEVENT else []
