"""Draws the screens. Reads the app, never changes it.

The look is a small instrument panel: pixel letters, thin lines, black, white
and one amber accent. Sizes are the pixel size: 2 small, 3 normal, 4 or more big.
"""

import math
import time
import zlib
from pathlib import Path

import pygame

from . import client as net
from . import pixelfont, qr
from .app import BRICK, DECK, EXTRAS, OPTIONS, PLAYERS, SEARCH, SETUP, SHELF
from .cassette import Cassette
from .covers import Covers
from .eject import FADE, IN, OUT, Eject
from .shelf import ACTIONS, ROWS
from .voice import IDLE, LISTENING

W, H = 1024, 768
BG, LINE = (0, 0, 0), (70, 70, 70)
INK, DIM, AMBER = (242, 242, 242), (140, 140, 140), (255, 150, 30)
TAPES = [(255, 107, 94), (63, 184, 175), (244, 201, 93), (143, 122, 229), (90, 169, 230), (236, 127, 177)]
SCALE = 1.0  # the art's own size, which fills the screen's width
TAPE_AT = (16, 10)
LEFT, RIGHT = 40, 984
RULER, FOOT = 612, 742
LOGO = "logo"
FONT_DIRS = ("/usr/share/fonts/dejavu", "/usr/share/fonts/truetype/dejavu")


def clock_text(seconds):
    s = int(seconds)
    return f"{s // 3600}:{s // 60 % 60:02}:{s % 60:02}" if s >= 3600 else f"{s // 60}:{s % 60:02}"


def colour_for(text):
    return TAPES[zlib.crc32(text.encode()) % len(TAPES)]


def find_font(bold):
    name = "DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf"
    for folder in FONT_DIRS:
        if (Path(folder) / name).exists():
            return str(Path(folder) / name)
    return pygame.font.match_font("dejavusans,verdana,arial", bold=bold)


SPEAKER_ROWS = 7  # the most the Speakers screen has room for


def off_screen(first, shown, total):
    """Words for the rows that do not fit, or "" when they all do."""
    above, below = first, max(0, total - first - shown)
    if above and below:
        return f"{above} more above, {below} more below"
    if above or below:
        return f"{above or below} more {'above' if above else 'below'}"
    return ""


class UI:
    def __init__(self, app, screen, art, clock=time.monotonic):
        self.app, self.screen, self._clock = app, screen, clock
        self._fonts = {}
        self._text = {}
        self.cassette = Cassette(art, SCALE)
        self.covers = Covers(lambda: app.config["server"], self.cassette.face, app.picture)
        self.eject = Eject(art)
        self._was = app.screen
        self._pressed = 0
        self._old = self._new = None  # the pictures a fade goes between
        self._faded = 0.0
        self._label = None
        self._last_cover = None  # (song, picture) last drawn
        app.colour_of = self._colour_of
        self._qr_for, self._qr_rows = None, ()
        self._sig = None
        self._second = None
        self._frame = None

    # text

    def font(self, size, bold=False):
        key = (size, bold)
        if key not in self._fonts:
            self._fonts[key] = pygame.font.Font(find_font(bold), size)
        return self._fonts[key]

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
        key = (text, size, colour, width)
        img = self._text.get(key)
        if img is None:
            img = self._letters(text, size, colour, width)
            if len(self._text) > 300:
                self._text.clear()
            self._text[key] = img
        w, h = img.get_size()
        left = x - w if align == "right" else x - w // 2 if align == "centre" else x
        self.screen.blit(img, (left, y - h // 2))
        return w

    def _letters(self, text, size, colour, width):
        words = pixelfont.plain(text)
        if words is None:  # a script the pixel letters do not cover
            f = self.font(size * 8)
            return f.render(self.fit(f, text, width) if width else text, True, colour)
        if width and pixelfont.width(words, size) > width:
            words = words[: max(0, (width // size + 1) // 6 - 3)].rstrip() + "..."
        return pixelfont.render(words, size, colour)

    @staticmethod
    def wrap(text, size, width):
        room, lines, line = (width // size + 1) // 6, [], ""
        for word in text.split():
            trial = f"{line} {word}".strip()
            if line and len(trial) > room:
                lines.append(line)
                line = word
            else:
                line = trial
        return lines + [line]

    def rule(self, y):
        pygame.draw.line(self.screen, LINE, (LEFT, y), (RIGHT, y), 2)

    def _logo(self, x):
        """The mark on the Brick's menu button."""
        for dx, dy in ((9, -5), (4, 4), (14, 4)):
            pygame.draw.circle(self.screen, INK, (x + dx, FOOT + dy), 4, 2)
        return 18

    def hints(self, pairs):
        self.rule(FOOT - 30)
        x = LEFT
        for key, label in pairs:
            x += (self._logo(x) if key == LOGO else self.text(x, FOOT, key, 2, INK)) + 12
            x += self.text(x, FOOT, label, 2, DIM) + 26

    def reel(self, x, y, r, angle, colour):
        """A small line drawing of a reel."""
        pygame.draw.circle(self.screen, colour, (x, y), r, 2)
        for i in range(3):
            a = math.radians(angle + i * 120)
            tip = (x + math.cos(a) * (r - 4), y + math.sin(a) * (r - 4))
            pygame.draw.line(self.screen, colour, (x + math.cos(a) * 4, y + math.sin(a) * 4), tip, 3)

    def dial(self, x, y, r, level, colour):
        """A volume knob, from seven o'clock round to five o'clock."""
        for i in range(11):
            a = math.radians(120 + i * 30)
            at = (round(x + math.cos(a) * (r + 8)), round(y + math.sin(a) * (r + 8)))
            lit = level is not None and i * 10 <= level
            pygame.draw.circle(self.screen, colour if lit else LINE, at, 2)
        pygame.draw.circle(self.screen, colour, (x, y), r, 2)
        if level is not None:
            a = math.radians(120 + min(100, max(0, level)) * 3)
            end = (x + math.cos(a) * (r - 5), y + math.sin(a) * (r - 5))
            pygame.draw.line(self.screen, colour, (x + math.cos(a) * 5, y + math.sin(a) * 5), end, 3)

    # frames

    def draw(self):
        """Draw what changed. Returns True for the whole screen, or a list of places."""
        now = self._clock()
        seconds = min(0.1, now - self._frame) if self._frame else 0.0
        self._frame = now
        self._moving_tape(now)
        self.eject.prepare()
        if self.eject.kind == OUT:
            # the deck stays as it was until the tape is out of it
            place = self.eject.step(self.screen, now, self.cassette, self._progress(self.app.deck.now()))
            if place:
                if self.app.deck.toast:
                    self._draw_over()  # or it would be behind the tape
                return [place]
            self._fade(now)
        sig = self._signature(now)
        changed = sig != self._sig
        if changed:
            self._sig = sig
            self.screen.fill(BG)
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
            self._sig = None  # all of it again, to be sure
            return self.draw()
        if self.app.screen == DECK and not (self.app.deck.confirm or self.app.menu or self._banner()):
            places = self._animate(seconds, changed)
        if self._old:
            self._blend(now, changed)
            return True
        return changed or places

    def _fade(self, now):
        """From what is on the screen now to whatever is drawn next."""
        self._old, self._new, self._faded = self.screen.copy(), None, now
        self._sig = None

    def _blend(self, now, changed):
        if changed or not self._new:
            self._new = self.screen.copy()
        self.screen.blit(self._new, (0, 0))
        left = 1 - (now - self._faded) / FADE
        if left <= 0:
            self._old = self._new = None
            return
        self._old.set_alpha(int(255 * left * left * (3 - 2 * left)))
        self.screen.blit(self._old, (0, 0))

    def _moving_tape(self, now):
        """Take the tape out on the way to the lists, and put one in on the way back. Any press ends it."""
        a = self.app
        was, self._was = self._was, a.screen
        moving = self.eject.kind or self._old
        lost = a.screen not in (DECK, SHELF, SEARCH) or (self.eject.kind and (a.screen == DECK) != (self.eject.kind == IN))
        if moving and (lost or a.presses != self._pressed or a.deck.confirm or a.menu or self._banner()):
            self.eject.stop()
            self._old = self._new = None
            self._sig = None
            return  # somebody in a hurry: straight there, with nothing new started
        if was == a.screen or not a.tape_moves or a.deck.confirm or self._banner():
            return
        kind = OUT if was == DECK and a.screen in (SHELF, SEARCH) else IN if a.screen == DECK and was in (SHELF, SEARCH) else None
        if kind:
            self._pressed = a.presses
            if kind == IN and self.eject.ready:
                self._fade(now)
            self.eject.start(kind, now + FADE if kind == IN else now)  # it goes in once the deck can be seen

    def _signature(self, now):
        a, d = self.app, self.app.deck
        menu = a.menu and (a.menu.title, a.menu.cursor, tuple(words for words, _, _ in a.menu.rows))
        base = (menu, a.screen, a.client.state, a.client.refused, d.toast, d.confirm and d.confirm.text, self._local_text())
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
            return base + (a.option_cursor, tuple(a.option_rows()), self._mini())
        if a.screen == EXTRAS:
            return base + (a.extra_cursor, tuple(a.extras.rows()), self._mini())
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
            self.cassette.set_label(*self._label_args("Tape Deck", "", None))
            self._label = None
            self.cassette.draw(self.screen, TAPE_AT, 0.5)
            self.text(LEFT, 620, banner[0], 3, AMBER)
            for i, line in enumerate(self.wrap(banner[1], 2, RIGHT - LEFT)):
                self.text(LEFT, 652 + i * 24, line, 2, INK)
            self.hints([("START+SELECT", "Quit")])
            return
        n, p = d.now(), d.player()
        name = p.get("name", "") if p else "No speaker chosen"
        cover = self._cover(n)
        song = d.song()
        liked = bool(self.app.likes.liked(song))
        label = (n.title, n.artist, n.album, n.year, cover, liked)
        if label != self._label:
            self._label = label
            sub = ", ".join(x for x in (n.artist, n.album) if x)
            self.cassette.set_label(*self._label_args(n.title or "Nothing playing", sub, cover), n.album or n.title, n.year, liked)
        self.cassette.draw(self.screen, TAPE_AT, self._progress(n))
        self._panel(n, name, bool(p and p.get("volume_muted")))
        key = "Pause" if n.state == "playing" else "Play"
        like = [(LOGO, "Unlike" if liked else "Like")] if song else []
        self.hints([("A", key), ("L", "Back"), ("R", "Next"), ("B", "Tapes"), ("Y", "Search"), ("X", "Speakers"), ("START", "Options"), *like])  # fmt: skip
        self._second = None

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
        self.dial(946, 664, 24, None if muted else level, DIM if muted else INK)

    @staticmethod
    def _progress(n):
        return n.elapsed / n.duration if n.duration else 0.5

    def _animate(self, seconds, fresh):
        d = self.app.deck
        n = d.now()
        progress = self._progress(n)
        moved = []
        speed = d.reel_speed()
        if speed:
            self.cassette.turn(seconds * speed, progress)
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
            moved.append(self.screen.fill(BG, (LEFT, 656, 272, 42)))
            if n.title:
                w = self.text(LEFT, 676, clock_text(n.elapsed), 5 if n.elapsed < 3600 else 4, INK)
                total = clock_text(n.duration) if n.duration else "Live"
                size = 3 if pixelfont.width(total, 3) <= 240 - w else 2
                self.text(LEFT + w + 16, 683, total, size, DIM if n.duration else AMBER)
        return moved

    def _ruler(self, n, progress):
        self.screen.fill(BG, (LEFT - 10, RULER - 14, RIGHT - LEFT + 20, 24))
        pygame.draw.line(self.screen, LINE, (LEFT, RULER), (RIGHT, RULER), 2)
        for i in range(41):
            x = LEFT + (RIGHT - LEFT - 1) * i // 40
            pygame.draw.line(self.screen, LINE, (x, RULER), (x, RULER + (8 if i % 10 == 0 else 4)), 2)
        if n.duration:
            x = LEFT + int((RIGHT - LEFT) * min(1.0, progress))
            pygame.draw.line(self.screen, INK, (LEFT, RULER), (x, RULER), 2)
            pygame.draw.rect(self.screen, AMBER, (x - 3, RULER - 12, 6, 20))

    # lists

    def _draw_shelf(self):
        s = self.app.shelf
        x = LEFT
        for i, name in enumerate(s.names):
            on = i == s.tab
            w = self.text(x, 40, name, 3, AMBER if on else DIM)
            if on:
                pygame.draw.rect(self.screen, AMBER, (x, 58, w, 4))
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
            self.text(LEFT, y + 22, ">", 3, AMBER)
        self.text(LEFT + 34, y + 22, item.name, 3, colour, width=760)
        tag = {"now": "Now", "queued": "", "played": "Played", "play_all": "Play", "shuffle_all": "Play", "radio": "Live", "folder": "Open"}.get(item.kind, item.kind)
        self.text(RIGHT, y + 22, tag, 2, colour if on else DIM, "right")
        if on:
            self.text(LEFT + 34, y + 50, item.sub, 2, DIM, width=860)

    def _mini(self):
        n = self.app.deck.now()
        p = self.app.deck.player()
        return (n.title, n.state, p.get("name") if p else "", bool(self.app.deck.cue))

    def _mini_bar(self):
        title, state, name, cue = self._mini()
        self.rule(644)
        colour = AMBER if state == "playing" else DIM
        pygame.draw.rect(self.screen, colour, (LEFT, 655, 84, 48), 2, border_radius=5)
        for x in (LEFT + 24, LEFT + 60):
            self.reel(x, 679, 13, 30, colour)
        word = "Cueing on" if cue else {"playing": "Playing on", "paused": "Paused on"}.get(state, "Stopped on")
        self.text(LEFT + 104, 666, title or "Nothing playing", 3, INK, width=820)
        self.text(LEFT + 104, 693, f"{word} {name}" if name else "No speaker chosen", 2, DIM, width=820)

    def _draw_search(self):
        s = self.app.search
        if not s.typing:
            self._list(s.page, 24, True)
            self._mini_bar()
            self.hints([("A", "Open"), ("B", "Back"), ("LEFT/RIGHT", "Jump"), ("Y", "New search"), ("SELECT", "Menu")])
            return
        self.text(LEFT, 40, "Search", 3, AMBER)
        pygame.draw.rect(self.screen, AMBER, (LEFT, 58, pixelfont.width("SEARCH", 3), 4))
        self.rule(74)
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
        pygame.draw.rect(self.screen, BG, box)
        pygame.draw.rect(self.screen, AMBER, box, 2)
        listening = v.state == LISTENING
        self.text(box.x + 48, box.y + 56, "Listening" if listening else "Working it out", 5, AMBER)
        for i in range(24):
            lit = listening and i < int(v.level * 24)
            pygame.draw.rect(self.screen, AMBER if lit else LINE, (box.x + 48 + i * 28, box.y + 100, 20, 40))
        self.text(box.x + 48, box.y + 186, "SELECT", 2, INK)
        self.text(box.x + 136, box.y + 186, "Done", 2, DIM)
        self.text(box.x + 230, box.y + 186, "B", 2, INK)
        self.text(box.x + 256, box.y + 186, "Cancel", 2, DIM)

    def _key(self, x, y, w, label, size, on):
        if on:
            pygame.draw.rect(self.screen, AMBER, (x, y, w, 78), 3)
        self.text(x + w // 2, y + 39, label, size, AMBER if on else INK, "centre")

    def _draw_options(self):
        self._rows("Options", self.app.option_rows(), self.app.option_cursor)
        self.hints([("A", "Change"), ("B", "Back"), ("X", "Speakers"), ("START+SELECT", "Quit")])

    def _draw_extras(self):
        x = self.app.extras
        self._rows("Extras", x.rows(), self.app.extra_cursor)
        for i, line in enumerate(("Each comes straight from its maker, and is checked before it is kept.", "The Brick needs the internet for this.")):
            self.text(LEFT + 44, 420 + i * 28, line, 2, DIM)
        can = x.can(self.app.extra_cursor)
        self.hints([*([("A", can)] if can else []), ("B", "Back")])

    def _rows(self, title, rows, cursor):
        self.text(LEFT, 40, title, 3, AMBER)
        pygame.draw.rect(self.screen, AMBER, (LEFT, 58, pixelfont.width(title.upper(), 3), 4))
        self.rule(74)
        step = 90 if len(rows) < 7 else 78 if len(rows) < 8 else 66 if len(rows) < 9 else 60
        for i, (name, value, what) in enumerate(rows):
            on, y = i == cursor, 108 + i * step if step < 78 else 112 + i * step
            if on:
                self.text(LEFT, y, ">", 4, AMBER)
            self.text(LEFT + 44, y, name, 4, AMBER if on else INK)
            self.text(RIGHT, y, value, 4, DIM if value in ("Off", "Open", "Never") else AMBER, "right")
            self.text(LEFT + 44, y + (31 if step < 78 else 36), what, 2, DIM)
        self._mini_bar()

    def _draw_setup(self):
        s = self.app.setup
        self.text(LEFT, 40, "Settings", 3, AMBER)
        pygame.draw.rect(self.screen, AMBER, (LEFT, 58, pixelfont.width("SETTINGS", 3), 4))
        self.rule(74)
        url = s.url
        if s.open_now and url and not s.locked:
            for i, line in enumerate(("On your phone or PC, on the same", "wifi, open this address:")):
                self.text(LEFT, 116 + i * 34, line, 3, DIM)
            self.text(LEFT, 212, url.rstrip("/"), 4, INK)
            self.text(LEFT, 276, "Then type this code:", 3, DIM)
            self.text(LEFT, 336, s.code, 8, AMBER)
            for i, line in enumerate(self.wrap("The page closes when you leave this screen. Use it on your own wifi only.", 2, 560)):
                self.text(LEFT, 400 + i * 24, line, 2, DIM)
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
        pygame.draw.rect(self.screen, (255, 255, 255), (x, y, k * (qr.SIZE + 8), k * (qr.SIZE + 8)))
        for r, row in enumerate(self._qr_rows):
            for c, dark in enumerate(row):
                if dark:
                    self.screen.fill((0, 0, 0), (x + (c + 4) * k, y + (r + 4) * k, k, k))

    def _draw_players(self):
        d = self.app.deck
        self.text(LEFT, 40, "Speakers", 3, AMBER)
        pygame.draw.rect(self.screen, AMBER, (LEFT, 58, pixelfont.width("SPEAKERS", 3), 4))
        self.rule(74)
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
            self.text(LEFT + 34, y + 28, sub, 2, DIM, width=900 if p["player_id"] == BRICK else 740)
            level = p.get("volume_level")
            if level is not None:
                self.text(900, y + 10, str(level), 3, colour, "right")
                self.dial(946, y + 10, 18, level, colour)
        hints = [("A", "Control this one"), ("Y", "Move the music here"), ("B", "Back")]
        if rows and rows[at].get("is_brick"):
            if rows[at]["player_id"] == BRICK:
                hints = [("A", "Turn on"), ("B", "Back")]
            if self.app.local.on:
                hints = [h for h in hints if h[1] != "Turn on"] + [("SELECT", "Turn off")]
        self.hints(hints)

    # over the top

    def _shade(self):
        shade = pygame.Surface((W, H), pygame.SRCALPHA)
        shade.fill((0, 0, 0, 190))
        self.screen.blit(shade, (0, 0))

    def _draw_menu(self, menu):
        self._shade()
        box = pygame.Rect(0, 0, 760, 130 + len(menu.rows) * 56)
        box.center = (W // 2, H // 2)
        pygame.draw.rect(self.screen, BG, box)
        pygame.draw.rect(self.screen, AMBER, box, 2)
        self.text(box.x + 48, box.y + 46, menu.title, 3, DIM, width=520)
        queue = self.app.queue_page
        ahead = queue.cursor - (queue.playing or 0)
        if self.app.screen == SHELF and self.app.shelf.page is queue and ahead > 0:
            # the list is behind the menu, so show where the song has got to
            self.text(box.right - 48, box.y + 46, f"No. {ahead}", 3, DIM, "right")
        for i, (words, _, _) in enumerate(menu.rows):
            on, y = i == menu.cursor, box.y + 112 + i * 56
            if on:
                self.text(box.x + 48, y, ">", 4, AMBER)
            self.text(box.x + 92, y, words, 4, AMBER if on else INK)

    def _draw_over(self):
        d = self.app.deck
        if self.app.menu and not d.confirm:
            self._draw_menu(self.app.menu)
        if d.confirm:
            self._shade()
            lines = self.wrap(d.confirm.text, 3, 740)
            box = pygame.Rect(0, 0, 860, 150 + len(lines) * 38)
            box.center = (W // 2, H // 2)
            pygame.draw.rect(self.screen, BG, box)
            pygame.draw.rect(self.screen, AMBER, box, 2)
            for i, line in enumerate(lines):
                self.text(box.x + 48, box.y + 56 + i * 38, line, 3)
            x = box.x + 48
            for key, word in (("A", "Yes"), ("B", "No")):
                x += self.text(x, box.bottom - 46, key, 3, AMBER) + 18
                x += self.text(x, box.bottom - 46, word, 3, INK) + 70
        elif d.toast:
            lines = self.wrap(d.toast, 3, 860)
            box = pygame.Rect(0, 0, 944, 32 + len(lines) * 34)
            box.midtop = (W // 2, 12)
            pygame.draw.rect(self.screen, BG, box)
            pygame.draw.rect(self.screen, AMBER, box, 2)
            for i, line in enumerate(lines):
                self.text(box.x + 30, box.y + 33 + i * 34, line, 3, AMBER)
