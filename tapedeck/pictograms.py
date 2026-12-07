"""Tape Deck's own line pictures for the Options page, added to brick-ui's set with @picture (see brick_ui.pictures).

Drawn in -1..1 like brick-ui's: white lines, one part in the tile's colour, still when off, moving with t when on.
"""

import math

from brick_ui.pictures import arc, picture


@picture("speaker")  # Music: a speaker, its cone and the sound going out of it
def _speaker(pen, data):
    pen.box(-.95, -.8, .05, .8)
    pen.ring(-.45, .22, .36)
    pen.ring(-.45, .22, .12, pen.tint)
    pen.ring(-.45, -.46, .14, pen.soft, 2)
    beat = (pen.t * 1.2) % 1.0 if pen.on else .5
    for i, r in enumerate((.32, .58, .84)):
        lit = pen.on and abs(beat * 3 - i - .5) < .5
        pen.line(arc(.05, 0, r, r, -42, 42, 10), pen.tint if lit or not pen.on and i == 0 else pen.soft, 3)


@picture("cassette")  # Tape: a cassette, its hubs turning in the window
def _cassette(pen, data):
    pen.box(-1, -.66, 1, .66)
    pen.box(-.8, -.5, .8, .2, pen.soft, 2)
    pen.box(-.36, -.24, .36, .06, pen.soft, 2)
    for x in (-.52, .52):
        pen.ring(x, -.09, .17, pen.tint)
        for a in (0, 120, 240):
            pen.spoke(x, -.09, .05, .16, a - pen.t * 120, pen.tint, 2)
    pen.line([(-.62, .66), (-.48, .36), (.48, .36), (.62, .66)])
    for x in (-.28, .28):
        pen.ring(x, .52, .05, pen.soft, 2)


@picture("screen")  # Screen: a screen with its light turned up and down
def _screen(pen, data):
    pen.box(-.95, -.7, .95, .5)
    pen.line([(-.3, .5), (-.4, .78)], pen.soft, 2)
    pen.line([(.3, .5), (.4, .78)], pen.soft, 2)
    pen.line([(-.55, .8), (.55, .8)])
    level = .5 + .5 * math.sin(pen.t * 1.4) if pen.on else .6
    for i in range(6):
        x = -.7 + i * .25
        h = .15 + .12 * i
        lit = i < 1 + round(level * 5)
        pen.fill(x, .3 - h, .14, h, pen.tint if lit else None, 0 if lit else 2)


@picture("link")  # Server: a server box, and the signal reaching it from the Brick
def _link(pen, data):
    for i, y in enumerate((-.62, -.22, .18)):
        pen.box(.12, y, 1, y + .3)
        pen.ring(.82, y + .15, .04, pen.tint if pen.on and int(pen.t * 3) % 3 == i else pen.soft, 0)
        pen.line([(.27, y + .15), (.6, y + .15)], pen.soft, 2)
    wave = (pen.t * 1.5) % 1.0 if pen.on else .99
    for i, r in enumerate((.3, .55, .8)):
        lit = not pen.on or wave * 3 > i
        pen.line(arc(-.5, .7, r, r, 225, 315, 10), pen.tint if lit else pen.soft, 3)
    pen.ring(-.5, .7, .07, pen.tint, 0)
