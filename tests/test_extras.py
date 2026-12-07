import hashlib
import io
import ssl
import tarfile
import threading
import urllib.error
import zipfile
from pathlib import Path

import pytest

from tapedeck.extras import EXTRAS, Extra, Extras, File


def sha(data):
    return hashlib.sha256(data).hexdigest()


def tarred(name, data):
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w:gz") as tar:
        info = tarfile.TarInfo(name)
        info.size = len(data)
        tar.addfile(info, io.BytesIO(data))
    return out.getvalue()


PROGRAM, MODEL = b"program" * 30000, b"model" * 50000
PACKED = tarred("pack/bin/tool", PROGRAM)
WEB = {"https://a/tool.tar.gz": PACKED, "https://a/cactus": PROGRAM, "https://a/model": MODEL}
SOME = (
    Extra("Tool", "", (File("tool", "https://a/tool.tar.gz", len(PACKED), sha(PACKED), ("pack/bin/tool", len(PROGRAM), sha(PROGRAM))),)),
    Extra("Voice", "", (File("voice/cactus", "https://a/cactus", len(PROGRAM), sha(PROGRAM)), File("voice/model", "https://a/model", len(MODEL), sha(MODEL)))),
)


def make(tmp_path, web=WEB, extras=SOME, machine="aarch64"):
    def opener(request, timeout):
        got = web[request.full_url]
        if isinstance(got, Exception):
            raise got
        return got if hasattr(got, "read") else io.BytesIO(got)

    return Extras(tmp_path, opener, lambda: machine, extras)


def get(extras, n):
    assert extras.press(n) is None
    extras._worker.join(10)
    return extras.poll()


def files(tmp_path):
    return sorted(p.relative_to(tmp_path / "vendor").as_posix() for p in (tmp_path / "vendor").rglob("*") if p.is_file())


def test_a_packed_program_is_unpacked_and_kept(tmp_path):
    extras = make(tmp_path)
    assert extras.rows()[0][1].startswith("Get") and extras.can(0) == "Get"
    assert get(extras, 0) == "Tool is ready."
    assert (tmp_path / "vendor/tool").read_bytes() == PROGRAM and files(tmp_path) == ["tool"]
    assert extras.rows()[0][1] == "Have it" and extras.press(0) == "You have this one."
    assert make(tmp_path).rows()[0][1] == "Have it"


def test_two_files_come_together(tmp_path):
    assert get(make(tmp_path), 1) == "Voice is ready."
    assert files(tmp_path) == ["voice/cactus", "voice/model"]


@pytest.mark.parametrize(
    "bad, words",
    [
        (b"x" * len(MODEL), "not the file expected"),
        (MODEL + b"more", "not the file expected"),
        (MODEL[:-1], "cut short"),
        (urllib.error.URLError("no"), "Check the wifi"),
        (TimeoutError(), "Check the wifi"),
        (urllib.error.HTTPError("https://a/model", 404, "gone", None, None), "newer Tape Deck"),
        (urllib.error.URLError(ssl.SSLCertVerificationError("early")), "clock"),
        (ValueError("odd"), "did not work"),
        (OSError(28, "No space left on device"), "No space left"),
    ],
)
def test_nothing_is_kept_unless_all_of_it_is_right(tmp_path, bad, words):
    old = tmp_path / "vendor/voice"
    old.mkdir(parents=True)
    (old / "cactus").write_bytes(b"old")
    (old / "model").write_bytes(b"older")
    extras = make(tmp_path, {**WEB, "https://a/model": bad})
    assert extras.rows()[1][1] == "Update"
    assert words in get(extras, 1)
    assert (old / "cactus").read_bytes() == b"old" and files(tmp_path) == ["voice/cactus", "voice/model"]
    extras._open = make(tmp_path)._open
    assert get(extras, 1) == "Voice is ready."


@pytest.mark.parametrize("packed", [tarred("pack/bin/other", PROGRAM), tarred("pack/bin/tool", b"evil" * 100), b"not a package"])
def test_a_package_with_the_wrong_thing_inside_is_not_kept(tmp_path, packed):
    f = SOME[0].files[0]
    one = (Extra("Tool", "", (File(f.to, f.url, len(packed), sha(packed), f.inside),)),)
    extras = make(tmp_path, {f.url: packed}, one)
    assert get(extras, 0) != "Tool is ready." and files(tmp_path) == []


def test_stopping_part_way(tmp_path):
    waiting, go = threading.Event(), threading.Event()

    class Slow(io.BytesIO):
        def read(self, n=-1):
            waiting.set()
            go.wait(5)
            return super().read(n)

    extras = make(tmp_path, {**WEB, "https://a/cactus": Slow(PROGRAM)})
    assert extras.press(1) is None and waiting.wait(5)
    assert extras.can(0) == "" and extras.can(1) == "Stop"
    assert extras.rows()[1][1] == "0%" and extras.press(0) == "One at a time."
    assert extras.press(1) == "Stopping."
    go.set()
    extras._worker.join(5)
    assert extras.poll() == "Stopped. Nothing was changed." and files(tmp_path) == [] and extras.poll() is None


def test_parts_left_by_a_hard_stop_go(tmp_path):
    (tmp_path / "vendor/voice").mkdir(parents=True)
    (tmp_path / "vendor/voice/cactus.part").write_bytes(b"x")
    make(tmp_path)
    assert files(tmp_path) == []


def test_the_real_list():
    for e in EXTRAS:
        for f in e.files:
            assert f.url.startswith("https://") and len(f.sha256) == 64 and ".." not in f.to and "/latest" not in f.url and "/main/" not in f.url
            assert len(f.kept[1]) == 64
    assert {f.to for e in EXTRAS for f in e.files} == {"sendspin-cli", "voice/cactus", "voice/whistle.cact", "cloudflared"}


def test_the_screen(rig, tmp_path):
    assert "extras" not in [t[0] for t in rig.app.option_tiles()]
    rig.app.extras = make(tmp_path / "other", machine="x86_64")
    assert "extras" not in [t[0] for t in rig.app.option_tiles()]
    rig.app.extras = make(tmp_path / "x")

    class Local:
        on, client_id = False, "brick"
        installed = property(lambda self: (tmp_path / "x/vendor/tool").exists())
        where = None
        output, outputs = "", []

        def look(self):
            pass

        def output_here(self):
            return True

        def move(self, *where):
            self.where = where

        def text(self):
            return ""

    rig.app._local = Local()
    rig.app.config["server"] = "http://192.168.1.10:8095"  # set after the start
    rig.press("start", "up", "a")
    assert rig.app.screen == "extras" and rig.app.local is None
    rig.press("a")
    rig.until(lambda: rig.deck.toast == "Tool is ready.")
    assert rig.app.local is rig.app._local
    assert rig.app.local.where == ("192.168.1.10", rig.app.config["sendspin_port"])
    rig.press("up", "up", "b")
    assert rig.app.screen == "options"


@pytest.mark.skipif(not (Path(__file__).parent.parent / ".git").exists(), reason="made from git")
def test_the_package_has_what_is_needed_and_nothing_private(tmp_path):
    import sys

    sys.path.insert(0, str(Path(__file__).parent.parent / "tools"))
    import package

    made = package.build(tmp_path)
    with zipfile.ZipFile(made) as z:
        names = z.namelist()
        assert z.getinfo("Tape Deck.sh").external_attr >> 16 == 0o755
        assert b"](docs/" not in z.read("tapedeck/README.md")
        assert b"\r" not in z.read("Tape Deck.sh") + z.read("tapedeck/uninstall")
    assert {"Tape Deck.sh", "tapedeck/main.py", "tapedeck/uninstall", "tapedeck/tapedeck/app.py", "tapedeck/art/sideb/tapeA.png", "tapedeck/NOTICE", "tapedeck/brick_ui/VENDORED.json", "tapedeck/brick_ui/looks/vfd.py"} <= set(names)
    assert not [n for n in names if any(w in n for w in ("token", "cloudflare.txt", "config.json", "state.json", "vendor", "tests/", ".git"))]
    assert made.read_bytes() == package.build(tmp_path / "again").read_bytes()
