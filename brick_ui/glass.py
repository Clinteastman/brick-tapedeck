"""Glass: what is behind, seen through thick clear plastic or glass. Baked once, then re-baked by parts.

A cassette's clear or smoked shell, a VFD's or LCD's cover glass, a CRT's bulge, a watch crystal, a lens: each
bends what is behind it, softens it where it is thick, tints it, and catches the light at its edges. Glass does
that to a picture once (a bake), not every frame, and when something behind changes it re-bakes only that part.
The work is spread over frames, a few ms at a time, so a bake never lands on one frame.

    g = glass.Glass(height, bend=6, ghost=0.12, blur=3, fresnel=0.35, shine=0.5, tint=(200, 205, 215),
                    tint_amount=0.25, haze=0.15)
    b = g.bake(behind)          # behind: what is seen through it, the same size as height
    ...each frame...
    b.work(ms=3)                # a few ms of baking at most; b.busy says if more is left
    p.glass(b, at)              # the bent view on top of the look (CPU or GPU)
    ...when something behind changes...
    behind.blit(...)            # draw the change into behind
    b.dirty(rect)               # and re-bake that part (and what it bends into)

The height map is greyscale (any pygame Surface, its red channel is read): brighter is thicker. Its slope bends
the view (a bump magnifies, like a lens), its value is the thickness (blur, tint, haze, the ghost). An optional
second map, thickness=, gives the thickness on its own, for glass whose faces are not where it is thick.

What is done, in order:
- bend: each pixel shows what is behind at (x, y) + bend * slope, in whole pixels. Without numpy this is a
  two-pass warp: each row is shifted by runs of the same shift (one blit a run), then each column. Where the
  glass is flat there are no runs, so flat glass costs nothing. With numpy the same two passes are array lookups
  (identical result).
- ghost: a faint copy of the bent view, moved by ghost_offset, where the glass is thick (its second face).
- blur: the bent view softened over about `blur` pixels, mixed in by thickness.
- tint and fresnel: multiplied by the tint (by thickness) and darkened where the slope is steep (edges).
- haze: mixed toward haze_colour by thickness (contrast lost in thick or smoked plastic).
- shine: light added on slopes that face `light` (where the light comes from: (-1, -1) is the top left).

Everything but the bend is a few blits of maps made once in Glass(). On the GPU path only showing the result is
done there (the texture is updated by the re-baked rect only); the bake itself is CPU work spread over frames.
"""

from __future__ import annotations

import math
import random
import re
import time
from array import array

import pygame

from . import ontop as _ontop

try:  # numpy is optional: the same result, the bend done by array lookups
    import numpy as _np
except Exception:  # pragma: no cover - the Brick has it, a plain install may not
    _np = None

_RUN = re.compile(rb"([^\x80])\1*", re.S)  # a run of one shift that is not 0 (128 is no shift)

# work units, each about a millisecond on the Brick: rows a step of the row pass, columns a step of the column
# pass, the size of an effects tile
# a step of the bend passes takes lines until it has RUNS_A_STEP runs (each a blit; a line with none costs about
# LINE_COST); with numpy a step is NP_PIXELS pixels
RUNS_A_STEP = 90
LINE_COST = 3
TILE = (128, 16)
NP_PIXELS = 8000


def _plain(size) -> pygame.Surface:
    return pygame.Surface(size, 0, 32)


def _red(surf: pygame.Surface) -> bytes:
    """The red channel of surf, one byte a pixel, row after row."""
    return pygame.image.tobytes(surf, "RGB")[0::3]


_RAMP = [(v, v, v) for v in range(256)]


def _looked_up(data: bytes, size, colours=_RAMP) -> pygame.Surface:
    """A surface of data (a byte a pixel), each byte shown as colours[byte]: an 8-bit surface with colours as its
    palette, turned into an ordinary one by a blit (all in C)."""
    p = pygame.image.frombytes(data, size, "P")
    p.set_palette(colours)
    out = _plain(size)
    out.blit(p, (0, 0))
    return out


def _grey(data: bytes, size) -> pygame.Surface:
    return _looked_up(data, size)


def _colours(f) -> list:
    """A palette: f(byte) gives (r, g, b), each clamped to 0..255."""
    return [tuple(max(0, min(255, int(round(c)))) for c in f(b)) for b in range(256)]


def _white(size) -> pygame.Surface:
    out = _plain(size)
    out.fill((255, 255, 255))
    return out


def _table(f) -> bytes:
    return bytes(max(0, min(255, int(round(f(b))))) for b in range(256))


def _shifted(s: pygame.Surface, dx: int, dy: int) -> pygame.Surface:
    """s sampled at (x + dx, y + dy); the edge keeps its own pixels."""
    out = s.copy()
    out.blit(s, (-dx, -dy))
    return out


def _smoothed(s: pygame.Surface, k: int) -> pygame.Surface:
    """s blurred over about k pixels (shrunk by k and grown back); k of 0 or 1 leaves it."""
    if k <= 1:
        return s
    w, h = s.get_size()
    return pygame.transform.smoothscale(pygame.transform.smoothscale(s, (max(1, w // k), max(1, h // k))), (w, h))


def _minus(a: pygame.Surface, b: pygame.Surface) -> pygame.Surface:
    """max(0, a - b), per channel."""
    out = a.copy()
    out.blit(b, (0, 0), special_flags=pygame.BLEND_RGB_SUB)
    return out


def _top(surf: pygame.Surface) -> int:
    """The largest red value in surf: the right half laid on the left with MAX, then the bottom on the top, until
    one pixel is left (every step a blit, so all in C)."""
    w, h = surf.get_size()
    if not w or not h:
        return 0
    s = surf.copy()
    while w > 1:
        half = (w + 1) // 2
        s.blit(s, (0, 0), (half, 0, w - half, h), special_flags=pygame.BLEND_RGB_MAX)
        w = half
    while h > 1:
        half = (h + 1) // 2
        s.blit(s, (0, 0), (0, half, 1, h - half), special_flags=pygame.BLEND_RGB_MAX)
        h = half
    return s.get_at((0, 0))[0]


def _scaled(s: pygame.Surface, k: float) -> pygame.Surface:
    v = max(0, min(255, round(255 * k)))
    out = s.copy()
    out.fill((v, v, v), special_flags=pygame.BLEND_RGB_MULT)
    return out


class _Runs:
    """For each line of a shift map (bytes, 128 is no shift): the runs of one shift that are not 0, as (start, end,
    shift), flat. Made the first time a line is needed, so making a Glass is quick and the work goes into the bake."""

    def __init__(self, data: bytes, length: int):
        self.data, self.length = data, length
        self.lines: dict = {}

    def __getitem__(self, n: int) -> list:
        got = self.lines.get(n)
        if got is None:
            row = self.data[n * self.length:(n + 1) * self.length]
            got = array("h")  # start, end, shift, start, ...: no small objects for the garbage collector to walk
            for m in _RUN.finditer(row):
                a, b = m.span()
                got.extend((a, b, row[a] - 128))
            self.lines[n] = got
        return got


class Glass:
    """A piece of glass or clear plastic, made once from its maps. bake(behind) bends a picture through it.

    The shape, one of:
    - height: greyscale surface, brighter is thicker; its slope bends, the steepest by `bend` pixels. soften: blur
      it by this many pixels first and take the slope over that span, smoothed the same (an 8-bit map's steps would
      show as jitter).
    - shift: the bend itself, worked out beforehand (tools/glass_maps.py makes it from a 16-bit height map, which
      keeps fine moulding an 8-bit map loses): red is 128 + the shift in x, green 128 + the shift in y, in whole
      pixels. bend and soften are not used.

    thickness: greyscale, the weight of the ghost, blur and haze (by default the height map). ghost: 0..1, the second
    face's copy at full thickness, moved by ghost_offset. blur: about how many pixels the view is softened, mixed in
    by thickness x blur_amount. fresnel: 0..1, how dark the steepest slopes go, or with fresnel_map (greyscale, how
    much each place darkens) that map's weight; reflect: the colour those places add at full darkening (the room,
    seen in them). shine: 0..1, light on the slopes facing `light` (where it comes from). tint and tint_amount: a
    colour multiplied in at full thickness, and how much. haze and haze_colour: how far toward that colour full
    thickness goes (contrast lost); haze_colour None is the mean colour of what is behind, so smoked plastic loses
    contrast without going milky. numpy: None uses it if it is there, False never.

    frost: greyscale, where the plastic is frosted or stippled (its texture can be in the map): there the view is
    blurred by about frost_blur pixels and hazed toward frost_colour by frost_haze, so it scatters, not just bends.
    sheen: greyscale, light reflected off the face (soft diagonal bands: see bands()), added as sheen_colour x
    sheen_amount x the map. Both are worked out once, here; frost costs one more blur in the bake, sheen nothing.
    """

    def __init__(self, height: pygame.Surface | None = None, bend: float = 6.0, ghost: float = 0.0,
                 ghost_offset=(3, 2), blur: int = 0, fresnel: float = 0.0, shine: float = 0.0, light=(-1, -1),
                 tint=(255, 255, 255), tint_amount: float = 0.0, haze: float = 0.0, haze_colour=(128, 128, 128),
                 thickness: pygame.Surface | None = None, soften: int = 0, numpy: bool | None = None,
                 shift: pygame.Surface | None = None, fresnel_map: pygame.Surface | None = None,
                 reflect=(0, 0, 0), blur_amount: float = 1.0, frost: pygame.Surface | None = None,
                 frost_blur: int = 6, frost_haze: float = 0.3, frost_colour=(235, 235, 235),
                 sheen: pygame.Surface | None = None, sheen_amount: float = 0.1, sheen_colour=(255, 255, 255)):
        given = height if height is not None else shift if shift is not None else thickness
        if given is None:
            raise ValueError("a Glass needs a height map or a shift map")
        self.size = w, h = given.get_size()
        for name, m in (("height", height), ("shift", shift), ("thickness", thickness), ("fresnel_map", fresnel_map),
                        ("frost", frost), ("sheen", sheen)):
            if m is not None and m.get_size() != self.size:
                raise ValueError("the %s map must be the size of the others: %s, not %s" % (name, self.size,
                                                                                         m.get_size()))
        self.bend, self.ghost, self.ghost_offset = float(bend), float(ghost), tuple(int(v) for v in ghost_offset)
        self.blur = max(0, int(blur))
        self.use_numpy = _np is not None and numpy is not False
        hs = None
        if shift is not None:
            sh = _plain(self.size)
            sh.blit(shift, (0, 0))
            raw = pygame.image.tobytes(sh, "RGB")
            dx, dy = raw[0::3], raw[1::3]
            mid = _plain(self.size)
            mid.fill((128, 128, 128))
            sx, sy = _grey(dx, self.size), _grey(dy, self.size)
            # the slope's plus and minus parts, in pixels of shift
            gxp, gxn, gyp, gyn = _minus(sx, mid), _minus(mid, sx), _minus(sy, mid), _minus(mid, sy)
            steepest = gxp.copy()
            for g in (gxn, gyp, gyn):
                steepest.blit(g, (0, 0), special_flags=pygame.BLEND_RGB_MAX)
            self.reach = _top(steepest)
        else:
            if height is None:  # thickness only: flat glass
                height = _plain(self.size)
                height.fill((0, 0, 0))
            hs = _plain(self.size)
            hs.blit(height, (0, 0))
            hs = _smoothed(hs, soften)
            # the slope, as its plus and minus parts on each axis (central differences over +-span pixels, 0..255)
            span = max(1, soften)
            right, left = _shifted(hs, span, 0), _shifted(hs, -span, 0)
            down, up = _shifted(hs, 0, span), _shifted(hs, 0, -span)
            gxp, gxn, gyp, gyn = (_smoothed(g, soften) for g in (_minus(right, left), _minus(left, right),
                                                                  _minus(down, up), _minus(up, down)))
            # the slope on each axis: 128 + plus - minus (a slope past 127 a pixel stops there), then a table to
            # whole pixels, the steepest moved by bend
            maps = []
            for plus, minus in ((gxp, gxn), (gyp, gyn)):
                d = _plain(self.size)
                d.fill((128, 128, 128))
                d.blit(plus, (0, 0), special_flags=pygame.BLEND_RGB_ADD)
                d.blit(minus, (0, 0), special_flags=pygame.BLEND_RGB_SUB)
                maps.append(_red(d))
            steepest = gxp.copy()  # each of plus and minus is 0 where the other is not: |plus - minus| is their max
            for g in (gxn, gyp, gyn):
                steepest.blit(g, (0, 0), special_flags=pygame.BLEND_RGB_MAX)
            top = min(127, _top(steepest))
            self.reach = int(math.ceil(abs(self.bend))) if top else 0  # the furthest a pixel is moved
            k = self.bend / top if top else 0.0
            to_px = _table(lambda b: 128 + max(-self.reach, min(self.reach, round((b - 128) * k))))
            dx, dy = (m.translate(to_px) for m in maps)
        self.row_runs = self.col_runs = None
        if not self.use_numpy:
            self.row_runs = _Runs(dx, w)  # per row: (x0, x1, shift in x)
            dyt = _red(pygame.transform.flip(pygame.transform.rotate(_grey(dy, self.size), -90), True, False))
            self.col_runs = _Runs(dyt, h)  # per column: (y0, y1, shift in y)
        else:  # where each pixel reads from, x-major as pygame.surfarray gives them (a pixel sent off the edge
            # reads itself, as the blits leave it)
            ddx = _np.frombuffer(dx, _np.uint8).reshape(h, w).T.astype(_np.int32) - 128
            ddy = _np.frombuffer(dy, _np.uint8).reshape(h, w).T.astype(_np.int32) - 128
            xs, ys = _np.arange(w, dtype=_np.int32)[:, None], _np.arange(h, dtype=_np.int32)[None, :]
            self.from_x = _np.where((xs + ddx < 0) | (xs + ddx >= w), xs, xs + ddx)
            self.from_y = _np.where((ys + ddy < 0) | (ys + ddy >= h), ys, ys + ddy)
            self.at_x, self.at_y = _np.broadcast_to(xs, (w, h)), _np.broadcast_to(ys, (w, h))
        if thickness is not None:
            t = _red(thickness_surface(thickness, self.size))
        elif hs is not None:
            t = _red(hs)
        else:
            t = bytes(w * h)
        # how much each place darkens at its edges (fresnel): from the map, or from the slope
        f = None
        if fresnel_map is not None and fresnel > 0:
            f = _red(thickness_surface(fresnel_map, self.size)).translate(_table(lambda b: b * min(1.0, fresnel)))
        elif fresnel > 0:
            slope = _plain(self.size)
            for g in (gxp, gxn, gyp, gyn):
                slope.blit(g, (0, 0), special_flags=pygame.BLEND_RGB_ADD)
            smax = _top(slope)
            if smax:
                f = _red(slope).translate(_table(lambda b: 255 * min(1.0, fresnel) * (b / smax) ** 1.5))
        # what is multiplied in: the tint by thickness, the fresnel darkening, and the haze's share (haze is
        # out * (1 - a) + colour * a: the first part multiplied here, the second added below)
        haze = min(1.0, max(0.0, haze))
        fr = _red(thickness_surface(frost, self.size)) if frost is not None else None
        fh = min(1.0, max(0.0, frost_haze)) if fr is not None else 0.0
        # the frost's haze comes after the ordinary haze: both what is behind and that haze's colour are kept by
        # 1 - frost_haze x the map, then frost_colour is added by the rest
        frost_keep_haze = (_looked_up(fr, self.size, _colours(lambda b: [255 * (1 - fh * b / 255)] * 3))
                           if fh > 0 else None)
        self.mult = None
        if tint_amount > 0 or f is not None or haze > 0 or fh > 0:
            self.mult = _looked_up(t, self.size, _colours(lambda b: [
                (255 - (255 - c) * b / 255 * tint_amount) * (1 - haze * b / 255) for c in tint[:3]]))
            if f is not None:
                self.mult.blit(_looked_up(f, self.size, _colours(lambda b: [255 - b] * 3)), (0, 0),
                               special_flags=pygame.BLEND_RGB_MULT)
            if frost_keep_haze is not None:  # the frost's haze: out * (1 - a) + frost_colour * a
                self.mult.blit(frost_keep_haze, (0, 0), special_flags=pygame.BLEND_RGB_MULT)
        # what is added: the haze's colour by thickness, the room seen in the edges, and the shine
        self.add = None
        self.haze_weight = None  # with haze_colour None: the haze's weight, for each Bake to colour by its mean
        if haze > 0 and haze_colour is None:
            self.haze_weight = _looked_up(t, self.size, _colours(lambda b: [255 * haze * b / 255] * 3))
            if frost_keep_haze is not None:
                self.haze_weight.blit(frost_keep_haze, (0, 0), special_flags=pygame.BLEND_RGB_MULT)
        elif haze > 0 and any(haze_colour[:3]):
            hz = _looked_up(t, self.size, _colours(lambda b: [c * haze * b / 255 for c in haze_colour[:3]]))
            if frost_keep_haze is not None:
                hz.blit(frost_keep_haze, (0, 0), special_flags=pygame.BLEND_RGB_MULT)
            self._add(hz)
        if f is not None and any(reflect[:3]):
            self._add(_looked_up(f, self.size, _colours(lambda b: [c * b / 255 for c in reflect[:3]])))
        if fh > 0 and any(frost_colour[:3]):
            self._add(_looked_up(fr, self.size, _colours(lambda b: [c * fh * b / 255 for c in frost_colour[:3]])))
        if sheen is not None and sheen_amount > 0:
            sa = min(1.0, sheen_amount)
            self._add(_looked_up(_red(thickness_surface(sheen, self.size)), self.size,
                                 _colours(lambda b: [c * sa * b / 255 for c in sheen_colour[:3]])))
        lx, ly = light
        ll = max(abs(lx), abs(ly)) or 1.0
        lx, ly = lx / ll, ly / ll  # the larger weight 1, so the usual diagonal light needs no scaling
        if shine > 0:
            # facing the light: the slope rises away from it, so along -light. Both axes' parts towards the light
            # are summed, and both away, before one is taken from the other (so one axis can cancel the other)
            towards_all, away_all = _plain(self.size), _plain(self.size)
            towards_all.fill((0, 0, 0))
            away_all.fill((0, 0, 0))
            for (plus, minus), lv in (((gxp, gxn), lx), ((gyp, gyn), ly)):
                towards, away = (plus, minus) if lv < 0 else (minus, plus)
                if abs(lv) < 1:
                    towards, away = _scaled(towards, abs(lv)), _scaled(away, abs(lv))
                towards_all.blit(towards, (0, 0), special_flags=pygame.BLEND_RGB_ADD)
                away_all.blit(away, (0, 0), special_flags=pygame.BLEND_RGB_ADD)
            face = _minus(towards_all, away_all)
            fmax = _top(face)
            if fmax:
                self._add(_looked_up(_red(face), self.size,
                                     _colours(lambda b: [255 * min(1.0, shine) * (b / fmax) ** 2] * 3)))
        # the ghost: out * (1 - g) + moved * g, g by thickness
        self.ghost_in = self.ghost_keep = None
        if self.ghost > 0:
            gk = min(1.0, self.ghost)
            self.ghost_in = _looked_up(t, self.size, _colours(lambda b: [b * gk] * 3))
            self.ghost_keep = _looked_up(t, self.size, _colours(lambda b: [255 - round(b * gk)] * 3))
        # the blur: out * (1 - m) + blurred * m, m = thickness x blur_amount, each then times mult (folded in)
        self.sharp_mult = self.soft_mult = None
        if self.blur > 1 and blur_amount > 0:
            ba = min(1.0, blur_amount)
            base = self.mult if self.mult is not None else _white(self.size)
            self.soft_mult = base.copy()
            self.soft_mult.blit(_looked_up(t, self.size, _colours(lambda b: [b * ba] * 3)), (0, 0),
                                special_flags=pygame.BLEND_RGB_MULT)
            self.sharp_mult = base.copy()
            self.sharp_mult.blit(_looked_up(t, self.size, _colours(lambda b: [255 - round(b * ba)] * 3)), (0, 0),
                                 special_flags=pygame.BLEND_RGB_MULT)
        else:
            self.blur = 0
        # the frost: out * (1 - m) + blurred harder * m, m = the frost map (before the blur, tint and haze above)
        self.frost_blur = max(0, int(frost_blur)) if fr is not None else 0
        self.frost_in = self.frost_keep = None
        if self.frost_blur > 1:
            self.frost_in = _looked_up(fr, self.size, _colours(lambda b: [b] * 3))
            self.frost_keep = _looked_up(fr, self.size, _colours(lambda b: [255 - b] * 3))
        else:
            self.frost_blur = 0
        # each blur works on its own part round a tile, on a grid of its own steps fixed to the picture (so a part
        # re-baked is the same as a whole bake), reaching about 3 steps out: the frost round the blur's part
        self.halo = (3 * self.blur if self.blur > 1 else 0) + (3 * self.frost_blur if self.frost_blur > 1 else 0)
        self.tile = TILE
        # how far round a part its effects read the bent view: the blur's halo and the ghost's move
        self.margin = self.halo + max(abs(v) for v in self.ghost_offset) * (self.ghost > 0)

    def _add(self, surf: pygame.Surface) -> None:
        if self.add is None:
            self.add = surf
        else:
            self.add.blit(surf, (0, 0), special_flags=pygame.BLEND_RGB_ADD)

    def bake(self, behind: pygame.Surface) -> "Bake":
        """A Bake of behind through this glass. Nothing is done yet: call work() each frame (or finish())."""
        return Bake(self, behind)

    def bent(self, behind: pygame.Surface) -> pygame.Surface:
        """The whole bent view at once (for a loading screen, tools and tests)."""
        b = self.bake(behind)
        b.finish()
        return b.surface


def thickness_surface(surf: pygame.Surface, size) -> pygame.Surface:
    if surf.get_size() != tuple(size):
        raise ValueError("a map must be the size of the glass: %s, not %s" % (tuple(size), surf.get_size()))
    out = _plain(size)
    out.blit(surf, (0, 0))
    return out


class Bake:
    """A picture bent through a Glass, made a part at a time.

    surface: the bent view (starts as behind, unbent, until the first bake is done). work(ms) does up to about ms of
    baking. dirty(rect) re-bakes a part after behind changed there. A part shows when it is all done (never half
    done). busy: work is left. done: bakes finished so far.
    """

    def __init__(self, glass: Glass, behind: pygame.Surface):
        if behind.get_size() != glass.size:
            raise ValueError("behind must be the size of the glass: %s, not %s" % (glass.size, behind.get_size()))
        self.glass, self.behind = glass, behind
        self.surface = _plain(glass.size)
        self.surface.blit(behind, (0, 0))
        self.src = _plain(glass.size)  # behind, as it was when the part being baked started
        self.tmp = _plain(glass.size)  # after the row pass
        self.stage = _plain(glass.size)  # after both passes
        self.next = _plain(glass.size)  # finished, waiting to be shown
        self.add = glass.add  # what the effects add; with haze toward the mean, coloured by this picture's mean
        if glass.haze_weight is not None:
            mean = pygame.transform.average_color(behind)[:3]
            haze = glass.haze_weight.copy()
            haze.fill(mean, special_flags=pygame.BLEND_RGB_MULT)
            if glass.add is not None:
                haze.blit(glass.add, (0, 0), special_flags=pygame.BLEND_RGB_ADD)
            self.add = haze
        self.queue: list[pygame.Rect] = []
        self.job = None
        self.done = 0
        self.changed: list[pygame.Rect] = []  # shown since the GPU last took them
        self.overrun = 0.0  # the longest a work() went past its ms
        self.cost: dict = {}  # seconds a step of each kind takes (learnt)
        self._next = None
        self.dirty(self.surface.get_rect())

    @property
    def busy(self) -> bool:
        return self.job is not None or bool(self.queue)

    def dirty(self, rect) -> None:
        """Behind changed in rect: re-bake what it shows through (rect grown by how far the glass moves things)."""
        g = self.glass
        rect = pygame.Rect(rect).inflate(2 * (g.reach + g.margin), 2 * (g.reach + g.margin))
        rect = rect.clip(self.surface.get_rect())
        if not rect.w or not rect.h:
            return
        for i, q in enumerate(self.queue):
            if q.colliderect(rect) or q.contains(rect):
                self.queue[i] = q.union(rect)
                return
        self.queue.append(rect)

    def work(self, ms: float = 3.0) -> bool:
        """Bake for at most about ms: a step is only started if it is likely to fit (each kind of step's cost is
        learnt as it goes), and the first step always runs, so a bake always moves on. Returns busy."""
        start = time.perf_counter()
        end = start + ms / 1000
        first = True
        while True:
            if self.job is None:
                if not self.queue:
                    return False
                self.job = self._job(self.queue.pop(0))
                self._next = next(self.job)
            kind = self._next
            now = time.perf_counter()
            if not first and now + self.cost.get(kind, 0.0) > end:
                return True
            try:
                self._next = next(self.job)
            except StopIteration:
                self.job = None
            took = time.perf_counter() - now
            old = self.cost.get(kind)
            self.cost[kind] = took if old is None else max(took, 0.8 * old + 0.2 * took)
            first = False
            late = time.perf_counter() - end
            if late > 0:
                self.overrun = max(self.overrun, late * 1000)
            if not self.busy:
                return False

    def finish(self) -> None:
        """All the work left, now."""
        while self.busy:
            self.work(1000.0)

    def take_changes(self) -> list:
        """The rects shown since the last call (the GPU path updates its texture by these)."""
        out, self.changed = self.changed, []
        return out

    # ------------------------------------------------------------------ the work
    def _job(self, r: pygame.Rect):
        """Re-bake r: the row pass, the column pass, the effects by tiles, then r shown at once."""
        g = self.glass
        full = self.surface.get_rect()
        reach = g.reach
        w_ = r.inflate(2 * g.margin, 2 * g.margin).clip(full)  # the bent view needed for r's effects
        rows = pygame.Rect(w_.x, w_.y - reach, w_.w, w_.h + 2 * reach).clip(full)
        for y0, y1, i0, i1 in self._steps(g.row_runs, rows.top, rows.bottom, w_.w):
            yield "rows"
            if i0 == 0:
                need = pygame.Rect(w_.left - reach, y0, w_.w + 2 * reach, y1 - y0).clip(full)  # what they read
                self.src.blit(self.behind, need, need)
            self._rows(y0, y1, w_.left, w_.right, i0, i1)
        for x0, x1, i0, i1 in self._steps(g.col_runs, w_.left, w_.right, w_.h):
            yield "cols"
            self._cols(x0, x1, w_.top, w_.bottom, i0, i1)
        tw, th = g.tile
        for y0 in range(r.top // th * th, r.bottom, th):
            for x0 in range(r.left // tw * tw, r.right, tw):
                yield "effects"
                self._effects(pygame.Rect(x0, y0, tw, th), r)
        yield "show"
        self.surface.blit(self.next, r, r)
        _forget_dimmed(self.surface)
        self.changed.append(r)
        if len(self.changed) > 16:
            self.changed = [full]
        self.done += 1

    def _steps(self, runs, start: int, end: int, length: int):
        """Lines start..end in steps of about the same work: by runs (blits), or by pixels with numpy. Each step is
        (first line, past the last, i0, i1): a line with more than RUNS_A_STEP runs is done in parts of that many,
        runs[i0:i1] of it (i0 0: its first part), so no step is more than about RUNS_A_STEP blits."""
        if runs is None:
            n = max(1, NP_PIXELS // max(1, length))
            for a in range(start, end, n):
                yield a, min(end, a + n), 0, None
            return
        a = start
        while a < end:
            many = len(runs[a]) // 3
            if many > RUNS_A_STEP:
                for i in range(0, many, RUNS_A_STEP):
                    yield a, a + 1, 3 * i, 3 * min(many, i + RUNS_A_STEP)
                a += 1
                continue
            b, work = a, 0
            while b < end and (b == a or (len(runs[b]) // 3 <= RUNS_A_STEP
                                         and work + len(runs[b]) // 3 + LINE_COST <= RUNS_A_STEP)):
                work += len(runs[b]) // 3 + LINE_COST
                b += 1
            yield a, b, 0, None
            a = b

    def _rows(self, y0, y1, x0, x1, i0=0, i1=None) -> None:
        """tmp = src shifted along each row, rows y0..y1, columns x0..x1 (of one row: only runs[i0:i1])."""
        g = self.glass
        if i0 == 0:
            area = pygame.Rect(x0, y0, x1 - x0, y1 - y0)
            self.tmp.blit(self.src, area, area)
        if g.use_numpy:
            self._rows_np(y0, y1, x0, x1)
            return
        tmp, src = self.tmp, self.src
        for y in range(y0, y1):
            runs = g.row_runs[y]
            for i in range(i0, len(runs) if i1 is None else i1, 3):
                a, b, d = runs[i], runs[i + 1], runs[i + 2]
                a, b = max(a, x0), min(b, x1)
                if b > a:
                    tmp.blit(src, (a, y), (a + d, y, b - a, 1))

    def _cols(self, x0, x1, y0, y1, i0=0, i1=None) -> None:
        """stage = tmp shifted along each column, columns x0..x1, rows y0..y1 (of one column: only runs[i0:i1])."""
        g = self.glass
        if i0 == 0:
            area = pygame.Rect(x0, y0, x1 - x0, y1 - y0)
            self.stage.blit(self.tmp, area, area)
        if g.use_numpy:
            self._cols_np(x0, x1, y0, y1)
            return
        stage, tmp = self.stage, self.tmp
        for x in range(x0, x1):
            runs = g.col_runs[x]
            for i in range(i0, len(runs) if i1 is None else i1, 3):
                a, b, d = runs[i], runs[i + 1], runs[i + 2]
                a, b = max(a, y0), min(b, y1)
                if b > a:
                    stage.blit(tmp, (x, a), (x, a + d, 1, b - a))

    def _rows_np(self, y0, y1, x0, x1) -> None:
        g = self.glass
        src = pygame.surfarray.pixels2d(self.src)
        tmp = pygame.surfarray.pixels2d(self.tmp)
        tmp[x0:x1, y0:y1] = src[g.from_x[x0:x1, y0:y1], g.at_y[x0:x1, y0:y1]]
        del src, tmp

    def _cols_np(self, x0, x1, y0, y1) -> None:
        g = self.glass
        tmp = pygame.surfarray.pixels2d(self.tmp)
        stage = pygame.surfarray.pixels2d(self.stage)
        stage[x0:x1, y0:y1] = tmp[g.at_x[x0:x1, y0:y1], g.from_y[x0:x1, y0:y1]]
        del tmp, stage

    def _effects(self, cell: pygame.Rect, r: pygame.Rect) -> None:
        """next[cell & r] = the bent view with ghost, frost, blur, tint, fresnel, haze, shine and sheen. The cells are a fixed grid
        and each is worked on with the same halo round it, so a part re-baked comes out the same as a whole bake."""
        g = self.glass
        t = cell.clip(r)
        k = g.blur
        rb = _on_grid(cell, k) if g.soft_mult is not None else cell  # what the blur reads
        e = _on_grid(rb, g.frost_blur) if g.frost_in is not None else rb  # what the frost reads (all of e)
        eff = _plain(e.size)  # past the picture's edge it is black
        eff.fill((0, 0, 0))
        eff.blit(self.stage, (0, 0), e)
        mul, add = pygame.BLEND_RGB_MULT, pygame.BLEND_RGB_ADD
        if g.ghost_in is not None:
            ox, oy = g.ghost_offset
            gh = _plain(e.size)
            gh.fill((0, 0, 0))
            gh.blit(self.stage, (0, 0), e.move(-ox, -oy))
            gh.blit(g.ghost_in, (0, 0), e, special_flags=mul)
            eff.blit(g.ghost_keep, (0, 0), e, special_flags=mul)
            eff.blit(gh, (0, 0), special_flags=add)
        if g.frost_in is not None:
            fk = g.frost_blur
            fz = pygame.transform.smoothscale(pygame.transform.smoothscale(eff, (e.w // fk, e.h // fk)), e.size)
            fz.blit(g.frost_in, (0, 0), e, special_flags=mul)
            eff.blit(g.frost_keep, (0, 0), e, special_flags=mul)
            eff.blit(fz, (0, 0), special_flags=add)
        if g.soft_mult is not None:
            at = (rb.x - e.x, rb.y - e.y)
            part = eff.subsurface((at, rb.size))
            soft = pygame.transform.smoothscale(pygame.transform.smoothscale(part, (rb.w // k, rb.h // k)), rb.size)
            soft.blit(g.soft_mult, (0, 0), rb, special_flags=mul)
            eff.blit(g.sharp_mult, at, rb, special_flags=mul)
            eff.blit(soft, at, special_flags=add)
        elif g.mult is not None:
            eff.blit(g.mult, (0, 0), e, special_flags=mul)
        if self.add is not None:
            eff.blit(self.add, (0, 0), e, special_flags=add)
        self.next.blit(eff, t, t.move(-e.x, -e.y))


def _on_grid(r: pygame.Rect, q: int) -> pygame.Rect:
    """r grown by 2 steps of q each way, then out to whole steps of q from the picture's corner: what a blur by q
    (shrunk by q and grown back) reads to get r right, the same wherever r is."""
    x0, y0 = (r.x - 2 * q) // q * q, (r.y - 2 * q) // q * q
    x1, y1 = -(-(r.right + 2 * q) // q) * q, -(-(r.bottom + 2 * q) // q) * q
    return pygame.Rect(x0, y0, x1 - x0, y1 - y0)


def _forget_dimmed(surf) -> None:
    """The dimmed copies of surf (ontop.dimmed) are of its old pixels."""
    for key in [k for k in _ontop._DIMMED if k[0] == id(surf)]:
        del _ontop._DIMMED[key]


class Shown:
    """A Bake's view drawn on top of the look at a place (Painter.glass makes these)."""

    def __init__(self, bake: Bake, at, brightness: float = 1.0):
        self.bake, self.at, self.brightness = bake, pygame.Rect(at[0], at[1], *bake.glass.size), brightness

    def bounds(self) -> pygame.Rect:
        return pygame.Rect(self.at)

    def soft(self, s: pygame.Surface) -> None:
        s.blit(_ontop.dimmed(self.bake.surface, self.brightness), self.at)

    def gpu(self, screen) -> None:
        surf = self.bake.surface
        t = screen.texture_of(surf)
        for r in self.bake.take_changes():
            t.update(surf.subsurface(r), r)
        v = max(0, min(255, round(255 * self.brightness)))
        t.color = (v, v, v)
        t.draw(dstrect=self.at)
        t.color = (255, 255, 255)


# ---------------------------------------------------------------------- height maps ---
def slab(size, edge: int = 24, radius: int = 32, top: int = 200) -> pygame.Surface:
    """A height map of a flat slab with rounded corners and a bevelled edge: 0 outside, rising smoothly over `edge`
    pixels to `top` (0..255). Cover glass over a display, a clear cassette shell's rim."""
    w, h = size
    out = _plain(size)
    out.fill((0, 0, 0))
    steps = max(1, edge)
    for i in range(steps + 1):
        k = i / steps
        v = round(top * k * k * (3 - 2 * k))
        r = pygame.Rect(0, 0, w, h).inflate(-2 * i, -2 * i)
        if r.w <= 0 or r.h <= 0:
            break
        pygame.draw.rect(out, (v, v, v), r, border_radius=max(0, radius - i))
    return out


def dome(size, top: int = 255, base: int = 0) -> pygame.Surface:
    """A height map of a round bulge filling size (an ellipse): base at its edge, top in the middle. Its slope grows
    evenly from the middle out (a parabola), so the view through it is magnified evenly, like a lens. A CRT's bulge,
    a watch crystal, a lens."""
    w, h = size
    n = 96  # worked out per pixel at 96 x 96, then grown smoothly to size
    small = _plain((n, n))
    small.fill((0, 0, 0))
    for y in range(n):
        for x in range(n):
            r2 = ((x + 0.5) / n * 2 - 1) ** 2 + ((y + 0.5) / n * 2 - 1) ** 2
            if r2 <= 1:
                v = round(base + (top - base) * (1 - r2))
                small.set_at((x, y), (v, v, v))
    return pygame.transform.smoothscale(small, (max(1, w), max(1, h)))


def bands(size, angle: float = -30.0, width: int = 60, gap: int = 140, soft: float = 0.5, top: int = 255,
          seed: int = 1) -> pygame.Surface:
    """A sheen map: soft parallel bands of light across the face, at angle degrees from level (minus: rising to the
    right), about width pixels wide, gap pixels apart (varied a little by seed), soft 0..1 how gradual their edges
    are. For Glass(sheen=...)."""
    w, h = size
    rad = math.radians(angle)
    ux, uy = math.sin(-rad), math.cos(rad)  # across the bands (screen y is down)
    span = int(abs(w * ux) + abs(h * uy)) + 2
    lo = min(0.0, w * ux) + min(0.0, h * uy)
    rnd = random.Random(seed)
    line = [0.0] * span  # the light along a line across the bands
    at = rnd.uniform(0, gap)
    while at < span + width:
        bw = width * rnd.uniform(0.5, 1.2)
        v = top * rnd.uniform(0.4, 1.0)
        edge = max(1.0, bw * min(1.0, max(0.0, soft)) / 2)
        for i in range(max(0, int(at - bw / 2 - edge)), min(span, int(at + bw / 2 + edge) + 1)):
            d = abs(i - at) - bw / 2
            k = 1.0 if d <= -edge else 0.0 if d >= edge else 0.5 - 0.5 * math.sin(math.pi / 2 * d / edge)
            line[i] = max(line[i], v * k)
        at += gap * rnd.uniform(0.6, 1.4)
    n = 4  # worked out every 4 pixels, then grown smoothly to size
    sw, sh = max(1, -(-w // n)), max(1, -(-h // n))
    small = _plain((sw, sh))
    for y in range(sh):
        for x in range(sw):
            v = round(line[min(span - 1, max(0, int(x * n * ux + y * n * uy - lo)))])
            small.set_at((x, y), (v, v, v))
    out = pygame.transform.smoothscale(small, (sw * n, sh * n)).subsurface((0, 0, w, h)).copy()
    return out
