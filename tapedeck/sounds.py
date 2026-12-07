"""The deck's key sounds: a clunk for play and stop, the tape popping out and going home, and a
whirr while it winds. The recordings are in art/sounds, with their makers in CREDITS.md there.

They always play on the Brick itself, at its own volume, wherever the music is playing: they
belong to the deck, not to the speakers. They never go through Music Assistant. They come out
where the Brick's own Sound out is set, such as a USB-C dongle, and PipeWire mixes them in
with the Brick's music there.

The sound side of pygame starts on the app's own thread, as SDL wants, at the first tick
after start(): about a third of a second, once, after the first frame is up. If it cannot start
(no sound device), there are simply no sounds.
"""

import os
import sys
import time
from pathlib import Path

import pygame

NAMES = ("play", "stop", "eject", "insert", "ffwd", "rewind")
LETGO = 120  # ms the whirr takes to die away when the button is let go
DRIVERS = ("pipewire", "pulseaudio", "alsa")  # on the Brick, tried in turn; the first that starts is kept


def log(text):
    print(f"sounds: {text}", flush=True)


class Sounds:
    def __init__(self, folder, mixer=None, clock=time.monotonic):
        self._folder = Path(folder)
        self._mixer = mixer
        self._clock = clock
        self._sounds = None  # by name, once ready; empty if they could not be had
        self._wanted = False  # open at the next tick
        self.device = ""  # the PipeWire output to play to; empty for the usual one
        self._later = []  # (when, name) to play then
        self.winding = None  # the whirr going round, and its channel
        self.level = 1.0  # how loud, 0 to 1, of the recordings as they are; the music is not touched

    def start(self):
        """Get the sound device and the recordings ready at the next tick."""
        self._wanted = True

    def use(self, device):
        """Play to this PipeWire output from now on (empty for the usual one). If it was open, it
        opens again there at the next tick."""
        device = device or ""
        if device == self.device:
            return
        self.device = device
        if self._sounds is None:
            return  # not open: it opens there when it does
        self.hush()
        mixer = self._mixer or pygame.mixer
        if mixer.get_init():
            mixer.quit()
        self._sounds = None
        self._wanted = True

    def loudness(self, level):
        """Play them this loud from now on, 0 to 1. Only these sounds change, never the music."""
        level = min(1.0, max(0.0, float(level)))
        if level == self.level:
            return
        self.level = level
        for sound in (self._sounds or {}).values():
            sound.set_volume(level)  # a whirr going round changes at once

    def _load(self):
        mixer = self._mixer or pygame.mixer
        sounds = {}
        try:
            if _open(mixer, self.device):
                sounds = {name: mixer.Sound(str(self._folder / f"{name}.wav")) for name in NAMES}
                for sound in sounds.values():
                    sound.set_volume(self.level)
        except (pygame.error, OSError) as error:
            log(f"no sounds: {error}")
        self._sounds = sounds

    def _ready(self):
        if self._sounds is None:
            self._load()  # a press before the tick that would have: now, then
        return self._sounds

    def play(self, name, delay=0.0):
        """Play this once, now or after a delay in seconds."""
        if delay > 0:
            self._later.append((self._clock() + delay, name))
            return
        sound = self._ready().get(name)
        if sound:
            sound.play()

    def drop(self, name):
        """Forget this one if it is still waiting to play."""
        self._later = [(when, later) for when, later in self._later if later != name]

    def wind(self, name):
        """Whirr round and round, until unwind. The other way stops the first."""
        if self.winding and self.winding[0] == name:
            return
        self.unwind()
        sound = self._ready().get(name)
        if sound:
            self.winding = (name, sound.play(loops=-1))

    def unwind(self):
        if self.winding:
            channel = self.winding[1]
            if channel:
                channel.fadeout(LETGO)
            self.winding = None

    def tick(self):
        if self._wanted and self._sounds is None:
            self._load()
        self._wanted = False
        if self._later:
            now = self._clock()
            due = [name for when, name in self._later if when <= now]
            self._later = [(when, name) for when, name in self._later if when > now]
            for name in due:
                self.play(name)

    def hush(self):
        """Stop everything, now and to come."""
        self._later = []
        self.unwind()
        if self._sounds:
            (self._mixer or pygame.mixer).stop()

    def close(self):
        self.hush()
        mixer = self._mixer or pygame.mixer
        if self._sounds is not None and mixer.get_init():
            mixer.quit()


def _open(mixer, device=""):
    """Start the sound device, on this PipeWire output if one is given. On the Brick SDL has only
    ALSA, whose usual output is PipeWire's. SDL opens only ALSA names it lists itself, so the output
    is asked for with PIPEWIRE_NODE, which PipeWire's ALSA plugin reads as the device opens. It is
    set only for that moment, so nothing the app starts later sees it. An output that is not there
    leaves PipeWire to use the usual one."""
    if mixer.get_init():
        return True
    if sys.platform.startswith("linux"):
        os.environ.setdefault("XDG_RUNTIME_DIR", "/var/run")
    chosen = os.environ.get("SDL_AUDIODRIVER")
    drivers = [chosen] if chosen or not sys.platform.startswith("linux") else DRIVERS
    for driver in drivers:
        if driver:
            os.environ["SDL_AUDIODRIVER"] = driver
        to = f" to {device}" if device and driver == "alsa" else ""
        was = os.environ.get("PIPEWIRE_NODE")
        if to:
            os.environ["PIPEWIRE_NODE"] = device
        try:
            # a small buffer, so a click comes with its press
            mixer.init(frequency=44100, size=-16, channels=2, buffer=512)
            log(f"playing through {driver or 'the usual device'}{to}")
            return True
        except pygame.error as error:
            log(f"{driver or 'the usual device'}{to}: {error}")
        finally:
            if to:
                if was is None:
                    os.environ.pop("PIPEWIRE_NODE", None)
                else:
                    os.environ["PIPEWIRE_NODE"] = was
    if not chosen:
        os.environ.pop("SDL_AUDIODRIVER", None)
    return False
