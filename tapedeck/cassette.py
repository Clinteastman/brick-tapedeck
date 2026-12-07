"""The moving cassette. The original tape's pictures come from SideB (Apache-2.0), see NOTICE.

The other shells, their tape packs and the deck are photo-real pictures baked by tools/make_shells.py (see
NOTICE). Every shell has the original's reels. A see-through shell shows the whole of its inside, bent by its
plastic (seethrough.py). The worn paper labels in art/labels are our own, made by tools/make_labels.py.
"""

import json
import math
import threading
import time
import zlib
from pathlib import Path

import pygame

from . import heap
from .eject import AT as DECK_AT
from .pixels import ready, smoothscale
from .seethrough import REST, TRAVEL, Inside, Kept, Still, cut_out, make_glass, soft_deck

ART = Path(__file__).resolve().parent.parent / "art"
NATIVE = (992, 584)
PLATE_AT = (52, 40)
REELS = ((292, 264), (700, 264))
HOLE = 60
WINDOW = (380, 203, 236, 124)
ROLL_MIN, ROLL_MAX = 84, 214
FACE = (888, 384)
STRIP = (34, 28, 820, 80)
LABELS = 3
AGES = (3, 15, 30)  # years old when a label turns light, worn, then tatty
FRAMES = 90
HEART = (".##.##.", "#+#####", "#######", "#######", ".#####.", "..###..", "...#...")
STICKER_AT, DOT = (792, 306), 9
RED, CREAM, INK = (196, 64, 52), (240, 232, 214), (38, 34, 32)
ORIGINAL = "original"  # the app's first tape, SideB's drawn shell
PHOTO_HOLE = 64  # half the square round a photo shell's hub hole (the hole is 62 across the middle)
PEN = (34, 44, 110)  # the ink the song is written on a strip in
MAKE_MS, MAKE_REST = 12, 0.003  # a background make bends in goes of 12 ms, with 3 ms between for the frames
IDLE_REST = 0.03  # making the looks of shells not wanted yet, while the tape sits: gentler still
TRAVEL_MS = 4  # ms a frame of bending the travel look's packs, once the look at rest is bent
BEND_MS, FIRST_MS = 8, 8  # ms a frame of bending: a pack step is about 250 ms of it on the Brick, so at 3 the packs fell behind


def kinds(art):
    """The shells there are, as {name: caption}: the original first, then the baked ones in their order."""
    try:
        info = json.loads((art / "shells" / "shells.json").read_bytes())
    except (OSError, ValueError):
        info = {"shells": []}
    return {ORIGINAL: "Original", **{s["name"]: s["caption"] for s in info["shells"]}}


def stage_for(year, this_year):
    """How worn a label is, 0 for new to 3 for tatty. Lightly worn if we don't know the year."""
    if not year:
        return 1
    return sum(this_year - year >= age for age in AGES)


def look_for(text, stage):
    """Which worn label a tape has, and which way round. The same tape always looks the same."""
    n = zlib.crc32(text.encode())
    return stage, n % LABELS, bool(n >> 8 & 1)


def roll_sizes(progress):
    """Radius of the left and right tape rolls. Tape area is shared between them."""
    p = min(1.0, max(0.0, progress))
    lo, hi = ROLL_MIN**2, ROLL_MAX**2
    return math.sqrt(hi - p * (hi - lo)), math.sqrt(lo + p * (hi - lo))


class Closing(Exception):
    """The cassette is closing: what was being made is not wanted."""


class Cassette:
    def __init__(self, art, scale, kept=None):
        """kept: the folder the see-through shells' bent looks are kept in, or None."""
        self.k = scale
        try:
            self._info = json.loads((art / "shells" / "shells.json").read_bytes())
        except (OSError, ValueError):
            self._info = {"shells": [], "windows": {}}
        self._specs = {s["name"]: s for s in self._info["shells"]}
        self._fronts = {}  # shell name: its front, kept for a shell or two
        self._pens = {}
        self._strip_art = None
        self._behind = None  # (deck picture, where the tape's top left is on it): what the holes show
        self._stills = {}  # shell name: a see-through shell's (rest, travel) looks as pictures, from the card or made
        self._benders = {}  # shell name: the tape on the deck's (rest, travel) looks with their glass, bending on
        self._making = {}  # shell name: the thread making its looks
        self._unbent = {}  # shell name: a see-through shell's looks, unbent, used until its bent ones are made
        self._pictures = {}  # shell name: its (back, veil)
        self._kept = Kept(kept)
        self._soft = None  # the soft deck a moving see-through tape is bent over
        self._premaking = None  # the thread making the looks of shells not wanted yet
        self.idle = False  # the tape sits on the deck, nothing moving: shells not wanted yet may be made
        self.moving = False  # a tape is moving or fading: the next tape's loading waits, so as not to cost it frames
        self._packs = {}  # tape name: its pack picture
        self._ahead, self._ahead_key = None, None  # the thread loading the next tape's pictures, and for what
        self._urgent = False  # that load need not wait while a tape moves: the song changed with nothing loaded
        self._closing = False  # it is closing: the background work stops
        self.inside = self.travel = None
        self.size = (self._s(NATIVE[0]), self._s(NATIVE[1]))
        load = lambda n: ready(pygame.image.load(str(art / "sideb" / f"{n}.png")))  # noqa: E731
        self._sideb_roll = self._roll_art = load("taperoll")
        turning = lambda n, size: smoothscale(ready(pygame.image.load(str(art / "deck" / f"{n}.png"))), (self._s(size),) * 2)  # noqa: E731
        self._parts = {"spool": turning("spool", 120), "sprocket": turning("sprocket", 72), "light": turning("light", 120)}
        self._turned = {}
        self._rolls = {}
        self._labels = {}
        self._heart = None
        self._folder = art
        self.face = (self._s(FACE[0]), self._s(FACE[1]))
        full = pygame.Surface(NATIVE, pygame.SRCALPHA)
        full.blit(load("tapeA"), PLATE_AT)
        full.blit(load("tapeBase"), (0, 0))
        self._original = smoothscale(full, self.size)
        self.angle = [0.0, 0.0]
        self.shell = self.sticker = None
        self.use(ORIGINAL)

    def use(self, shell, sticker="art"):
        """Put the tape in this shell, with the artwork label ("art") or the shell's own real label ("real").
        Returns whether anything changed; then the label must be set again."""
        if shell not in self._specs:
            shell = ORIGINAL
        if (shell, sticker) == (self.shell, self.sticker):
            return False
        self.shell, self.sticker = shell, sticker
        spec = self._spec = self._specs.get(shell)
        if spec is None:
            self._shell, self._liner = self._original, None
            self._roll_art = self._sideb_roll
            hole, window = HOLE, WINDOW
        else:
            self._shell = self._front_of(spec)
            self._roll_art = self._pack_art(spec)
            hole, window = PHOTO_HOLE, None if spec.get("glass") else self._info["windows"].get(spec["window"])
        self.windows = [self._rect(cx - hole, cy - hole, hole * 2, hole * 2) for cx, cy in REELS]
        self._liner = None
        if window:
            self.windows.append(self._rect(*window))
            self._liner = self._liner_for(spec) if spec else None
        self.inside, self.travel = self._looks_for(spec) if spec and spec.get("glass") else (None, None)
        self.front = self._shell
        self._spun, self._rolls = {}, {}  # not the labels' wear: the same on any shell, and maybe loaded ahead
        self._shown = [None, None, None]
        return True

    def behind(self, deck, at):
        """What shows through the holes: the deck picture, with the tape's top left at `at` on it (None: dark)."""
        if self._behind is None or deck is not self._behind[0] or tuple(at) != self._behind[1]:
            self._behind = (deck, tuple(at)) if deck is not None else None
            self._spun = {}
            self._shown = [None, None, None]

    def ahead(self, shell, sticker, look_key, year, urgent=False):
        """A tape in this shell, with this label, is coming next: load what it needs (the shell, its pack, its
        label's wear, its looks) in the background now, so that putting it on is quick. On a Brick that is most of
        the ~0.5 s the deck stood empty between the old tape and the new. One at a time. It waits while a tape moves
        (it cost the slide its frames), unless urgent: the song has changed and nothing was loaded ahead for it, so
        the deck would stand empty for it. look_key None: the label is not known yet (the shell only)."""
        key = (shell, sticker, look_key, year)
        if key == self._ahead_key and urgent:
            self._urgent = True  # still loading what was guessed ahead: it need not wait any more
        if key == self._ahead_key or (self._ahead is not None and self._ahead.is_alive()):
            return
        self._ahead_key, self._urgent = key, urgent
        spec = self._specs.get(shell)
        look = None if look_key is None else look_for(look_key, stage_for(year, time.localtime().tm_year))

        def wait():
            while self.moving and not self._urgent and not self._closing:
                time.sleep(0.02)
            if self._closing:
                raise Closing

        def load():
            try:
                if spec:
                    wait()
                    self._front_of(spec)
                    wait()
                    self._pack_art(spec)
                if look is not None and not (spec and spec["label"] == "strip" and sticker == "real"):
                    wait()
                    self._layers(look)
                if spec and spec.get("glass"):
                    wait()
                    self._stills_of(spec)
            except Exception:  # loaded again when it goes on, where an error shows
                pass

        self._ahead = threading.Thread(target=load, name=f"ahead {shell}", daemon=True)
        if spec and spec.get("glass") and spec["name"] not in self._stills and spec["name"] not in self._making:
            self._making[spec["name"]] = self._ahead
        self._ahead.start()

    def _pack_art(self, spec):
        if spec["tape"] not in self._packs:
            self._packs[spec["tape"]] = ready(pygame.image.load(str(self._folder / "shells" / f"pack-{spec['tape']}.png")))
        return self._packs[spec["tape"]]

    def _front_of(self, spec):
        """A baked shell's front: its colour, with its alpha laid in from the mask."""
        if spec["name"] not in self._fronts:
            if len(self._fronts) > 3:  # this tape's and the next's, and the one before
                self._fronts.clear()
            folder = self._folder / "shells"
            front = ready(pygame.image.load(str(folder / f"{spec['file']}.jpg")))
            front.blit(ready(pygame.image.load(str(folder / f"{spec['file']}-mask.png"))), (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
            self._fronts[spec["name"]] = smoothscale(front, self.size) if self.k != 1 else front
        return self._fronts[spec["name"]]

    def _looks_for(self, spec):
        """A see-through shell's (rest, travel) looks: bent, as they bend on (once it has been home a moment), or as
        pictures (kept on the card, or made ahead); else unbent for now, and the bent ones put in by ripen()."""
        name = spec["name"]
        self._collect()
        made = self._benders.get(name) or self._stills.get(name)
        if made:
            return made
        if name not in self._unbent and self._is_kept(spec):  # not loaded ahead, but on the card: bent at once, and
            try:  # quicker than making them unbent (on a Brick about 90 ms against 155)
                return self._stills_of(spec)[0]
            except Exception:  # unbent for now, and made again in the background, where an error shows
                pass
        if name not in self._unbent:
            if len(self._unbent) > 1:
                self._unbent.clear()
            pictures = self._pictures_of(spec)
            self._unbent[name] = (self._inside(spec, pictures), self._inside(spec, pictures, self._soft_deck()))
        return self._unbent[name]

    def _inside(self, spec, pictures, backdrop=None, glass=None):
        return Inside(self._folder / "shells", spec, [(self._s(x), self._s(y)) for x, y in REELS], False, backdrop, glass, pictures)

    def _pictures_of(self, spec):
        """A see-through shell's back and veil, loaded once for both its looks."""
        name = spec["name"]
        if name not in self._pictures:
            if len(self._pictures) > 1:
                self._pictures.clear()
            load = lambda n: pygame.image.load(str(self._folder / "shells" / "glass" / n))  # noqa: E731
            self._pictures[name] = (ready(load(spec["back"]), alpha=False), ready(load(spec["veil"])))
        return self._pictures[name]

    def _soft_deck(self):
        if self._soft is None:
            try:
                deck = pygame.image.load(str(self._folder / "deck" / "deck.jpg"))
            except (OSError, pygame.error):
                deck = None
            self._soft = ready(soft_deck(deck, DECK_AT, self.size), alpha=False)
        return self._soft

    def _roll_for(self, spec):
        pack = self._pack_art(spec)
        return lambda size: smoothscale(pack, (size, size))

    def _stills_of(self, spec, rest=MAKE_REST, hold=True):
        """A see-through shell's (rest, travel) looks as pictures, with the packs as a tape starts: kept on the card,
        or else bent here (in short goes, so the frames go on) and kept. Returns (the pictures, and the looks bent
        here or None). hold False: only made and kept on the card (a shell not wanted yet)."""
        name, sizes, art = spec["name"], self._sizes(0.0), self._folder / "shells"
        if name in self._stills:
            return self._stills[name], None
        pictures = [self._kept.load(art, spec, kind, sizes, self.size) for kind in (REST, TRAVEL)]
        looks = None

        def pause():  # a shell not wanted yet waits while a tape moves or fades, before each step, loading too (on a
            while not hold and not self.idle and not self._closing:  # new card a load as it moved cost a Brick a
                time.sleep(0.05)  # 160 ms frame)
            self._still()

        if None in pictures:
            pause()
            glass = make_glass(art, spec)
            pause()
            roll, inside_pictures = self._roll_for(spec), self._pictures_of(spec)
            pause()
            looks = (self._inside(spec, inside_pictures, None, glass), self._inside(spec, inside_pictures, self._soft_deck(), glass))
            for inside in looks:
                pause()
                inside.packs(sizes, roll)
                while inside.bake.work(MAKE_MS):
                    time.sleep(rest)
                    pause()
            pause()
            pictures = [looks[0].view.copy(), cut_out(looks[1])]
            for kind, picture in zip((REST, TRAVEL), pictures):
                pause()
                self._kept.save(art, spec, kind, sizes, picture)
        stills = (Still(pictures[0], sizes), Still(pictures[1], sizes))
        if hold:  # this tape's and the next's only (a tape skipped before it went on is let go)
            wanted = {self.shell, self._ahead_key[0] if self._ahead_key else None, name}
            self._stills = {**{k: v for k, v in self._stills.items() if k in wanted}, name: stills}
        return stills, looks

    def _bender(self, spec, stills):
        """The looks with their glass, starting from their pictures: they bend on as the packs move."""
        art, roll = self._folder / "shells", self._roll_for(spec)
        glass, pictures = make_glass(art, spec), self._pictures_of(spec)
        looks = (self._inside(spec, pictures), self._inside(spec, pictures, self._soft_deck()))
        for inside, still in zip(looks, stills):
            inside.restore(still.view, still.sizes, roll)
            inside.attach(glass)
        looks[1].cut = looks[1].solid()
        return looks

    def _collect(self):
        """Let go of the threads that are done, and of looks not wanted."""
        self._making = {k: v for k, v in self._making.items() if v.is_alive()}
        if any(k != self.shell for k in self._benders):  # each look holds about 12 MB as it bends: only this tape's
            self._benders = {k: v for k, v in self._benders.items() if k == self.shell}
        if any(k != self.shell or k in self._stills or k in self._benders for k in self._unbent):  # ~14 MB a shell:
            self._unbent = {k: v for k, v in self._unbent.items()  # only while this tape has nothing better
                            if k == self.shell and k not in self._stills and k not in self._benders}

    def ripen(self):
        """Put in this shell's bent looks if they have been made since. Returns whether the look changed (bent at
        last); going from its pictures to the same looks bending on changes nothing to see."""
        if self.inside is None:
            return False
        self._collect()
        made = self._benders.get(self.shell) or self._stills.get(self.shell)
        if made is None or made[0] is self.inside:
            return False
        changed = not self.inside.settled
        self.inside, self.travel = made
        if changed:
            self._spun, self._shown = {}, [None, None, None]
        return changed

    def prepare(self, shell, progress=0.0):
        """The tape is home in this shell: make its looks with their glass in the background, if they have not been
        (most of it is loading pictures, blits and numpy, which let the frames go on). One shell at a time."""
        self._collect()
        spec = self._specs.get(shell)
        waits = self.loading and shell in self._stills  # its pictures look right a while: the next tape first
        if not spec or not spec.get("glass") or shell in self._benders or self._making or waits:
            if self.idle and not self._making:
                self._premake()
            return

        def make():
            try:
                stills, looks = self._stills_of(spec)
                looks = looks or self._bender(spec, stills)
                for inside in looks:  # at the song's place, not its start: a paused tape moves on no frame to get there
                    inside.packs(self._sizes(progress), self._roll)
                if shell == self.shell:
                    self._benders = {shell: looks}
                heap.trim()  # what the change freed (the old tape's looks, the pictures loaded for this one)
            except Exception:  # made again in the foreground, where an error shows
                pass

        thread = threading.Thread(target=make, name=f"looks {shell}", daemon=True)
        self._making[shell] = thread
        thread.start()

    def _premake(self):
        """While the tape sits, make and keep the looks of the see-through shells not kept yet, one at a time and
        gently, so that each loads at once later: this tape's and the next's first (on a new card none are kept,
        and it takes about 40 s on a Brick to make them all). Once a run."""
        if self._premaking is not None or self._kept.folder is None:
            return

        def run():
            art, sizes, tried = self._folder / "shells", self._sizes(0.0), set()
            while True:
                spec = self._unkept(art, sizes, tried)
                if spec is None:
                    return
                tried.add(spec["name"])
                try:
                    while not self.idle and not self._closing:
                        time.sleep(0.25)
                    if self._closing:
                        return
                    self._stills_of(spec, IDLE_REST, hold=False)
                    heap.trim()
                except Exception:  # made when it is wanted, where an error shows
                    pass

        self._premaking = threading.Thread(target=run, name="premake", daemon=True)
        self._premaking.start()

    def _unkept(self, art, sizes, tried):
        """The next see-through shell whose looks are not kept: this tape's, then the next tape's, then the rest."""
        first = [self.shell, self._ahead_key[0] if self._ahead_key else None]
        for name in [*first, *self._specs]:
            spec = self._specs.get(name)
            if not spec or not spec.get("glass") or name in tried or name in self._stills or name in self._making:
                continue
            kept = self._is_kept(spec, art, sizes)
            if kept is None:  # a picture it is made of is missing: made when it is wanted, where an error shows
                tried.add(name)
            elif not kept:
                return spec
        return None

    def _is_kept(self, spec, art=None, sizes=None):
        """Whether a see-through shell's looks are both kept on the card (None: a picture they are made of is missing)."""
        if self._kept.folder is None:
            return False
        art, sizes = art or self._folder / "shells", sizes or self._sizes(0.0)
        try:
            return all(self._kept._path(spec, kind, self._kept._mark(art, spec, kind, sizes, self.size)).exists() for kind in (REST, TRAVEL))
        except OSError:
            return None

    def finish(self, progress):
        """Bend a see-through shell's looks now, all of them, with the packs at progress (for pictures made on the PC)."""
        if self.inside is None:
            return
        if self.inside.bake is None:
            spec = self._specs[self.shell]
            stills, looks = self._stills_of(spec)
            self.inside, self.travel = self._benders[self.shell] = looks or self._bender(spec, stills)
        for inside in (self.inside, self.travel):
            inside.packs(self._sizes(progress), self._roll)
            inside.bake.finish()
        self._spun, self._shown = {}, [None, None, None]

    def _still(self):
        """Wait while a tape moves or fades (work in the background costs it frames on a Brick)."""
        while self.moving and not self._closing:
            time.sleep(0.02)
        if self._closing:
            raise Closing

    def close(self, wait=1.0):
        """Stop the work in the background and wait for it (a little): pictures made as the screen goes could crash."""
        self._closing = True
        end = time.monotonic() + wait
        for thread in [self._ahead, self._premaking, *self._making.values()]:
            if thread is not None and thread is not threading.current_thread():
                thread.join(max(0.0, end - time.monotonic()))

    @property
    def loading(self):
        """The next tape's pictures are being loaded in the background."""
        return self._ahead is not None and self._ahead.is_alive()

    @property
    def making(self):
        """Looks are being made in the background."""
        return any(thread.is_alive() for thread in self._making.values())

    @property
    def bending(self):
        """A see-through shell's looks are still being bent."""
        return any(i is not None and i.bake is not None and i.bake.busy for i in (self.inside, self.travel))

    def bend(self, ms):
        """Bend some of a see-through shell's look at rest while the tape is not on view at rest (the slide, the lists)."""
        if self.inside:
            for place in self.inside.work(ms):  # shown next time the tape is drawn whole
                self._stale(place)

    def _stale(self, place):
        """The inside has changed here: the reels in their holes are drawn again over it."""
        for i in (0, 1):
            if self.windows[i].colliderect(place):
                self._spun = {k: v for k, v in self._spun.items() if k[0] != i}
                self._shown[i] = None

    def _liner_for(self, spec):
        """The liner sheet behind the reels, as much of it as the window shows, lit from above."""
        area = self.windows[2]
        out = pygame.Surface(area.size)
        middle = self._s(264)
        for y in range(area.h):
            k = 1.08 - 0.25 * abs(area.y + y - middle) / self._s(160)
            out.fill(tuple(min(255, int(c * k)) for c in spec["liner"]), (0, y, area.w, 1))
        return out

    def _s(self, v):
        return int(round(v * self.k))

    def _rect(self, x, y, w, h):
        return pygame.Rect(self._s(x), self._s(y), self._s(w), self._s(h))

    def _layers(self, look):
        """The shape, wear and shadow pictures for one label, loaded when first needed."""
        if look not in self._labels:
            if len(self._labels) > 3:  # this tape's and the next's
                self._labels.clear()
            stage, n, flip = look
            out = []
            for name in ("shape", "wear", "under"):
                img = ready(pygame.image.load(str(self._folder / "labels" / f"{name}{stage}{n}.png")))
                img = smoothscale(img, self.face)
                out.append(pygame.transform.flip(img, flip, False) if flip else img)
            self._labels[look] = out
        return self._labels[look]

    def set_label(self, fonts, title, sub, colour, cover, fit, look_key="", year=None, liked=False):
        """Stick a worn paper label on a fresh copy of the shell.

        cover is a picture the size of self.face, or None for a plain printed label.
        The older the music, the more worn the label. A liked song has a heart stuck on it. A shell that came with
        only a paper strip has the song written on that instead, if its real label is chosen.
        """
        if self._spec and self._spec["label"] == "strip" and self.sticker == "real":
            front = self._shell.copy()
            self._strip(front, title, sub, fit)
            self._liked(front, liked)
            self.front = front
            self._spun = {}
            return
        shape, wear, under = self._layers(look_for(look_key or title, stage_for(year, time.localtime().tm_year)))
        paper = pygame.Surface(self.face, pygame.SRCALPHA)
        paper.fill(CREAM)
        if cover:
            paper.blit(cover, (0, 0))
        else:
            self._printed(paper, colour)
        strip = self._rect(*STRIP)
        if cover:
            pygame.draw.rect(paper, CREAM, strip, border_radius=4)
            pygame.draw.rect(paper, (150, 136, 116), strip, 1, border_radius=4)
        paper.blit(wear, (0, 0))
        # written after the wear, so the words stay easy to read
        self._words(paper, strip, fonts, title, sub, fit)
        paper.blit(shape, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
        front = self._shell.copy()
        at = (self._s(PLATE_AT[0]), self._s(PLATE_AT[1]))
        front.blit(under, at)
        front.blit(paper, at)
        self._liked(front, liked)
        self.front = front
        self._spun = {}

    def _liked(self, front, liked):
        if liked:
            sticker = self._sticker()
            middle = (self._s(PLATE_AT[0] + STICKER_AT[0]), self._s(PLATE_AT[1] + STICKER_AT[1]))
            front.blit(sticker, sticker.get_rect(center=middle))

    def _strip(self, front, title, sub, fit):
        """The paper strip that came in the box, with the song written on it in pen, stuck on a little crooked."""
        stem = "strip-low" if self._spec.get("strip") == "low" else "strip"
        if self._strip_art is None or self._strip_art[0] != stem:
            folder = self._folder / "shells"
            self._strip_art = (stem, ready(pygame.image.load(str(folder / f"{stem}.png"))), ready(pygame.image.load(str(folder / f"{stem}-shade.png"))))
        _, paper, shade = self._strip_art
        paper = paper.copy()
        w, h = paper.get_size()
        artist = sub.split(",")[0].strip() if sub else ""
        text, room = f"{title}  -  {artist}" if artist else title, w - 60
        for size in (34, 30, 26):  # written smaller to fit, as you would by hand, then cut short
            pen = self._pen(size)
            if pen.size(text)[0] <= room:
                break
        words = pen.render(fit(pen, text, room), True, PEN)
        paper.blit(words, (48, (h - words.get_height()) // 2 - 2))
        paper = pygame.transform.rotozoom(paper, -0.6, 1)
        x0, y0, x1, y1 = self._info["low_strip" if self._spec.get("strip") == "low" else "strip"]
        if self.k != 1:
            paper = smoothscale(paper, (self._s(paper.get_width()), self._s(paper.get_height())))
            shade = smoothscale(shade, (self._s(shade.get_width()), self._s(shade.get_height())))
        centre = (self._s((x0 + x1) / 2), self._s((y0 + y1) / 2))
        front.blit(shade, shade.get_rect(center=(centre[0] + 2, centre[1] + 3)))
        front.blit(paper, paper.get_rect(center=centre))

    def _pen(self, size):
        if size not in self._pens:
            try:
                self._pens[size] = pygame.font.Font(str(self._folder / "fonts" / "Caveat.ttf"), size)
            except (OSError, pygame.error):
                self._pens[size] = pygame.font.Font(None, size)
        return self._pens[size]

    def _sticker(self):
        """A chunky heart cut out with a white edge, stuck on a bit crooked."""
        if self._heart is None:
            dot = max(2, self._s(DOT))
            cells = {(x + 1, y + 1): c for y, line in enumerate(HEART) for x, c in enumerate(line) if c != "."}
            edge = {(x + dx, y + dy) for x, y in cells for dx in (-1, 0, 1) for dy in (-1, 0, 1)}
            flat = pygame.Surface((dot * 9 + 8, dot * 9 + 8), pygame.SRCALPHA)
            for shift, colour in ((5, (0, 0, 0, 90)), (2, (250, 246, 236))):
                for x, y in edge:
                    flat.fill(colour, (x * dot + shift, y * dot + shift, dot, dot))
            for (x, y), c in cells.items():
                flat.fill((250, 170, 160) if c == "+" else (214, 52, 60), (x * dot + 2, y * dot + 2, dot, dot))
            self._heart = pygame.transform.rotozoom(flat, -11, 1)
        return self._heart

    def _printed(self, paper, colour):
        """What a tape with no artwork looks like: stripes and ruled lines."""
        w, h = self.face
        for i, (y, deep) in enumerate(((0.40, 0.13), (0.55, 0.09), (0.66, 0.06), (0.74, 0.03))):
            shade = tuple(int(c + (CREAM[j] - c) * i * 0.2) for j, c in enumerate(colour))
            pygame.draw.rect(paper, shade, (0, int(h * y), w, int(h * deep)))
        for y in (0.86, 0.94):
            pygame.draw.line(paper, (176, 164, 144), (self._s(40), int(h * y)), (w - self._s(40), int(h * y)))

    @staticmethod
    def _words(paper, r, fonts, title, sub, fit):
        big, small, letter = fonts
        side = letter.render("A", True, RED)
        paper.blit(side, (r.right - 18 - side.get_width(), r.centery - side.get_height() // 2))
        x = r.x + 18
        room = r.right - 36 - side.get_width() - x
        if sub:
            paper.blit(big.render(fit(big, title, room), True, INK), (x, r.y + 4))
            paper.blit(small.render(fit(small, sub, room), True, (82, 68, 58)), (x, r.y + 46))
        else:
            line = big.render(fit(big, title, room), True, INK)
            paper.blit(line, (x, r.centery - line.get_height() // 2))

    def turn(self, seconds, progress):
        # both reels turn anticlockwise to play, as on a real deck; the emptier one turns faster
        left, right = roll_sizes(progress)
        for i, radius in enumerate((left, right)):
            self.angle[i] = (self.angle[i] + seconds * 17000 / radius) % 360

    def draw(self, screen, at, progress):
        """The whole tape."""
        if self.inside:  # what is seen through it, then the shell over it
            self.inside.packs(self._sizes(progress), self._roll)
            for place in self.inside.bake.take_changes() if self.inside.bake else []:
                self._stale(place)  # what it has bent so far is drawn now, the reels over it too
            screen.blit(self.inside.view, at)
        screen.blit(self.front, at)
        self._shown = [None, None, None]
        self.move(screen, at, progress)

    def move(self, screen, at, progress):
        """Draw only the windows that have changed. Returns the places that did."""
        out = []
        if self.inside:  # a pack has grown, or more of the inside is bent: that part again, with the shell over it
            self.inside.packs(self._sizes(progress), self._roll)
            for place in self.inside.work(BEND_MS if self.inside.settled else FIRST_MS):
                screen.blit(self.inside.view, place.move(at), place)
                screen.blit(self.front, place.move(at), place)
                out.append(place.move(at))
                self._stale(place)
            if self.travel is not None:  # the travel look's packs too, once the look at rest is done: it goes out in it
                self.travel.packs(self._sizes(progress), self._roll)
                if not (self.inside.bake and self.inside.bake.busy):
                    self.travel.work(TRAVEL_MS)
        for i in (0, 1):
            frame = self._frame(i)
            if self._shown[i] != frame:
                self._shown[i] = frame
                out.append(screen.blit(self._spinning(i, frame), self.windows[i].move(at)))
        left, right = (self._step(r) for r in roll_sizes(progress))
        if len(self.windows) > 2 and self._shown[2] != (left, right):
            self._shown[2] = (left, right)
            out.append(screen.blit(self._tape(left, right), self.windows[2].move(at)))
        return out

    def _spinning(self, i, frame):
        """A wheel in its hole, with the label round it, ready to copy."""
        if (i, frame) not in self._spun:
            area = self.windows[i]
            picture = ready(pygame.Surface(area.size), alpha=False)
            if self.inside:  # its inside, as bent so far
                picture.blit(self.inside.view, (0, 0), area)
            elif self._behind:  # the deck shows through the hole
                deck, at = self._behind
                picture.blit(deck, (0, 0), area.move(at))
            else:
                picture.fill((14, 14, 15))
            for part in ("sprocket", "spool"):  # the deck's own, inside the tape's
                wheel = self._wheel(part, frame)
                picture.blit(wheel, wheel.get_rect(center=(self._s(REELS[i][0]) - area.x, self._s(REELS[i][1]) - area.y)))
            picture.blit(self.front, (0, 0), area)
            picture.fill((0, 0, 0, 255), special_flags=pygame.BLEND_RGBA_MAX)  # solid, though the copies above may leave its alpha byte at 0
            self._spun[i, frame] = picture
        return self._spun[i, frame]

    def _wheel(self, part, frame):
        """A spool or a sprocket turned this far. The light on it does not turn."""
        if (part, frame) not in self._turned:
            flat = self._parts[part]
            n = flat.get_width()
            picture = pygame.Surface((n, n), pygame.SRCALPHA)
            turned = pygame.transform.rotozoom(flat, frame * 360 / FRAMES, 1)
            picture.blit(turned, turned.get_rect(center=(n // 2, n // 2)))
            light = self._parts["light"]
            picture.blit(light, light.get_rect(center=(n // 2, n // 2)), special_flags=pygame.BLEND_RGB_MULT)
            self._turned[part, frame] = picture
        return self._turned[part, frame]

    def _frame(self, i):
        return int(self.angle[i] * FRAMES / 360) % FRAMES

    def whole(self, progress):
        """The tape by itself, as it moves, with holes where the sprockets go. A see-through one is in its travel
        look: bent over a soft, dark deck, so nothing sharp of the deck seems to go with it (bent over the deck at
        rest, its mechanism did). It fades from and into its look at rest on the deck."""
        out = pygame.Surface(self.size, pygame.SRCALPHA)
        if self.inside:
            self.travel.packs(self._sizes(progress), self._roll)
            if isinstance(self.travel, Still):
                out.blit(self.travel.view, (0, 0), special_flags=pygame.BLEND_RGBA_MAX)  # cut out already: a copy
            else:
                out.fill((0, 0, 0, 0))
                out.blit(self.travel.view, (0, 0))
                if self.travel.cut is None:
                    self.travel.cut = self.travel.solid()
                out.blit(self.travel.cut, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)  # its holes, and nothing past its edge
        for i, (cx, cy) in enumerate(REELS):
            spool = self._wheel("spool", self._frame(i))
            out.blit(spool, spool.get_rect(center=(self._s(cx), self._s(cy))))
        out.blit(self.front, (0, 0))
        if len(self.windows) > 2:
            out.blit(self._tape(*(self._step(r) for r in roll_sizes(progress))), self.windows[2])
        return out

    def sprockets(self, seek=0):
        """The deck's two sprockets as (picture, where on the tape they go), turned `seek` degrees out of line."""
        return [(self._wheel("sprocket", (self._frame(i) + round(seek * FRAMES / 360)) % FRAMES), REELS[i]) for i in (0, 1)]

    def _tape(self, left, right):
        area = self.windows[2]
        picture = pygame.Surface(area.size)
        if self._liner is not None:
            picture.blit(self._liner, (0, 0))
        else:
            picture.fill((70, 64, 62))
        for size, (cx, cy) in zip((left, right), REELS):
            roll = self._roll(size)
            half = roll.get_width() // 2
            picture.blit(roll, (self._s(cx) - half - area.x, self._s(cy) - half - area.y))
        picture.blit(self.front, (0, 0), area)
        return picture

    def _step(self, radius):
        return max(2, int(round(radius * 2 * self.k / 4)) * 4)

    def _sizes(self, progress):
        """A see-through shell's pack sizes: in steps of 8 px, as each step bends a part again."""
        return tuple(max(2, int(round(r * 2 * self.k / 8)) * 8) for r in roll_sizes(progress))

    def _roll(self, size):
        if size not in self._rolls:
            if len(self._rolls) > 12:
                self._rolls.clear()
            self._rolls[size] = smoothscale(self._roll_art, (size, size))
        return self._rolls[size]
