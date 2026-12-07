"""Display looks, a user setting: plain, VFD and dot-matrix, each with COLOUR presets and a DIMMER.

    look = looks.make("vfd", dimmer=4)
    p = Painter(screen, look)      # every colour the screen draws goes through the look
    ... draw the screen ...
    p.finish()                     # the look over the frame (calls look.finish), pictures on top
    pygame.display.flip()

Looks: plain, vfd and dotmatrix (designed on the Brick, Dec 2026). Each has COLOUR presets (Look.PRESETS, the
first is the agreed one) and a DIMMER. To add a look: a Look subclass in its own module with a name, presets,
map_colour() and finish(), added to LOOKS. App screens do not change: they draw through the Painter.
"""

from __future__ import annotations

from .base import DIMMER_STEPS, DIMMER_TOP, READABLE, Look, Preset, contrast, next_dimmer
from .dotmatrix import DotMatrix
from .vfd import Vfd

LOOKS: dict[str, type[Look] | None] = {
    "plain": Look,
    "vfd": Vfd,
    "dotmatrix": DotMatrix,
}
READY = tuple(name for name, cls in LOOKS.items() if cls is not None)


class NotReady(ValueError):
    """A look that has a slot but is not built yet."""


def make(name: str = "plain", dimmer: int = DIMMER_TOP, colour: str | None = None, mesh: str | None = None) -> Look:
    """A look by name, at a DIMMER step and COLOUR preset (the agreed one if colour is None or unknown), and for a
    look with a mesh (VFD) the MESH by name (the agreed one if None or unknown; other looks ignore it). An unknown
    name is a ValueError; a slot not built yet is NotReady."""
    if name not in LOOKS:
        raise ValueError("no look called %r (looks: %s)" % (name, ", ".join(LOOKS)))
    cls = LOOKS[name]
    if cls is None:
        raise NotReady("the %r look is not built yet" % name)
    return cls(dimmer, colour, mesh) if cls.MESHES else cls(dimmer, colour)


def next_look(name: str) -> str:
    """The next ready look after this one, round to the first."""
    names = list(READY)
    return names[(names.index(name) + 1) % len(names)] if name in names else names[0]


def combinations():
    """Every (look, colour, dimmer) there is, for galleries and checks."""
    for name in READY:
        for colour in LOOKS[name].colours():
            for step in DIMMER_STEPS:
                yield name, colour, step


__all__ = ["DIMMER_STEPS", "DIMMER_TOP", "DotMatrix", "LOOKS", "Look", "NotReady", "Preset", "READABLE", "READY",
           "Vfd", "combinations", "contrast", "make", "next_dimmer", "next_look"]
