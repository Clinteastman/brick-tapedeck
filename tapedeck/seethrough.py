"""The inside of a see-through shell: what is seen through its plastic, bent by it.

tools/make_shells.py bakes, on the PC, each see-through shell's back (the deck where the tape sits, dimmed and
coloured by the plastic, the walls, posts, rollers and pad), its veil (the same, whose hubs show a deck that moves) and
its glass maps. Here the packs and the tape are drawn on the back, and brick_ui.glass bends the lot through the
shell, a few ms a frame, or all at once in the background before the tape goes in. When a pack grows, only its part
is drawn and bent again.
"""

import math

import pygame

from brick_ui import glass

from .pixels import ready

ROLLERS = ((110, 548), (882, 548))  # the guide rollers, as on the back
ROLLER_R = 12
RUN_Y = ROLLERS[0][1] + ROLLER_R  # the tape runs along the bottom, between the rollers
BROWN, GLINT = (70, 52, 40), (120, 96, 76)
SHADE = 14  # how far a pack's soft shade reaches past it, and its offset below right
MAPS = ("shift", "thickness", "fresnel", "frost", "sheen")
HUB = 60  # a pack is wound on the hub: inside this the hole shows the back (the deck), as with the solid shells


def tangent(c1, r1, c2, r2, left):
    """Where the tape leaves a pack (c1, r1) for a roller (c2, r2), on the outer side."""
    dx, dy = c2[0] - c1[0], c2[1] - c1[1]
    d = math.hypot(dx, dy)
    a = math.acos(max(-1.0, min(1.0, (r1 - r2) / d)))
    base = math.atan2(dy, dx)
    best = None
    for s in (1, -1):
        phi = base + s * a
        p1 = (c1[0] + r1 * math.cos(phi), c1[1] + r1 * math.sin(phi))
        p2 = (c2[0] + r2 * math.cos(phi), c2[1] + r2 * math.sin(phi))
        if best is None or (p1[0] < best[0][0]) == left:
            best = (p1, p2)
    return best


class Inside:
    """One see-through shell's inside. view is what shows through it at rest (the bent back and packs); work()
    bends a little more of it and returns the places that changed."""

    def __init__(self, folder, spec, reels, bent=True):
        """bent False: no glass, quick to make (the slow part is the glass), and the view is the back unbent."""
        load = lambda name: pygame.image.load(str(folder / "glass" / name))  # noqa: E731
        self.glass = None
        if bent:
            settings = dict(spec["glass"])
            maps = {m: load(f"{spec['name']}-{m}.png") for m in MAPS}
            for key in ("reflect", "ghost_offset", "haze_colour"):
                if settings.get(key) is not None:
                    settings[key] = tuple(settings[key])
            self.glass = glass.Glass(shift=maps["shift"], thickness=maps["thickness"], fresnel_map=maps["fresnel"],
                                     frost=maps["frost"], sheen=maps["sheen"], **settings)
        self.back = ready(load(spec["back"]), alpha=False)
        self.veil = ready(load(spec["veil"]))  # the back, over a deck that moves
        self.reels = reels
        self._hubs = {id(pic): self._cut(pic) for pic in (self.back, self.veil)}
        self.behind = self.back.copy()
        self._shades = {}
        self.sizes = None
        self.bake = None
        self._fresh = []  # unbent: the places drawn again since work() last said

    @property
    def view(self):
        return self.bake.surface if self.bake is not None else self.behind

    @property
    def settled(self):
        """The first bend is done: until then the view is the back unbent."""
        return self.bake is not None and self.bake.done > 0

    def packs(self, sizes, roll):
        """Put the packs at these sizes (diameters, px) on the back, and bend again where they changed. roll(size)
        is the pack picture at that size."""
        if sizes == self.sizes or (self.bake is not None and self.bake.busy):
            return  # one change at a time, bent and shown before the next: a queue of them was merged into one bend of
            # nearly the whole tape, which on the Brick fell further and further behind, so the packs looked stuck
        old, self.sizes = self.sizes, sizes
        places = [self._place(i, sizes[i] if old is None else max(sizes[i], old[i])) for i in (0, 1)]
        for place in places if old is not None else [self.behind.get_rect()]:
            self.behind.blit(self.back, place, place)
        self.draw_packs(self.behind, sizes, roll)
        if self.glass is None:
            self._fresh += places if old is not None else [self.behind.get_rect()]
        elif self.bake is None:
            self.bake = self.glass.bake(self.behind)
        else:
            for i, place in enumerate(places):
                if sizes[i] != old[i]:
                    self.bake.dirty(place)

    def _place(self, i, size):
        """All a pack of this size touches on the back: its shade, and its tape to the roller."""
        (cx, cy), (rx, ry) = self.reels[i], ROLLERS[i]
        half = size // 2 + SHADE + 2
        box = pygame.Rect(cx - half, cy - half, 2 * half, 2 * half)
        return box.union(pygame.Rect(rx - ROLLER_R - 4, ry - ROLLER_R - 4, 2 * ROLLER_R + 8, 2 * ROLLER_R + 8))

    def _cut(self, picture):
        """What a picture has inside each hub, as round pieces to put back over the packs."""
        out = []
        for cx, cy in self.reels:
            piece = pygame.Surface((2 * HUB, 2 * HUB), pygame.SRCALPHA)
            piece.fill((0, 0, 0, 0))
            pygame.draw.circle(piece, (255, 255, 255, 255), (HUB, HUB), HUB)
            under = pygame.Surface((2 * HUB, 2 * HUB), pygame.SRCALPHA)
            under.fill((0, 0, 0, 0))
            under.blit(picture, (0, 0), (cx - HUB, cy - HUB, 2 * HUB, 2 * HUB))
            under.blit(piece, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
            out.append(under)
        return out

    def hubs(self, picture):
        """What the back or the veil has inside each hub, as round pieces."""
        return self._hubs[id(picture)]

    def draw_packs(self, surf, sizes, roll, under=None):
        """The packs with their soft shade, and the tape off them round the rollers and along the bottom. The hub's
        middle shows `under` (the back, or the veil for the slide) as it was, not the pack."""
        hubs = self._hubs[id(under if under is not None else self.back)]
        for (cx, cy), size, hub in zip(self.reels, sizes, hubs):
            shade = self._shade(size)
            surf.blit(shade, shade.get_rect(center=(cx + 5, cy + 7)))
            pack = roll(size)
            surf.blit(pack, pack.get_rect(center=(cx, cy)))
            if under is not None and under is not self.back:  # the veil's own alpha, not laid over the pack
                surf.fill((0, 0, 0, 0), hub.get_rect(center=(cx, cy)))
            surf.blit(hub, hub.get_rect(center=(cx, cy)))
        ends = [tangent(c, size / 2 - 0.5, ROLLERS[i], ROLLER_R + 1, left=(i == 0)) for i, (c, size) in
                enumerate(zip(self.reels, sizes))]
        for p1, p2 in ends:
            pygame.draw.line(surf, BROWN, p1, p2, 3)
            pygame.draw.aaline(surf, GLINT, p1, p2)
        a, b = (ROLLERS[0][0], RUN_Y), (ROLLERS[1][0], RUN_Y)
        pygame.draw.line(surf, BROWN, a, b, 3)
        pygame.draw.aaline(surf, GLINT, (a[0], RUN_Y - 1), (b[0], RUN_Y - 1))
        for x, y in ROLLERS:
            box = (x - ROLLER_R - 1, y - ROLLER_R - 1, 2 * ROLLER_R + 3, 2 * ROLLER_R + 3)
            pygame.draw.arc(surf, BROWN, box, math.pi, 2 * math.pi, 3)

    def _shade(self, size):
        """The soft shade a pack throws on the back: darkest under it, gone 6 px past its edge."""
        if size not in self._shades:
            if len(self._shades) > 6:
                self._shades.clear()
            r = size / 2
            n = int(math.ceil(r)) + SHADE
            out = pygame.Surface((2 * n, 2 * n), pygame.SRCALPHA)
            out.fill((0, 0, 0, 0))
            for step in range(13):  # rings from the outside in, each a little darker
                pygame.draw.circle(out, (0, 0, 0, round(110 * (step + 0.5) / 13)), (n, n), r + 6 - step)
            self._shades[size] = out
        return self._shades[size]

    def work(self, ms):
        """Bend for up to about ms. Returns the places (on the tape) whose view changed."""
        if self.bake is None:
            out, self._fresh = self._fresh, []
            return out
        if self.bake.busy:
            self.bake.work(ms)
        return self.bake.take_changes()
