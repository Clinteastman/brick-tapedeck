"""Keeps the Brick's built-in audio compressor off while a music app plays on headphones.

The audio chip's driver turns the compressor on every time playback starts. This
turns it off again, but only with headphones plugged in and a music app running, so
games and the Brick's own speaker are left alone. Run as a KNULLI user service.
"""

import fcntl
import glob
import os
import signal
import time

REGISTERS = "/sys/kernel/debug/regmap/codec/registers"
STATUS = "/proc/asound/card0/pcm0p/sub0/status"
ON, OFF = "a0000000", "00000000"
APPS = {
    "boombrick", "brickchop", "brickchord", "brickglide", "bricklab", "grainbrick-beta2",
    "mutabledreams", "ozma", "sideb", "tapedeck",
}  # fmt: skip
HEADPHONE_BIT = 2
JACK_NAME = "Audio Jack"
EVIOCGNAME, EVIOCGSW = 0x80404506, 0x8008451B


def is_music(path):
    """True for a path inside one of the music apps' folders."""
    return path.startswith("/userdata/") and not APPS.isdisjoint(path.lower().split("/"))


def wanted(playing, plugged, music, now):
    """What to write to the chip, or None to leave it. Anything unexpected is left alone."""
    if not playing or now not in (ON, OFF):
        return None
    want = OFF if plugged and music else ON
    return want if want != now else None


def read(path):
    try:
        with open(path) as f:
            return f.read()
    except OSError:
        return ""


def is_playing():
    return "RUNNING" in read(STATUS)


def register():
    for line in read(REGISTERS).splitlines():
        name, _, value = line.partition(":")
        if name == "0f0":
            return value.strip()
    return ""


def write(value):
    with open(REGISTERS, "w") as f:
        f.write(f"f0 {value}")


def music_running():
    for pid in glob.glob("/proc/[0-9]*"):
        for link in ("cwd", "exe"):
            try:
                if is_music(os.readlink(f"{pid}/{link}")):
                    return True
            except OSError:
                pass
    return False


class Jack:
    def __init__(self):
        self.fd = None

    def _find(self):
        for path in sorted(glob.glob("/dev/input/event*")):
            try:
                fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
            except OSError:
                continue
            try:
                name = bytearray(64)
                fcntl.ioctl(fd, EVIOCGNAME, name)
                if JACK_NAME in name.split(b"\0")[0].decode(errors="replace"):
                    self.fd = fd
                    return
            except OSError:
                pass
            os.close(fd)

    def plugged(self):
        """False while the jack can't be read, which leaves the compressor on."""
        if self.fd is None:
            self._find()
        if self.fd is None:
            return False
        state = bytearray(8)
        try:
            fcntl.ioctl(self.fd, EVIOCGSW, state)
        except OSError:
            os.close(self.fd)
            self.fd = None
            return False
        return bool(state[0] >> HEADPHONE_BIT & 1)


def main():
    def stop(*_):
        raise SystemExit

    signal.signal(signal.SIGTERM, stop)
    jack = Jack()
    was_playing, check_at, ours = False, 0.0, False
    try:
        while True:
            try:
                playing = is_playing()
                now = time.monotonic()
                if not playing:
                    ours = False
                elif not was_playing or now >= check_at:
                    check_at = now + 1.0
                    value = wanted(True, jack.plugged(), music_running(), register())
                    # only put back what this turned off
                    if value == OFF or (value == ON and ours):
                        write(value)
                        ours = value == OFF
                was_playing = playing
            except OSError:
                was_playing = False  # look again in a moment, and never stop for good
                time.sleep(1.0)
            time.sleep(0.1)
    finally:
        try:
            if ours and is_playing() and register() == OFF:
                write(ON)
        except OSError:
            pass


if __name__ == "__main__":
    main()
