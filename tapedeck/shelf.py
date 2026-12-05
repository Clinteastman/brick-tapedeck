"""Browsing and search: pages of items that load a bit at a time."""

import time

from .errors import OFFLINE, TIMEOUT, friendly, is_rate_limit
from .media import Item, domain, flatten_search, make_items

PAGE = 50
NEAR_END = 10
STALE = 300.0
SEARCH_LIMIT = 20
FIND = 10  # one request to Spotify, which only allows a personal app so many searches a day
FIND_AFTER = 1.5  # top songs the server remembers come sooner than this
REST = 900.0  # no quick searches for a while when they are not quick
PLAYLIST_LIMIT = 10
SLOW = 6.0  # the server gives up on a slow source at 8 seconds, then finishes it in the background
ASK_AGAIN = (15.0, 30.0)
WAITED = 10.0  # then the list says it is still waiting
LATE = (40.0,)  # asked once more, when it came too slowly: after Music Assistant has stopped trying
EXTRA_TIMEOUT = 90.0  # Spotify can keep a list waiting for a minute. Asking twice would only make it slower
TOP, OTHER, FOUND = range(3)  # an artist's songs: the popular ones, then the rest, then ones found by a search
JUMP = 8
LAST = {"internet_archive"}  # lots of home recordings, so below the other sources
EMPTY = {"Radio": "No saved stations. Find them under Sources."}
SEARCH_TYPES = ["track", "album", "artist", "radio"]  # playlists are slow on Spotify, so asked for on their own


def _by(field, direction="desc"):
    return {"sort_field": field, "sort_direction": direction}


PLAYED = {"Recently played": _by("last_played"), "Most played": _by("play_count"), "Recently added": _by("timestamp_added")}
SORTS = {
    "Playlists": {"A to Z": {}, **PLAYED},
    "Radio": {"A to Z": {}, **PLAYED},
    "Albums": {"A to Z": {}, "Artist": _by("artist_name", "asc"), "Newest": _by("year"), "Oldest": _by("year", "asc"), **PLAYED},
    "Artists": {"A to Z": {}, **PLAYED},
}
# an artist's page is sorted here, as (kinds in order, what to sort by)
ARTIST_SORTS = {
    "Popular": (("track", "album"), lambda item, place: place),
    "Newest albums": (("album", "track"), lambda item, place: (not item.year, -item.year) if item.kind == "album" else place),
    "Oldest albums": (("album", "track"), lambda item, place: (not item.year, item.year) if item.kind == "album" else place),
    "A to Z": (("track", "album"), lambda item, place: item.name.casefold()),
}


class Sorting:
    """The ways a list can be sorted, and the one in use, which is remembered."""

    def __init__(self, ways, state=None, key=""):
        self.ways, self._state, self._key = ways, state, key
        kept = state.get(key) if state else None
        self.now = kept if isinstance(kept, str) and kept in ways else next(iter(ways))

    @property
    def how(self):
        return self.ways[self.now]

    def choose(self, words):
        self.now = words
        if self._state:
            self._state.set(self._key, words)


class Page:
    """A list. `fetch(offset, done)` asks for more; done(items, has_more, error).

    `extras` are slower things to ask for once the list is showing, as (ask, again, after).
    What they find is added without moving the cursor. An answer that took so long
    that the server gave up is asked for again after each wait in `again`.
    `order(items)` says which kinds come first, and `match(item)` how well one fits.
    `sorting` is how it can be sorted: by the server, or here when it is `ranked`.
    """

    def __init__(self, title, fetch, parent=None, clock=time.monotonic, empty="Nothing here", extras=(), order=None, match=None, sorting=None, ranked=False):
        self.empty = empty
        self.sorting, self._ranked, self._places = sorting, ranked, {}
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
        self.held = []  # asks that wait to be chosen, as they cost Spotify's shared allowance
        self.since = None  # when it began to wait for something

    def _settled(self):
        """The list has just been filled from its start."""

    def ask_held(self):
        """Ask the held ones now."""
        now = self._clock()
        # asked once more later: by then Music Assistant has the answer it finished in the background
        self._waiting += [(now, ask, LATE) for ask in self.held]
        self.held[:] = []  # the same list, which a search fills once it knows the services

    @property
    def waited(self):
        """True when it has been loading or looking for a long time."""
        busy = self.loading or self.looking
        if not busy:
            self.since = None
        elif self.since is None:
            self.since = self._clock()
        return busy and self._clock() - self.since >= WAITED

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

    def sort_by(self, words):
        self.sorting.choose(words)
        self.cursor, self._moved = 0, False
        if self._ranked and self.loaded_at is not None:
            self._add([])
        else:
            self.refresh()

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
        self.since = self._clock()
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
                self._places = {i.uri: (OTHER, n) for n, i in enumerate(items)}
                if self._order:
                    self._add([])
                self._settled()
                self.cursor = min(self.cursor, max(0, len(self.items) - 1))
                self._waiting = [(self._clock() + after, ask, again) for ask, again, after in self._extras]
            else:
                if self.sorting:  # a song played since the last part can move what is in this one
                    here = {i.uri for i in self.items}
                    items = [i for i in items if i.uri not in here]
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
        def done(items, error, more=(), level=OTHER):
            if ticket != self._asked:
                return
            now = self._clock()
            self._asking -= 1
            told_no = error and (error.code == TIMEOUT or is_rate_limit(error))
            if again and now - began >= SLOW and not told_no:
                self._waiting.append((now + again[0], ask, again[1:]))
            elif error:
                self.note = friendly(error)
            self._waiting += [(now, m, waits) for m, waits in more]
            self._add(items, level)

        return done

    def _place(self, items, level):
        """Remember where an artist's songs come, and return the ones that are not here yet."""
        known = {_same(i): i.uri for i in reversed(self.items) if i.kind == "track"}
        uris = {i.uri for i in self.items}
        fresh = []
        for n, item in enumerate(items, len(self._places)):  # after what is here at the same level
            song = item.kind == "track"
            uri = item.uri if item.uri in uris else known.get(_same(item)) if song else None
            if uri is None:
                fresh.append(item)
                uris.add(item.uri)
                if song:
                    known[_same(item)] = item.uri
            # a song already in the list moves up, and the list keeps the copy it has
            uri = uri or item.uri
            self._places[uri] = min(self._places.get(uri, (level, n)), (level, n))
        return fresh

    def _add(self, items, level=OTHER):
        here = self.current()
        if self._ranked:
            items = self._place(items, level)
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

        def by(item):
            if self._ranked:
                return self.sorting.how[1](item, self._places.get(item.uri, (OTHER, 0)))
            return -self._match(item) if self._match else 0

        self.items = sorted(both, key=lambda i: (kinds.index(i.kind), domain(i.provider) in LAST, by(i)))
        # only follow a row that was chosen: an untouched list stays at its top, the best match
        if self._moved and here in self.items:
            self.cursor = self.items.index(here)


def _same(item):
    """Spots something a service has that is already saved in the library."""
    return item.kind, item.name.casefold(), item.sub.casefold()


def paged(client, command, pages=True, sorting=None, **args):
    def fetch(offset, done):
        extra = {"offset": offset} if pages and offset else {}
        extra.update(sorting.how if sorting else {})

        def got(result, error):
            raw = result if isinstance(result, list) else []
            done(make_items(raw), len(raw), pages and len(raw) >= PAGE, error)

        client.read(command, got, limit=PAGE, **extra, **args)

    return fetch


class Rest:
    """Lets one quick search go at a time, and none for a while once Spotify is limiting them."""

    def __init__(self):
        self._until = None
        self._began = None

    def begin(self, now):
        """True when one may start now."""
        if self._began is not None or (self._until is not None and now < self._until):
            return False
        self._began = now
        return True

    def end(self, now, error):
        slow = now - self._began >= SLOW
        self._began = None
        if (slow or error) and not (error and error.code == OFFLINE):
            self._until = now + REST


def artist_fetch(client, ids):
    """An artist's songs, then their albums. Either may be empty.

    For a saved artist the server only gives what is in the library.
    """

    def fetch(_offset, done):
        if domain(ids["provider_instance_id_or_domain"]) == "spotify":
            done([], 0, False, None)  # it gives no songs here, and its albums can be slow
            return

        def got_albums(albums, error):
            def got_tracks(tracks, problem):
                raw = (tracks or []) + (albums or [])
                done(make_items(raw), len(raw), False, (error or problem) if not raw else None)

            client.read("music/artists/artist_tracks", got_tracks, limit=PAGE, **ids)

        client.read("music/artists/artist_albums", got_albums, limit=PAGE, **ids)

    return fetch


def _by_artist(raw, item_id):
    artists = raw.get("artists") if isinstance(raw, dict) else None
    return any(isinstance(a, dict) and str(a.get("item_id")) == item_id for a in artists or [])


def artist_extras(client, item, ids, clock, rest):
    """The artist's top songs, and every album their music services have.

    Spotify's top songs can be very slow, so a quick search shows some songs meanwhile.
    """
    top = {"asked": 0, "here": False}

    def asker(command, level=OTHER, again=True, **args):
        def ask(done):
            mine = None
            if level == TOP:
                mine = top["asked"] = top["asked"] + 1
                top["here"] = False

            def got(result, error):
                if mine == top["asked"] and result:
                    top["here"] = True
                done([] if error else make_items(result), error, level=level)

            # Spotify's top songs go through the shared allowance, and Music Assistant
            # already tries five times: asking again would only add to the queue
            (client.read if again else client.call)(command, got, timeout=EXTRA_TIMEOUT, **args)

        return ask

    def searcher(provider, item_id):
        def ask(done):
            if top["here"] or not rest.begin(clock()):
                done([], None)
                return

            def got(result, error):  # only for show until the top songs come
                rest.end(clock(), error)
                raw = (result or {}).get("tracks") or []
                done(make_items([d for d in raw if _by_artist(d, item_id)]), None, level=FOUND)

            # not `read`, which sends it again when Spotify says no
            client.call("music/search", got, timeout=EXTRA_TIMEOUT, search_query=item.name, media_types=["track"], limit=FIND, providers=[provider])  # fmt: skip

        return ask

    places = item.sources or (((item.provider, item.item_id),) if domain(item.provider) == "spotify" else ())
    out = [(asker("music/artists/top_tracks", TOP, again=False, limit=PAGE, **ids), (), 0)]
    for provider, item_id in places:
        where = {"item_id": item_id, "provider_instance_id_or_domain": provider}
        # worth asking for again: a slow service finishes them in the background
        out.append((asker("music/artists/artist_albums", limit=4 * PAGE, **where), ASK_AGAIN, 0))
    out += [(searcher(*where), (), FIND_AFTER) for where in places if domain(where[0]) == "spotify"]
    return out


def search_one(client, query, types, limit, providers=None, again=True):
    def ask(done):
        def got(result, error):
            done([] if error else flatten_search(result), error)

        how = {} if again else {"timeout": EXTRA_TIMEOUT}
        (client.read if again else client.call)("music/search", got, search_query=query, media_types=types, limit=limit, providers=providers, **how)

    return ask


def search_fetch(client, query):
    """What the library has, which is quick."""

    def fetch(_offset, done):
        ask = search_one(client, query, [*SEARCH_TYPES, "playlist"], SEARCH_LIMIT, ["library"])
        ask(lambda items, error: done(items, len(items), False, error))

    return fetch


def search_extras(client, query, held=None):
    """Ask every music service by itself, so a slow one does not hold up the rest.

    Music Assistant asks Spotify for playlists through its shared allowance, which
    Spotify often limits. Those asks go in `held`, to be made only when chosen.
    """
    held = [] if held is None else held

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
            spotify = [n for n in each if n and domain(n[0]) == "spotify"]
            asks += [search_one(client, query, ["playlist"], PLAYLIST_LIMIT, n) for n in each if n not in spotify]
            held[:] = [search_one(client, query, ["playlist"], PLAYLIST_LIMIT, n, again=False) for n in spotify]
            done([], None, [(a, ASK_AGAIN) for a in asks])

        client.read("providers", got, provider_type="music")

    return [(sources, (), 0)]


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

    def __init__(self, client, clock=time.monotonic, extra=(), state=None):
        self.client, self._clock, self._state, self._rest = client, clock, state, Rest()
        tabs = [
            ("Recent", "music/recently_played_items"),
            ("Playlists", "music/playlists/library_items"),
            ("Radio", "music/radios/library_items"),
            ("Albums", "music/albums/library_items"),
            ("Artists", "music/artists/library_items"),
            ("Sources", "music/browse"),
        ]
        self.names = [n for n, _ in tabs]
        self._stacks = []
        for name, command in tabs:
            sorting = Sorting(SORTS[name], state, f"sort_{name.lower()}") if name in SORTS else None
            fetch = paged(client, command, pages=name != "Recent", sorting=sorting)
            self._stacks.append([Page(name, fetch, clock=clock, empty=EMPTY.get(name, "Nothing here"), sorting=sorting)])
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
        return open_item(self.client, item, self._clock, self._state, self._rest)


def open_item(client, item, clock=time.monotonic, state=None, rest=None):
    """The page inside an item, or None when the item is something to play."""
    ids = {"item_id": item.item_id, "provider_instance_id_or_domain": item.provider}
    if item.kind == "folder":
        return Page(item.name, paged(client, "music/browse", path=item.path), clock=clock)
    if item.kind == "album":
        return Page(item.name, paged(client, "music/albums/album_tracks", **ids), item, clock)
    if item.kind == "playlist":
        return Page(item.name, paged(client, "music/playlists/playlist_tracks", **ids), item, clock)
    if item.kind == "artist":
        extras = artist_extras(client, item, ids, clock, rest or Rest())
        sorting = Sorting(ARTIST_SORTS, state, "sort_artist")
        return Page(item.name, artist_fetch(client, ids), item, clock, extras=extras, order=lambda _items: sorting.how[0], sorting=sorting, ranked=True)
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
        held = []
        extras = search_extras(self.client, query, held)
        page = Page(f"Search: {query}", search_fetch(self.client, query), clock=self._clock, extras=extras, order=search_order(query), match=search_match(query))
        page.held = held  # filled in once the services are known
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
