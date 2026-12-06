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
  art/shells/strip-low.png, ...     the same, for the strip low on a metal frame
  art/shells/glass/name-*.jpg, .png each see-through shell's back (the deck seen through it, the liner, rollers and
                                    pad), its veil (the same over any deck, for the slide) and its glass maps:
                                    shift, thickness, fresnel, frost and sheen, for brick_ui.glass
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

# the see-through shells, after the solid ones: name, caption, label it came with, where its strip is. Their big
# label is the standard one: no new label sets for them
GLASS = [
    ("smoked-label", "Smoked, big label", "art", None),
    ("smoked-band", "Smoked, clear band", "strip", "top"),
    ("smoked-wide", "Smoked, wide band", "strip", "top"),
    ("smoked-oval", "Tinted, oval window", "strip", "top"),
    ("clear", "Clear", "strip", "top"),
    ("clear-band", "Clear, printed band", "strip", "top"),
    ("metal-figure8", "Metal, figure-8 view", "strip", "low"),
    ("metal-view", "Metal, clear face", "strip", "low"),
]
# brick_ui.glass as tuned against a real clear shell (brick-ui's docs/glass.md, "Frost and sheen")
TUNE = dict(per_slope=320.0, most=20.0, smooth=3.0, thin=0.0, power=1.5, stipple=0.6, frost_blur=0, frost_haze=0.06,
            sheen_amount=0.6, sheen_angle=-16.0, cell=5, dimple=5.0, facets=0.7, bands=1.0, glints=1.0,
            glint_gain=700.0, streaks=((10, 382, 100, 474, 7.0, 235), (24, 60, 120, 20, 6.0, 200)), fresnel=0.55,
            reflect=200, light_haze=(226, 230, 234))
SHARED = {}  # (back or veil, its pixels): the file it went in
BRICK_UI = Path(os.environ.get("BRICK_UI", Path.home() / "github" / "brick-ui"))  # its tools/glass_maps.py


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
    info = {"shells": [], "windows": WINDOW_RECTS, "strip": list(M.TOP_STRIP), "low_strip": list(M.LOW_STRIP),
            "patches": {}}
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

    # the see-through shells: front as for the solid ones, and their back, veil and glass
    for name, caption, label, where in GLASS:
        n, (_, material, window, _, _, vlabel, extra) = variants[name]
        assert vlabel == label and (where is None or extra["strip"] == (M.TOP_STRIP if where == "top" else M.LOW_STRIP)), name
        stem = f"{n:02d}-{name}"
        rgb, alpha, fit = MP.photo_front(MP.photo_for(stem), material, window, extra)
        if extra.get("print"):
            surf = M.surface(np.dstack([rgb, alpha * 255]))
            M.print_shell(surf, extra["print"], window)
            rgb = pygame.surfarray.array3d(surf).transpose(1, 0, 2).astype(np.float32)
            alpha = pygame.surfarray.array_alpha(surf).T.astype(np.float32) / 255
        Image.fromarray(np.clip(rgb, 0, 255).round().astype("uint8")).save(shells_out / f"{stem}.jpg", quality=90)
        white = np.full(rgb.shape, 255, np.uint8)
        Image.fromarray(np.dstack([white, (alpha * 255).round().astype("uint8")]), "RGBA").save(
            shells_out / f"{stem}-mask.png", optimize=True)
        spec = {
            "name": name, "file": stem, "caption": caption, "window": "standard", "label": label,
            "tape": "black" if extra.get("tape") == M.BLACK else "brown",
            "liner": list(M.DARK_LINER),
        }
        files, spec["glass"] = glass_for(np, pygame, Image, M, D, concepts, name, material, stem)
        spec.update(files)
        if where == "low":
            spec["strip"] = "low"
        info["shells"].append(spec)
        print(f"{stem}: shape fit {fit:.2f}, see-through")

    # the blank strips, aged, with their ruled lines and the side box, and their shade
    strip(np, pygame, M, shells_out, M.TOP_STRIP, "strip")
    strip(np, pygame, M, shells_out, M.LOW_STRIP, "strip-low")

    # the deck, cut to what every tape covers: none of it shows beside a solid tape, and black is round it
    cut_deck(np, Image, concepts / "deck" / "deck-ab.jpg", ART / "deck" / "deck.jpg", covered)

    # worn labels for the windows that are not the app's own
    for window in ("holes",):
        info["patches"][window] = labels_for(np, Image, M, window)

    (shells_out / "shells.json").write_bytes((json.dumps(info, indent=1) + "\n").encode())
    total = sum(p.stat().st_size for p in shells_out.rglob("*") if p.is_file()) + sum(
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


def strip(np, pygame, M, out, rect, stem):
    """The strip as M.strip_label makes it, but blank: the app writes the song on it and turns it a little."""
    x0, y0, x1, y1 = rect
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
    pygame.image.save(paper, str(out / f"{stem}.png"))
    shade = pygame.Surface((w + 12, h + 12), pygame.SRCALPHA)
    shade.fill((0, 0, 0, 0))
    pygame.draw.rect(shade, (0, 0, 0, 70), (6, 8, w, h), border_radius=3)
    shade = pygame.transform.smoothscale(pygame.transform.smoothscale(shade, ((w + 12) // 4, (h + 12) // 4)), shade.get_size())
    pygame.image.save(shade, str(out / f"{stem}-shade.png"))


def glass_for(np, pygame, Image, M, D, concepts, name, material, stem):
    """A see-through shell's back, veil and glass maps, saved in art/shells/glass. Returns the Glass's settings.

    back: what is seen through the shell at rest: the deck where the tape sits, dimmed and coloured by the plastic,
    the walls, posts, rollers and pad (concepts' shell_back). The holes show the deck as it is.
    veil: the same as a picture with alpha, laid over whatever deck is behind: for the slide, when the deck moves.
    The maps follow brick-ui's tuning of the real clear shell; the Brick bends back and packs through them."""
    sys.path.insert(0, str(BRICK_UI / "tools"))
    sys.path.insert(0, str(ROOT))
    import glass_maps as G

    from brick_ui import glass as BG

    out = ART / "shells" / "glass"
    if not SHARED and out.exists():
        shutil.rmtree(out)
    out.mkdir(exist_ok=True)
    W, H = M.W, M.H
    deck = Image.open(concepts / "deck" / "deck-ab.jpg").convert("RGB")

    def back_over(picture):
        undo = D.use_deck(picture)
        try:
            return np.asarray(M.shell_back(material), np.float32)
        finally:
            undo()

    inside = M.cov(M.body_shape())  # past the shell's outline it is black, as the deck is round every tape
    back = back_over(deck) * inside[..., None]
    zero = back_over(Image.new("RGB", deck.size, (0, 0, 0)))
    full = back_over(Image.new("RGB", deck.size, (255, 255, 255)))
    keep = np.clip((full - zero) / 255, 0, 1).mean(-1)  # how much of the deck comes through
    a = np.clip(1 - keep, 0, 1) * inside
    colour = np.clip(zero / np.maximum(a, 1 / 255)[..., None], 0, 255)
    files = {}
    for what, picture, kind in (("back", Image.fromarray(np.clip(back, 0, 255).round().astype("uint8")), "jpg"),
                                ("veil", Image.fromarray(np.dstack([colour, a * 255]).round().astype("uint8"), "RGBA"), "png")):
        key = (what, picture.tobytes())  # shells of the same plastic share theirs
        if key not in SHARED:
            SHARED[key] = f"{name}-{what}.{kind}"
            picture.save(out / SHARED[key], **({"quality": 90} if kind == "jpg" else {"optimize": True}))
        files[what] = SHARED[key]

    maps = concepts / "shells" / "refraction" / "maps"
    settings = json.loads((concepts / "shells" / "refraction" / "settings.json").read_bytes())
    own, t = settings["shells"][name], TUNE
    thick = np.asarray(Image.open(maps / f"{name}-thickness.png"))
    thick = thick[..., 0] if thick.ndim == 3 else thick
    height = G.load_height(maps / f"{name}-height.png", settings["height_png_scale"])
    frosted = np.asarray(Image.open(maps / f"{name}-frost.png").convert("L")) / 255.0
    shift = G.shift_map(height, t["per_slope"], t["most"], t["smooth"], G.by_thickness(thick, t["thin"], t["power"]),
                        G.dimples(frosted, t["cell"], t["dimple"]))
    Image.fromarray(np.ascontiguousarray(shift).astype("uint8"), "RGB").save(out / f"{name}-shift.png", optimize=True)
    bands = pygame.surfarray.array_red(BG.bands((W, H), t["sheen_angle"], width=22, gap=420, soft=0.8, seed=3)).T.astype(np.float64)
    bands[:, : W // 2] *= np.linspace(0, 1, W // 2)[None, :]  # the streaks across the top right
    bands[H // 2:, :] *= np.linspace(1, 0, H - H // 2)[:, None]
    yy, xx = np.mgrid[0:H, 0:W]
    for x0, y0, x1, y1, wide, v in t["streaks"]:  # sharp specular streaks, long and diagonal, top and bottom left
        dx, dy = x1 - x0, y1 - y0
        length = (dx * dx + dy * dy) ** 0.5
        along = ((xx - x0) * dx + (yy - y0) * dy) / length
        across = np.abs((xx - x0) * dy - (yy - y0) * dx) / length
        k = np.clip(1 - across / wide, 0, 1) ** 1.5 * np.clip(np.minimum(along, length - along) / (length * 0.25), 0, 1)
        bands = np.maximum(bands, k * v * (thick > 0))
    lit = G.glints(height, 1.0, t["glint_gain"], np.clip(thick / 255.0 * 1.5, 0, 1))
    sheen = np.clip(bands * t["bands"] + G.facets(frosted, t["cell"]) * t["facets"] + lit * t["glints"], 0, 255)
    sheen *= inside  # no light caught past the shell's edge, where there is no plastic
    grey = lambda m, what: Image.fromarray(np.clip(m, 0, 255).round().astype("uint8"), "L").save(  # noqa: E731
        out / f"{name}-{what}.png", optimize=True)
    grey(sheen, "sheen")
    grey(G.textured(frosted, t["stipple"], t["cell"]), "frost")
    grey(thick, "thickness")
    grey(np.asarray(Image.open(maps / f"{name}-fresnel.png").convert("L")), "fresnel")
    body = float(np.percentile(thick[thick > 0], 75)) / 255 if (thick > 0).any() else 1.0
    ghost = settings["ghost"]
    made = {
        "fresnel": t["fresnel"], "reflect": [t["reflect"]] * 3, "ghost": round(min(1.0, ghost["weight_body"] / body), 4),
        "ghost_offset": ghost["offset_px"], "blur": 2,
        "blur_amount": round(min(1.0, settings["thickness_blur"]["weight_per_unit_height"] * 1.3), 4),
        "haze": round(min(1.0, own["contrast_loss_body"] / body), 4),
        "haze_colour": list(t["light_haze"]) if name.startswith("clear") else None,
        "frost_blur": t["frost_blur"], "frost_haze": t["frost_haze"], "sheen_amount": t["sheen_amount"],
    }
    # the glass's light and shade, not bent, as a picture to lay over the packs while the tape slides: what the
    # glass makes of black and of white behind it gives what it multiplies and adds at each place
    kept = {k: tuple(v) if isinstance(v, list) else v for k, v in made.items()}
    maps_in = {m: pygame.image.load(str(out / f"{name}-{m}.png")) for m in ("shift", "thickness", "fresnel", "frost", "sheen")}
    pane = BG.Glass(shift=maps_in["shift"], thickness=maps_in["thickness"], fresnel_map=maps_in["fresnel"],
                    frost=maps_in["frost"], sheen=maps_in["sheen"], **kept)
    seen = []
    for v in (0, 255):
        flat = pygame.Surface((W, H))
        flat.fill((v, v, v))
        seen.append(pygame.surfarray.array3d(pane.bent(flat)).transpose(1, 0, 2).astype(np.float32))
    times = np.clip((seen[1] - seen[0]) / 255, 0, 1)
    a = np.clip(1 - times.mean(-1), 0, 1) * inside
    colour = np.clip(seen[0] / np.maximum(a, 1 / 255)[..., None], 0, 255)
    light = Image.fromarray(np.dstack([colour, a * 255]).round().astype("uint8"), "RGBA")
    key = ("light", light.tobytes())
    if key not in SHARED:
        SHARED[key] = f"{name}-light.png"
        light.save(out / SHARED[key], optimize=True)
    files["light"] = SHARED[key]
    return files, made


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
