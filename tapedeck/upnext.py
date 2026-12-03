"""What is playing now and what comes next, and the small menu for changing it."""

import time

from .media import Item, media_artists, only_spotify
from .shelf import PAGE, Page

MOST = 500
BEHIND = 100  # songs already played that can be seen
EMPTY = "Nothing in the queue. Play something, or add songs with SELECT."


def queue_row(raw, kind="queued"):
    """One queue item as a list row, or None for something odd."""
    if not isinstance(raw, dict) or not raw.get("queue_item_id"):
        return None
    media = raw.get("media_item")
    media = media if isinstance(media, dict) else {}
    artist = media_artists(media)
    return Item(
        name=media.get("name") or raw.get("name") or "Untitled",
        sub=artist if raw.get("available", True) else f"{artist}, not available".lstrip(", "),
        kind=kind,
        uri=media.get("uri") or "",
        item_id=str(raw["queue_item_id"]),
        spotify=only_spotify(media),
    )


class QueuePage(Page):
    """What has played, what is playing and what comes next. Opens at the song that is playing, always fresh."""

    def __init__(self, client, deck, clock=time.monotonic):
        self._client, self._deck = client, deck
        super().__init__("Queue", self._ask, clock=clock)
        self.qid = None  # the list these rows came from
        self._base = self._now = 0
        self._want = PAGE
        self._keep = None

    @property
    def empty(self):
        return EMPTY if self._deck.loaded else "Loading."

    @empty.setter
    def empty(self, _words):
        pass

    def open(self):
        if not self.loading:
            self.refresh()

    def refresh(self):
        here = self.current()
        if not self.loading:
            self._keep = here.item_id if here and self._moved else None
        self._want = min(MOST, max(PAGE, len(self.items)))
        super().refresh()

    @property
    def playing(self):
        """The row that is playing, if it is there."""
        return next((n for n, i in enumerate(self.items) if i.kind == "now"), None)

    def move(self, step):
        super().move(step)
        here = self.current()
        if self.loading and here:
            self._keep = here.item_id  # moved while the list is on its way

    def _goes_to(self, item, step):
        now = self.playing
        if item not in self.items or now is None:
            return None
        at = self.items.index(item)
        to = now + 1 if step == 0 else at + step
        return to if at > now and now < to < len(self.items) else None

    def can_shift(self, item, step):
        return self._goes_to(item, step) is not None

    def shift(self, item, step):
        """Show a move at once, before the server answers."""
        at, to = self.items.index(item), self._goes_to(item, step)
        self.items.insert(to, self.items.pop(at))
        self.cursor, self._moved, self._keep = to, True, item.item_id

    def _settled(self):
        if not self._keep:
            self.cursor = self.playing or 0
            return
        self._moved = True
        for n, item in enumerate(self.items):
            if item.item_id == self._keep:
                self.cursor = n
                return
        self.cursor = min(self.cursor, max(0, len(self.items) - 1))

    def _ask(self, offset, done):
        deck = self._deck
        qid = deck.queue_id() if offset == 0 else self.qid
        queue = deck.queues.get(qid) or {}
        if not deck.player() or not queue.get("items"):
            self.qid = qid
            done([], 0, False, None)
            return
        if offset == 0:
            self._now = queue.get("current_index") or 0
            self._base = max(0, self._now - BEHIND)
        now, base, ticket = self._now, self._base, self._asked
        limit = max(self._want, now - base + PAGE) if offset == 0 else PAGE

        def got(raw, error):
            raw = raw if isinstance(raw, list) else []
            places = range(base + offset, base + offset + len(raw))
            rows = [queue_row(r, "played" if n < now else "now" if n == now else "queued") for n, r in zip(places, raw)]
            if not error and ticket == self._asked:
                self.qid = qid
            done([r for r in rows if r], len(raw), len(raw) >= limit, error)

        self._client.read("player_queues/items", got, queue_id=qid, limit=limit, offset=base + offset)


class Menu:
    """A few things to do with one row. `rows` are (words, do, stay) tuples."""

    def __init__(self, title, rows):
        self.title, self.rows = title, rows
        self.cursor = 0

    def move(self, step):
        self.cursor = (self.cursor + step) % len(self.rows)

    def pick(self):
        """Do the chosen thing. True if the menu stays open."""
        _, do, stay = self.rows[self.cursor]
        do()
        return stay
