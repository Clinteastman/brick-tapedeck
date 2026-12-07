"""The inside of a see-through shell: what is seen through its plastic, bent by it.

tools/make_shells.py bakes, on the PC, each see-through shell's back (the deck where the tape sits, dimmed and
coloured by the plastic, the walls, posts, rollers and pad), its veil (the same, whose hubs show a deck that moves) and
its glass maps. Here the packs and the tape are drawn on the back, and brick_ui.glass bends the lot through the
shell, a few ms a frame, or all at once in the background before the tape goes in. When a pack grows, only its part
is drawn and bent again.

A see-through tape has two looks, both bent: at rest, the deck behind it as it is; and as it moves (its travel look),
its plastic over a soft, dark deck, so nothing sharp of the deck seems to go with it. Bending a look takes about a
second on a Brick, so each is kept on the card (Kept) once made, and loads in a moment after that.
"""

import json
import math
import os
import struct
import zlib
from pathlib import Path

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
REST, TRAVEL = "rest", "travel"  # the two looks
SOFT, DIM = 24, (104, 104, 112)  # the deck behind a moving tape: made this much smaller to blur it, and this dark
KEEP_MB = 40  # the most the kept looks take on the card (each is about 1 MB; two for each see-through shell)
BAKE = 1  # what goes into a kept look: made one more when that changes, so the looks kept on the card are made again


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


def make_glass(folder, spec):
    """A see-through shell's glass, from its maps: the slow part of bending (about 0.7 s on a Brick)."""
    settings = dict(spec["glass"])
    maps = {m: pygame.image.load(str(folder / "glass" / f"{spec['name']}-{m}.png")) for m in MAPS}
    for key in ("reflect", "ghost_offset", "haze_colour"):
        if settings.get(key) is not None:
            settings[key] = tuple(settings[key])
    return glass.Glass(shift=maps["shift"], thickness=maps["thickness"], fresnel_map=maps["fresnel"],
                       frost=maps["frost"], sheen=maps["sheen"], **settings)


def soft_deck(deck, at, size):
    """The deck where the tape sits, blurred and dark: what a moving tape is bent over."""
    w, h = size
    crop = pygame.Surface(size)
    crop.fill((0, 0, 0))
    if deck is not None:
        crop.blit(deck, (0, 0), pygame.Rect(at, size))
    small = pygame.transform.smoothscale(crop, (max(1, w // SOFT), max(1, h // SOFT)))
    middle = pygame.transform.smoothscale(small, (max(1, w // 4), max(1, h // 4)))  # twice, so it is not blocky
    out = pygame.transform.smoothscale(middle, size)
    out.fill(DIM, special_flags=pygame.BLEND_RGB_MULT)
    return out


class Inside:
    """One look of a see-through shell's inside. view is what shows through it (the bent back and packs); work()
    bends a little more of it and returns the places that changed."""

    def __init__(self, folder, spec, reels, bent=True, backdrop=None, glass=None, pictures=None):
        """bent False: no glass, quick to make (the slow part is the glass), and the view is the back unbent, until
        a glass comes (attach). backdrop: the travel look, the plastic over this (the soft deck) in place of the deck.
        glass: one already made for this shell (the two looks share it). pictures: (back, veil), loaded already."""
        load = lambda name: pygame.image.load(str(folder / "glass" / name))  # noqa: E731
        self.glass = glass if glass is not None or not bent else make_glass(folder, spec)
        back, veil = pictures or (ready(load(spec["back"]), alpha=False), ready(load(spec["veil"])))
        self.veil = veil  # the back, over a deck that moves
        if backdrop is not None:  # the plastic over the soft deck: what the veil is for
            back = backdrop.copy()
            back.blit(veil, (0, 0))
            back = ready(back, alpha=False)
        self.back = back
        self.reels = reels
        self._hubs = {id(pic): self._cut(pic) for pic in (self.back, self.veil)}
        self.behind = self.back.copy()
        self._shades = {}
        self.sizes = None
        self.bake = None
        self.still = None  # a bent view kept from before, shown until the glass comes
        self._still_sizes = None
        self.cut = None  # the travel look's solid(), made once
        self._fresh = []  # unbent: the places drawn again since work() last said

    @property
    def view(self):
        if self.bake is not None:
            return self.bake.surface
        return self.still if self.still is not None else self.behind

    @property
    def settled(self):
        """Bent: a kept view, or the first bend is done. Until then the view is the back unbent."""
        return self.still is not None or (self.bake is not None and self.bake.done > 0)

    def restore(self, picture, sizes, roll):
        """Show this bent view, kept from before with the packs at these sizes. Bending goes on once a glass comes."""
        self.still, self._still_sizes = picture, sizes
        self.packs(sizes, roll)
        if self.glass is not None:
            self.attach(self.glass)

    def attach(self, glass):
        """The glass has come: bend from now on. A kept view goes on as it is, and only the packs that have moved
        since it was made are bent again."""
        self.glass = glass
        if self.sizes is None or self.bake is not None:
            return
        self.bake = glass.bake(self.behind)
        if self.still is not None:
            self.bake.queue.clear()  # the kept view is this bake, done
            self.bake.surface.fill(0)  # its colours as they are: a travel look's alpha is its cut, not to blend by
            self.bake.surface.blit(self.still, (0, 0), special_flags=pygame.BLEND_RGB_ADD)
            self.bake.done = 1
            for i in (0, 1):
                if self.sizes[i] != self._still_sizes[i]:
                    self.bake.dirty(self._place(i, max(self.sizes[i], self._still_sizes[i])))
            self.still = None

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
        if self.bake is None and self.still is not None:
            return  # the kept view shows until the glass comes, which bends what has moved since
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

    def solid(self):
        """White where the look is solid, clear in the hub holes and past the shell's edge (the veil's own clear
        parts), soft at their edges: the travel look cut to the tape's shape."""
        out = self.veil.copy()
        out.fill((255, 255, 255, 0), special_flags=pygame.BLEND_RGBA_MAX)
        for _ in range(4):  # alpha x16: the clear plastic's 16-64 is solid, and the holes' edges stay soft
            out.blit(out.copy(), (0, 0), special_flags=pygame.BLEND_RGBA_ADD)
        return out


class Still:
    """A look kept on the card (or just made), shown as it is: what a see-through tape wears as it moves and lands,
    with the packs as a tape starts, until its glass is made once it is home. The travel look has alpha: clear in its
    holes and past its edge."""

    glass = bake = None
    settled = True

    def __init__(self, picture, sizes):
        self.view, self.sizes = picture, sizes

    def packs(self, sizes, roll):
        pass  # bent on once its glass is made

    def work(self, ms):
        return []


def cut_out(inside):
    """A travel look as a picture with alpha, cut to the tape's shape."""
    if inside.cut is None:
        inside.cut = inside.solid()
    out = pygame.Surface(inside.view.get_size(), pygame.SRCALPHA)
    out.blit(inside.view, (0, 0))
    out.blit(inside.cut, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
    return out


class Kept:
    """Bent looks kept on the card, so that after the first time a see-through tape's looks load in a moment instead
    of being bent again. Each is kept under its shell, its look and a mark made of all that goes into it: the pack
    sizes, the shell's settings, its pictures, the deck and the glass code. None for the folder keeps nothing."""

    MAGIC = b"TDL2"

    def __init__(self, folder):
        self.folder = Path(folder) if folder else None
        self._marks = {}

    def _mark(self, art, spec, kind, sizes, size):
        key = (spec["name"], kind)
        if key not in self._marks:
            n = zlib.crc32(json.dumps([BAKE, kind, spec], sort_keys=True).encode())
            files = [art / "glass" / spec["back"], art / "glass" / spec["veil"], art / f"pack-{spec['tape']}.png",
                     Path(glass.__file__), *(art / "glass" / f"{spec['name']}-{m}.png" for m in MAPS)]
            if kind == TRAVEL:
                files.append(art.parent / "deck" / "deck.jpg")
            for f in files:
                n = zlib.crc32(f.read_bytes(), n)
            self._marks[key] = n
        return zlib.crc32(repr((tuple(sizes), tuple(size))).encode(), self._marks[key])

    def _path(self, spec, kind, mark):
        return self.folder / f"{spec['name']}-{kind}-{mark:08x}.look"

    def load(self, art, spec, kind, sizes, size):
        """The kept look, or None."""
        if self.folder is None:
            return None
        try:
            path = self._path(spec, kind, self._mark(art, spec, kind, sizes, size))
            data = path.read_bytes()
            w, h, alpha = struct.unpack(">HHB", data[4:9])
            if data[:4] != self.MAGIC or (w, h) != tuple(size):
                return None
            form = "RGBA" if alpha else "RGB"
            picture = ready(pygame.image.frombytes(zlib.decompress(data[9:]), (w, h), form), alpha=bool(alpha))
            try:
                os.utime(path)  # used: kept over ones that are not
            except OSError:
                pass
            return picture
        except (OSError, ValueError, zlib.error, struct.error, pygame.error):
            return None

    def save(self, art, spec, kind, sizes, picture):
        """Keep this look, in place of any kept before for this shell and look."""
        if self.folder is None:
            return
        try:
            size = picture.get_size()
            path = self._path(spec, kind, self._mark(art, spec, kind, sizes, size))
            self.folder.mkdir(parents=True, exist_ok=True)
            for old in self.folder.glob(f"{spec['name']}-{kind}-*.look"):
                if old != path:
                    old.unlink(missing_ok=True)
            tmp = path.with_suffix(".tmp")
            alpha = bool(picture.get_flags() & pygame.SRCALPHA)
            pixels = pygame.image.tobytes(picture, "RGBA" if alpha else "RGB")
            tmp.write_bytes(self.MAGIC + struct.pack(">HHB", *size, alpha) + zlib.compress(pixels, 1))
            os.replace(tmp, path)
            self._trim(path)
        except (OSError, pygame.error):
            pass  # made again next time

    def _trim(self, keep):
        """No more than KEEP_MB: the looks used longest ago go first (and anything half written)."""
        files = sorted(self.folder.glob("*.look"), key=lambda f: f.stat().st_mtime)
        total = sum(f.stat().st_size for f in files)
        for f in files:
            if total <= KEEP_MB * 1024 * 1024:
                break
            if f != keep:
                total -= f.stat().st_size
                f.unlink(missing_ok=True)
        for f in self.folder.glob("*.tmp"):
            if f != keep.with_suffix(".tmp"):
                f.unlink(missing_ok=True)
