"""Small pictures of the tapes for the tape picker (SHELL), drawn by the app's own Cassette.

The shells' pictures are baked on the PC by tools/make_thumbs.py into art/shells/thumbs, so the Brick only loads
them. The Original tape is drawn here when the picker first needs it: its shell is SideB's pictures (see NOTICE),
which the app scales and layers as it draws but does not keep a copy of.
"""

import pygame

from .eject import AT
from .pixels import smoothscale

SIZE = (176, 104)  # a tape's picture in the picker
PROGRESS = 0.4  # how far through the tape is, for the packs


def picture(cassette, deck, shell, fonts, fit, size=SIZE):
    """One tape as it sits in the deck, with its own real label and nothing written on it, scaled down to size.
    deck: the deck's picture (what the holes show), or None for black."""
    cassette.use(shell, "real")
    cassette.behind(deck, AT)
    cassette.set_label(fonts, "", "", (200, 200, 200), None, fit, "thumb")
    cassette.finish(PROGRESS)  # a see-through shell's look at rest, all of it bent
    frame = pygame.Surface(deck.get_size() if deck is not None else (AT[0] + cassette.size[0], AT[1] + cassette.size[1]))
    if deck is not None:
        frame.blit(deck, (0, 0))
    cassette.draw(frame, AT, PROGRESS)
    tape = frame.subsurface(pygame.Rect(AT, cassette.size)).copy()
    return smoothscale(tape, size)
