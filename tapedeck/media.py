"""Plain items for the screens, made from Music Assistant's data."""

from dataclasses import dataclass

NAMES = {
    "spotify": "Spotify",
    "bbc_sounds": "BBC Sounds",
    "radiobrowser": "RadioBrowser",
    "tunein": "TuneIn",
    "ytmusic": "YouTube Music",
    "filesystem_smb": "Music folder",
    "filesystem_local": "Music folder",
    "builtin": "Music Assistant",
    "library": "Library",
}
KINDS = {"track": "Track", "album": "Album", "artist": "Artist", "playlist": "Playlist", "radio": "Radio"}


def domain(provider):
    return (provider or "").split("--")[0].split("://")[0].lower()


def source_name(provider):
    d = domain(provider)
    return NAMES.get(d) or d.replace("_", " ").title()


@dataclass(frozen=True)
class Item:
    name: str
    sub: str = ""
    kind: str = "track"
    uri: str = ""
    item_id: str = ""
    provider: str = ""
    path: str = ""
    spotify: bool = False
    sources: tuple = ()  # for a saved artist: where else to look, as (provider, id)
    year: int = 0


def _names(artists):
    return ", ".join(a.get("name", "") for a in artists or [] if isinstance(a, dict) and a.get("name"))


def media_artists(d):
    return _names(d.get("artists"))


def only_spotify(d):
    if domain(d.get("uri")) == "spotify" or domain(d.get("provider")) == "spotify":
        return True
    maps = [domain(m.get("provider_domain") or m.get("provider_instance")) for m in d.get("provider_mappings") or []]
    return bool(maps) and all(m == "spotify" for m in maps)


def _sources(d):
    if d.get("provider") != "library":
        return ()
    maps = [m for m in d.get("provider_mappings") or [] if m.get("available", True)]
    return tuple((m["provider_instance"], str(m["item_id"])) for m in maps if m.get("provider_instance") and m.get("item_id"))


def make_item(d, with_kind=False):
    """Return an Item, or None for something this app cannot use."""
    if not isinstance(d, dict):
        return None
    kind = d.get("media_type") or "unknown"
    name = d.get("name") or ""
    if kind == "folder" and (name in ("", "..") or not d.get("path")):
        return None
    if not d.get("uri") and not d.get("path"):
        return None
    bits = []
    if with_kind and kind in KINDS:
        bits.append(KINDS[kind])
    artists = _names(d.get("artists"))
    if artists:
        bits.append(artists)
    elif kind == "playlist" and d.get("owner"):
        bits.append(d["owner"])
    if kind in ("album",) and d.get("year"):
        bits.append(str(d["year"]))
    if kind in ("radio", "folder"):
        maps = d.get("provider_mappings") or []
        src = (maps[0].get("provider_domain") if maps else None) or d.get("provider")
        source = source_name(src)
        if source and source != "Library":
            bits.append(source)
    return Item(
        name=(name or "Untitled") + (f" ({d['version']})" if d.get("version") else ""),
        sub=", ".join(bits),
        kind=kind,
        uri=d.get("uri") or "",
        item_id=str(d.get("item_id") or ""),
        provider=d.get("provider") or "",
        path=d.get("path") or "",
        spotify=only_spotify(d),
        sources=_sources(d) if kind == "artist" else (),
        year=d["year"] if kind == "album" and isinstance(d.get("year"), int) else 0,
    )


def make_items(raw, with_kind=False):
    return [i for i in (make_item(d, with_kind) for d in raw or []) if i]


def flatten_search(result):
    out = []
    for key in ("tracks", "albums", "artists", "playlists", "radio"):
        out += make_items((result or {}).get(key), with_kind=True)
    return out
