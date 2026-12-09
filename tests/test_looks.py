"""The Screen and Tape sections: brick-ui's LOOK, COLOUR and DIMMER, and Tape Deck's TAPE."""

from pathlib import Path

import pygame
import pytest
from brick_ui import looks

from tapedeck.ui import cut
from test_sections import open_section, to_row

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


def test_the_look_is_kept_with_the_app_and_not_in_the_home_folder(rig):
    assert Path(rig.app.display.file).parent == Path(rig.folder)


def test_the_section_rows_change_the_look_the_tape_and_the_dimmer(rig):
    open_section(rig, "screen")
    to_row(rig, "LOOK")
    rig.press("right")
    assert rig.app.look.name == looks.READY[1]
    to_row(rig, "DIMMER")
    rig.press("left")
    assert rig.app.look.dimmer == looks.DIMMER_TOP - 1
    rig.press("b", "b")
    open_section(rig, "tape")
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
    ui._sig = None  # all of it, even where the look is the one already shown
    assert ui.frame(ui.display) is True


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


@pytest.mark.parametrize("name,dimmer", [("vfd", None), ("dotmatrix", None), ("plain", 1)])
def test_a_partial_frame_on_the_cpu_path_matches_a_whole_one(rig, ui, name, dimmer):
    rig.app.look = looks.make(name) if dimmer is None else looks.make(name, dimmer=dimmer)
    ui._sig = None
    assert ui.frame(ui.display) is True
    places = [pygame.Rect(300, 120, 40, 30), pygame.Rect(40, 640, 60, 20)]  # on the tape's label, in the readouts
    for place, colour in zip(places, [(200, 30, 30), (30, 200, 90)]):
        ui.screen.fill(colour, place)
    assert ui._finish(ui.display, places) == places
    partial = pygame.image.tobytes(ui.display, "RGB")
    ui.look.changed()
    ui._finish(ui.display, True)
    assert pygame.image.tobytes(ui.display, "RGB") == partial
    assert ui.display.get_at((310, 130))[:3] != ui.display.get_at((10, 10))[:3]  # the new colour shows


def test_a_partial_frame_keeps_the_pictures_on_top_as_they_were_elsewhere(rig, ui):
    rig.app.look = looks.make("vfd")
    ui._sig = None
    ui.frame(ui.display)
    before = ui.display.get_at((420, 200))[:3]  # on the tape, away from the place that changes
    ui._finish(ui.display, [pygame.Rect(40, 640, 60, 20)])
    assert ui.display.get_at((420, 200))[:3] == before


def test_tiles_cover_the_rect_once():
    from tapedeck.ui import tiles

    parts = tiles(pygame.Rect(10, 20, 300, 130))
    assert sum(r.w * r.h for r in parts) == 300 * 130
    assert pygame.Rect(parts[0]).unionall(parts) == pygame.Rect(10, 20, 300, 130)


def test_cut_leaves_the_parts_round_a_hole():
    parts = cut(pygame.Rect(0, 0, 100, 100), pygame.Rect(10, 0, 80, 30))
    assert sum(r.w * r.h for r in parts) == 100 * 100 - 80 * 30
    assert cut(pygame.Rect(0, 0, 10, 10), None) == [pygame.Rect(0, 0, 10, 10)]


@pytest.fixture
def gpu(rig):
    """Tape Deck on brick-ui's GPU path (SDL's own renderer stands in for the Brick's GPU)."""
    from brick_ui.screen import Screen

    from tapedeck import pixels
    from tapedeck.ui import UI

    pygame.display.quit()  # no display mode, as on the Brick
    pygame.font.init()
    screen = Screen.open(mode="gpu", fullscreen=False, title="test")
    pixels.FRAME = screen.surface
    made = None
    try:
        rig.play("den", "library://album/album0")
        made = UI(rig.app, screen.surface, ART, look=rig.app.look)
        rig.until(lambda: made.eject.ready)
        made.show(screen)
        yield made, screen
    finally:
        if made is not None:
            made.cassette.close()  # its pictures made in the background, before the screen goes
        pixels.FRAME = None
        screen.close()
        pygame.display.quit()


def test_pictures_load_with_no_display_mode_on_the_gpu_path(gpu):
    ui, screen = gpu
    assert pygame.display.get_surface() is None
    assert ui.eject.ready and ui.cassette


@pytest.mark.parametrize("name", looks.READY)
@pytest.mark.parametrize("tape", ["real", "dots", "icon"])
def test_every_look_and_tape_shows_on_the_gpu_path(rig, gpu, name, tape):
    ui, screen = gpu
    rig.app.look = looks.make(name)
    rig.app.state.set("tape", tape)
    ui._sig = None  # all of it, even where the look is the one already shown
    assert ui.show(screen) is True
    assert not ui.p.over and not ui.p.kept  # all of it went to the screen


def test_on_the_gpu_path_the_frame_stays_as_drawn_and_the_real_tape_goes_on_top(rig, gpu):
    ui, screen = gpu
    rig.app.look = looks.make("vfd")
    ui.show(screen)
    x, y = 300, 120  # on the tape's label
    drawn = screen.surface.get_at((x, y))[:3]
    assert screen.grab().get_at((x, y))[:3] == drawn  # the look did not touch it
    x, y = 60, 650  # the readouts are in the look
    assert screen.grab().get_at((x, y))[:3] != screen.surface.get_at((x, y))[:3] or drawn == (0, 0, 0)
    assert ui._tops and all(see for _r, see, _s in ui._tops)


def test_plain_at_full_light_puts_nothing_on_top_on_the_gpu_path(rig, gpu):
    ui, screen = gpu
    rig.app.look = looks.make("plain")
    ui._sig = None
    ui.show(screen)
    assert ui._tops == []


def test_plain_dims_the_real_tape_on_the_gpu_path(rig, gpu):
    ui, screen = gpu
    x, y = 300, 120  # on the tape's label
    bright = screen.grab().get_at((x, y))[:3]
    rig.app.look = looks.make("plain", dimmer=1)
    ui.show(screen)
    dim = screen.grab().get_at((x, y))[:3]
    assert sum(dim) < sum(bright) * 0.7


def test_only_the_parts_of_the_tape_that_changed_are_painted_again(rig, gpu):
    ui, screen = gpu
    rig.app.look = looks.make("vfd")
    ui.show(screen)
    first = {tuple(r): surf for r, _see, surf in ui._tops}
    ui._on_top(screen, [pygame.Rect(0, 700, 10, 10)])
    assert all(surf is first[tuple(r)] for r, _see, surf in ui._tops)
    ui.screen.fill((200, 30, 30), (300, 120, 10, 10))
    changed = pygame.Rect(300, 120, 10, 10)
    ui._on_top(screen, [changed])
    assert all(surf is first[tuple(r)] for r, _see, surf in ui._tops)  # changed where they are
    rect, _see, surf = next(t for t in ui._tops if t[0].collidepoint(300, 120))
    assert surf.get_at((300 - rect.x, 120 - rect.y))[:3] == ui.screen.get_at((300, 120))[:3]
    ui.p.over.clear()


def test_a_changed_part_of_the_tape_updates_its_texture_in_place(rig, gpu):
    ui, screen = gpu
    rig.app.look = looks.make("vfd")
    ui._sig = None
    ui.show(screen)
    rect, _see, surf = next(t for t in ui._tops if t[0].collidepoint(300, 120))
    texture = screen.texture_of(surf)
    changed = pygame.Rect(300, 120, 10, 10)
    ui.screen.fill((200, 30, 30), changed)
    ui._on_top(screen, [changed])
    screen.compose(ui.p, changed=[changed])
    assert screen.texture_of(surf) is texture  # the same texture, not a new one
    assert screen.grab().get_at((305, 125))[:3] == (200, 30, 30)


def test_the_dimmer_dims_the_tape_on_top(rig, gpu):
    ui, screen = gpu
    rig.app.look = looks.make("vfd")
    ui.show(screen)
    def at(x, y):
        rect, _see, surf = next(t for t in ui._tops if t[0].collidepoint(x, y))
        return surf.get_at((x - rect.x, y - rect.y))[:3]

    bright = at(300, 120)
    rig.app.look = looks.make("vfd", dimmer=1)
    ui.show(screen)
    dim = at(300, 120)
    assert sum(dim) < sum(bright) * 0.7


def test_ready_needs_no_display_mode():
    from tapedeck import pixels

    pygame.display.quit()
    pygame.display.init()  # on, with no display mode
    pixels.FRAME = pygame.Surface((4, 4), pygame.SRCALPHA, 32)
    try:
        solid = pixels.ready(pygame.Surface((2, 2), pygame.SRCALPHA, 32), alpha=False)
        assert solid.get_at((0, 0))[3] == 255
        assert pixels.ready(pygame.Surface((2, 2), pygame.SRCALPHA, 32)).get_at((0, 0))[3] == 0
    finally:
        pixels.FRAME = None


def test_in_dot_matrix_only_the_chosen_row_is_inverse(rig, ui):
    """The canvas is cleared through the Painter, so a row chosen in an earlier frame is not still marked."""
    rig.app.look = looks.make("dotmatrix")
    rig.press("x")
    for _ in range(3):
        rig.press("down")
        ui.frame(ui.display)
        rig.press("up")
        ui.frame(ui.display)
    assert len(ui.p._marks) == 1
    moved = pygame.image.tobytes(ui.display, "RGB")
    ui._sig = None
    ui.frame(ui.display)
    assert pygame.image.tobytes(ui.display, "RGB") == moved  # the same as drawn afresh


@pytest.mark.parametrize("name", ["plain", "dotmatrix"])
def test_wrapped_lines_fit_in_each_look(rig, ui, name):
    from brick_ui import pixelfont

    rig.app.look = looks.make(name)
    ui.frame(ui.display)
    text = "The page closes when you leave this screen. Use it on your own wifi only, and keep it to yourself."
    for size, width in ((2, 560), (3, 896)):
        lines = ui.wrap(text, size, width)
        assert " ".join(lines) == text
        assert all(pixelfont.width(line, size, ui.p.look.snap) <= width for line in lines)
