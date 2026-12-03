"""Browsing and search: pages of items that load a bit at a time."""

import time

from .errors import friendly
from .media import Item, domain, flatten_search, make_items

PAGE = 50
NEAR_END = 10
STALE = 300.0
SEARCH_LIMIT = 20
PLAYLIST_LIMIT = 10
SLOW = 6.0  # the server gives up on a slow source at 8 seconds, then finishes it in the background
ASK_AGAIN = (8.0, 15.0, 30.0)
EXTRA_TIMEOUT = 25.0
JUMP = 8
LAST = {"internet_archive"}  # lots of home recordings, so below the other sources
EMPTY = {"Radio": "No saved stations. Find them under Sources."}
SEARCH_TYPES = ["track", "album", "artist", "radio"]  # playlists are slow on Spotify, so asked for on their own


class Page:
    """A list. `fetch(offset, done)` asks for more; done(items, has_more, error).

    `extras` are slower things to ask for once the list is showing, as (ask, again)
    pairs. What they find is added without moving the cursor. An answer that took so
    long that the server gave up is asked for again after each wait in `again`.
    `order(items)` says which kinds come first, and `match(item)` how well one fits.
    """

    def __init__(self, title, fetch, parent=None, clock=time.monotonic, empty="Nothing here", extras=(), order=None, match=None):
        self.empty = empty
        self._extras, self._order, self._match = extras, order, match
        self._moved = False
        self._waiting = []
        self._asking = 0
        self.note = ""
        self.title, self._fetch, self.parent = title, fetch, parent
        self._clock = clock
        self.items = []
        self.cursor = 0
        self.loading = False
        self.error = ""
        self.more = True
        self.loaded_at = None
        self._offset = 0
        self._last = None
        self._asked = 0

    def _settled(self):
        """The list has just been filled from its start."""

    def drop(self):
        """Ask for nothing more, and ignore what is still to come."""
        self._asked += 1
        self._waiting, self._asking, self.loading = [], 0, False

    def open(self):
        if self.loading:
            return
        if self.loaded_at is None or self._clock() - self.loaded_at > STALE:
            self.refresh()

    def refresh(self):
        self._load(0)

    def move(self, step):
        if self.items:
            self._moved = True
            self.cursor = min(len(self.items) - 1, max(0, self.cursor + step))
        if self.more and not self.loading and not self.error and self.cursor >= len(self.items) - NEAR_END:
            if self.loaded_at is not None:
                self._load(self._offset)

    def current(self):
        return self.items[self.cursor] if 0 <= self.cursor < len(self.items) else None

    def _load(self, offset):
        self._asked += 1
        ticket = self._asked
        self.loading, self.error = True, ""
        if offset == 0:
            self._waiting, self._asking, self.note = [], 0, ""
            self._moved = False

        def done(items, count, more, error):
            if ticket != self._asked:
                return
            self.loading = False
            if error:
                self.error = friendly(error)
                return
            if offset and items == self._last:
                self.more = False
                return
            self._last = items
            if offset == 0:
                head = []
                if self.parent and (items or self.parent.kind == "artist"):
                    head = [
                        Item(name, self.parent.name, kind, self.parent.uri, spotify=self.parent.spotify)
                        for name, kind in (("Play all", "play_all"), ("Shuffle all", "shuffle_all"))
                    ]
                self.items = head + items
                if self._order:
                    self._add([])
                self._settled()
                self.cursor = min(self.cursor, max(0, len(self.items) - 1))
                self._waiting = [(self._clock(), ask, again) for ask, again in self._extras]
            else:
                self.items += items
            self.more = more
            self._offset = offset + count
            self.loaded_at = self._clock()

        self._fetch(offset, done)


    @property
    def looking(self):
        return bool(self._waiting or self._asking)

    def tick(self):
        now = self._clock()
        due = [w for w in self._waiting if w[0] <= now]
        self._waiting = [w for w in self._waiting if w[0] > now]
        for _, ask, again in due:
            self._asking += 1
            ask(self._extra_done(self._asked, now, ask, again))

    def _extra_done(self, ticket, began, ask, again):
        def done(items, error, more=()):
            if ticket != self._asked:
                return
            now = self._clock()
            self._asking -= 1
            if again and now - began >= SLOW:
                self._waiting.append((now + again[0], ask, again[1:]))
            elif error:
                self.note = friendly(error)
            self._waiting += [(now, m, waits) for m, waits in more]
            self._add(items)

        return done

    def _add(self, items):
        here = self.current()
        uris = {i.uri for i in self.items}
        saved = {_same(i) for i in self.items if i.provider == "library"}
        fresh = []
        for i in items:
            if i.uri not in uris and _same(i) not in saved:
                fresh.append(i)
                uris.add(i.uri)
        both = self.items + fresh
        first = self._order(both) if self._order else ()
        kinds = list(dict.fromkeys(["play_all", "shuffle_all", *first, *(i.kind for i in both)]))
        fit = self._match or (lambda item: 0)
        self.items = sorted(both, key=lambda i: (kinds.index(i.kind), domain(i.provider) in LAST, -fit(i)))
        # only follow a row that was chosen: an untouched list stays at its top, the best match
        if self._moved and here in self.items:
            self.cursor = self.items.index(here)


def _same(item):
    """Spots something a service has that is already saved in the library."""
    return item.kind, item.name.casefold(), item.sub.casefold()


def paged(client, command, pages=True, **args):
    def fetch(offset, done):
        extra = {"offset": offset} if pages and offset else {}

        def got(result, error):
            raw = result if isinstance(result, list) else []
            done(make_items(raw), len(raw), pages and len(raw) >= PAGE, error)

        client.read(command, got, limit=PAGE, **extra, **args)

    return fetch


def artist_fetch(client, ids):
    """An artist's songs, then their albums. Either may be empty.

    For a saved artist the server only gives what is in the library.
    """

    def fetch(_offset, done):
        def got_albums(albums, error):
            def got_tracks(tracks, problem):
                raw = (tracks or []) + (albums or [])
                done(make_items(raw), len(raw), False, (error or problem) if not raw else None)

            client.read("music/artists/artist_tracks", got_tracks, limit=PAGE, **ids)

        client.read("music/artists/artist_albums", got_albums, limit=PAGE, **ids)

    return fetch


def artist_extras(client, item, ids):
    """The artist's top songs, and every album their music services have."""

    def asker(command, **args):
        def ask(done):
            def got(result, error):
                done([] if error else make_items(result), error)

            client.read(command, got, timeout=EXTRA_TIMEOUT, **args)

        return ask

    asks = [asker("music/artists/top_tracks", limit=PAGE, **ids)]
    for provider, item_id in item.sources:
        where = {"item_id": item_id, "provider_instance_id_or_domain": provider}
        asks.append(asker("music/artists/artist_albums", limit=4 * PAGE, **where))
    # the albums are worth asking for again: a slow service finishes them in the background
    return [(asks[0], ())] + [(ask, ASK_AGAIN) for ask in asks[1:]]


def search_one(client, query, types, limit, providers=None):
    def ask(done):
        def got(result, error):
            done([] if error else flatten_search(result), error)

        client.read("music/search", got, search_query=query, media_types=types, limit=limit, providers=providers)

    return ask


def search_fetch(client, query):
    """What the library has, which is quick."""

    def fetch(_offset, done):
        ask = search_one(client, query, [*SEARCH_TYPES, "playlist"], SEARCH_LIMIT, ["library"])
        ask(lambda items, error: done(items, len(items), False, error))

    return fetch


def search_extras(client, query):
    """Ask every music service by itself, so a slow one does not hold up the rest."""

    def sources(done):
        def got(found, error):
            names = [
                p["instance_id"]
                for p in found or []
                if p.get("type") == "music"
                and p.get("available", True)
                and "search" in (p.get("supported_features") or [])
                and p.get("instance_id")
            ]
            each = [[n] for n in names] or [None]  # None asks them all at once
            asks = [search_one(client, query, SEARCH_TYPES, SEARCH_LIMIT, n) for n in each]
            asks += [search_one(client, query, ["playlist"], PLAYLIST_LIMIT, n) for n in each]
            done([], None, [(a, ASK_AGAIN) for a in asks])

        client.read("providers", got, provider_type="music")

    return [(sources, ())]


def _words(text):
    return {w for w in "".join(c if c.isalnum() else " " for c in text.casefold()).split() if w not in ("the", "by")}


def search_match(query):
    """How many of the words searched for are in an item's name and artist."""
    wanted = _words(query)
    return lambda item: len(wanted & _words(f"{item.name} {item.sub}"))


def search_order(query):
    """Artists first when the search is an artist's name."""

    def order(items):
        named = any(i.kind == "artist" and i.name.casefold() == query.casefold() for i in items)
        return ("artist", "album", "track") if named else ("track", "album", "artist")

    return order


class Shelf:
    """The tabs, each with its own stack of pages."""

    def __init__(self, client, clock=time.monotonic, extra=()):
        self.client, self._clock = client, clock
        tabs = [
            ("Recent", paged(client, "music/recently_played_items", pages=False)),
            ("Playlists", paged(client, "music/playlists/library_items")),
            ("Radio", paged(client, "music/radios/library_items")),
            ("Albums", paged(client, "music/albums/library_items")),
            ("Artists", paged(client, "music/artists/library_items")),
            ("Sources", paged(client, "music/browse")),
        ]
        self.names = [n for n, _ in tabs]
        self._stacks = [[Page(n, f, clock=clock, empty=EMPTY.get(n, "Nothing here"))] for n, f in tabs]
        for page in extra:
            self.names.append(page.title)
            self._stacks.append([page])
        self.tab = 0

    @property
    def page(self):
        return self._stacks[self.tab][-1]

    @property
    def depth(self):
        return len(self._stacks[self.tab])

    def enter(self):
        self.page.open()

    def switch(self, step):
        self.tab = (self.tab + step) % len(self.names)
        self.page.open()

    def push(self, page):
        self._stacks[self.tab].append(page)
        page.open()

    def back(self):
        if self.depth > 1:
            self._stacks[self.tab].pop()
            return True
        return False

    def page_for(self, item):
        return open_item(self.client, item, self._clock)


def open_item(client, item, clock=time.monotonic):
    """The page inside an item, or None when the item is something to play."""
    ids = {"item_id": item.item_id, "provider_instance_id_or_domain": item.provider}
    if item.kind == "folder":
        return Page(item.name, paged(client, "music/browse", path=item.path), clock=clock)
    if item.kind == "album":
        return Page(item.name, paged(client, "music/albums/album_tracks", **ids), item, clock)
    if item.kind == "playlist":
        return Page(item.name, paged(client, "music/playlists/playlist_tracks", **ids), item, clock)
    if item.kind == "artist":
        extras = artist_extras(client, item, ids)
        return Page(item.name, artist_fetch(client, ids), item, clock, extras=extras, order=lambda _items: ("track", "album"))
    return None


ROWS = ["1234567890", "qwertyuiop", "asdfghjkl'", "zxcvbnm&-."]
ACTIONS = ["Space", "Delete", "Clear", "Search"]


class Search:
    """A D-pad keyboard, then a page of results. Only asks the server on Search."""

    def __init__(self, client, clock=time.monotonic):
        self.client, self._clock = client, clock
        self.query = ""
        self.row, self.col = 1, 0
        self.stack = []
        self.typing = True

    @property
    def page(self):
        return self.stack[-1] if self.stack else None

    def move(self, dx, dy):
        old = self.width()
        self.row = (self.row + dy) % (len(ROWS) + 1)
        new = self.width()
        self.col = (self.col * new // old + dx) % new

    def width(self):
        return len(ACTIONS) if self.row == len(ROWS) else len(ROWS[self.row])

    def press(self):
        if self.row < len(ROWS):
            self.type(ROWS[self.row][self.col])
            return
        action = ACTIONS[self.col]
        if action == "Space":
            self.type(" ")
        elif action == "Delete":
            self.delete()
        elif action == "Clear":
            self.query = ""
        else:
            self.go()

    def type(self, ch):
        if len(self.query) < 40 and not (ch == " " and not self.query):
            self.query += ch

    def delete(self):
        self.query = self.query[:-1]

    def go(self):
        query = self.query.strip()
        if not query:
            return
        extras = search_extras(self.client, query)
        page = Page(f"Search: {query}", search_fetch(self.client, query), clock=self._clock, extras=extras, order=search_order(query), match=search_match(query))
        for old in self.stack:
            old.drop()
        self.stack = [page]
        self.typing = False
        page.open()

    def push(self, page):
        self.stack.append(page)
        page.open()

    def back(self):
        """True when there was somewhere to go back to."""
        if self.typing:
            return False
        if len(self.stack) > 1:
            self.stack.pop()
        else:
            self.typing = True
        return True
