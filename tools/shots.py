"""Draws every screen to shots/*.png using the pretend server. Opens no window, plays nothing."""

import os
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import pygame  # noqa: E402

from brick_ui import looks  # noqa: E402
from fakeserver.fake_ma import TOKEN, FakeMA  # noqa: E402
from tapedeck.app import SHELLS, TAPES, App  # noqa: E402
from tapedeck.client import Client  # noqa: E402
from tapedeck.config import Config, State  # noqa: E402
from tapedeck.extras import Extras  # noqa: E402
from tapedeck.ui import H, UI, W  # noqa: E402


class Session:
    def __init__(self, out, token=TOKEN, player="den", speed=10):
        self.out = out
        self.server = FakeMA(speed=speed).start()  # its clock keeps the speed it starts with
        self.temp = tempfile.TemporaryDirectory()
        state = State(self.temp.name)
        if player:
            state.set("player", player)
        config = Config(self.temp.name)
        config["server"] = self.server.url
        self.client = Client(self.server.url, token)
        self.app = App(self.client, config, state)
        self.display = pygame.display.set_mode((W, H))
        self.ui = UI(self.app, self.display, ROOT / "art", look=self.app.look)
        self.client.start()

    def run(self, seconds):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            self.app.tick()
            self.ui.frame(self.display)
            time.sleep(0.01)

    def press(self, *buttons):
        for b in buttons:
            self.app.press(b)
            self.run(0.05)

    def shot(self, name, wait=0.4):
        self.run(wait)
        (self.out / name).parent.mkdir(parents=True, exist_ok=True)
        pygame.image.save(self.display, str(self.out / f"{name}.png"))
        print(name)

    def close(self):
        self.client.stop()
        self.server.stop()
        self.temp.cleanup()


class Lights:
    """A Brick's lights, which do nothing here."""

    possible = True

    def show(self, _colour, _turning):
        pass


def main(out):
    out.mkdir(exist_ok=True)
    pygame.display.init()
    pygame.font.init()

    s = Session(out, token="")
    s.shot("01-no-token")
    s.close()

    s = Session(out, player=None)
    s.shot("02-choose-speaker", 1)
    s.close()

    s = Session(out)
    s.shot("03-nothing-playing", 1)
    with s.server._lock:
        s.server._play_media({"queue_id": "den", "media": "library://album/album1"})
    s.shot("04-playing", 4)
    s.press("logo")
    s.shot("04b-liked", 5)
    s.press("logo")
    s.shot("04c-menu")
    s.press("b")
    s.press("right", "right")
    s.shot("05-cueing", 0.8)
    s.run(1)
    s.press("b")
    s.shot("06-recent", 2)  # the tape comes out first
    s.press("r1", "r1", "down")
    s.shot("07-radio", 0.6)
    s.press("r1", "down", "a")
    s.shot("08-album", 0.6)
    s.press("down", "down", "down", "select")
    s.shot("08b-song-menu")
    s.press("b", "b", "select", "down", "down", "down", "a")
    s.shot("08e-sort")
    s.press("b", "a", "select")
    s.press("b", "r1", "r1", "r1")
    s.run(0.6)
    s.press("down", "down")
    s.shot("08c-queue")
    s.press("select")
    s.shot("08d-queue-menu")
    s.press("b", "l1", "l1", "l1")
    s.run(0.6)
    s.server.faults["fail"]["music/artists/library_items"] = (999, "Spotify rate limit")
    s.press("b", "r1")
    s.server.faults["fail"]["music/artists/library_items"] = (1, "This source is not answering")
    s.run(14)
    s.shot("09-error", 0.2)
    s.server.faults["fail"].clear()
    s.app.shelf.page.refresh()
    s.run(1)
    if s.app.shelf.depth == 1:
        s.press("a")
        s.run(1)
    s.press("down", "down")
    s.shot("09b-artist")
    s.press("y")
    for ch in "song":
        s.app.search.type(ch)
    s.shot("10-search")
    s.press("start")
    s.shot("11-results", 0.6)
    s.press("b", "b", "b")
    s.app.show("deck")
    s.app.leds = Lights()
    s.press("start")
    s.shot("11a-options")
    s.press("a", "a", "down", "a")
    s.shot("11b-music")
    s.press("b", "down", "a")
    s.shot("11g-tape")
    s.press("down", "a")
    s.shot("11h-pick-a-tape")
    s.press("right", "right", "down")
    s.shot("11i-pick-a-tape-moved")
    s.press("b", "b", "down", "a")
    s.shot("11j-screen")
    s.press("b")
    s.app.extras = Extras(s.temp.name, machine=lambda: "aarch64")
    s.shot("11e-options-all")
    s.app.show("extras")
    s.press("down")
    s.shot("11f-extras")
    s.app.extras = s.app.leds = None
    s.app.show("options")
    s.press("b")
    s.shot("11c-shuffle-on")
    s.app.open_setup()
    s.shot("11d-settings")
    s.press("b")
    s.press("x", "down")
    s.shot("12-speakers")

    class Local:
        installed, on, client_id = True, False, "brick"

        def text(self):
            return "Pairing code 123456. Type it into Music Assistant." if self.on else ""

        def stop(self):
            pass

    s.app.local = Local()
    s.press("up", "up", "up")
    s.shot("12b-this-brick-off")
    s.app.local.on = True
    s.shot("12c-this-brick-pairing")
    s.app.local = None
    s.press("down", "down", "up", "up", "down")
    s.press("y")
    s.shot("13-move")
    s.press("b", "b")
    with s.server._lock:
        s.server._play_media({"queue_id": "den", "media": "library://radio/radio0"})
    s.press("start")
    s.shot("14-radio-playing", 1)
    s.press("left")
    s.shot("15-message", 0.2)
    s.close()


def every_look(out):
    """The playing screen in each LOOK with each TAPE, and the Options page, a section and the tape picker."""
    out.mkdir(exist_ok=True)
    pygame.display.init()
    pygame.font.init()
    s = Session(out)
    s.run(1)
    with s.server._lock:
        s.server._play_media({"queue_id": "den", "media": "library://album/album1"})
    s.run(4)
    for name in looks.READY:
        s.app.display.set("look", name)  # as the LOOK row does, so the Screen section shows it (and MESH for VFD)
        s.app.look = s.app.display.apply(s.app.look)
        for tape in TAPES:
            s.app.state.set("tape", tape)
            s.shot(f"looks/{name}-{tape}", 0.6)
        s.app.show("options")
        s.shot(f"looks/{name}-options", 0.3)
        s.app.section = "screen"
        s.app.show("section")
        s.shot(f"looks/{name}-screen-section", 0.3)
        s.app.show("shells")
        s.shot(f"looks/{name}-pick-a-tape", 0.3)
        s.app.show("deck")
    s.app.display.set("look", "plain")
    s.app.look = s.app.display.apply(s.app.look)
    s.app.state.set("tape", "real")
    s.close()


def every_shell(out):
    """The playing screen with each SHELL, and the strip shells with the big label too."""
    out.mkdir(exist_ok=True)
    pygame.display.init()
    pygame.font.init()
    s = Session(out)
    s.run(1)
    with s.server._lock:
        s.server._play_media({"queue_id": "den", "media": "library://album/album1"})
    s.run(4)
    for n, shell in enumerate(SHELLS):
        s.app.state.set("shell", shell)
        s.shot(f"shells/{n:02d}-{shell}", 0.6)
        if s.ui.cassette._spec and s.ui.cassette._spec["label"] == "strip":
            s.app.state.set("sticker", "real")
            s.shot(f"shells/{n:02d}-{shell}-real-label", 0.6)
            s.app.state.set("sticker", "art")
    s.app.section = "tape"
    s.app.show("section")
    s.shot("shells/tape-section")
    s.app.show("shells")
    s.shot("shells/pick-a-tape")
    s.close()


if __name__ == "__main__":
    folder = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "shots"
    if sys.argv[2:] == ["looks"]:
        every_look(folder)
    elif sys.argv[2:] == ["shells"]:
        every_shell(folder)
    else:
        main(folder)
