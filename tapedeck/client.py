"""Music Assistant websocket client.

All network work happens on background threads. Results and events wait in a
queue until pump() is called, so every callback runs on the caller's thread and
a slow source can never freeze the screen.
"""

import itertools
import json
import queue
import threading
import time
from urllib.parse import urlsplit

from .errors import OFFLINE, TIMEOUT, MAError, is_rate_limit
from .ws import WebSocket, WSError, WSTimeout

NO_TOKEN, CONNECTING, AUTH_FAILED, READY, LOST = "no_token", "connecting", "auth_failed", "ready", "lost"
RETRY_DELAYS = (3.0, 8.0)
IDLE_PING = 15.0
AUTH_RETRY = 60.0


def split_base(base):
    return urlsplit(base if "://" in base else "http://" + base)


def ws_url(base):
    u = split_base(base)
    scheme = "wss" if u.scheme in ("https", "wss") else "ws"
    return f"{scheme}://{u.netloc}/ws"


class _Pending:
    def __init__(self, command, args, on_done, timeout, retries):
        self.command, self.args, self.on_done = command, args, on_done
        self.timeout, self.retries = timeout, retries
        self.deadline = 0.0
        self.parts = []


class Client:
    def __init__(self, base_url, token, clock=time.monotonic, backoff=(1, 2, 4, 8, 15), retry_delays=RETRY_DELAYS):
        self.url = ws_url(base_url)
        self._token = token
        self._clock = clock
        self._backoff = backoff
        self._retry_delays = retry_delays
        self._ids = itertools.count(1)
        self._inbox = queue.Queue()
        self._outbox = queue.Queue()
        self._pending = {}
        self._delayed = []
        self._ws = None
        self._lock = threading.Lock()
        self._epoch = 0
        self._generation = 0
        self._stop = threading.Event()
        self._wake = threading.Event()
        self._threads = []
        self.state = CONNECTING if token else NO_TOKEN
        self.server_info = {}
        self.refused = False  # reached a server, but not ours
        self.expect = ""  # the server's id, so the token never goes to another machine
        self.on_event = lambda event, object_id, data: None
        self.on_state = lambda state: None

    # caller's thread

    def start(self):
        if not self._token:
            return
        for target in (self._run, self._writer):
            t = threading.Thread(target=target, daemon=True)
            t.start()
            self._threads.append(t)

    def _change(self, **settings):
        """Change how to connect. Anything from before the change is ignored from here on."""
        with self._lock:
            for name, value in settings.items():
                setattr(self, name, value)
            self._epoch += 1
        if self.state == READY:
            self._generation = -1
            self._set_state((LOST, {}), -1)
        ws = self._ws
        if ws:
            ws.close()
        self._wake.set()
        if self._token and not self._threads and not self._stop.is_set():
            self.start()

    def use_token(self, token):
        """Take a token that was added or changed while running, and try it."""
        if token and self.state == NO_TOKEN:
            self.state = CONNECTING
        self._change(_token=token)
        if not token:
            self._set_state((NO_TOKEN, {}), -1)

    def set_base(self, base_url):
        """Use another way to reach the same server."""
        self._change(url=ws_url(base_url))

    def switch(self, base_url, token, expect):
        """Try another server or token, from a clean start."""
        self._change(url=ws_url(base_url), _token=token, expect=expect, refused=False)
        self._set_state((CONNECTING if token else NO_TOKEN, {}), -1)

    def reconnect(self):
        """Drop the connection and make a new one straight away."""
        self._change()

    def stop(self):
        self._stop.set()
        self._wake.set()
        self._outbox.put(None)
        ws = self._ws
        if ws:
            ws.close()
        for t in self._threads:
            t.join(2)

    def call(self, command, on_done=None, timeout=20.0, retries=0, **args):
        """Send a command. on_done(result, error) runs on this thread, usually from pump()."""
        args = {k: v for k, v in args.items() if v is not None}
        self._send(_Pending(command, args, on_done, timeout, retries))

    def read(self, command, on_done, timeout=45.0, **args):
        """A read, which is safe to repeat if the source asks us to slow down."""
        self.call(command, on_done, timeout, len(self._retry_delays), **args)

    def pump(self, limit=200):
        for _ in range(limit):
            try:
                kind, generation, payload, epoch = self._inbox.get_nowait()
            except queue.Empty:
                break
            if kind == "state":
                if epoch == self._epoch:
                    self._set_state(payload, generation)
            elif generation == self._generation:
                self._message(payload)
        now = self._clock()
        for mid in [m for m, p in self._pending.items() if p.deadline <= now]:
            self._finish(self._pending.pop(mid), None, MAError(TIMEOUT))
        due = [p for t, p in self._delayed if t <= now]
        if due:
            self._delayed = [(t, p) for t, p in self._delayed if t > now]
            for p in due:
                self._send(p)

    def _send(self, p):
        if self.state != READY:
            self._finish(p, None, MAError(OFFLINE))
            return
        mid = str(next(self._ids))
        p.deadline = self._clock() + p.timeout
        p.parts = []
        self._pending[mid] = p
        body = json.dumps({"message_id": mid, "command": p.command, "args": p.args})
        self._outbox.put((self._generation, body))

    def _set_state(self, payload, generation):
        state, info = payload
        if state == READY:
            self._generation = generation
            self.server_info = info
        changed = state != self.state
        self.state = state
        if state != READY:
            waiting = list(self._pending.values()) + [p for _, p in self._delayed]
            self._pending.clear()
            self._delayed = []
            for p in waiting:
                self._finish(p, None, MAError(OFFLINE))
        if changed or state == READY:
            self.on_state(state)

    def _message(self, msg):
        if "event" in msg:
            self.on_event(msg["event"], msg.get("object_id"), msg.get("data"))
            return
        mid = str(msg.get("message_id"))
        p = self._pending.get(mid)
        if p is None:
            return
        if "error_code" in msg:
            del self._pending[mid]
            err = MAError(msg["error_code"], str(msg.get("details") or ""))
            if p.retries > 0 and is_rate_limit(err):
                delay = self._retry_delays[len(self._retry_delays) - p.retries]
                p.retries -= 1
                self._delayed.append((self._clock() + delay, p))
            else:
                self._finish(p, None, err)
            return
        result = msg.get("result")
        if msg.get("partial"):
            p.parts.extend(result or [])
            p.deadline = self._clock() + p.timeout
            return
        del self._pending[mid]
        if p.parts:
            result = p.parts + list(result or [])
        self._finish(p, result, None)

    @staticmethod
    def _finish(p, result, error):
        if p.on_done:
            p.on_done(result, error)

    # network threads

    def _writer(self):
        while not self._stop.is_set():
            item = self._outbox.get()
            if item is None:
                return
            generation, body = item
            ws = self._ws
            if ws is None or ws.generation != generation:
                continue
            try:
                ws.send_text(body)
            except WSError:
                ws.close()

    def _run(self):
        attempt = generation = 0
        while not self._stop.is_set():
            self._wake.clear()
            with self._lock:
                url, token, expect, epoch = self.url, self._token, self.expect, self._epoch
            if not token:
                self._wake.wait()
                continue
            generation += 1
            outcome = LOST
            try:
                ws = WebSocket.connect(url)
                try:
                    info = json.loads(ws.recv())
                    if epoch != self._epoch:
                        raise WSError("changed meanwhile")
                    self.refused = bool(expect) and info.get("server_id") != expect
                    if self.refused:
                        raise WSError("another server")
                    ws.send_text(json.dumps({"message_id": "auth", "command": "auth", "args": {"token": token}}))
                    reply = self._wait_for(ws, "auth")
                    if "error_code" in reply:
                        outcome = AUTH_FAILED
                    else:
                        ws.generation = generation
                        self._ws = ws
                        if epoch != self._epoch:  # after _ws is set, so a change sees one or the other
                            raise WSError("changed meanwhile")
                        attempt = 0
                        self._inbox.put(("state", generation, (READY, info), epoch))
                        self._read_loop(ws, generation)
                finally:
                    self._ws = None
                    ws.close()
            except Exception:  # noqa: BLE001 - whatever is at that address, keep trying
                pass
            if self._stop.is_set():
                return
            if epoch != self._epoch:
                attempt = 0
                continue
            self._inbox.put(("state", generation, (outcome, {}), epoch))
            delay = AUTH_RETRY if outcome == AUTH_FAILED else self._backoff[min(attempt, len(self._backoff) - 1)]
            attempt += 1
            self._wake.wait(delay)

    @staticmethod
    def _wait_for(ws, mid):
        while True:
            text = ws.recv()
            msg = json.loads(text) if text else {}
            if str(msg.get("message_id")) == mid:
                return msg

    def _read_loop(self, ws, generation):
        ws.settimeout(IDLE_PING)
        quiet = 0
        while not self._stop.is_set():
            try:
                text = ws.recv()
            except WSTimeout:
                quiet += 1
                if quiet > 2:
                    return
                ws.ping()
                continue
            quiet = 0
            if text:
                self._inbox.put(("msg", generation, json.loads(text), None))
