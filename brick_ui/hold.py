"""Hold to confirm: A held for 2 seconds does it; letting go empties the bar."""

from __future__ import annotations

from .style import HOLD_S


class Hold:
    def __init__(self, seconds: float = HOLD_S, button: str = "a"):
        self.seconds, self.button = seconds, button
        self.since: float | None = None

    def press(self, button: str, now: float) -> bool:
        """True when the button is this hold's (it starts filling)."""
        if button != self.button:
            return False
        if self.since is None:
            self.since = now
        return True

    def release(self, button: str) -> None:
        if button == self.button:
            self.since = None

    def held(self, now: float) -> float:
        """How full the bar is, 0 to 1."""
        return 0.0 if self.since is None else min(1.0, (now - self.since) / self.seconds)

    def done(self, now: float) -> bool:
        """True once, when it has been held long enough (then it starts again from empty)."""
        if self.since is not None and now - self.since >= self.seconds:
            self.since = None
            return True
        return False
