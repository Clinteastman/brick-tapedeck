"""Settings. The token lives alone in token.txt, which git ignores."""

import json
import os
import threading
from pathlib import Path

DEFAULTS = {
    "server": "http://homeassistant.local:8095",
    "volume_step": 2,
    "brick_player": False,
    "brick_player_name": "Tape Deck Brick",
    "sendspin_port": 8927,
    "away_server": "",
    "away_audio": "",
    "fullscreen": True,
}


class Config(dict):
    def __init__(self, folder):
        super().__init__(DEFAULTS)
        self.folder = Path(folder)
        self.problem = None
        path = self.folder / "config.json"
        if path.exists():
            try:
                loaded = json.loads(path.read_text(encoding="utf-8-sig"))
                self.update({k: v for k, v in loaded.items() if type(v) is type(DEFAULTS.get(k))})
            except (ValueError, AttributeError, OSError):
                self.problem = "config.json could not be read, so the normal settings are in use."
        self["volume_step"] = min(5, max(1, self["volume_step"]))

    def token(self):
        try:
            return (self.folder / "token.txt").read_text(encoding="utf-8-sig").strip()
        except (OSError, UnicodeDecodeError):
            return ""


    def save(self, changes):
        """Keep some settings, leaving the rest of config.json as it is."""
        path = self.folder / "config.json"
        try:
            data = json.loads(path.read_text(encoding="utf-8-sig"))
        except OSError:
            data = {}
        except ValueError:
            data = None
        if not isinstance(data, dict):
            os.replace(path, path.with_suffix(".bad"))
            data = {}
        data.update(changes)
        write_safely(path, json.dumps(data, indent=2))
        self.update(changes)

    def save_token(self, token):
        write_safely(self.folder / "token.txt", token + "\n")

    def save_away(self, token_id, secret):
        write_safely(self.folder / "cloudflare.txt", f"{token_id}\n{secret}\n")


def write_safely(path, text):
    """Write the whole file or leave the old one, even if the battery dies."""
    tmp = path.with_suffix(".tmp")
    with open(tmp, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


class State:
    """Small things to remember between runs, such as the chosen speaker."""

    def __init__(self, folder):
        self.path = Path(folder) / "state.json"
        try:
            self.data = json.loads(self.path.read_text(encoding="utf-8"))
            if not isinstance(self.data, dict):
                self.data = {}
        except (OSError, ValueError):
            self.data = {}
        self._lock = threading.Lock()
        self._due = threading.Event()
        self._writer = None

    def get(self, key, default=None):
        return self.data.get(key, default)

    def set(self, key, value):
        if self.data.get(key) == value:
            return
        self.data[key] = value
        if self._lock.acquire(blocking=False):
            try:
                self._write()
            finally:
                self._lock.release()
        else:  # the other thread is at the card: don't wait for it here
            self._soon()

    def later(self, key, value):
        """Like set, but written soon by another thread, so a slow card can't hold up the screen."""
        if self.data.get(key) == value:
            return
        self.data[key] = value
        self._soon()

    def _soon(self):
        if not self._writer:
            self._writer = threading.Thread(target=self._write_when_due, daemon=True)
            self._writer.start()
        self._due.set()

    def _write_when_due(self):
        while True:
            self._due.wait()
            self._due.clear()
            self.flush()

    def flush(self):
        with self._lock:
            self._write()

    def _write(self):
        try:
            write_safely(self.path, json.dumps(self.data))
        except (OSError, RuntimeError):
            pass
