import shutil
import subprocess
import threading
import time
from pathlib import Path

import pytest

from tapedeck.config import Config
from tapedeck.localplayer import LocalPlayer, describe, parse_status

ROOT = Path(__file__).resolve().parent.parent
BASH = next((p for p in (r"C:\Program Files\Git\bin\bash.exe", shutil.which("sh")) if p and Path(p).exists()), None)

# the player on the Brick


def test_status_lines():
    assert "211030" in describe(parse_status("connected=1\npaired_servers=0\npairing_code=211030\n"))
    assert "Not paired" in describe(parse_status("connected=1\npaired_servers=0\npairing_code="))
    assert "Looking" in describe(parse_status("connected=0\npaired_servers=1"))
    assert describe(parse_status("connected=1\npaired_servers=1\npairing_code=")) == "Ready."
    assert describe(None) == "Starting."


def test_missing_player_program_does_nothing(tmp_path):
    p = LocalPlayer(tmp_path, Config(tmp_path))
    p.start()
    assert not p.installed and not p.on
    p.stop()


def test_player_command_is_private(tmp_path):
    (tmp_path / "token.txt").write_text("secret")
    cmd = LocalPlayer(tmp_path, Config(tmp_path)).command()
    assert "homeassistant.local:8927" in cmd and "secret" not in " ".join(cmd)
    assert "--allow-unpaired" not in cmd and cmd[-2:] == ["--log-level", "warn"]


class FakeProcess:
    def __init__(self):
        self.code = None

    def poll(self):
        return self.code

    def terminate(self):
        self.code = 0


def test_player_starts_quietly_and_stops(tmp_path, monkeypatch):
    monkeypatch.setattr("tapedeck.localplayer.POLL", 0.02)
    (tmp_path / "vendor").mkdir()
    (tmp_path / "vendor" / "sendspin-cli").write_text("")
    process, asked = FakeProcess(), []
    reply = "connected=1\nclient_id=abc\npaired_servers=1\nplayer_volume_source=default\n"

    def ask(cmd, **_):
        asked.append(cmd[1:3])
        return subprocess.CompletedProcess(cmd, 0, stdout=reply)

    p = LocalPlayer(tmp_path, Config(tmp_path), run=lambda *a, **k: process, ask=ask)
    p.start()
    end = time.monotonic() + 3
    while p.text() != "Ready." and time.monotonic() < end:
        time.sleep(0.01)
    assert p.on and p.client_id == "abc" and ["player-vol", "30"] in asked
    p.stop()
    assert process.code == 0 and not p.on and p.text() == ""


class SlowProcess(FakeProcess):
    """Takes a while to stop, as a real one can."""

    def terminate(self):
        threading.Timer(0.4, lambda: setattr(self, "code", 0)).start()

    def kill(self):
        self.code = -9


@pytest.fixture
def slow_player(tmp_path):
    (tmp_path / "vendor").mkdir()
    (tmp_path / "vendor" / "sendspin-cli").write_text("")
    started = []

    def run(command, **_):
        started.append((command, SlowProcess(), [p.code for _, p, _ in started]))
        return started[-1][1]

    p = LocalPlayer(tmp_path, Config(tmp_path), run=run, ask=lambda c, **_: subprocess.CompletedProcess(c, 1, stdout=""))
    p.started = started
    yield p
    p.stop(wait=True)


def until(check, seconds=3):
    end = time.monotonic() + seconds
    while not check() and time.monotonic() < end:
        time.sleep(0.01)
    return check()


def test_moving_the_player_does_not_hold_up_the_screen(slow_player):
    p = slow_player
    p.start()
    began = time.monotonic()
    p.move("127.0.0.1", 18927)
    assert time.monotonic() - began < 0.2 and p.on
    assert until(lambda: len(p.started) == 2)
    assert "127.0.0.1:18927" in p.started[1][0]
    assert p.started[1][2] == [0]  # the old one had gone first


def test_turning_the_player_off_while_it_changes_over_wins(slow_player):
    p = slow_player
    p.start()
    p.restart()
    p.stop()
    time.sleep(0.8)
    assert not p.on and len(p.started) == 1 and p.started[0][1].code == 0


def test_an_old_player_dying_does_not_turn_the_new_one_off(slow_player, monkeypatch):
    monkeypatch.setattr("tapedeck.localplayer.POLL", 0.02)
    p = slow_player
    p.start()
    old = p.started[0][1]
    watch = threading.Event()
    p.stop(wait=True)
    p.start()
    p._watch(old, watch)  # the old watcher finishing late
    assert p.on and p._process is p.started[1][1]


def test_quitting_waits_for_the_player_to_stop(slow_player):
    p = slow_player
    p.start()
    p.stop(wait=True)
    assert p.started[0][1].code == 0


def test_a_player_that_will_not_stop_is_made_to(slow_player, monkeypatch):
    monkeypatch.setattr("tapedeck.localplayer.STOP_WAIT", 0.1)
    p = slow_player
    p.start()
    p.stop(wait=True)
    assert p.started[0][1].code == -9


# controls (need pygame)


@pytest.fixture
def inputs():
    pytest.importorskip("pygame")
    from tapedeck.inputs import Inputs

    return Inputs()


def event(kind, **kw):
    import pygame

    return pygame.event.Event(getattr(pygame, kind), **kw)


def test_brick_buttons(inputs):
    names = [inputs.feed(event("JOYBUTTONDOWN", button=n), 0)[0] for n in range(5, 13)]
    assert names == ["b", "a", "x", "y", "l1", "r1", "l2", "r2"]
    assert inputs.feed(event("JOYBUTTONDOWN", button=0), 0) == []


def test_start_and_select_quit(inputs):
    for first, second in ((13, 14), (14, 13)):
        inputs._held.clear()
        assert inputs.feed(event("JOYBUTTONDOWN", button=first), 0) == []
        assert inputs.feed(event("JOYBUTTONDOWN", button=second), 0) == ["quit"]


def test_select_alone_acts_when_let_go(inputs):
    assert inputs.feed(event("JOYBUTTONDOWN", button=13), 0) == []
    assert inputs.feed(event("JOYBUTTONUP", button=13), 0.1) == ["select"]
    assert inputs.feed(event("JOYBUTTONUP", button=13), 0.2) == []


def test_changing_screen_stops_a_held_button(inputs):
    inputs.feed(event("JOYHATMOTION", value=(0, 1)), 0)
    inputs.settle()
    assert inputs.repeats(9) == []
    inputs.feed(event("JOYHATMOTION", value=(0, 0)), 9)
    assert inputs.feed(event("JOYHATMOTION", value=(0, 1)), 10) == ["up"]


def test_dpad_repeats_while_held_then_stops(inputs):
    assert inputs.feed(event("JOYHATMOTION", value=(0, -1)), 0) == ["down"]
    assert inputs.repeats(0.1) == []
    assert inputs.repeats(0.5) == ["down"]
    assert inputs.feed(event("JOYHATMOTION", value=(0, 0)), 0.6) == []
    assert inputs.repeats(5) == []


def test_play_button_does_not_repeat(inputs):
    inputs.feed(event("JOYBUTTONDOWN", button=6), 0)
    assert inputs.repeats(9) == []


def test_stick_presses_once(inputs):
    assert inputs.feed(event("JOYAXISMOTION", axis=0, value=0.9), 0) == ["right"]
    assert inputs.feed(event("JOYAXISMOTION", axis=0, value=0.95), 0) == []
    assert inputs.feed(event("JOYAXISMOTION", axis=0, value=0.0), 0) == []


def test_other_brick_has_shifted_numbers():
    pytest.importorskip("pygame")
    from tapedeck.inputs import button_map

    assert button_map("TRIMUI Brick Controller")[5] == "a"
    assert button_map("TRIMUI Brick Pro Controller")[6] == "a"


def test_tape_moves_from_left_to_right():
    pytest.importorskip("pygame")
    from tapedeck.cassette import roll_sizes

    start, half, end = roll_sizes(0), roll_sizes(0.5), roll_sizes(1)
    assert start[0] > half[0] > end[0] and start[1] < half[1] < end[1]
    assert half[0] == pytest.approx(half[1])
    assert roll_sizes(7) == end


def test_covers_only_come_from_the_server():
    pytest.importorskip("pygame")
    from tapedeck.covers import Covers

    c = Covers(lambda: "http://10.0.0.1:8095", 80)
    assert c.get("http://example.com/a.png") is None and not c._have
    assert c.get("") is None


# install and uninstall


def sh(script, *args):
    return subprocess.run([BASH, str(script), *args], capture_output=True, text=True)


@pytest.mark.skipif(not BASH, reason="no shell")
def test_uninstall_removes_only_this_app(tmp_path):
    ports = tmp_path / "ports"
    app = ports / "tapedeck"
    (app / "tapedeck").mkdir(parents=True)
    (app / "tapedeck" / "deck.py").write_text("")
    (app / "token.txt").write_text("x")
    (ports / "Tape Deck.sh").write_text("")
    (ports / "SideB.sh").write_text("")
    (ports / "sideb").mkdir()
    shutil.copy(ROOT / "port" / "uninstall", app / "uninstall")
    done = sh((app / "uninstall").as_posix())
    assert done.returncode == 0 and "delete its token" in done.stdout
    assert sorted(p.name for p in ports.iterdir()) == ["SideB.sh", "sideb"]


@pytest.mark.skipif(not BASH, reason="no shell")
@pytest.mark.parametrize("name", ["other", "tapedeck"])
def test_uninstall_refuses_the_wrong_folder(tmp_path, name):
    folder = tmp_path / name
    folder.mkdir()
    shutil.copy(ROOT / "port" / "uninstall", folder / "uninstall")
    assert sh((folder / "uninstall").as_posix()).returncode == 1
    assert (folder / "uninstall").exists()


def test_scripts_use_unix_line_endings():
    for name in ("port/Tape Deck.sh", "port/uninstall", "tools/deploy.sh"):
        assert b"\r" not in (ROOT / name).read_bytes()


# labels


def test_every_label_has_its_three_layers():
    pytest.importorskip("pygame")
    from tapedeck.cassette import AGES, LABELS

    names = {p.name for p in (ROOT / "art" / "labels").glob("*.png")}
    assert names == {
        f"{kind}{s}{n}.png" for kind in ("shape", "wear", "under") for s in range(len(AGES) + 1) for n in range(LABELS)
    }


def test_same_tape_always_wears_the_same_way():
    pytest.importorskip("pygame")
    from tapedeck.cassette import look_for

    assert look_for("Small Hours", 2) == look_for("Small Hours", 2)
    assert len({look_for(f"album {i}", 2) for i in range(60)}) == 6
    assert {look_for(f"album {i}", 2)[0] for i in range(60)} == {2}


def test_older_music_has_a_more_worn_label():
    pytest.importorskip("pygame")
    from tapedeck.cassette import stage_for

    years = (2027, 2026, 2024, 2023, 2012, 2011, 1997, 1996, 1968)
    assert [stage_for(y, 2026) for y in years] == [0, 0, 0, 1, 1, 2, 2, 3, 3]
    assert stage_for(None, 2026) == stage_for(0, 2026) == 1
    assert stage_for(1995, 1970) == 0  # a wrong clock does no harm


@pytest.mark.parametrize(
    "media, year",
    [
        ({"album": {"year": 1995}}, 1995),
        ({"album": {"year": None, "metadata": {"release_date": "2012-10-23T00:00:00"}}}, 2012),
        ({"album": None, "metadata": {"release_date": "2001-01-01"}}, 2001),
        ({"album": {"year": "x"}, "metadata": None}, None),
        ({}, None),
    ],
)
def test_year_of_the_music(media, year):
    from tapedeck.deck import _year

    assert _year(media) == year


@pytest.mark.parametrize("size", [(300, 300), (40, 900), (900, 40), (1, 1)])
def test_artwork_always_fills_the_label(size):
    pygame = pytest.importorskip("pygame")
    from tapedeck.covers import fill

    picture = pygame.Surface(size)
    picture.fill((200, 10, 10))
    out = fill(picture, (888, 384))
    assert out.get_size() == (888, 384)
    assert out.get_at((0, 0))[:3] == out.get_at((887, 383))[:3] == (200, 10, 10)


@pytest.mark.parametrize("size", [(1, 1), (5, 1), (1, 5)])
def test_a_picture_one_pixel_high_or_wide_never_goes_to_smoothscale(monkeypatch, size):
    """pygame's smoothscale can read past the end of a picture 1 pixel high and crash (it did, now and then, in
    the 1 x 1 test above): such a picture is made 2 pixels first, by the one smoothscale the app uses."""
    pygame = pytest.importorskip("pygame")
    from tapedeck import covers
    from tapedeck.pixels import smoothscale

    real = pygame.transform.smoothscale

    def careful(picture, size, *dest):
        assert min(picture.get_size()) > 1
        return real(picture, size, *dest)

    monkeypatch.setattr(pygame.transform, "smoothscale", careful)
    picture = pygame.Surface(size)
    picture.fill((200, 10, 10))
    assert covers.fill(picture, (888, 384)).get_at((0, 0))[:3] == (200, 10, 10)
    covers.strongest(picture)
    into = pygame.Surface((30, 20))
    assert smoothscale(picture, (30, 20), into) is into and into.get_at((29, 19))[:3] == (200, 10, 10)


def test_every_smoothscale_in_the_app_is_the_safe_one():
    """Master: anything could feed smoothscale a picture 1 pixel high (labels, shells, glass), not only a cover."""
    from pathlib import Path

    root = Path(__file__).resolve().parent.parent
    direct = [p.name for p in (root / "tapedeck").glob("*.py") if p.name != "pixels.py" and "transform.smoothscale" in p.read_text()]
    assert not direct and "transform.smoothscale" not in (root / "main.py").read_text()


def test_artwork_stops_at_the_reel_holes(monkeypatch):
    monkeypatch.setenv("SDL_VIDEODRIVER", "dummy")
    pygame = pytest.importorskip("pygame")
    from tapedeck.cassette import PLATE_AT, REELS, Cassette

    pygame.display.init()
    pygame.font.init()
    screen = pygame.display.set_mode((1024, 768))
    c = Cassette(ROOT / "art", 1.0)
    font = pygame.font.Font(None, 20)
    cover = pygame.Surface(c.face, pygame.SRCALPHA)
    cover.fill((255, 0, 0, 255))
    bare = c.front.copy()
    c.set_label((font, font, font), "", "", (1, 2, 3), cover, lambda f, t, w: t)
    for x, y in REELS + ((496, 264),):
        assert c.front.get_at((x, y)) == bare.get_at((x, y))
    side = c.front.get_at((PLATE_AT[0] + 120, PLATE_AT[1] + 220))
    assert side.r > 120 and side.r > side.g * 2
    c.draw(screen, (16, 10), 0.4)
    pygame.display.quit()


# pixel letters


def test_pixel_letters_cover_the_keyboard_and_fold_accents():
    pytest.importorskip("pygame")
    from brick_ui.pixelfont import GLYPHS, plain, render, width
    from tapedeck.shelf import ROWS

    assert all(plain(c) for row in ROWS for c in row)
    assert plain("Beyonc\u00e9 \u2019n\u2019 Bj\u00f6rk") == "BEYONCE 'N' BJORK"
    assert plain("\u5b87\u591a\u7530") is None
    assert render("ABC", 3, (255, 255, 255)).get_size() == (width("ABC", 3), 21)
    assert all(len(g) == 7 and all(0 <= row < 32 for row in g) for g in GLYPHS.values())
    shapes = [g for c, g in GLYPHS.items() if c.isalnum()]
    assert len(set(shapes)) == len(shapes)


def test_a_slow_card_does_not_hold_up_a_setting(tmp_path, monkeypatch):
    from tapedeck import config as config_module
    from tapedeck.config import State

    real = config_module.write_safely
    monkeypatch.setattr(config_module, "write_safely", lambda p, t: (time.sleep(0.4), real(p, t)))
    s = State(tmp_path)
    s.later("spots", {"a": 1})
    time.sleep(0.1)
    began = time.monotonic()
    s.set("player", "den")
    assert time.monotonic() - began < 0.1
    s.flush()
    assert State(tmp_path).data == {"spots": {"a": 1}, "player": "den"}


# power


@pytest.fixture
def power(tmp_path):
    from tapedeck.power import NAME, Power

    (tmp_path / "saver").mkdir()
    (tmp_path / "screen").write_text("")
    asked = []

    def run(command, **_):
        asked.append(command[1])
        return subprocess.CompletedProcess(command, 0)

    p = Power(tmp_path / "saver", tmp_path / "screen", run)
    p.file, p.asked = tmp_path / "saver" / NAME, asked
    return p


def test_the_brick_is_kept_awake_only_while_it_plays(power):
    power.update(True, 1, 60)
    assert power.file.exists()
    power.update(False, 1, 60)
    assert not power.file.exists()
    power.update(True, 1, 60)
    power.close()
    assert not power.file.exists()


def test_a_pause_left_by_a_crash_is_cleared_at_the_next_start(power, tmp_path):
    from tapedeck.power import Power

    power.update(True, 1, 60)
    Power(tmp_path / "saver", tmp_path / "screen", lambda *a, **k: None)
    assert not power.file.exists()


def test_the_screen_goes_off_once_and_comes_back(power):
    power.update(True, 59, 60)
    assert not power.dark and not power.asked
    for idle in (60, 61, 500):
        power.update(True, idle, 60)
    assert power.dark and power.asked == ["dispoff"]
    power.wake()
    power.wake()
    assert power.asked == ["dispoff", "dispon"]


def flaky(tmp_path, answers):
    from tapedeck.power import Power

    (tmp_path / "screen").write_text("")
    asked, now = [], [100.0]

    def run(command, **_):
        asked.append(command[1])
        return subprocess.CompletedProcess(command, 0 if answers[command[1]] else 1)

    return Power(tmp_path / "saver", tmp_path / "screen", run, lambda: now[0]), asked, now


def test_a_screen_that_will_not_go_off_is_not_asked_all_the_time(tmp_path):
    p, asked, now = flaky(tmp_path, {"dispoff": False, "dispon": True})
    for _ in range(30):
        p.update(True, 99, 60)
    assert asked == ["dispoff"] and not p.dark
    now[0] += 3
    for _ in range(30):
        p.update(True, 99, 60)
    assert asked == ["dispoff", "dispon"]  # in case it went off all the same
    now[0] += 61
    p.update(True, 99, 60)
    assert asked == ["dispoff", "dispon", "dispoff"]


def test_a_screen_that_did_not_come_back_is_asked_again(tmp_path):
    answers = {"dispoff": True, "dispon": False}
    p, asked, now = flaky(tmp_path, answers)
    p.update(True, 99, 60)
    p.wake()
    p.update(True, 0, 60)
    assert asked == ["dispoff", "dispon"] and not p.dark
    answers["dispon"] = True
    now[0] += 3
    p.update(False, 0, 60)
    p.update(False, 0, 60)
    assert asked == ["dispoff", "dispon", "dispon"]


def test_the_screen_comes_back_when_the_music_ends_or_the_option_changes(power):
    power.update(True, 60, 60)
    power.update(False, 61, 60)
    assert not power.dark
    power.update(True, 60, 60)
    power.update(True, 61, 0)
    assert not power.dark and power.asked == ["dispoff", "dispon"] * 2


def test_never_means_never_and_quitting_lights_it(power):
    power.update(True, 9999, 0)
    assert not power.dark
    power.update(True, 9999, 60)
    power.close()
    assert power.asked[-1] == "dispon"


def test_a_screen_that_will_not_go_off_is_not_called_dark(power, tmp_path):
    power._run = lambda c, **_: subprocess.CompletedProcess(c, 1)
    power.update(True, 60, 60)
    assert not power.dark
    (tmp_path / "screen").unlink()
    power.update(True, 60, 60)
    assert not power.dark


def test_moving_reels_only_redraw_what_moved(monkeypatch):
    monkeypatch.setenv("SDL_VIDEODRIVER", "dummy")
    pygame = pytest.importorskip("pygame")
    from tapedeck.cassette import Cassette

    pygame.display.init()
    pygame.font.init()
    screen = pygame.display.set_mode((1024, 768))
    c = Cassette(ROOT / "art", 1.0)
    font = pygame.font.Font(None, 20)
    c.set_label((font, font, font), "One", "", (1, 2, 3), None, lambda f, t, w: t)
    c.draw(screen, (16, 10), 0.4)
    assert c.move(screen, (16, 10), 0.4) == []
    c.turn(0.1, 0.4)
    moved = c.move(screen, (16, 10), 0.4)
    assert len(moved) == 2 and all(r.size == (120, 120) for r in moved)
    assert len(c.move(screen, (16, 10), 0.8)) == 1
    partly = screen.copy()
    screen.fill((0, 0, 0))
    c.draw(screen, (16, 10), 0.8)  # drawn whole it must look the same
    assert pygame.image.tobytes(partly, "RGB") == pygame.image.tobytes(screen, "RGB")
    c.set_label((font, font, font), "Two", "", (200, 20, 30), None, lambda f, t, w: t, "x", 1960)
    assert not c._spun
    pygame.display.quit()
