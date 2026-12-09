"""Start Tape Deck.  --fake runs it on the PC with a pretend server and no real speakers."""

import argparse
import signal
import sys
import tempfile
import time
from pathlib import Path

import pygame

HERE = Path(__file__).resolve().parent
LIGHTS_NOT_BACK = 4  # the launcher then puts them back
sys.path.insert(0, str(HERE))

from brick_ui import settings  # noqa: E402
from brick_ui.screen import Screen  # noqa: E402
from brick_ui.settings import Settings  # noqa: E402
from tapedeck.app import App  # noqa: E402
from tapedeck.client import Client  # noqa: E402
from tapedeck.config import Config, State  # noqa: E402
from tapedeck import heap  # noqa: E402
from tapedeck.extras import Extras  # noqa: E402
from tapedeck.inputs import Inputs  # noqa: E402
from tapedeck.leds import Leds  # noqa: E402
from tapedeck.link import Link  # noqa: E402
from tapedeck.localplayer import LocalPlayer  # noqa: E402
from tapedeck import pixels  # noqa: E402
from tapedeck.power import Power  # noqa: E402
from tapedeck.sounds import Sounds  # noqa: E402
from tapedeck.ui import H, UI, W  # noqa: E402
from tapedeck.voice import Voice  # noqa: E402


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--fake", action="store_true", help="use a pretend Music Assistant server")
    parser.add_argument("--window", action="store_true", help="run in a window")
    parser.add_argument("--seconds", type=float, default=0, help="stop by itself, for speed checks")
    parser.add_argument("--play", action="store_true", help="with --fake, start with music playing")
    parser.add_argument("--look", help="with --fake, start in this look (plain, vfd, dotmatrix), for speed checks")
    parser.add_argument("--tape", help="with --fake, draw the tape this way (real, dots, icon)")
    parser.add_argument("--premake", action="store_true",
                        help="make and keep the see-through shells' looks, then stop (for an install, with it closed)")
    opts = parser.parse_args()
    heap.tame()  # before the threads start
    if opts.premake:
        from tapedeck import warm

        sys.exit(warm.premake(HERE / "art", HERE / "cache"))  # next to state.json, where the app keeps them

    config, fake, temp = Config(HERE), None, None
    token, folder = config.token(), HERE
    if opts.fake:
        from fakeserver.fake_ma import TOKEN, FakeMA

        fake = FakeMA().start()
        fake.faults["start_delay"] = 2.5
        temp = tempfile.TemporaryDirectory()
        config, token, folder = Config(temp.name), TOKEN, temp.name
        config["server"] = fake.url
        if opts.look:
            Settings("tapedeck", Path(folder) / "brick-ui.json").set("look", opts.look)
        if opts.tape:
            State(folder).set("tape", opts.tape)
        if opts.play:
            State(folder).set("player", "den")
            fake._play_media({"queue_id": "den", "media": "library://album/album1"})

    pygame.font.init()
    full = not (opts.window or opts.fake or not config["fullscreen"])
    screen = Screen.open((W, H), fullscreen=full, title="Tape Deck")  # the GPU if there is one (BRICK_UI_RENDER)
    pygame.mouse.set_visible(bool(opts.window or opts.fake))
    if screen.mode == "gpu":
        pixels.FRAME = screen.surface  # no display mode: pictures take the frame's layout
    print(f"display {pygame.display.get_driver()} ({screen.mode}), SDL {pygame.get_sdl_version()}, Python {sys.version.split()[0]}")

    client = Client(config["server"], token)
    local = None if opts.fake else LocalPlayer(HERE, config)
    state = State(folder)
    link = None if opts.fake else Link(HERE, config, state.get("server_id") or "")
    clock, began, frames, worst, busy = pygame.time.Clock(), time.monotonic(), 0, 0.0, 0.0
    shown = app = ui = None
    lights_back = True
    try:
        display = None if opts.fake else settings.Settings("tapedeck")  # LOOK, COLOUR, DIMMER shared by the apps
        app = App(client, config, state, local, link=link, voice=Voice(HERE), power=None if opts.fake else Power(), leds=None if opts.fake else Leds(), extras=None if opts.fake else Extras(HERE), display=display, sounds=Sounds(HERE / "art" / "sounds"))
        app.sounds.start()  # at the first tick, after the first frame
        ui = UI(app, screen.surface, HERE / "art", look=app.look)
        inputs = Inputs()
        inputs.open()

        def leave(*_):
            app.quit = True

        signal.signal(signal.SIGTERM, leave)
        client.start()

        while not app.quit:
            now = time.monotonic()
            events = pygame.event.get()
            if app.check_wake():
                events = []  # pressed before the sleep, or as it woke: not meant for now
                inputs.reset()
            for event in events:
                for button in inputs.feed(event, now):
                    app.press(button)
            view = (app.screen, app.deck.confirm, app.deck.selected)
            if view != shown:
                shown = view
                inputs.settle()
            for button in inputs.repeats(now):
                app.press(button)
            app.tick()
            if not (app.power and app.power.dark):
                ui.show(screen)
            used = time.monotonic() - now
            frames, busy = frames + 1, busy + used
            if frames > 30:
                worst = max(worst, used)
            clock.tick(app.pace(inputs.holding))
            if opts.seconds and now - began > opts.seconds:
                break
    finally:
        span = time.monotonic() - began
        print(f"{frames / span:.1f} frames a second, {busy / max(1, frames) * 1000:.1f} ms each, worst {worst * 1000:.0f} ms")
        # the other programs first, so a hard stop now leaves nothing running
        if app:
            if app.power:
                app.power.close()
            if app.leds:
                lights_back = app.leds.close()
            app.setup.close()
            if app.extras:
                app.extras.close()
            app.voice.close()
            app.unmute()
            if app.sounds:
                app.sounds.close()
        if link:
            link.stop()
        if local:
            local.stop()
        if app:
            app.deck.rescue.save()
            state.flush()
        if local:
            local.stop(wait=True)
        client.stop()
        if fake:
            fake.stop()
        if ui:
            ui.cassette.close()  # its pictures made in the background, before the screen goes
        screen.close()  # its textures before pygame goes
        pygame.quit()
        if temp:
            temp.cleanup()
    if not lights_back:
        sys.exit(LIGHTS_NOT_BACK)


if __name__ == "__main__":
    main()
