"""Finishing a frame on the GPU: the looks' mesh, glow and dots done by SDL's renderer instead of the CPU.

Screens still draw with the Painter into an ordinary pygame Surface (that part is cheap). Then, instead of
look.finish() working on that Surface with blits and smoothscale, the frame is sent to the GPU once as a texture
and each look's finish is a handful of texture draws with blend modes:
- plain: the frame as it is.
- vfd: the frame times the mesh (MOD), plus a glow made by halving the frame on the GPU (each halving averages
  2 x 2 pixels, so it is a true blur) to 1/8 and 1/32 of the size and growing them back smoothly (ADD), plus the
  glass and the wires.
- dotmatrix: the frame shrunk to the dot grid by nearest pixels (one pixel a dot, from its middle), drawn back at
  full size with nearest pixels in the dot colours, times the backlight and the dot mask (MOD), plus the gaps.

Only SDL's own renderer is used (pygame._sdl2.video), never anything Brick-specific, so it works wherever SDL has
a renderer: GLES2 on the Brick and other handhelds, OpenGL, Metal or Direct3D on a desktop, and SDL's software
renderer as a last resort. Screen (screen.py) picks it at start and falls back to the plain software path.
"""

from __future__ import annotations

import os

import pygame
from pygame._sdl2 import video

# SDL blend modes
NONE, BLEND, ADD, MOD = 0, 1, 2, 4


def texture(renderer, size, target: bool = False, smooth: bool = True, streaming: bool = False, depth: int = 0):
    """A texture, sampled smoothly (linear) or by nearest pixels when it is drawn at another size. depth=32 makes
    it ARGB8888, the same layout as a pygame SRCALPHA surface, so update() is a plain copy (on the Brick 2.9 ms
    for a whole 1024 x 768 frame, against 10.6 ms when SDL has to convert the pixels)."""
    old = os.environ.get("SDL_RENDER_SCALE_QUALITY")
    os.environ["SDL_RENDER_SCALE_QUALITY"] = "1" if smooth else "0"
    try:
        return video.Texture(renderer, size, depth=depth, target=target, streaming=streaming and not target)
    finally:
        if old is None:
            del os.environ["SDL_RENDER_SCALE_QUALITY"]
        else:
            os.environ["SDL_RENDER_SCALE_QUALITY"] = old


def from_surface(renderer, surf: pygame.Surface, smooth: bool = True):
    t = texture(renderer, surf.get_size(), smooth=smooth)
    t.update(surf)
    return t


class Finish:
    """How a look is finished on the GPU. Made per look and screen size; remade when the look's COLOUR changes."""

    def __init__(self, renderer, look, size):
        self.r = renderer
        self.look = look
        self.size = size
        self.key = self._key()

    def _key(self):
        return (self.look.name, self.look.preset, self.look.dimmer)

    def stale(self, look, size) -> bool:
        return look is not self.look or size != self.size or self._key() != self.key

    def draw(self, frame) -> None:
        """Draw the finished frame onto the renderer's target (the screen)."""
        self.r.target = None
        frame.blend_mode = NONE
        frame.draw()


def _halve(r, src, dst) -> None:
    """dst (target, half of src's size) = src averaged 2 x 2."""
    r.target = dst
    src.blend_mode = NONE
    src.draw(dstrect=(0, 0, dst.width, dst.height))


class VfdFinish(Finish):
    def __init__(self, renderer, look, size):
        super().__init__(renderer, look, size)
        from .looks import vfd

        w, h = size
        self.v = vfd
        mesh, self.mean = vfd.mesh_for(w, h, look.mesh_name)
        self.mesh = from_surface(renderer, mesh, smooth=False)
        self.mesh.blend_mode = MOD
        self.steps = []  # halvings: 1/2, 1/4, 1/8 (near), 1/16, 1/32 (far)
        sw, sh = w, h
        for _ in range(5):
            sw, sh = max(1, sw // 2), max(1, sh // 2)
            self.steps.append(texture(renderer, (sw, sh), target=True))
        glass = vfd.glass_surface(max(1, w // vfd.NEAR_SHRINK), max(1, h // vfd.NEAR_SHRINK), look.glass_colour())
        self.glass = from_surface(renderer, glass)
        self.glass.blend_mode = ADD
        # the grid wires as one texture each way (two draws a frame, not two per wire): white where nothing is
        # taken, dimmed on a wire (MOD); black but for the wire's own light (ADD)
        keep = round(255 * (1 - vfd.WIRE_DIM))
        dim, glowing = pygame.Surface((w, h)), pygame.Surface((w, h))
        dim.fill((255, 255, 255))
        glowing.fill((0, 0, 0))
        for y in range(vfd.WIRE_FIRST, h, vfd.WIRE_STEP):
            dim.fill((keep,) * 3, (0, y, w, 1))
            glowing.fill((look.wire_light(),) * 3, (0, y, w, 1))
        self.wire_dim = from_surface(renderer, dim, smooth=False)
        self.wire_dim.blend_mode = MOD
        self.wire_glow = from_surface(renderer, glowing, smooth=False)
        self.wire_glow.blend_mode = ADD
        self.frames = 0
        self.seen = None  # look.changes when the glow was last made

    def draw(self, frame) -> None:
        r, v = self.r, self.v
        # the glow is redone every GLOW_EVERY frames, or at once after look.changed(), as on the CPU
        if self.frames % v.GLOW_EVERY == 0 or self.seen != self.look.changes:
            src = frame
            for step in self.steps:
                _halve(r, src, step)
                src = step
            self.seen = self.look.changes
        self.frames += 1
        near, far = self.steps[2], self.steps[4]
        r.target = None
        frame.blend_mode = NONE
        frame.draw()
        self.mesh.draw()
        # the glow comes from the light after the mesh, so it is scaled by the mesh's mean
        for t, k in ((near, v.NEAR_GLOW), (far, v.FAR_GLOW)):
            c = max(0, min(255, round(255 * k * self.mean)))
            t.blend_mode = ADD
            t.color = (c, c, c)
            t.draw()
            t.color = (255, 255, 255)
        self.glass.draw()
        self.wire_dim.draw()
        self.wire_glow.draw()


class DotFinish(Finish):
    def __init__(self, renderer, look, size):
        super().__init__(renderer, look, size)
        from .looks import dotmatrix as dm

        w, h = size
        self.dm = dm
        dw, dh = look.grid(size)
        self.area = (0, 0, dw * look.pitch, dh * look.pitch)
        # one pixel a dot, taken from the middle of each dot (nearest pixels, as on the CPU)
        self.dots = texture(renderer, (dw, dh), target=True, smooth=False)
        self.mask = from_surface(renderer, dm.mask_for(dw * look.pitch, dh * look.pitch, pitch=look.pitch),
                                 smooth=False)
        self.mask.blend_mode = MOD
        self.gaps = from_surface(renderer, dm.mask_for(dw * look.pitch, dh * look.pitch, gap=True,
                                                       pitch=look.pitch), smooth=False)
        self.gaps.blend_mode = ADD
        self.back = from_surface(renderer, dm.backlight(dw, dh))
        self.back.blend_mode = MOD

    def _key(self):
        return (self.look.name, self.look.preset, self.look.dimmer, self.look.pitch)

    def draw(self, frame) -> None:
        r, look, dm = self.r, self.look, self.dm
        r.target = self.dots
        frame.blend_mode = NONE
        frame.draw(srcrect=self.area, dstrect=(0, 0, self.dots.width, self.dots.height))
        r.target = None
        lit, off = dm.mid(look.preset.lit), dm.mid(look.preset.gap)
        f = look.bright()
        r.draw_blend_mode = NONE
        r.draw_color = tuple(round(c * f) for c in look.preset.gap) + (255,)
        r.clear()  # the edge past the last whole dot is gap
        r.draw_color = tuple(off) + (255,)  # off; unlit is drawn a little above it (DotMatrix.unlit_drawn)
        r.fill_rect(self.area)
        self.dots.blend_mode = ADD
        self.dots.color = tuple(max(0, c - o) for c, o in zip(lit, off))
        self.dots.draw(dstrect=self.area)
        self.dots.color = (255, 255, 255)
        v = round(255 * f)
        self.back.color = (v, v, v)
        self.back.draw(dstrect=self.area)
        self.mask.draw(dstrect=self.area)
        gap = tuple(round(c * f) for c in look.preset.gap)
        if any(gap):
            self.gaps.color = gap
            self.gaps.draw(dstrect=self.area)


FINISHES = {"plain": Finish, "vfd": VfdFinish, "dotmatrix": DotFinish}


def on_gpu(look) -> bool:
    """Whether the look has a GPU finish here. Any other look (one an app made itself) is finished on the CPU by
    its own finish(), then shown as it is, so it looks the same on both paths."""
    from .looks import DotMatrix, Look, Vfd

    return look.name in FINISHES and type(look) is {"plain": Look, "vfd": Vfd, "dotmatrix": DotMatrix}[look.name]


def finish_for(renderer, look, size) -> Finish:
    return FINISHES[look.name](renderer, look, size) if on_gpu(look) else Finish(renderer, look, size)
