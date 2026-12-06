"""A live picture: a small picture that changes every frame (a device's screen streamed over USB, a camera, an
emulator) shown big, scaled up by a whole number with nearest pixels, on top of the look.

    live = LivePicture(device_screen)          # once: the app's kept surface, updated in place
    ...
    live.changed(rects)                        # each frame: the parts of the picture that changed (its own px)
    live.draw(p, pygame.Rect(152, 24, 720, 720))
    screen.show(p, changed=ui_rects)           # the live picture's box need not be in changed

It is a colour picture, so it keeps its true colours on top of the look (as p.picture() does) and the DIMMER dims
it as a backlight would. Unlike p.picture() it is made for pixels that change every frame:
- no copy of the whole picture and no picture cache entry per frame;
- software path: only the changed rects are scaled (and dimmed, before scaling: 1/k^2 of the pixels) into one kept
  big surface, and only those, plus what the look's partial finish wrote over the box, are put on the frame;
- GPU path: one kept texture, updated only in the changed rects (merged, as each upload has a fixed cost), dimmed
  by the texture's colour mod and scaled up by the GPU with nearest pixels.

The picture is shown opaque (alpha is ignored). The frame under its box is left dark, so no glow comes off it.
"""

from __future__ import annotations

import pygame

from . import areas
from .looks.base import blend_fill
from .style import BG

MAX_UPLOADS = 2  # GPU: more merged rects than this are sent as the one box round them all
MAX_PENDING = 64  # more changed rects than this waiting: redo the whole picture (cheaper than the bookkeeping)


def _add(pending, rects):
    """pending (None: nothing, True: all of it, or a list of rects) with more rects added (None: all of it)."""
    if rects is None or pending is True:
        return True
    out = (pending or []) + [pygame.Rect(r) for r in rects]
    return True if len(out) > MAX_PENDING else out


def scale_rect(r: pygame.Rect, k: int) -> pygame.Rect:
    return pygame.Rect(r.x * k, r.y * k, r.w * k, r.h * k)


def fit(size, box: pygame.Rect) -> tuple[int, pygame.Rect]:
    """The whole-number scale (at least 1) that fits a picture of this size in box, and where it goes, centred."""
    w, h = size
    k = max(1, min(box.w // w, box.h // h))
    return k, pygame.Rect(0, 0, w * k, h * k).move(box.x + (box.w - w * k) // 2, box.y + (box.h - h * k) // 2)


class LivePicture:
    """A kept picture whose pixels change in place, shown scaled up by a whole number. Make one per picture and
    keep it; call changed() with what changed and draw() every frame it shows."""

    def __init__(self, picture: pygame.Surface):
        self.picture = picture
        self._soft = True  # changes not yet in the big surface (software path)
        self._gpu = True  # changes not yet in the texture (GPU path)
        self._big = None  # the picture scaled up and dimmed (software path)
        self._big_key = None  # (k, light) the big surface was made for
        # this frame's changes, shared by every place it is drawn this frame: [painter frame, changes, worked
        # out, rects redone]
        self._batch = None
        self._tex = None  # the texture (GPU path) and the renderer it belongs to
        self._renderer = None
        self.uploads = 0  # texture uploads so far (to check merging)

    def changed(self, rects=None) -> None:
        """Parts of the picture changed in place: rects in the picture's own px, or None for all of it."""
        if rects is not None:
            rects = [pygame.Rect(r) for r in rects]  # once: both paths get them, even from a generator
        self._soft = _add(self._soft, rects)
        self._gpu = _add(self._gpu, rects)

    def place(self, box) -> tuple[int, pygame.Rect]:
        """The scale and where the picture goes in box (centred, a whole number of px a picture px)."""
        return fit(self.picture.get_size(), pygame.Rect(box))

    def draw(self, p, box) -> pygame.Rect:
        """Show the picture in box, as big as a whole-number scale lets it, centred, on top of the look. Returns
        where it goes."""
        k, at = self.place(box)
        frame = (id(p), getattr(p, "frames", 0))
        if self._batch is None or self._batch[0] != frame:
            self._batch = [frame, self._soft, False, []]  # the changes since the last frame, for every place
            self._soft = None
        p.over.append(Shown(self, k, at, p.look.light, self._batch))
        return at

    # ---- software path
    def _bring_big(self, k: int, light: float, like: pygame.Surface, batch) -> list[pygame.Rect] | None:
        """Bring the big surface up to date with a frame's changes (batch, see draw()). Returns the rects redone
        this frame (in the big surface's px), None for all; the same for every place it is drawn this frame."""
        size = (self.picture.get_width() * k, self.picture.get_height() * k)
        if self._big is None or self._big.get_size() != size or self._big_key != (k, light):
            self._big = pygame.Surface(size, 0, like)
            self._big_key = (k, light)
            batch[2], batch[1] = False, True
        if batch[2]:
            return batch[3]
        pending = batch[1]
        batch[2] = True
        batch[3] = self._scale(pending, k, light)
        return batch[3]

    def _scale(self, pending, k: int, light: float) -> list[pygame.Rect] | None:
        """Scale (and dim) the changed parts into the big surface. Returns the rects redone, None for all."""
        if not pending:
            return []
        bounds = self.picture.get_rect()
        rects = [bounds] if pending is True else areas.merge(areas.clipped(pending, bounds), tight=True)
        v = round(255 * light)
        # shown opaque: a picture with alpha or a colour key is added onto black (which copies its colours, its
        # alpha ignored, as on the GPU path) rather than blended
        clear = self.picture.get_alpha() is not None or self.picture.get_colorkey() is not None
        out = []
        for r in rects:
            small = pygame.Surface(r.size, 0, self._big)  # in the big surface's layout, so scale can write into it
            small.blit(self.picture, (0, 0), r, special_flags=pygame.BLEND_RGB_ADD if clear else 0)
            if v < 255:
                blend_fill(small, (v, v, v), pygame.BLEND_MULT)  # dimmed small: 1/k^2 of the pixels
            big = scale_rect(r, k)
            pygame.transform.scale(small, big.size, self._big.subsurface(big))
            out.append(big)
        return None if pending is True else out

    # ---- GPU path
    def texture(self, renderer):
        """The picture's texture on this renderer, with what changed sent to it (merged into few uploads)."""
        from . import gpu

        if self._tex is None or self._renderer is not renderer:
            self._tex = gpu.texture(renderer, self.picture.get_size(), smooth=False)
            self._renderer = renderer
            self._gpu = True
        pending, self._gpu = self._gpu, None
        if pending:
            for r in uploads(pending, self.picture.get_rect()):
                if r == self.picture.get_rect():
                    self._tex.update(self.picture)
                else:
                    self._tex.update(self.picture.subsurface(r), r)
                self.uploads += 1
        return self._tex

    def drop_texture(self) -> None:
        """Let go of the texture (Screen.close() calls this before the renderer goes); a later draw on the GPU
        path makes it again."""
        self._tex = None
        self._renderer = None
        self._gpu = True


def uploads(pending, bounds: pygame.Rect) -> list[pygame.Rect]:
    """The rects to send to a texture for these changes: merged, and one box round them all when that leaves more
    than MAX_UPLOADS (each upload costs about 1 ms on the Brick; a whole 240 x 240 picture is little more)."""
    if pending is True:
        return [pygame.Rect(bounds)]
    rects = areas.merge(areas.clipped(pending, bounds))
    if len(rects) > MAX_UPLOADS:
        rects = [rects[0].unionall(rects[1:])]
    return rects


class Shown:
    """A live picture on top of the look for one frame (in p.over)."""

    live = True

    def __init__(self, picture: LivePicture, k: int, at: pygame.Rect, light: float, batch=None):
        self.picture, self.k, self.at, self.light = picture, k, at, light
        self.batch = batch if batch is not None else [None, True, False, []]

    def bounds(self) -> pygame.Rect:
        return pygame.Rect(self.at)

    def same(self, other) -> bool:
        """Whether other shows the same live picture in the same place (so this frame covers it all again)."""
        return isinstance(other, Shown) and other.picture is self.picture and other.at == self.at

    def under(self, s: pygame.Surface, rects) -> None:
        """Before the look: the frame under the box left dark, so no glow comes off the picture. rects: the parts
        drawn this frame (None: the whole frame); only there, as elsewhere the frame is already finished."""
        if rects is None:
            s.fill(BG, self.at)
            return
        for r in rects:
            r = r.clip(self.at)
            if r.w and r.h:
                s.fill(BG, r)

    def soft(self, s: pygame.Surface) -> None:
        """All of it onto s (a whole frame, or into the frame under a box: Painter.darken)."""
        self.picture._bring_big(self.k, self.light, s, self.batch)
        s.blit(self.picture._big, self.at)

    def soft_parts(self, s: pygame.Surface, touched) -> list[pygame.Rect]:
        """Onto s only where it is needed: what changed in the picture, and where something else wrote over the
        box this frame (touched: rects, or None for all of the frame). Returns the rects it wrote."""
        redone = self.picture._bring_big(self.k, self.light, s, self.batch)
        if touched is None or redone is None:
            s.blit(self.picture._big, self.at)
            return [pygame.Rect(self.at)]
        parts = [r.move(self.at.topleft) for r in redone]
        for r in touched:
            r = r.clip(self.at)
            if r.w and r.h:
                parts.append(r)
        parts = areas.merge(parts, tight=True)
        for r in parts:
            s.blit(self.picture._big, r, r.move(-self.at.x, -self.at.y))
        return parts

    def gpu(self, screen) -> None:
        t = self.picture.texture(screen.renderer)
        kept = getattr(screen, "_live_textures", None)
        if kept is not None:
            kept.add(self.picture)  # so screen.close() frees it before the renderer
        v = max(0, min(255, round(255 * self.light)))
        t.blend_mode = 0  # opaque
        t.color = (v, v, v)
        t.draw(dstrect=self.at)
        t.color = (255, 255, 255)


__all__ = ["LivePicture", "MAX_UPLOADS", "Shown", "fit", "uploads"]
