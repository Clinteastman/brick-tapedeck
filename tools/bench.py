"""How long the playing screen takes to draw, with no display: python3 tools/bench.py [look] [tape] [seconds] [path] [screen]

For speed checks on the Brick while another program has the screen. The pretend server plays a song, the reels
turn, and each frame is drawn and finished in the look into a plain surface (no flip). Prints the median, the
95th percentile and the worst frame. Plays nothing.

path "gpu" times the CPU side of the GPU path: drawn straight on the frame and the true-colour pictures made, with
no GPU (sending the frame and the look's finish there come on top: about 1 to 3 ms on the Brick, by brick-ui).

screen times another screen than the playing one, e.g. "options" (its chosen picture moves) or "shells".
"""

import statistics
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import pygame  # noqa: E402

from fakeserver.fake_ma import TOKEN, FakeMA  # noqa: E402
from tapedeck.app import App  # noqa: E402
from tapedeck.client import Client  # noqa: E402
from tapedeck.config import Config, State  # noqa: E402
from tapedeck.ui import H, UI, W  # noqa: E402


class Loaded(pygame.Surface):
    """A loaded picture that can be "converted" with no display (it is already 32 bit with alpha)."""

    def convert(self, *_):
        return self

    def convert_alpha(self, *_):
        return self


def no_display():
    """Pictures load as Loaded, so the app's convert() calls work with no display."""
    load = pygame.image.load

    def loaded(*args, **kwargs):
        img = load(*args, **kwargs)
        out = Loaded(img.get_size(), pygame.SRCALPHA, 32)
        out.blit(img, (0, 0))
        return out

    pygame.image.load = loaded


class NoGpu:
    """Stands in for brick-ui's Screen on the GPU path: takes the frame and does nothing with it."""

    mode = "gpu"

    def __init__(self):
        self.surface = pygame.Surface((W, H), pygame.SRCALPHA, 32)

    def show(self, p, changed=None):
        p.over.clear()
        p.kept.clear()

    def forget(self, surf=None):
        pass

    def changed(self, surf, rects=None):
        pass


def main(look="plain", tape="real", seconds=20.0, path="cpu", screen_name="deck"):
    pygame.font.init()
    no_display()
    server = FakeMA(speed=10).start()
    temp = tempfile.TemporaryDirectory()
    state = State(temp.name)
    state.set("player", "den")
    state.set("tape", tape)
    config = Config(temp.name)
    config["server"] = server.url
    client = Client(server.url, TOKEN)
    app = App(client, config, state)
    try:
        from brick_ui import looks

        app.look = looks.make(look)
    except ImportError:  # Tape Deck before brick-ui: plain only
        pass
    if path == "gpu":
        gpu = NoGpu()
        ui = UI(app, gpu.surface, ROOT / "art")
        draw = lambda: ui.show(gpu)  # noqa: E731
    else:
        screen = pygame.Surface((W, H))
        ui = UI(app, screen, ROOT / "art")
        draw = (lambda: ui.frame(screen)) if hasattr(ui, "frame") else ui.draw
    client.start()
    with server._lock:
        server._play_media({"queue_id": "den", "media": "library://album/album1"})
    end = time.monotonic() + 4
    while time.monotonic() < end:  # until it plays
        app.tick()
        draw()
        time.sleep(1 / 24)
    if screen_name != "deck":
        app.show(screen_name)
    times = []
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        began = time.perf_counter()
        app.tick()
        draw()
        times.append(time.perf_counter() - began)
        time.sleep(max(0.0, 1 / 24 - times[-1]))  # the reels' pace
    client.stop()
    server.stop()
    temp.cleanup()
    times.sort()
    ms = [t * 1000 for t in times]
    print(f"{look} {tape} {path} {screen_name}: median {statistics.median(ms):.1f} ms, p95 {ms[int(len(ms) * 0.95)]:.1f} ms, worst {ms[-1]:.0f} ms, {len(ms)} frames")


if __name__ == "__main__":
    args = sys.argv[1:]
    main(*(args[:2]), *([float(args[2])] if len(args) > 2 else []), *(args[3:5]))
