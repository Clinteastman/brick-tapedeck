"""After a wake the same song can come back with a new picture address. Its picture stays meanwhile."""

import pytest

pygame = pytest.importorskip("pygame")

from tapedeck.deck import NowPlaying  # noqa: E402
from tapedeck.ui import UI  # noqa: E402


class Covers:
    def __init__(self):
        self.have, self.busy = {}, set()

    def get(self, url):
        return self.have.get(url)

    def loading(self, url):
        return url in self.busy


def ui_with(covers):
    ui = UI.__new__(UI)
    ui.covers, ui._last_cover = covers, None
    return ui


def song(url, title="Extra Life"):
    return NowPlaying(title=title, artist="Hexstatic", album="Master-View", image_url=url)


def test_the_same_song_keeps_its_picture_while_a_new_address_loads():
    covers, picture = Covers(), object()
    covers.have["http://ma/a"] = picture
    ui = ui_with(covers)
    assert ui._cover(song("http://ma/a")) is picture
    covers.busy.add("http://ma/b")
    assert ui._cover(song("http://ma/b")) is picture
    assert ui._cover(song("")) is picture  # sent for a moment with no picture at all


def test_another_song_does_not_borrow_it():
    covers, picture = Covers(), object()
    covers.have["http://ma/a"] = picture
    ui = ui_with(covers)
    ui._cover(song("http://ma/a"))
    covers.busy.add("http://ma/c")
    assert ui._cover(song("http://ma/c", title="Mi Mujer")) is None


def test_a_picture_that_failed_is_not_covered_up():
    covers, picture = Covers(), object()
    covers.have["http://ma/a"] = picture
    ui = ui_with(covers)
    ui._cover(song("http://ma/a"))
    assert ui._cover(song("http://ma/broken")) is None  # not loading: it has failed


def test_the_real_picture_takes_over_once_it_has_loaded():
    covers, old, new = Covers(), object(), object()
    covers.have["http://ma/a"] = old
    ui = ui_with(covers)
    ui._cover(song("http://ma/a"))
    covers.busy.add("http://ma/b")
    assert ui._cover(song("http://ma/b")) is old
    covers.busy.discard("http://ma/b")
    covers.have["http://ma/b"] = new
    assert ui._cover(song("http://ma/b")) is new
