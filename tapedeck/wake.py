"""Notices when the Brick has been asleep."""

import time

SHORTEST = 2.0


def asleep_so_far():
    """Seconds this machine has spent asleep since it started. Always 0 where it can't tell."""
    try:
        return time.clock_gettime(time.CLOCK_BOOTTIME) - time.clock_gettime(time.CLOCK_MONOTONIC)
    except (AttributeError, OSError):
        return 0.0


class Wake:
    def __init__(self, asleep=asleep_so_far):
        self._asleep = asleep
        self._last = asleep()

    def check(self):
        """Seconds slept since the last check, or 0."""
        now = self._asleep()
        slept, self._last = now - self._last, now
        return slept if slept >= SHORTEST else 0.0
