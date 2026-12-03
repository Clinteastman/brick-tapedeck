import importlib.util
import sys
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture
def comp(monkeypatch):
    monkeypatch.setitem(sys.modules, "fcntl", types.SimpleNamespace(ioctl=None))
    spec = importlib.util.spec_from_file_location("compressor_off", ROOT / "brick" / "compressor_off.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_only_off_for_a_music_app_on_headphones(comp):
    assert comp.wanted(True, True, True, comp.ON) == comp.OFF
    assert comp.wanted(True, True, True, comp.OFF) is None
    for plugged, music in ((False, True), (True, False), (False, False)):
        assert comp.wanted(True, plugged, music, comp.ON) is None
        assert comp.wanted(True, plugged, music, comp.OFF) == comp.ON


def test_never_touches_a_stopped_chip_or_an_unknown_value(comp):
    for value in (comp.ON, comp.OFF):
        assert comp.wanted(False, True, True, value) is None
    for value in ("", "b0000000", "80000000"):
        assert comp.wanted(True, True, True, value) is None


def test_knows_music_apps_from_games(comp):
    for path in ("/userdata/roms/ports/tapedeck", "/userdata/roms/ports/sideb/bin/x", "/userdata/OZMA/App"):
        assert comp.is_music(path)
    for path in ("/userdata/roms/ports/somegame", "/usr/bin/tapedeck", "/userdata/roms/ports", "/tapedeck"):
        assert not comp.is_music(path)


def run(comp, monkeypatch, steps):
    """Each step is (playing, plugged, music). Returns what was written, by step."""
    chip = {"reg": comp.OFF, "playing": False}
    wrote, at = [], iter(steps)
    clock = [0.0]

    def sleep(_):
        clock[0] += 2.0
        step(next(at, None))

    def step(s):
        if s is None:
            raise SystemExit
        playing, chip["plugged"], chip["music"] = s
        if playing != chip["playing"]:
            chip["reg"] = comp.ON if playing else comp.OFF  # what the driver does
        chip["playing"] = playing

    def write(value):
        chip["reg"] = value
        wrote.append(value)

    monkeypatch.setattr(comp, "is_playing", lambda: chip["playing"])
    monkeypatch.setattr(comp, "register", lambda: chip["reg"])
    monkeypatch.setattr(comp, "music_running", lambda: chip["music"])
    monkeypatch.setattr(comp, "write", write)
    monkeypatch.setattr(comp, "Jack", lambda: types.SimpleNamespace(plugged=lambda: chip["plugged"]))
    monkeypatch.setattr(comp.signal, "signal", lambda *a: None)
    monkeypatch.setattr(comp, "time", types.SimpleNamespace(monotonic=lambda: clock[0], sleep=sleep))
    step(next(at))
    with pytest.raises(SystemExit):
        comp.main()
    return wrote, chip["reg"]


def test_every_start_is_turned_off_and_put_back_when_the_service_stops(comp, monkeypatch):
    on = (True, True, True)
    wrote, reg = run(comp, monkeypatch, [(False, True, True), on, on, (False, True, True), on, on])
    assert wrote == [comp.OFF, comp.OFF, comp.ON] and reg == comp.ON


def test_pulling_the_plug_brings_the_compressor_back(comp, monkeypatch):
    wrote, _ = run(comp, monkeypatch, [(True, True, True), (True, False, True), (True, True, True), (False, True, True)])
    assert wrote == [comp.OFF, comp.ON, comp.OFF]


def test_games_are_left_alone(comp, monkeypatch):
    assert run(comp, monkeypatch, [(True, True, False)] * 4)[0] == []


def test_an_error_does_not_stop_the_service_for_good(comp, monkeypatch):
    real, fails = comp.wanted, [2]

    def sometimes(*a):
        if fails[0]:
            fails[0] -= 1
            raise OSError("busy")
        return real(*a)

    monkeypatch.setattr(comp, "wanted", sometimes)
    wrote, _ = run(comp, monkeypatch, [(True, True, True)] * 8 + [(False, True, True)])
    assert wrote[0] == comp.OFF


def test_an_error_while_putting_it_back_is_not_a_crash(comp, monkeypatch):
    writes = []

    def write(value):
        writes.append(value)
        if value == comp.ON:
            raise OSError("gone")

    monkeypatch.setattr(comp, "is_playing", lambda: True)
    monkeypatch.setattr(comp, "register", lambda: comp.OFF if writes else comp.ON)
    monkeypatch.setattr(comp, "music_running", lambda: True)
    monkeypatch.setattr(comp, "write", write)
    monkeypatch.setattr(comp, "Jack", lambda: types.SimpleNamespace(plugged=lambda: True))
    monkeypatch.setattr(comp.signal, "signal", lambda *a: None)

    def stop(_):
        raise SystemExit

    monkeypatch.setattr(comp, "time", types.SimpleNamespace(monotonic=lambda: 0.0, sleep=stop))
    with pytest.raises(SystemExit):
        comp.main()
    assert writes == [comp.OFF, comp.ON]


def test_a_jack_that_is_not_there_yet_is_looked_for_again(comp, monkeypatch):
    found = [[], ["/dev/input/event2"]]
    monkeypatch.setattr(comp.glob, "glob", lambda _p: found.pop(0) if found else [])
    monkeypatch.setattr(comp.os, "open", lambda *a: 7)
    monkeypatch.setattr(comp.os, "O_NONBLOCK", 0, raising=False)
    monkeypatch.setattr(comp.os, "close", lambda fd: None)

    def ioctl(_fd, what, buf):
        if what == comp.EVIOCGNAME:
            buf[:23] = b"audiocodec Audio Jack\0\0"
        elif found is not None:
            buf[0] = 4

    comp.fcntl.ioctl = ioctl
    jack = comp.Jack()
    assert not jack.plugged() and jack.plugged()

    def gone(*_a):
        raise OSError("unplugged device")

    comp.fcntl.ioctl = gone
    assert not jack.plugged() and jack.fd is None
