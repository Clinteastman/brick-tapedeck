"""The settings web page, for pasting a token from a phone or PC.

It only runs while the settings screen is open, only answers machines on the local
network, and needs the code shown on that screen. It never shows a saved secret.
Nothing here saves anything: the app tries what was sent first, then keeps it.
"""

import html
import http.server
import ipaddress
import queue
import secrets
import socket
import threading
from urllib.parse import parse_qs, urlsplit

PORT = 8765
BODY_LIMIT = 16 * 1024
TRIES = 5
ALL_TRIES = 40
WAIT = 5
AT_ONCE = 4
WHOLE = 15.0  # no visitor keeps a place longer than this
FIELDS = {"server": 200, "token": 4000, "away_server": 200, "away_audio": 200, "away_id": 200, "away_secret": 300}

PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Tape Deck</title><style>
body{{background:#000;color:#eee;font:17px/1.5 system-ui,sans-serif;max-width:34em;margin:2em auto;padding:0 16px}}
h1{{color:#ff9d1e;font-size:1.4em}}label{{display:block;margin:1.1em 0 .3em}}small{{color:#999}}
input,textarea{{width:100%;box-sizing:border-box;background:#161616;color:#eee;border:1px solid #444;border-radius:6px;padding:.6em;font:inherit}}
button{{margin:1.6em 0;background:#ff9d1e;color:#000;border:0;border-radius:6px;padding:.8em 1.6em;font:inherit;font-weight:600}}
.note{{border-left:3px solid #ff9d1e;padding-left:.8em}}details{{margin-top:1.4em}}</style></head><body>
<h1>Tape Deck settings</h1>{note}{form}</body></html>"""

FORM = """<form method="post" action="/" autocomplete="off">
<label>Code on the Tape Deck screen<input name="code" inputmode="numeric" maxlength="6" required></label>
<label>Music Assistant address <small>Leave empty to keep the one you have. A new one needs its token too.</small><input name="server" placeholder="http://192.168.1.10:8095"></label>
<label>Token <small>Music Assistant, Settings, your profile. Leave empty to keep the one you have.</small>
<textarea name="token" rows="4" spellcheck="false"></textarea></label>
<details><summary>Away from home (Cloudflare)</summary>
<p><small>Leave anything empty to keep what you have.</small></p>
<label>Address for Music Assistant<input name="away_server" placeholder="tapedeck.example.com"></label>
<label>Address for the sound<input name="away_audio" placeholder="tapedeck-audio.example.com"></label>
<label>Service token ID<input name="away_id"></label>
<label>Service token secret<input name="away_secret" type="password"></label></details>
<button>Send to Tape Deck</button></form>"""


def local_address(server):
    """This machine's own address on the way to the server, or ''."""
    host = urlsplit(server if "://" in server else "http://" + server).hostname or ""
    try:
        ipaddress.IPv4Address(host)
    except ValueError:
        host = "192.168.0.1"  # never look a name up here: it could hold up the screen
    for target in (host, "192.168.0.1"):
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
                s.connect((target, 9))  # sends nothing, only picks the way out
                return s.getsockname()[0]
        except OSError:
            continue
    return ""


def is_local(address):
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return False
    mapped = getattr(ip, "ipv4_mapped", None)
    ip = mapped or ip
    return ip.is_private or ip.is_loopback or ip.is_link_local


def clean(form):
    """The settings from a form, or a message about what is wrong."""
    out = {}
    for name, limit in FIELDS.items():
        value = form.get(name, "").strip()
        if name == "token":
            value = "".join(value.split())  # pasting can wrap it over several lines
        if len(value) > limit or any(ord(c) < 32 for c in value):
            return f"That {name.replace('_', ' ')} does not look right."
        out[name] = value
    if out["server"]:
        server = out["server"] if "://" in out["server"] else "http://" + out["server"]
        try:
            parts = urlsplit(server)
            port = parts.port
        except ValueError:
            return "That address does not look right."
        if parts.scheme not in ("http", "https") or not parts.hostname or parts.username or parts.query or parts.fragment:
            return "That address does not look right."
        if parts.path not in ("", "/"):
            return "Leave off everything after the port."
        out["server"] = f"{parts.scheme}://{parts.hostname}:{port or (443 if parts.scheme == 'https' else 8095)}"
    for name in ("away_server", "away_audio"):
        host = urlsplit("//" + out[name].split("://")[-1].rstrip("/")).hostname or ""
        if out[name] and not all(part and part.replace("-", "a").isalnum() for part in host.split(".")):
            return "That away address does not look right."
        out[name] = host if out[name] else ""
    if bool(out["away_server"]) != bool(out["away_audio"]):
        return "Away from home needs both addresses."
    if bool(out["away_id"]) != bool(out["away_secret"]):
        return "Away from home needs both the ID and the secret."
    if any(c.isspace() for c in out["away_id"] + out["away_secret"]):
        return "The ID and the secret have no spaces in them."
    return out


class Setup:
    def __init__(self, config, port=PORT):
        self.config, self._port = config, port
        self.code = ""
        self.status = ""
        self._server = None
        self._sent = queue.Queue()
        self._lock = threading.Lock()
        self._tries = {}
        self.busy = False

    @property
    def open_now(self):
        return self._server is not None

    @property
    def url(self):
        address = local_address(self.config["server"])
        return f"http://{address}:{self._server.server_address[1]}/" if address and self._server else ""

    def open(self):
        if self._server:
            return
        self.code = f"{secrets.randbelow(1_000_000):06d}"
        self._tries, self.status = {}, ""
        setup = self

        class Handler(http.server.BaseHTTPRequestHandler):
            timeout = WAIT
            server_version, sys_version = "TapeDeck", ""

            def log_message(self, *_args):
                pass  # a log could hold a secret

            def do_GET(self):
                if not is_local(self.client_address[0]):
                    self.send_error(403)
                elif self.path != "/":
                    self.send_error(404)
                else:
                    self.reply("", True)

            def do_POST(self):
                if not is_local(self.client_address[0]):
                    self.send_error(403)
                    return
                try:
                    size = int(self.headers.get("Content-Length", ""))
                except ValueError:
                    size = -1
                if self.path != "/" or not 0 <= size <= BODY_LIMIT:
                    self.send_error(400)
                    return
                body = self.rfile.read(size).decode("utf-8", "replace")
                self.reply(*setup._take({k: v[0] for k, v in parse_qs(body).items()}, self.client_address[0]))

            def reply(self, note, form):
                data = setup.page(note, form).encode()
                self.send_response(200)
                for name, value in (
                    ("Content-Type", "text/html; charset=utf-8"), ("Content-Length", str(len(data))),
                    ("Cache-Control", "no-store"), ("X-Frame-Options", "DENY"), ("Referrer-Policy", "no-referrer"),
                    ("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'"),
                ):  # fmt: skip
                    self.send_header(name, value)
                self.end_headers()
                self.wfile.write(data)

        class Server(http.server.ThreadingHTTPServer):
            daemon_threads = True
            request_queue_size = 4
            slots = threading.BoundedSemaphore(AT_ONCE)

            def process_request(self, request, client_address):
                # only a few at once, and nobody from outside gets as far as a thread
                if not is_local(client_address[0]) or not self.slots.acquire(blocking=False):
                    self.shutdown_request(request)
                    return
                try:
                    super().process_request(request, client_address)
                except RuntimeError:  # no room for another thread
                    self.slots.release()
                    self.shutdown_request(request)

            def process_request_thread(self, request, client_address):
                limit = threading.Timer(WHOLE, self.cut_off, (request,))
                limit.daemon = True
                limit.start()
                try:
                    super().process_request_thread(request, client_address)
                finally:
                    limit.cancel()
                    self.slots.release()

            @staticmethod
            def cut_off(request):
                try:
                    request.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass

            def handle_error(self, *_args):
                pass

        try:
            self._server = Server(("0.0.0.0", self._port), Handler)
        except OSError as err:
            self.status = f"Could not open the settings page: {err.strerror or err}"
            return
        threading.Thread(target=self._server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()

    def close(self):
        server, self._server = self._server, None
        self.code = ""
        if server:
            server.shutdown()  # waits a twentieth of a second at most
            server.server_close()

    def page(self, note, form):
        return PAGE.format(note=f'<p class="note">{html.escape(note)}</p>' if note else "", form=FORM if form else "")

    def _take(self, form, who):
        """What to say to the browser, and whether to show the form again."""
        with self._lock:
            if not self.code or self.locked or self._tries.get(who, 0) >= TRIES:
                return "Too many wrong codes. Open the settings screen on Tape Deck again.", False
            given = form.get("code", "").strip()
            if not secrets.compare_digest(given.encode(), self.code.encode()):
                self._tries[who] = self._tries.get(who, 0) + 1
                return "That is not the code on the screen.", True
            if self.busy or not self._sent.empty():
                return "Still trying the last one. Wait a moment, then send again.", True
            got = clean(form)
            if isinstance(got, str):
                return got, True
            self._sent.put(got)
            return "Sent. Look at the Tape Deck screen to see if it worked.", False

    def poll(self):
        """Settings that have arrived, or None. For the screen's thread."""
        try:
            return self._sent.get_nowait()
        except queue.Empty:
            return None

    @property
    def locked(self):
        return sum(self._tries.values()) >= ALL_TRIES
