"""Makes the README's pictures in docs/ with the pretend server: every screen, every shell, each look, the clip.

Opens no window and plays nothing. Needs Pillow as well as pygame. Run from the repo:

    python tools/docs_pictures.py            # everything
    python tools/docs_pictures.py clip       # only docs/demo.webp

Screens of words are PNG; screens with the tape on are WebP, to keep them small.
"""

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import pygame  # noqa: E402
from PIL import Image, ImageDraw, ImageFont  # noqa: E402
from shots import ROOT, Lights, Session  # noqa: E402

from brick_ui import looks  # noqa: E402
from tapedeck.app import SHELLS, TAPES  # noqa: E402
from tapedeck.cassette import ORIGINAL  # noqa: E402
from tapedeck.extras import Extras  # noqa: E402

DOCS = ROOT / "docs"
FONT = ROOT / "art" / "fonts"
SOLID, SEE_THROUGH = "black", "smoked-band"  # the same paper strip, on a solid shell and a see-through one
HERO = "smoked-label"  # see-through, with the big artwork label
STICKER_SHELL = "clear-band"
QUALITY = 82  # WebP


class Quiet:
    """Stands in for the key sounds, the Brick's player and the like: every call does nothing."""

    def __init__(self, **known):
        self.__dict__.update(known)

    def __getattr__(self, _name):
        return lambda *a, **k: None


def picture(display):
    return Image.frombytes("RGB", display.get_size(), pygame.image.tobytes(display, "RGB"))


def save_png(image, name):
    """Words on black: a palette of 256 is enough and keeps them small."""
    path = DOCS / f"{name}.png"
    path.parent.mkdir(parents=True, exist_ok=True)
    image.quantize(256, dither=Image.Dither.NONE).save(path, optimize=True)
    print(path.relative_to(ROOT), path.stat().st_size // 1024, "KB")


def save_webp(image, name, quality=QUALITY):
    path = DOCS / f"{name}.webp"
    path.parent.mkdir(parents=True, exist_ok=True)
    image.save(path, quality=quality, method=6)
    print(path.relative_to(ROOT), path.stat().st_size // 1024, "KB")


def font(size):
    for name in ("arialbd.ttf", "DejaVuSans-Bold.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            pass
    return ImageFont.load_default()


def board(pictures, cols, width, gap=16, caption=30):
    """Pictures side by side in rows of `cols`, each `width` wide, with its name under it."""
    scaled = [(im.resize((width, round(width * im.height / im.width)), Image.LANCZOS), name) for im, name in pictures]
    tall = max(im.height for im, _ in scaled)
    rows = -(-len(scaled) // cols)
    out = Image.new("RGB", (gap + cols * (width + gap), gap + rows * (tall + caption + gap)), (18, 18, 18))
    draw, words = ImageDraw.Draw(out), font(caption * 6 // 10)
    for n, (im, name) in enumerate(scaled):
        x, y = gap + n % cols * (width + gap), gap + n // cols * (tall + caption + gap)
        out.paste(im, (x, y))
        draw.text((x + width // 2, y + tall + caption // 2 + 2), name, fill=(225, 225, 225), font=words, anchor="mm")
    return out


def started(seconds=4):
    """A session with an album playing on the Den, at the pace of a real song."""
    s = Session(DOCS, speed=1)
    s.run(1)
    with s.server._lock:
        s.server._play_media({"queue_id": "den", "media": "library://album/album1"})
    s.run(seconds)
    return s


def set_look(s, name):
    s.app.display.set("look", name)  # as the LOOK row does
    s.app.look = s.app.display.apply(s.app.look)


def grab(s, wait=0.4):
    s.run(wait)
    return picture(s.display)


def tapes():
    """Each shell, its own picture and all on one board; solid and see-through; the two stickers; the TAPE styles."""
    s = started()
    s.app.state.set("sticker", "real")  # each shell as it came: a strip shell shows its strip, written on by hand
    shells = {}
    for n, (key, name) in enumerate((k, v) for k, v in SHELLS.items() if k != ORIGINAL):
        s.app.state.set("shell", key)
        shells[key] = grab(s, 1.0)
        save_webp(shells[key].resize((640, 480), Image.LANCZOS), f"shells/{n + 1:02d}-{key}")
    crop = (0, 0, 1024, 600)  # the tape, without the words below it
    save_webp(board([(shells[k].crop(crop), SHELLS[k]) for k in shells], 4, 300), "shells", 80)
    save_webp(board([(shells[SOLID].crop(crop), "Solid"), (shells[SEE_THROUGH].crop(crop), "See-through")], 2, 480),
              "solid-and-see-through")
    s.app.state.set("shell", STICKER_SHELL)
    stickers = []
    for sticker, name in (("art", "STICKER: Artwork"), ("real", "STICKER: Real label")):
        s.app.state.set("sticker", sticker)
        stickers.append((grab(s, 1.0).crop(crop), name))
    save_webp(board(stickers, 2, 480), "stickers")
    s.app.state.set("sticker", "art")
    s.app.state.set("shell", HERO)
    save_webp(grab(s, 1.0), "playing")
    styles = []
    for key, name in TAPES.items():
        s.app.state.set("tape", key)
        styles.append((grab(s, 1.0), f"TAPE: {name}"))
    save_webp(board(styles, 3, 400), "tape-styles")
    s.app.state.set("tape", "real")
    s.press("logo")
    save_webp(grab(s, 5), "liked")
    s.close()


def screen_looks():
    """The three looks: the deck drawn in dots, and the Options page."""
    s = started()
    s.app.state.set("tape", "dots")
    s.app.leds = Lights()
    shown = []
    for name in looks.READY:
        set_look(s, name)
        title = looks.LOOKS[name].title
        s.app.show("deck")
        deck = grab(s, 0.8)
        s.app.show("options")
        shown += [(deck, f"{title}: now playing"), (grab(s), f"{title}: Options")]
        save_png(deck, f"look-{name}")  # far smaller than WebP: dots on one colour
    save_webp(board(shown[0::2] + shown[1::2], 3, 400), "looks")
    set_look(s, "plain")
    s.close()


def screens():
    """Every other screen, in the plain look."""
    s = started()
    s.app.state.set("shell", HERO)
    s.press("b")
    s.run(2)  # the tape comes out first
    save_png(grab(s), "recent")
    s.press("r1", "r1", "down")
    save_png(grab(s, 0.6), "radio")
    s.press("r1", "down", "a")
    save_png(grab(s, 0.6), "album")
    s.press("down", "down", "down", "select")
    save_png(grab(s), "song-menu")
    s.press("b", "b", "select", "down", "down", "down", "a")
    save_png(grab(s), "sort")
    s.press("b", "a", "select")
    s.press("b", "r1")
    s.run(1)
    if s.app.shelf.depth == 1:
        s.press("a")
        s.run(1)
    s.press("down", "down")
    save_png(grab(s), "artist")
    s.press("b", "r1", "r1")
    s.run(0.6)
    s.press("down", "down")
    save_png(grab(s), "queue")
    s.press("select")
    save_png(grab(s), "queue-menu")
    s.press("b", "y")
    for ch in "song":
        s.app.search.type(ch)
    save_png(grab(s), "search")
    s.press("start")
    save_png(grab(s, 0.6), "results")
    s.press("b", "b", "b")
    s.app.show("deck")

    s.app.leds = Lights()
    s.app.sounds = Quiet()
    s.app.local = Quiet(installed=True, on=False, client_id="brick", output="usb", ducked=None,
                        outputs=[("usb", "USB-C Audio Adapter")], output_here=lambda: True, text=lambda: "")
    s.app.extras = Extras(s.temp.name, machine=lambda: "aarch64")
    s.press("start")
    save_png(grab(s), "options")
    for n, section in enumerate(("music", "tape", "screen")):
        s.app.option_cursor = n
        s.press("a")
        save_png(grab(s), section)
        if section == "tape":
            s.press("down", "a")
            s.press("right", "right", "down")
            save_png(grab(s), "pick-a-tape")
            s.press("b")
        s.press("b")
    s.app.show("extras")
    s.press("down")
    save_png(grab(s), "extras")
    s.app.extras = s.app.local = s.app.sounds = None
    s.app.show("deck")
    s.app.open_setup()
    save_png(grab(s), "settings")
    s.press("b")

    s.app.local = Quiet(installed=True, on=True, client_id="brick", output="", outputs=[], ducked=None,
                        output_here=lambda: False,
                        text=lambda: "Pairing code 123456. Type it into Music Assistant.")
    s.press("x", "up", "up", "up")
    save_png(grab(s), "speakers")
    s.app.local = None
    s.press("down", "y")  # move the music to the Kitchen display
    save_png(grab(s), "move")
    s.press("b", "b")
    s.close()


def clip():
    """docs/demo.webp: it plays, winds on, goes to the next song (the tape out and the next one in), and pauses."""
    s = Session(DOCS, speed=1)
    # Random shell, as out of the box, with the shell each song gets picked here to show two kinds; each shell's
    # own label, so the second song is written by hand on the metal one's strip
    s.app._shells.update({"Song number 2|Motorway Choir|Small Hours": "red",
                          "Song number 10|Copper Finch|Small Hours": "metal-figure8"})
    s.app.state.set("sticker", "real")
    s.run(1)
    with s.server._lock:
        s.server._play_media({"queue_id": "den", "media": "library://album/album1"})
    s.run(3)
    steps = [(2.0, None), (1.0, "right"), (0.6, "right"), (1.6, None), (4.0, "r1"), (1.5, None), (1.2, "a")]
    rate, frames = 15, []
    for seconds, button in steps:
        if button:
            s.app.press(button)
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            s.run(1 / rate)
            frames.append(picture(s.display).resize((512, 384), Image.LANCZOS))
    path = DOCS / "demo.webp"
    frames[0].save(path, save_all=True, append_images=frames[1:], duration=1000 // rate, loop=0, quality=60, method=6)
    print(path.relative_to(ROOT), len(frames), "frames", path.stat().st_size // 1024, "KB")
    s.close()


def main(which):
    pygame.display.init()
    pygame.font.init()
    jobs = {"tapes": tapes, "looks": screen_looks, "screens": screens, "clip": clip}
    for name in which or jobs:
        jobs[name]()


if __name__ == "__main__":
    main(sys.argv[1:])
