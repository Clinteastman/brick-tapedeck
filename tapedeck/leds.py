"""Lights the Brick's LEDs in the artwork's colour, turning round the sticks like reels.

It asks KNULLI's own LED program, which only knows named colours, so the nearest one is
used. Nothing is saved: when Tape Deck stops, that program reads its own settings again.

KNULLI draws its charging light over everything. It is hidden while Tape Deck has the
LEDs, and put back after. That program only looks again when the battery's state changes,
so it is told "Full" for a moment, then the truth.
"""

import colorsys
import queue
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

BASE = "http://127.0.0.1:1235"
SUPPLIES = "/sys/class/power_supply"
CHARGING = "Charging"
WAIT = 1.0
AGAIN = 5.0  # seconds before trying again after no answer
TURNING, STILL = "wave", "static"
DARK = "Off"
# too dark or too washed out to be worth an LED
SKIP = {"Off", "Black", "Deep Green", "Amethyst", "Silver", "Ice White", "White", "Warm White", "Sky Blue", "Mint"}
WHITES = ("White", "Warm White")
COLOURFUL = 0.004  # less colour than this over the whole picture and it is really black and white


def known_colours():
    """KNULLI's named colours as {name: (r, g, b)} from 0 to 1, or {} on anything else."""
    try:
        from silkyrgb.colors import COLORS
    except Exception:  # noqa: BLE001 - not KNULLI, or a different version
        return {}
    good = {}
    for name, rgb in COLORS.items():
        if isinstance(name, str) and isinstance(rgb, (list, tuple)) and len(rgb) == 3:
            good[name] = tuple(float(c) for c in rgb)
    return good


def battery(folder=SUPPLIES):
    """The battery as (percent, state), or None when there isn't one to be read."""
    for one in sorted(Path(folder).glob("*")):
        try:
            if (one / "type").read_text().strip() == "Battery":
                return int((one / "capacity").read_text()), (one / "status").read_text().strip()
        except (OSError, ValueError):
            pass
    return None


def wants_charging_light(run=subprocess.run):
    """Whether KNULLI is set to show one all the time, which is also what it does when nothing is set."""
    try:
        done = run(["knulli-settings-get", "led.battery.charging"], capture_output=True, text=True, timeout=2)
    except (OSError, subprocess.SubprocessError):
        return False
    return done.stdout.strip() in ("", "continuous")


def main_colour(pixels):
    """The strongest colour among (r, g, b) pixels from 0 to 255: what the eye would name."""
    bins = [[0.0, 0.0, 0.0, 0.0] for _ in range(24)]
    for r, g, b in pixels:
        h, s, v = colorsys.rgb_to_hsv(r / 255, g / 255, b / 255)
        weight = s * s * v
        b_ = bins[int(h * 24) % 24]
        for i, c in enumerate((r, g, b)):
            b_[i] += c * weight
        b_[3] += weight
    # neighbours count too, so a colour across a boundary is not split in half
    best = max(range(24), key=lambda i: bins[i][3] + 0.5 * (bins[i - 1][3] + bins[(i + 1) % 24][3]))
    total = bins[best][3]
    if total < COLOURFUL * max(1, len(pixels)):
        return None  # a grey picture
    return tuple(c / total for c in bins[best][:3])


def nearest(rgb, colours):
    """The name of the closest colour, or white for none. Hue matters most, as LEDs are always bright."""
    names = {n: c for n, c in colours.items() if n not in SKIP}
    if not names:
        return None
    if rgb is None:
        return next((n for n in WHITES if n in colours), next(iter(names)))
    h, s, _ = colorsys.rgb_to_hsv(*(c / 255 for c in rgb))

    def far(name):
        h2, s2, v2 = colorsys.rgb_to_hsv(*names[name])
        turn = abs(h - h2)
        return 4 * min(turn, 1 - turn) * max(s, 0.3) + abs(max(s, 0.75) - s2) * 0.6 + (1 - v2) * 0.2

    return min(names, key=far)


class Leds:
    def __init__(self, colours=known_colours, base=BASE, opener=urllib.request.urlopen, power=battery, wanted=wants_charging_light):
        self._base, self._open = base, opener
        self._battery, self._wanted = power, wanted
        self._hidden = False
        self._given_back = True
        self._colours = colours()
        self._jobs = queue.Queue()
        self._now = None
        self._worker = None
        self._silent = False  # no answer has been noted
        self._again = None  # when to send the last job once more, if it failed

    @property
    def possible(self):
        return bool(self._colours)

    def show(self, rgb, turning):
        """Light them in the nearest colour to `rgb`, turning or still."""
        if not self.possible:
            return
        want = (nearest(rgb, self._colours), TURNING if turning else STILL)
        if want[0] and (want != self._now or self._failed()):
            self._now = want
            self._send(want)

    def restore(self):
        """Back to the user's own LED settings."""
        if self._now is not None or self._failed():
            self._now = None
            self._send(None)

    def _failed(self):
        return self._again is not None and time.monotonic() >= self._again

    def _send(self, job):
        self._again = None
        if not self._worker:
            self._worker = threading.Thread(target=self._work, daemon=True)
            self._worker.start()
        self._jobs.put(job)

    def _work(self):
        while True:
            job = self._jobs.get()
            while not self._jobs.empty():
                self._jobs.task_done()
                job = self._jobs.get()  # only the latest matters
            try:
                self._do(job)
                self._silent = False
            except Exception as err:  # noqa: BLE001 - lights must never stop the music
                if not self._silent:
                    print("leds:", err, file=sys.stderr)
                self._silent = True
                self._again = time.monotonic() + AGAIN
            finally:
                self._jobs.task_done()

    def _do(self, job):
        if job is None:
            self.give_back()
            return
        self._given_back = False
        if not self._hidden:
            self._ask("/set-config", b"battery.charging off")
            level = self._battery()
            if level and level[1] == CHARGING:
                self._ask("/update-battery-state", f"{level[0]} Full".encode())
            self._hidden = True
        name, mode = job
        for key, value in (("color.primary", name), ("color.secondary", DARK if mode == TURNING else name), ("mode", mode)):
            self._ask("/set-config", f"{key} {value}".encode())

    def give_back(self):
        """The user's own lights, with the charging light if it is charging."""
        level = self._battery()
        charging = bool(level) and level[1] == CHARGING
        if charging:
            self._ask("/update-battery-state", f"{level[0]} Full".encode())  # while that light is still off
        self._ask("/reload-config")
        self._hidden = False
        if charging and self._wanted():
            self._ask("/update-battery-state", f"{level[0]} {CHARGING}".encode())
        self._given_back = True

    def _ask(self, path, body=None):
        with self._open(urllib.request.Request(self._base + path, data=body), timeout=WAIT) as reply:
            reply.read(4096)

    def close(self):
        """For quitting: wait a moment for the lights to go back. True if they did."""
        if self._now is not None or not self._given_back:
            self._now = None
            self._send(None)
        done = threading.Thread(target=self._jobs.join, daemon=True)
        done.start()
        done.join(2)
        return self._given_back
