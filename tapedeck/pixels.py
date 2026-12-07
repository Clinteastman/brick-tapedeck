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
    if pygame.display.get_init():
        out = surf.convert(FRAME)
    else:  # no screen at all (an install making the looks): the frame's layout all the same, its values copied
        out = pygame.Surface(surf.get_size(), FRAME.get_flags() & pygame.SRCALPHA, FRAME)
        out.fill(0)
        out.blit(surf, (0, 0), special_flags=pygame.BLEND_RGBA_ADD)
    if alpha and not out.get_flags() & pygame.SRCALPHA:
        # a picture with no alpha of its own (a JPEG) still gets room for some, and blends where it has it
        keep = pygame.Surface(out.get_size(), pygame.SRCALPHA, 32)
        keep.blit(out, (0, 0))
        out = keep.convert(FRAME)
    if not alpha and out.get_masks()[3]:  # the frame's layout has an alpha byte, even with blending off
        out.fill((0, 0, 0, 255), special_flags=pygame.BLEND_RGBA_MAX)
    return out


def smoothscale(picture, size, dest=None):
    """pygame's smoothscale, made safe: it can read past the end of a picture 1 pixel high and crash the app (an
    access violation, now and then), so a picture under 2 x 2 is made 2 pixels first, with plain scale. Every
    smoothscale in the app goes through here."""
    w, h = picture.get_size()
    if w < 2 or h < 2:
        picture = pygame.transform.scale(picture, (max(w, 2), max(h, 2)))
    if dest is None:
        return pygame.transform.smoothscale(picture, size)
    return pygame.transform.smoothscale(picture, size, dest)
