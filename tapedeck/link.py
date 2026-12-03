"""Reaches Music Assistant from away, through a private Cloudflare link.

At home nothing here runs. Away, cloudflared makes two ports on this machine that lead
to the server. The service token lives in cloudflare.txt, which git ignores: the ID on
the first line and the secret on the second.
"""

import http.client
import json
import os
import queue
import socket
import subprocess
import threading
import time
import urllib.request
from pathlib import Path
from urllib.parse import urlsplit

from .client import split_base

CONTROL_PORT, AUDIO_PORT = 18095, 18927
HOME_WAIT = 2.5
HOME_TRIES = 2
BETWEEN = 1.0
OPEN_WAIT = 10.0
LOG_LIMIT = 256 * 1024


def same_server(info, server_id):
    """True if this really is our Music Assistant, not another machine at that address."""
    found = info.get("server_id") if isinstance(info, dict) else None
    return bool(found) and server_id in ("", found)


def fetch_info(base, wait=HOME_WAIT):
    with urllib.request.urlopen(base.rstrip("/") + "/info", timeout=wait) as reply:
        return json.loads(reply.read(65536))


def listening(port):
    try:
        socket.create_connection(("127.0.0.1", port), 1).close()
        return True
    except OSError:
        return False


class Link:
    def __init__(self, folder, config, server_id="", run=subprocess.Popen, info=fetch_info, up=listening):
        self.folder = Path(folder)
        self.config = config
        self.server_id = server_id
        self.binary = self.folder / "vendor" / "cloudflared"
        self.away = False
        self._run, self._info, self._up = run, info, up
        self._processes = []
        self._results = queue.Queue()
        self._busy = False
        self._closed = False
        self._looking = None

    @property
    def base(self):
        return f"http://127.0.0.1:{CONTROL_PORT}" if self.away else self.config["server"]

    @property
    def audio(self):
        if self.away:
            return "127.0.0.1", AUDIO_PORT
        return split_base(self.config["server"]).hostname, self.config["sendspin_port"]

    def picture(self, url):
        """Where to fetch a cover from. Only the server's own pictures change."""
        parts, home = urlsplit(url), split_base(self.config["server"])
        if self.away and parts.netloc == home.netloc:
            return parts._replace(scheme="http", netloc=f"127.0.0.1:{CONTROL_PORT}").geturl()
        return url

    def secret(self):
        """The service token's two lines, or None."""
        try:
            lines = (self.folder / "cloudflare.txt").read_text(encoding="utf-8-sig").split()
        except (OSError, UnicodeDecodeError):
            return None
        return lines if len(lines) == 2 else None

    @property
    def set_up(self):
        return bool(self.binary.exists() and self.config["away_server"] and self.config["away_audio"] and self.secret())

    # finding the way, off the main thread

    def check(self):
        if not self._busy:
            self._busy = True
            self._looking = threading.Thread(target=self._look, daemon=True)
            self._looking.start()

    def poll(self):
        """True when the way to the server has just changed."""
        changed = False
        while not self._results.empty():
            away = self._results.get()
            self._busy = False
            if away is not None and away != self.away:
                self.away, changed = away, True
        if changed and not self.away:
            self.close()
        return changed

    def _look(self):
        result = None
        try:
            # one missed answer is not enough: the server may only be restarting
            if any(self._try_home(n) for n in range(HOME_TRIES)):
                result = False
            elif self.set_up and self._open():
                result = True
        except Exception:  # noqa: BLE001 - a strange answer must not stop it looking again
            result = None
        finally:
            self._results.put(result)

    def _try_home(self, n):
        if n and not self._closed:
            time.sleep(BETWEEN)
        return self.at_home()

    def at_home(self):
        return self._reaches(self.config["server"])

    def _reaches(self, base):
        try:
            return same_server(self._info(base), self.server_id)
        except (OSError, ValueError, http.client.HTTPException):
            return False

    def _open(self):
        ours = self._processes and all(p.poll() is None for p in self._processes)
        # after a hard stop an older pair may still be running, and will do
        left_over = not self._processes and self._up(CONTROL_PORT) and self._up(AUDIO_PORT)
        if not ours and not left_over:
            self.close()
            token_id, token_secret = self.secret()
            # in the environment, so they do not show in the list of running programs
            env = {**os.environ, "TUNNEL_SERVICE_TOKEN_ID": token_id, "TUNNEL_SERVICE_TOKEN_SECRET": token_secret}
            try:
                for host, port in ((self.config["away_server"], CONTROL_PORT), (self.config["away_audio"], AUDIO_PORT)):
                    command = [str(self.binary), "access", "tcp", "--hostname", host, "--url", f"127.0.0.1:{port}"]
                    if self._closed:
                        break
                    with open(self._log(), "ab") as log:
                        self._processes.append(
                            self._run(command, stdout=log, stderr=log, stdin=subprocess.DEVNULL, env=env)
                        )
            except OSError:
                self.close()
                return False
        end = time.monotonic() + OPEN_WAIT
        while time.monotonic() < end and not self._closed:
            # the ports open at once, so ask through them to know the far end is there
            if self._up(CONTROL_PORT) and self._up(AUDIO_PORT):
                if self._reaches(f"http://127.0.0.1:{CONTROL_PORT}"):
                    return True
            time.sleep(0.2)
        self.close()
        return False

    def _log(self):
        path = self.folder / "link.log"
        if path.exists() and path.stat().st_size > LOG_LIMIT:
            path.unlink()
        return path

    def close(self):
        processes, self._processes = self._processes, []
        for p in processes:
            if p.poll() is None:
                p.terminate()

    def stop(self):
        self._closed = True
        end = time.monotonic() + 2
        while self._busy and self._looking and self._looking.is_alive() and time.monotonic() < end:
            self.close()
            time.sleep(0.05)
        self.close()
