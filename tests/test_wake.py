import time

from tapedeck import client as net
from tapedeck.config import State
from tapedeck.wake import Wake, asleep_so_far

ALBUM = "library://album/album1"


class Sleeper:
    installed, on, client_id = True, True, ""

    def __init__(self):
        self.restarts = 0

    def text(self):
        return ""

    def restart(self):
        self.restarts += 1


def sleep_for(rig, seconds):
    total = [0.0]
    rig.app.wake = Wake(lambda: total[0])
    total[0] += seconds


def test_only_a_real_sleep_counts():
    total = [319254.0]
    wake = Wake(lambda: total[0])
    assert wake.check() == 0
    total[0] += 0.3
    assert wake.check() == 0
    total[0] += 2870
    assert wake.check() == 2870 and wake.check() == 0


def test_asking_the_machine_never_fails():
    assert asleep_so_far() >= -1


def test_waking_reconnects_at_once_and_shows_the_real_song(rig):
    rig.play("den", ALBUM)
    old = rig.deck.now().title
    rig.app.local = Sleeper()
    ws = rig.client._ws
    sleep_for(rig, 1800)
    with rig.server._lock:
        rig.server._conns.clear()  # the old connection has gone quiet
        rig.server._load("den", 1)
        rig.server._set("den", "playing", elapsed=33)
    began = time.monotonic()
    rig.app.tick()
    assert rig.client.state == net.LOST  # nothing stale is shown as if it were live
    rig.until(lambda: rig.client.state == net.READY and rig.deck.loaded)
    assert time.monotonic() - began < 4 and rig.client._ws is not ws
    rig.until(lambda: rig.deck.now().title != old and rig.deck.now().elapsed >= 33)
    assert rig.app.local.restarts == 1


def test_waking_starts_no_music_by_itself(rig):
    rig.play("den", ALBUM)
    rig.press("a")
    rig.until(lambda: rig.deck.now().state == "paused")
    rig.server.faults["services_down"].add("spotify")
    rig.press("a")
    rig.until(lambda: rig.deck.rescue._hold)
    rig.server.calls.clear()
    sleep_for(rig, 600)
    rig.server.faults["services_down"].clear()
    rig.app.tick()
    rig.until(lambda: rig.client.state == net.READY and rig.deck.loaded)
    rig.run(0.5)
    assert not [c for c, _ in rig.server.calls if c.startswith("players/cmd") or "play_" in c.split("/")[-1]]


def test_a_command_waiting_for_an_answer_at_sleep_is_let_go(rig):
    rig.server.faults["delay"] = 0.5
    got = []
    rig.client.read("players/all", lambda r, e: got.append(e))
    sleep_for(rig, 600)
    rig.app.tick()
    assert len(got) == 1 and got[0].code == -1


def test_place_is_saved_while_playing(rig):
    rig.play("den", ALBUM)
    rig.until(lambda: "den" in (State(rig.folder).get("spots") or {}))


def test_a_wake_is_told_once_and_logged(rig, capsys):
    sleep_for(rig, 600)
    assert rig.app.check_wake() is True and rig.app.check_wake() is False
    rig.app.tick()
    rig.press("y")
    out = capsys.readouterr().out
    assert "woke after 600 s asleep" in out and "after waking: y on deck" in out and "after waking: (" in out


def test_presses_long_after_a_wake_are_not_logged(rig, capsys):
    rig.press("y")
    assert "after waking" not in capsys.readouterr().out


def test_the_main_loop_drops_presses_held_over_a_sleep():
    import inspect

    import main

    loop = inspect.getsource(main)
    assert "if app.check_wake():" in loop and "events = []" in loop and "inputs.reset()" in loop
    assert loop.index("events = pygame.event.get()") < loop.index("if app.check_wake():") < loop.index("for event in events:")


def test_a_dark_screen_comes_back_when_the_brick_wakes(rig):
    from test_app import FakePower

    rig.app.power = FakePower()
    rig.app.power.dark = True
    sleep_for(rig, 600)
    rig.app.check_wake()
    assert not rig.app.power.dark


def test_after_a_wake_no_button_is_left_held():
    import pygame

    from tapedeck.inputs import Inputs

    i = Inputs()
    i.feed(pygame.event.Event(pygame.JOYHATMOTION, value=(0, 1)), 0)  # up, let go while it slept
    i._held["start"] = 0
    i.reset()
    assert not i.holding
    assert i.feed(pygame.event.Event(pygame.JOYHATMOTION, value=(0, 1)), 1) == ["up"]
