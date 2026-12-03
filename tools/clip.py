"""Records shots/reels.gif: play, wind on, skip, pause. Pretend server, no window, no sound."""

import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import pygame
from PIL import Image
from shots import ROOT, Session

STEPS = [(2.5, None), (1.0, "right"), (0.6, "right"), (2.0, None), (1.2, "r1"), (2.0, None), (1.2, "a")]
RATE = 15


def main():
    out = ROOT / "shots"
    out.mkdir(exist_ok=True)
    pygame.display.init()
    pygame.font.init()
    s = Session(out)
    s.server.speed = 1
    s.run(1)
    s.server._play_media({"queue_id": "den", "media": "library://album/album1"})
    s.run(1.5)
    frames = []
    for seconds, button in STEPS:
        if button:
            s.app.press(button)
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            s.run(1 / RATE)
            raw = pygame.image.tobytes(s.ui.screen, "RGB")
            frames.append(Image.frombytes("RGB", (1024, 768), raw).resize((512, 384)).quantize(96))
    frames[0].save(out / "reels.gif", save_all=True, append_images=frames[1:], duration=1000 // RATE, loop=0)
    s.close()


if __name__ == "__main__":
    main()
