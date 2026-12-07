"""Bake the tape picker's pictures into art/shells/thumbs. PC only: needs pygame.

    python tools/make_thumbs.py

Each shell in art/shells/shells.json is drawn by the app's own Cassette as it sits in the deck, with its own real
label and nothing written on it, then scaled down (tapedeck/thumbs.py). random.png is three of them fanned out, for
the Random tile. The Original tape is not baked: the app draws it (see tapedeck/thumbs.py). Run this again after
make_shells.py changes the shells.
"""

import os
import sys
from pathlib import Path

os.environ.setdefault("SDL_VIDEODRIVER", "dummy")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import pygame  # noqa: E402

from brick_ui.fonts import font  # noqa: E402
from tapedeck import thumbs  # noqa: E402
from tapedeck.cassette import ART, ORIGINAL, Cassette, kinds  # noqa: E402
from tapedeck.ui import UI  # noqa: E402

OUT = ART / "shells" / "thumbs"
FAN = (("red", -12, -30), ("clear", 12, 30), ("navy", 0, 0))  # Random: name, turn in degrees, across; last on top


def fan(pictures, size):
    """Three tapes fanned out on black, each a little smaller than a tile so the turned ones fit."""
    out = pygame.Surface(size)
    w, h = size
    for name, turn, across in FAN:
        small = pygame.transform.smoothscale(pictures[name], (w * 56 // 100, h * 56 // 100))
        turned = pygame.transform.rotozoom(small.convert_alpha(), turn, 1.0)
        out.blit(turned, turned.get_rect(center=(w // 2 + across, h // 2 + 2)))
    return out


def main():
    pygame.display.init()
    pygame.font.init()
    pygame.display.set_mode((1024, 768))
    cassette = Cassette(ART, 1.0)
    deck = pygame.image.load(str(ART / "deck" / "deck.jpg")).convert()
    fonts = (font(32, True), font(21), font(44, True))
    OUT.mkdir(exist_ok=True)
    made = {}
    for name in kinds(ART):
        if name == ORIGINAL:
            continue
        made[name] = thumbs.picture(cassette, deck, name, fonts, UI.fit)
        pygame.image.save(made[name], str(OUT / f"{name}.png"))
    pygame.image.save(fan(made, thumbs.SIZE), str(OUT / "random.png"))
    for gone in set(OUT.glob("*.png")) - {OUT / f"{n}.png" for n in [*made, "random"]}:
        gone.unlink()  # a shell that has gone
    print(f"{len(made) + 1} pictures in {OUT}")


if __name__ == "__main__":
    main()
