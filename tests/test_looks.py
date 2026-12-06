"""The Display screen: brick-ui's LOOK, COLOUR and DIMMER, and Tape Deck's TAPE."""

from pathlib import Path

import pygame
import pytest
from brick_ui import looks

from tapedeck.ui import cut

ART = Path(__file__).parent.parent / "art"


@pytest.fixture
def ui(rig):
    from tapedeck.ui import H, UI, W

    pygame.display.init()
    pygame.font.init()
    rig.play("den", "library://album/album0")
    display = pygame.display.set_mode((W, H))
    made = UI(rig.app, display, ART, look=rig.app.look)
    rig.until(lambda: made.eject.ready)
    made.display = display
    made.frame(display)
    return made


def open_display(rig):
    rig.press("start")
    rows = [r[0] for r in rig.app.option_rows()]
    for _ in range(rows.index("Display")):
        rig.press("down")
    rig.press("a")
    assert rig.app.screen == "display"


def to_row(rig, name):
    rows = [r[0] for r in rig.app.display_rows()]
    while rows[rig.app.display_cursor] != name:
        rig.press("down")


def test_the_look_is_kept_with_the_app_and_not_in_the_home_folder(rig):
    assert Path(rig.app.display.file).parent == Path(rig.folder)


def test_the_display_rows_change_the_look_the_tape_and_the_dimmer(rig):
    open_display(rig)
    assert [r[0] for r in rig.app.display_rows()] == ["LOOK", "COLOUR", "DIMMER", "TAPE", "Moving tape", "This app only"]
    to_row(rig, "LOOK")
    rig.press("right")
    assert rig.app.look.name == looks.READY[1]
    to_row(rig, "DIMMER")
    rig.press("left")
    assert rig.app.look.dimmer == looks.DIMMER_TOP - 1
    to_row(rig, "TAPE")
    rig.press("right")
    assert rig.app.tape == "dots"
    rig.press("right")
    assert rig.app.tape == "icon"
    rig.press("right")
    assert rig.app.tape == "real"
    rig.press("left")
    assert rig.app.tape == "icon"
    rig.press("b")
    assert rig.app.screen == "options"


def test_a_strange_tape_setting_is_the_real_tape(rig):
    rig.app.state.set("tape", "cheese")
    assert rig.app.tape == "real"


@pytest.mark.parametrize("name", looks.READY)
@pytest.mark.parametrize("tape", ["real", "dots", "icon"])
def test_every_look_draws_every_tape(rig, ui, name, tape):
    rig.app.look = looks.make(name)
    rig.app.state.set("tape", tape)
    assert ui.frame(ui.display)


def test_the_real_tape_keeps_its_colours_under_another_look(rig, ui):
    rig.app.look = looks.make("vfd")
    ui.frame(ui.display)
    canvas, shown = ui.screen, ui.display
    x, y = 300, 120  # on the tape's label
    assert canvas.get_at((x, y))[:3] == shown.get_at((x, y))[:3]
    x, y = 60, 650  # the readouts are in the look
    assert canvas.get_at((x, y))[:3] != shown.get_at((x, y))[:3] or canvas.get_at((x, y))[:3] == (0, 0, 0)


def test_plain_at_full_light_draws_straight_onto_the_display(rig, ui):
    rig.app.look = looks.make("plain")
    ui.frame(ui.display)
    assert ui.screen is ui.display


def test_the_dimmer_dims_the_real_tape_as_well(rig, ui):
    bright = ui.display.get_at((300, 120))[:3]
    rig.app.look = looks.make("plain", dimmer=1)
    ui.frame(ui.display)
    dim = ui.display.get_at((300, 120))[:3]
    assert sum(dim) < sum(bright) * 0.7


def test_the_tape_only_moves_when_it_is_the_real_one(rig, ui):
    rig.app.state.set("tape", "dots")
    rig.press("b")
    ui.frame(ui.display)
    assert ui.eject.kind is None


def test_cut_leaves_the_parts_round_a_hole():
    parts = cut(pygame.Rect(0, 0, 100, 100), pygame.Rect(10, 0, 80, 30))
    assert sum(r.w * r.h for r in parts) == 100 * 100 - 80 * 30
    assert cut(pygame.Rect(0, 0, 10, 10), None) == [pygame.Rect(0, 0, 10, 10)]
