"""Draws the screens. Reads the app, never changes it.

The look is a small instrument panel: pixel letters, thin lines, black, white
and one amber accent. Sizes are the pixel size: 2 small, 3 normal, 4 or more big.
The shared parts, letters and display looks (plain, VFD, dot-matrix) come from brick-ui.
"""

import time
import zlib
from pathlib import Path

import pygame

from brick_ui import Painter, looks, parts, pictures, pixelfont
from brick_ui import ontop as _ontop
from brick_ui.fonts import font as dejavu
from brick_ui.style import AMBER, BG, DIM, INK, LINE, TAPES, TOP

from . import client as net
from . import pictograms  # noqa: F401  (adds the Options page's own line pictures to brick-ui's)
from . import qr, thumbs
from .app import BRICK, DECK, EXTRAS, OPTIONS, PLAYERS, SEARCH, SECTION, SETUP, SHELF, SHELL_COLS, SHELL_PICKER
from .cassette import ORIGINAL, Cassette
from .dottape import AREA as TAPE_AREA
from .dottape import DotTape, IconTape
from .covers import Covers
from .eject import AREA, DROP, FADE, FAST, IN, LAY, OUT, Eject
from .pixels import smoothscale
from .shelf import ACTIONS, ROWS
from .voice import IDLE, LISTENING

W, H = 1024, 768
SCALE = 1.0  # the art's own size, which fills the screen's width
HOME = 0.17  # seconds into insert.wav of its click, the tape pressed home
TAPE_AT = (16, 10)
COVER_WAIT = 0.1  # seconds the empty deck may wait for a new song's cover; later, it goes on once the tape is home
LOAD_WAIT = 0.1  # and for the new tape's pictures, loaded as the old one went out (bent, not plain, as it goes in)
LAND = 0.3  # seconds a see-through tape takes to fade from its travel look into its look at rest, once home
TURN = 0.3  # and from its look at rest into its travel look, before it comes out
LEFT, RIGHT = 40, 984
RULER = 612
LOGO = "logo"


def clock_text(seconds):
    s = int(seconds)
    return f"{s // 3600}:{s // 60 % 60:02}:{s % 60:02}" if s >= 3600 else f"{s // 60}:{s % 60:02}"


def colour_for(text):
    return TAPES[zlib.crc32(text.encode()) % len(TAPES)]


SPEAKER_ROWS = 7  # the most the Speakers screen has room for
STRIP_AT = 468  # the Options page's rule over the chosen section's name, clear of the mini bar under it
TILE_MOVES = 8  # times a second the chosen section's picture moves
THUMB = thumbs.SIZE  # a tape's picture in the picker, baked by tools/make_thumbs.py
SHELL_ROWS = 4  # the picker: 4 rows of 5, all 18 tapes on one page (3 rows, 2 pages on dot-matrix)


def off_screen(first, shown, total):
    """Words for the rows that do not fit, or "" when they all do."""
    above, below = first, max(0, total - first - shown)
    if above and below:
        return f"{above} more above, {below} more below"
    if above or below:
        return f"{above or below} more {'above' if above else 'below'}"
    return ""


def cut(rect, hole):
    """The parts of rect not under hole (up to four rects)."""
    rect = pygame.Rect(rect)
    if not hole or not rect.colliderect(hole):
        return [rect]
    hole = rect.clip(hole)
    out = [
        pygame.Rect(rect.x, rect.y, rect.w, hole.y - rect.y),
        pygame.Rect(rect.x, hole.bottom, rect.w, rect.bottom - hole.bottom),
        pygame.Rect(rect.x, hole.y, hole.x - rect.x, hole.h),
        pygame.Rect(hole.right, hole.y, rect.right - hole.right, hole.h),
    ]
    return [r for r in out if r.w > 0 and r.h > 0]


def tiles(rect, size=128):
    """rect cut in squares of size (smaller at the right and bottom), so a change remakes only the squares it is in."""
    rect = pygame.Rect(rect)
    return [pygame.Rect(x, y, min(size, rect.right - x), min(size, rect.bottom - y))
            for y in range(rect.y, rect.bottom, size) for x in range(rect.x, rect.right, size)]


class UI:
    def __init__(self, app, screen, art, clock=time.monotonic, look=None):
        self.app, self.screen, self._clock = app, screen, clock
        self.look = look or looks.make("plain")
        self.p = Painter(screen, self.look)
        self._canvas = self._finisher = None  # for a look laid over the finished frame
        self._tops = []  # GPU path: (rect, see-through, picture) put on top of the look each frame
        self.kept = []  # places drawn in true colours (the QR code), kept out of the look
        self.over = None  # a box over the screen: all of it, or the toast's place
        self.dots, self.icon = DotTape(), IconTape()
        self.cassette = Cassette(art, SCALE, app.state.path.parent / "cache")  # its see-through looks kept there
        self.covers = Covers(lambda: app.config["server"], self.cassette.face, app.picture)
        self.eject = Eject(art)
        self._was = app.screen
        self._pressed = 0
        self._old = self._new = None  # the pictures a fade goes between
        self._song = None  # the song the tape on the deck is for
        self._swap = False  # the tape going out is to come straight back in with the new song
        self._waited = None  # when the deck, empty, began to wait for the new song's cover
        self._faded, self._fading, self._area = 0.0, FADE, None
        self._later = None  # the new song's tape, loaded once the old one has faded into its travel look
        self._label = None
        self._last_cover = None  # (song, picture) last drawn
        app.colour_of = self._colour_of
        self._qr_for, self._qr_rows = None, ()
        self._sig = None
        self._second = None
        self._frame = None
        self._thumbs = {}
        self._art = Path(art)

    # text

    @staticmethod
    def font(size, bold=False):
        return dejavu(size, bold)

    @staticmethod
    def fit(font, text, width):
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

    def text(self, x, y, text, size=3, colour=INK, align="left", width=None):
        """Draw text with its middle at y. Returns the width used."""
        if not text:
            return 0
        if width:
            text = self.p.fit(text, width, size)
        return self.p.text(x, y, text, size, colour, right=align == "right", centre=align == "centre", middle=True)

    def wrap(self, text, size, width):
        grid = self.p.look.snap
        if grid > 1:  # dot-matrix letters are wider: as many as fit
            one = pixelfont.width("x", size, grid)
            step = pixelfont.width("xx", size, grid) - one
            room = (width + step - one) // step
        else:
            room = (width // size + 1) // 6
        lines, line = [], ""
        for word in text.split():
            trial = f"{line} {word}".strip()
            if line and len(trial) > room:
                lines.append(line)
                line = word
            else:
                line = trial
        return lines + [line]

    def rule(self, y):
        self.p.rule(y)

    def hints(self, pairs):
        self.p.footer(pairs)

    # looks

    def frame(self, display):
        """Draw what changed onto the display, finished in the look. Returns True for all of it, or a list of places.

        The plain look at full light draws straight onto the display. Other looks are laid over the frame, so the
        screens are drawn on a canvas of their own; the places that changed are copied out and the look redoes only
        what they affect (brick-ui's partial frames). The look's glow can reach a little past a place, so a list
        of places is not all that changed on the display: show it whole."""
        if self.app.look is not self.look:
            self.look = self.p.look = self.app.look
        direct = self.look.name == "plain" and self.look.light >= 1.0
        if direct:
            target = display
        else:
            if self._canvas is None or self._canvas.get_size() != display.get_size():
                self._canvas = pygame.Surface(display.get_size()).convert() if pygame.display.get_surface() else pygame.Surface(display.get_size())
            target = self._canvas
        if self.screen is not target:
            self.screen = self.p.s = target
            self._sig = None  # all of it again, on the new surface
        places = self.draw()
        if direct or not places:
            return places
        return self._finish(display, places)

    def _finish(self, display, places):
        """Copy the places drawn on the canvas onto the display and lay the look over them (all of it for True)."""
        f = self._finisher
        if f is None or f.s is not display:
            f = self._finisher = Painter(display, self.look, partial=True)
            places = True  # a new finisher starts from a whole frame
        f.look = self.look
        if places is True:
            self.look.changed()
            display.blit(self.screen, (0, 0))
        else:
            for place in places:
                display.blit(self.screen, place, place)
        _whole, shaped = self._true_colours()
        for rect in shaped:  # the look shows its own background there, with no glow off the tape
            for place in [rect] if places is True else places:
                display.fill((0, 0, 0), rect.clip(place))
        self._on_top(None, places, f)
        f.finish(None if places is True else places)
        return places

    def show(self, screen):
        """Draw what changed and show it on brick-ui's Screen. Returns what frame() returns.

        On the GPU path the frame is drawn straight onto screen.surface, which stays as drawn: the look is laid
        over it on the GPU. The parts in true colours go on top as pictures, dimmed like a backlight. Anything
        else (the software path) is frame(), then the changed places are put on the screen."""
        if screen.mode != "gpu":
            places = self.frame(screen.surface)
            if places and screen.real is not None:  # a screen of another size: scaled to fit
                screen.real.fill((0, 0, 0))
                smoothscale(screen.surface, screen.box.size, screen.real.subsurface(screen.box))
            if places is True or (places and (screen.real is not None or self.screen is not screen.surface)):
                pygame.display.flip()  # all of it: scaled, or a look whose glow reaches past the places
            elif places:
                pygame.display.update(places)
            return places
        if self.app.look is not self.look:
            self.look = self.p.look = self.app.look
        if self.screen is not screen.surface:
            self.screen = self.p.s = screen.surface
            self._sig = None
        places = self.draw()
        if not places:
            return places
        if places is True:
            self.look.changed()
        self._on_top(screen, places)
        screen.show(self.p, changed=None if places is True else places)
        return places

    def _on_top(self, screen, places, painter=None):
        """Put the true-colour parts on top of the look for this frame, remaking a picture only where it changed.
        screen: brick-ui's Screen on the GPU path (a changed picture's texture is updated in place), else None.
        painter: the Painter that finishes the frame (self.p by default)."""
        painter = painter or self.p
        if self.look.name == "plain" and self.look.light >= 1.0:  # the frame is shown as drawn: nothing to add
            whole, shaped = [], []
        else:
            whole, shaped = self._true_colours()
        size = 128 if screen is not None else 4096  # squares on the GPU (each its own texture), else one a rect
        wanted = [(t, False) for r in whole for t in tiles(r, size)] + [(t, True) for r in shaped for t in tiles(r, size)]
        light = round(255 * self.look.light)
        old = {(tuple(r), see): surf for r, see, surf in self._tops}
        tops = []
        for rect, see in wanted:
            surf = old.pop((tuple(rect), see), None)
            if surf is None:
                if screen is not None:
                    surf = pygame.Surface(rect.size, pygame.SRCALPHA, 32)
                else:  # a colour-keyed copy: much quicker to blit on the Brick's CPU than per-pixel alpha
                    surf = pygame.Surface(rect.size, 0, painter.s)
                    if see:
                        surf.set_colorkey((0, 0, 0))
                self._paint(surf, rect, rect, see, light)
            elif places is True:
                self._paint(surf, rect, rect, see, light)
                if screen is not None:
                    screen.changed(surf)  # its texture is updated in place, not made again
            elif rect.collidelist(places) >= 0:
                parts = [part for part in (rect.clip(place) for place in places) if part.w and part.h]
                for part in parts:
                    self._paint(surf, rect, part, see, light)
                if screen is not None:
                    screen.changed(surf, [part.move(-rect.x, -rect.y) for part in parts])
            tops.append((rect, see, surf))
            painter.over.append(_ontop.Picture(surf, rect))
        if screen is not None:
            for surf in old.values():
                screen.forget(surf)
        self._tops = tops

    def _paint(self, surf, rect, part, see_through, light):
        """Copy the frame's pixels in part (inside rect, where surf goes) onto surf, dimmed to the light; black is
        see-through if see_through (the tape's holes and corners show the look behind): clear on a surf with alpha,
        its colour key on one without."""
        rgb = pygame.Surface(part.size, 0, 24)
        rgb.blit(self.screen, (0, 0), part)
        if light < 255:
            rgb.fill((light, light, light), special_flags=pygame.BLEND_MULT)
        at = part.move(-rect.x, -rect.y)
        if see_through:
            rgb.set_colorkey((0, 0, 0))
            surf.fill((0, 0, 0, 0), at)
        surf.blit(rgb, at)

    def _true_colours(self):
        """The places shown in their true colours, out of the look, as (whole rects, rects whose black is see-through):
        the deck while the tape moves and the QR code, and the real tape (a printed label in front of the display)."""
        a = self.app
        if self.eject.kind:
            return [*self.kept, TAPE_AREA.clip(self.screen.get_rect())], []
        if a.screen == DECK and a.tape == "real" and self.over != self.screen.get_rect():
            return list(self.kept), cut(TAPE_AREA, self.over)
        return list(self.kept), []

    # frames

    def draw(self):
        """Draw what changed. Returns True for the whole screen, or a list of places."""
        now = self._clock()
        seconds = min(0.1, now - self._frame) if self._frame else 0.0
        self._frame = now
        now = self._moving_tape(now)  # later, if the new tape had to be made first
        a = self.app
        if self._later and not self._old:
            self._ahead(*self._later, urgent=True)
            self._later = None
        if a.tape == "real" and not self.eject.kind and not self._swap and not self._old:  # a see-through shell's
            # bent inside is made in the background once the tape is home and has faded into it (made as it moved,
            # or as it faded, it cost those their frames on a Brick)
            n = a.deck.now()
            song = "|".join(str(x or "") for x in (n.title or "Nothing playing", n.artist, n.album))
            shell = a.shell_for(song)  # first: this song's own shell, not the one picked ahead for the next
            coming = a.deck.coming()  # the next song's tape, loaded first, as soon as this one is home, so that a skip
            if coming:  # has it ready (loaded as the old tape went out, it cost the slide its frames on a Brick); and
                self._ahead(*coming)  # again if the queue changes
            elif a.shell == "random":  # the queue does not say (an album's end): the shell the next song gets, ahead
                self.cassette.ahead(a.next_shell(song), a.sticker, None, None)
            self.cassette.prepare(shell, self._progress(n))
            if a.screen == DECK and self.cassette.ripen():  # made: it fades into its bent look
                self._fade(now, LAND, self._tape_rect())
        self.cassette.idle = a.screen == DECK and not (self.eject.kind or self._swap or self._old)
        self.cassette.moving = bool(self.eject.kind or self._old)
        if self.eject.kind or a.screen != DECK or a.tape != "real" or a.deck.confirm or a.menu:
            self.cassette.bend(3)  # a see-through shell's inside, bent while it is not on view
        a.bending = self.cassette.bending
        self.eject.prepare()
        if self.eject.kind == OUT:
            # the deck stays as it was until the tape is out of it
            waiting = self._old is not None and self._new is not None and self.eject.waiting(now)  # drawn once
            place = AREA if waiting else self.eject.step(self.screen, now, self.cassette, self._progress(self.app.deck.now()))
            if place:
                if self.app.deck.toast:
                    self._draw_over()  # or it would be behind the tape
                if self._old:  # a see-through tape, from its look at rest into its travel look
                    self._blend(now, not waiting)
                    return [self._area or place]
                return [place]
            if not self._swap:
                self._fade(now)
        if self._swap and not self.eject.kind:  # out with the old song, and straight in with the new
            if self.app.screen != DECK:
                self._swap = False
            elif self._cover_coming(now) or self._loading(now):
                return []  # its cover or its pictures are still coming: the deck stays empty a moment longer
            else:
                self._swap, self._waited = False, None
                tape = self._new_tape()  # slow on a Brick, so made before the clock starts, or the slide would skip
                now = self._clock()
                self._move_tape(IN, now, now, tape)
        sig = self._signature(now)
        changed = sig != self._sig
        if changed:
            self._sig = sig
            self.kept = []
            self.p.fill(BG)  # also ends last frame's chosen marks
            getattr(self, "_draw_" + self.app.screen)()
            self._draw_over()
        places = []
        if self.eject.kind == IN:
            place = None
            if not self._old or changed:
                place = self.eject.step(self.screen, now, self.cassette, self._progress(self.app.deck.now()))
            if self._old:
                if changed:
                    self._readout(True)
                    if self.app.deck.toast:
                        self._draw_over()
                self._blend(now, changed)
                return True
            if place:
                readout = self._readout(changed)
                if self.app.deck.toast:
                    self._draw_over()  # or it would be behind the tape
                return changed or [place, *readout]
            if self.cassette.inside:  # a see-through tape, home: from its travel look into its look at rest
                self._fade(now, LAND, self._tape_rect())
            self._sig = None  # all of it again, to be sure
            return self.draw()
        if self.app.screen == DECK and not (self.app.deck.confirm or self.app.menu or self._banner()):
            places = self._animate(seconds, changed)
        if self._old:
            self._blend(now, changed)
            return True if changed or self._area is None else [self._area, *(places or [])]
        return changed or places

    def _tape_rect(self):
        return pygame.Rect(TAPE_AT, self.cassette.size)

    def _fade(self, now, seconds=FADE, area=None):
        """From what is on the screen now to whatever is drawn next. area: only that part (the tape) changes, so only
        it is blended, which is quicker."""
        self._area = area
        self._old = (self.screen.subsurface(area) if area else self.screen).copy()
        self._new, self._faded, self._fading = None, now, seconds
        self._sig = None

    def _blend(self, now, changed):
        area = self._area or self.screen.get_rect()
        if changed or not self._new:
            self._new = self.screen.subsurface(area).copy()
        self.screen.blit(self._new, area)
        left = 1 - (now - self._faded) / self._fading
        if left <= 0:
            self._old = self._new = None
            return
        self._old.set_alpha(int(255 * left * left * (3 - 2 * left)))
        self.screen.blit(self._old, area)

    def _moving_tape(self, now):
        """A new song: the old tape comes out of the deck and the new one goes in, quickly. Going to the lists and
        back is a plain fade, with the tape left in. Any press ends either."""
        a = self.app
        was, self._was = self._was, a.screen
        song, self._song = self._song, self._song_now() if a.screen == DECK else self._song
        hurry = a.presses != self._pressed or a.deck.confirm or a.menu or self._banner()
        if (self.eject.kind or self._old) and (hurry or a.screen not in (DECK, SHELF, SEARCH) or (self.eject.kind and (a.screen != DECK or a.tape != "real"))):
            self.eject.stop()
            self.app.unsound("insert")  # its click was to come as the tape went home
            self._swap = False
            self._old = self._new = None
            self._sig = None
            return now  # somebody in a hurry: straight there, with nothing new started
        if was != a.screen and DECK in (was, a.screen) and {was, a.screen} <= {DECK, SHELF, SEARCH}:
            self._pressed = a.presses
            if a.screen == DECK and self._moves() and song != self._song and None not in (song, self._song):
                tape = self._new_tape()  # before the fade's clock starts, as it is slow on a Brick
                now = self._clock()
                self._fade(now)
                self._move_tape(IN, now, now + FADE, tape)  # a song chosen in the lists goes in once the deck can be seen
            else:
                self._fade(now)
            return now
        if a.screen == DECK and not self.eject.kind and not self._old and self._moves() and song != self._song and None not in (song, self._song):
            self._pressed = a.presses
            self._swap, self._waited = True, None
            n = a.deck.now()
            coming = n.title or "Nothing playing", n.artist, n.album, n.year
            self._cover(n)  # asked for now, so it may be here by the time the tape is out
            tape = self.cassette.front, self.cassette.whole(self._progress(a.deck.now()))  # made before the clock starts
            now = self._clock()
            turn = TURN if self.cassette.inside else 0.0
            if not turn:
                self._ahead(*coming, urgent=True)  # if not loaded already: as it goes out
            else:  # loaded once it has faded, as loading costs a fade its frames on a Brick
                self._later = coming
                self._fade(now, turn, self._tape_rect())  # a see-through tape fades into its travel look, then comes out
            self._move_tape(OUT, now, now + turn, tape)  # with the old label: the new one is drawn once the tape is out
        return now

    def _ahead(self, title, artist, album, year, urgent=False):
        """This song's tape is coming: its pictures are loaded in the background (urgent: the song has changed, so
        if they were not loaded ahead they load as the old tape goes out, not after: Master, option A)."""
        a = self.app
        if a.tape == "real":
            self.cassette.ahead(a.shell_for("|".join(str(x or "") for x in (title, artist, album))), a.sticker, album or title, year, urgent)

    def _new_tape(self):
        """The new song's shell and label put on, and its whole picture made, ready to move."""
        d = self.app.deck
        n = d.now()
        self._put_on(n.title or "Nothing playing", n.artist, n.album, n.year, self._cover(n), bool(self.app.likes.liked(d.song())))
        return self.cassette.front, self.cassette.whole(self._progress(n))

    def _loading(self, now):
        """True while the new tape's pictures are still loading, for LOAD_WAIT at most."""
        if not self.cassette.loading:
            return False
        if self._waited is None:
            self._waited = now
        return now - self._waited < LOAD_WAIT

    def _cover_coming(self, now):
        """True while the new song's cover is still on its way, for COVER_WAIT at most."""
        n = self.app.deck.now()
        self._cover(n)  # asks for it
        if not self.covers.loading(n.image_url):
            return False
        if self._waited is None:
            self._waited = now
        return now - self._waited < COVER_WAIT

    def _move_tape(self, kind, now, at, tape=None):
        """Start the tape moving, quickly, from at, with its sound: the eject as it comes out, and a
        click as it is pressed home."""
        self.eject.start(kind, at, FAST, tape)
        if self.eject.kind != kind:
            return  # it did not start
        if kind == OUT:
            self.app.sound("eject", at - now)
        else:
            self.app.sound("insert", at - now + (DROP + LAY) / FAST - HOME)

    def _moves(self):
        a = self.app
        return a.tape_moves and a.tape == "real" and self.eject.ready and not (a.deck.confirm or self._banner())

    def _song_now(self):
        n = self.app.deck.now()
        return (n.title, n.artist, n.album) if n.title else None

    def _signature(self, now):
        a, d = self.app, self.app.deck
        menu = a.menu and (a.menu.title, a.menu.cursor, tuple(words for words, _, _ in a.menu.rows))
        look = (self.look.name, self.look.preset.name, self.look.dimmer, a.tape, a.shell, a.sticker, self.eject.ready)
        base = (menu, a.screen, a.client.state, a.client.refused, d.toast, d.confirm and d.confirm.text, self._local_text(), look)
        if a.screen == DECK:
            n = d.now()
            p = d.player() or {}
            cover = self._cover(n)
            blink = int(now * 2) % 2 if d.cue else 0
            return base + (
                n.title, n.artist, n.album, n.year, n.duration, n.state, n.source, p.get("name"), p.get("available"),
                d.volume(), p.get("volume_muted"), bool(d.cue), blink, id(cover) if cover is not None else None, d.loaded, tuple(d.badges()), bool(d.song()), a.likes.liked(d.song()),
            )  # fmt: skip
        if a.screen == OPTIONS:
            return base + (a.option_cursor, tuple(a.option_tiles()), self._mini(), int(now * TILE_MOVES))
        if a.screen == EXTRAS:
            return base + (a.extra_cursor, tuple(a.extras.rows()), self._mini())
        if a.screen == SECTION:
            return base + (a.section, a.section_cursor, tuple(a.section_rows()), self._mini())
        if a.screen == SHELL_PICKER:
            return base + (a.shell_cursor,)
        if a.screen == SETUP:
            s = a.setup
            return base + (s.code, s.status, s.open_now, s.locked, int(now / 5))
        if a.screen == PLAYERS:
            rows = tuple((p["player_id"], p.get("name"), p.get("playback_state"), p.get("synced_to"), p.get("volume_level"),
                          (p.get("current_media") or {}).get("title")) for p in a.rows())  # fmt: skip
            return base + (rows, a.player_row(), d.selected, bool(a.local and a.local.on))
        page = a.shelf.page if a.screen == SHELF else a.search.page
        s = a.search
        spin = int(now * 3) % 4 if page and (page.loading or page.looking) else 0
        v = a.voice
        spoken = (v.state, int(v.level * 24)) if v and a.screen == SEARCH else None
        out = base + (spoken, a.can_speak(), a.shelf.tab, s.query, s.row, s.col, s.typing, spin, self._mini())
        if page:
            out += (id(page), page.cursor, len(page.items), page.loading, page.error, page.loaded_at, page.looking, page.note, bool(page.held), page.waited)
        return out

    def _banner(self):
        state = self.app.client.state
        if state == net.NO_TOKEN:
            return "No token yet", "Press START to set up Tape Deck from your phone or PC."
        if state == net.AUTH_FAILED:
            return "Token not accepted", "Press START for settings, or A to try again."
        if state == net.LOST and self.app.client.refused:
            return "A different Music Assistant", "Not the one Tape Deck knows, so it was not given your token. If yours is new, press START twice for Settings."
        if state == net.LOST:
            return "Looking for Music Assistant", "Check the Brick's wifi. Press A to try now."
        if state == net.CONNECTING:
            return "Connecting", "Looking for Music Assistant."
        return None

    def _local_text(self):
        return self.app.local.text() if self.app.local else ""

    # now playing

    def _draw_deck(self):
        d = self.app.deck
        banner = self._banner()
        if banner:
            self._label = None
            self._draw_tape("Tape Deck", "", "", "", None, False, 0.5)
            self.text(LEFT, 620, banner[0], 3, AMBER)
            step = parts.line_step(self.p, 2, 24)  # dot-matrix letters are taller: a dot between lines
            for i, line in enumerate(self.wrap(banner[1], 2, RIGHT - LEFT)):
                self.text(LEFT, 652 + i * step, line, 2, INK)
            self.hints([("START+SELECT", "Quit")])
            return
        n, p = d.now(), d.player()
        name = p.get("name", "") if p else "No speaker chosen"
        cover = self._cover(n)
        song = d.song()
        liked = bool(self.app.likes.liked(song))
        self._draw_tape(n.title or "Nothing playing", n.artist, n.album, n.year, cover, liked, self._progress(n))
        self._panel(n, name, bool(p and p.get("volume_muted")))
        key = "Pause" if n.state == "playing" else "Play"
        like = [(LOGO, "Unlike" if liked else "Like")] if song else []
        self.hints([("A", key), ("L", "Back"), ("R", "Next"), ("B", "Tapes"), ("Y", "Search"), ("X", "Speakers"), ("START", "Options"), *like])  # fmt: skip
        self._second = None

    def _draw_tape(self, title, artist, album, year, cover, liked, progress):
        """The tape, as the TAPE option has it: real, in dots, or an icon and the cover."""
        sub = ", ".join(x for x in (artist, album) if x)
        if self.app.tape == "dots":
            self.dots.draw(self.p, title, sub, liked, self.cassette.angle)
        elif self.app.tape == "icon":
            self.icon.draw(self.p, title, artist, album, liked, cover)
        else:
            deck = self.eject.deck
            self._put_on(title, artist, album, year, cover, liked)
            if deck is not None:  # the deck's well round the tape, and through its holes
                self.screen.blit(deck, (0, 0))
            self.cassette.draw(self.screen, TAPE_AT, progress)

    def _put_on(self, title, artist, album, year, cover, liked):
        """The real tape's shell and label for this song. Not a new label while it goes in: a cover that comes
        then would cost a Brick a skip in the slide, so it goes on once the tape is home."""
        a = self.app
        sub = ", ".join(x for x in (artist, album) if x)
        self.cassette.behind(self.eject.deck, TAPE_AT)
        shell = a.shell_for("|".join(str(x or "") for x in (title, artist, album)))
        label = (shell, a.sticker, title, artist, album, year, cover, liked)
        if self.cassette.use(shell, a.sticker) or (label != self._label and self.eject.kind != IN):
            self._label = label
            self.cassette.set_label(*self._label_args(title, sub, cover), album or title, year, liked)

    def _label_args(self, title, sub, cover):
        fonts = (self.font(32, True), self.font(21), self.font(44, True))
        return fonts, title, sub, colour_for(title), cover, self.fit

    def _panel(self, n, speaker, muted):
        """The readouts under the tape. The counter is drawn by _animate."""
        d = self.app.deck
        if d.cue:
            state, colour = "Cueing", AMBER if int(self._clock() * 2) % 2 else LINE
        else:
            state = {"playing": "Playing", "paused": "Paused"}.get(n.state, "Stopped")
            colour = AMBER if n.state == "playing" else DIM
        if d.out_of_touch:
            state, colour = "No contact", AMBER
        x = LEFT + self.text(LEFT, 642, state, 2, colour)
        for badge in d.badges():
            x += 16 + self.text(x + 16, 642, badge, 2, AMBER)
        for x, head, value in ((316, "Source", n.source or "-"), (580, "Speaker", speaker)):
            self.text(x, 642, head, 2, DIM)
            size = 3 if len(value) <= 13 else 2
            self.text(x, 676, value, size, INK, width=244)
        level = d.volume()
        self.text(838, 642, "Vol", 2, DIM)
        self.text(838, 676, "Mute" if muted else str(level) if level is not None else "-", 3, AMBER if muted else INK)
        pictures.dial(self.p, 946, 664, 24, None if muted else level, DIM if muted else INK)

    @staticmethod
    def _progress(n):
        return n.elapsed / n.duration if n.duration else 0.5

    def _animate(self, seconds, fresh):
        d = self.app.deck
        n = d.now()
        progress = self._progress(n)
        moved = []
        speed = d.reel_speed()
        if speed and self.app.tape != "icon":
            self.cassette.turn(seconds * speed, progress)
            if self.app.tape == "dots":
                moved += self.dots.move(self.p, self.cassette.angle)
        if self.app.tape == "real" and (speed or self.cassette.bending):  # turning, or a see-through shell bending
            moved += self.cassette.move(self.screen, TAPE_AT, progress)
        return moved + self._readout(fresh)

    def _readout(self, fresh):
        """The ruler and the counter, when they have moved on."""
        n, moved = self.app.deck.now(), []
        progress, second = self._progress(n), int(n.elapsed)
        if fresh or second != self._second:
            self._second = second
            self._ruler(n, progress)
            moved.append(pygame.Rect(LEFT - 10, RULER - 14, RIGHT - LEFT + 20, 24))
            moved.append(self.screen.fill(self.p.c(BG), (LEFT, 656, 272, 42)))
            if n.title:
                w = self.text(LEFT, 676, clock_text(n.elapsed), 5 if n.elapsed < 3600 else 4, INK)
                total = clock_text(n.duration) if n.duration else "Live"
                size = 3 if pixelfont.width(total, 3) <= 240 - w else 2
                self.text(LEFT + w + 16, 683, total, size, DIM if n.duration else AMBER)
        return moved

    def _ruler(self, n, progress):
        self.screen.fill(self.p.c(BG), (LEFT - 10, RULER - 14, RIGHT - LEFT + 20, 24))
        self.p.line(LINE, (LEFT, RULER), (RIGHT, RULER), 2)
        for i in range(41):
            x = LEFT + (RIGHT - LEFT - 1) * i // 40
            self.p.line(LINE, (x, RULER), (x, RULER + (8 if i % 10 == 0 else 4)), 2)
        if n.duration:
            x = LEFT + int((RIGHT - LEFT) * min(1.0, progress))
            self.p.line(INK, (LEFT, RULER), (x, RULER), 2)
            self.p.rect(AMBER, (x - 3, RULER - 12, 6, 20))

    # lists

    def _draw_shelf(self):
        s = self.app.shelf
        x = LEFT
        for i, name in enumerate(s.names):
            on = i == s.tab
            w = self.text(x, 40, name, 3, AMBER if on else DIM)
            if on:
                self.p.rect(AMBER, (x, 58, w, 4))
            x += w + 18
        self.rule(74)
        self._list(s.page, 90, s.depth > 1)
        self._mini_bar()
        self.hints([("A", "Open"), ("B", "Back"), ("L/R", "Tab"), ("Y", "Search"), ("X", "Speakers"), ("SELECT", "Menu")])  # fmt: skip

    def _list(self, page, top, titled):
        if titled:
            self.text(LEFT, top + 16, page.title, 3, INK, width=RIGHT - LEFT)
            top += 44
        bottom = 636
        dots = "." * (int(self._clock() * 3) % 4)
        note = page.error or ("Loading" + dots if page.loading else "Looking for more" + dots if page.looking else page.note)
        if not note and page.held:
            note = "SELECT: find playlists on Spotify too"
        if not page.error and page.waited:
            note = "Still waiting. The music service is slow right now" + dots
        if not page.items:
            for i, line in enumerate(self.wrap(note or page.empty, 3, RIGHT - LEFT)):
                self.text(LEFT, top + 30 + i * 34, line, 3, AMBER if page.error else DIM)
            if page.error:
                self.text(LEFT, top + 120, "Press A to try again", 2, DIM)
            return
        if note:
            bottom -= 30
            self.text(LEFT, bottom + 12, note, 2, AMBER if page.error else DIM, width=RIGHT - LEFT)
        big, small = 72, 44
        fits = max(1, (bottom - top - big) // small)
        first = min(max(0, page.cursor - fits // 2), max(0, len(page.items) - fits - 1))
        y = top
        for i in range(first, min(len(page.items), first + fits + 1)):
            on = i == page.cursor
            self._row(page.items[i], y, on)
            y += big if on else small

    def _row(self, item, y, on):
        colour = AMBER if on else INK
        if on:
            self.p.chosen((LEFT - 10, y, RIGHT - LEFT + 20, 68 if item.sub else 44), AMBER, 0)
            self.text(LEFT, y + 22, ">", 3, AMBER)
        self.text(LEFT + 34, y + 22, item.name, 3, colour, width=760)
        tag = {"now": "Now", "queued": "", "played": "Played", "play_all": "Play", "shuffle_all": "Play", "radio": "Live", "folder": "Open"}.get(item.kind, item.kind)
        self.text(RIGHT, y + 22, tag, 2, colour if on else DIM, "right")
        if on:
            self.text(LEFT + 34, y + 22 + parts.line_step(self.p, 2, 28), item.sub, 2, DIM, width=860)

    def _mini(self):
        n = self.app.deck.now()
        p = self.app.deck.player()
        return (n.title, n.state, p.get("name") if p else "", bool(self.app.deck.cue))

    def _mini_bar(self):
        title, state, name, cue = self._mini()
        self.rule(644)
        colour = AMBER if state == "playing" else DIM
        pygame.draw.rect(self.screen, self.p.c(colour), (LEFT, 655, 84, 48), 2, border_radius=5)
        for x in (LEFT + 24, LEFT + 60):
            pictures.reel(self.p, x, 679, 13, 30, colour)
        word = "Cueing on" if cue else {"playing": "Playing on", "paused": "Paused on"}.get(state, "Stopped on")
        self.text(LEFT + 104, 666, title or "Nothing playing", 3, INK, width=820)
        self.text(LEFT + 104, 666 + parts.line_step(self.p, 2, 27), f"{word} {name}" if name else "No speaker chosen", 2, DIM, width=820)

    def _draw_search(self):
        s = self.app.search
        if not s.typing:
            self._list(s.page, 24, True)
            self._mini_bar()
            self.hints([("A", "Open"), ("B", "Back"), ("LEFT/RIGHT", "Jump"), ("Y", "New search"), ("SELECT", "Menu")])
            return
        self.p.title("Search")
        self.text(LEFT, 124, ">", 4, AMBER)
        self.text(LEFT + 40, 124, s.query + "_", 4, INK, width=RIGHT - LEFT - 40)
        self.rule(168)
        for r, row in enumerate(ROWS):
            for c, ch in enumerate(row):
                self._key(LEFT + c * 95, 190 + r * 88, 86, ch, 5, s.row == r and s.col == c)
        for c, label in enumerate(ACTIONS):
            self._key(LEFT + c * 238, 190 + 4 * 88, 228, label, 3, s.row == len(ROWS) and s.col == c)
        self._mini_bar()
        speak = [("SELECT", "Speak")] if self.app.can_speak() else []
        self.hints([("A", "Press"), ("B", "Delete"), ("R", "Space"), *speak, ("START", "Search"), ("Y", "Close")])
        if self.app.voice and self.app.voice.state != IDLE:
            self._draw_listening(self.app.voice)

    def _cover(self, n):
        """The artwork. While a new address for the same song loads, the picture it had stays."""
        cover = self.covers.get(n.image_url)
        song = (n.title, n.artist, n.album)
        if cover is not None:
            self._last_cover = (song, cover)
        elif self._last_cover and self._last_cover[0] == song and n.title:
            if not n.image_url or self.covers.loading(n.image_url):
                return self._last_cover[1]
        return cover

    def _colour_of(self, n):
        """For the LEDs: the artwork's colour, or the printed label's when there is none."""
        if self.covers.get(n.image_url) or self.covers.loading(n.image_url):
            return self.covers.colour(n.image_url)
        return colour_for(n.title)

    def _draw_listening(self, v):
        box = pygame.Rect(0, 0, 760, 230)
        box.center = (W // 2, 400)
        self.p.box(box)
        listening = v.state == LISTENING
        self.text(box.x + 48, box.y + 56, "Listening" if listening else "Working it out", 5, AMBER)
        for i in range(24):
            lit = listening and i < int(v.level * 24)
            self.p.rect(AMBER if lit else LINE, (box.x + 48 + i * 28, box.y + 100, 20, 40))
        self.text(box.x + 48, box.y + 186, "SELECT", 2, INK)
        self.text(box.x + 136, box.y + 186, "Done", 2, DIM)
        self.text(box.x + 230, box.y + 186, "B", 2, INK)
        self.text(box.x + 256, box.y + 186, "Cancel", 2, DIM)

    def _key(self, x, y, w, label, size, on):
        if on:
            self.p.chosen((x, y, w, 78), AMBER, 3)
        self.text(x + w // 2, y + 39, label, size, AMBER if on else INK, "centre")

    def _draw_options(self):
        """The sections, as FM-1's first screen: names down the left, line pictures beside them, the chosen one's
        name and what it holds under a rule (brick-ui's parts.home)."""
        a = self.app
        shown = a.option_tiles()
        at = min(a.option_cursor, len(shown) - 1)
        tiles = [parts.Tile(name, "", AMBER, about, value) for _, name, _, about, value in shown]  # no small pictures
        self.p.title("Options")
        parts.home(self.p, tiles, at, strip=STRIP_AT)
        # beside the list, one big picture of the chosen section (Master: no grid with a lone picture and a gap)
        x = LEFT + max(self.p.width(t.label, self.p.big) for t in tiles) + 36 + 30
        box = pygame.Rect(x, TOP, RIGHT - x, STRIP_AT - 10 - TOP)
        t = int(self._clock() * TILE_MOVES) / TILE_MOVES
        pictures.pictogram(self.p, shown[at][2], box.centerx, box.centery, min(box.w, box.h) - 40, AMBER, None, True, t)
        self._mini_bar()
        self.hints([("A", "Open"), ("B", "Back"), ("X", "Speakers"), ("START+SELECT", "Quit")])

    def _draw_section(self):
        a = self.app
        rows = a.section_rows()
        name = dict((k, n) for k, n, *_ in a.option_tiles()).get(a.section, "Options")
        self._rows(name, rows, a.section_cursor)
        on_shell = rows and rows[min(a.section_cursor, len(rows) - 1)][0] == "SHELL"
        self.hints([("A", "Pick") if on_shell else ("LEFT/RIGHT", "Change"), ("B", "Back")])

    def thumb(self, key):
        """A tape's picture for the picker, loaded once (the Original drawn once), or None when it is not there."""
        if key not in self._thumbs:
            try:
                if key == ORIGINAL:
                    picture = thumbs.picture(Cassette(self._art, SCALE), self.eject.deck, key, self._label_args("", "", None)[0], self.fit)
                else:
                    picture = pygame.image.load(str(self._art / "shells" / "thumbs" / f"{key}.png"))
                picture = picture.convert() if pygame.display.get_surface() else picture
            except (OSError, pygame.error):
                picture = None
            if key == ORIGINAL and self.eject.deck is None:
                return picture  # the deck's picture is still loading: drawn again with it, through the holes
            self._thumbs[key] = picture
        return self._thumbs[key]

    def _draw_shells(self):
        """The tape picker: brick-ui's picture grid, a picture of each tape, the chosen one edged in amber. The
        pictures are photos, so they keep their true colours in every look: the grid's own true-colour pictures are
        taken back and drawn as the QR code is (kept out of the look, dimmed only as a backlight)."""
        a = self.app
        tiles = a.shell_tiles()
        at = min(a.shell_cursor, len(tiles) - 1)
        self.p.title("Pick a tape", right="In use: " + dict(tiles).get(a.shell, ""))
        pics = [parts.Pic(name, self.thumb(key)) for key, name in tiles]
        rows = SHELL_ROWS - 1 if self.p.look.snap > 1 else SHELL_ROWS  # dot-matrix names take two lines: 3 rows a page
        first = len(self.p.over)
        parts.picture_grid(self.p, pics, at, SHELL_COLS, rows, top=TOP + 6)
        page = at // (SHELL_COLS * rows) * (SHELL_COLS * rows)
        shown = [key for key, _ in tiles[page : page + SHELL_COLS * rows] if self.thumb(key) is not None]
        for key, made in zip(shown, self.p.over[first:]):
            place = pygame.Rect(made.at)
            self.screen.blit(self._sized(key, place.size), place)
            self.kept.append(place)
        del self.p.over[first:]
        self.hints([("D-PAD", "Move"), ("A", "Pick"), ("B", "Back")])

    def _sized(self, key, size):
        """A tape's picture at this size, made once."""
        if (key, size) in self._thumbs:
            return self._thumbs[key, size]
        made = smoothscale(self.thumb(key), size)
        if key != ORIGINAL or self.eject.deck is not None:  # as thumb(): the Original again once the deck is there
            self._thumbs[key, size] = made
        return made

    def _draw_extras(self):
        x = self.app.extras
        self._rows("Extras", x.rows(), self.app.extra_cursor)
        lines = [part for line in ("Each comes straight from its maker, and is checked before it is kept.", "The Brick needs the internet for this.") for part in self.wrap(line, 2, RIGHT - LEFT - 44)]
        for i, line in enumerate(lines):
            self.text(LEFT + 44, 420 + i * parts.line_step(self.p, 2, 28), line, 2, DIM)
        can = x.can(self.app.extra_cursor)
        self.hints([*([("A", can)] if can else []), ("B", "Back")])

    def _rows(self, title, rows, cursor):
        self.p.title(title)
        parts.settings(self.p, rows, cursor, bottom=636)  # clear of the mini bar under them
        self._mini_bar()

    def _draw_setup(self):
        s = self.app.setup
        self.p.title("Settings")
        url = s.url
        if s.open_now and url and not s.locked:
            for i, line in enumerate(("On your phone or PC, on the same", "wifi, open this address:")):
                self.text(LEFT, 116 + i * 34, line, 3, DIM)
            self.text(LEFT, 212, url.rstrip("/"), 4, INK)
            self.text(LEFT, 276, "Then type this code:", 3, DIM)
            self.text(LEFT, 336, s.code, 8, AMBER)
            for i, line in enumerate(self.wrap("The page closes when you leave this screen. Use it on your own wifi only.", 2, 560)):
                self.text(LEFT, 400 + i * parts.line_step(self.p, 2, 24), line, 2, DIM)
            self._qr(url, RIGHT - 290, 106, 290)
        elif s.locked:
            self.text(LEFT, 120, "Too many wrong codes. Press A for a new one.", 3, INK)
        elif not s.open_now and s.status != "Saved.":
            self.text(LEFT, 120, "The settings page is closed. Press A to open it.", 3, INK)
        elif s.open_now:
            self.text(LEFT, 120, "No wifi. Connect the Brick, then come back here.", 3, INK)
        for i, line in enumerate(self.wrap(s.status, 3, RIGHT - LEFT)):
            self.text(LEFT, 520 + i * 36, line, 3, AMBER)
        self.hints([("B", "Back")])

    def _qr(self, text, x, y, size):
        if self._qr_for != text:
            self._qr_for, self._qr_rows = text, qr.matrix(text)
        k = size // (qr.SIZE + 8)
        self.kept.append(self.screen.fill((255, 255, 255), (x, y, k * (qr.SIZE + 8), k * (qr.SIZE + 8))))
        for r, row in enumerate(self._qr_rows):
            for c, dark in enumerate(row):
                if dark:
                    self.screen.fill((0, 0, 0), (x + (c + 4) * k, y + (r + 4) * k, k, k))

    def _draw_players(self):
        d = self.app.deck
        self.p.title("Speakers")
        rows = self.app.rows()
        if not rows:
            self.text(LEFT, 120, "No speakers found yet", 3, DIM)
        at = self.app.player_row()
        first = min(max(0, at - 3), max(0, len(rows) - SPEAKER_ROWS))
        more = off_screen(first, SPEAKER_ROWS, len(rows))
        if more:
            self.text(LEFT + 34, 664, more, 2, AMBER)
        for i, p in enumerate(rows[first : first + SPEAKER_ROWS]):
            on = first + i == at
            y = 116 + i * 78
            colour = AMBER if on else INK
            if on:
                self.p.chosen((LEFT - 10, y - 22, 920 - LEFT, 68), AMBER, 0)  # stops short of the dial
                self.text(LEFT, y, ">", 3, AMBER)
            used = self.text(LEFT + 34, y, p.get("name", ""), 3, colour, width=600)
            if p["player_id"] == d.selected:
                self.text(LEFT + 54 + used, y, "* this one", 2, colour)
            title = (p.get("current_media") or {}).get("title")
            state = p.get("playback_state")
            if p.get("synced_to"):
                sub = "Grouped with another speaker"
            else:
                sub = f"{state}: {title}" if title and state in ("playing", "paused") else "Not playing"
            if p["player_id"] == BRICK:
                sub = self._local_text() or "Off. Press A to turn it on"
            self.text(LEFT + 34, y + parts.line_step(self.p, 2, 28), sub, 2, DIM, width=900 if p["player_id"] == BRICK else 740)
            level = p.get("volume_level")
            if level is not None:
                self.text(900, y + 10, str(level), 3, colour, "right")
                pictures.dial(self.p, 946, y + 10, 18, level, colour)
        hints = [("A", "Control this one"), ("Y", "Move the music here"), ("B", "Back")]
        if rows and rows[at].get("is_brick"):
            if rows[at]["player_id"] == BRICK:
                hints = [("A", "Turn on"), ("B", "Back")]
            if self.app.local.on:
                hints = [h for h in hints if h[1] != "Turn on"] + [("SELECT", "Turn off")]
        self.hints(hints)

    # over the top

    def _draw_menu(self, menu):
        title = self.p.fit(menu.title, 520, 3)
        box = parts.menu(self.p, title, [(words, "") for words, _, _ in menu.rows], menu.cursor)
        queue = self.app.queue_page
        ahead = queue.cursor - (queue.playing or 0)
        if self.app.screen == SHELF and self.app.shelf.page is queue and ahead > 0:
            # the list is behind the menu, so show where the song has got to
            self.text(box.right - 32, box.y + 38, f"No. {ahead}", 3, DIM, "right")

    def _draw_over(self):
        d = self.app.deck
        self.over = None
        if self.app.menu and not d.confirm:
            self._draw_menu(self.app.menu)
            self.over = self.screen.get_rect()
        if d.confirm:
            parts.question(self.p, d.confirm.text)
            self.over = self.screen.get_rect()
        elif d.toast:
            self.over = parts.toast(self.p, d.toast)
