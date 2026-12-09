"""smoothscale that is safe with pictures 1 pixel wide or high.

pygame.transform.smoothscale can read past the end of a picture that is 1 pixel high (on the Brick a 1 x 1 cover
crashed Tape Deck). Such a picture is first stretched to at least 2 x 2 with plain scale (each pixel copied, so
nothing changes), then smoothscaled. Call this, never pygame.transform.smoothscale: a test fails on any direct call.
"""

from __future__ import annotations

import pygame


def smoothscale(surface: pygame.Surface, size, dest: pygame.Surface | None = None) -> pygame.Surface:
    """pygame.transform.smoothscale(surface, size[, dest]), with a picture under 2 px either way stretched first."""
    w, h = surface.get_size()
    if 0 < min(w, h) < 2:
        surface = pygame.transform.scale(surface, (max(2, w), max(2, h)))
    if dest is None:
        return pygame.transform.smoothscale(surface, size)
    return pygame.transform.smoothscale(surface, size, dest)
