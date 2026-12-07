"""Choosing where This Brick plays: its own output, or a USB-C dongle."""

import json
import subprocess
import time

import pytest

from tapedeck.config import Config, State
from tapedeck.localplayer import LocalPlayer, outputs_in

BUILT_IN = "alsa_output._sys_devices_platform_soc_sndcodec_sound_card0.playback.0.0"
DONGLE = "alsa_output.usb-UGREEN_USB_Audio-00.analog-stereo"


def node(name, description, kind="Audio/Sink"):
    return {"id": 1, "type": "PipeWire:Interface:Node", "info": {"props": {"node.name": name, "node.description": description, "media.class": kind}}}


def dump(*sinks):
    items = [node(n, d) for n, d in sinks]
    items += [node("alsa_input.mic", "Built-in Audio", "Audio/Source"), {"id": 2, "type": "PipeWire:Interface:Link"}, None]
    return json.dumps(items)


def test_outputs_are_read_from_pipewire():
    assert outputs_in(dump((BUILT_IN, "Built-in Audio"), (DONGLE, "UGREEN USB Audio Analog Stereo"))) == [
        (BUILT_IN, "Built-in Audio"),
        (DONGLE, "UGREEN USB Audio Analog Stereo"),
    ]
    assert outputs_in("not json") == [] and outputs_in("{}") == [] and outputs_in(None) == []


class Process:
    def __init__(self):
        self.code = None

    def poll(self):
        return self.code

    def terminate(self):
        self.code = 0


class Brick:
    """The Brick's PipeWire, with a dongle that can be plugged in and out."""

    def __init__(self, tmp_path, plugged=False):
        (tmp_path / "vendor").mkdir()
        (tmp_path / "vendor" / "sendspin-cli").write_text("")
        self.plugged = plugged
        self.looks = 0
        self.started = []
        self.player = LocalPlayer(tmp_path, Config(tmp_path), run=self.run, ask=self.ask)

    def run(self, command, **_):
        self.started.append((command[command.index("-o") + 1], Process()))
        return self.started[-1][1]

    def ask(self, command, **_):
        if command == ["pw-dump"]:
            self.looks += 1
            sinks = [(BUILT_IN, "Built-in Audio")] + ([(DONGLE, "UGREEN USB Audio Analog Stereo")] if self.plugged else [])
            return subprocess.CompletedProcess(command, 0, stdout=dump(*sinks))
        return subprocess.CompletedProcess(command, 0, stdout="connected=1\npaired_servers=1\n")

    def outputs(self):
        return [o for o, _ in self.started]


def until(check, seconds=3):
    end = time.monotonic() + seconds
    while not check() and time.monotonic() < end:
        time.sleep(0.01)
    return check()


@pytest.fixture
def brick(tmp_path, monkeypatch):
    monkeypatch.setattr("tapedeck.localplayer.POLL", 0.02)
    monkeypatch.setattr("tapedeck.localplayer.LOOK_EVERY", 2)
    made = Brick(tmp_path)
    yield made
    made.player.stop(wait=True)


def test_with_no_choice_it_plays_as_it_always_has(brick):
    brick.player.start()
    time.sleep(0.2)
    assert brick.outputs() == ["pipewire"] and brick.looks == 0


def test_a_chosen_output_that_is_there_is_played_to(brick):
    brick.plugged = True
    brick.player.output = DONGLE
    brick.player.start()
    assert until(lambda: brick.outputs() == [f"pipewire:{DONGLE}"]) and brick.player.output_here()


def test_a_chosen_output_that_is_not_there_falls_back_then_comes_back(brick):
    p = brick.player
    p.output = DONGLE
    p.start()
    assert until(lambda: brick.outputs() == ["pipewire"]) and p.on and not p.output_here()
    brick.plugged = True
    assert until(lambda: brick.outputs()[-1:] == [f"pipewire:{DONGLE}"])
    assert brick.started[0][1].code == 0 and p.on  # the old one was stopped first
    brick.plugged = False
    assert until(lambda: len(brick.started) == 3)
    assert brick.outputs()[-1] == "pipewire" and p.on


def test_a_player_that_stops_because_its_output_went_away_starts_again_on_the_usual_one(brick):
    p = brick.player
    brick.plugged = True
    p.output = DONGLE
    p.start()
    assert until(lambda: len(brick.started) == 1)
    brick.plugged = False
    brick.started[0][1].code = 1  # "no audio sink node by that name"
    assert until(lambda: len(brick.started) == 2)
    assert brick.outputs()[-1] == "pipewire" and p.on


def test_an_output_that_blinks_out_and_back_is_played_to_again(brick):
    from tapedeck.localplayer import RETRIES

    p = brick.player
    brick.plugged = True
    p.output = DONGLE
    p.start()
    for n in range(RETRIES):
        assert until(lambda: len(brick.started) == n + 1)
        brick.started[-1][1].code = 1  # it went while the player ran, and is back by the time it looks
    assert until(lambda: len(brick.started) == RETRIES + 1)
    assert brick.outputs() == [f"pipewire:{DONGLE}"] * (RETRIES + 1) and p.on
    brick.started[-1][1].code = 1  # one too many: it says so instead of trying for ever
    assert until(lambda: not p.on)
    assert "stopped" in p.text() and len(brick.started) == RETRIES + 1


def test_a_player_that_stops_for_another_reason_still_says_so(brick):
    p = brick.player
    p.start()
    brick.started[0][1].code = 1
    assert until(lambda: not p.on)
    assert "stopped" in p.text() and len(brick.started) == 1


def test_choosing_while_it_plays_starts_it_again_on_the_new_one(brick):
    p = brick.player
    brick.plugged = True
    p.start()
    p._look()
    p.choose_output(DONGLE)
    assert until(lambda: brick.outputs()[-1:] == [f"pipewire:{DONGLE}"])
    p.choose_output("")
    assert until(lambda: brick.outputs()[-1:] == ["pipewire"]) and len(brick.started) == 3


def test_choosing_while_it_is_off_starts_nothing(brick):
    brick.plugged = True
    brick.player.choose_output(DONGLE)
    time.sleep(0.1)
    assert brick.started == [] and not brick.player.on


# the options screen


class Local:
    installed = True
    client_id = "brick"

    def __init__(self):
        self.on = True
        self.output = ""
        self.outputs = [(BUILT_IN, "Built-in Audio"), (DONGLE, "UGREEN USB Audio Analog Stereo")]
        self.chosen = []
        self.looked = 0

    def start(self):
        self.on = True

    def stop(self):
        self.on = False

    def text(self):
        return "Ready."

    def look(self):
        self.looked += 1

    def choose_output(self, name):
        self.output = name
        self.chosen.append(name)

    def output_here(self):
        return self.output in ("", *dict(self.outputs))


def sound_row(app):
    return next(r for r in app.section_rows("music") if r[0] == "Sound out")


def to_sound_row(rig):
    from test_sections import open_section, to_row

    open_section(rig, "music")
    to_row(rig, "Sound out")


def test_the_sound_row_goes_round_the_outputs_and_is_remembered(rig):
    rig.app.local = local = Local()
    to_sound_row(rig)
    assert local.looked == 1 and sound_row(rig.app)[1] == "System default"
    rig.press("a")
    assert sound_row(rig.app)[1] == "Built-in Audio"
    rig.press("a")
    assert sound_row(rig.app)[1] == "UGREEN USB Audio" and local.chosen == [BUILT_IN, DONGLE]
    assert "UGREEN" in rig.deck.toast
    assert State(rig.folder).get("sound_output") == DONGLE
    rig.press("left")
    assert local.output == BUILT_IN
    rig.press("right", "right")
    assert local.output == ""


def test_a_chosen_dongle_that_is_unplugged_still_shows_and_says_so(rig):
    rig.app.local = local = Local()
    local.output = DONGLE
    rig.app.state.set("sound_output_label", "UGREEN USB Audio Analog Stereo")
    local.outputs = [(BUILT_IN, "Built-in Audio")]
    name, value, what = sound_row(rig.app)
    assert value == "UGREEN USB Audio" and "Not plugged in" in what


def test_no_brick_player_no_sound_row(rig):
    rig.app.local = None
    assert "Sound out" not in [r[0] for r in rig.app.section_rows("music")]


def test_the_choice_is_given_to_the_player_when_the_app_starts(rig, tmp_path):
    from tapedeck.app import App

    state = State(tmp_path)
    state.set("sound_output", DONGLE)
    local = Local()
    App(rig.client, Config(tmp_path), state, local)
    assert local.output == DONGLE


def test_long_output_names_are_cut_short():
    from tapedeck.app import short_output

    assert short_output("UGREEN USB Audio Analog Stereo") == "UGREEN USB Audio"
    assert short_output("Built-in Audio") == "Built-in Audio"
    assert short_output("A Very Long Name For A Dongle") == "A Very Long Nam."
    assert len(short_output("x" * 40)) == 16


def test_a_chosen_output_is_looked_for_off_the_screens_thread(brick):
    slow = brick.ask

    def ask(command, **kw):
        if command == ["pw-dump"]:
            time.sleep(0.5)
        return slow(command, **kw)

    brick.player._ask = ask
    brick.player.output = DONGLE
    began = time.monotonic()
    brick.player.start()
    assert time.monotonic() - began < 0.2
    assert until(lambda: brick.outputs() == ["pipewire"])


def test_a_restart_does_not_undo_a_stop_in_between(brick):
    p = brick.player
    p.start()
    turn = p._turn
    p.stop()
    p.start(after=turn + 5)  # a restart that lost the race
    assert not p.on and len(brick.started) == 1
    p.restart()  # off, so nothing to restart
    assert not p.on and len(brick.started) == 1
