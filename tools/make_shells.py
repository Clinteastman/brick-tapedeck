"""Bake the tape shells, the deck and their parts into art/ for the app. PC only: needs numpy, Pillow and pygame.

    python tools/make_shells.py CONCEPTS

CONCEPTS is a checkout of the concepts/ folder from the tape-shells branch (claude/charming-leakey-421a1a), which
holds the mock-up scripts and the image model's pictures (see its shells/README.md and deck/README.md). They stay
out of the app: this writes only what the app draws.

Writes:
  art/deck/deck.jpg, deck-lit.jpg   the deck well, dark and lit (the LIGHT option)
  art/deck/sprocket.png             the deck's reel spindle, a photo cut out, turned by the app
  art/shells/NN-name.jpg, -mask.png each solid shell's front: colour, and its alpha as white with alpha
  art/shells/hub-*.png              the hubs, cut out of photos, turned by the app
  art/shells/pack-*.png             a full tape pack in each hub's rings and tape colour, scaled down by the app
  art/shells/strip.png, -shade.png  the blank paper strip for shells that came with one; the app writes on it
  art/labels-<window>/              the worn labels cut for a slit window or none: shape and under whole, and
                                    only the part of wear that differs from art/labels (the rest is the same)
  art/shells/shells.json            what each shell is: window, label, tape, hub, liner, strip, and the patch boxes
"""

import json
import math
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
    ("white-small", "White, small window", "slit", "art"),
    ("ceramic", "White ceramic", "slit", "strip"),
    ("red", "Red", "standard", "art"),
]
WINDOW_RECTS = {"standard": (380, 203, 236, 124), "slit": (440, 254, 112, 20), "holes": None}
SPROCKET_R = 42  # big enough to read as the reel's middle, as 1.2.0's did
DARK = {"black-label", "black-matte", "black-ribbed", "black", "black-hi", "navy", "slate"}
LIFT = 24  # how far the dark shells' shadows come up, at black (none at white): toward 1.2.0's tone
EDGE = 40  # columns at each side of the deck matched, darker side kept, so its rims are even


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

    # the deck, dark and lit, as chosen
    for src, out in (("deck-ab.jpg", "deck.jpg"), ("deck-ab-lit.jpg", "deck-lit.jpg")):
        even_edges(np, Image, concepts / "deck" / src, ART / "deck" / out)

    # the sprocket: the photo cut out at the app's size, with no light of its own (the app adds one that stays still)
    sp = D.PhotoSprocket(concepts / "deck" / "photos" / "sprocket-2.jpg")
    save_rgba(cut_round(np, P, sp.src, sp.cx, sp.cy, SPROCKET_R / sp.reach, SPROCKET_R,
                        lambda rgb, r: np.clip((rgb.mean(2) - 22) / 28, 0, 1) * np.clip(SPROCKET_R + 0.5 - r, 0, 1)),
              ART / "deck" / "sprocket.png", Image)

    # hubs and packs: pale hubs only, as 1.2.0 had (black ones vanished into black shells)
    hubs = P.hubs()
    for kind, hub in hubs.items():
        if kind != "white":
            continue
        def hub_alpha(rgb, r, hub=hub):
            a = np.clip(P.HUB_PX - r + 0.5, 0, 1)
            hole = np.clip((rgb.min(2) - 218) / 18, 0, 1) * (r < P.HUB_PX * 0.62)
            return a * (1 - hole)

        save_rgba(cut_round(np, P, hub.src, hub.cx, hub.cy, hub.scale, P.HUB_PX + 2, hub_alpha),
                  shells_out / f"hub-{kind}.png", Image)
        for tape, colour in (("brown", M.BROWN), ("black", M.BLACK)):
            surf = hub.pack(214, colour)
            pygame.image.save(surf, str(shells_out / f"pack-{kind}-{tape}.png"))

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
        info["shells"].append({
            "name": name, "file": stem, "caption": caption, "window": window, "label": label,
            "tape": "black" if extra.get("tape") == M.BLACK else "brown",
            "hub": "white",
            "liner": list(material.get("liner", M.DARK_LINER)),
        })
        print(f"{stem}: shape fit {fit:.2f}")

    # the blank strip, aged, with its ruled lines and the side box, and its shade
    strip(np, pygame, M, shells_out)

    # worn labels for the windows that are not the app's own
    for window in ("slit", "holes"):
        info["patches"][window] = labels_for(np, Image, M, window)

    (shells_out / "shells.json").write_bytes((json.dumps(info, indent=1) + "\n").encode())
    total = sum(p.stat().st_size for p in shells_out.rglob("*")) + sum(
        p.stat().st_size for w in ("slit", "holes") for p in (ART / f"labels-{w}").glob("*"))
    print("art/shells and the label sets:", total // 1024, "KB")


def even_edges(np, Image, src, out):
    """The deck picture with its brighter side edge toned down to the other side's, column by column, so the strip
    either side of the tape matches (the right rim was lit, the left in shadow)."""
    a = np.asarray(Image.open(src).convert("RGB")).astype(np.float32)
    light = a.mean(axis=(0, 2))
    for i in range(EDGE):
        left, right = i, a.shape[1] - 1 - i
        k = (min(light[left], light[right]) + 1) / (np.array([light[left], light[right]]) + 1)
        a[:, left] *= k[0]
        a[:, right] *= k[1]
    Image.fromarray(np.clip(a, 0, 255).round().astype("uint8")).save(out, quality=90)


def cut_round(np, P, src, cx, cy, scale, radius, alpha):
    """A round part of a photo, upright, as RGBA: radius px either side of the centre."""
    s = radius
    y, x = np.mgrid[-s:s, -s:s].astype(np.float32) + 0.5
    rgb = P.sample(src, x / scale + cx, y / scale + cy)
    r = np.hypot(x, y)
    return np.dstack([np.clip(rgb, 0, 255), alpha(rgb, r) * 255])


def save_rgba(arr, path, Image):
    Image.fromarray(arr.round().astype("uint8"), "RGBA").save(path, optimize=True)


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
