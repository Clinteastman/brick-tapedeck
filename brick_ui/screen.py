"""The screen an app draws to: opened once, it picks the GPU or the software path, and shows each frame.

    screen = Screen.open()                 # full screen on the device, a window on a desktop
    p = Painter(screen.surface, look)
    ... draw ...
    screen.show(p)                         # the look finished (GPU or CPU), pictures on top, shown

- "gpu": SDL's renderer (GLES2 on the Brick). The frame is drawn on the CPU as always, sent to the GPU as one
  texture, and the look's mesh, glow and dots are done there (gpu.py). present() waits for the screen's refresh
  (vsync), so frames are never torn and never faster than the screen.
- "software": today's path: look.finish() on the CPU, then pygame.display.flip().
- "auto" (default): the GPU path if SDL gives an accelerated renderer, else software. BRICK_UI_RENDER=gpu or
  software forces one.

The app always draws at its own size (by default 1024 x 768, the Brick's). On a screen of another size the frame
is scaled to fit, keeping its shape, with black bars if the shape differs (GPU: by the renderer, free; software:
one smoothscale a frame).
"""

from __future__ import annotations

import os
import time
import weakref

import pygame

from .smooth import smoothscale
from .style import H, W

MODES = ("auto", "gpu", "software")


def refresh_rate() -> int:
    """The screen's refresh rate in Hz (60 when SDL does not say)."""
    try:
        rates = pygame.display.get_desktop_refresh_rates()
    except (AttributeError, pygame.error):
        rates = []
    return next((r for r in rates if r and r > 0), 60)


class Screen:
    def __init__(self):
        self.mode = "software"
        self.size = (W, H)
        self.surface: pygame.Surface | None = None
        self.window = None
        self.renderer = None
        self.frame = None
        self.finish = None
        self._pictures: dict = {}
        self._glow_owed = False  # changed="auto": a changed frame was shown, and its glow may be one made before it
        self._live: list = []  # the live pictures shown last frame (live.Shown)
        self._live_textures = weakref.WeakSet()  # LivePictures with a texture on this renderer (freed by close())
        self.real = None  # the display surface, software path at another size
        self.box = None  # where the frame goes on a screen of another size
        self.refresh = 0  # the screen's refresh rate in Hz on the GPU path (vsync), 0 when unknown
        self.shown_at = None  # time.monotonic() just after the last frame was shown (on the GPU path: at a vsync)
        self.ready_at = None  # time.monotonic() when the last frame was ready to show (before waiting for vsync)
        self.hold_until = None  # set by a Pacer: present() not before this time.monotonic(), so it hits its vsync

    @classmethod
    def open(cls, size=(W, H), mode: str | None = None, fullscreen: bool | None = None, title: str = "brick-ui"):
        """Open the display. mode: auto, gpu or software (default BRICK_UI_RENDER, else auto). fullscreen: by
        default on when no window manager is about (the device), else a window of the app's size."""
        mode = (mode or os.environ.get("BRICK_UI_RENDER") or "auto").lower()
        if mode not in MODES:
            mode = "auto"
        pygame.display.init()
        if fullscreen is None:
            fullscreen = os.environ.get("SDL_VIDEODRIVER", "") in ("kmsdrm", "") and not (
                os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY") or os.name == "nt"
                or os.uname().sysname == "Darwin")
        s = cls()
        s.size = tuple(size)
        if mode != "software":
            try:
                s._open_gpu(title, fullscreen, need_gpu=mode == "gpu")
                return s
            except Exception as e:  # no renderer, no GPU: fall back
                if mode == "gpu":
                    raise
                s.error = e
        s._open_software(fullscreen)
        return s

    def _open_gpu(self, title, fullscreen, need_gpu) -> None:
        from pygame._sdl2 import video

        from . import gpu

        if fullscreen:
            self.window = video.Window(title, size=self.size, fullscreen_desktop=True)
        else:
            self.window = video.Window(title, size=self.size)
        try:
            # auto takes only a real GPU; a forced gpu takes any SDL renderer (SDL's software one in tests)
            self.renderer = video.Renderer(self.window, accelerated=-1 if need_gpu else 1, vsync=True,
                                           target_texture=True)
        except Exception:
            if need_gpu:
                raise
            self.window.destroy()
            self.window = None
            raise
        self.renderer.logical_size = self.size  # scaled to fit, bars where the shape differs
        self.frame = gpu.texture(self.renderer, self.size, streaming=True, depth=32)
        # drawn in the texture's own pixel layout (ARGB), so sending it is a copy, not a conversion
        self.surface = pygame.Surface(self.size, pygame.SRCALPHA, 32)
        self.surface.fill((0, 0, 0, 255))
        self.mode = "gpu"
        self.refresh = refresh_rate()
        pygame.mouse.set_visible(False)

    def _open_software(self, fullscreen) -> None:
        flags = pygame.FULLSCREEN if fullscreen else 0
        real = pygame.display.set_mode((0, 0) if fullscreen else self.size, flags)
        if real.get_size() == self.size:
            self.surface = real
        else:
            self.real = real
            self.surface = pygame.Surface(self.size)
            rw, rh = real.get_size()
            k = min(rw / self.size[0], rh / self.size[1])
            box = pygame.Rect(0, 0, round(self.size[0] * k), round(self.size[1] * k))
            box.center = (rw // 2, rh // 2)
            self.box = box
        self.mode = "software"
        pygame.mouse.set_visible(False)

    def show(self, p, changed=None) -> bool:
        """Finish and show the frame the Painter p drew on self.surface. changed: the rects drawn since the last
        frame, if the app knows them; every pixel of each must have been drawn, and nothing outside them. GPU path:
        only those are sent (a strip of 100 rows costs 0.8 ms on the Brick against 2.9 ms for the whole frame).
        Software path: the look redoes only what they affect (p.finish(changed)). None: the whole frame.

        changed="auto": the app drew the whole frame, and the Painter finds what changed (p.finish("auto")). When
        nothing did, nothing is finished, sent or shown. Returns False then, True when a frame was shown."""
        auto = isinstance(changed, str)
        if self.mode == "software":
            if auto:
                if not p.finish(changed):
                    return False
            else:
                p.finish(changed)
            if self.real is not None:
                self.real.fill((0, 0, 0))
                smoothscale(self.surface, self.box.size, self.real.subsurface(self.box))
            pygame.display.flip()
            self.shown_at = time.monotonic()
            return True
        p._marks.clear()  # the frame is drawn: its chosen marks end here, as in Painter.finish()
        if auto:
            if changed != "auto":
                raise ValueError("changed is None, a list of rects or \"auto\", not %r" % changed)
            changed = p.auto(exact=False)  # the GPU does the look: only the changed bands are sent
            if changed is False:
                pending = {key for key, got in self._pictures.items() if got[2] is not None}
                if self._glow_owed:
                    # the GPU glow is redone every few frames: the first still frame after a change is shown once
                    # more with its glow made from it, so no glow of an older frame stays
                    p.look.changed()
                    self._glow_owed = False
                elif not any(id(getattr(thing, "surf", None)) in pending for thing in p.over):
                    p.over.clear()
                    p.kept.clear()
                    return False
                changed = []  # a picture on top was redrawn in place (changed()), or the glow is owed: show it
            else:
                self._glow_owed = True
        else:
            p.forget_auto()  # shown without "auto": the next "auto" frame starts whole
            self._glow_owed = False
        self.compose(p, changed)
        wait = (self.hold_until or 0) - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        self.ready_at = time.monotonic()
        self.renderer.present()
        self.shown_at = time.monotonic()
        return True

    def compose(self, p, changed=None) -> None:
        """The GPU part of show() without present(), for tests and screenshots."""
        from . import gpu

        kept = [(r, self.surface.subsurface(r).copy()) for r in p.kept if r.w and r.h]
        live = [thing for thing in p.over if getattr(thing, "live", False)]
        if changed is not None:
            changed = [pygame.Rect(r) for r in changed]
            for thing in live:  # new here: the frame under all of its box is sent (dark) once
                if not any(thing.same(old) for old in self._live):
                    changed.append(thing.bounds())
        for thing in live:  # the frame under a live picture drawn dark, so no glow comes off it
            thing.under(self.surface, changed)
        self._live = live
        if not gpu.on_gpu(p.look):
            p.look.finish(self.surface)  # a look of the app's own: its CPU finish, then the whole frame
            changed = None
        if changed is None:
            self.frame.update(self.surface)
        else:
            bounds = self.surface.get_rect()
            for rect in changed:
                rect = pygame.Rect(rect).clip(bounds)
                if rect.w and rect.h:
                    self.frame.update(self.surface.subsurface(rect), rect)
        if self.finish is None or self.finish.stale(p.look, self.size):
            self.finish = gpu.finish_for(self.renderer, p.look, self.size)
        self.finish.draw(self.frame)
        self.renderer.target = None
        for rect, surf in kept:
            self._picture(surf, False).draw(dstrect=rect)
        for thing in p.over:
            thing.gpu(self)
        p.frames = getattr(p, "frames", 0) + 1
        p.over.clear()
        p.kept.clear()

    def _picture(self, surf, keep: bool):
        """A texture of a picture: kept while the same surface comes again (pictures are cached surfaces)."""
        from . import gpu

        if not keep:
            t = gpu.from_surface(self.renderer, surf)
            t.blend_mode = gpu.BLEND
            return t
        got = self._pictures.get(id(surf))
        if got is None or got[0] is not surf:
            if len(self._pictures) > 64:
                self._pictures.clear()
            t = gpu.from_surface(self.renderer, surf)
            t.blend_mode = gpu.BLEND
            got = self._pictures[id(surf)] = [surf, t, None]
        elif got[2] is not None:
            self._upload(surf, got[1], got[2])
            got[2] = None
        return got[1]

    @staticmethod
    def _upload(surf, t, rects) -> None:
        """Send a kept picture's new pixels into its own texture: the whole of it, or only the rects (merged first,
        as each upload has a fixed cost: about 1 ms on the Brick)."""
        from . import areas

        if rects is True:
            t.update(surf)
            return
        for r in areas.merge(areas.clipped(rects, surf.get_rect())):  # clipped can make touching rects
            t.update(surf.subsurface(r), r)

    def ready(self, surf: pygame.Surface) -> pygame.Surface:
        """A loaded picture in a layout quick to draw on this screen. Use it instead of convert_alpha(), which
        fails on the GPU path (there is no display mode there)."""
        from .painter import ready

        return ready(surf)

    def texture_of(self, surf):
        """The GPU texture of a surface drawn on top of the look, kept while the same surface comes again."""
        return self._picture(surf, True)

    def changed(self, surf, rects=None) -> None:
        """A kept picture (texture_of, or anything put on top) whose pixels changed in place: the next time it is
        drawn its own texture is updated, only in rects (in the picture's own px) if given, else all of it. Much
        cheaper than forget(), which makes a new texture and sends every pixel. Safe to call on any path: on the
        software path, or for a picture not on the GPU yet, it does nothing."""
        got = self._pictures.get(id(surf))
        if got is None or got[0] is not surf:
            return
        if rects is None or got[2] is True:
            got[2] = True
        else:
            from . import areas

            got[2] = areas.merge((got[2] or []) + [pygame.Rect(r) for r in rects])

    def forget(self, surf=None) -> None:
        """Drop the kept texture of a surface (or all of them). For pixels changed in place, changed() is
        cheaper."""
        if surf is None:
            self._pictures.clear()
        else:
            self._pictures.pop(id(surf), None)

    def grab(self) -> pygame.Surface:
        """What is on the screen now, as a surface (GPU: read back; slow, for tests and screenshots)."""
        if self.mode == "gpu":
            return self.renderer.to_surface()
        return (self.real or self.surface).copy()

    def close(self) -> None:
        """Free the textures, then the renderer, then the window (in that order: SDL frees a renderer's textures
        with it, and a texture freed after that would crash)."""
        import gc

        self.finish = None
        self._pictures.clear()
        for picture in list(self._live_textures):  # live pictures' textures too, shown or not any more
            picture.drop_texture()
        self._live_textures = weakref.WeakSet()
        self._live = []
        self.frame = None
        self.renderer = None
        gc.collect()
        if self.window is not None:
            self.window.destroy()
            self.window = None
