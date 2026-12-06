"""The display settings every app shares: LOOK, COLOUR (per look) and DIMMER, saved between runs.

One file for all apps, so choosing VFD in one app shows VFD in the others:
- On the Brick: /userdata/system/brick-ui/settings.json
- On a PC: ~/.brick-ui/settings.json
- BRICK_UI_SETTINGS (a file path) overrides both, for tests.

    {"look": "vfd", "dimmer": 4, "colour": {"vfd": "bluegreen", "dotmatrix": "blue"},
     "apps": {"tapedeck": {"look": "dotmatrix"}}}

An app may keep its own choice ("This app only"): its entry in "apps" wins over the shared one. The file is
written whole to a temporary file and renamed over the old one, so a crash or a flat battery never leaves half
a file. A look this copy of brick-ui does not know (a newer app chose it) shows as plain here, and the file
keeps the name, so the newer app still finds it.

    s = settings.Settings("tapedeck")
    look = s.look()                     # made from the file
    rows = settings.rows(s)             # (name, value, what) for parts.settings()
    if settings.press(s, cursor, "right"):         # LOOK / COLOUR / DIMMER / This app only changed
        look = s.apply(look)            # same look object if only DIMMER or COLOUR changed
"""

from __future__ import annotations

import json
import os
from pathlib import Path

from . import looks

BRICK = Path("/userdata/system/brick-ui/settings.json")
PC = Path.home() / ".brick-ui" / "settings.json"
KEYS = ("look", "dimmer", "colour")
ROWS = ("LOOK", "COLOUR", "DIMMER", "This app only")


def path() -> Path:
    env = os.environ.get("BRICK_UI_SETTINGS")
    if env:
        return Path(env)
    return BRICK if BRICK.parent.parent.is_dir() else PC


def _read(p: Path) -> dict:
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


class Settings:
    def __init__(self, app: str, file: Path | str | None = None):
        self.app = app
        self.file = Path(file) if file else path()
        self.data = _read(self.file)
        self.unsaved = False

    # ------------------------------------------------------------------ where a value comes from ---
    def _own(self) -> dict | None:
        apps = self.data.get("apps")
        own = apps.get(self.app) if isinstance(apps, dict) else None
        return own if isinstance(own, dict) else None

    @property
    def app_only(self) -> bool:
        return self._own() is not None

    def _where(self) -> dict:
        return self._own() if self.app_only else self.data

    def get(self, key: str):
        return self._where().get(key)

    # ------------------------------------------------------------------ values, always valid ---
    @property
    def look_name(self) -> str:
        """The look to show: the saved one if this copy knows it, else plain."""
        name = self.get("look")
        return name if name in looks.READY else "plain"

    @property
    def dimmer(self) -> int:
        step = self.get("dimmer")
        return step if type(step) is int and step in looks.DIMMER_STEPS else looks.DIMMER_TOP

    def colour(self, look_name: str | None = None) -> str:
        look_name = look_name or self.look_name
        colours = self.get("colour")
        name = colours.get(look_name) if isinstance(colours, dict) else None
        cls = looks.LOOKS[look_name]
        return cls.find_preset(name).name

    def look(self) -> looks.Look:
        return looks.make(self.look_name, self.dimmer, self.colour())

    # ------------------------------------------------------------------ changing ---
    def reload(self) -> None:
        """Read the file again: another app may have changed it since. Not while this app has changes it could not
        save (a read-only card): those are kept in memory instead."""
        if not self.unsaved:
            self.data = _read(self.file)

    def set(self, key: str, value) -> None:
        """Change one value and save. The file is read again first, so another app's changes are kept."""
        look_name = self.look_name
        self.reload()
        where = self._where()
        if key == "colour":
            colours = where.get("colour")
            if not isinstance(colours, dict):
                colours = where["colour"] = {}
            colours[look_name] = value
        else:
            where[key] = value
        self.save()

    def set_app_only(self, on: bool) -> None:
        """Keep this app's own LOOK, COLOUR and DIMMER (starting from what it shows now), or go back to the shared
        ones."""
        shown = (self.look_name, self.dimmer, {n: self.colour(n) for n in looks.READY})
        self.reload()
        apps = self.data.get("apps")
        if not isinstance(apps, dict):
            apps = self.data["apps"] = {}
        if on and not self.app_only:
            apps[self.app] = {"look": shown[0], "dimmer": shown[1], "colour": shown[2]}
        elif not on:
            apps.pop(self.app, None)
        self.save()

    def save(self) -> None:
        """Write the whole file to a temporary one (this app's own), flush it to the card, then rename it over the
        old, so a flat battery never leaves half a file."""
        try:
            self.file.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.file.with_name("%s.%s.%d.tmp" % (self.file.name, self.app, os.getpid()))
            with open(tmp, "w", encoding="utf-8") as f:
                f.write(json.dumps(self.data, indent=1, sort_keys=True) + "\n")
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, self.file)
            self.unsaved = False
        except OSError:
            self.unsaved = True  # a read-only card: the choices hold in memory until the app quits

    def apply(self, look: looks.Look) -> looks.Look:
        """The look the settings ask for: the same object with its DIMMER and COLOUR set if the LOOK is the same
        (no mesh or dots made again), else a new one."""
        if look.name != self.look_name:
            return self.look()
        look.set_dimmer(self.dimmer)
        look.set_colour(self.colour())
        return look


# ---------------------------------------------------------------------- the shared settings rows ---
def rows(s: Settings) -> list[tuple[str, str, str]]:
    """(name, value, what) rows for parts.settings(): LOOK, COLOUR, DIMMER, This app only."""
    cls = looks.LOOKS[s.look_name]
    return [
        ("LOOK", cls.title, "How the screen looks. Left and right to change."),
        ("COLOUR", cls.find_preset(s.colour()).title, "The colour of the light for this look."),
        ("DIMMER", "%d of %d" % (s.dimmer, looks.DIMMER_TOP),
         "%d is brightest. Lower saves battery." % looks.DIMMER_TOP),
        ("This app only", "On" if s.app_only else "Off", "On: this app keeps its own look. Off: shared by all apps."),
    ]


def _step(seq, current, way: int):
    seq = list(seq)
    i = seq.index(current) if current in seq else 0
    return seq[(i + way) % len(seq)]


def press(s: Settings, row: int, button: str) -> bool:
    """Left, right or A on one of the rows() (row index). True if something changed: then look = s.apply(look)."""
    way = {"left": -1, "right": 1, "a": 1}.get(button)
    if way is None or not 0 <= row < len(ROWS):
        return False
    name = ROWS[row]
    if name == "LOOK":
        s.set("look", _step(looks.READY, s.look_name, way))
    elif name == "COLOUR":
        s.set("colour", _step(looks.LOOKS[s.look_name].colours(), s.colour(), way))
    elif name == "DIMMER":
        s.set("dimmer", _step(sorted(looks.DIMMER_STEPS), s.dimmer, way))
    else:
        s.set_app_only(not s.app_only)
    return True
