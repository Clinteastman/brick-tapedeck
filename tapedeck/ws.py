"""Small websocket (RFC 6455) on the standard library. The Brick has no pip."""

import base64
import hashlib
import os
import socket
import ssl
import struct
import threading
from urllib.parse import urlsplit

GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
MAX_MESSAGE = 32 * 1024 * 1024
TEXT, BINARY, CLOSE, PING, PONG = 1, 2, 8, 9, 10


class WSError(Exception):
    """The connection failed or closed."""


class WSTimeout(Exception):
    """Nothing arrived in time. The connection is still usable."""


def accept_key(key):
    return base64.b64encode(hashlib.sha1((key + GUID).encode()).digest()).decode()


class WebSocket:
    """One open connection. One thread may read while others send."""

    def __init__(self, sock, client, initial=b""):
        self._sock = sock
        self._client = client
        self._buf = bytearray(initial)
        self._parts = bytearray()
        self._send_lock = threading.Lock()
        self.closed = False
        self.generation = None

    @classmethod
    def connect(cls, url, timeout=8.0):
        u = urlsplit(url)
        secure = u.scheme == "wss"
        host = u.hostname
        port = u.port or (443 if secure else 80)
        path = (u.path or "/") + (f"?{u.query}" if u.query else "")
        sock = None
        try:
            sock = socket.create_connection((host, port), timeout)
            sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            if secure:
                sock = ssl.create_default_context().wrap_socket(sock, server_hostname=host)
            key = base64.b64encode(os.urandom(16)).decode()
            sock.sendall(
                (
                    f"GET {path} HTTP/1.1\r\nHost: {host}:{port}\r\nUpgrade: websocket\r\n"
                    f"Connection: Upgrade\r\nSec-WebSocket-Key: {key}\r\n"
                    "Sec-WebSocket-Version: 13\r\n\r\n"
                ).encode()
            )
            head = bytearray()
            while b"\r\n\r\n" not in head:
                chunk = sock.recv(4096)
                if not chunk or len(head) > 65536:
                    raise WSError("no websocket reply")
                head += chunk
            raw, rest = bytes(head).split(b"\r\n\r\n", 1)
            lines = raw.decode("latin-1").split("\r\n")
            if " 101" not in lines[0]:
                raise WSError(f"not a websocket: {lines[0]}")
            headers = {k.strip().lower(): v.strip() for k, _, v in (x.partition(":") for x in lines[1:])}
            if headers.get("sec-websocket-accept") != accept_key(key):
                raise WSError("bad websocket handshake")
            return cls(sock, True, rest)
        except (OSError, WSError) as err:
            if sock:
                sock.close()
            raise err if isinstance(err, WSError) else WSError(str(err)) from err

    def settimeout(self, seconds):
        self._sock.settimeout(seconds)

    def send_text(self, text):
        self._send(TEXT, text.encode())

    def ping(self):
        self._send(PING, b"")

    def _send(self, opcode, payload):
        head = bytearray([0x80 | opcode])
        bit = 0x80 if self._client else 0
        n = len(payload)
        if n < 126:
            head.append(bit | n)
        elif n < 65536:
            head.append(bit | 126)
            head += struct.pack("!H", n)
        else:
            head.append(bit | 127)
            head += struct.pack("!Q", n)
        if self._client:
            mask = os.urandom(4)
            head += mask
            payload = _mask(payload, mask)
        try:
            with self._send_lock:
                self._sock.sendall(bytes(head) + payload)
        except OSError as err:
            raise WSError(str(err)) from err

    def recv(self):
        """Return the next text message ("" for a pong). Raises WSTimeout or WSError."""
        while True:
            frame = self._parse()
            if frame is None:
                self._fill()
                continue
            fin, opcode, payload = frame
            if opcode == PING:
                self._send(PONG, payload)
            elif opcode == PONG:
                return ""
            elif opcode == CLOSE:
                self.close()
                raise WSError("closed by the server")
            else:
                self._parts += payload
                if len(self._parts) > MAX_MESSAGE:
                    raise WSError("message too large")
                if fin:
                    out = self._parts.decode("utf-8", "replace")
                    self._parts = bytearray()
                    return out

    def _fill(self):
        try:
            chunk = self._sock.recv(65536)
        except TimeoutError as err:
            raise WSTimeout from err
        except OSError as err:
            raise WSError(str(err)) from err
        if not chunk:
            raise WSError("connection lost")
        self._buf += chunk

    def _parse(self):
        """Take one whole frame off the buffer, or return None and leave it alone."""
        b = self._buf
        if len(b) < 2:
            return None
        n, pos = b[1] & 0x7F, 2
        if n == 126:
            if len(b) < 4:
                return None
            n, pos = struct.unpack("!H", b[2:4])[0], 4
        elif n == 127:
            if len(b) < 10:
                return None
            n, pos = struct.unpack("!Q", b[2:10])[0], 10
        if n > MAX_MESSAGE:
            raise WSError("message too large")
        masked = b[1] & 0x80
        end = pos + (4 if masked else 0) + n
        if len(b) < end:
            return None
        payload = bytes(b[end - n : end])
        if masked:
            payload = _mask(payload, bytes(b[pos : pos + 4]))
        fin, opcode = bool(b[0] & 0x80), b[0] & 0x0F
        del b[:end]
        return fin, opcode, payload

    def close(self):
        if self.closed:
            return
        self.closed = True
        try:
            self._sock.settimeout(1)
            self._send(CLOSE, b"")
        except (WSError, OSError):
            pass
        try:
            self._sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        self._sock.close()


def _mask(data, mask):
    if not data:
        return data
    n = len(data)
    key = (mask * (n // 4 + 1))[:n]
    return (int.from_bytes(data, "big") ^ int.from_bytes(key, "big")).to_bytes(n, "big")
