import wave
from pathlib import Path

import pygame
import pytest

from tapedeck import sounds as sounds_module
from tapedeck.app import DECK, SHELF, SOUND_LOOK
from tapedeck.sounds import NAMES, Sounds

from test_sections import open_section, to_row

ROOT = Path(__file__).resolve().parent.parent
SOUNDS = ROOT / "art" / "sounds"
TRACK, RADIO = "library://track/track3", "library://radio/radio0"


class FakeChannel:
    def __init__(self, name):
        self.name, self.faded = name, None

    def fadeout(self, ms):
        self.faded = ms


class FakeSound:
    def __init__(self, mixer, name):
        self.mixer, self.name, self.volume = mixer, name, 1.0

    def set_volume(self, volume):
        self.volume = volume

    def play(self, loops=0):
        self.mixer.played.append((self.name, loops))
        channel = FakeChannel(self.name)
        self.mixer.channels.append(channel)
        return channel


class FakeMixer:
    def __init__(self, fail=False, works=None):
        self.fail, self.on, self.played, self.channels, self.stopped = fail, False, [], [], 0
        self.works, self.tried, self.devices = works, [], []

    def get_init(self):
        return self.on

    def init(self, **_):
        driver = sounds_module.os.environ.get("SDL_AUDIODRIVER")
        node = sounds_module.os.environ.get("PIPEWIRE_NODE")
        self.tried.append(driver)
        if self.fail or (self.works and driver != self.works):
            raise pygame.error("no sound device")
        self.on = True
        self.devices.append(node)

    def Sound(self, path):  # noqa: N802, as pygame names it
        return FakeSound(self, Path(path).stem)

    def stop(self):
        self.stopped += 1

    def quit(self):
        self.on = False


class Clock:
    def __init__(self):
        self.now = 100.0

    def __call__(self):
        return self.now


def names(mixer):
    return [name for name, _ in mixer.played]


# the recordings


def test_every_sound_is_a_small_mono_wav_that_pygame_can_play():
    total = 0
    for name in NAMES:
        path = SOUNDS / f"{name}.wav"
        with wave.open(str(path)) as w:
            assert (w.getnchannels(), w.getsampwidth(), w.getframerate()) == (1, 2, 22050)
            seconds = w.getnframes() / w.getframerate()
        assert 0.2 < seconds <= 1.5
        total += path.stat().st_size
    assert total < 400_000


def test_every_sound_is_credited_with_its_maker_and_cc0():
    credits = (SOUNDS / "CREDITS.md").read_text(encoding="utf-8")
    for name in NAMES:
        row = next(line for line in credits.splitlines() if line.startswith(f"| {name}.wav "))
        assert "https://freesound.org/people/" in row and "CC0" in row
    assert "art/sounds" in (ROOT / "NOTICE").read_text(encoding="utf-8")


# Sounds itself


def test_sounds_open_at_the_first_tick_after_start_and_play_by_name():
    mixer = FakeMixer()
    s = Sounds(SOUNDS, mixer=mixer)
    s.start()
    assert not mixer.on
    s.tick()
    assert mixer.on
    s.tick()
    s.play("play")
    assert mixer.tried == [mixer.tried[0]] and mixer.played == [("play", 0)]


def test_a_press_before_that_tick_opens_them_then():
    mixer = FakeMixer()
    s = Sounds(SOUNDS, mixer=mixer)
    s.start()
    s.play("play")
    s.tick()
    assert len(mixer.tried) == 1 and mixer.played == [("play", 0)]


def test_on_the_brick_pipewire_is_tried_first_then_the_others(monkeypatch):
    monkeypatch.setattr(sounds_module.sys, "platform", "linux")
    monkeypatch.delenv("SDL_AUDIODRIVER", raising=False)
    monkeypatch.delenv("XDG_RUNTIME_DIR", raising=False)
    mixer = FakeMixer(works="pulseaudio")
    Sounds(SOUNDS, mixer=mixer).play("play")
    assert mixer.tried == ["pipewire", "pulseaudio"] and mixer.played == [("play", 0)]
    assert sounds_module.os.environ["XDG_RUNTIME_DIR"] == "/var/run"


DONGLE = "alsa_output.usb-2b89_UGREEN_CM721_USB_Audio_202312280009-00.analog-stereo"


@pytest.fixture
def brick(monkeypatch):
    """As on the Brick: Linux, and SDL with only ALSA."""
    monkeypatch.setattr(sounds_module.sys, "platform", "linux")
    monkeypatch.delenv("SDL_AUDIODRIVER", raising=False)
    return FakeMixer(works="alsa")


def test_the_sounds_go_to_the_bricks_sound_out_through_alsa(brick, monkeypatch):
    monkeypatch.delenv("PIPEWIRE_NODE", raising=False)
    s = Sounds(SOUNDS, mixer=brick)
    s.use(DONGLE)
    s.play("play")
    assert brick.devices == [DONGLE] and brick.played == [("play", 0)]
    assert "PIPEWIRE_NODE" not in sounds_module.os.environ  # only while it opens: the player never sees it


def test_a_pipewire_node_set_before_is_put_back(brick, monkeypatch):
    monkeypatch.setenv("PIPEWIRE_NODE", "theirs")
    s = Sounds(SOUNDS, mixer=brick)
    s.use(DONGLE)
    s.play("play")
    assert brick.devices == [DONGLE] and sounds_module.os.environ["PIPEWIRE_NODE"] == "theirs"


def test_no_sound_out_opens_the_usual_one(brick, monkeypatch):
    monkeypatch.delenv("PIPEWIRE_NODE", raising=False)
    s = Sounds(SOUNDS, mixer=brick)
    s.play("play")
    assert brick.devices == [None]


def test_a_new_sound_out_opens_the_device_again(brick, monkeypatch):
    monkeypatch.delenv("PIPEWIRE_NODE", raising=False)
    s = Sounds(SOUNDS, mixer=brick)
    s.start()
    s.tick()
    s.wind("ffwd")
    s.use(DONGLE)
    assert s.winding is None and brick.channels[0].faded and not brick.on
    s.tick()
    s.use(DONGLE)  # the same again does nothing
    s.tick()
    s.play("play")
    assert brick.devices == [None, DONGLE] and brick.played[-1] == ("play", 0)


def test_a_driver_already_chosen_is_the_only_one_tried(monkeypatch):
    monkeypatch.setattr(sounds_module.sys, "platform", "linux")
    monkeypatch.setenv("SDL_AUDIODRIVER", "alsa")
    mixer = FakeMixer(works="pipewire")
    Sounds(SOUNDS, mixer=mixer).play("play")
    assert mixer.tried == ["alsa"] and mixer.played == []


def test_a_sound_can_wait_for_its_moment():
    mixer, clock = FakeMixer(), Clock()
    s = Sounds(SOUNDS, mixer=mixer, clock=clock)
    s.play("insert", 0.3)
    s.tick()
    assert mixer.played == []
    clock.now += 0.31
    s.tick()
    s.tick()
    assert mixer.played == [("insert", 0)]


def test_the_whirr_goes_round_until_let_go_and_dies_away():
    mixer = FakeMixer()
    s = Sounds(SOUNDS, mixer=mixer)
    s.wind("ffwd")
    s.wind("ffwd")  # a held button presses again and again
    assert mixer.played == [("ffwd", -1)]
    s.unwind()
    assert mixer.channels[0].faded and s.winding is None


def test_winding_the_other_way_stops_the_first_whirr():
    mixer = FakeMixer()
    s = Sounds(SOUNDS, mixer=mixer)
    s.wind("ffwd")
    s.wind("rewind")
    assert names(mixer) == ["ffwd", "rewind"] and mixer.channels[0].faded and not mixer.channels[1].faded


def test_no_sound_device_means_no_sounds_and_no_trouble():
    mixer = FakeMixer(fail=True)
    s = Sounds(SOUNDS, mixer=mixer)
    s.play("play")
    s.wind("ffwd")
    s.unwind()
    s.close()
    assert mixer.played == []


def test_hush_drops_sounds_still_to_come():
    mixer, clock = FakeMixer(), Clock()
    s = Sounds(SOUNDS, mixer=mixer, clock=clock)
    s.play("insert", 0.3)
    s.hush()
    clock.now += 1
    s.tick()
    assert mixer.played == []


def test_close_lets_the_sound_device_go():
    mixer = FakeMixer()
    s = Sounds(SOUNDS, mixer=mixer)
    s.play("stop")
    s.close()
    assert not mixer.on


# the deck's keys


@pytest.fixture
def heard(rig):
    mixer = FakeMixer()
    rig.app.sounds = Sounds(SOUNDS, mixer=mixer)
    return rig, mixer


def test_play_and_pause_clunk_like_play_and_stop(heard):
    rig, mixer = heard
    rig.play("den", TRACK)
    rig.press("a")
    rig.until(lambda: rig.deck.now().state == "paused")
    rig.press("a")
    assert names(mixer) == ["stop", "play"]


def test_a_key_that_cannot_act_makes_no_sound(make_rig):
    rig = make_rig(player=None).start()
    mixer = FakeMixer()
    rig.app.sounds = Sounds(SOUNDS, mixer=mixer)
    rig.app.screen = DECK
    rig.press("a", "right")
    assert mixer.played == []


def test_winding_whirrs_as_the_reels_wind_and_stops_with_them(heard):
    rig, mixer = heard
    rig.play("den", TRACK)
    rig.press("right", "right", "right")  # held, it presses again and again
    assert mixer.played == [("ffwd", -1)] and not mixer.channels[0].faded
    rig.until(lambda: not rig.deck.winding)
    rig.app.tick()
    assert mixer.channels[0].faded
    rig.press("left")
    assert names(mixer) == ["ffwd", "rewind"]


def test_winding_the_other_way_swaps_the_whirr(heard):
    rig, mixer = heard
    rig.play("den", TRACK)
    rig.press("right", "left")
    assert names(mixer) == ["ffwd", "rewind"] and mixer.channels[0].faded


def test_leaving_the_deck_stops_the_whirr(heard):
    rig, mixer = heard
    rig.play("den", TRACK)
    rig.press("right")
    rig.app.screen = SHELF
    rig.app.tick()
    assert mixer.channels[0].faded


def test_radio_does_not_whirr(heard):
    rig, mixer = heard
    rig.play("den", RADIO)
    rig.until(lambda: rig.deck.now().live)
    rig.press("right")
    assert mixer.played == []


def test_key_sounds_can_be_turned_off_in_options(heard):
    rig, mixer = heard
    open_section(rig, "music")
    to_row(rig, "Key sounds")
    rig.press("a")
    assert dict((r[0], r[1]) for r in rig.app.section_rows("music"))["Key sounds"] == "Off"
    rig.app.show(DECK)
    rig.play("den", TRACK)
    rig.press("a", "right")
    rig.app.sound("eject")
    assert mixer.played == []
    assert rig.app.state.get("key_sounds") is False


def test_key_volume_is_under_key_sounds_and_starts_as_loud_as_before(heard):
    rig, mixer = heard
    rows = [(r[0], r[1]) for r in rig.app.section_rows("music")]
    at = [name for name, _ in rows].index("Key sounds")
    assert rows[at + 1] == ("Key volume", "10 of 10")
    rig.app.tick()
    rig.app.sound("play")
    assert rig.app.sounds._sounds["play"].volume == 1.0


def test_key_volume_turns_down_only_the_key_sounds_and_is_saved(heard):
    rig, mixer = heard
    open_section(rig, "music")
    to_row(rig, "Key volume")
    rig.press("left", "left", "left")
    assert dict((r[0], r[1]) for r in rig.app.section_rows("music"))["Key volume"] == "7 of 10"
    assert rig.app.state.get("key_volume") == 7
    assert {name: sound.volume for name, sound in rig.app.sounds._sounds.items()} == dict.fromkeys(NAMES, 0.7)
    assert names(mixer) == ["play", "play", "play"]  # a clunk at each step, to hear how loud


def test_key_volume_goes_round_like_the_dimmer(heard):
    rig, _ = heard
    open_section(rig, "music")
    to_row(rig, "Key volume")
    rig.press("right")
    assert rig.app.key_volume == 1
    rig.press("left")
    assert rig.app.key_volume == 10


def test_a_saved_key_volume_is_used_from_the_start(heard):
    rig, mixer = heard
    rig.app.state.set("key_volume", 3)
    rig.app.tick()
    rig.app.sound("eject")
    assert rig.app.sounds._sounds["eject"].volume == pytest.approx(0.3)


@pytest.mark.parametrize("saved", [0, 11, "5", None, 4.5])
def test_a_key_volume_that_makes_no_sense_is_the_loudest(heard, saved):
    rig, _ = heard
    rig.app.state.set("key_volume", saved)
    assert rig.app.key_volume == 10


def test_turning_the_key_volume_down_quietens_a_whirr_going_round():
    mixer = FakeMixer()
    sounds = Sounds(SOUNDS, mixer=mixer)
    sounds.wind("ffwd")
    sounds.loudness(0.4)
    assert sounds._sounds["ffwd"].volume == 0.4
    sounds.loudness(2)
    assert sounds.level == 1.0


def test_sounds_opened_again_on_another_output_keep_the_key_volume():
    mixer = FakeMixer()
    sounds = Sounds(SOUNDS, mixer=mixer)
    sounds.start()
    sounds.tick()
    sounds.loudness(0.5)
    sounds.use(DONGLE)
    sounds.tick()
    assert sounds._sounds["play"].volume == 0.5


class Local:
    """The Brick's own player, as far as the sounds care: its Sound out, and whether it is plugged in."""

    def __init__(self, output, here):
        self.output, self.here, self.looked = output, here, 0

    def output_here(self):
        return self.here

    def look(self):
        self.looked += 1


def test_key_sounds_follow_the_bricks_sound_out_while_it_is_plugged_in(heard):
    rig, _ = heard
    rig.app._local = Local(DONGLE, True)
    rig.app.tick()
    assert rig.app.sounds.device == DONGLE
    rig.app._local.here = False  # unplugged
    rig.app.tick()
    assert rig.app.sounds.device == ""


def test_key_sounds_use_the_usual_output_when_no_sound_out_is_chosen(heard):
    rig, _ = heard
    rig.app._local = Local("", True)
    rig.app.tick()
    assert rig.app.sounds.device == ""


def test_no_key_sounds_row_without_sounds(rig):
    assert "Key sounds" not in [row[0] for name in ("music", "tape", "screen") for row in rig.app.section_rows(name)]


def test_with_the_bricks_player_off_it_looks_for_the_sound_out_now_and_then(heard):
    rig, _ = heard
    clock = Clock()
    rig.app._clock = clock
    rig.app._local = Local(DONGLE, False)  # chosen, but not plugged in yet
    rig.app._local.on = False
    rig.app._sound_look_due = 0.0
    rig.app.tick()
    rig.app.tick()
    assert rig.app._local.looked == 1 and rig.app.sounds.device == ""
    rig.app._local.here = True  # plugged in: the next look sees it
    clock.now += SOUND_LOOK
    rig.app.tick()
    assert rig.app._local.looked == 2 and rig.app.sounds.device == DONGLE


def test_with_the_bricks_player_on_it_leaves_the_looking_to_the_player(heard):
    rig, _ = heard
    rig.app._local = Local(DONGLE, True)
    rig.app._local.on = True
    rig.app._sound_look_due = 0.0
    rig.app.tick()
    assert rig.app._local.looked == 0


def test_no_sound_out_chosen_or_key_sounds_off_means_no_looking(heard):
    rig, _ = heard
    rig.app._local = Local("", False)
    rig.app._sound_look_due = 0.0
    rig.app.tick()
    rig.app.state.set("key_sounds", False)
    rig.app._local.output = DONGLE
    rig.app.tick()
    assert rig.app._local.looked == 0


def test_a_sound_still_to_come_can_be_dropped():
    mixer, clock = FakeMixer(), Clock()
    s = Sounds(SOUNDS, mixer=mixer, clock=clock)
    s.play("insert", 0.3)
    s.play("eject", 0.3)
    s.drop("insert")
    clock.now += 1
    s.tick()
    assert mixer.played == [("eject", 0)]


def test_a_tape_cut_short_plays_no_stray_click(heard):
    rig, mixer = heard
    rig.app.sound("insert", 0.3)
    rig.app.unsound("insert")
    rig.app.sounds._clock = lambda: 1e12
    rig.app.tick()
    assert "insert" not in names(mixer)
