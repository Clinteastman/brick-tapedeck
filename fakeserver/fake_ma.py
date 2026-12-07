"""A pretend Music Assistant server. It makes no sound and talks to nothing else.

Run it alone with:  python -m fakeserver.fake_ma
The token it accepts is "fake-token".
"""

import json
import math
import socketserver
import struct
import threading
import time
import zlib

from tapedeck.ws import WebSocket, WSError, WSTimeout, accept_key

TOKEN = "fake-token"

def _picture(size=300):
    """A small made-up cover: a sun over hills, so it is obvious when it shows."""

    def chunk(kind, data):
        return struct.pack("!I", len(data)) + kind + data + struct.pack("!I", zlib.crc32(kind + data))

    def dot(x, y):
        hill = 190 + 26 * math.sin(x / 38) + 12 * math.sin(x / 15)
        if y > hill:
            return (28, 60 + y // 6, 88)
        if (x - 150) ** 2 + (y - 135) ** 2 < 74**2:
            return (250, 214, 110) if (y // 9) % 3 or y < 120 else (214, 92, 70)
        return (214 - y // 3, 92 - y // 6, 70 + y // 4)

    rows = b"".join(b"\x00" + b"".join(bytes(dot(x, y)) for x in range(size)) for y in range(size))
    head = struct.pack("!IIBBBBB", size, size, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", head) + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b"")


PNG = _picture()

def _mapping(provider, item_id):
    return [{"item_id": item_id, "provider_domain": provider, "provider_instance": f"{provider}--abc123"}]


def media(kind, n, name, provider="spotify", **extra):
    item_id = f"{kind}{n}"
    return {
        "item_id": item_id,
        "provider": "library",
        "name": name,
        "version": "",
        "uri": f"library://{kind}/{item_id}",
        "media_type": kind,
        "provider_mappings": _mapping(provider, item_id),
        **extra,
    }


ARTIST_NAMES = ["The Paper Lanterns", "Motorway Choir", "Ada Quill", "Low Tide Radio", "Copper Finch"]
ARTISTS = [media("artist", i, n) for i, n in enumerate(ARTIST_NAMES)]
ALBUMS = [
    media("album", i, f"{w} Hours", artists=[ARTISTS[i % 5]], year=1990 + i)
    for i, w in enumerate(["Amber", "Small", "Borrowed", "Quiet", "Electric", "Slow", "Silver", "Late"])
]
TRACKS = [
    media("track", i, f"Song number {i + 1}", artists=[ARTISTS[i % 5]], album=ALBUMS[i % 8], duration=150 + i % 90)
    for i in range(130)
]
PLAYLISTS = [media("playlist", i, n, owner="Sam") for i, n in enumerate(["Sunday kitchen", "Long drive", "Focus"])]
RADIOS = [
    media("radio", i, n, provider=p)
    for i, (n, p) in enumerate(
        [("Harbour FM", "radiobrowser"), ("Night Desk", "bbc_sounds"), ("Valley Jazz", "radiobrowser")]
    )
]
LIBRARY = {"albums": ALBUMS, "artists": ARTISTS, "playlists": PLAYLISTS, "radios": RADIOS, "tracks": TRACKS}
EVERYTHING = {m["uri"]: m for group in LIBRARY.values() for m in group}
FOLDERS = [
    {"item_id": p, "provider": p, "name": n, "uri": f"{p}://folder/{p}", "media_type": "folder", "path": f"{p}://"}
    for n, p in [("BBC Sounds", "bbc_sounds"), ("RadioBrowser", "radiobrowser")]
]


def _player(pid, name, **extra):
    return {
        "player_id": pid,
        "provider": "fake",
        "type": "player",
        "name": name,
        "available": True,
        "enabled": True,
        "hide_in_ui": False,
        "needs_setup": False,
        "playback_state": "idle",
        "elapsed_time": 0,
        "elapsed_time_last_updated": time.time(),
        "powered": True,
        "volume_level": 30,
        "volume_muted": False,
        "group_members": [],
        "synced_to": None,
        "active_group": None,
        "active_source": None,
        "current_media": None,
        **extra,
    }


class CommandError(Exception):
    def __init__(self, code, details):
        super().__init__(details)
        self.code, self.details = code, details


class FakeMA:
    """Set the fields in `faults` to make things go wrong on purpose."""

    def __init__(self, host="127.0.0.1", port=0, speed=1.0):
        self.players = {
            p["player_id"]: p
            for p in (
                _player("den", "Den", volume_level=32),
                _player("kitchen", "Kitchen display"),
                _player("brick", "Tape Deck Brick", volume_level=50),
                _player("shed", "Shed", available=False),
                _player("hidden", "Hidden helper", hide_in_ui=True),
            )
        }
        self.queues = {
            pid: {
                "queue_id": pid,
                "active": False,
                "display_name": p["name"],
                "available": True,
                "items": 0,
                "shuffle_enabled": False,
                "repeat_mode": "off",
                "autoplay_enabled": False,
                "state": "idle",
                "current_index": None,
                "elapsed_time": 0,
                "elapsed_time_last_updated": time.time(),
                "current_item": None,
            }
            for pid, p in self.players.items()
        }
        self.lists = {pid: [] for pid in self.players}
        self.stuck = set()  # lists marked as not available
        self.likes = set()
        self.faults = {"delay": 0.0, "rate_limit": 0, "start_delay": 0.0, "one_stream": True, "partial": 0, "fail": {}, "services_down": set()}
        self.calls = []
        self.speed = speed
        self.token = TOKEN
        self._lock = threading.RLock()
        self._conns = set()
        self._stop = threading.Event()
        outer = self

        class Handler(socketserver.BaseRequestHandler):
            def handle(self):
                outer._serve(self.request)

        class Server(socketserver.ThreadingTCPServer):
            daemon_threads = True
            allow_reuse_address = True

        self._server = Server((host, port), Handler)
        self.port = self._server.server_address[1]
        self.url = f"http://{host}:{self.port}"

    def start(self):
        threading.Thread(target=self._server.serve_forever, args=(0.05,), daemon=True).start()
        threading.Thread(target=self._clock, daemon=True).start()
        return self

    def stop(self):
        self._stop.set()
        self._server.shutdown()
        self._server.server_close()
        self.drop_all()

    def drop_all(self):
        with self._lock:
            conns = list(self._conns)
        for ws in conns:
            ws.close()

    def commands(self, name):
        with self._lock:
            return [a for c, a in self.calls if c == name]

    # connection

    def _serve(self, sock):
        sock.settimeout(5)
        head = b""
        try:
            while b"\r\n\r\n" not in head:
                chunk = sock.recv(4096)
                if not chunk:
                    return
                head += chunk
        except OSError:
            return
        raw, rest = head.split(b"\r\n\r\n", 1)
        lines = raw.decode("latin-1").split("\r\n")
        path = lines[0].split(" ")[1]
        headers = {k.strip().lower(): v.strip() for k, _, v in (x.partition(":") for x in lines[1:])}
        if path.startswith("/ws"):
            accept = accept_key(headers["sec-websocket-key"])
            sock.sendall(
                (
                    "HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                    f"Sec-WebSocket-Accept: {accept}\r\n\r\n"
                ).encode()
            )
            self._websocket(WebSocket(sock, False, rest))
        elif path.startswith("/imageproxy"):
            sock.sendall(
                f"HTTP/1.1 200 OK\r\nContent-Type: image/png\r\nContent-Length: {len(PNG)}\r\n\r\n".encode() + PNG
            )
        else:
            sock.sendall(b"HTTP/1.1 404 Not Found\r\nContent-Length: 0\r\n\r\n")

    def _websocket(self, ws):
        signed_in = False
        try:
            ws.send_text(json.dumps({"server_id": "fake", "server_version": "2.11.0b14", "schema_version": 128}))
            ws.settimeout(0.5)
            while not self._stop.is_set():
                try:
                    text = ws.recv()
                except WSTimeout:
                    continue
                if not text:
                    continue
                msg = json.loads(text)
                mid, command, args = msg.get("message_id"), msg.get("command"), msg.get("args") or {}
                if command == "auth":
                    signed_in = args.get("token") == self.token
                    if signed_in:
                        ws.send_text(json.dumps({"message_id": mid, "result": {"authenticated": True}}))
                        with self._lock:
                            self._conns.add(ws)
                    else:
                        self._error(ws, mid, 23, "Token is invalid or has expired")
                elif not signed_in:
                    self._error(ws, mid, 20, "Authentication is required.")
                else:
                    threading.Thread(target=self._answer, args=(ws, mid, command, args), daemon=True).start()
        except (WSError, OSError):
            pass
        finally:
            with self._lock:
                self._conns.discard(ws)
            ws.close()

    @staticmethod
    def _error(ws, mid, code, details):
        ws.send_text(json.dumps({"message_id": mid, "error_code": code, "details": details}))

    def _answer(self, ws, mid, command, args):
        if self.faults["delay"]:
            time.sleep(self.faults["delay"])
        try:
            try:
                with self._lock:
                    self.calls.append((command, args))
                    result = self._command(command, args)
            except CommandError as err:
                self._error(ws, mid, err.code, err.details)
                return
            size = self.faults["partial"]
            if size and isinstance(result, list):
                while len(result) > size:
                    part, result = result[:size], result[size:]
                    ws.send_text(json.dumps({"message_id": mid, "result": part, "partial": True}))
            ws.send_text(json.dumps({"message_id": mid, "result": result, "partial": False}))
        except (WSError, OSError):
            pass

    def _event(self, event, object_id, data):
        body = json.dumps({"event": event, "object_id": object_id, "data": data})
        with self._lock:
            conns = list(self._conns)
        for ws in conns:
            try:
                ws.send_text(body)
            except (WSError, OSError):
                pass

    # behaviour

    def _command(self, command, args):
        if command in self.faults["fail"]:
            raise CommandError(*self.faults["fail"][command])
        if command.startswith("music/") and self.faults["rate_limit"] > 0:
            self.faults["rate_limit"] -= 1
            raise CommandError(25, "Try again later")
        if command == "providers":
            return [
                {
                    "type": "music", "domain": d, "instance_id": f"{d}--abc123", "supported_features": f,
                    "available": d not in self.faults["services_down"],
                }  # fmt: skip
                for d, f in (("spotify", ["search"]), ("radiobrowser", ["search"]), ("builtin", []))
            ]
        if command == "players/all":
            return [dict(p) for p in self.players.values()]
        if command == "player_queues/all":
            return [dict(q) for q in self.queues.values()]
        if command.startswith("music/"):
            return self._music(command, args)
        if command.startswith("players/cmd/"):
            return self._player_cmd(command.rsplit("/", 1)[1], args)
        if command == "player_queues/items":
            qid, at = args["queue_id"], args.get("offset", 0)
            marks = [
                {"queue_item_id": t["item_id"], "name": t["name"], "media_item": t, "available": qid not in self.stuck}
                for t in self.lists[qid]
            ]
            return marks[at : at + args.get("limit", 500)]
        if command == "player_queues/clear":
            qid = args["queue_id"]
            self.lists[qid] = []
            self.stuck.discard(qid)
            self.queues[qid].update(current_item=None, current_index=None, items=0, shuffle_enabled=False)
            return self._event("queue_updated", qid, dict(self.queues[qid]))
        if command == "player_queues/play_index":
            qid, at = args["queue_id"], args["index"]
            if isinstance(at, str):
                at = next((n for n, t in enumerate(self.lists[qid]) if t["item_id"] == at), len(self.lists[qid]))
            if at >= len(self.lists[qid]):
                raise CommandError(8, "No such item")
            self._load(qid, at)
            return self._set(qid, "playing", elapsed=args.get("seek_position", 0))
        if command in ("player_queues/move_item", "player_queues/delete_item"):
            qid, songs = args["queue_id"], list(self.lists[args["queue_id"]])
            want = args.get("queue_item_id") or args["item_id_or_index"]
            at = next(n for n, t in enumerate(songs) if t["item_id"] == want)
            now = self.queues[qid]["current_index"] or 0
            if at <= now:
                raise CommandError(0, f"{at} is already played/buffered")
            song = songs.pop(at)
            if command.endswith("move_item"):
                to = now + 1 if args["pos_shift"] == 0 else at + args["pos_shift"]
                if to <= now or to > len(songs):
                    return None
                songs.insert(to, song)
            self.lists[qid] = songs
            self.queues[qid]["items"] = len(songs)
            self._event("queue_items_updated", qid, None)
            return self._event("queue_updated", qid, dict(self.queues[qid]))
        if command == "player_queues/play_media" and args.get("option") in ("next", "add") and isinstance(args["media"], str):
            # one thing, put after this song or at the end
            qid, at = args["queue_id"], self.queues[args["queue_id"]]["current_index"]
            thing = EVERYTHING[args["media"]]
            new = [t for t in TRACKS if t["album"]["item_id"] == thing["item_id"]] if thing["media_type"] == "album" else [thing]
            songs = list(self.lists[qid])
            where = len(songs) if args["option"] == "add" or at is None else at + 1
            self.lists[qid] = songs[:where] + new + songs[where:]
            self.queues[qid]["items"] = len(self.lists[qid])
            self._event("queue_items_updated", qid, None)
            return self._event("queue_updated", qid, dict(self.queues[qid]))
        if command == "player_queues/play_media" and args.get("option") == "play" and self.lists[args["queue_id"]]:
            qid, at = args["queue_id"], self.queues[args["queue_id"]]["current_index"] or 0
            songs = self.lists[qid]
            self.lists[qid] = songs[: at + 1] + [EVERYTHING[args["media"]]] + songs[at + 1 :]
            return self._load(qid, at + 1)
        if command == "player_queues/play_media" and args.get("option") == "replace_next":
            qid, at = args["queue_id"], self.queues[args["queue_id"]]["current_index"] or 0
            self.lists[qid] = self.lists[qid][: at + 1] + [EVERYTHING[m] for m in args["media"]]
            self.queues[qid]["items"] = len(self.lists[qid])
            self._event("queue_items_updated", qid, None)
            return self._event("queue_updated", qid, dict(self.queues[qid]))
        if command == "player_queues/play_media" and args.get("option") == "add":
            qid = args["queue_id"]
            for m in args["media"]:
                if isinstance(m, dict) and self.faults.get("addresses_only"):
                    raise CommandError(3, "Only addresses")
            self.lists[qid] = self.lists[qid] + [EVERYTHING[m["uri"] if isinstance(m, dict) else m] for m in args["media"]]
            self.queues[qid]["items"] = len(self.lists[qid])
            return self._event("queue_updated", qid, dict(self.queues[qid]))
        if command == "player_queues/play_media":
            return self._play_media(args)
        if command in ("player_queues/shuffle", "player_queues/repeat", "player_queues/autoplay"):
            q = self.queues[args["queue_id"]]
            q.update({k: v for k, v in args.items() if k != "queue_id"})
            return self._event("queue_updated", q["queue_id"], dict(q))
        if command == "player_queues/transfer":
            return self._transfer(args)
        raise CommandError(12, f"Invalid command: {command}")

    def _music(self, command, args):
        limit, offset = args.get("limit", 500), args.get("offset", 0)

        def cut(items):
            return items[offset : offset + limit]

        part = command.split("/")[1:]
        if part[-1] == "library_items":
            field, down = args.get("sort_field"), args.get("sort_direction") == "desc"
            if field == "year":
                return cut(sorted(LIBRARY[part[0]], key=lambda m: m["year"], reverse=down))
            return cut(list(reversed(LIBRARY[part[0]])) if field else LIBRARY[part[0]])
        if part[-1] == "album_tracks":
            return cut([t for t in TRACKS if t["album"]["item_id"] == args["item_id"]])
        if part[-1] == "playlist_tracks":
            return cut(TRACKS)
        if part[-1] == "artist_tracks":
            return cut([t for t in TRACKS if t["artists"][0]["item_id"] == args["item_id"]][:3])
        if part[-1] == "artist_albums":
            mine = [a for a in ALBUMS if a["artists"][0]["item_id"] == args["item_id"]]
            if args["provider_instance_id_or_domain"] == "library":
                return cut(mine)
            more = [{**m, "item_id": f"x{m['item_id']}", "name": f"More {m['name']}", "provider": "spotify--abc123", "uri": f"spotify://album/x{m['item_id']}"} for m in mine]  # fmt: skip
            return cut(mine + more)
        if part[-1] == "top_tracks":
            return cut([t for t in TRACKS if t["artists"][0]["item_id"] == args["item_id"]][:6])
        if part[-1] == "recently_played_items":
            return cut([ALBUMS[1], RADIOS[0], PLAYLISTS[0], TRACKS[4]])
        if part[-1] == "browse":
            if not args.get("path"):
                return FOLDERS
            up = {**FOLDERS[0], "name": "..", "path": "root"}
            return [up] + [r for r in RADIOS if r["provider_mappings"][0]["provider_domain"] in args["path"]]
        if part[-1] in ("item_by_uri", "add_item", "remove_item"):
            uri = args.get("uri") or args.get("item") or f"library://track/{args.get('library_item_id')}"
            thing = EVERYTHING[f"library://track/{uri.rsplit('/', 1)[1]}"]
            if part[-1] == "add_item":
                self.likes.add(thing["item_id"])
            elif part[-1] == "remove_item":
                self.likes.discard(thing["item_id"])
                return None
            liked = thing["item_id"] in self.likes
            maps = [{**m, "in_library": liked} for m in thing["provider_mappings"]]
            return {**thing, "provider": "library" if liked else "spotify--abc123", "provider_mappings": maps}
        if part[-1] == "search":
            q = args["search_query"].lower()
            found = {k: [m for m in v if q in m["name"].lower()][:limit] for k, v in LIBRARY.items()}
            found["radio"] = found.pop("radios")
            found = {k: v if k.rstrip("s") in args["media_types"] else [] for k, v in found.items()}
            if args.get("providers", ["library"]) == ["library"]:
                return found
            if args["providers"] != ["spotify--abc123"] or "track" not in args["media_types"]:
                return {}
            if args["media_types"] == ["track"]:
                return {"tracks": [t for t in TRACKS if t["artists"][0]["name"].lower() == q][:6]}
            more = {**media("track", 900, f"{q} everywhere"), "provider": "spotify--abc123", "uri": "spotify://track/x900"}
            return {**found, "tracks": found["tracks"] + [more]}
        raise CommandError(12, f"Invalid command: {command}")

    def _player_cmd(self, name, args):
        pid = args["player_id"]
        p, q = self.players[pid], self.queues[pid]
        if not p["available"]:
            raise CommandError(10, f"{p['name']} is not available")
        if name in ("play", "play_pause", "next", "previous", "seek") and self.lists[pid]:
            if p["playback_state"] != "playing" and self._provider(self._current(pid)) in self.faults["services_down"]:
                self.stuck.add(pid)
        if name in ("play", "play_pause", "next", "previous", "seek") and pid in self.stuck:
            raise CommandError(2, "The requested media can not be found")
        if name == "volume_set":
            p["volume_level"] = args["volume_level"]
        elif name in ("volume_up", "volume_down"):
            p["volume_level"] = (p["volume_level"] or 0) + (5 if name == "volume_up" else -5)
        elif name == "volume_mute":
            p["volume_muted"] = args["muted"]
        elif name == "stop":
            self._set(pid, "idle")
        elif name == "play":
            if q["current_item"]:
                self._set(pid, "playing")
        elif name == "play_pause":
            if p["playback_state"] == "playing":
                self._set(pid, "paused")
            elif q["current_item"]:
                self._set(pid, "playing")
        elif name in ("next", "previous"):
            step = 1 if name == "next" else -1
            index = (q["current_index"] or 0) + step
            if not 0 <= index < len(self.lists[pid]):
                raise CommandError(8, "No more tracks in the queue")
            self._load(pid, index)
        elif name == "seek":
            self._set(pid, p["playback_state"], elapsed=args["position"])
        else:
            raise CommandError(12, f"Invalid command: players/cmd/{name}")
        self._event("player_updated", pid, dict(p))

    def _play_media(self, args):
        pid, uri = args["queue_id"], args["media"]
        thing = EVERYTHING.get(uri)
        if not thing:
            raise CommandError(2, f"{uri} not found")
        self.stuck.discard(pid)
        kind = thing["media_type"]
        if kind == "album":
            tracks = [t for t in TRACKS if t["album"]["item_id"] == thing["item_id"]]
        elif kind == "playlist":
            tracks = list(TRACKS)
        elif kind == "artist":
            tracks = [t for t in TRACKS if t["artists"][0]["item_id"] == thing["item_id"]]
        else:
            tracks = [thing]
        start = args.get("start_item")
        index = next((i for i, t in enumerate(tracks) if t["uri"] == start), 0)
        if self.faults["one_stream"] and self._provider(tracks[index]) == "spotify":
            for other, q in self.queues.items():
                if other != pid and q["state"] == "playing" and self._provider(self._current(other)) == "spotify":
                    raise CommandError(7, "Spotify stream already in use by another player")
        self.lists[pid] = tracks
        self._load(pid, index)

    def _transfer(self, args):
        src, dst = args["source_queue_id"], args["target_queue_id"]
        index, at = self.queues[src]["current_index"] or 0, self.queues[src]["elapsed_time"]
        self.lists[dst], self.lists[src] = self.lists[src], []
        self.queues[src].update(current_item=None, items=0, active=False, current_index=None)
        self.players[src].update(current_media=None, active_source=None)
        self._set(src, "idle", elapsed=0)
        self._load(dst, index)
        self._set(dst, "playing", elapsed=at)

    @staticmethod
    def _provider(track):
        return track["provider_mappings"][0]["provider_domain"] if track else None

    def _current(self, pid):
        index = self.queues[pid]["current_index"]
        return self.lists[pid][index] if index is not None and self.lists[pid] else None

    def _load(self, pid, index):
        track = self.lists[pid][index]
        p, q = self.players[pid], self.queues[pid]
        uid = f"{pid}-{track['item_id']}-{time.time_ns()}"
        radio = track["media_type"] == "radio"
        artist = ", ".join(a["name"] for a in track.get("artists", []))
        q.update(
            active=True,
            items=len(self.lists[pid]),
            current_index=index,
            current_item={
                "queue_id": pid,
                "queue_item_id": uid,
                "name": f"{artist} - {track['name']}" if artist else track["name"],
                "duration": None if radio else track["duration"],
                "media_item": track,
                "streamdetails": {"provider": f"{self._provider(track)}--abc123"},
            },
            next_item=self._item(pid, index + 1),
        )
        p.update(
            active_source=pid,
            current_media={
                "uri": track["uri"],
                "media_type": track["media_type"],
                "title": track["name"],
                "artist": artist,
                "album": (track.get("album") or {}).get("name"),
                "duration": None if radio else track["duration"],
                "image_url": f"{self.url}/imageproxy/{track['item_id']}",
                "queue_item_id": uid,
            },
        )
        wait = self.faults["start_delay"]
        if wait:
            self._set(pid, "idle", elapsed=0)
            threading.Timer(wait, self._late_start, (pid, uid)).start()
        else:
            self._set(pid, "playing", elapsed=0)

    def _item(self, pid, index):
        """The queue item at index, as Music Assistant's next_item has it, or None past the end."""
        if index >= len(self.lists[pid]):
            return None
        track = self.lists[pid][index]
        return {"queue_id": pid, "queue_item_id": f"{pid}-{track['item_id']}-next", "name": track["name"], "media_item": track}

    def _late_start(self, pid, uid):
        with self._lock:
            item = self.queues[pid]["current_item"]
            if item and item["queue_item_id"] == uid:
                self._set(pid, "playing", elapsed=0)

    def _set(self, pid, state, elapsed=None):
        p, q = self.players[pid], self.queues[pid]
        p["playback_state"] = q["state"] = state
        if elapsed is not None:
            q["elapsed_time"] = p["elapsed_time"] = elapsed
        q["elapsed_time_last_updated"] = p["elapsed_time_last_updated"] = time.time()
        self._event("player_updated", pid, dict(p))
        self._event("queue_updated", pid, dict(q))

    def _clock(self):
        tick = 1.0 / self.speed
        while not self._stop.wait(tick):
            with self._lock:
                for pid, q in self.queues.items():
                    if q["state"] != "playing":
                        continue
                    q["elapsed_time"] += 1
                    q["elapsed_time_last_updated"] = time.time()
                    length = (q["current_item"] or {}).get("duration")
                    if length and q["elapsed_time"] >= length:
                        if q["current_index"] + 1 < len(self.lists[pid]):
                            self._load(pid, q["current_index"] + 1)
                        else:
                            self._set(pid, "idle", elapsed=0)
                    else:
                        self._event("queue_time_updated", pid, q["elapsed_time"])


def main():
    server = FakeMA(port=8095).start()
    server.faults["start_delay"] = 2.5
    print(f"Pretend Music Assistant at {server.url}, token {TOKEN}. Ctrl+C stops it.")
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        server.stop()


if __name__ == "__main__":
    main()
