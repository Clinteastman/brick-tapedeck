"""Fetches cover pictures from the Music Assistant server only, off the main thread."""

import io
import queue
import threading
import urllib.request
from urllib.parse import urlsplit

import pygame

from .client import split_base
from .leds import main_colour
from .pixels import ready

KEEP = 12
LIMIT = 4 * 1024 * 1024


def _two(picture):
    """At least 2 x 2: pygame's smoothscale can read past the end of a picture 1 pixel high, and crash."""
    w, h = picture.get_size()
    return picture if w > 1 and h > 1 else pygame.transform.scale(picture, (max(w, 2), max(h, 2)))


def fill(picture, size):
    """Scale a picture to cover `size` and cut off what hangs over, keeping the middle."""
    picture = _two(picture)
    w, h = picture.get_size()
    k = max(size[0] / w, size[1] / h)
    big = pygame.transform.smoothscale(picture, (max(size[0], round(w * k)), max(size[1], round(h * k))))
    area = pygame.Rect((0, 0), size)
    area.center = big.get_rect().center
    return big.subsurface(area).copy()


def strongest(picture):
    """The picture's main colour, or None for a grey one."""
    small = pygame.transform.smoothscale(_two(ready(picture)), (48, 48))
    return main_colour([small.get_at((x, y))[:3] for x in range(48) for y in range(48)])


class Covers:
    def __init__(self, base, size, route=lambda url: url):
        self._route = route
        self._base = base
        self._size = size
        self._have = {}
        self._colours = {}
        self._jobs = queue.Queue()
        self._done = queue.Queue()
        threading.Thread(target=self._work, daemon=True).start()

    def get(self, url):
        """The picture, or None while it is loading or if there is none."""
        while not self._done.empty():
            got, picture, colour = self._done.get()
            self._have[got] = picture
            self._colours[got] = colour
            while len(self._have) > KEEP:
                gone = next(iter(self._have))
                self._have.pop(gone)
                self._colours.pop(gone, None)
        if not url or urlsplit(url).netloc != split_base(self._base()).netloc:
            return None
        if url not in self._have:
            self._have[url] = None
            self._jobs.put(url)
        return self._have[url]

    def loading(self, url):
        return url in self._have and url not in self._colours

    def colour(self, url):
        """The main colour of a picture that has loaded, else None."""
        return self._colours.get(url)

    def _work(self):
        while True:
            url = self._jobs.get()
            try:
                with urllib.request.urlopen(self._route(url), timeout=10) as reply:
                    data = reply.read(LIMIT + 1)
                if len(data) > LIMIT:
                    self._done.put((url, None, None))
                    continue
                picture = ready(pygame.image.load(io.BytesIO(data)))
                self._done.put((url, fill(picture, self._size), strongest(picture)))
            except Exception:  # noqa: BLE001 - a bad picture must never stop the music screen
                self._done.put((url, None, None))
