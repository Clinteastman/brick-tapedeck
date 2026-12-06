"""brick-ui: a shared pygame UI for TrimUI Brick apps (KNULLI, 1024 x 768, Python 3.12, pygame 2.5).

    from brick_ui import Painter, looks, parts, pictures, style
    look = looks.make("vfd", dimmer=4)
    p = Painter(screen, look)
    p.header("Title")
    parts.list_rows(p, rows, sel)
    p.footer([("a", "Open"), ("b", "Back")])
    p.finish()                     # the look over the frame, colour pictures on top
    pygame.display.flip()

Or let Screen pick the GPU (SDL renderer) and fall back to software by itself:

    from brick_ui.screen import Screen
    scr = Screen.open()
    p = Painter(scr.surface, look)
    ...
    scr.show(p)

Apps keep a pinned copy of this package (tools/sync.py writes it, with VENDORED.json saying which version).
"""

__version__ = "0.4.3"

from . import dots, fonts, glass, inputs, live, looks, ontop, pacer, parts, pictures, pixelfont, screen  # noqa: E402
from . import settings, style  # noqa: E402
from .hold import Hold  # noqa: E402
from .keyboard import KeyboardState, draw_keyboard  # noqa: E402
from .live import LivePicture  # noqa: E402
from .painter import Painter  # noqa: E402

__all__ = ["Hold", "KeyboardState", "LivePicture", "Painter", "__version__", "dots", "draw_keyboard", "fonts", "glass",
           "inputs", "live", "looks", "ontop", "pacer", "parts", "pictures", "pixelfont", "screen", "settings", "style"]
