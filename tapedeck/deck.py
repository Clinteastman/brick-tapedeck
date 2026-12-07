"""What is playing, where, and the commands that change it. No drawing here."""

import time
from dataclasses import dataclass

from . import client as net
from .errors import friendly
from .media import domain, only_spotify, source_name
from .rescue import Rescue

SEEK_WAIT = 0.6
SEEK_STEP = 10
WIND = 5
VOLUME_WAIT = 0.15
VOLUME_HOLD = 2.0
CUE_LIMIT = 30.0
LOAD_RETRY = 5.0
TOAST_TIME = 5.0
START_WATCH = 40.0  # how long after asking for a song a failed start is noticed
STARTED = 12.0  # this far in, it really is playing
QUICK = 4.0  # a speaker that drops a song does it sooner than this; later may be someone stopping it
GAVE_UP = 5.0  # speakers stop and start for a moment while they begin
SETTLE = 1.5  # what a Denon needs between stopping and starting
LINE_UP_WAIT = 10.0  # for the song to be seen playing before more is put behind it
LOADING = 6.0  # how long a Denon may take to start a song
REPEATS = {"off": "Off", "all": "All", "one": "One song"}
PLAYER_TYPES = ("player", "stereo_pair", "multi_channel", "group")
RECHECK = 10.0  # how often to ask again about a lost speaker: Music Assistant can mark it back without saying so


@dataclass
class NowPlaying:
    title: str = ""
    artist: str = ""
    album: str = ""
    duration: float = 0.0
    elapsed: float = 0.0
    state: str = "idle"
    source: str = ""
    image_url: str = ""
    key: str = ""
    year: int | None = None

    @property
    def live(self):
        return bool(self.title) and not self.duration


def addresses(item):
    """Every address a queue item's song goes by."""
    item = item or {}
    media = item.get("media_item") or {}
    out = {item.get("uri"), media.get("uri")}
    for m in media.get("provider_mappings") or []:
        for where in (m.get("provider_instance"), m.get("provider_domain")):
            out.add(f"{where}://{media.get('media_type') or 'track'}/{m.get('item_id')}")
    return out - {None, ""}


def _year(media):
    """The year the music came out, if the server knows it."""
    album = media.get("album") or {}
    year = album.get("year") or media.get("year")
    for thing in (album, media):
        day = (thing.get("metadata") or {}).get("release_date")
        if not year and isinstance(day, str) and day[:4].isdigit():
            year = int(day[:4])
    return year if isinstance(year, int) else None


@dataclass
class Cue:
    kind: str
    since: float
    key: str
    target: float = 0.0
    last: float = -1.0
    started: bool = False


@dataclass
class Confirm:
    text: str
    on_yes: object


@dataclass
class Start:
    """A song asked for here, until it is clear that it really plays."""

    qid: str
    player: str
    until: float
    ok: bool = False  # the server has said yes, so what plays from here on is the new song
    key: str = ""
    seen: float | None = None
    idle: float | None = None
    tried: bool = False


@dataclass
class Behind:
    """Songs to line up once the one in front of them is playing."""

    uri: str
    uris: list
    until: float = 0.0  # 0 until the server has said yes to the song in front
    edited: bool = False  # the list has been changed since, so nothing may be taken out of it


class Deck:
    def __init__(self, client, config, state, clock=time.monotonic, wall=time.time):
        self.client, self.config, self.state = client, config, state
        self._clock, self._wall = clock, wall
        self.players, self.queues = {}, {}
        self._anchors = {}
        self._got = {"players": False, "queues": False}
        self._load_due = None
        self.selected = state.get("player")
        self.toast = ""
        self._toast_until = 0.0
        self.confirm = None
        self.cue = None
        self._seek = None
        self._volume = None
        self._start = None  # a song being watched until it plays
        self._after = None  # what to do once a Denon has settled
        self._turn = 0  # the latest press that changes the song: work for an older one is dropped
        self._stopping = None  # a stop that has been sent and not answered, with what follows it
        self._left = (None, None)
        self._went = None
        self._lost = None  # a speaker that was told to be out of touch
        self._recheck = None  # when to ask again about the chosen speaker, while it is out of touch
        self._heading = None  # the song that next and previous are on their way to
        self._behind = {}  # for each list, the songs to put behind the one just asked for
        self.list_changes = 0
        self.rescue = Rescue(self, state, clock, wall)
        client.on_event = self._event
        client.on_state = self._state

    # data coming in

    def _new_turn(self):
        self._turn += 1
        self._left = self._stopping, self._after
        self._start = self._after = self._heading = self._stopping = None
        return self._turn

    def _state(self, state):
        self._new_turn()
        self._behind = {}
        self.cue = self._seek = self._volume = self.confirm = None
        self._got = {"players": False, "queues": False}
        self._load_due = self._recheck = None
        if state == net.READY:
            self.queues, self._anchors = {}, {}
            self.rescue.reconnected()
            self._load()

    @property
    def loaded(self):
        return all(self._got.values())

    def _load(self):
        self._load_due = None
        if not self._got["players"]:
            self.client.read("players/all", self._got_players)
        if not self._got["queues"]:
            self.client.read("player_queues/all", self._got_queues)

    def _load_failed(self, error):
        if self.client.state == net.READY:
            self.say(friendly(error))
            self._load_due = self._clock() + LOAD_RETRY

    def _got_players(self, result, error):
        if error:
            self._load_failed(error)
            return
        self.players = {p["player_id"]: p for p in result or [] if p.get("player_id")}
        self._got["players"] = True
        self.list_changes += 1

    def _got_queues(self, result, error):
        if error:
            self._load_failed(error)
            return
        for q in result or []:
            if q.get("queue_id"):
                self._store_queue(q)
        self._got["queues"] = True
        self.list_changes += 1

    def _event(self, event, object_id, data):
        if event in ("player_added", "player_updated") and isinstance(data, dict) and data.get("player_id"):
            self.players[data["player_id"]] = data
            if data.get("available") and data["player_id"] == self._lost:
                self._lost = None
                if data["player_id"] == self.selected:
                    self.say(f"{data.get('name', 'The speaker')} is back.")
        elif event == "player_removed":
            self.players.pop(object_id, None)
        elif event in ("queue_added", "queue_updated") and isinstance(data, dict) and data.get("queue_id"):
            self._store_queue(data)
        elif event == "queue_items_updated" and object_id == self.queue_id():
            self.list_changes += 1
        elif event == "queue_time_updated" and isinstance(data, (int, float)):
            self._anchor(object_id, float(data))

    def _ask_again(self, now):
        """While the chosen speaker is out of touch, ask about it now and then."""
        if not (self.out_of_touch and self.loaded and self.client.state == net.READY):
            self._recheck = None
        elif self._recheck is None:
            self._recheck = now + RECHECK
        elif now >= self._recheck:
            self._recheck = float("inf")  # one question at a time
            self.client.call("players/all", self._asked_again)

    def _asked_again(self, result, error):
        if self._recheck is not None:
            self._recheck = self._clock() + RECHECK
        if error or not isinstance(result, list):
            return
        for p in result:
            if isinstance(p, dict) and p.get("player_id") == self.selected:
                self._event("player_updated", self.selected, p)

    def _store_queue(self, q):
        qid = q["queue_id"]
        stamp = q.get("elapsed_time_last_updated")
        old = self._anchors.get(qid)
        elapsed = float(q.get("elapsed_time") or 0)
        before = self.queues.get(qid)
        self.queues[qid] = q
        if before and any(before.get(k) != q.get(k) for k in ("current_index", "items")) and qid == self.queue_id():
            self.list_changes += 1
        if old and old[2] == stamp and before and before.get("state") == q.get("state"):
            return
        if not old and q.get("state") == "playing" and stamp:
            late = self._wall() - stamp
            if 0 <= late <= 3600:
                elapsed += late
        self._anchor(qid, elapsed, stamp)

    def _anchor(self, qid, elapsed, stamp=None):
        now = self._clock()
        if stamp is None and qid in self._anchors:
            stamp = self._anchors[qid][2]
        self._anchors[qid] = (elapsed, now, stamp)
        if self.cue and qid == self.queue_id():
            self._cue_report(elapsed)

    # reading

    def player(self):
        return self.players.get(self.selected)

    def by_client(self, client_id):
        """The player for a Sendspin client.

        Music Assistant may give the player its own id. Where it keeps the client's
        id then changes from one connection to the next, so look in each place.
        """
        if not client_id:
            return None
        for p in self.players.values():
            ids = [o.get("output_protocol_id") for o in p.get("output_protocols") or []]
            ids += [o.get("protocol_id") for o in p.get("protocols") or []]
            ids.append(((p.get("device_info") or {}).get("identifiers") or {}).get("uuid"))
            if client_id in ids and p.get("type", "player") in PLAYER_TYPES:
                return p
        return self.players.get(client_id)

    def choices(self):
        out = [
            p
            for p in self.players.values()
            if p.get("available")
            and p.get("enabled", True)
            and not p.get("hide_in_ui")
            and not p.get("needs_setup")
            and p.get("type", "player") in PLAYER_TYPES
        ]
        return sorted(out, key=lambda p: (p.get("playback_state") != "playing", p.get("name", "").lower()))

    @property
    def out_of_touch(self):
        p = self.player()
        return bool(p) and not p.get("available")

    def queue_id(self, player_id=None):
        pid = player_id or self.selected
        for _ in range(4):
            p = self.players.get(pid)
            if not p:
                break
            up = p.get("synced_to") or p.get("active_group")
            if not up or up == pid:
                if p.get("active_source") in self.queues:
                    return p["active_source"]
                break
            pid = up
        return pid

    def queue(self):
        return self.queues.get(self.queue_id())

    def now(self):
        p = self.player()
        if not p:
            return NowPlaying()
        q, m = self.queue() or {}, p.get("current_media") or {}
        item = q.get("current_item") if q.get("active") else None
        state = p.get("playback_state") or "idle"
        out = NowPlaying(
            title=m.get("title") or "",
            artist=m.get("artist") or "",
            album=m.get("album") or "",
            duration=float(m.get("duration") or 0),
            elapsed=float(m.get("elapsed_time") or p.get("elapsed_time") or 0),
            state=state,
            image_url=m.get("image_url") or "",
            key=m.get("queue_item_id") or m.get("uri") or m.get("title") or "",
        )
        if item:
            out.title = out.title or item.get("name") or ""
            out.duration = out.duration or float(item.get("duration") or 0)
            out.key = item.get("queue_item_id") or out.key
            out.source = source_name((item.get("streamdetails") or {}).get("provider"))
            elapsed, at, _ = self._anchors.get(q["queue_id"], (0.0, self._clock(), None))
            out.elapsed = elapsed + (self._clock() - at if state == "playing" else 0)
        elif out.title:
            out.source = source_name(p.get("active_source"))
        media = (item or {}).get("media_item") or {}
        out.year = _year(media)
        if media.get("media_type") == "radio":
            out.duration = 0.0
        if self._seek:
            out.elapsed = self._seek[0]
        elif self.cue:
            out.elapsed = self.cue.target
        if out.duration:
            out.elapsed = min(out.elapsed, out.duration)
        out.elapsed = max(0.0, out.elapsed)
        return out

    def _song(self):
        q = self.queue() or {}
        item = q.get("current_item") if q.get("active") else None
        media = (item or {}).get("media_item") or {}
        return media if media.get("media_type") == "track" and only_spotify(media) else {}

    def coming(self):
        """The song after this one, as far as the queue says (title, artist, album, year), or None."""
        q = self.queue() or {}
        item = q.get("next_item") if q.get("active") else None
        media = (item or {}).get("media_item") or {}
        if not media.get("name"):
            return None
        artist = ", ".join(a.get("name") or "" for a in media.get("artists") or [])
        return media["name"], artist, (media.get("album") or {}).get("name") or "", _year(media)

    def song(self):
        """The address of the Spotify song that is playing, or "" for anything else."""
        return self._song().get("uri") or ""

    def song_name(self):
        """The name of that same song. `now` can be a moment ahead or behind."""
        return self._song().get("name") or "This song"

    def reel_speed(self):
        """How the reels turn: 1 is playing, more or less than that is winding, 0 is still."""
        if self._seek:
            return WIND if self._seek[2] > 0 else -WIND
        if self.cue:
            return {"next": WIND, "previous": -WIND}.get(self.cue.kind, 0)
        return 1 if self.now().state == "playing" else 0

    def volume(self):
        if self._volume:
            return self._volume[0]
        p = self.player()
        return p.get("volume_level") if p else None

    def say(self, text):
        self.toast = text
        self._toast_until = self._clock() + TOAST_TIME

    # commands

    def choose(self, player_id):
        self.cue = self._seek = self._volume = self.confirm = None
        self.rescue.drop_hold()
        self._new_turn()
        self.list_changes += 1
        self.selected = player_id
        self.state.set("player", player_id)

    def _usable(self):
        p = self.player()
        if self.client.state != net.READY:
            self.say("Not connected to Music Assistant.")
        elif not self.loaded:
            self.say("Still loading the speakers.")
        elif not p:
            self.say("Choose a speaker first.")
        elif not p.get("available"):
            self._lost = self.selected
            name = p.get("name", "that speaker")
            self.say(f"Music Assistant has lost touch with {name}. It often comes back in a few minutes.")
        else:
            return True
        return False

    def _command(self, command, **args):
        self.client.call(command, self.done, **args)

    def done(self, _result, error):
        if error:
            self.cue = None
            self.say(friendly(error))

    def start_cue(self, kind, target=0.0):
        self.cue = Cue(kind, self._clock(), self.now().key, target)

    def _transport(self, command, cue=None):
        """True if it was asked for."""
        if not self._usable():
            return False
        self._seek = None
        waiting = self._stopping or self._after
        self._new_turn()
        if waiting and command == "play_pause":
            self.cue = None  # it has been stopped already, so there is only the new song to call off
            return True
        if cue:
            self.start_cue(cue)
        player, qid = self.selected, self.queue_id()
        mark = self.rescue.mark(qid)
        if self.rescue.busy(qid):
            self.cue = None
            self.say("Still putting your list back.")
            return False

        def done(result, error):
            self.done(result, error)
            self.rescue.failed(qid, error, mark)

        def send(what=command):
            self.client.call(f"players/cmd/{what}", done, player_id=player)

        if command == "play_pause" and self.now().state == "playing":
            self.rescue.drop_hold()
            send()
        elif command == "play_pause":
            if not self.rescue.again(qid):
                # held as a plain play: a toggle sent late could pause something newer
                self.rescue.when_ready(send, hold=lambda: send("play"))
        else:
            self.rescue.when_ready(send)
        return True

    def _denon(self):
        """True for a Denon (HEOS) speaker that is played to by its own HEOS way."""
        p = self.player() or {}
        return domain(p.get("provider")) == "heos" and p.get("active_output_protocol") in (None, "", "native")

    def _denon_playing(self):
        """True too while a song is on its way, which shows as stopped for a moment."""
        if not self._denon():
            return False
        loading = self._went and self._went[0] == self.selected and self._clock() - self._went[1] < LOADING
        return bool(loading) or (self.player() or {}).get("playback_state") == "playing"

    def _from_still(self, turn, go):
        """Run a command that changes the song.

        Denon speakers often go silent when the song is changed while they play
        (music-assistant/support issue 6835), but start well from a stop. So stop first.
        """
        stop, after = self._left
        if after and self._denon():
            self._after = (after[0], turn, go)  # the stop for the press before will do
            return
        if stop and self._denon():
            stop[:] = [turn, go]
            self._stopping = stop
            return
        if not self._denon_playing():
            go()
            return
        self._stopping = stop = [turn, go]

        def stopped(_result, _error):
            if self._stopping is stop:
                self._stopping = None
                self._after = (self._clock() + SETTLE, *stop)

        self.client.call("players/cmd/stop", stopped, player_id=self.selected)

    def _begin(self, qid, command, then=None, **args):
        """Ask for a song and watch that it starts."""
        s = self._start = Start(qid, self.selected, self._clock() + START_WATCH)
        self._went = (self.selected, self._clock())

        def answered(result, error):
            self.done(result, error)
            if not error:
                s.ok = True
            elif self._start is s:
                self._start = self._heading = None
            if then:
                then(error)

        self.client.call(command, answered, timeout=60.0, queue_id=qid, **args)

    def _carry_on(self, qid):
        """Have Music Assistant follow the last song with similar ones, unless that was turned off here."""
        q = self.queues.get(qid) or {}
        if self.state.get("keep_playing", True) is not False and q and not q.get("autoplay_enabled"):
            self.client.call("player_queues/autoplay", lambda *_: None, queue_id=qid, autoplay_enabled=True)

    def _list_free(self, qid):
        """False, with a message, while a list that has to be put back could be spoiled."""
        if self.rescue.busy(qid):
            self.say("Still putting your list back.")
        elif self.rescue.waiting(qid):
            self.say("Your list is not back yet. Press A on the tape first.")
        else:
            return True
        return False

    def _step(self, by, cue):
        """Next or previous. A stopped speaker can only be given the neighbour to start."""
        q, qid = self.queue() or {}, self.queue_id()
        at, count = q.get("current_index"), q.get("items") or 0
        known = q.get("active") and at is not None and count
        heading = self._heading
        if known and heading and heading[0] == qid and heading[3] == at and self._clock() < heading[2]:
            start, at = at, heading[1]  # pressed again before the server has moved
        else:
            start, heading = at, None
        if known and by > 0 and at + by >= count and q.get("repeat_mode") in (None, "off"):
            more = q.get("autoplay_enabled")
            if not more or self._denon():  # a Denon could go silent if asked for a song that is not there yet
                if self._usable():
                    self.say("Finding something to follow. Try again in a moment." if more else "That is the last one in the queue.")
                return
        pending = heading or self._stopping or self._after
        if not (self._denon_playing() or (pending and self._denon())) or not known or not 0 <= at + by < count:
            self._transport("next" if by > 0 else "previous", cue)
            return
        if not self._usable() or self.rescue.busy(qid):
            return
        turn = self._new_turn()
        self._seek = None
        self._heading = (qid, at + by, self._clock() + LOADING, start)
        self.start_cue(cue)

        def go():
            self._begin(qid, "player_queues/play_index", index=at + by)

        self._from_still(turn, go)

    def play_pause(self):
        """Play or pause. Says which it asked for, "play" or "stop", or None if it could not."""
        self.cue = None
        stopping = bool(self._stopping or self._after) or self.now().state == "playing"
        if self._transport("play_pause"):
            return "stop" if stopping else "play"
        return None

    def next(self):
        self._step(1, "next")

    def previous(self):
        self._step(-1, "previous")

    def play(self, item, parent=None, after=None):
        """Play something. `after` is what to line up behind it, as items."""
        if not self._usable():
            return False
        if item.spotify or (parent and parent.spotify) or any(i.spotify for i in after or ()):
            return self.unless_spotify_elsewhere(lambda: self._play(item, parent, after))
        self._play(item, parent, after)
        return True

    def unless_spotify_elsewhere(self, go):
        """Do it, or ask first when Spotify is in use on another speaker. True if done."""
        busy = self.spotify_elsewhere()
        if busy:
            self.confirm = Confirm(
                f"Spotify can only play in one place. It is playing on {busy} now. Play it here instead?", go
            )
            return False
        go()
        return True

    @property
    def winding(self):
        return bool(self._seek)

    def _play(self, item, parent, after=None):
        if not self._usable():
            return
        self._seek = None
        qid = self.queue_id()
        turn = self._new_turn()
        self.start_cue("play")
        self.rescue.touch(qid)
        media, start = (parent.uri, item.uri) if parent and item is not parent else (item.uri, None)
        behind = self._behind[qid] = Behind(item.uri, [i.uri for i in after or ()])

        def go():
            self._begin(
                qid,
                "player_queues/play_media",
                line_up,
                media=media,
                start_item=start,
                option=None if after is None else "play",
                shuffle=True if item.kind == "shuffle_all" else None,
            )

        def line_up(error):
            if self._behind.get(qid) is not behind:
                return
            if error or not behind.uris:
                del self._behind[qid]
            else:
                # separately, so the song itself starts at once
                behind.until = self._clock() + LINE_UP_WAIT
            if not error:
                self._carry_on(qid)

        self._from_still(turn, go)

    def _line_up(self, now):
        """Put the songs behind the one just started, in place of what was still to come. What has played stays."""
        for qid, behind in list(self._behind.items()):
            if not behind.until:
                continue
            q = self.queues.get(qid) or {}
            there = behind.uri in addresses(q.get("current_item"))
            settled = there and q.get("index_in_buffer") in (None, q.get("current_index"))
            if not settled and now < behind.until:
                continue
            del self._behind[qid]

            def done(_result, error):
                if error:
                    self.say("Could not line up the songs after this one.")

            # if it can't be told where the song is, the end of the list is the safe place
            option = "replace_next" if settled and not behind.edited else "add"
            self.client.call("player_queues/play_media", done, timeout=60.0, queue_id=qid, media=behind.uris, option=option)

    def _edited(self, qid):
        if qid in self._behind:
            self._behind[qid].edited = True

    def spotify_elsewhere(self):
        mine = self.queue_id()
        for qid, q in self.queues.items():
            provider = ((q.get("current_item") or {}).get("streamdetails") or {}).get("provider")
            if qid != mine and q.get("state") == "playing" and domain(provider) == "spotify":
                return q.get("display_name") or "another speaker"
        return None

    # the queue

    def enqueue(self, item, option, words):
        """Add something after this song ("next") or at the end ("add")."""
        if not self._usable():
            return
        qid = self.queue_id()
        if self._list_free(qid):
            self._edited(qid)
            self.client.call(
                "player_queues/play_media", self._told(words), timeout=60.0, queue_id=qid, media=item.uri, option=option
            )

    # these are given the list the row came from, as the speaker's own list can change under it

    def _same_queue(self, qid):
        if not self._usable():
            return False
        if qid != self.queue_id():
            self.say("This speaker's queue has changed.")
            return False
        return self._list_free(qid)

    def queue_play(self, qid, item):
        """True once it is on its way."""
        if not self._same_queue(qid):
            return False
        if item.spotify:
            return self.unless_spotify_elsewhere(lambda: self._queue_play(qid, item))
        self._queue_play(qid, item)
        return True

    def _queue_play(self, qid, item):
        if not self._same_queue(qid):
            return
        turn = self._new_turn()
        self._seek = None
        self.start_cue("play")
        self._from_still(turn, lambda: self._begin(qid, "player_queues/play_index", index=item.item_id))

    def queue_move(self, qid, item, step):
        """Up (-1), down (1), or to the front of what is left (0). True if it was asked for."""
        if not self._same_queue(qid):
            return False
        self._queue_call("player_queues/move_item", qid, queue_item_id=item.item_id, pos_shift=step)
        return True

    def queue_remove(self, qid, item):
        if self._same_queue(qid):
            self._queue_call("player_queues/delete_item", qid, item_id_or_index=item.item_id)

    def queue_clear(self, qid):
        def go():
            if self._usable() and qid == self.queue_id() and not self.rescue.busy(qid):
                self._new_turn()
                self._behind.pop(qid, None)
                self.cue = None
                self.rescue.touch(qid)
                self._queue_call("player_queues/clear", qid)

        self.confirm = Confirm("Clear the queue and stop the music?", go)

    def _queue_call(self, command, qid, **args):
        self._edited(qid)
        self.client.call(command, self._told(""), queue_id=qid, **args)

    def _told(self, words):
        def done(result, error):
            self.done(result, error)
            if not error and words:
                self.say(words)
            self.list_changes += 1

        return done

    def transfer(self, target):
        """Offer to move what is playing here to another speaker."""
        source, p = self.queue_id(), self.players.get(target)
        if not self._usable() or not p:
            return
        goal = self.queue_id(target)
        if goal == source:
            self.say("It is already playing there.")
        elif not (self.queues.get(source) or {}).get("items"):
            self.say("There is nothing here to move.")
        else:
            here = self.player().get("name", "here")

            def go():
                self.rescue.touch(source)
                self.rescue.touch(goal)
                self._behind.pop(source, None)
                self._behind.pop(goal, None)
                self.choose(target)
                self.start_cue("play")
                self._command("player_queues/transfer", source_queue_id=source, target_queue_id=goal)

            self.confirm = Confirm(f"Move the music from {here} to {p.get('name')}?", go)

    def answer(self, yes):
        c, self.confirm = self.confirm, None
        if c and yes:
            c.on_yes()

    def forget_presses(self):
        """Nothing pressed earlier may take effect late."""
        self._new_turn()
        self._behind = {}
        self.cue = self._seek = self._volume = self.confirm = None
        self.rescue.drop_hold()

    # how it plays

    def options(self):
        """Rows for the options screen: (name, what it is set to, what it does)."""
        q = self.queue() or {}
        return [
            ("Shuffle", "On" if q.get("shuffle_enabled") else "Off", "Mix up the order of what is left to play"),
            ("Repeat", REPEATS.get(q.get("repeat_mode"), "Off"), "Off, all of it, or this song"),
            ("Keep playing", "On" if q.get("autoplay_enabled") else "Off", "Carry on with similar music at the end"),
        ]

    def change_option(self, row):
        if not self._usable():
            return
        q = self.queue()
        if not q:
            self.say("Play something first.")
            return
        qid = self.queue_id()
        if row == 0:
            self._command("player_queues/shuffle", queue_id=qid, shuffle_enabled=not q.get("shuffle_enabled"))
        elif row == 1:
            modes = list(REPEATS)
            now = q.get("repeat_mode")
            mode = modes[(modes.index(now) + 1) % len(modes)] if now in modes else "all"
            self._command("player_queues/repeat", queue_id=qid, repeat_mode=mode)
        else:
            on = not q.get("autoplay_enabled")
            self.state.set("keep_playing", on)
            self._command("player_queues/autoplay", queue_id=qid, autoplay_enabled=on)

    def badges(self):
        """Short words for the tape screen when shuffle or repeat is on."""
        q = self.queue() or {}
        out = ["Shuf"] if q.get("shuffle_enabled") else []
        return out + {"all": ["Rpt"], "one": ["Rpt 1"]}.get(q.get("repeat_mode"), [])

    def seek(self, direction):
        """Wind on or back. True if it will."""
        if not self._usable():
            return False
        n = self.now()
        if not n.title:
            return False
        if n.live:
            self.say("Live radio cannot be wound.")
            return False
        target = min(max(0.0, n.elapsed + direction * SEEK_STEP), max(0.0, n.duration - 2))
        self._seek = (target, self._clock() + SEEK_WAIT, direction)
        return True

    def nudge_volume(self, direction):
        if not self._usable():
            return
        now, level = self._clock(), self.volume()
        if level is None:
            self._command(f"players/cmd/volume_{'up' if direction > 0 else 'down'}", player_id=self.selected)
            return
        target = min(100, max(0, int(level) + direction * self.config["volume_step"]))
        due = self._volume[1] if self._volume and self._volume[1] else now + VOLUME_WAIT
        self._volume = (target, due, now + VOLUME_HOLD)

    def toggle_mute(self):
        if self._usable():
            muted = bool(self.player().get("volume_muted"))
            self._command("players/cmd/volume_mute", player_id=self.selected, muted=not muted)

    # time passing

    def tick(self):
        now = self._clock()
        if self.toast and now >= self._toast_until:
            self.toast = ""
        if self._load_due and now >= self._load_due:
            self._load()
        self._ask_again(now)
        if self._seek and now >= self._seek[1]:
            target, self._seek = int(self._seek[0]), None
            if self._usable() and not self.rescue.busy(self.queue_id()):
                self.start_cue("seek", target)
                player, qid = self.selected, self.queue_id()
                mark = self.rescue.mark(qid)

                def done(result, error):
                    self.done(result, error)
                    self.rescue.failed(qid, error, mark)

                def send():
                    self.client.call("players/cmd/seek", done, player_id=player, position=target)

                self.rescue.when_ready(send)
        if self._volume:
            target, due, until = self._volume
            if due and now >= due:
                self._volume = (target, None, until)
                self._command("players/cmd/volume_set", player_id=self.selected, volume_level=target)
            elif not due and now >= until:
                self._volume = None
        if self.cue:
            self._tick_cue(now)
        if self._after and now >= self._after[0]:
            _, turn, go = self._after
            self._after = None
            if turn == self._turn and self.client.state == net.READY:
                go()
        if self._behind and self.loaded and self.client.state == net.READY:
            self._line_up(now)
        if self._start:
            self._watch_start(now)
        self.rescue.tick()

    def _watch_start(self, now):
        """Some speakers sometimes drop a song as it starts. Ask once more, then say so."""
        s = self._start
        q = self.queues.get(s.qid) or {}
        if now >= s.until or s.player != self.selected or self.client.state != net.READY:
            self._start = None
            return
        if not s.ok:
            return  # what plays may still be the song before
        n, item = self.now(), q.get("current_item") or {}
        key = item.get("queue_item_id") or ""
        if s.key and key != s.key:
            self._start = None  # it has moved on
        elif n.state == "playing":
            s.seen, s.key, s.idle = s.seen if s.seen is not None else now, key, None
            if n.elapsed > STARTED or now - s.seen > STARTED:
                self._start = None
        elif n.state == "paused":
            self._start = None
        elif s.seen is not None and item:
            s.idle = s.idle if s.idle is not None else now
            if now - s.idle < GAVE_UP:
                return
            spotify = domain((item.get("streamdetails") or {}).get("provider")) == "spotify"
            if s.tried or s.idle - s.seen > QUICK or (spotify and self.spotify_elsewhere()):
                self._start, self.cue = None, None
                self.say("The speaker stopped soon after it started. Press A to try again.")
                return
            self.say("The speaker dropped it. Trying once more.")
            self.start_cue("play")
            self._begin(s.qid, "player_queues/play_index", index=q.get("current_index") or 0)
            if self._start:
                self._start.tried = True

    def _tick_cue(self, now):
        n = self.now()
        if n.state == "playing" and (self.cue.started or (n.key != self.cue.key and now - self.cue.since > 8)):
            self.cue = None
        elif now - self.cue.since > CUE_LIMIT:
            self.cue = None
            if n.state != "playing":
                self.say("Nothing has started yet. The music service may be slow.")

    def _cue_report(self, elapsed):
        """The tape is rolling once the server's clock moves forward near where we asked."""
        c = self.cue
        near = abs(elapsed - c.target) < 15 if c.kind == "seek" else elapsed < 30
        if near and 0 <= c.last < elapsed:
            c.started = True
        c.last = elapsed if near else -1.0
