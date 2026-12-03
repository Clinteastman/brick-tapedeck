"""Keeps your place when Music Assistant restarts.

Right after a restart a music service may not be loaded yet. Pressing play then makes
Music Assistant mark the whole list as not available, and it keeps that mark. So a
press made too early waits for the service. A list that is already marked is loaded
again in the same order, and the same song starts at the same point.
"""

from .errors import MEDIA_NOT_FOUND, friendly
from .media import domain

FRESH = 120.0  # how long after connecting a service may still be loading
LOOK_AGAIN = 3.0
HOLD_LIMIT = 120.0
PAGE = 500
CHUNK = 50
DEAD = 3
SPOT_LIFE = 12 * 3600.0
SAVE_EVERY = 30.0


def media_of(item):
    return item.get("media_item") or {}


def uri_of(item):
    return item.get("uri") or media_of(item).get("uri") or ""


def services(item):
    """The music services that can play this item. Empty when it is not known."""
    maps = media_of(item).get("provider_mappings") or []
    return {m.get("provider_instance") for m in maps if m.get("provider_instance")}


def job_ok(job):
    """True for a saved job that makes sense."""
    if not isinstance(job, dict):
        return False
    uris = job.get("uris")
    return (
        isinstance(uris, list)
        and bool(uris)
        and all(isinstance(u, str) and u for u in uris)
        and all(type(job.get(k)) is int and job[k] >= 0 for k in ("at", "seconds", "added", "full", "when"))
        and job["at"] < len(uris)
    )


class Rescue:
    def __init__(self, deck, state, clock, wall):
        self.deck, self.state = deck, state
        self._clock, self._wall = clock, wall
        self.connected_at = clock()
        self._spots = {k: v for k, v in (state.get("spots") or {}).items() if isinstance(v, list) and len(v) == 3}
        saved = state.get("rescue")
        self._jobs = {k: j for k, j in saved.items() if job_ok(j) and self._young(j["when"])} if isinstance(saved, dict) else {}
        self._tried = set()
        self._busy = {}
        self._epoch = 0
        self._turns = {}
        self._hold = None
        self._playing = None
        self._save_due = 0.0

    def _young(self, when):
        return 0 <= self._wall() - when <= SPOT_LIFE

    # what the user does always wins

    def mark(self, qid):
        """Where things stand. Work started at one mark stops once it has changed."""
        return self._epoch, self._turns.get(qid, 0)

    def touch(self, qid):
        """The user chose something else for this list, so leave it alone from here on."""
        self._turns[qid] = self._turns.get(qid, 0) + 1
        self._busy.pop(qid, None)
        self._tried.discard(qid)
        self._hold = None
        if qid in self._jobs:
            self._keep(qid, None)

    def reconnected(self):
        self.connected_at = self._clock()
        self._epoch += 1
        self._busy = {}
        self._tried = set()
        self._hold = None

    def busy(self, qid):
        return qid in self._busy

    # waiting for a service

    def when_ready(self, send, hold=None):
        """Send a command now, or once the service behind the current song has loaded.

        `hold` is what to send later. Without it the press is only answered with a message.
        """
        item = (self.deck.queue() or {}).get("current_item") or {}
        needed = services(item)
        if not needed or self._clock() - self.connected_at > FRESH:
            self._hold = None
            send()
            return
        qid = self.deck.queue_id()
        player, mark = self.deck.selected, self.mark(qid)

        def then(up):
            if player != self.deck.selected or mark != self.mark(qid):
                return
            if up:
                self._hold = None
                send()
                return
            self.deck.cue = None
            if not hold:
                self.deck.say("The music service is still starting. Try again in a moment.")
                return
            now = self._clock()
            self._hold = (player, needed, hold, qid, mark, now + LOOK_AGAIN, now + HOLD_LIMIT)
            self.deck.say("The music service is still starting. It will play when it is ready.")

        self._ask(needed, then)

    def _ask(self, needed, then):
        def got(found, error):
            if error or not isinstance(found, list):
                then(True)  # can't tell, so don't stand in the way
            else:
                then(any(p.get("instance_id") in needed and p.get("available", True) for p in found))

        self.deck.client.read("providers", got)

    def drop_hold(self):
        self._hold = None

    def tick(self):
        now = self._clock()
        if self._hold:
            player, needed, send, qid, mark, due, until = self._hold
            if player != self.deck.selected or mark != self.mark(qid) or self.deck.now().state == "playing":
                self._hold = None
            elif now >= until:
                self._hold = None
                self.deck.say("The music service has not come back. Press play to try again.")
            elif now >= due:
                self._hold = asked = (player, needed, send, qid, mark, now + LOOK_AGAIN, until)
                self._ask(needed, lambda up: self._look(up, asked))
        self._note_spot()

    def _look(self, up, asked):
        if up and self._hold and self._hold[:5] == asked[:5] and self.deck.now().state != "playing":
            self._hold = None
            asked[2]()

    # where you were

    def _note_spot(self):
        deck = self.deck
        q = deck.queue() or {}
        item = q.get("current_item") or {}
        qid, uri = q.get("queue_id"), uri_of(item)
        if deck.now().state == "playing" and not deck.cue and not deck.winding and uri:
            self._spots[qid] = [uri, int(deck.now().elapsed), int(self._wall())]
            self._playing = qid
            self._tried.discard(qid)
            if self._clock() >= self._save_due:
                self.save()  # in case the Brick goes to sleep and never wakes
        elif self._playing:
            self._playing = None
            self.save()

    def save(self):
        self._save_due = self._clock() + SAVE_EVERY
        self.state.later("spots", {k: list(v) for k, v in self._spots.items() if self._young(v[2])})

    def _place(self, qid, items):
        """Which item to start, and how far in."""
        at = (self.deck.queues.get(qid) or {}).get("current_index") or 0
        at = min(max(0, at), len(items) - 1)
        uri, seconds, when = self._spots.get(qid) or ("", 0, 0)
        same = [i for i, item in enumerate(items) if uri and uri_of(item) == uri]
        if same and self._young(when):
            return min(same, key=lambda i: abs(i - at)), seconds
        return at, 0

    # a list that is already marked

    def failed(self, qid, error, mark):
        """A playing command failed. Put the list right if that is why."""
        if not error or error.code != MEDIA_NOT_FOUND:
            return
        if mark == self.mark(qid) and qid not in self._busy and qid not in self._tried:
            self._gather(qid, [], mark)

    def _gather(self, qid, have, mark):
        def got(items, error):
            if error or not isinstance(items, list) or mark != self.mark(qid):
                return
            everything = have + items
            if len(items) >= PAGE:
                self._gather(qid, everything, mark)
                return
            # the server skips a few dead songs by itself, so fewer than this is not our case
            dead = sum(not i.get("available", True) for i in everything)
            if everything and dead >= min(DEAD, len(everything)):
                self._check(qid, everything, mark)

        self.deck.client.read("player_queues/items", got, queue_id=qid, limit=PAGE, offset=len(have))

    def _same_list(self, qid, count):
        """Nobody else has changed or started this list meanwhile."""
        q = self.deck.queues.get(qid) or {}
        return qid == self.deck.queue_id() and q.get("items") == count and q.get("state") != "playing"

    def _check(self, qid, items, mark):
        media = [i for i in items if uri_of(i)]
        if len(media) != len(items):
            return
        at, seconds = self._place(qid, media)

        def go():
            if mark != self.mark(qid) or not self._same_list(qid, len(items)):
                return
            self._tried.add(qid)
            job = {
                "uris": [uri_of(i) for i in media], "at": at, "seconds": int(seconds),
                "added": 0, "full": len(items), "when": int(self._wall()),
            }  # fmt: skip
            self._refill(qid, job, [media_of(i) or uri_of(i) for i in media])

        self._when_allowed(qid, uri_of(media[at]), services(media[at]), mark, go)

    def _when_allowed(self, qid, uri, needed, mark, go):
        """Go on if the service is up, and nobody else is using its one stream."""

        def then(up):
            if mark != self.mark(qid) or qid != self.deck.queue_id():
                return
            if not up:
                self.deck.cue = None
                self.deck.say("The music service is still starting. Press play again in a minute.")
            elif domain(uri) == "spotify" or any(domain(n) == "spotify" for n in needed):
                self.deck.unless_spotify_elsewhere(go)
            else:
                go()

        if needed:
            self._ask(needed, then)
        else:
            then(True)

    def waiting(self, qid):
        """True while a list is still to be put back here, so it must not be changed."""
        job = self._jobs.get(qid)
        playing = (self.deck.queues.get(qid) or {}).get("state") == "playing"
        return bool(job) and not playing and self._young(job["when"]) and self._ours(qid, job)

    def _ours(self, qid, job):
        # untouched, or as far as we got, or one chunk further that we did not hear about
        q = self.deck.queues.get(qid) or {}
        on_server, now = q.get("items") or 0, uri_of(q.get("current_item") or {})
        if on_server in (job["full"], job["added"], job["added"] + CHUNK):
            return True
        # the server may leave out a few, but a song that is not on the list means someone else's list
        return job["added"] <= on_server <= job["added"] + CHUNK and (not now or now in job["uris"])

    def again(self, qid):
        """Finish a list that could not be put back before. False if there is nothing to finish."""
        job = self._jobs.get(qid)
        if not job:
            return False
        if not self._young(job["when"]) or not self._ours(qid, job):
            self._keep(qid, None)
            return False
        mark = self.mark(qid)
        uri = job["uris"][job["at"]]
        service = uri.split("://")[0]
        needed = {service} if "--" in service else set()

        def go():
            if mark == self.mark(qid) and qid in self._jobs and not self.busy(qid):
                self._refill(qid, job, list(job["uris"]))

        self._when_allowed(qid, uri, needed, mark, go)
        return True

    def _keep(self, qid, job):
        # kept on disk until it is all back, so the list can't be lost half way
        if job:
            self._jobs[qid] = job
        else:
            self._jobs.pop(qid, None)
        self.state.set("rescue", {k: dict(j) for k, j in self._jobs.items()})

    def _refill(self, qid, job, media):
        mark = self._busy[qid] = self.mark(qid)
        self.deck.say("Putting your list back.")
        self.deck.start_cue("play")
        old = self._jobs.get(qid)
        self._keep(qid, job)

        def cleared(_result, error):
            if mark != self.mark(qid):
                return
            if error:
                if not old and error.code >= 0:
                    self._keep(qid, None)  # it said no, so the list was not touched
                self._stop(qid, error)
                return
            self._add(qid, job, media, 0, False, mark)

        self.deck.client.call("player_queues/clear", cleared, queue_id=qid, skip_stop=True)

    def _add(self, qid, job, media, start, plain, mark):
        chunk = (job["uris"] if plain else media)[start : start + CHUNK]

        def added(_result, error):
            if mark != self.mark(qid):
                return
            if error and error.code >= 0 and not plain:
                self._add(qid, job, media, start, True, mark)  # perhaps it only takes addresses
                return
            if error:
                self._stop(qid, error)
                return
            end = start + CHUNK
            if start <= job["at"] < end:
                self.deck.client.call(
                    "player_queues/play_index", self.deck.done, timeout=60.0,
                    queue_id=qid, index=job["at"], seek_position=job["seconds"],
                )  # fmt: skip
            if end < len(job["uris"]):
                self._keep(qid, {**job, "added": end})
                self._add(qid, job, media, end, False, mark)
            else:
                self._busy.pop(qid, None)
                self._keep(qid, None)

        self.deck.client.call("player_queues/play_media", added, timeout=60.0, queue_id=qid, media=chunk, option="add")

    def _stop(self, qid, error):
        self._busy.pop(qid, None)
        self.deck.cue = None
        self.deck.say(f"Your list is safe, but could not be put back yet. Press play to try again. {friendly(error)}")
