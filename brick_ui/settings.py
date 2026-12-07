"""The display settings every app shares: LOOK, COLOUR (per look), DIMMER and MESH (VFD only), saved between runs.

One file for all apps, so choosing VFD in one app shows VFD in the others:
- On the Brick: /userdata/system/brick-ui/settings.json
- On a PC: ~/.brick-ui/settings.json
- BRICK_UI_SETTINGS (a file path) overrides both, for tests.

    {"look": "vfd", "mesh": "bold", "dimmer": 4, "colour": {"vfd": "bluegreen", "dotmatrix": "blue"},
     "apps": {"tapedeck": {"look": "dotmatrix"}}}

An app may keep its own choice ("This app only"): its entry in "apps" wins over the shared one. The file is
written whole to a temporary file and renamed over the old one, so a crash or a flat battery never leaves half
a file. A look this copy of brick-ui does not know (a newer app chose it) shows as plain here, and the file
keeps the name, so the newer app still finds it.

    s = settings.Settings("tapedeck")
    look = s.look()                     # made from the file
    rows = settings.shown(s)            # (name, value, what) for parts.settings(): the rows this look has
    if settings.press_row(s, rows[cursor][0], "right"):   # LOOK / COLOUR / DIMMER / MESH / This app only changed
        look = s.apply(look)            # same look object if only DIMMER or COLOUR changed

shown() has a MESH row only while the look has a mesh (VFD), so its length changes with the look. rows() and
press(s, index) are the four fixed rows of before (LOOK, COLOUR, DIMMER, This app only, as ROWS), for apps that
count rows by index.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

from . import looks

BRICK = Path("/userdata/system/brick-ui/settings.json")
PC = Path.home() / ".brick-ui" / "settings.json"
KEYS = ("look", "mesh", "dimmer", "colour")
ROWS = ("LOOK", "COLOUR", "DIMMER", "This app only")  # rows(): the four fixed rows; shown() adds MESH for VFD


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

    @property
    def mesh(self) -> str:
        """The VFD mesh by name (looks.vfd.MESHES): the saved one if known, else the agreed one."""
        return looks.vfd.mesh_name(self.get("mesh"))

    def look(self) -> looks.Look:
        return looks.make(self.look_name, self.dimmer, self.colour(), self.mesh)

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
        """Keep this app's own LOOK, MESH, COLOUR and DIMMER (starting from what it shows now), or go back to the
        shared ones."""
        shown = (self.look_name, self.dimmer, {n: self.colour(n) for n in looks.READY}, self.mesh)
        self.reload()
        apps = self.data.get("apps")
        if not isinstance(apps, dict):
            apps = self.data["apps"] = {}
        if on and not self.app_only:
            apps[self.app] = {"look": shown[0], "dimmer": shown[1], "colour": shown[2], "mesh": shown[3]}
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
        """The look the settings ask for: the same object with its DIMMER and COLOUR set if the LOOK (and its MESH)
        is the same (no mesh or dots made again), else a new one."""
        if look.name != self.look_name or (look.MESHES and look.mesh_name != self.mesh):
            return self.look()
        look.set_dimmer(self.dimmer)
        look.set_colour(self.colour())
        return look


# ---------------------------------------------------------------------- the shared settings rows ---
def shown(s: Settings) -> list[tuple[str, str, str]]:
    """(name, value, what) rows for parts.settings(): LOOK, COLOUR, DIMMER, MESH (only for a look with a mesh: VFD),
    This app only. MESH comes after DIMMER so the first three rows stay where they always were. Change one with
    press_row(s, name, button)."""
    cls = looks.LOOKS[s.look_name]
    mesh = [("MESH", looks.vfd.MESH_TITLES[s.mesh], "The mesh over the light. Bold stands out most.")]
    return [
        ("LOOK", cls.title, "How the screen looks. Left, right to change."),
        ("COLOUR", cls.find_preset(s.colour()).title, "The colour of the light for this look."),
        ("DIMMER", "%d of %d" % (s.dimmer, looks.DIMMER_TOP),
         "%d is brightest. Lower saves battery." % looks.DIMMER_TOP),
        *(mesh if cls.MESHES else []),
        ("This app only", "On" if s.app_only else "Off", "On: a look just for this app. Off: shared."),
    ]


def rows(s: Settings) -> list[tuple[str, str, str]]:
    """The four fixed rows (ROWS: LOOK, COLOUR, DIMMER, This app only), as before MESH, for apps that press rows by
    index (press()). New screens use shown(), which has MESH for VFD."""
    return [row for row in shown(s) if row[0] in ROWS]


def _step(seq, current, way: int):
    seq = list(seq)
    i = seq.index(current) if current in seq else 0
    return seq[(i + way) % len(seq)]


def press(s: Settings, row: int, button: str) -> bool:
    """Left, right or A on one of the four fixed rows() (row index into ROWS). True if something changed: then
    look = s.apply(look)."""
    if not 0 <= row < len(ROWS):
        return False
    return press_row(s, ROWS[row], button)


def press_row(s: Settings, name: str, button: str) -> bool:
    """Left, right or A on a shown() row, by its name. True if something changed: then look = s.apply(look)."""
    way = {"left": -1, "right": 1, "a": 1}.get(button)
    if way is None or name not in [n for n, _v, _w in shown(s)]:
        return False
    if name == "LOOK":
        s.set("look", _step(looks.READY, s.look_name, way))
    elif name == "MESH":
        s.set("mesh", _step(looks.LOOKS[s.look_name].MESHES, s.mesh, way))
    elif name == "COLOUR":
        s.set("colour", _step(looks.LOOKS[s.look_name].colours(), s.colour(), way))
    elif name == "DIMMER":
        s.set("dimmer", _step(sorted(looks.DIMMER_STEPS), s.dimmer, way))
    else:  # This app only
        s.set_app_only(not s.app_only)
    return True
