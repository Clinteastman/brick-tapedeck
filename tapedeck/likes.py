"""Liking Spotify songs. Spotify's Liked Songs are the songs saved in Music Assistant's library."""

from dataclasses import dataclass, replace

from .errors import MEDIA_NOT_FOUND, friendly
from .media import domain

ADD_TIMEOUT = 90.0  # the server looks up everything about a song it adds
LOOK_TIMEOUT = 20.0
MOST = 200
BUSY = "Still saving that. Try again in a moment."


@dataclass(frozen=True)
class Mark:
    """What is known of one song."""

    liked: bool = False
    item_id: str = ""  # its number in the library, when it is there
    home: str = ""  # its Spotify address, which lasts when it leaves the library
    elsewhere: bool = False  # saved in another place, or another Spotify account, too


def mark_of(raw):
    """A Mark from the server's answer, or None for something that can't be liked."""
    if not isinstance(raw, dict) or raw.get("media_type") != "track":
        return None
    maps = [m for m in raw.get("provider_mappings") or [] if isinstance(m, dict)]
    ours = [m for m in maps if m.get("provider_instance") and m.get("item_id") and _is_spotify(m)]
    if not ours:
        return None
    main = next((m for m in ours if m.get("in_library")), ours[0])
    saved = raw.get("provider") == "library"
    return Mark(
        liked=saved and bool(main.get("in_library")),
        item_id=str(raw.get("item_id") or "") if saved else "",
        home=f"{main['provider_instance']}://track/{main['item_id']}",
        elsewhere=any(m.get("in_library") and m.get("provider_instance") != main["provider_instance"] for m in maps),
    )


def _is_spotify(mapping):
    return domain(mapping.get("provider_domain") or mapping.get("provider_instance")) == "spotify"


class Likes:
    def __init__(self, client, say):
        self._client, self._say = client, say
        self._asked = 0
        self._saving = set()
        self.clear()

    def clear(self):
        """Another server: nothing known here is about its songs."""
        self._marks = {}  # address to Mark, or None when it can't be known
        self._homes = {}  # address to Spotify address, as a library address goes when a song is unliked
        self._asking = {}  # address to the number of the question that counts

    def known(self, uri):
        return uri in self._marks or uri in self._asking

    def liked(self, uri):
        """True, False, or None when that is not known."""
        mark = self._marks.get(uri)
        return mark.liked if mark else None

    def forget(self):
        """Ask again about everything, as a like may have been made elsewhere."""
        self._marks = {u: m for u, m in self._marks.items() if u in self._saving}
        self._asking = {}

    def look(self, uri):
        if not uri or uri in self._asking or uri in self._saving:
            return
        self._asked += 1
        ticket = self._asking[uri] = self._asked

        def got(raw, error):
            if self._asking.get(uri) != ticket:
                return
            del self._asking[uri]
            old = self._marks.get(uri)
            if not error:
                self._keep(uri, mark_of(raw))
            elif error.code == MEDIA_NOT_FOUND and old:
                self._keep(uri, Mark(home=old.home))
            else:
                self._keep(uri, old)

        self._client.read("music/item_by_uri", got, timeout=LOOK_TIMEOUT, uri=self._homes.get(uri, uri))

    def like(self, uri):
        if not self._start(uri):
            return
        mark = self._marks.get(uri) or Mark(home=self._homes.get(uri, uri))
        home = mark.home
        self._marks[uri] = replace(mark, liked=True)

        def got(raw, error):
            self._saving.discard(uri)
            if error:
                self._undo(uri, error)
                return
            mark = mark_of(raw)
            self.forget()
            self._keep(uri, mark)
            self._say("Liked." if mark and mark.liked else "That could not be liked.")

        self._client.call("music/library/add_item", got, timeout=ADD_TIMEOUT, item=home)

    def unlike(self, uri):
        """Look the song up again first: what is taken out must be this song, as it is now, on this server."""
        mark = self._marks.get(uri)
        if not mark or not mark.liked:
            self._say("That has changed. Nothing was done.")
            return
        if not self._start(uri):
            return

        def looked(raw, error):
            now = None if error else mark_of(raw)
            if error or not now or now.home != mark.home or not now.liked or not now.item_id or now.elsewhere:
                self._saving.discard(uri)
                if not error:
                    self._keep(uri, now)
                if error:
                    self._say(friendly(error))
                elif now and now.elsewhere:
                    self._say("It is saved in another place too. Unlike it in the Spotify app.")
                else:
                    self._say("That has changed. Nothing was done.")
                return
            self._marks[uri] = replace(now, liked=False)
            self._client.call("music/library/remove_item", removed, timeout=ADD_TIMEOUT, media_type="track", library_item_id=now.item_id)

        def removed(_raw, error):
            self._saving.discard(uri)
            if error:
                self._undo(uri, error)
                return
            self.forget()
            self._keep(uri, Mark(home=mark.home))
            self._say("Not liked any more.")

        # once only, and not again if the connection goes: then nothing is done
        self._client.call("music/item_by_uri", looked, timeout=LOOK_TIMEOUT, uri=mark.home)

    def _keep(self, uri, mark):
        for store in (self._marks, self._homes):
            if len(store) > MOST:
                store.clear()
        self._marks[uri] = mark
        if mark:
            self._homes[uri] = mark.home

    def _start(self, uri):
        if uri in self._saving:
            self._say(BUSY)
            return False
        self._saving.add(uri)
        self._asking.pop(uri, None)  # an answer on its way is from before this
        return True

    def _undo(self, uri, error):
        """It may still have worked, so ask what is true."""
        self._marks.pop(uri, None)
        self._say(friendly(error))
        self.look(uri)
