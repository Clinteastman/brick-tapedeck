"""The VFD look: an 80s hi-fi vacuum fluorescent display, tuned on the Brick in Dec 2026.

Colours are mapped while drawing, then finish() lays the mesh, glow and wires over the frame.

- Phosphor blue-green (110, 255, 225); warm colours (amber, red) go amber (255, 120, 50).
- Unlit segments grey (48, 52, 50) as seen: drawn darker, as mesh and glow lift them.
- Strong cool colours (the chosen item, a picture's colour) light fully and keep their colour; white, grey and
  warm parts at 0.76 at most.
- Hex mesh, pitch 3 px, holes 0.44 of the pitch; the wire between lets 30% through.
- A small white core in the hottest parts (level^3 * 0.22); glow of about 5 px at 0.7 plus 18 px at 0.55.
- Faint horizontal grid wires every 64 px, dimming the light by 38%.
- The DIMMER dims it all: segments, unlit segments, glass and wires (the glow follows the light).

Everything slow is made once (mesh, glass); per frame there are only blits, fills and small smoothscales. On the
Brick (6 Dec 2026, tools/bench.py --headless) the straight way took 48 ms a frame; the costly steps were growing the
glow back to full size with smoothscale (21 ms) and shrinking the frame (10 ms). So the frame is halved with
nearest-pixel scaling before the smooth shrink, the glow is grown smoothly only to half size and then by nearest
pixels, and it is worked out every third frame, or at once after changed() (an app's home screen measured 34 ms
median before that). Every other frame measured 26 ms for finish() here.

With brick-ui's native core (brick_ui.native) the same finish runs in C in two passes over the frame instead of
about eight (Brick: 34 ms to 20 ms a whole frame on one core). Its glow is worked out a little differently (every
pixel within 8 of 255 of the pygame one, about 1 on average) and is the reference; the pygame code below is the
fallback where there is no library. Partial finishes come out as whole ones on either path.
"""

from __future__ import annotations

import math

import pygame

from .. import areas, native
from .base import DIMMER_TOP, TEXT_FROM, Look, Preset, blend_fill

PHOSPHOR = (110, 255, 225)
WARM = (255, 120, 50)
GHOST = (48, 52, 50)  # unlit segments as they end up on screen
GHOST_DRAWN = (22, 24, 23)  # drawn this dark, as the mesh and glow lift it to about GHOST
GLASS = (8, 11, 12)
# the hex mesh over the light, by name (the MESH setting): (px between holes on screen, how much light the wire
# between the holes lets through). Halves work for the pitch: 4.5 px repeats over two holes.
MESHES = {"bold": (6, 0.15), "fine": (4.5, 0.15)}
MESH_TITLES = {"bold": "Bold", "fine": "Fine"}
MESH = "bold"  # the agreed one (Chris, on the Brick: the one that stands out most)
MESH_HOLE = 0.44  # hole size, as a share of the pitch
MESH_ROWS = 30  # the mesh is worked out for this many hex rows, then repeated down the screen
WIRE_STEP, WIRE_FIRST = 64, 22  # grid wires: every 64 px from y 22
WIRE_DIM, WIRE_LIGHT = 0.38, 13  # a wire takes 38% of the light and glows a little itself
CHOSEN_MAX, OTHER_MAX = 1.0, 0.76
CORE = 0.22  # the white core: level^3 * 0.22
NEAR_SHRINK, FAR_SHRINK = 8, 32  # glow: 1/8 of the screen is about 5 px of blur, 1/32 about 18 px
NEAR_GLOW, FAR_GLOW = 0.7, 0.55
GLOW_EVERY = 3  # the glow is worked out every third frame and added every frame; changed() redoes it at once


def light_level(rgb) -> tuple[float, bool]:
    """How brightly a colour lights (0 to 1) and whether it is warm. Strong cool colours light fully; white, grey
    and warm ones at 0.76 at most, so the chosen one stands out and keeps its colour."""
    r, g, b = (v / 255 for v in rgb[:3])
    top = max(r, g, b)
    warm = r > b + 0.15 and r > 0.25
    strong = top - min(r, g, b) > 0.35 * top
    level = max(0.0, min(1.0, (top - 0.12) / 0.7)) ** 0.8
    return (min(level, CHOSEN_MAX) if strong and not warm else min(level * 0.95, OTHER_MAX)), warm


def phosphor(level: float, warm: bool, light: float = 1.0, lit=PHOSPHOR, accent=WARM) -> tuple:
    """The colour a segment glows at this level; hot ones go a little towards white, as real ones do."""
    return tuple(min(255, round(light * (v * level * 1.08 + 255 * level ** 3 * CORE)))
                 for v in (accent if warm else lit))


_MESH: dict = {}


def mesh_name(mesh: str | None) -> str:
    """The mesh by name; the agreed one (MESH) for None or an unknown name."""
    return mesh if isinstance(mesh, str) and mesh in MESHES else MESH


def mesh_rows(mesh: str | None = None) -> int:
    """How many rows the mesh takes to repeat (mesh_tile()'s height): it is the same every MESH_ROWS hex rows."""
    band = round(MESH_ROWS * MESHES[mesh_name(mesh)][0] * 2 * math.sqrt(3) / 2)
    return (band + band % 2) // 2


def mesh_for(w: int, h: int, mesh: str | None = None) -> tuple[pygame.Surface, float]:
    """The mesh at a screen size, and how much light it lets through on average; made once a run."""
    key = (w, h, mesh_name(mesh))
    if key not in _MESH:
        tile = mesh_tile(mesh)
        tw, th = tile.get_size()
        mean = sum(tile.get_at((x, y))[0] for x in range(tw) for y in range(th)) / (tw * th * 255)
        _MESH[key] = (tiled(tile, w, h), mean)
    return _MESH[key]


def mesh_across(mesh: str | None = None) -> int:
    """How many holes across the mesh takes to repeat in whole px: 1, or 2 for a pitch of a half (4.5 px)."""
    pitch = MESHES[mesh_name(mesh)][0]
    k = 1
    while abs(pitch * 2 * k - round(pitch * 2 * k)) > 1e-9 or round(pitch * 2 * k) % 2:
        k += 1
    return k


def mesh_tile(mesh: str | None = None) -> pygame.Surface:
    """One repeat of the hex mesh as a grey surface to multiply by: its pitch x mesh_across() wide, MESH_ROWS hex
    rows tall. Worked out at twice the size for soft edges, then averaged down."""
    mesh = mesh_name(mesh)
    s = 2
    pitch_px, wire = MESHES[mesh]
    pitch = pitch_px * s
    band = round(MESH_ROWS * pitch * math.sqrt(3) / 2)
    band += band % 2  # even, so it halves cleanly
    rowh = band / MESH_ROWS
    w2 = round(pitch * mesh_across(mesh))  # the pattern repeats every pitch across (odd rows shift by half a pitch)
    grey = [[0.0] * w2 for _ in range(band)]
    for y in range(band):
        for x in range(w2):
            best = 1e9
            for dj in (-1, 0, 1, 2):
                j = math.floor(y / rowh) + dj
                cy = j * rowh
                off = (j % 2) * pitch / 2
                i = round((x - off) / pitch)
                for di in (-1, 0, 1):
                    cx = (i + di) * pitch + off
                    dx, dy = abs(x - cx), abs(y - cy)
                    best = min(best, max(dx, dx * 0.5 + dy * 0.866))
            hole = max(0.0, min(1.0, (pitch * MESH_HOLE - best) / 0.9))
            grey[y][x] = (wire + (1 - wire) * hole) * 255
    tile = pygame.Surface((w2 // s, band // s))
    for y in range(band // s):
        for x in range(w2 // s):
            v = round(sum(grey[y * s + a][x * s + b] for a in range(s) for b in range(s)) / (s * s))
            tile.set_at((x, y), (v, v, v))
    return tile


def tiled(tile: pygame.Surface, w: int, h: int) -> pygame.Surface:
    out = pygame.Surface((w, h))
    tw, th = tile.get_size()
    row = pygame.Surface((w, th))
    for x in range(0, w, tw):
        row.blit(tile, (x, 0))
    for y in range(0, h, th):
        out.blit(row, (0, y))
    return out


def glass_surface(w: int, h: int, glass=GLASS) -> pygame.Surface:
    """The glass behind the segments: very dark, a faint sheen from top left to bottom right. Small, as it is
    added to the small glow."""
    out = pygame.Surface((w, h))
    for y in range(h):
        for x in range(w):
            sheen = max(0.0, min(1.0, 1 - (x / w + y / h))) * 0.025 * 255
            out.set_at((x, y), tuple(min(255, round(c + sheen)) for c in glass))
    return out


class Vfd(Look):
    name = "vfd"
    title = "VFD"
    digits = "segments"
    # lit: the phosphor; accent: what warm colours (amber, red) become
    PRESETS = (
        Preset("bluegreen", "Blue-green", PHOSPHOR, WARM, glass=GLASS),
        Preset("green", "Green", (120, 255, 140), (255, 170, 60), glass=(8, 12, 8)),
        Preset("amber", "Amber", (255, 176, 64), (255, 240, 200), glass=(12, 9, 6)),
        Preset("white", "White", (215, 232, 255), (255, 140, 70), glass=(9, 10, 12)),
    )

    MESHES = tuple(MESHES)

    def __init__(self, dimmer: int = DIMMER_TOP, colour: str | None = None, mesh: str | None = None):
        super().__init__(dimmer, colour)
        self.mesh_name = mesh_name(mesh)  # which hex mesh (MESHES); fixed for the look: a new mesh is a new look
        self._size = None
        self.mesh = None
        self.glass = None
        self.wires = None
        self.glow = None  # the last glow, half size, grown and added every frame (on the C path, a marker)
        self.glow_every = GLOW_EVERY
        # kept between frames for partial finishes: the frame through the mesh, its 1/8 and 1/32 sizes (the far
        # one already dimmed to FAR_GLOW), and the small glow (near + far + glass)
        self._lit = self._near = self._far = self._comb = None
        self._big = None  # the glow grown to full size, for whole frames
        self.changes = 0
        self._frame = 0
        self._c = False  # the last finish ran in C (brick_ui.native)
        self._cl = {}  # the C path's own layers, in the frame's pixel layout (see _c_layers)

    def map_colour(self, rgb: tuple) -> tuple:
        level, warm = light_level(rgb)

        def make(f):
            return phosphor(level, warm, f, self.preset.lit, self.preset.accent)

        return make(self.floored(make, self.factor(level), max(rgb[:3]) >= TEXT_FROM))

    def through(self, drawn) -> tuple:
        """A drawn colour through the mesh (on average) on the glass; the glow, which only adds, is left out."""
        mean = mesh_for(1024, 768, self.mesh_name)[1]
        return tuple(min(255, round(c * mean + g)) for c, g in zip(drawn, self.glass_colour()))

    def glass_colour(self) -> tuple:
        """The glass at this DIMMER step."""
        return tuple(round(c * self.light) for c in self.preset.glass)

    def wire_light(self) -> int:
        return round(WIRE_LIGHT * self.light)

    @property
    def ghost(self) -> tuple:
        """Unlit segments, drawn this colour, dimmed with the rest."""
        return tuple(round(c * self.light) for c in GHOST_DRAWN)

    def background(self) -> tuple:
        return self.glass_colour()

    def picture(self, img):
        """A PIL picture in phosphor: blue-green by its brightness."""
        from PIL import Image

        grey = img.convert("L")
        levels = [max(0.0, min(1.0, (v / 255 - 0.12) / 0.7)) ** 0.8 * 0.9 for v in range(256)]
        bands = [grey.point([min(255, round(self.factor(lv) * (c * lv * 1.08 + 255 * lv ** 3 * CORE)))
                             for lv in levels]) for c in self.preset.lit]
        return Image.merge("RGB", bands)

    def surface(self, surf: pygame.Surface) -> pygame.Surface:
        """A pygame picture in phosphor (a near match to picture(), with no PIL)."""
        out = pygame.transform.grayscale(surf.convert(24) if surf.get_bitsize() < 24 else surf)
        tint = tuple(min(255, round(c * 0.9 * self.light)) for c in self.preset.lit)
        out.fill(tint, special_flags=pygame.BLEND_MULT)
        return out

    def prepare(self, size) -> None:
        """Make the mesh, glass and wires for a screen size. finish() does it on the first frame if not done."""
        w, h = size
        self.mesh = mesh_for(w, h, self.mesh_name)[0]
        self.glass = glass_surface(max(1, w // NEAR_SHRINK), max(1, h // NEAR_SHRINK), self.glass_colour())
        self.wires = [pygame.Rect(0, y, w, 1) for y in range(WIRE_FIRST, h, WIRE_STEP)]
        self.glow = None
        self._layers_ok = False
        self._size = (w, h)

    def set_colour(self, name: str) -> None:
        old = self.preset
        super().set_colour(name)
        if self._size and self.preset != old:
            self._new_glass()

    def set_dimmer(self, step: int) -> None:
        old = self.dimmer
        super().set_dimmer(step)
        if self._size and self.dimmer != old:
            self._new_glass()

    def _new_glass(self) -> None:
        self.glass = glass_surface(max(1, self._size[0] // NEAR_SHRINK), max(1, self._size[1] // NEAR_SHRINK),
                                   self.glass_colour())

    def changed(self) -> None:
        if not self._partial:
            self.glow = None  # while partial finishes are in use the glow is always up to date
        self.changes += 1  # the GPU finish redoes its glow when this moves

    def rest(self) -> None:
        if self._partial:
            self.glow = None  # changed() left the glow alone while it was kept up to date: redo it on the next finish
        super().rest()

    GRID = FAR_SHRINK  # a partial finish works on 32 px cells, so every layer's cells line up
    REACH = 40  # and rebuilds the finished pixels that far round them: the small glow's 4 px (32) and the half's (8)

    def finish(self, s: pygame.Surface, changed=None) -> None:
        """The light through the mesh, the glow around it, the glass behind it and the wires in front. With
        changed (see Look.finish), only the parts those rects light are redone."""
        w, h = s.get_size()
        if self._size != (w, h):
            self.prepare((w, h))
        use = self._use_c(s)
        if use != self._c:  # the layers kept by one path are no use to the other
            self._c, self.glow, self._layers_ok = use, None, False
        rects = self.start(s, changed)
        if rects is None:
            (self._whole_c if use else self._whole)(s)
        else:
            (self._redo_c if use else self._redo)(s, rects)

    # ---- the C path (brick_ui.native): the same steps, each in one call over the frame or a rect

    def _use_c(self, s: pygame.Surface) -> bool:
        w, h = s.get_size()
        if w % FAR_SHRINK or h % FAR_SHRINK or not native.fits(s) or not native.usable("vfd"):
            return False
        return _checked()

    def _c_layers(self, s: pygame.Surface) -> dict:
        """The C path's kept surfaces, in s's pixel layout: the frame through the mesh (lit), near, far and comb,
        the glass, and the mesh's first mesh_rows(self.mesh_name) rows (it repeats down the frame)."""
        w, h = s.get_size()
        key = (w, h, s.get_masks(), id(self.glass))
        cl = self._cl
        if cl.get("key") != key:
            fresh = cl.get("key", (None,) * 4)[:3] != key[:3]
            if fresh:
                rows = mesh_rows(self.mesh_name)
                strip = pygame.Surface((w, rows), 0, s)
                strip.blit(self.mesh, (0, 0), (0, 0, w, rows))
                cl.clear()
                cl.update(mesh=strip, rows=rows, lit=pygame.Surface((w, h), 0, s),
                          near=pygame.Surface((w // NEAR_SHRINK, h // NEAR_SHRINK), 0, s),
                          far=pygame.Surface((w // FAR_SHRINK, h // FAR_SHRINK), 0, s),
                          comb=pygame.Surface((w // NEAR_SHRINK, h // NEAR_SHRINK), 0, s))
                self.glow, self._layers_ok = None, False
            glass = pygame.Surface(self.glass.get_size(), 0, s)
            glass.blit(self.glass, (0, 0))
            cl.update(key=key, glass=glass)
        return cl

    def _whole_c(self, s: pygame.Surface) -> None:
        w, h = s.get_size()
        keep = self._partial
        cl = self._c_layers(s)
        self._frame += 1
        glow = keep or self.glow is None or self._frame % self.glow_every == 0
        a, lit, near, far, comb, glass = (native.addr, cl["lit"], cl["near"], cl["far"], cl["comb"], cl["glass"])
        s.lock()
        try:
            native.lib().vfd_whole(a(s), s.get_pitch(), w, h, a(lit) if keep else None, lit.get_pitch(),
                                   a(cl["mesh"]), cl["mesh"].get_pitch(), cl["rows"], int(glow),
                                   a(near), near.get_pitch(), a(far), far.get_pitch(), a(comb), comb.get_pitch(),
                                   a(glass), glass.get_pitch(), round(255 * NEAR_GLOW), round(255 * FAR_GLOW),
                                   *self._wire_args(), native.threads())
        finally:
            s.unlock()
        if glow:
            self.glow = ("c", self._frame)  # the glow is worked out (in comb); changed() sets None
            self._layers_ok = keep

    def _wire_args(self) -> tuple:
        return WIRE_FIRST, WIRE_STEP, round(255 * (1 - WIRE_DIM)), self.wire_light()

    def _redo_c(self, s: pygame.Surface, rects) -> None:
        """As _redo, in C: lit under each rect, near and far for its 32 px cells, comb for those grown by the far
        glow's reach, and the finished pixels rebuilt in each comb rect grown by the near glow's (8 px)."""
        lib, a, cl, t = native.lib(), native.addr, self._cl, native.threads()
        lit, near, far, comb, glass, mesh = cl["lit"], cl["near"], cl["far"], cl["comb"], cl["glass"], cl["mesh"]
        bounds = s.get_rect()
        w, h = s.get_size()
        sp, lp, np_, fp, cp = s.get_pitch(), lit.get_pitch(), near.get_pitch(), far.get_pitch(), comb.get_pitch()
        s.lock()
        try:
            cells = []
            for r in rects:
                lib.vfd_lit(a(lit), lp, a(s), sp, None, 0, a(mesh), mesh.get_pitch(), cl["rows"], r.x, r.y, r.w, r.h,
                            t)
                cells.append(areas.aligned(r, FAR_SHRINK, bounds))
            cells = areas.merge(cells, tight=True)
            for c in cells:
                n, f = areas.scaled(c, NEAR_SHRINK), areas.scaled(c, FAR_SHRINK)
                lib.vfd_near(a(lit), lp, a(near), np_, n.x, n.y, n.w, n.h)
                lib.vfd_far(a(near), np_, a(far), fp, f.x, f.y, f.w, f.h, round(255 * FAR_GLOW))
            small = near.get_rect()
            k = FAR_SHRINK // NEAR_SHRINK
            combs = areas.merge((areas.grown(areas.scaled(c, NEAR_SHRINK), k, small) for c in cells), tight=True)
            for c in combs:
                lib.vfd_comb(a(near), np_, a(far), fp, w // FAR_SHRINK, h // FAR_SHRINK, a(glass), glass.get_pitch(),
                             a(comb), cp, c.x, c.y, c.w, c.h, round(255 * NEAR_GLOW))
            outs = areas.merge((areas.grown(pygame.Rect(c.x * NEAR_SHRINK, c.y * NEAR_SHRINK, c.w * NEAR_SHRINK,
                                                        c.h * NEAR_SHRINK), NEAR_SHRINK, bounds) for c in combs),
                               tight=True)
            for g in outs:
                lib.vfd_out(a(s), sp, a(lit), lp, a(comb), cp, w // NEAR_SHRINK, h // NEAR_SHRINK, g.x, g.y, g.w, g.h,
                            *self._wire_args(), t)
        finally:
            s.unlock()

    # ---- the pygame path (no native core)

    def _whole(self, s: pygame.Surface) -> None:
        w, h = s.get_size()
        keep = self._partial
        s.blit(self.mesh, (0, 0), special_flags=pygame.BLEND_MULT)
        self._frame += 1
        if keep or self.glow is None or self._frame % self.glow_every == 0:
            if keep:
                self._lit = s.copy()
            self._near = pygame.transform.smoothscale(pygame.transform.scale(s, (w // 2, h // 2)),
                                                      (w // NEAR_SHRINK, h // NEAR_SHRINK))
            self._far = pygame.transform.smoothscale(self._near, (max(1, w // FAR_SHRINK), max(1, h // FAR_SHRINK)))
            v2 = round(255 * FAR_GLOW)
            blend_fill(self._far, (v2, v2, v2), pygame.BLEND_MULT)
            self._comb = self._combined(self._near.get_rect())
            self.glow = areas.up(self._comb, NEAR_SHRINK // 2, 1, pygame.Rect(0, 0, w // 2, h // 2))
            self._big = pygame.transform.scale(self.glow, (w, h))  # kept for the frames that reuse the glow
            self._layers_ok = keep
        s.blit(self._big, (0, 0), special_flags=pygame.BLEND_ADD)
        self._wires(s, s.get_rect())

    def _combined(self, c: pygame.Rect) -> pygame.Surface:
        """Part c of the small glow (1/8 size): the near glow, the far glow grown onto it, and the glass."""
        v1 = round(255 * NEAR_GLOW)
        out = self._near.subsurface(c).copy()
        blend_fill(out, (v1, v1, v1), pygame.BLEND_MULT)
        out.blit(areas.up(self._far, FAR_SHRINK // NEAR_SHRINK, 1, c), (0, 0), special_flags=pygame.BLEND_ADD)
        out.blit(self.glass, (0, 0), c, special_flags=pygame.BLEND_ADD)
        return out

    def _redo(self, s: pygame.Surface, rects) -> None:
        """Redo only what the changed rects light. The layers kept from the last frame (the frame through the
        mesh, its 1/8 and 1/32 sizes, the small glow and the half-size glow) are brought up to date under each
        rect, lined up on 32 px cells so every layer's cells match; then the finished pixels are rebuilt in each
        rect grown by the glow's reach (40 px)."""
        bounds = s.get_rect()
        cells = []
        for r in rects:
            self._lit.blit(s, r, r)
            self._lit.blit(self.mesh, r, r, special_flags=pygame.BLEND_MULT)
            cells.append(areas.aligned(r, FAR_SHRINK, bounds))
        cells = areas.merge(cells, tight=True)
        v2 = round(255 * FAR_GLOW)
        for a in cells:
            half = pygame.transform.scale(self._lit.subsurface(a), (a.w // 2, a.h // 2))
            near = areas.scaled(a, NEAR_SHRINK)
            pygame.transform.smoothscale(half, near.size, self._near.subsurface(near))
            far = areas.scaled(a, FAR_SHRINK)
            pygame.transform.smoothscale(self._near.subsurface(near), far.size, self._far.subsurface(far))
            blend_fill(self._far, (v2, v2, v2), pygame.BLEND_MULT, far)
        n = FAR_SHRINK // NEAR_SHRINK
        small = self._near.get_rect()
        combs = areas.merge((areas.grown(areas.scaled(a, NEAR_SHRINK), n, small) for a in cells), tight=True)
        for c in combs:
            self._comb.blit(self._combined(c), c)
        m = NEAR_SHRINK // 2
        halfb = self.glow.get_rect()
        halves = (areas.grown(pygame.Rect(c.x * m, c.y * m, c.w * m, c.h * m), m, halfb) for c in combs)
        for hr in areas.merge(halves, tight=True):
            self.glow.blit(areas.up(self._comb, m, 1, hr), hr)
            g = pygame.Rect(hr.x * 2, hr.y * 2, hr.w * 2, hr.h * 2)
            s.blit(self._lit, g, g)
            s.blit(pygame.transform.scale(self.glow.subsurface(hr), g.size), g, special_flags=pygame.BLEND_ADD)
            self._wires(s, g)

    def make_glow(self, s: pygame.Surface) -> pygame.Surface:
        """The glow of a frame (already through the mesh) plus the glass, full size, to add to it. Works it out
        afresh; the look's own kept layers are left alone."""
        w, h = s.get_size()
        if self._size != (w, h):
            self.prepare((w, h))
        near = pygame.transform.smoothscale(pygame.transform.scale(s, (w // 2, h // 2)),
                                            (w // NEAR_SHRINK, h // NEAR_SHRINK))
        far = pygame.transform.smoothscale(near, (max(1, w // FAR_SHRINK), max(1, h // FAR_SHRINK)))
        v1, v2 = round(255 * NEAR_GLOW), round(255 * FAR_GLOW)
        blend_fill(far, (v2, v2, v2), pygame.BLEND_MULT)
        blend_fill(near, (v1, v1, v1), pygame.BLEND_MULT)
        near.blit(areas.up(far, FAR_SHRINK // NEAR_SHRINK, 1, near.get_rect()), (0, 0), special_flags=pygame.BLEND_ADD)
        near.blit(self.glass, (0, 0), special_flags=pygame.BLEND_ADD)
        half = areas.up(near, NEAR_SHRINK // 2, 1, pygame.Rect(0, 0, w // 2, h // 2))
        return pygame.transform.scale(half, (w, h))

    def _wires(self, s: pygame.Surface, area: pygame.Rect) -> None:
        keep = round(255 * (1 - WIRE_DIM))
        for rect in self.wires:
            rect = rect.clip(area)
            if rect.h:
                blend_fill(s, (keep, keep, keep), pygame.BLEND_MULT, rect)
                blend_fill(s, (self.wire_light(),) * 3, pygame.BLEND_ADD, rect)


def _checked() -> bool:
    """The C finish checked once against the pygame one on a small seeded frame: used only if every pixel is within
    CHECK_MAX of it and the mean within CHECK_MEAN (the C glow rounds a little differently)."""
    return native.checked("vfd", _self_check)


CHECK_MAX, CHECK_MEAN = 8, 1.5  # how far the C finish may be from the pygame one (tests use the same bound)


def _self_check() -> bool:
    import random

    rng = random.Random(5)
    frame = pygame.Surface((96, 64), 0, 32)
    frame.fill((0, 0, 0))
    for _ in range(14):
        frame.fill(tuple(rng.randrange(256) for _ in range(3)),
                   (rng.randrange(96), rng.randrange(64), rng.randrange(2, 30), rng.randrange(2, 20)))
    for mesh in MESHES:  # every mesh: each has its own strip height
        py, c = frame.copy(), frame.copy()
        look = Vfd(mesh=mesh)
        look.prepare(frame.get_size())
        look._whole(py)
        try:
            look.glow = None
            look._whole_c(c)
        except Exception as e:  # a library that cannot run: pure Python
            native.failed("vfd", repr(e))
            return False
        top, mean = native.difference(py, c)
        if top > CHECK_MAX or mean > CHECK_MEAN:
            native.failed("vfd", "%s mesh: max %d, mean %.2f" % (mesh, top, mean))
            return False
    return True


def grow(onto: pygame.Surface, small: pygame.Surface, n: int) -> None:
    """Adds small, made n times bigger, onto `onto`, each small pixel landing where it came from. smoothscale
    stretches corner to corner, which drifts the glow towards the bottom right (25 px at the bottom of the
    screen for the wide glow); scaled to n * (size - 1) + 1 and put (n - 1) // 2 in, the pixel centres line up
    (measured: under 1.5 px off anywhere)."""
    sw, sh = small.get_size()
    big = pygame.transform.smoothscale(small, (n * (sw - 1) + 1, n * (sh - 1) + 1))
    at = (n - 1) // 2
    onto.blit(big, (at, at), special_flags=pygame.BLEND_ADD)
