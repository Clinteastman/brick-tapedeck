"""Makes the battery last, and keeps music on the Brick from being cut off.

KNULLI mutes and then sleeps when no button is pressed for a while. While the Brick
itself is playing, a .pause file (KNULLI's own way) holds that off, and the screen is
turned off instead. The moment it stops playing, KNULLI is back in charge.
"""

import subprocess
import time
from pathlib import Path

SAVER = "/var/run/battery-saver"
SCREEN = "/usr/bin/knulli-brightness"
NAME = "tapedeck.pause"
FAST, REELS, NORMAL, DARK = 30, 24, 15, 6  # times a second to look for something to do
RECENT = 2.0
AGAIN_ON, AGAIN_OFF = 2.0, 60.0  # seconds before asking once more when the screen did not answer


class Power:
    def __init__(self, saver=SAVER, screen=SCREEN, run=subprocess.run, clock=time.monotonic):
        self._pause = Path(saver) / NAME
        self._screen, self._run = Path(screen), run
        self.dark = False
        self._clock = clock
        self._owed = False  # the screen was asked to come back and did not
        self._due = self._off_due = 0.0
        self.release()  # in case a hard stop left it behind

    def hold(self):
        try:
            if not self._pause.exists() and self._pause.parent.is_dir():
                self._pause.write_text("Tape Deck is playing music\n")
        except OSError:
            pass

    def release(self):
        try:
            self._pause.unlink(missing_ok=True)
        except OSError:
            pass

    def _set(self, what):
        if not self._screen.exists():
            return False
        try:
            return self._run([str(self._screen), what], timeout=3, capture_output=True).returncode == 0
        except (OSError, subprocess.SubprocessError):
            return False

    def update(self, playing_here, idle, limit):
        """`idle` is seconds since the last press. A `limit` of 0 leaves the screen on."""
        if playing_here:
            self.hold()
        else:
            self.release()
        if self.dark and (not playing_here or not limit):
            self.wake()
        elif self._owed and not self.dark:
            if self._clock() >= self._due:
                self._light()
        elif playing_here and limit and idle >= limit and not self.dark and self._clock() >= self._off_due:
            self.dark = self._set("dispoff")
            if not self.dark:
                # it may have gone off all the same, so make sure that it is on
                self._owed = True
                self._due, self._off_due = self._clock() + AGAIN_ON, self._clock() + AGAIN_OFF

    def wake(self):
        if self.dark:
            self.dark = False
            self._light()

    def _light(self):
        self._owed = not self._set("dispon")
        self._due = self._clock() + AGAIN_ON if self._owed else 0.0

    def close(self):
        if self.dark or self._owed:
            self.dark = False
            self._light()
        self.release()
