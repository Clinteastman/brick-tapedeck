"""Read-only check against the real server. Run on the Brick, in the app's folder.

It uses the app's own token file and never prints it. It only reads lists: the
guard below refuses any command that could play, stop or change something.
"""

import sys
import time
from pathlib import Path
from urllib.parse import urlsplit

sys.path.insert(0, str(Path.cwd()))

from tapedeck.client import AUTH_FAILED, READY, Client  # noqa: E402
from tapedeck.config import Config  # noqa: E402
from tapedeck.media import flatten_search, make_items  # noqa: E402

READS = {"players/all", "player_queues/all", "music/recently_played_items", "music/browse", "music/search"}


def allowed(command):
    return command in READS or (command.startswith("music/") and command.endswith(("library_items", "_tracks", "_albums")))


def main():
    config = Config(Path.cwd())
    client = Client(config["server"], config.token())
    client.start()

    def wait(check, seconds):
        end = time.monotonic() + seconds
        while not check() and time.monotonic() < end:
            client.pump()
            time.sleep(0.01)
        return check()

    wait(lambda: client.state in (READY, AUTH_FAILED), 12)
    print("connection:", client.state)
    if client.state != READY:
        client.stop()
        return

    def read(command, **args):
        assert allowed(command), command
        out, began = [], time.monotonic()
        client.read(command, lambda r, e: out.append((r, e)), **args)
        wait(lambda: out, 60)
        result, error = out[0] if out else (None, "no answer")
        took = time.monotonic() - began
        if error:
            print(f"{command}: ERROR {getattr(error, 'code', '')} {error} ({took:.1f} s)")
        return result, took

    players, took = read("players/all")
    for p in players or []:
        m = p.get("current_media") or {}
        host = urlsplit(m.get("image_url") or "").netloc
        print(f"  {p['name']!r} type={p.get('type')} {p.get('playback_state')} available={p.get('available')} "
              f"hidden={p.get('hide_in_ui')} setup={p.get('needs_setup')} vol={p.get('volume_level')} "
              f"group={p.get('active_group')} synced={p.get('synced_to')} "
              f"source={p.get('active_source')} image host={host or '-'}")  # fmt: skip
    print(f"players: {len(players or [])} in {took:.1f} s")
    queues, took = read("player_queues/all")
    print(f"queues: {len(queues or [])} in {took:.1f} s, ids match players:",
          {q["queue_id"] for q in queues or []} <= {p["player_id"] for p in players or []})  # fmt: skip
    for q in queues or []:
        if q.get("state") == "playing":
            print("  playing:", q.get("display_name"), (q.get("current_item") or {}).get("streamdetails", {}).get("provider"))
    first = {}
    for command in ("music/recently_played_items", "music/playlists/library_items", "music/radios/library_items",
                    "music/albums/library_items", "music/artists/library_items", "music/browse"):  # fmt: skip
        raw, took = read(command, limit=50)
        if raw is not None:
            items = make_items(raw)
            first[command] = items
            print(f"{command}: {len(raw)} raw, {len(items)} usable in {took:.1f} s", sorted({i.kind for i in items}))
    for command, inside in (("music/playlists/library_items", "music/playlists/playlist_tracks"),
                            ("music/albums/library_items", "music/albums/album_tracks"),
                            ("music/artists/library_items", "music/artists/artist_albums")):  # fmt: skip
        for item in first.get(command, [])[:1]:
            raw, took = read(inside, item_id=item.item_id, provider_instance_id_or_domain=item.provider, limit=50)
            again, _ = read(inside, item_id=item.item_id, provider_instance_id_or_domain=item.provider, limit=5, offset=5)
            paged = raw is not None and again is not None and [x["uri"] for x in again] == [x["uri"] for x in raw[5:10]]
            print(f"{inside}: {len(raw or [])} in {took:.1f} s, paging works: {paged}")
    found, took = read("music/search", search_query="radio", media_types=["radio", "track"], limit=5)
    print(f"search: {len(flatten_search(found))} in {took:.1f} s")
    client.stop()


if __name__ == "__main__":
    main()
