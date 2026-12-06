"""Bake the tape shells, the deck and their parts into art/ for the app. PC only: needs numpy, Pillow and pygame.

    python tools/make_shells.py CONCEPTS

CONCEPTS is a checkout of the concepts/ folder from the tape-shells branch (claude/charming-leakey-421a1a), which
holds the mock-up scripts and the image model's pictures (see its shells/README.md and deck/README.md). They stay
out of the app: this writes only what the app draws.

Writes:
  art/deck/deck.jpg                 the deck well, cut to the shape every tape covers, pure black outside it
  art/shells/NN-name.jpg, -mask.png each solid shell's front: colour, and its alpha as white with alpha
  art/shells/pack-*.png             a full tape pack in each tape colour, scaled down by the app
  art/shells/strip.png, -shade.png  the blank paper strip for shells that came with one; the app writes on it
  art/labels-<window>/              the worn labels cut for no window: shape and under whole, and
                                    only the part of wear that differs from art/labels (the rest is the same)
  art/shells/shells.json            what each shell is: window, label, tape, hub, liner, strip, and the patch boxes
"""

import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

sys.dont_write_bytecode = True  # read the concepts, write nothing into them
os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
ROOT = Path(__file__).resolve().parent.parent
ART = ROOT / "art"

# the solid shells, in the order SHELL shows them: name, caption, window, label it came with
SOLID = [
    ("black-label", "Black, big label", "standard", "art"),
    ("black-matte", "Black matte", "standard", "art"),
    ("black-ribbed", "Black, ribbed", "standard", "art"),
    ("navy", "Navy", "standard", "art"),
    ("black", "Black, strip", "standard", "strip"),
    ("black-hi", "Black hi-end", "holes", "strip"),
    ("grey", "Grey", "standard", "art"),
    ("slate", "Slate", "standard", "art"),
    ("white", "Off-white", "standard", "art"),
    ("red", "Red", "standard", "art"),
]
WINDOW_RECTS = {"standard": (380, 203, 236, 124), "holes": None}  # no small windows: Chris, 6 Dec 2026
DARK = {"black-label", "black-matte", "black-ribbed", "black", "black-hi", "navy", "slate"}
LIFT = 27  # how far the dark shells' shadows come up, at black (none at white): their body to 1.2.0's tone
TAPE_AT = (16, 10)  # where the tape sits on the deck picture


def main(concepts):
    concepts = Path(concepts).resolve()
    for sub in ("shells", "shells/photoreal", "deck"):
        sys.path.insert(0, str(concepts / sub))
    import numpy as np
    import pygame
    from PIL import Image

    import make_deck_photo as D  # noqa: F401  (sets up the concept's paths and parts)
    import make_photo as MP
    import make_shells as M
    import parts as P

    shells_out = ART / "shells"
    shells_out.mkdir(exist_ok=True)

    # the packs seen through the window. The reels in the holes are the app's own (1.2.0's), on every shell
    for tape, colour in (("brown", M.BROWN), ("black", M.BLACK)):
        pygame.image.save(P.hubs()["white"].pack(214, colour), str(shells_out / f"pack-{tape}.png"))
    covered = covered_by(np, pygame, ART / "sideb" / "tapeBase.png")  # the drawn tape covers the deck too

    # each solid shell's front, with its own printing if it came with a strip
    info = {"shells": [], "windows": WINDOW_RECTS, "strip": list(M.TOP_STRIP), "patches": {}}
    variants = {v[0]: (n, v) for n, v in enumerate(M.VARIANTS, 1)}
    for name, caption, window, label in SOLID:
        n, (_, material, vwindow, _, _, vlabel, extra) = variants[name]
        assert (vwindow, vlabel) == (window, label), name
        rgb, alpha, fit = MP.photo_front(MP.photo_for(f"{n:02d}-{name}"), material, window, extra)
        if extra.get("print"):
            surf = M.surface(np.dstack([rgb, alpha * 255]))
            M.print_shell(surf, extra["print"], window)
            rgb = pygame.surfarray.array3d(surf).transpose(1, 0, 2).astype(np.float32)
            alpha = pygame.surfarray.array_alpha(surf).T.astype(np.float32) / 255
        if name in DARK:
            rgb = rgb + LIFT * (1 - np.clip(rgb, 0, 255) / 255) ** 2
        stem = f"{n:02d}-{name}"
        Image.fromarray(np.clip(rgb, 0, 255).round().astype("uint8")).save(shells_out / f"{stem}.jpg", quality=90)
        white = np.full(rgb.shape, 255, np.uint8)
        Image.fromarray(np.dstack([white, (alpha * 255).round().astype("uint8")]), "RGBA").save(
            shells_out / f"{stem}-mask.png", optimize=True)
        covered &= covered_by(np, pygame, shells_out / f"{stem}-mask.png")
        info["shells"].append({
            "name": name, "file": stem, "caption": caption, "window": window, "label": label,
            "tape": "black" if extra.get("tape") == M.BLACK else "brown",
            "liner": list(material.get("liner", M.DARK_LINER)),
        })
        print(f"{stem}: shape fit {fit:.2f}")

    # the blank strip, aged, with its ruled lines and the side box, and its shade
    strip(np, pygame, M, shells_out)

    # the deck, cut to what every tape covers: none of it shows beside a solid tape, and black is round it
    cut_deck(np, Image, concepts / "deck" / "deck-ab.jpg", ART / "deck" / "deck.jpg", covered)

    # worn labels for the windows that are not the app's own
    for window in ("holes",):
        info["patches"][window] = labels_for(np, Image, M, window)

    (shells_out / "shells.json").write_bytes((json.dumps(info, indent=1) + "\n").encode())
    total = sum(p.stat().st_size for p in shells_out.rglob("*")) + sum(
        p.stat().st_size for w in ("holes",) for p in (ART / f"labels-{w}").glob("*"))
    print("art/shells and the label sets:", total // 1024, "KB")


def covered_by(np, pygame, path):
    """Where a tape picture covers what is behind it: inside its outline, its holes and windows included. As a
    bool array (rows, columns), the tape's size."""
    picture = pygame.image.load(str(path))
    w, h = picture.get_size()
    open_ = pygame.mask.Mask((w + 2, h + 2), fill=True)  # a border of nothing round it, so outside is one piece
    open_.erase(pygame.mask.from_surface(picture, 127), (1, 1))
    outside = pygame.surfarray.array_alpha(open_.connected_component((0, 0)).to_surface(
        setcolor=(0, 0, 0, 255), unsetcolor=(0, 0, 0, 0)))[1:-1, 1:-1] > 0
    return ~outside.T


def cut_deck(np, Image, src, out, covered):
    """The deck picture with everything outside `covered` (at the tape's place) pure black, its edge softened a
    pixel so it is not jagged while the tape is out."""
    a = np.asarray(Image.open(src).convert("RGB")).astype(np.float32)
    keep = np.zeros(a.shape[:2], np.float32)
    h, w = covered.shape
    keep[TAPE_AT[1]:TAPE_AT[1] + h, TAPE_AT[0]:TAPE_AT[0] + w] = covered
    soft = sum(np.roll(np.roll(keep, dy, 0), dx, 1) for dy in (-1, 0, 1) for dx in (-1, 0, 1)) / 9
    soft = np.minimum(soft, keep)  # softened inwards only: nothing beyond what every tape covers
    Image.fromarray(np.clip(a * soft[..., None], 0, 255).round().astype("uint8")).save(out, quality=90)


def strip(np, pygame, M, out):
    """The strip as M.strip_label makes it, but blank: the app writes the song on it and turns it a little."""
    x0, y0, x1, y1 = M.TOP_STRIP
    w, h = x1 - x0, y1 - y0
    paper = pygame.Surface((w, h), pygame.SRCALPHA)
    paper.fill((246, 242, 230, 255))
    for yline in range(h // 2 + 6, h - 4, 14):
        pygame.draw.line(paper, (176, 196, 214), (40, yline), (w - 10, yline), 1)
    box = pygame.Rect(8, (h - 30) // 2, 26, 30)
    pygame.draw.rect(paper, (40, 40, 44), box)
    side = M.font(22, True).render("A", True, (246, 242, 230))
    paper.blit(side, side.get_rect(center=box.center))
    arr = pygame.surfarray.pixels3d(paper)
    yy2, xx2 = np.mgrid[0:w, 0:h]
    edge = np.minimum.reduce([yy2, xx2, w - 1 - yy2, h - 1 - xx2]).astype(np.float32)
    rng = np.random.default_rng(3)
    tone = np.exp(-edge / 5)[..., None] * np.array([18, 28, 46]) + rng.normal(0, 2.5, (w, h, 1))
    arr[:] = np.clip(arr - tone, 0, 255).astype(np.uint8)
    del arr
    pygame.image.save(paper, str(out / "strip.png"))
    shade = pygame.Surface((w + 12, h + 12), pygame.SRCALPHA)
    shade.fill((0, 0, 0, 0))
    pygame.draw.rect(shade, (0, 0, 0, 70), (6, 8, w, h), border_radius=3)
    shade = pygame.transform.smoothscale(pygame.transform.smoothscale(shade, ((w + 12) // 4, (h + 12) // 4)), shade.get_size())
    pygame.image.save(shade, str(out / "strip-shade.png"))


def labels_for(np, Image, M, window):
    """The worn labels cut for this window. Shape and under are saved whole; of wear, only the box that differs from
    the app's own labels (which are cut for the standard window). Returns that box, in label px."""
    sys.path.insert(0, str(ROOT / "tools"))
    import make_labels as L

    out = ART / f"labels-{window}"
    if out.exists():
        shutil.rmtree(out)
    out.mkdir()
    shape = M.WINDOWS[window]
    marker = (-1000, -1000, -900, -900)
    cut = (marker[0] - 5, marker[1] - 5, marker[2] + 5, marker[3] + 5)
    plain, real_out, real_window = L.box, L.OUT, L.WINDOW

    def box(x, y, rect, radius):
        if tuple(rect) == cut:  # the label is cut 5 px clear of the window, as for the standard one
            d = shape(x + M.PLATE[0], y + M.PLATE[1])
            return (d - 900 if window == "holes" else d) + 5  # no window: nothing cut
        return plain(x, y, rect, radius)

    with tempfile.TemporaryDirectory() as tmp:
        L.box, L.OUT, L.WINDOW = box, Path(tmp), marker
        try:
            for stage in range(len(L.STAGES)):
                for n in range(L.VARIANTS):
                    L.make(stage, n)
        finally:
            L.box, L.OUT, L.WINDOW = plain, real_out, real_window
        names = sorted(p.name for p in Path(tmp).glob("wear*.png"))
        lo, hi = None, None
        for name in names:
            a = np.asarray(Image.open(Path(tmp) / name), np.int16)
            b = np.asarray(Image.open(ART / "labels" / name), np.int16)
            ys, xs = np.nonzero(np.abs(a - b).max(2) > 0)
            if len(xs):
                here = np.array([xs.min(), ys.min(), xs.max() + 1, ys.max() + 1])
                lo = here[:2] if lo is None else np.minimum(lo, here[:2])
                hi = here[2:] if hi is None else np.maximum(hi, here[2:])
        x0, y0, x1, y1 = int(lo[0]), int(lo[1]), int(hi[0]), int(hi[1])
        for p in Path(tmp).glob("*.png"):
            if p.name.startswith("wear"):
                Image.open(p).crop((x0, y0, x1, y1)).save(out / p.name, optimize=True)
            else:
                shutil.copyfile(p, out / p.name)
    print(f"labels-{window}: wear differs in {x1 - x0} x {y1 - y0} at {x0}, {y0}")
    return [x0, y0, x1 - x0, y1 - y0]


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(sys.argv[1])
