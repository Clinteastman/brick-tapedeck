"""Runs sendspin-cli so the Brick can be a Music Assistant player itself.

It only runs after someone turns on "This Brick" on the speaker screen. Pairing
is done by a person in Music Assistant: this only shows the code.
"""

import json
import os
import queue
import subprocess
import threading
import time
from pathlib import Path

from .client import split_base

POLL = 1.5
SOCKET = "/tmp/tapedeck-player.sock"
FIRST_VOLUME = "30"
READY = "Ready."
STOP_WAIT = 3.0
LOOK_EVERY = 5  # status polls between looks at the sound outputs, while one is chosen
RETRIES = 3  # starts again on a chosen output that is still there, before it gives up
SETTLED = 10  # status polls after which a player has run long enough to be given its tries back
DEFAULT = ""  # wherever PipeWire sends it, as before there was a choice


def parse_status(text):
    """Read the player's key=value status."""
    out = {}
    for line in text.splitlines():
        key, sign, value = line.partition("=")
        if sign:
            out[key.strip()] = value.strip()
    return out


def describe(status):
    """One short line for the speaker screen."""
    if status is None:
        return "Starting."
    if status.get("pairing_code"):
        return f"Pairing code {status['pairing_code']}. Type it into Music Assistant."
    if status.get("pairing_window") == "1":
        return "Music Assistant is asking to pair."
    if status.get("connected") != "1":
        return "Looking for Music Assistant."
    if status.get("paired_servers", "0") == "0":
        return "Not paired yet. In Music Assistant open Settings, Players and pair it."
    return READY


def outputs_in(dump):
    """[(name, label)] for each sound output in pw-dump's JSON."""
    try:
        items = json.loads(dump)
    except (TypeError, ValueError):
        return []
    out = []
    for item in items if isinstance(items, list) else []:
        item = item if isinstance(item, dict) else {}
        props = (item.get("info") or {}).get("props") or {}
        name = props.get("node.name")
        if item.get("type") == "PipeWire:Interface:Node" and props.get("media.class") == "Audio/Sink" and name:
            out.append((str(name), str(props.get("node.description") or props.get("node.nick") or name)))
    return out


class LocalPlayer:
    def __init__(self, folder, config, run=subprocess.Popen, ask=subprocess.run):
        self.folder = Path(folder)
        self.binary = self.folder / "vendor" / "sendspin-cli"
        self.config = config
        self._run, self._ask = run, ask
        self._process = None
        self._wanted = False
        self._turn = 0
        self._lock = threading.Lock()
        self._leaving = None
        self._ducker = None
        self.ducked = None  # not known
        self._stop = threading.Event()
        self._text = ""
        self.client_id = ""
        self.output = DEFAULT  # the one chosen: a PipeWire sink's name
        self.outputs = None  # [(name, label)] as last seen, None before the first look
        self._using = DEFAULT  # the one the running player was started with
        self._looking = False
        self._retries = 0  # starts again on a chosen output that blinked
        self.where = (split_base(config["server"]).hostname, config["sendspin_port"])

    @property
    def installed(self):
        return self.binary.exists()

    @property
    def on(self):
        return self._wanted

    def command(self):
        host, port = self.where
        return [
            str(self.binary),
            *("-s", f"{host}:{port}"),
            *("-n", self.config["brick_player_name"]),
            *("-o", f"pipewire:{self._using}" if self._using else "pipewire"),
            *("--state-dir", str(self.folder / "player-state")),
            *("--control-socket", SOCKET),
            *("--log-level", "warn"),  # the info log prints the pairing secret
        ]

    def start(self, after=None):
        """Turn it on. `after` is the turn a restart expects, so a stop in between wins."""
        if self.on or not self.installed:
            return
        with self._lock:
            if after is not None and self._turn != after:
                return
            self._turn += 1
            self._wanted = True
            self._text = describe(None)
            leaving, turn = self._leaving, self._turn
        if (leaving and leaving.is_alive()) or self.output != DEFAULT:  # a chosen output is looked for first
            threading.Thread(target=self._launch_after, args=(leaving, turn), daemon=True).start()
        else:
            self._launch(turn)

    def _launch_after(self, leaving, turn):
        if leaving:
            leaving.join()  # the old one still holds the sound and the control socket
        self._launch(turn)

    def _launch(self, turn):
        env = self._env()
        if self.output != DEFAULT:
            self._look()  # it may have been plugged in or out since
        with self._lock:
            if turn != self._turn or not self._wanted:
                return
            self._using = self._usable()
            try:
                (self.folder / "player-state").mkdir(exist_ok=True)
                with open(self.folder / "player.log", "wb") as log:
                    process = self._run(self.command(), stdout=log, stderr=log, stdin=subprocess.DEVNULL, env=env)
            except OSError as err:
                self._wanted = False
                self._text = f"Could not start: {err.strerror or err}"
                return
            self._process = process
            self._stop = stop = threading.Event()
        threading.Thread(target=self._watch, args=(process, stop), daemon=True).start()

    @staticmethod
    def _env():
        env = dict(os.environ)
        env.setdefault("XDG_RUNTIME_DIR", "/var/run")
        return env

    def _usable(self):
        """The chosen output if it is there now, else the default."""
        names = [name for name, _ in self.outputs or []]
        return self.output if self.output in names else DEFAULT

    def _look(self):
        """See which sound outputs there are. Off the screen's thread: it runs a program."""
        try:
            done = self._ask(["pw-dump"], capture_output=True, text=True, timeout=5, env=self._env())
        except (OSError, subprocess.TimeoutExpired):
            return
        if done.returncode == 0:
            self.outputs = outputs_in(done.stdout)

    def look(self):
        """Look again in the background, for the options screen."""
        with self._lock:
            if self._looking:
                return
            self._looking = True

        def run():
            try:
                self._look()
            finally:
                self._looking = False

        threading.Thread(target=run, daemon=True).start()

    def choose_output(self, name):
        """Play to this output from now on. It starts again if it was on, which takes a moment."""
        self.output = name or DEFAULT
        if self.on and self._usable() != self._using:
            self.restart()

    def output_here(self):
        """Whether the chosen output is plugged in, as last seen. True for the default."""
        return self.output == DEFAULT or self._usable() == self.output

    def _tell(self, *words, timeout=5):
        try:
            return self._ask(
                [str(self.binary), *words, "--control-socket", SOCKET], capture_output=True, text=True, timeout=timeout
            )
        except (OSError, subprocess.TimeoutExpired):
            return None

    def _watch(self, process, stop):
        polls = 0
        while not stop.wait(POLL):
            polls += 1
            if polls == SETTLED:
                self._retries = 0
            if (self.output != DEFAULT or self._using != DEFAULT) and polls % LOOK_EVERY == 0:
                self._look()
                with self._lock:
                    moved = not stop.is_set() and self._process is process and self._usable() != self._using
                if moved:  # plugged in or pulled out: play to where it can go now
                    threading.Thread(target=self.restart, daemon=True).start()
                    return
            if process.poll() is not None:
                if self._using != DEFAULT:  # most likely its output went away, or blinked: look, and start again
                    self._look()
                    with self._lock:
                        moved = self._usable() != self._using
                        again = not stop.is_set() and self._process is process and (moved or self._retries < RETRIES)
                        if again and not moved:
                            self._retries += 1
                    if again:
                        threading.Thread(target=self.restart, daemon=True).start()
                        return
                with self._lock:
                    if not stop.is_set() and self._process is process:
                        self._process, self._wanted = None, False
                        self._text = "The player stopped. See player.log."
                return
            done = self._tell("status-kv")
            status = parse_status(done.stdout) if done and done.returncode == 0 else None
            if stop.is_set():
                return
            if status:
                self.client_id = status.get("client_id", "")
                if status.get("player_volume_source") == "default":
                    self._tell("player-vol", FIRST_VOLUME)  # it starts at 100, too loud for headphones
            with self._lock:
                if stop.is_set():
                    return
                self._text = describe(status)

    def duck(self, on):
        """Silence the Brick's own sound for a moment, or bring it back. In order, off the screen's thread.

        `ducked` is False once the player has said that its sound is back.
        """
        if self._ducker is None:
            self._ducker = queue.Queue()
            threading.Thread(target=self._duck_when_asked, daemon=True).start()
        with self._lock:
            if on:
                self.ducked = True
            self._ducker.put(on)

    def _duck_when_asked(self):
        while True:
            on = self._ducker.get()
            done = self._tell("player-mute", "on" if on else "off")
            with self._lock:
                if not on and done and done.returncode == 0 and self._ducker.empty():
                    self.ducked = False

    def unduck_now(self):
        done = self._tell("player-mute", "off", timeout=1.5)
        return bool(done and done.returncode == 0)

    def move(self, host, port):
        """Reach the server another way. It starts again if it was on."""
        if (host, port) == self.where:
            return
        was_on = self.on
        self.stop()
        self.where = (host, port)
        if was_on:
            self.start()

    def restart(self):
        with self._lock:
            if not self._wanted:
                return
            turn = self._turn
        self.stop()
        self.start(after=turn + 1)

    def text(self):
        return self._text

    def stop(self, wait=False):
        with self._lock:
            self._turn += 1
            self._wanted = False
            self._stop.set()
            process, self._process = self._process, None
            self._text = ""
            if process and process.poll() is None:
                process.terminate()
                self._leaving = threading.Thread(target=self._see_off, args=(process,), daemon=True)
                self._leaving.start()
        if wait and self._leaving:
            self._leaving.join(STOP_WAIT + 1)

    @staticmethod
    def _see_off(process):
        end = time.monotonic() + STOP_WAIT
        while process.poll() is None and time.monotonic() < end:
            time.sleep(0.05)
        if process.poll() is None:
            process.kill()
