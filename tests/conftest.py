import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fakeserver.fake_ma import TOKEN, FakeMA  # noqa: E402
from tapedeck.app import App  # noqa: E402
from tapedeck.cassette import Cassette  # noqa: E402
from tapedeck.client import Client  # noqa: E402
from tapedeck.config import Config, State  # noqa: E402


def pytest_configure(config):
    config.addinivalue_line("markers", "premake: let the see-through shells' looks be made while the tape sits")


@pytest.fixture(autouse=True)
def no_premake(request, monkeypatch):
    """Making every see-through shell's looks in the background while the tape sits would run on into later tests."""
    if "premake" not in request.keywords:
        monkeypatch.setattr(Cassette, "_premake", lambda self: None)


class Rig:
    """The real app joined to the pretend server."""

    def __init__(self, folder, token=TOKEN, player="den"):
        self.server = FakeMA(speed=20).start()
        self.folder = folder
        state = State(folder)
        if player:
            state.set("player", player)
        self.client = Client(self.server.url, token, backoff=(0.05,), retry_delays=(0.1, 0.2))
        self.app = App(self.client, Config(folder), state)
        self.deck = self.app.deck

    def start(self):
        self.client.start()
        self.until(lambda: self.deck.loaded and len(self.deck.queues) == 5)
        return self

    def until(self, check, seconds=6.0):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            self.app.tick()
            if check():
                return True
            time.sleep(0.005)
        raise AssertionError("timed out waiting")

    def run(self, seconds):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            self.app.tick()
            time.sleep(0.005)

    def press(self, *buttons):
        for b in buttons:
            self.app.press(b)
            self.app.tick()

    def play(self, queue, uri):
        with self.server._lock:
            self.server._play_media({"queue_id": queue, "media": uri})
        self.until(lambda: self.deck.queues[queue]["state"] == "playing")

    def close(self):
        self.client.stop()
        self.server.stop()


@pytest.fixture
def make_rig(tmp_path):
    rigs = []

    def make(**kw):
        rig = Rig(tmp_path, **kw)
        rigs.append(rig)
        return rig

    yield make
    for rig in rigs:
        rig.close()


@pytest.fixture
def rig(make_rig):
    return make_rig().start()
