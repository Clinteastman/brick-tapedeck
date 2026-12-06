"""brick-ui: a shared pygame UI for TrimUI Brick apps (KNULLI, 1024 x 768, Python 3.12, pygame 2.5).

    from brick_ui import Painter, looks, parts, pictures, style
    look = looks.make("vfd", dimmer=4)
    p = Painter(screen, look)
    p.header("Title")
    parts.list_rows(p, rows, sel)
    p.footer([("a", "Open"), ("b", "Back")])
    p.finish()                     # the look over the frame, colour pictures on top
    pygame.display.flip()

Apps keep a pinned copy of this package (tools/sync.py writes it, with VENDORED.json saying which version).
"""

__version__ = "0.2.0"

from . import dots, fonts, inputs, looks, pacer, parts, pictures, pixelfont, settings, style  # noqa: E402
from .hold import Hold  # noqa: E402
from .keyboard import KeyboardState, draw_keyboard  # noqa: E402
from .painter import Painter  # noqa: E402

__all__ = ["Hold", "KeyboardState", "Painter", "__version__", "dots", "draw_keyboard", "fonts", "inputs", "looks",
           "pacer", "parts", "pictures", "pixelfont", "settings", "style"]
