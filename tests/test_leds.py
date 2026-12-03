import io
import time

import pytest

from tapedeck.config import State
from tapedeck.leds import Leds, main_colour, nearest

COLOURS = {
    "Red": (1, 0, 0), "Blue": (0, 0, 1), "Green": (0, 1, 0), "Yellow": (1, 0.78, 0), "Tangerine": (1, 0.51, 0),
    "Hot Pink": (1, 0.41, 0.71), "Aqua": (0.1, 0.6, 0.92), "Violet": (0.29, 0, 1), "Warm White": (1, 0.96, 0.9),
    "Off": (0, 0, 0), "Black": (0, 0, 0), "Deep Green": (0, 0.7, 0.5),
}  # fmt: skip


class Reply(io.BytesIO):
    pass


@pytest.fixture
def lights():
    sent = []

    def opener(request, timeout):
        assert timeout and request.full_url.startswith("http://127.0.0.1:1235/")
        sent.append((request.full_url.rsplit("/", 1)[1], (request.data or b"").decode()))
        return Reply()

    leds = Leds(lambda: dict(COLOURS), opener=opener, power=lambda: leds.level, wanted=lambda: leds.wanted)
    leds.sent, leds.level, leds.wanted = sent, None, True
    return leds


def settled(leds):
    leds._jobs.join()
    return leds.sent


@pytest.mark.parametrize(
    "rgb, want",
    [
        ((200, 20, 10), "Red"), ((30, 40, 160), "Blue"), ((40, 130, 50), "Green"), ((220, 130, 30), "Tangerine"),
        ((90, 50, 160), "Violet"), ((60, 140, 190), "Aqua"), ((230, 110, 170), "Hot Pink"), (None, "Warm White"),
    ],
)  # fmt: skip
def test_the_nearest_named_colour(rgb, want):
    assert nearest(rgb, COLOURS) == want


def test_never_a_dark_or_white_name_for_a_colour():
    assert all(nearest((r, g, b), COLOURS) not in ("Off", "Black", "Warm White") for r in (0, 80, 255) for g in (0, 80, 255) for b in (0, 80, 255))


def test_the_main_colour_of_a_picture():
    pixels = [(20, 20, 22)] * 60 + [(250, 250, 250)] * 20 + [(200, 30, 20)] * 20
    r, g, b = main_colour(pixels)
    assert r > 150 and g < 80 and b < 80
    assert main_colour([(128, 128, 128)] * 50) is None
    # a mostly white cover with a small red logo is red, but the speckle in a grey photo is nothing
    r, g, b = main_colour([(250, 250, 248)] * 98 + [(220, 30, 20)] * 2)
    assert r > 180 and g < 80
    assert main_colour([(120, 124, 121), (125, 121, 122)] * 50) is None
    assert main_colour([]) is None


def test_playing_turns_and_stopping_puts_the_users_own_lights_back(lights):
    lights.show((200, 20, 10), True)
    assert settled(lights).pop(0) == ("set-config", "battery.charging off")
    assert settled(lights) == [("set-config", "color.primary Red"), ("set-config", "color.secondary Off"), ("set-config", "mode wave")]
    lights.sent.clear()
    lights.show((200, 20, 10), True)
    assert settled(lights) == []
    lights.show((200, 20, 10), False)
    assert settled(lights)[-1] == ("set-config", "mode static")
    lights.sent.clear()
    lights.close()
    assert lights.sent == [("reload-config", "")]
    lights.close()
    assert len(lights.sent) == 1


def posts(lights):
    return [body for path, body in lights.sent if path == "update-battery-state"]


def test_the_charging_light_is_hidden_and_comes_back(lights):
    lights.level = (94, "Charging")
    lights.show((200, 20, 10), True)
    assert settled(lights)[:2] == [("set-config", "battery.charging off"), ("update-battery-state", "94 Full")]
    lights.show((30, 40, 160), True)
    settled(lights)
    assert len(posts(lights)) == 1
    lights.sent.clear()
    lights.level = (96, "Charging")
    lights.close()
    assert lights.sent == [("update-battery-state", "96 Full"), ("reload-config", ""), ("update-battery-state", "96 Charging")]


def test_quitting_tries_again_after_the_lights_could_not_be_given_back(monkeypatch):
    up, sent = [True], []

    def opener(request, timeout):
        if not up[0]:
            raise OSError("not now")
        sent.append(request.full_url.rsplit("/", 1)[1])
        return Reply()

    leds = Leds(lambda: dict(COLOURS), opener=opener, power=lambda: None)
    assert leds.close() is True
    leds.show((200, 20, 10), True)
    leds._jobs.join()
    up[0] = False
    leds.restore()
    leds._jobs.join()
    assert leds.close() is False
    up[0] = True
    sent.clear()
    assert leds.close() is True and sent == ["reload-config"]


def test_no_charging_light_is_made_up(lights):
    lights.level = (50, "Discharging")
    lights.show((200, 20, 10), True)
    lights.close()
    assert not posts(lights)


def test_the_charging_light_only_comes_back_if_knulli_is_set_to_show_it(lights):
    lights.wanted = False
    lights.level = (94, "Charging")
    lights.show((200, 20, 10), True)
    settled(lights)
    lights.sent.clear()
    lights.close()
    assert lights.sent[-1] == ("reload-config", "")


def test_it_is_hidden_again_after_the_lights_were_given_back(lights):
    lights.level = (94, "Charging")
    lights.show((200, 20, 10), True)
    settled(lights)
    lights.restore()
    settled(lights)
    lights.sent.clear()
    lights.show((200, 20, 10), True)
    assert settled(lights)[:2] == [("set-config", "battery.charging off"), ("update-battery-state", "94 Full")]


def test_reading_the_battery(tmp_path):
    from tapedeck.leds import battery

    assert battery(tmp_path) is None
    for name, kind in (("a-usb", "USB"), ("b-bat", "Battery")):
        (tmp_path / name).mkdir()
        (tmp_path / name / "type").write_text(kind + "\n")
    assert battery(tmp_path) is None
    (tmp_path / "b-bat" / "capacity").write_text("94\n")
    (tmp_path / "b-bat" / "status").write_text("Charging\n")
    assert battery(tmp_path) == (94, "Charging")


@pytest.mark.parametrize("said, want", [("", True), ("continuous\n", True), ("notification", False), ("off", False), (OSError, False)])
def test_what_knulli_is_set_to(said, want):
    import subprocess

    from tapedeck.leds import wants_charging_light

    def run(*_a, **_k):
        if said is OSError:
            raise OSError
        return subprocess.CompletedProcess([], 0, stdout=said)

    assert wants_charging_light(run) is want


def test_lights_that_do_not_answer_never_matter():
    def broken(*_a, **_k):
        raise OSError("nothing there")

    leds = Leds(lambda: dict(COLOURS), opener=broken)
    leds.show((1, 2, 3), True)
    began = time.monotonic()
    leds.close()
    assert time.monotonic() - began < 1


def test_lights_that_missed_a_change_are_told_again(monkeypatch):
    from tapedeck import leds as module

    monkeypatch.setattr(module, "AGAIN", 0.05)
    up, sent = [False], []

    def opener(request, timeout):
        if not up[0]:
            raise OSError("not yet")
        sent.append(request.data)
        return Reply()

    leds = Leds(lambda: dict(COLOURS), opener=opener)
    leds.show((200, 20, 10), True)
    leds._jobs.join()
    up[0] = True
    time.sleep(0.1)
    leds.show((200, 20, 10), True)
    assert settled_with(leds, sent)


def settled_with(leds, sent):
    leds._jobs.join()
    return sent


def test_lights_that_hang_do_not_hold_up_quitting():
    def slow(*_a, **_k):
        time.sleep(6)
        return Reply()

    leds = Leds(lambda: dict(COLOURS), opener=slow)
    leds.show((1, 2, 3), True)
    began = time.monotonic()
    leds.close()
    assert time.monotonic() - began < 3


def test_on_anything_but_knulli_there_is_nothing_to_do(lights):
    leds = Leds(lambda: {}, opener=None)
    leds.show((1, 2, 3), True)
    leds.close()
    assert not leds.possible and not leds._worker


# in the app


class FakeLeds:
    possible = True

    def __init__(self):
        self.log = []

    def show(self, rgb, turning):
        if not self.log or self.log[-1] != (rgb, turning):
            self.log.append((rgb, turning))

    def restore(self):
        if self.log and self.log[-1] != "restore":
            self.log.append("restore")


def test_the_lights_follow_the_music(rig):
    rig.app.leds = leds = FakeLeds()
    rig.app.colour_of = lambda n: (200, 20, 10)
    rig.run(0.05)
    assert leds.log == [(None, False)]  # white until something plays
    rig.play("den", "library://album/album1")
    rig.until(lambda: leds.log and leds.log[-1] == ((200, 20, 10), True))
    rig.press("a")
    rig.until(lambda: leds.log[-1] == ((200, 20, 10), False))
    rig.server._set("den", "idle")
    rig.until(lambda: rig.deck.now().state == "idle")
    rig.run(0.05)
    assert rig.deck.now().title and leds.log[-1] == ((200, 20, 10), False)  # the tape still shows its artwork
    rig.deck.choose("kitchen")
    rig.until(lambda: leds.log[-1] == (None, False))
    assert "restore" not in leds.log


def test_the_lights_can_be_left_alone(rig):
    rig.app.leds = leds = FakeLeds()
    rig.play("den", "library://album/album1")
    rig.until(lambda: leds.log)
    rows = [r[0] for r in rig.app.option_rows()]
    rig.app.option_cursor = rows.index("LEDs")
    rig.app.show("options")
    rig.press("a")
    rig.until(lambda: leds.log[-1] == "restore")
    assert State(rig.folder).get("leds") is False
    rig.run(0.1)
    assert leds.log[-1] == "restore"


def test_no_led_option_where_there_are_none(rig):
    assert "LEDs" not in [r[0] for r in rig.app.option_rows()]


def test_the_colour_of_a_cover_is_worked_out_with_it():
    pygame = pytest.importorskip("pygame")
    from tapedeck.covers import strongest

    picture = pygame.Surface((300, 200))
    picture.fill((30, 30, 32))
    picture.fill((210, 40, 30), (0, 0, 300, 70))
    r, g, b = strongest(picture)
    assert r > 150 and g < 90
