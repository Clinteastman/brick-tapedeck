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
from . import pixelfont
from .smooth import smoothscale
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
        self.frames = 0  # frames finished (live pictures share one frame's changes between their placements)
        # changed="auto": the last frame as drawn (to find what changed), and as shown (for a look that rewrites
        # the frame: what to put back outside the changed parts), the look it was drawn in, and what was on top
        self._drawn = None
        self._shown = None
        self._drawn_for = None
        self._tops = None
        self._tops_seen = None
        self._sums = None
        self.moving = False  # changed="auto": the last frame changed so much it was finished whole, keeping nothing
        self._left_as_drawn = False  # the last frame was skipped by "auto": s holds the frame as drawn, unfinished
        self._live = []  # (picture, where) of each live picture on top in the last "auto" frame
        self._marks: list = []  # (rect, dark) of each chosen() mark this frame that changes the text inside it
        self.trace = None  # a list to record text and edges in (tests: no edge near text on a dot grid)
        self._show_next = False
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
    def render(self, text: str, font: Letters, colour, shown=None) -> pygame.Surface:
        shown = self.c(colour) if shown is None else shown
        key = (text, font.scale, getattr(font, "grid", 1), shown)
        surf = self._text.get(key)
        if surf is None:
            if len(self._text) > 2000:
                self._text.clear()
            surf = font.render(text, shown)
            if isinstance(font, Letters) and pixelfont.plain(text) is not None:  # pixel letters, not a fallback
                surf = _keyed(surf, shown)
            self._text[key] = surf
        return surf

    def text(self, x: int, y: int, text: str, font: Letters | int | None = None, colour=INK, right: bool = False,
             centre: bool = False, middle: bool = False, shown=None) -> int:
        """Draws text with its top at y (or its middle, with middle=True). Returns its width. shown: the colour as
        drawn, past the look (look.marked(..., True) for letters fully off on a lit dot-matrix bar)."""
        if not text:
            return 0
        font = self.letters(font)
        surf = self.render(text, font, colour, shown)
        if right:
            x -= surf.get_width()
        elif centre:
            x -= surf.get_width() // 2
        if middle:
            y -= surf.get_height() // 2
        snap = self.look.snap
        if snap > 1:  # on the dot grid, so each letter pixel lands on dots
            x, y = round(x / snap) * snap, round(y / snap) * snap
        if self._marks:
            at = pygame.Rect((x, y), surf.get_size())
            for i, (rect, dark) in enumerate(self._marks):
                if rect.colliderect(at):
                    shown = self.look.marked(self.c(colour), dark)
                    if shown != self.c(colour):
                        surf = self.render(text, font, colour, shown)
                    if dark:  # the bar grows to keep a dot of it round the letters
                        self._marks[i] = (self._grow_bar(rect, at.inflate(2 * snap, 2 * snap)), dark)
                    break
        if self.trace is not None:
            self.trace.append(("text", pygame.Rect((x, y), surf.get_size()), text))
        self.s.blit(surf, (x, y))
        return surf.get_width()

    # ---- the chosen row, item or key
    def chosen(self, rect, colour=AMBER, width: int = 2, rest=None, bar: bool = True) -> None:
        """Marks the chosen row, item or key: in most looks an edge in colour, width px (none with width 0). Draw
        it before what goes inside.

        The dot-matrix look draws no edge there (on the Brick it covered letters): rect is a fully lit bar with the
        text inside in dots fully off, grown to keep a dot round each line (mark "inverse", the default; bar=False
        for big parts with pictures, which are marked "bright"), or its text lights fully and the rest stays a step
        dimmer (mark "bright"). rest: the edge the parts not chosen
        get (a key's LINE box), drawn round this one too when the look draws no edge of its own. With bar=False
        the edge is drawn in colour instead, so a card or item row with nothing to light up still shows it is
        chosen.

        A mark lasts until p.fill(), p.box() or p.finish(). Clear the frame with p.fill(), not the surface's own
        fill(): a mark left from the last frame would draw the text under it as on the bar."""
        rect = pygame.Rect(rect)
        mark = self.look.mark
        if mark == "box":
            if width > 0:
                self.rect(colour, rect, width)
            return
        if mark == "inverse" and bar:
            rect = self._snapped(rect)
            self.s.fill(self.look.marked(self.c(INK), False), rect)  # fully lit
            self._marks.append((rect, True))
            return
        if not bar:  # a big part (a card, an item row) is marked by its edge lit in colour, a dot clear of its text
            self.rect(colour, rect, 2)
        elif rest is not None:  # a key keeps rest's edge
            self.rect(rest, rect, 2)
        self._marks.append((self._snapped(rect), False))

    def _grow_bar(self, bar: pygame.Rect, room: pygame.Rect) -> pygame.Rect:
        """The inverse bar grown to hold room too (a rectangle still): the new strips filled lit, what is on the bar
        already left as it is."""
        grown = bar.union(room)
        if grown != bar:
            lit = self.look.marked(self.c(INK), False)
            for strip in (pygame.Rect(grown.x, grown.y, grown.w, bar.y - grown.y),
                          pygame.Rect(grown.x, bar.bottom, grown.w, grown.bottom - bar.bottom),
                          pygame.Rect(grown.x, bar.y, bar.x - grown.x, bar.h),
                          pygame.Rect(bar.right, bar.y, grown.right - bar.right, bar.h)):
                if strip.w > 0 and strip.h > 0:
                    self.s.fill(lit, strip)
        return grown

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
    # On a dot grid (look.snap > 1) lines, boxes and rings are drawn as whole dots, as a dot-matrix display would:
    # the look takes one pixel from the middle of each dot, so a thin line between dots would show only in places.
    def fill(self, colour=BG) -> None:
        self._marks.clear()
        self.s.fill(self.c(colour))

    def rect(self, colour, rect, width: int = 0) -> None:
        rect = pygame.Rect(rect)
        if rect.w <= 0 or rect.h <= 0:
            return  # nothing to draw (a progress bar at 0%), on a dot grid too
        rect = self._snapped(rect)
        if self.look.snap > 1 and width > 0:
            width = self._thick(width) * self.look.snap
        if self.trace is not None:
            self.trace.append(("edge", rect, width) if width > 0 else ("fill", rect))
        pygame.draw.rect(self.s, self.c(colour), rect, width)

    def _snapped(self, rect: pygame.Rect) -> pygame.Rect:
        """rect on whole dots, on a dot grid (at least one dot each way); as it is otherwise."""
        n = self.look.snap
        if n <= 1:
            return rect
        x0, y0 = round(rect.x / n) * n, round(rect.y / n) * n
        x1, y1 = max(x0 + n, round(rect.right / n) * n), max(y0 + n, round(rect.bottom / n) * n)
        return pygame.Rect(x0, y0, x1 - x0, y1 - y0)

    def line(self, colour, a, b, width: int = 2) -> None:
        if self.trace is not None and (a[0] == b[0] or a[1] == b[1]):  # a rule or a box's side
            self.trace.append(("edge", pygame.Rect(min(a[0], b[0]), min(a[1], b[1]), abs(b[0] - a[0]) + 1,
                                                   abs(b[1] - a[1]) + 1), width))
        if self.look.snap > 1:
            self._dot_line(self.c(colour), a, b, self._thick(width))
            return
        pygame.draw.line(self.s, self.c(colour), a, b, width)

    def lines(self, colour, points, width: int = 2, closed: bool = False) -> None:
        if self.look.snap > 1:
            c, t = self.c(colour), self._thick(width)
            points = list(points)
            for a, b in zip(points, points[1:] + (points[:1] if closed else [])):
                self._dot_line(c, a, b, t)
            return
        pygame.draw.lines(self.s, self.c(colour), closed, points, width)

    def circle(self, colour, centre, radius: int, width: int = 0) -> None:
        n = self.look.snap
        if n > 1 and width > 0:
            self._dot_ring(self.c(colour), centre, radius, self._thick(width))
            return
        pygame.draw.circle(self.s, self.c(colour), centre, radius, width)

    def polygon(self, colour, points, width: int = 0) -> None:
        if self.look.snap > 1 and width > 0:
            self.lines(colour, points, width, closed=True)
            return
        pygame.draw.polygon(self.s, self.c(colour), points, width)

    # ---- on a dot grid
    def _thick(self, width: int) -> int:
        """A line width in px as whole dots: at least one."""
        return max(1, round(width / self.look.snap))

    def _dots(self, shown, cells, thick: int) -> None:
        """Light whole dots (cells, in dots), each thick dots square from its top left."""
        n = self.look.snap
        size = thick * n
        o = (thick - 1) // 2
        for cx, cy in cells:
            self.s.fill(shown, ((cx - o) * n, (cy - o) * n, size, size))

    def _dot_line(self, shown, a, b, thick: int) -> None:
        """A line of whole dots from the dot under a to the dot under b (Bresenham)."""
        n = self.look.snap
        x0, y0, x1, y1 = (int(v // n) for v in (a[0], a[1], b[0], b[1]))
        o = (thick - 1) // 2
        if y0 == y1 or x0 == x1:  # straight: one fill
            x, y = min(x0, x1) - o, min(y0, y1) - o
            self.s.fill(shown, (x * n, y * n, (abs(x1 - x0) + thick) * n, (abs(y1 - y0) + thick) * n))
            return
        dx, dy = abs(x1 - x0), -abs(y1 - y0)
        sx, sy = (1 if x1 > x0 else -1), (1 if y1 > y0 else -1)
        err, cells = dx + dy, []
        while True:
            cells.append((x0, y0))
            if x0 == x1 and y0 == y1:
                break
            e2 = 2 * err
            if e2 >= dy:
                err += dy
                x0 += sx
            if e2 <= dx:
                err += dx
                y0 += sy
        self._dots(shown, cells, thick)

    def _dot_ring(self, shown, centre, radius: float, thick: int) -> None:
        """A ring of whole dots round the dot under centre, radius in px (midpoint circle, in dots)."""
        n = self.look.snap
        cx, cy = int(centre[0] // n), int(centre[1] // n)
        cells = set()
        for k in range(thick):
            r = max(0, round(radius / n) - k)
            x, y, err = r, 0, 1 - r
            while x >= y:
                for px, py in ((x, y), (y, x), (-y, x), (-x, y), (-x, -y), (-y, -x), (y, -x), (x, -y)):
                    cells.add((cx + px, cy + py))
                y += 1
                if err < 0:
                    err += 2 * y + 1
                else:
                    x -= 1
                    err += 2 * (y - x) + 1
        self._dots(shown, cells, 1)

    def ghost_polygon(self, points) -> None:
        """An unlit segment in the look's ghost grey (the look dims it with the DIMMER)."""
        pygame.draw.polygon(self.s, self.look.ghost, points)

    def rule(self, y: int, x0: int = LEFT, x1: int = RIGHT) -> None:
        self.line(LINE, (x0, y), (x1, y), RULE_W)

    def box(self, rect, edge=AMBER) -> None:
        """A black box with a 2 px edge (amber by default)."""
        covered = self._snapped(pygame.Rect(rect))
        self._marks = [m for m in self._marks if not m[0].colliderect(covered)]  # a chosen row under it ends here
        self.rect(BG, rect)
        self.rect(edge, rect, 2)

    def darken(self) -> None:
        """For a box over the screen: what is behind goes dark. Pictures waiting to go on top go into the frame
        first (behind the shade, so a box drawn next covers them)."""
        for thing in self.over:
            thing.soft(self.s)
        self.over.clear()
        self.kept.clear()
        self._marks.clear()
        if self.trace is not None:
            self.trace.append(("darken", self.s.get_rect()))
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

    def changed_on_top(self) -> None:
        """For changed="auto": something on top (a picture) was redrawn in place, so the next frame is shown even
        if nothing else changed."""
        self._show_next = True

    def forget_auto(self) -> None:
        """A frame was shown without "auto": the next "auto" frame is finished whole."""
        self._drawn = self._shown = self._tops = self._sums = None
        self._live = []

    def auto(self, exact: bool | None = None):
        """For changed="auto": compare the frame just drawn (all of it) with the last one. Returns the rects that
        differ, None when the whole frame must be finished (the first frame, a new look, COLOUR, DIMMER or size),
        or False when nothing changed at all (nothing on top either): no finish or show is needed.

        Each band of 16 rows has a checksum kept from the last frame, so only the new frame is read (3.5 ms on the
        Brick). exact: also find the columns that changed in each changed band, which needs a copy of the last
        frame as drawn; worth it only for a look that redoes a partial finish (VFD and dot-matrix on the CPU).
        Without it the rects are whole-width bands. None: exact for such a look."""
        s, look = self.s, self.look
        if exact is None:
            exact = bool(look.GRID) and _takes_changed(look)
        key = (look, look.preset, look.dimmer, s.get_size(), exact)
        tops = tuple(_top_key(t) for t in self.over) + tuple(("k",) + tuple(r) for r in self.kept)
        same_tops, self._tops = tops == self._tops, tops
        self._tops_seen = list(self.over)  # kept alive, so a new picture cannot get an old one's id
        sums = areas.sums(s)
        live = [(t.picture, pygame.Rect(t.at)) for t in self.over if getattr(t, "live", False)]
        first = self._sums is None or key != self._drawn_for or len(sums) != len(self._sums)
        bands = [] if first else [i for i, (a, b) in enumerate(zip(sums, self._sums)) if a != b]
        self._sums, self._drawn_for = sums, key
        self.moving = False
        if (not first and exact and look.GRID and not self.partial
                and _area(_band_reach(bands, look, s)) > AUTO_WHOLE * _area([s.get_rect()])):
            # most of the frame changed (the bands, grown by the look's reach): finish it whole at once, as the look
            # does without partial frames, with no copy and no column search. Not when the app asked for partial
            # frames (partial=True): its next finish(changed) needs the layers kept
            self._drawn = None
            self.moving = True
            self._live = live
            self._show_next = False
            return None
        if first or (exact and self._drawn is None):
            self._drawn = s.copy() if exact else None
            self._live = live
            self._show_next = False
            return None
        if exact:
            rects = areas.diff(s, self._drawn, bands=bands) if bands else []
            for r in rects:
                self._drawn.blit(s, r, r)
        else:
            w, h = s.get_size()
            rects = areas.merge([pygame.Rect(0, i * BAND, w, min(BAND, h - i * BAND)) for i in bands], tight=True)
        # a live picture that moved, came or went: the frame under its box is drawn dark only while it shows there,
        # so its old and new boxes are changed even where the frame as drawn is the same
        moved = ([at for pic, at in live if (pic, at) not in self._live]
                 + [at for pic, at in self._live if (pic, at) not in live])
        self._live = live
        rects += areas.clipped(moved, s.get_rect())
        if not rects and same_tops and not self._show_next:
            return False
        self._show_next = False
        return rects

    def finish(self, changed=None) -> bool:
        """End the frame: the look laid over it, then the kept parts and the true-colour pictures on top. Call it
        once per frame, before pygame.display.flip().

        changed: the rects drawn since the last frame, when the app knows them; the look then redoes only what
        they affect (VFD and dot-matrix cost about what plain costs when little changes). Every pixel of each
        changed rect must have been drawn; outside them, leave the frame as the last finish left it. Things on top
        (picture, warp, quad, shadow, keep) are added again every frame they show, as on the GPU path: last
        frame's are taken off first. None (the default): the whole frame was drawn.

        changed="auto": the whole frame was drawn, and the Painter works out what changed by comparing it with
        the last one (in bands of 16 rows). Nothing changed: no finish, and finish() returns False (nothing to
        show). The first frame, and the first after a new look, COLOUR or DIMMER, is finished whole. Returns True
        when there is a frame to show."""
        self._marks.clear()
        if isinstance(changed, str):
            if changed != "auto":
                raise ValueError("changed is None, a list of rects or \"auto\", not %r" % changed)
            return self._finish_auto()
        if self._left_as_drawn and changed is not None:
            changed = None  # the last frame was skipped by "auto", so s is the frame as drawn, all of it: finish it
        self._left_as_drawn = False
        self.forget_auto()
        if changed is None and not self.partial and _takes_changed(self.look):
            # no partial frames asked for (an app may mix whole frames with "auto" ones): the look keeps no layers
            # from earlier "auto" frames, so this whole finish costs what it costs without them
            self.look.rest()
        self._finish(changed)
        return True

    def _finish_auto(self) -> bool:
        s, look = self.s, self.look
        rects = self.auto()
        self._left_as_drawn = rects is False
        if rects is False:
            self.over.clear()
            self.kept.clear()
            return False
        takes = _takes_changed(look)
        if not takes:
            rects = None  # a look of the app's own that only takes the whole frame
        rewrites = takes and bool(look.GRID)  # the look changes pixels it was not given (mesh, glow, dots)
        if rects is not None and not rewrites:
            # the frame was drawn again under a live picture, which puts back only its own changed parts
            rects = rects + [t.bounds().clip(s.get_rect()) for t in self.over if getattr(t, "live", False)]
        if rects is not None and rewrites:
            bounds = s.get_rect()
            reach = areas.merge((areas.grown(areas.aligned(r, look.GRID, bounds), look.REACH, bounds) for r in rects),
                                tight=True)
            if _area(reach) > AUTO_WHOLE * _area([bounds]):
                rects = None  # most of the frame: finished whole (the light way, as below, unless partial=True)
                self.moving = not self.partial
                self._drawn = None if self.moving else self._drawn
            elif not look.can_redo(s.get_size()) or self._shown is None or self._shown.get_size() != s.get_size():
                rects = None  # it would finish the whole frame anyway
            else:
                # s holds the frame as drawn everywhere: outside the changed parts put back what was shown
                for piece in areas.minus(s.get_rect(), rects):
                    s.blit(self._shown, piece, piece)
        if rects is None and self.moving and rewrites and not self.partial:
            look.rest()  # whole finishes as without partial frames: no kept layers, the VFD glow every third frame
            self._finish(None)
            self._shown = None  # the next frame that changes little is finished whole again, keeping layers
            return True
        was, self.partial = self.partial, True  # for this frame only: the app's own whole frames keep nothing
        last_tops = [at for _under, at in self._under]
        self._finish(rects)
        self.partial = was
        if not rewrites:
            self._shown = None
        elif rects is None or look.written(s.get_rect()) is None:
            if self._shown is None or self._shown.get_size() != s.get_size():
                self._shown = s.copy()
            else:
                self._shown.blit(s, (0, 0))
        else:
            for r in look.written(s.get_rect()) + last_tops + [at for _under, at in self._under]:
                self._shown.blit(s, r, r)
        return True

    def _finish(self, changed=None) -> None:
        s = self.s
        rects = None if changed is None else areas.clipped(changed, s.get_rect())
        if changed is not None:
            self.partial = True
        fresh = []  # live pictures not shown in this place last frame: all of the box is drawn
        whole = []  # live pictures to put back all of: their order among the others changed
        overwritten = []  # where other things wrote on the frame this frame (a live picture covers them again)
        if rects is not None:
            before = [u for u, _at in self._under if not isinstance(u, pygame.Surface)]
            for thing in self.over:
                if getattr(thing, "live", False) and not any(thing.same(u) for u in before):
                    fresh.append(thing)
                    rects.append(thing.bounds().clip(s.get_rect()))  # the frame under it drawn dark, all of it
            now = [t for t in self.over if getattr(t, "live", False) and t not in fresh]
            then = [u for u in before if any(u.same(t) for t in now)]
            if any(not t.same(u) for t, u in zip(now, then)):
                whole = now  # live pictures stacked in another order: each put back whole, in the new order
            for under, at in reversed(self._under):  # take last frame's things on top off again
                if isinstance(under, pygame.Surface):
                    for piece in areas.minus(at, rects):
                        s.blit(under, piece, piece.move(-at.x, -at.y))
                        overwritten.append(piece)
                elif not any(under.same(thing) for thing in self.over):
                    # a live picture gone (or moved): what was under it was drawn dark, so the look redoes it so
                    pieces = areas.minus(at, rects)
                    for piece in pieces:
                        s.fill(BG, piece)
                    rects += pieces
        self._under = []
        for thing in self.over:
            if getattr(thing, "live", False):
                thing.under(s, rects)  # the frame under a live picture is drawn dark, where it is drawn this frame
        look = self.look
        look.redone = None
        if rects is not None and self._finished_by is not None and look is not self._finished_by:
            old = self._finished_by  # a new look: start it from the frame as drawn, all of it
            raw = old.raw() if _takes_changed(old) else self._raw  # an app's own look: the Painter kept it
            if raw is not None and raw.get_size() == s.get_size():
                for r in rects:
                    raw.blit(s, r, r)
                s.blit(raw, (0, 0))
            rects = None
            for thing in self.over:  # now finished whole: all of the frame under a live picture drawn dark
                if getattr(thing, "live", False):
                    thing.under(s, None)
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
            overwritten.append(at)
        bounds = s.get_rect()
        if rects is not None and not _takes_changed(look):
            rects = None  # an app's own look finished the whole frame
        # where the look wrote over the frame (None: all of it)
        written = None if rects is None or not hasattr(look, "written") else look.written(bounds)
        for thing in self.over:
            at = thing.bounds().clip(bounds)
            if getattr(thing, "live", False):
                # a live picture covers its box, so nothing under it is kept: only its changed parts and where the
                # look wrote over it are put back (no copy of the whole box a frame)
                self._under.append((thing, at))
                # where the look wrote, where the app drew this frame (drawn dark under the box), and where the
                # things before it in p.over wrote
                touched = None if thing in fresh or thing in whole or written is None else                     written + rects + overwritten
                overwritten += thing.soft_parts(s, touched)
                continue
            if at.w and at.h:
                self._under.append((s.subsurface(at).copy(), at))
                overwritten.append(at)
            thing.soft(s)
        self.frames += 1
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
        # on a dot grid the gaps are whole dots, wide enough to read as gaps between dot letters
        n = self.look.snap
        between = 12 if n == 1 else 3 * n
        parts = []  # (button name or "logo", what, width of the button part, width of the words)
        for button, what in hints:
            key = button.replace("hold:", "")
            if key == "logo":
                parts.append(("logo", what, 18 + 12, self.width(what, self.small)))
                continue
            name = BUTTON_NAMES.get(key, key.upper())
            if button.startswith("hold:"):
                name = "HOLD " + name
            parts.append((name, what, self.width(name, self.small) + between if name else 0,
                          self.width(what, self.small)))
        # all of them with the usual gap if they fit, else a tighter gap, else as many as fit (never one cut off)
        gap = 26 if n == 1 else 6 * n
        if LEFT + sum(b + w for _n, _w, b, w in parts) + gap * (len(parts) - 1) > RIGHT:
            gap = 16 if n == 1 else 4 * n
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


def _keyed(surf: pygame.Surface, shown) -> pygame.Surface:
    """Pixel letters (each pixel fully drawn or not) as a colour-keyed, run-length surface: the same pixels on the
    screen, blitted several times faster than per-pixel alpha (the Brick paid about 3 ms a frame for big letters)."""
    key = (255, 0, 255) if tuple(shown[:3]) != (255, 0, 255) else (0, 255, 0)
    out = pygame.Surface(surf.get_size())
    out.fill(key)
    out.blit(surf, (0, 0))
    out.set_colorkey(key, pygame.RLEACCEL)
    return out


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
            y, dot = TITLE_BAR - 2, p.look.snap
            if dot > 1:  # a dot under the (taller) dot letters, not on their last row
                y = round((TITLE_Y + 4) / dot) * dot + p.letters(p.small).get_height() + dot
            p.rect(AMBER, (x, y, p.width(word, p.small), 3))
        if n:
            x -= 34
            p.text(x + 11, TITLE_Y + 4, ">", p.small, LINE)


_PICTURES: dict = {}


BAND = 16  # rows in each band changed="auto" compares (areas.sums, areas.diff)
AUTO_WHOLE = 0.5  # changed="auto" finishes the whole frame once a partial finish would redo more than this part


def _band_reach(bands, look, s) -> list:
    """The parts a partial finish of these whole-width bands would redo: each band lined up on the look's GRID and
    grown by its REACH."""
    w, h = s.get_size()
    bounds = s.get_rect()
    rects = areas.merge([pygame.Rect(0, i * BAND, w, min(BAND, h - i * BAND)) for i in bands], tight=True)
    return areas.merge((areas.grown(areas.aligned(r, look.GRID, bounds), look.REACH, bounds) for r in rects),
                       tight=True)


def _area(rects) -> int:
    return sum(r.w * r.h for r in rects)


def _top_key(thing) -> tuple:
    """What a thing on top is, to tell whether the things on top changed between frames."""
    if isinstance(thing, _ontop.Picture):
        return ("p", id(thing.surf), tuple(thing.at))
    if isinstance(thing, _ontop.Warp):
        return ("w", id(thing.surf), tuple(tuple(r) for r in thing.rows), thing.brightness)
    if isinstance(thing, _ontop.Quad):
        return ("q", tuple(thing.points), thing.colour)
    if isinstance(thing, _ontop.Shadow):
        return ("s", tuple(thing.box), thing.darkness, thing.soft_part)
    return ("?", id(thing))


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
            small = smoothscale(ready(img) if img.get_alpha() else img, size) \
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
