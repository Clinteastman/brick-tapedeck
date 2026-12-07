"""Which screen is showing and what each button does on it. No drawing here."""

import time
import zlib

from brick_ui import parts, settings

from . import client as net
from .cassette import ART, kinds
from .client import split_base
from .deck import Deck
from .likes import Likes
from .localplayer import READY
from .power import DARK, FAST, NORMAL, RECENT, REELS
from .setup import Setup
from .shelf import JUMP, Search, Shelf
from .upnext import Menu, QueuePage
from .voice import IDLE, LISTENING
from .wake import Wake

TOKEN_CHECK = 1.0
SCREEN_WORDS = {30: "30 sec", 60: "1 min", 300: "5 min", 0: "Never"}
OUTPUT_LONGEST = 16
WAKE_LOG = 30.0  # presses this soon after a sleep go in the log, to see what woke music up
LIST_SETTLE = 0.4
UNDUCK_AGAIN = 3.0
LINE_UP = 25  # songs queued behind the one chosen
LINK_CHECK = 10.0
HOME_CHECK = 60.0
KEY_VOLUME_TOP = 10  # Key volume goes 1 to 10; 10 is the recordings as they are, as before it could be set
SOUND_LOOK = 7.5  # seconds between looks for the Sound out, for the key sounds, while the Brick's player is off
BRICK = "@brick"
DECK, SHELF, SEARCH, PLAYERS, OPTIONS = "deck", "shelf", "search", "players", "options"
SETUP, EXTRAS, SECTION, SHELL_PICKER = "setup", "extras", "section", "shells"
MENUS = (PLAYERS, SEARCH, OPTIONS, SETUP, EXTRAS, SECTION, SHELL_PICKER)  # screens B does not come back to
TAPES = {"real": "Real", "dots": "Dots", "icon": "Icon + cover"}  # the TAPE option: how the tape is drawn
SHELLS = kinds(ART)  # the SHELL option: the shells there are, and Random, a shell picked by each song
SHELL_CHOICES = {**SHELLS, "random": "Random"}
STICKERS = {"art": "Artwork", "real": "Real label"}  # the artwork label on every shell, or each shell's real one
SHELL_COLS = 5  # the tape picker's grid: 18 tapes in rows of 5
PICKER_NAMES = {  # the picker's short names, where the shell's own name is too long to fit under its picture
    "black-matte": "Black matte", "black-ribbed": "Black ribbed", "black": "Black strip", "white": "White",
    "smoked-label": "Smoked label", "smoked-band": "Smoked band", "smoked-wide": "Smoked wide",
    "smoked-oval": "Tinted oval", "clear-band": "Clear band", "metal-figure8": "Metal 8", "metal-view": "Metal window",
}
LIKE = ("Like", None, False)
TRIAL = 20.0
QUEUE_ROWS = ("Shuffle", "Repeat", "Keep playing")  # the Music rows the speaker's queue keeps, in Deck.options order


def log(text):
    """A line in tapedeck.log."""
    print(time.strftime("%H:%M:%S"), text, flush=True)


def short_output(label):
    """A sound output's name, short enough for the options screen."""
    for tail in (" Analog Stereo", " Digital Stereo (IEC958)", " Stereo", " Audio Adapter"):
        if label.endswith(tail) and len(label) > len(tail):
            label = label[: -len(tail)]
    return label if len(label) <= OUTPUT_LONGEST else label[: OUTPUT_LONGEST - 1].rstrip() + "."


class App:
    def __init__(self, client, config, state, local=None, clock=time.monotonic, link=None, voice=None, power=None, leds=None, extras=None, display=None, sounds=None):
        self.client, self.config, self.state = client, config, state
        self.sounds = sounds
        self._whirring = False  # while the reels wind
        self._sound_look_due = 0.0  # when to look again for a Sound out plugged in (or pulled out)
        # LOOK, COLOUR and DIMMER, shared by the Brick apps (brick-ui); away from the Brick, kept with the state
        self.display = display or settings.Settings("tapedeck", state.path.parent / "brick-ui.json")
        self.look = self.display.look()
        self.section = "music"  # the section open on the SECTION screen
        self._setup_back = DECK  # where B goes from the settings page
        self.section_cursor = 0
        self.shell_cursor = 0
        self._shells = {}  # Random: song: the shell it got (the last 200)
        self._spare = None  # Random: the shell picked ahead for the next song nobody saw coming
        self.local = local if local and local.installed else None
        self._local = local  # for when it is downloaded later
        self.extras = extras
        self.extra_cursor = 0
        if local is not None:
            local.output = state.get("sound_output") or ""
        if self.local and (config["brick_player"] or state.get("brick_player")):
            self.local.start()
        if sounds and local is not None and local.output:
            local.look()  # so the key sounds can find the Brick's Sound out
        if sounds:
            sounds.use(self._sound_out())
        self.link = link
        self._link_due = 0.0
        self.wake = Wake()
        self.voice = voice
        self.power = power
        self.leds = leds
        self.colour_of = lambda now: None
        self.last_press = clock()
        self.presses = 0
        self._words_asked = False
        self._ducked = bool(state.get("ducked"))  # muted, as far as is known
        self._quiet = False  # wanted muted
        self._unduck_due = 0.0
        self.setup = Setup(config)
        self._trial = None
        client.expect = state.get("server_id") or ""
        self.deck = Deck(client, config, state, clock)
        self.queue_page = QueuePage(client, self.deck, clock)
        self.shelf = Shelf(client, clock, extra=(self.queue_page,), state=state)
        self.menu = None
        self.likes = Likes(client, self.deck.say)
        self._song = ""
        self._like_server = ""
        self._like_at = None  # the Like row in the menu, as (row, song, its name)
        self._list_seen = None
        self._list_due = None
        self.search = Search(client, clock)
        self.screen = DECK
        self._came_from = DECK
        self.player_cursor = 0
        self.option_cursor = 0
        self._player_at = None
        self.quit = False
        self.bending = False  # the tape screen is bending a see-through shell: keep frames coming
        self._asked_player = False
        self._want_brick = bool(self.local and self.local.on and not self.deck.selected)
        self._clock = clock
        self._woke_at = None
        self._seen_after_waking = None
        self._token_due = 0.0
        if config.problem:
            self.deck.say(config.problem)

    def check_wake(self):
        """True once, just after a sleep."""
        slept = self.wake.check()
        if slept:
            self._woke_at = self._clock()
            log(f"woke after {slept:.0f} s asleep")
            self._woke()
        return bool(slept)

    def tick(self):
        self.check_wake()
        if self.sounds:
            self._look_for_sound_out()
            self.sounds.use(self._sound_out())
            self.sounds.loudness(self.key_volume / KEY_VOLUME_TOP)
            self.sounds.tick()
            if self._whirring and (not self.deck.winding or self.screen != DECK):
                self._whirring = False
                self.sounds.unwind()
        self._log_after_waking()
        self.client.pump()
        self.deck.tick()
        self._follow_queue()
        self._follow_likes()
        for page in (self.shelf.page, self.search.page):
            if page:
                page.tick()
        self._find_server()
        self._try_settings()
        self._hear()
        self._follow_extras()
        if self.leds and self.leds.possible:
            self._light()
        if self.power:
            self.power.update(self._brick_playing(), self._clock() - self.last_press, self.screen_limit())
        if self.client.state == net.NO_TOKEN and self._clock() >= self._token_due:
            self._token_due = self._clock() + TOKEN_CHECK
            token = self.config.token()
            if token:
                self.client.use_token(token)
        if self.deck.loaded and not self._asked_player:
            self._asked_player = True
            if not self.deck.player():
                self.show(PLAYERS)

        if self._want_brick:
            brick = self._brick_player()
            if brick:
                self._want_brick = False
                self._player_at = brick["player_id"] if self._player_at == BRICK else self._player_at
                self.menu = None
                self.deck.choose(brick["player_id"])
                self.deck.say("This Brick is chosen.")

    def _log_after_waking(self):
        """For a while after a sleep, what the deck shows goes in the log as it changes."""
        if self._woke_at is None or self._clock() - self._woke_at >= WAKE_LOG:
            return
        n = self.deck.now()
        seen = (n.state, n.title, n.image_url.split("?")[0][-24:], self.client.state)
        if seen != self._seen_after_waking:
            self._seen_after_waking = seen
            log(f"{self._clock() - self._woke_at:.1f} s after waking: {seen}")

    def _woke(self):
        """After a sleep nothing on screen can be trusted and every connection is dead."""
        self.deck.forget_presses()
        if self.power and self.power.dark:
            self.power.wake()  # its waking press was dropped, so bring the screen back here
            self.last_press = self._clock()
        if self.voice:
            self.voice.cancel()
        self._link_due = 0.0
        self.likes.forget()
        self.client.reconnect()
        if self.local:
            self.local.restart()

    def _follow_queue(self):
        """Keep the Queue tab right while it is on screen, without asking too often."""
        seen = self.deck.list_changes, self.deck.queue_id()
        if seen != self._list_seen:
            self._list_seen = seen
            self._list_due = self._clock() + LIST_SETTLE
        if self._list_due is not None and self._clock() >= self._list_due and not self.queue_page.loading:
            self._list_due = None
            if self.screen == SHELF and self.shelf.page is self.queue_page:
                self.queue_page.refresh()

    def _follow_likes(self):
        """Know whether the song that is playing is liked, and keep an open menu right."""
        ready = self.client.state == net.READY
        server = self.client.server_info.get("server_id") or ""
        if ready and server != self._like_server:
            self._like_server = server
            self.likes.clear()
        song = self.deck.song() if ready else ""
        if song != self._song or (song and not self.likes.known(song)):
            self._song = song
            self.likes.look(song)
        if not self.menu or not self._like_at:
            return
        at, uri, name = self._like_at
        if ready and not self.likes.known(uri):
            self.likes.look(uri)
        row = self._like_row(uri, name)
        if self.menu.rows[at][0] != row[0]:
            self.menu.rows[at] = row

    def _like_row(self, uri, name):
        if not self.likes.liked(uri):
            return ("Like", lambda: self.likes.like(uri), False)
        sure = [("Keep it", lambda: None, False), ("Unlike it", lambda: self.likes.unlike(uri), False)]
        # named, as the tape behind may have moved on to another song
        return ("Unlike", lambda: self._show_menu(name, sure), False)

    def _show_menu(self, title, rows, song=""):
        """Open a menu, with Like as row `rows.index(LIKE)` when there is a song to like."""
        self._like_at = None
        if LIKE in rows:
            at = rows.index(LIKE)
            rows[at] = self._like_row(song, title)
            self._like_at = (at, song, title)
            self.likes.look(song)
        self.menu = Menu(title, rows)

    def _like_playing(self):
        song = self.deck.song()
        if song:
            self._like_row(song, self.deck.song_name())[1]()
        else:
            self.deck.say("Only Spotify songs can be liked." if self.deck.now().title else "Nothing is playing.")

    def _open_menu(self, page):
        item, qid = page.current(), self.queue_page.qid
        rows = []
        if item and item.kind in ("queued", "now", "played"):
            if item.kind == "played":
                rows = [("Play this now", lambda: self._queue_play(qid, item), False)]
                if item.uri:
                    rows += self._add_rows(item)
            elif item.kind == "queued":
                def moved(step):
                    if not self.queue_page.can_shift(item, step):
                        self.deck.say("It can't move any further.")
                    elif self.deck.queue_move(qid, item, step):
                        self.queue_page.shift(item, step)

                rows = [
                    ("Play this now", lambda: self._queue_play(qid, item), False),
                    ("Play next", lambda: moved(0), False),
                    ("Move up", lambda: moved(-1), True),
                    ("Move down", lambda: moved(1), True),
                    ("Remove", lambda: self.deck.queue_remove(qid, item), False),
                ]
            if self._likeable(item):
                rows.append(LIKE)
            rows.append(("Clear the queue", lambda: self.deck.queue_clear(qid), False))
        elif item and item.uri and item.kind != "folder":
            rows = [("Play now", lambda: self._play_row(page, item), False)]
            if item.kind not in ("radio", "shuffle_all"):
                rows += self._add_rows(item)
            if self._likeable(item):
                rows.append(LIKE)
        if page.held:
            rows.append(("Find playlists on Spotify too", page.ask_held, False))
        if page.sorting and (item or page.error):
            rows.append((f"Sort: {page.sorting.now}", lambda: self._open_sorts(page), False))
        if not rows:
            page.refresh()
            return
        rows.append(("Refresh this list", page.refresh, False))
        title = item.name if item else page.title
        if item and item.kind in ("play_all", "shuffle_all"):
            title = page.parent.name
        self._show_menu(title, rows, item.uri if item else "")

    @staticmethod
    def _likeable(item):
        return item.spotify and "://track/" in item.uri

    def _open_sorts(self, page):
        ways = list(page.sorting.ways)

        def row(words):
            mark = " *" if words == page.sorting.now else ""
            return (words + mark, lambda: page.sort_by(words), False)

        self._show_menu("Sort", [row(w) for w in ways])
        self.menu.cursor = ways.index(page.sorting.now)

    def _add_rows(self, item):
        return [
            ("Play next", lambda: self.deck.enqueue(item, "next", "Playing after this song."), False),
            ("Add to the end", lambda: self.deck.enqueue(item, "add", "Added to the queue."), False),
        ]

    def _on_menu(self, button):
        if button in ("up", "down"):
            self.menu.move(1 if button == "down" else -1)
        elif button == "a":
            menu = self.menu
            if not menu.pick() and self.menu is menu:
                self.menu = None
        elif button in ("b", "select"):
            self.menu = None

    def _queue_play(self, qid, item):
        if self.deck.queue_play(qid, item):
            self.show(DECK)

    def can_speak(self):
        return bool(self.voice and self.voice.installed)

    def _hear(self):
        """What was said becomes a search. It can be put right on the keyboard."""
        if not self.voice:
            return
        if self.screen == SEARCH and not self._words_asked and self.client.state == net.READY and self.can_speak():
            self._words_asked = True
            self._learn_words()
        got = self.voice.poll()
        self._duck(self.voice.state == LISTENING)
        if got and self.screen == SEARCH:
            text, problem = got
            if problem:
                self.deck.say(problem)
            else:
                self.search.query = text
                self.search.go()

    def _duck(self, listening):
        """Quieten the Brick's own music while it listens. Other speakers are never touched."""
        if not self.local or not self.local.on:
            self._quiet = False
            return
        if listening and not self._quiet:
            brick = self._brick_player() or {}
            if brick.get("playback_state") == "playing" and not brick.get("volume_muted"):
                self._quiet = self._ducked = True
                self.state.set("ducked", True)  # so a crash here is put right next time
                self.local.duck(True)
        elif self._quiet and not listening:
            self._quiet, self._unduck_due = False, 0.0
        if self._ducked and not self._quiet and self.local.text() == READY:
            if self.local.ducked is False:
                self._ducked = False
                self.state.set("ducked", False)
            elif self._clock() >= self._unduck_due:
                self._unduck_due = self._clock() + UNDUCK_AGAIN
                self.local.duck(False)

    def unmute(self):
        """For quitting: never leave the Brick muted."""
        if self._ducked and self.local and self.local.on and self.local.unduck_now():
            self._ducked = False
            self.state.set("ducked", False)

    def _learn_words(self):
        """The names of your own artists and albums are the likeliest things to be said."""
        names = []

        def asker(command):
            def got(result, error):
                if not error and isinstance(result, list):
                    names.extend(i.get("name") for i in result if isinstance(i, dict))
                    self.voice.favour(names)

            self.client.read(command, got, limit=500)

        asker("music/artists/library_items")
        asker("music/albums/library_items")

    def open_setup(self, back=DECK):
        """The settings page; B goes back to where it was opened from (the tape, or the Options page)."""
        self._setup_back = back
        self.setup.open()
        self.show(SETUP)

    def _try_settings(self):
        """Settings sent from the web page are tried first, and kept only if they work."""
        got = None if self._trial else self.setup.poll()
        if got:
            self._start_trial(got)
        self.setup.busy = bool(self._trial)
        if not self._trial:
            return
        new, old, until = self._trial
        if self.client.state == net.READY:
            self._trial = None
            self._keep_settings(new, old)
        elif self.client.state == net.AUTH_FAILED:
            self._undo_settings(old, "Music Assistant did not accept that token. Nothing was changed.")
        elif self._clock() >= until:
            self._undo_settings(old, "Could not reach that Music Assistant. Nothing was changed.")

    def _start_trial(self, new):
        server = new["server"] or self.config["server"]
        moved = server != self.config["server"]
        if moved and not new["token"]:
            # a server's id is public, so it can't prove a new address may have the saved token
            self.setup.status = "A new address needs its token too. Nothing was changed."
            return
        token = new["token"] or self.config.token()
        if not token:
            self.setup.status = "A token is needed. Nothing was changed."
            return
        old = {"server": self.config["server"], "token": self.config.token(), "expect": self.client.expect}
        if not new["token"] and self.client.state == net.READY:
            self._keep_settings(new, old)  # only the away settings changed
            return
        self.setup.status = "Trying it."
        self._trial = (new, old, self._clock() + TRIAL)
        base = server if moved or not self.link else self.link.base
        self.client.switch(base, token, "" if moved else self.client.expect)

    def _keep_settings(self, new, old):
        changes = {k: new[k] for k in ("server", "away_server", "away_audio") if new[k] and new[k] != self.config[k]}
        moved = "server" in changes
        try:
            # config.json last: until it is written, the old address is the one in use
            if new["token"]:
                self.config.save_token(new["token"])
            if new["away_id"]:
                self.config.save_away(new["away_id"], new["away_secret"])
            if changes:
                self.config.save(changes)
        except OSError as err:
            if new["token"] and old["token"]:
                try:
                    self.config.save_token(old["token"])
                except OSError:
                    pass
            self._undo_settings(old, f"It works, but could not be saved: {err.strerror or err}")
            return
        if moved:
            found = self.client.server_info.get("server_id") or ""
            self.client.expect = found
            self.state.set("server_id", found)
            if self.link:
                self.link.server_id, self.link.away = found, False
            if self.local:
                self.local.move(split_base(self.config["server"]).hostname, self.config["sendspin_port"])
        if self.link and (moved or new["away_id"] or "away_server" in changes or "away_audio" in changes):
            self.link.close()  # so the next time away uses the new details
        self.setup.close()
        self.setup.status = "Saved."

    def _undo_settings(self, old, why):
        self._trial = None
        self.setup.status = why
        base = self.link.base if self.link else old["server"]
        self.client.switch(base, old["token"], old["expect"])

    def option_tiles(self):
        """The Options page, after FM-1's first screen: (key, name, picture, what it holds, what is chosen)."""
        tiles = [
            ("music", "Music", "speaker", "Shuffle, repeat and where the sound goes", " ".join(self.deck.badges())),
            ("tape", "Tape", "cassette", "The tape, its shell and its label", SHELL_CHOICES[self.shell]),
            ("screen", "Screen", "screen", "Look, colour, dimmer and screen off", settings.shown(self.display)[0][1]),
            ("server", "Server", "link", "Music Assistant, token, away from home", ""),
        ]
        if self.extras and self.extras.possible:
            tiles.append(("extras", "Extras", "box", "Music on the Brick, voice, away from home", ""))
        return tiles

    def section_rows(self, key=None):
        """A section's rows: (name, what it is set to, what it does)."""
        key = key or self.section
        if key == "music":
            return [*self.deck.options(), *self._key_sounds_row(), *self._sound_row()]
        if key == "tape":
            return [
                ("TAPE", TAPES[self.tape], "Real, made of dots, or an icon and the cover"),
                ("SHELL", SHELL_CHOICES[self.shell], "Pick from pictures. Random: one for each song"),
                ("STICKER", STICKERS[self.sticker], "Artwork, or each shell's own real label"),
                ("Moving tape", "On" if self.tape_moves else "Off", "New song: old tape out, new one in"),
            ]
        if key == "screen":
            return [
                *settings.shown(self.display),  # with MESH in the VFD look
                ("Screen off", SCREEN_WORDS[self.screen_limit()], "While it plays and no button is pressed"),
                *self._led_row(),
            ]
        return []

    def shell_tiles(self):
        """The tape picker's tiles, as (key, name): Random first, then every shell, by a short name that fits under
        its picture (no word over 8 letters: a line of dot-matrix)."""
        return [("random", "Random"), *((key, PICKER_NAMES.get(key, name)) for key, name in SHELLS.items())]

    def _sound_row(self):
        if not self.local:
            return []
        chosen = dict(self._sound_choices()).get(self.local.output, "")
        here = self.local.output_here()
        what = "Where This Brick plays its music" if here else "Not plugged in, so the usual one for now"
        return [("Sound out", short_output(chosen), what)]

    def _sound_choices(self):
        """[(name, label)] to go round: the usual output, each one there now, and the chosen one if it is not."""
        out = [("", "System default"), *(self.local.outputs or [])]
        if self.local.output and self.local.output not in dict(out):
            out.append((self.local.output, self.state.get("sound_output_label") or "Chosen one"))
        return out

    def _choose_sound(self, step):
        choices = self._sound_choices()
        names = [name for name, _ in choices]
        at = names.index(self.local.output) if self.local.output in names else 0
        name, label = choices[(at + step) % len(choices)]
        self.state.set("sound_output", name)
        self.state.set("sound_output_label", label)
        was_on = self.local.on
        self.local.choose_output(name)
        if was_on:
            self.deck.say(f"This Brick plays through {short_output(label)} in a moment.")

    @property
    def key_sounds(self):
        return self.state.get("key_sounds", True) is not False

    def _key_sounds_row(self):
        if not self.sounds:
            return []
        return [
            ("Key sounds", "On" if self.key_sounds else "Off", "A clunk from each key, and a whirr as it winds"),
            ("Key volume", "%d of %d" % (self.key_volume, KEY_VOLUME_TOP),
             "%d is loudest. Only the key sounds, not the music" % KEY_VOLUME_TOP),
        ]

    @property
    def key_volume(self):
        level = self.state.get("key_volume", KEY_VOLUME_TOP)
        return level if type(level) is int and 1 <= level <= KEY_VOLUME_TOP else KEY_VOLUME_TOP

    def _look_for_sound_out(self):
        """While the Brick's player is on, it looks for its Sound out itself. While it is off, look
        now and then, so the key sounds move to the dongle when it is plugged in."""
        local = self._local
        if not (self.key_sounds and local is not None and local.output) or getattr(local, "on", False):
            return
        if self._clock() >= self._sound_look_due:
            self._sound_look_due = self._clock() + SOUND_LOOK
            local.look()  # in the background

    def _sound_out(self):
        """Where the key sounds go: the Brick's own Sound out while it is plugged in, else the usual one."""
        local = self._local
        if local is not None and local.output and local.output_here():
            return local.output
        return ""

    def sound(self, name, delay=0.0):
        """Play a key sound on the Brick, unless they are turned off."""
        if self.sounds and self.key_sounds:
            self.sounds.play(name, delay)

    def unsound(self, name):
        """A key sound still to come is not wanted after all."""
        if self.sounds:
            self.sounds.drop(name)

    def _whirr(self, button):
        """Whirr while the reels wind: from the press until the wind is done, as they turn."""
        if self.sounds and self.key_sounds:
            self._whirring = True
            self.sounds.wind("ffwd" if button == "right" else "rewind")

    def _follow_extras(self):
        said = self.extras.poll() if self.extras else None
        if said:
            self.deck.say(said)
            if not self.local and self._local and self._local.installed:
                self.local = self._local  # so it is on the speaker screen at once
                home = split_base(self.config["server"]).hostname, self.config["sendspin_port"]
                self.local.move(*(self.link.audio if self.link else home))  # the server may have changed since the start

    def _on_extras(self, button):
        rows = len(self.extras.extras)
        if button in ("up", "down"):
            self.extra_cursor = (self.extra_cursor + (1 if button == "down" else -1)) % rows
        elif button == "a":
            said = self.extras.press(self.extra_cursor)
            if said:
                self.deck.say(said)
        elif button in ("b", "start"):
            self.show(OPTIONS)

    @property
    def tape_moves(self):
        return self.state.get("tape_moves", True) is not False

    @property
    def tape(self):
        """How the tape is drawn: real, dots or icon (the TAPE option)."""
        chosen = self.state.get("tape")
        return chosen if chosen in TAPES else "real"

    @property
    def shell(self):
        """The SHELL option: a shell's name, or "random"."""
        chosen = self.state.get("shell")
        return chosen if chosen in SHELL_CHOICES else "random"  # a shell for each song, until one is chosen: Chris

    def shell_for(self, song):
        """The shell a song's tape is in: the chosen one, or for Random one the song picks (always the same), but
        for a song nobody saw coming (a new album): that one gets the shell picked for it ahead, by next_shell()."""
        if self.shell != "random":
            return self.shell
        if song not in self._shells:
            names = list(SHELLS)
            self._shells[song], self._spare = self._spare or names[zlib.crc32(song.encode()) % len(names)], None
            if len(self._shells) > 200:
                del self._shells[next(iter(self._shells))]
        return self._shells[song]

    def next_shell(self, after):
        """Random: the shell the song after `after` will get, picked now, while the queue does not say what that
        song is (an album's end), so that its tape loads ahead all the same. Master: a new album counts as known."""
        if self.shell != "random":
            return self.shell
        if self._spare is None:
            names = list(SHELLS)
            self._spare = names[zlib.crc32(f"{after}|next".encode()) % len(names)]
        return self._spare

    @property
    def sticker(self):
        chosen = self.state.get("sticker")
        return chosen if chosen in STICKERS else "art"

    def _on_section(self, button):
        rows = self.section_rows()
        if not rows:
            self.show(OPTIONS)
            return
        self.section_cursor = min(self.section_cursor, len(rows) - 1)
        name = rows[self.section_cursor][0]
        if button in ("up", "down"):
            self.section_cursor = (self.section_cursor + (1 if button == "down" else -1)) % len(rows)
        elif button in ("b", "start"):
            self.show(OPTIONS)
        elif button not in ("a", "left", "right"):
            return
        elif name in QUEUE_ROWS:
            self.deck.change_option(QUEUE_ROWS.index(name))
        elif name == "Sound out":
            self._choose_sound(-1 if button == "left" else 1)
        elif name == "SHELL":  # a grid of pictures, not a name to step through: Chris
            keys = [k for k, _ in self.shell_tiles()]
            self.shell_cursor = keys.index(self.shell) if self.shell in keys else 0
            self.show(SHELL_PICKER)
        elif name in ("TAPE", "STICKER"):
            key, choices, now = {"TAPE": ("tape", TAPES, self.tape), "STICKER": ("sticker", STICKERS, self.sticker)}[name]
            names = list(choices)
            step = -1 if button == "left" else 1
            self.state.set(key, names[(names.index(now) + step) % len(names)])
        elif name == "Moving tape":
            self.state.set("tape_moves", not self.tape_moves)
        elif name == "Screen off":
            limits = list(SCREEN_WORDS)
            self.state.set("screen_off", limits[(limits.index(self.screen_limit()) + 1) % len(limits)])
        elif name == "LEDs":
            self.state.set("leds", self.state.get("leds", True) is False)
        elif name == "Key sounds":
            self.state.set("key_sounds", not self.key_sounds)
            if not self.key_sounds:
                self._whirring = False
                self.sounds.hush()
        elif name == "Key volume":
            step = -1 if button == "left" else 1
            self.state.set("key_volume", (self.key_volume - 1 + step) % KEY_VOLUME_TOP + 1)
            self.sounds.loudness(self.key_volume / KEY_VOLUME_TOP)
            self.sound("play")  # so it can be heard how loud they are now
        elif settings.press_row(self.display, name, button):
            self.look = self.display.apply(self.look)

    def _on_shells(self, button):
        tiles = self.shell_tiles()
        self.shell_cursor = min(self.shell_cursor, len(tiles) - 1)
        if button == "a":
            self.state.set("shell", tiles[self.shell_cursor][0])
            self.show(SECTION)
        elif button in ("b", "start"):
            self.show(SECTION)
        else:
            self.shell_cursor = parts.grid_move(self.shell_cursor, len(tiles), SHELL_COLS, button)

    def _led_row(self):
        if not (self.leds and self.leds.possible):
            return []
        follow = self.state.get("leds", True) is not False
        return [("LEDs", "Artwork" if follow else "Off", "Lit like the artwork, or left to KNULLI")]

    def _light(self):
        if self.state.get("leds", True) is False:
            self.leds.restore()
            return
        n = self.deck.now()
        self.leds.show(self.colour_of(n) if n.title else None, n.state == "playing")

    def screen_limit(self):
        """Seconds until the screen goes off while the Brick plays, or 0 for never."""
        limit = self.state.get("screen_off", 60)
        return limit if limit in SCREEN_WORDS else 60

    def pace(self, held):
        """How many times a second there is a point in looking for something to do."""
        if self.power and self.power.dark:
            return DARK
        busy = held or self._clock() - self.last_press < RECENT or self.deck.cue or self.deck.winding
        if busy or (self.voice and self.voice.state != IDLE):
            return FAST
        return REELS if self.screen == DECK and self.deck.reel_speed() or self.bending else NORMAL

    def _on_setup(self, button):
        if button == "b":
            self.show(self._setup_back)
        elif button == "a" and (not self.setup.open_now or self.setup.locked):
            self.setup.close()
            self.setup.open()

    def _find_server(self):
        """Remember which server is ours, and look for a way to it when it can't be reached."""
        if self.client.state == net.READY:
            found = self.client.server_info.get("server_id") or ""
            if found and not self.client.expect and not self._trial:
                self.client.expect = found
                self.state.set("server_id", found)
                if self.link:
                    self.link.server_id = found
            # on the link: go back to the home network when it is there again, but changing
            # over stops the Brick's own player for a moment, so not while it is playing
            if self.link and self.link.away and self._clock() >= self._link_due and not self._brick_playing():
                self._link_due = self._clock() + HOME_CHECK
                self.link.check()
        elif self.link and not self._trial and self.client.state != net.NO_TOKEN and self._clock() >= self._link_due:
            self._link_due = self._clock() + LINK_CHECK
            self.link.check()
        if self.link and self.link.poll():
            self.client.set_base(self.link.base)
            if self.local:
                self.local.move(*self.link.audio)
            self.deck.say("Away from home. Using the private link." if self.link.away else "Back on the home network.")

    def _brick_playing(self):
        brick = self._brick_player()
        return bool(brick) and brick.get("playback_state") == "playing"

    def picture(self, url):
        return self.link.picture(url) if self.link else url

    def show(self, screen):
        if screen != self.screen and self.screen not in MENUS:
            self._came_from = self.screen
        self.menu = None
        if self.screen == SETUP and screen != SETUP:
            self.setup.close()
        if self.voice and self.screen == SEARCH and screen != SEARCH:
            self.voice.cancel()
        self.screen = screen
        if screen == SHELF:
            self.shelf.enter()
        elif screen == PLAYERS:
            ids = [p["player_id"] for p in self.rows()]
            self.player_cursor = ids.index(self.deck.selected) if self.deck.selected in ids else 0
            self._player_at = ids[self.player_cursor] if ids else None

    def rows(self):
        """The speaker screen: this Brick first, if it can play, then the others."""
        others = self.deck.choices()
        if not self.local:
            return others
        row = {**(self._brick_player() or {"player_id": BRICK}), "name": "This Brick", "is_brick": True}
        return [row] + [p for p in others if p["player_id"] != row["player_id"]]

    def _brick_player(self):
        """This Brick as Music Assistant sees it, once it is ready to play."""
        if not (self.local and self.local.on and self.local.text() == READY):
            return None
        mine = self.deck.by_client(self.local.client_id)
        return mine if mine and mine.get("available") and not mine.get("needs_setup") else None

    def _set_brick(self, on):
        self._want_brick = on
        self.state.set("brick_player", on)
        if on:
            self.local.start()
        else:
            self.local.stop()

    def press(self, button):
        """Handle one press. A held D-pad or volume button presses again by itself."""
        if self._woke_at is not None and self._clock() - self._woke_at < WAKE_LOG:
            log(f"{self._clock() - self._woke_at:.1f} s after waking: {button} on {self.screen}")
        self.last_press = self._clock()
        self.presses += 1
        if self.power and self.power.dark:
            self.power.wake()  # this press only brings the screen back
            return
        if button == "quit":
            self.quit = True
        elif self.deck.confirm:
            if button == "a":
                was_play = self.screen in (SHELF, SEARCH)
                self.deck.answer(True)
                if was_play or self.screen == PLAYERS:
                    self.show(DECK)
            elif button == "b":
                self.deck.answer(False)
        elif button == "r2":
            self.deck.nudge_volume(1)
        elif button == "l2":
            self.deck.nudge_volume(-1)
        elif self.menu:
            self._on_menu(button)
        elif self.screen == SETUP:
            self._on_setup(button)
        elif self.client.state in (net.NO_TOKEN, net.AUTH_FAILED) and self.screen == DECK and button == "start":
            self.open_setup()
        elif self.client.state == net.NO_TOKEN:
            return
        else:
            getattr(self, "_on_" + self.screen)(button)

    def _on_deck(self, button):
        d = self.deck
        if button == "a":
            if self.client.state in (net.LOST, net.AUTH_FAILED):
                self.client.use_token(self.config.token())
                d.say("Trying again.")
            else:
                said = d.play_pause()
                if said:
                    self.sound(said)  # on the press, not when Music Assistant answers
        elif button == "b":
            self.show(SHELF)
        elif button == "x":
            self.show(PLAYERS)
        elif button == "y":
            self.show(SEARCH)
        elif button == "l1":
            d.previous()
        elif button == "r1":
            d.next()
        elif button in ("left", "right"):
            if d.seek(1 if button == "right" else -1):
                self._whirr(button)
        elif button in ("up", "down"):
            d.nudge_volume(1 if button == "up" else -1)
        elif button == "select":
            d.toggle_mute()
        elif button == "logo":
            self._like_playing()
        elif button == "start":
            self.show(OPTIONS)

    def _on_options(self, button):
        tiles = self.option_tiles()
        self.option_cursor = min(self.option_cursor, len(tiles) - 1)
        key = tiles[self.option_cursor][0]
        if button in ("up", "down"):
            self.option_cursor = (self.option_cursor + (1 if button == "down" else -1)) % len(tiles)
        elif button in ("b", "start"):
            self.show(DECK)
        elif button == "x":
            self.show(PLAYERS)
        elif button != "a":
            return
        elif key == "server":
            self.open_setup(OPTIONS)
        elif key == "extras":
            self.show(EXTRAS)
        else:
            self.section, self.section_cursor = key, 0
            if key == "music" and self.local:
                self.local.look()  # so a dongle plugged in since is on the list
            self.show(SECTION)

    def _on_shelf(self, button):
        s = self.shelf
        if button in ("l1", "left"):
            s.switch(-1)
        elif button in ("r1", "right"):
            s.switch(1)
        elif button == "b":
            if not s.back():
                self.show(DECK)
        elif button == "start":
            self.show(DECK)
        elif button == "x":
            self.show(PLAYERS)
        elif button == "y":
            self.show(SEARCH)
        else:
            self._on_page(s.page, s.push, button)

    def _on_search(self, button):
        s = self.search
        if self.voice and self.voice.state != IDLE:
            if button == "select":
                self.voice.finish()
            elif button == "b":
                self.voice.cancel()
            elif button == "x":
                self.show(PLAYERS)
        elif button == "x":
            self.show(PLAYERS)
        elif button == "select" and s.typing and self.can_speak():
            self.voice.start()
        elif button == "b":
            if s.typing and s.query:
                s.delete()
            elif not s.back():
                self.show(self._came_from)
        elif not s.typing:
            if button == "y":
                s.typing = True
            elif button == "start":
                self.show(DECK)
            elif button in ("left", "right"):
                s.page.move(JUMP if button == "right" else -JUMP)
            else:
                self._on_page(s.page, s.push, button)
        elif button in ("up", "down"):
            s.move(0, 1 if button == "down" else -1)
        elif button in ("left", "right"):
            s.move(1 if button == "right" else -1, 0)
        elif button == "a":
            s.press()
        elif button == "start":
            s.go()
        elif button == "l1":
            s.delete()
        elif button == "r1":
            s.type(" ")
        elif button == "y":
            self.show(self._came_from)

    def _on_page(self, page, push, button):
        if button in ("up", "down"):
            page.move(1 if button == "down" else -1)
        elif button == "select":
            self._open_menu(page)
        elif button == "a":
            item = page.current()
            if item is None:
                if page.error:
                    page.refresh()
                return
            inside = self.shelf.page_for(item)
            if inside:
                push(inside)
                return
            if item.kind in ("queued", "played"):
                self._queue_play(self.queue_page.qid, item)
            elif item.kind == "now":
                self.show(DECK)
            else:
                self._play_row(page, item)

    def _after(self, page, item, parent):
        """The songs below this one, on an artist's page or in a folder. Albums and playlists play on by themselves."""
        depth = self.shelf.depth if self.screen == SHELF else len(self.search.stack)
        if parent or item.kind != "track" or depth < 2 or page is self.queue_page or item not in page.items:
            return None
        rest = page.items[page.items.index(item) + 1 :]
        return [i for i in rest if i.kind == "track" and i.uri][:LINE_UP]

    def _play_row(self, page, item):
        parent = page.parent if page.parent and page.parent.kind in ("album", "playlist") else None
        if item.kind in ("play_all", "shuffle_all"):
            parent = None
        if not self.deck.player():
            self.deck.say("Choose a speaker first.")
            self.show(PLAYERS)
        elif self.deck.play(item, parent, self._after(page, item, parent)):
            self.show(DECK)

    def _on_players(self, button):
        rows = self.rows()
        ids = [p["player_id"] for p in rows]
        at = self.player_row()
        brick = bool(rows) and rows[at].get("is_brick")
        if button in ("up", "down") and ids:
            step = 1 if button == "down" else -1
            self.player_cursor = min(len(ids) - 1, max(0, at + step))
            self._player_at = ids[self.player_cursor]
        elif button == "select" and brick and self.local.on:
            self._set_brick(False)
        elif button in ("a", "y") and brick and ids[at] == BRICK:
            # not a Music Assistant player yet, so the only thing to do is turn it on
            if self.local.on:
                self._want_brick = True
                self.deck.say(self.local.text())
            else:
                self._set_brick(True)
        elif button == "a" and ids:
            self._want_brick = False
            self.deck.choose(ids[at])
            self.show(self._came_from)
        elif button == "y" and ids:
            self.deck.transfer(ids[at])
        elif button in ("b", "x"):
            self.show(self._came_from)

    def player_row(self):
        """The highlighted row. It follows the speaker when the list changes order."""
        rows = self.rows()
        ids = [p["player_id"] for p in rows]
        if self._player_at == BRICK and rows and rows[0].get("is_brick"):
            self._player_at = ids[0]  # it has just joined Music Assistant, or left
        if self._player_at in ids:
            self.player_cursor = ids.index(self._player_at)
        return min(self.player_cursor, max(0, len(ids) - 1))
