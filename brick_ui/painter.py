"""The Painter: the drawing helpers every screen uses, and the one door colours go through to the look.

Text is placed by its top (fm1 style). For the tape deck's "by its middle", pass middle=True.
Every colour given to a Painter method goes through look.colour(), so a screen drawn with the Painter shows in any
look. Draw with p.line/p.lines/p.circle/p.rect/p.polygon, not pygame.draw, for the same reason.

End each frame with p.finish() (not look.finish()): it lays the look over the frame, then puts the colour pictures
on top in their true colours. A look only does what its real display could do, so a colour
picture is never forced through it: by default p.picture() keeps it out of the look, like a printed label in front
of the display. p.picture(..., in_look=True) draws it as part of the display instead (grey or tinted, with the
look's texture). p.keep(rect) keeps a part already drawn out of the look in the same way.
"""

from __future__ import annotations

import pygame

from . import areas
from . import glass as _glass
from . import looks as _looks
from . import ontop as _ontop
from .fonts import Letters
from .style import (AMBER, BG, BODY, BIG, DIM, FOOT, FOOT_RULE, H, INK, LEFT, LINE, RIGHT, RULE_W, SHADE_ALPHA,
                    SMALL, TITLE_BAR, TITLE_RULE, TITLE_Y, W)

BUTTON_NAMES = {"l1": "L1", "r1": "R1", "l2": "L2", "r2": "R2", "start": "START", "select": "SELECT",
                "dpad": "D-PAD", "a": "A", "b": "B", "x": "X", "y": "Y", "logo": "logo"}


class Painter:
    def __init__(self, surface: pygame.Surface, look: _looks.Look | None = None, partial: bool = False):
        self.s = surface
        self.look = look or _looks.Look()
        self._text: dict = {}
        self.over: list = []  # (surface, where): true-colour pictures put on top by finish()
        self.kept: list = []  # rects of the frame kept out of the look by finish()
        self._under: list = []  # (what was under, where) for each thing put on top in the last frame
        self._finished_by = None  # the look the last frame was finished with
        self._raw = None  # the frame as drawn, for a look of the app's own on partial frames
        # partial frames in use: whole frames then keep the frame as drawn too (one copy, 3.6 ms on the Brick), so
        # a partial frame can follow. Pass partial=True if the app will pass changed=; the first finish(changed)
        # sets it too, but that first partial frame must have been drawn whole.
        self.partial = partial
        self.small, self.body, self.big = Letters(SMALL), Letters(BODY), Letters(BIG)

    def font(self, size: int) -> Letters:
        """The letters at a pixel size: 2, 3 and 4 are kept; others are made."""
        return {SMALL: self.small, BODY: self.body, BIG: self.big}.get(size) or Letters(size)

    def letters(self, font: Letters | int | None) -> Letters:
        """The letters at a size (or as given), as this look draws them: on its dot grid, if it has one."""
        font = self.font(font) if isinstance(font, int) else (font or self.body)
        return font.on(self.look.snap) if isinstance(font, Letters) else font

    def c(self, colour) -> tuple:
        """The colour as the look shows it."""
        return self.look.colour(colour)

    # ---- text
    def render(self, text: str, font: Letters, colour) -> pygame.Surface:
        shown = self.c(colour)
        key = (text, font.scale, getattr(font, "grid", 1), shown)
        surf = self._text.get(key)
        if surf is None:
            if len(self._text) > 2000:
                self._text.clear()
            surf = self._text[key] = font.render(text, shown)
        return surf

    def text(self, x: int, y: int, text: str, font: Letters | int | None = None, colour=INK, right: bool = False,
             centre: bool = False, middle: bool = False) -> int:
        """Draws text with its top at y (or its middle, with middle=True). Returns its width."""
        if not text:
            return 0
        font = self.letters(font)
        surf = self.render(text, font, colour)
        if right:
            x -= surf.get_width()
        elif centre:
            x -= surf.get_width() // 2
        if middle:
            y -= surf.get_height() // 2
        snap = self.look.snap
        if snap > 1:  # on the dot grid, so each letter pixel lands on dots
            x, y = round(x / snap) * snap, round(y / snap) * snap
        self.s.blit(surf, (x, y))
        return surf.get_width()

    def width(self, text: str, font: Letters | int | None = None) -> int:
        font = self.letters(font)
        return font.size(text)[0]

    def fit(self, text: str, width: int, font: Letters | int | None = None) -> str:
        """Cut with "..." to fit, never squeezed."""
        font = self.letters(font)
        if font.size(text)[0] <= width:
            return text
        low, high = 0, len(text)
        while low < high:
            mid = (low + high + 1) // 2
            if font.size(text[:mid].rstrip() + "...")[0] <= width:
                low = mid
            else:
                high = mid - 1
        return text[:low].rstrip() + "..."

    def wrap(self, text: str, width: int, font: Letters | int | None = None) -> list[str]:
        """Lines no wider than width; a word too long for a line is broken."""
        font = self.letters(font)
        out = []
        for para in text.split("\n"):
            line = ""
            for word in para.split(" "):
                trial = (line + " " + word).strip()
                if font.size(trial)[0] <= width:
                    line = trial
                    continue
                if line:
                    out.append(line)
                line = word
                while font.size(line)[0] > width and len(line) > 1:
                    cut = len(line) - 1
                    while cut > 1 and font.size(line[:cut])[0] > width:
                        cut -= 1
                    out.append(line[:cut])
                    line = line[cut:]
            out.append(line)
        return out

    def lines_cut(self, text: str, width: int, font: Letters | int | None, most: int) -> list[str]:
        """text wrapped to width, at most `most` lines; the last ends in "..." when there was more."""
        lines = self.wrap(text, width, font)
        if len(lines) > most:
            lines = lines[:most]
            if lines:
                lines[-1] = self.fit(lines[-1] + " ...", width, font)
        return lines

    # ---- lines and shapes, through the look
    def fill(self, colour=BG) -> None:
        self.s.fill(self.c(colour))

    def rect(self, colour, rect, width: int = 0) -> None:
        pygame.draw.rect(self.s, self.c(colour), pygame.Rect(rect), width)

    def line(self, colour, a, b, width: int = 2) -> None:
        pygame.draw.line(self.s, self.c(colour), a, b, width)

    def lines(self, colour, points, width: int = 2, closed: bool = False) -> None:
        pygame.draw.lines(self.s, self.c(colour), closed, points, width)

    def circle(self, colour, centre, radius: int, width: int = 0) -> None:
        pygame.draw.circle(self.s, self.c(colour), centre, radius, width)

    def polygon(self, colour, points, width: int = 0) -> None:
        pygame.draw.polygon(self.s, self.c(colour), points, width)

    def ghost_polygon(self, points) -> None:
        """An unlit segment in the look's ghost grey (the look dims it with the DIMMER)."""
        pygame.draw.polygon(self.s, self.look.ghost, points)

    def rule(self, y: int, x0: int = LEFT, x1: int = RIGHT) -> None:
        self.line(LINE, (x0, y), (x1, y), RULE_W)

    def box(self, rect, edge=AMBER) -> None:
        """A black box with a 2 px edge (amber by default)."""
        self.rect(BG, rect)
        self.rect(edge, rect, 2)

    def darken(self) -> None:
        """For a box over the screen: what is behind goes dark. Pictures waiting to go on top go into the frame
        first (behind the shade, so a box drawn next covers them)."""
        for thing in self.over:
            thing.soft(self.s)
        self.over.clear()
        self.kept.clear()
        shade = pygame.Surface(self.s.get_size(), pygame.SRCALPHA)
        shade.fill((0, 0, 0, SHADE_ALPHA))
        self.s.blit(shade, (0, 0))

    def picture(self, img, box: pygame.Rect, in_look: bool = False) -> pygame.Rect:
        """A PIL image or pygame surface, fitted in box and centred there. Returns where it goes.

        By default it keeps its true colours: the frame under it is left dark (so no glow comes off it) and the
        picture goes on top after the look, in p.finish(); the DIMMER still dims it, as a backlight would. The
        tape deck's real tape under VFD is this. in_look=True draws it into the
        frame as part of the display, so the look shows it its own way."""
        box = pygame.Rect(box)
        if in_look:
            surf = picture_surface(img, box.w, box.h, self.look)
            at = surf.get_rect(center=box.center)
            self.s.blit(surf, at)
            return at
        surf = picture_surface(img, box.w, box.h, _looks.Look(self.look.dimmer))
        at = surf.get_rect(center=box.center)
        self.s.fill(BG, at)
        self.over.append(_ontop.Picture(surf, at))
        return at

    def warp(self, picture: pygame.Surface, rows, brightness: float = 1.0) -> None:
        """A picture as a flat card turned in 3D, on top of the look: rows of (src_y0, src_y1, dst_x0, dst_x1,
        dst_y0, dst_y1), one horizontal strip each (see ontop.py). brightness 0..1 dims the whole card. Pass the
        same surface each frame (it is kept on the GPU); for new pixels pass a new surface."""
        self.over.append(_ontop.Warp(picture, rows, brightness * self.look.light))

    def quad(self, points, colour) -> None:
        """A flat convex 4-point shape in one colour, on top of the look (a card's thickness edge)."""
        f = self.look.light
        self.over.append(_ontop.Quad(points, tuple(round(c * f) for c in colour[:3])))

    def shadow(self, points, softness: float = 24, darkness: float = 0.5) -> None:
        """A soft dark patch over the box round these points, on top of the look, under what is drawn next."""
        self.over.append(_ontop.Shadow(points, softness, darkness))

    def glass(self, bake, at, ms: float | None = None) -> None:
        """The view through a glass.Bake (what is behind, bent by thick glass or plastic) on top of the look, its
        top left at `at`. ms: bake for up to that many ms first (bake.work), so a bake moves on while it is shown.
        The DIMMER dims it like the other pictures on top."""
        if ms:
            bake.work(ms)
        self.over.append(_glass.Shown(bake, at, self.look.light))

    def keep(self, rect) -> None:
        """Keep this part of the frame (already drawn) out of the look: finish() puts it back as drawn."""
        self.kept.append(pygame.Rect(rect).clip(self.s.get_rect()))

    def finish(self, changed=None) -> None:
        """End the frame: the look laid over it, then the kept parts and the true-colour pictures on top. Call it
        once per frame, before pygame.display.flip().

        changed: the rects drawn since the last frame, when the app knows them; the look then redoes only what
        they affect (VFD and dot-matrix cost about what plain costs when little changes). Every pixel of each
        changed rect must have been drawn; outside them, leave the frame as the last finish left it. Things on top
        (picture, warp, quad, shadow, keep) are added again every frame they show, as on the GPU path: last
        frame's are taken off first. None (the default): the whole frame was drawn."""
        s = self.s
        rects = None if changed is None else areas.clipped(changed, s.get_rect())
        if changed is not None:
            self.partial = True
        if rects is not None:
            for under, at in reversed(self._under):  # take last frame's things on top off again
                for piece in areas.minus(at, rects):
                    s.blit(under, piece, piece.move(-at.x, -at.y))
        self._under = []
        look = self.look
        if rects is not None and self._finished_by is not None and look is not self._finished_by:
            old = self._finished_by  # a new look: start it from the frame as drawn, all of it
            raw = old.raw() if _takes_changed(old) else self._raw  # an app's own look: the Painter kept it
            if raw is not None and raw.get_size() == s.get_size():
                for r in rects:
                    raw.blit(s, r, r)
                s.blit(raw, (0, 0))
            rects = None
        self._finished_by = look
        kept = [(s.subsurface(r).copy(), r) for r in self.kept if r.w and r.h]
        if rects is not None and _takes_changed(look):
            look.finish(s, rects)
            raw = look.raw()
            if raw is not None:  # a kept part may be outside the rects, where s is already finished
                kept = [(raw.subsurface(r).copy(), r) for _surf, r in kept]
        elif _takes_changed(look):
            look.finish(s, [s.get_rect()] if self.partial else None)
        else:
            # a look of the app's own that only takes the whole frame: keep the frame as drawn, so a partial
            # frame is put back to as drawn (outside the rects it was finished) before the look goes over it
            raw = self._raw
            if rects is not None and raw is not None and raw.get_size() == s.get_size():
                for r in rects:
                    raw.blit(s, r, r)
                s.blit(raw, (0, 0))
                if self.kept:
                    kept = [(raw.subsurface(r).copy(), r) for _surf, r in kept]
            elif not self.partial:
                self._raw = None
            elif raw is None or raw.get_size() != s.get_size():
                self._raw = s.copy()
            else:
                raw.blit(s, (0, 0))
            look.finish(s)
        for surf, at in kept:
            self._under.append((s.subsurface(at).copy(), at))
            s.blit(surf, at)
        bounds = s.get_rect()
        for thing in self.over:
            at = thing.bounds().clip(bounds)
            if at.w and at.h:
                self._under.append((s.subsurface(at).copy(), at))
            thing.soft(s)
        self.over.clear()
        self.kept.clear()

    # ---- the frame every screen shares
    def title(self, title: str, colour=AMBER, right: str = "", room: int | None = None) -> None:
        """The title: amber, size 3, a 4 px bar under the word, a rule under it all. `right` in small DIM on the
        right."""
        if room is None:
            room = RIGHT - LEFT - (self.width(right, self.small) + 30 if right else 0)
        title = self.fit(title, room, self.body)
        w = self.text(LEFT, TITLE_Y, title, self.body, colour)
        self.rect(colour, (LEFT, TITLE_BAR, w, 4))
        self.rule(TITLE_RULE)
        if right:
            self.text(RIGHT, TITLE_Y + 4, right, self.small, DIM, right=True)

    def header(self, title: str, colour=AMBER, right: str = "", step: int | None = None,
               trail=("Download", "Check", "Install")) -> None:
        """A cleared screen and its title. With step: a trail (Download > Check > Install) on the right showing
        where this is."""
        self.fill(BG)
        if step is None:
            self.title(title, colour, right)
            return
        self.title(title, colour, room=RIGHT - LEFT - (trail_width(self, trail) + 40))
        steps(self, trail, step)

    def logo(self, x: int, y: int, colour=INK) -> int:
        """The mark on the Brick's menu button: three small circles, middle at y. Returns its width."""
        for dx, dy in ((9, -5), (4, 4), (14, 4)):
            self.circle(colour, (x + dx, y + dy), 4, 2)
        return 18

    def footer(self, hints) -> None:
        """Button hints after a rule: the button in white, what it does in DIM. "hold:a" is "HOLD A"; "logo"
        draws the logo mark; an empty button shows the words alone."""
        self.rule(FOOT_RULE)
        parts = []  # (button name or "logo", what, width of the button part, width of the words)
        for button, what in hints:
            key = button.replace("hold:", "")
            if key == "logo":
                parts.append(("logo", what, 18 + 12, self.width(what, self.small)))
                continue
            name = BUTTON_NAMES.get(key, key.upper())
            if button.startswith("hold:"):
                name = "HOLD " + name
            parts.append((name, what, self.width(name, self.small) + 12 if name else 0, self.width(what, self.small)))
        # all of them with the usual gap if they fit, else a tighter gap, else as many as fit (never one cut off)
        gap = 26
        if LEFT + sum(b + w for _n, _w, b, w in parts) + gap * (len(parts) - 1) > RIGHT:
            gap = 16
        x = LEFT
        for name, what, bw, ww in parts:
            if x + bw + ww > RIGHT:
                break
            if name == "logo":
                self.logo(x, FOOT)
            elif name:
                self.text(x, FOOT, name, self.small, INK, middle=True)
            x += bw
            self.text(x, FOOT, what, self.small, DIM, middle=True)
            x += ww + gap

    def scrollbar(self, x: int, y: int, height: int, top: int, shown: int, total: int) -> None:
        if total > shown:
            self.line(LINE, (x + 2, y), (x + 2, y + height), 2)
            self.rect(AMBER, (x, y + height * top // total, 6, max(12, height * shown // total)))


def trail_width(p: Painter, trail) -> int:
    return sum(p.width(w, p.small) for w in trail) + 34 * (len(trail) - 1)


def steps(p: Painter, trail, step: int) -> None:
    """The step trail on the title line: where this is in a run of steps, the current one amber and underlined."""
    x = RIGHT
    for n in range(len(trail) - 1, -1, -1):
        word = trail[n]
        x -= p.width(word, p.small)
        now = n == step
        p.text(x, TITLE_Y + 4, word, p.small, AMBER if now else DIM)
        if now:
            p.rect(AMBER, (x, TITLE_BAR - 2, p.width(word, p.small), 3))
        if n:
            x -= 34
            p.text(x + 11, TITLE_Y + 4, ">", p.small, LINE)


_PICTURES: dict = {}


_TAKES: dict = {}


def _takes_changed(look) -> bool:
    """Whether a look's finish() takes changed rects (a look of the app's own may only take the frame)."""
    cls = type(look)
    if cls not in _TAKES:
        import inspect

        try:
            _TAKES[cls] = "changed" in inspect.signature(look.finish).parameters
        except (TypeError, ValueError):
            _TAKES[cls] = False
    return _TAKES[cls]


def forget_picture(img=None) -> None:
    """Pictures are kept by the object, so one redrawn in place (a reused buffer) shows its old content until it
    is forgotten. forget_picture(img) drops it; forget_picture() drops them all."""
    if img is None:
        _PICTURES.clear()
        return
    for key in [k for k, kept in _PICTURES.items() if kept[0] is img]:
        del _PICTURES[key]


def ready(surf: pygame.Surface) -> pygame.Surface:
    """A surface in a layout quick to draw: convert_alpha() (or convert()) when a display mode is set. On the GPU
    path there is none (convert() would fail), so it is made 32-bit ARGB, the frame's own layout."""
    alpha = surf.get_alpha() is not None or surf.get_flags() & pygame.SRCALPHA
    if pygame.display.get_init() and pygame.display.get_surface() is not None:
        return surf.convert_alpha() if alpha else surf.convert()
    return surf.convert(pygame.Surface((1, 1), pygame.SRCALPHA, 32))


def picture_surface(img, w: int, h: int, look: _looks.Look | None = None) -> pygame.Surface:
    """A PIL image or pygame surface as a surface no bigger than w x h, in the look, kept for the next frame."""
    look = look or _looks.Look()
    key = (id(img), w, h, look.name, look.dimmer, look.preset.name)
    kept = _PICTURES.get(key)
    if kept is None or kept[0] is not img:  # the image itself is kept too, so its id can't be reused
        if len(_PICTURES) > 64:
            _PICTURES.clear()
        if isinstance(img, pygame.Surface):
            iw, ih = img.get_size()
            scale = min(w / iw, h / ih)
            size = (max(1, int(iw * scale)), max(1, int(ih * scale)))
            small = pygame.transform.smoothscale(ready(img) if img.get_alpha() else img, size) \
                if size != (iw, ih) else img
            surf = look.surface(small)
        else:
            scale = min(w / img.width, h / img.height)
            size = (max(1, int(img.width * scale)), max(1, int(img.height * scale)))
            small = img.resize(size) if size != img.size else img
            small = look.picture(small.convert("RGB"))
            surf = pygame.image.fromstring(small.tobytes(), small.size, "RGB")
        kept = _PICTURES[key] = (img, surf)
    return kept[1]


__all__ = ["BUTTON_NAMES", "H", "Painter", "W", "forget_picture", "picture_surface", "ready", "steps",
           "trail_width"]
