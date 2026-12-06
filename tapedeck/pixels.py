"""Pictures put in the screen's own pixel layout, so drawing them is a plain copy.

pygame's convert() and convert_alpha() need a display mode. brick-ui's GPU path has none (the frame is a surface
of its own, sent to the GPU), so there the pictures take the frame's layout instead. With neither (tests, the
bench), they stay as loaded.
"""

import pygame

FRAME = None  # the surface the app draws on, when there is no display mode (brick-ui's GPU path)


def ready(surf, alpha=True):
    """surf in the screen's layout. alpha=False makes it solid, as convert() does."""
    if pygame.display.get_surface():
        return surf.convert_alpha() if alpha else surf.convert()
    if FRAME is None:
        return surf
    out = surf.convert(FRAME)
    if not alpha and out.get_flags() & pygame.SRCALPHA:
        out.fill((0, 0, 0, 255), special_flags=pygame.BLEND_RGBA_MAX)
    return out
