import array
import io
import json
import math
import os
import subprocess
import time
import wave

import pytest

from tapedeck import voice
from tapedeck.voice import IDLE, LISTENING, Voice, loudness, tidy


def sound(*parts):
    """Stereo sound as the microphone gives it: (seconds, loudness) parts, left channel only."""
    out = array.array("h")
    for seconds, size in parts:
        for i in range(int(seconds * voice.RATE)):
            out.append(int(size * math.sin(i / 20)))
            out.append(0)
    return out.tobytes()


SPOKEN = ((0.5, 20), (1.0, 9000), (2.0, 20))


class Mic:
    def __init__(self, data):
        self.stdout, self.killed = io.BytesIO(data), False

    def kill(self):
        self.killed = True

    def wait(self):
        pass


@pytest.fixture
def kit(tmp_path):
    (tmp_path / "vendor" / "voice").mkdir(parents=True)
    for name in ("cactus", "whistle.cact"):
        (tmp_path / "vendor" / "voice" / name).write_text("x")
    seen = {"mics": [], "asked": []}

    def make(data=sound(*SPOKEN), says="Boards of Canada.", think=None, record=None):
        def recorder(command, **_):
            seen["mics"].append(Mic(data))
            seen["command"] = command
            return seen["mics"][-1]

        def thinker(command, **_):
            seen["asked"].append(command)
            clip = command[command.index("--audio") + 1]
            with wave.open(clip) as w:
                seen["clip"] = (w.getframerate(), w.getnchannels(), w.getnframes())
            if "--audio-keywords" in command:
                with open(command[command.index("--audio-keywords") + 1], encoding="utf-8") as f:
                    seen["words"] = f.read()
            seen["folder"] = os.path.dirname(clip)
            return subprocess.CompletedProcess(command, 0, stdout=json.dumps({"text": says}) + "\n")

        v = Voice(tmp_path, record=record or recorder, think=think or thinker, found=lambda n: n)
        v.seen = seen
        return v

    return make


def answer(v, seconds=5):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        got = v.poll()
        if got:
            return got
        time.sleep(0.005)
    raise AssertionError("no answer")


def test_speech_becomes_a_search_and_nothing_is_kept(kit):
    v = kit()
    assert v.installed and v.state == IDLE
    v.favour(["Boards of Canada", "Amon  Tobin", "", None, "Amon Tobin", "x" * 90])
    v.start()
    assert v.state != IDLE
    assert answer(v) == ("Boards of Canada", "") and v.state == IDLE
    assert v.seen["mics"][0].killed and not os.path.exists(v.seen["folder"])
    assert v.seen["clip"][:2] == (16000, 1)
    assert v.seen["words"] == "Boards of Canada\nAmon Tobin\n"


def test_it_stops_by_itself_soon_after_the_talking_does(kit):
    v = kit(sound((0.5, 20), (1.0, 9000), (6.0, 20)))
    v.start()
    answer(v)
    assert 2.3 <= v.seen["clip"][2] / 16000 <= 2.8


def test_a_pause_between_words_does_not_stop_it(kit):
    v = kit(sound((0.4, 9000), (0.7, 20), (0.4, 9000), (3.0, 20)))
    v.start()
    answer(v)
    assert v.seen["clip"][2] / 16000 >= 2.4


def test_silence_is_not_sent_to_the_speech_program(kit):
    v = kit(sound((6.0, 20)))
    v.start()
    assert answer(v) == ("", "Did not hear anything.") and not v.seen["asked"]


def test_endless_noise_is_cut_off(kit):
    v = kit(sound((12.0, 9000)))
    v.start()
    answer(v)
    assert v.seen["clip"][2] / 16000 <= 8.01


def test_pressing_again_ends_it_early(kit):
    v = kit(sound((8.0, 9000)))
    v.start()
    v.finish()
    assert answer(v)


def test_cancelling_gives_no_answer_and_closes_the_microphone(kit):
    v = kit()
    v.start()
    v.cancel()
    time.sleep(0.3)
    assert v.poll() is None and v.state == IDLE and all(m.killed for m in v.seen["mics"])
    v.start()
    assert answer(v)[0] == "Boards of Canada"


def test_a_microphone_that_gives_nothing_says_so(kit):
    v = kit(b"")
    v.start()
    assert answer(v) == ("", "The microphone could not be used.")


def test_a_microphone_that_hangs_is_closed(kit, monkeypatch):
    import threading

    monkeypatch.setattr(voice, "STUCK", 0.3)

    class Hung:
        def __init__(self, *_a, **_k):
            self.stdout, self.gone = self, threading.Event()

        def read(self, _n):
            self.gone.wait(5)
            return b""

        def kill(self):
            self.gone.set()

        def close(self):
            pass

        def wait(self):
            pass

    v = kit(record=Hung)
    began = time.monotonic()
    v.start()
    assert answer(v) == ("", "The microphone could not be used.") and time.monotonic() - began < 2


@pytest.mark.parametrize("error", [OSError("busy"), subprocess.TimeoutExpired("x", 20)])
def test_trouble_is_a_message_not_a_crash(kit, error):
    def broken(*_a, **_k):
        raise error

    for v in (kit(record=broken), kit(think=broken)):
        v.start()
        assert answer(v) == ("", "The microphone could not be used.") and v.state == IDLE


@pytest.mark.parametrize("out", ["", "not json", "{bad", '{"text": 5}', '{"text": ""}', "[]"])
def test_odd_answers_from_the_program(kit, out):
    v = kit(think=lambda c, **_: subprocess.CompletedProcess(c, 0, stdout=out))
    v.start()
    text, problem = answer(v)
    assert text == "" and problem


def slow_program(tmp_path, v):
    """A real program that takes a long time, to see that it is stopped."""
    import sys

    script = tmp_path / "slow.py"
    script.write_text("import time; time.sleep(30)")
    real = v._ask
    v._think = lambda command, **o: real([sys.executable, str(script)], **o)


def test_cancelling_while_it_works_stops_the_program_and_leaves_nothing(kit, tmp_path, monkeypatch):
    monkeypatch.setattr(voice.tempfile, "tempdir", str(tmp_path))
    v = kit()
    slow_program(tmp_path, v)
    v.start()
    end = time.monotonic() + 5
    while not v._child and time.monotonic() < end:
        time.sleep(0.01)
    child = v._child
    assert list(tmp_path.glob("tapedeck-voice-*"))
    v.start()  # already busy, so this does nothing
    assert len(v.seen["mics"]) == 1
    v.close()
    assert child.poll() is not None and not list(tmp_path.glob("tapedeck-voice-*"))
    assert v.poll() is None and not v._worker.is_alive()


def test_sound_left_by_a_hard_stop_is_cleared_away(kit, tmp_path, monkeypatch):
    monkeypatch.setattr(voice.tempfile, "tempdir", str(tmp_path))
    (tmp_path / "tapedeck-voice-old").mkdir()
    (tmp_path / "tapedeck-voice-old" / "clip.wav").write_bytes(b"x")
    (tmp_path / "keep").mkdir()
    kit()
    assert not (tmp_path / "tapedeck-voice-old").exists() and (tmp_path / "keep").exists()


def test_not_installed(tmp_path):
    assert not Voice(tmp_path, found=lambda n: n).installed


@pytest.mark.parametrize(
    "heard, want",
    [(" Four  Tet. ", "Four Tet"), ("LEFT FIELD!", "LEFT FIELD"), ("", ""), ("...", ""), ("a\x00b\nc", "ab c"), ("x" * 90, "x" * 40)],
)
def test_tidying(heard, want):
    assert tidy(heard) == want


def test_loudness():
    assert loudness([]) == -96 and loudness([0] * 10) < -90 and -1 < loudness([32767, -32768]) <= 0


# in the app


class Fake:
    installed = True

    def __init__(self):
        self.state, self.level, self.answer, self.words, self.log = IDLE, 0.0, None, [], []

    def start(self):
        self.state = LISTENING
        self.log.append("start")

    def finish(self):
        self.log.append("finish")

    def cancel(self):
        self.state = IDLE
        self.log.append("cancel")

    def poll(self):
        got, self.answer = self.answer, None
        if got:
            self.state = IDLE
        return got

    def favour(self, names):
        self.words = list(names)


@pytest.fixture
def talk(rig):
    rig.app.voice = Fake()
    rig.press("y")
    return rig


def test_speaking_searches_and_can_be_corrected(talk):
    talk.press("select")
    assert talk.app.voice.log == ["start"]
    talk.app.voice.answer = ("song number 12", "")
    talk.until(lambda: talk.app.search.page and talk.app.search.page.items)
    assert talk.app.search.query == "song number 12"
    talk.press("b")
    assert talk.app.search.typing and talk.app.search.query == "song number 12"


def test_a_problem_is_shown_and_the_old_words_stay(talk):
    talk.app.search.query = "old"
    talk.press("select")
    talk.app.voice.answer = ("", "Did not hear anything.")
    talk.until(lambda: talk.deck.toast == "Did not hear anything.")
    assert talk.app.search.query == "old" and talk.app.search.typing


def test_while_listening_the_buttons_only_end_it(talk):
    talk.press("select", "select")
    assert talk.app.voice.log == ["start", "finish"]
    talk.press("a", "up", "l1", "start")
    assert talk.app.search.query == "" and talk.app.search.typing and talk.app.voice.log[-1] != "cancel"
    talk.press("b")
    assert talk.app.voice.log[-1] == "cancel" and talk.app.screen == "search"


@pytest.mark.parametrize("button", ["x"])
def test_leaving_the_search_screen_closes_the_microphone(talk, button):
    talk.press("select")
    talk.press(button)
    assert talk.app.voice.log[-1] == "cancel"


def test_waking_up_closes_the_microphone(talk):
    talk.press("select")
    talk.app._woke()
    assert talk.app.voice.log[-1] == "cancel"


def test_your_artists_and_albums_are_the_words_to_favour(talk):
    talk.until(lambda: "Low Tide Radio" in talk.app.voice.words and "Small Hours" in talk.app.voice.words)
    before = len(talk.server.commands("music/artists/library_items"))
    talk.press("y", "y")
    talk.run(0.2)
    assert len(talk.server.commands("music/artists/library_items")) == before


def test_without_the_speech_files_nothing_changes(rig):
    rig.press("y", "select")
    assert rig.app.screen == "search" and rig.app.search.typing
