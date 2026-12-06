from pathlib import Path

import pygame
import pytest

from tapedeck import eject
from tapedeck.eject import AT, DROP, FADE, IN, LAY, OUT, POP, PRESS, SIZE, SLIDE, SPRUNG, WAIT, Eject, place, stance

ART = Path(__file__).parent.parent / "art"


def test_a_tape_that_is_in_is_just_where_the_screen_has_it():
    top, size = place(SIZE[1], 0)
    bottom, _ = place(0, 0)
    assert (round(top), round(bottom)) == (AT[1], AT[1] + SIZE[1]) and size == 1


def test_tipping_brings_the_top_towards_you_and_leaves_the_bottom_where_it_is():
    assert place(0, 1) == place(0, 0)
    assert place(SIZE[1], 1)[1] > place(SIZE[1] / 2, 1)[1] > 1


def test_it_pops_up_waits_then_slides_out_of_sight():
    assert stance(OUT, 0) == (0, 0, 0)
    pops = [stance(OUT, POP * k / 40) for k in range(40)]
    assert 1.02 < max(p[0] for p in pops) < 1.4  # past where it stops, like a spring
    assert all(p[0] >= 0 for p in pops)
    assert stance(OUT, POP + WAIT / 2) == (1, SPRUNG, 0)
    out = stance(OUT, POP + WAIT + SLIDE - 0.001)
    assert place(out[1], out[0])[0] < 10  # its bottom edge is nearly off the top
    assert stance(OUT, POP + WAIT + SLIDE) is None


def test_it_goes_in_bottom_edge_first_then_lays_back_and_is_pressed_home():
    assert stance(IN, 0)[1] == eject.CLEAR and stance(IN, DROP - 0.0001)[1] < 1
    landed, laid = stance(IN, DROP), stance(IN, DROP + LAY - 0.0001)
    assert landed[0] > 1 and landed[1] == 0 and laid[0] < 0.01
    assert stance(IN, DROP + LAY)[2] < 0.01 and stance(IN, DROP + LAY + PRESS / 2)[2] > 0.5
    assert stance(IN, DROP + LAY + PRESS) is None


@pytest.fixture
def ui(rig):
    from tapedeck.ui import H, UI, W

    pygame.display.init()
    pygame.font.init()
    rig.play("den", "library://album/album0")
    made = UI(rig.app, pygame.display.set_mode((W, H)), ART)
    rig.until(lambda: made.eject.ready)
    made.now = [100.0]
    made._clock = lambda: made.now[0]
    made.draw()
    return made


def press(rig, ui, button):
    rig.press(button)
    return ui.draw()


def picture(ui):
    return pygame.image.tobytes(ui.screen, "RGB")


def label(ui):
    """The top of the tape, where nothing turns."""
    return pygame.image.tobytes(ui.screen.subsurface((80, 60, 860, 130)), "RGB")


def foot(ui):
    return pygame.image.tobytes(ui.screen.subsurface((0, 700, 1024, 68)), "RGB")


def listed(rig, ui):
    """Out to the list, with the fade over."""
    press(rig, ui, "b")
    ui.now[0] += 2
    ui.draw()
    ui.now[0] += 2
    ui.draw()
    assert ui.eject.kind is None and not ui._old


def test_choosing_takes_the_tape_out_then_shows_the_list(rig, ui):
    assert press(rig, ui, "b") == [eject.AREA] and ui.eject.kind == OUT
    ui.now[0] += 0.3
    assert ui.draw() == [eject.AREA]
    ui.now[0] += 1
    assert ui.draw() is True and ui.eject.kind is None
    deck = picture(ui)
    ui.now[0] += FADE / 2
    ui.draw()
    half = picture(ui)
    ui.now[0] += FADE
    ui.draw()
    rig.app.state.set("tape_moves", False)
    ui._sig = None
    ui.draw()
    assert deck != half != picture(ui)  # the deck fades into the list


def test_the_list_fades_into_the_deck_before_the_tape_goes_in(rig, ui):
    listed(rig, ui)
    before = picture(ui)
    press(rig, ui, "start")
    assert picture(ui) == before
    ui.now[0] += FADE / 2
    ui.draw()
    assert picture(ui) != before and ui.eject.kind == IN
    ui.now[0] += FADE
    assert ui.draw() is True
    assert not ui._old and ui.eject.kind == IN


def test_a_press_ends_a_fade(rig, ui):
    press(rig, ui, "b")
    ui.now[0] += 1
    ui.draw()
    assert ui._old
    rig.press("down")
    ui.draw()
    assert not ui._old


def test_coming_back_puts_it_in_and_ends_on_the_usual_picture(rig, ui):
    rig.app.state.set("tape_moves", False)
    still = picture(ui)
    press(rig, ui, "b")
    press(rig, ui, "start")
    rig.app.state.set("tape_moves", True)
    listed(rig, ui)
    press(rig, ui, "start")
    assert ui.eject.kind == IN
    ui.now[0] += 0.2
    assert ui.draw() is not False and picture(ui) != still
    ui.now[0] += 2
    ui.draw()  # the fade
    ui.draw()  # the tape
    assert ui.eject.kind is None
    ended = label(ui)
    ui._sig = None
    ui.draw()
    assert label(ui) == ended


def test_any_press_ends_it(rig, ui):
    press(rig, ui, "b")
    ui.now[0] += 0.1
    rig.press("down")
    assert ui.draw() is True and ui.eject.kind is None


def test_it_can_be_turned_off_and_other_screens_do_not_do_it(rig, ui):
    press(rig, ui, "x")
    assert ui.eject.kind is None
    press(rig, ui, "x")
    assert ui.eject.kind is None
    rig.press("start")
    rows = [r[0] for r in rig.app.option_rows()]
    for _ in range(rows.index("Display")):
        rig.press("down")
    rig.press("a")
    assert rig.app.screen == "display"
    rows = [r[0] for r in rig.app.display_rows()]
    for _ in range(rows.index("Moving tape")):
        rig.press("down")
    rig.press("a")
    assert dict((r[0], r[1]) for r in rig.app.display_rows())["Moving tape"] == "Off" and rig.app.state.get("tape_moves") is False
    rig.press("b")
    assert rig.app.screen == "options"
    press(rig, ui, "b")
    press(rig, ui, "b")
    assert rig.app.screen == "shelf" and ui.eject.kind is None


def test_without_its_pictures_nothing_moves(tmp_path):
    e = Eject(tmp_path)
    e.start(OUT, 0.0)
    assert not e.ready and e.kind is None


def test_the_tape_has_holes_for_the_sprockets(ui):
    whole = ui.cassette.whole(0.5)
    x, y = 292, 264
    assert whole.get_at((x, y)).a < 120 and whole.get_at((x + 44, y)).a == 255
    assert [at for _, at in ui.cassette.sprockets()] == [(292, 264), (700, 264)]


def test_another_screen_coming_up_by_itself_ends_it(rig, ui):
    listed(rig, ui)
    press(rig, ui, "start")
    assert ui.eject.kind == IN
    rig.app.show("players")
    assert ui.draw() is True and ui.eject.kind is None


def test_a_message_is_not_hidden_behind_the_tape(rig, ui):
    listed(rig, ui)
    press(rig, ui, "start")
    ui.now[0] += 0.5
    ui.draw()
    without = picture(ui)
    rig.deck.say("Hello.")
    ui.draw()
    assert picture(ui) != without and ui.screen.get_at((500, 14))[:3] == (0, 0, 0)  # inside the message box


def test_the_deck_itself_never_moves(rig, ui):
    """Away from the tape and its shade, every frame has the same deck in the same place."""
    press(rig, ui, "b")
    corners = []
    for at in (0.5, 0.6, 0.7, 0.78):
        ui.now[0] = 100.0 + at
        ui.draw()
        corners.append([ui.screen.get_at((x, 590))[:3] for x in range(0, 1024, 16)])
    assert corners[0] == corners[1] == corners[2] == corners[3]


def test_a_press_in_a_fade_goes_straight_there(rig, ui):
    ui.now[0] += 0.1
    ui.draw()
    deck = foot(ui)
    listed(rig, ui)
    press(rig, ui, "start")
    ui.now[0] += FADE / 2
    ui.draw()
    assert press(rig, ui, "b") is True and ui.eject.kind is None and not ui._old
    shelf = foot(ui)
    ui._sig = None
    ui.draw()
    assert foot(ui) == shelf != deck  # nothing left over at the bottom


@pytest.mark.parametrize("kind", [OUT, IN])
def test_a_menu_ends_it(rig, ui, kind):
    if kind == IN:
        listed(rig, ui)
        press(rig, ui, "start")
        ui.now[0] += FADE + 0.1
        ui.draw()
    else:
        press(rig, ui, "b")
    assert ui.eject.kind == kind
    ui.app.menu = object()
    ui._moving_tape(ui.now[0])
    ui.app.menu = None
    assert ui.eject.kind is None and not ui._old


def test_a_question_ends_it(rig, ui):
    press(rig, ui, "b")
    rig.deck.confirm = object()
    ui._moving_tape(ui.now[0])
    rig.deck.confirm = None
    assert ui.eject.kind is None


def test_a_banner_ends_it(rig, ui, monkeypatch):
    press(rig, ui, "b")
    monkeypatch.setattr(ui, "_banner", lambda: "No connection")
    ui._moving_tape(ui.now[0])
    assert ui.eject.kind is None


def test_a_message_shows_in_the_fade_and_on_the_way_out(rig, ui):
    rig.deck.say("Hello.")
    press(rig, ui, "b")
    assert ui.eject.kind == OUT and ui.screen.get_at((500, 14))[:3] == (0, 0, 0)  # inside the message box
    rig.deck.toast = ""
    ui.now[0] += 2
    ui.draw()
    ui.now[0] += 2
    ui.draw()
    press(rig, ui, "start")
    ui.now[0] += FADE / 2
    ui.draw()
    without = pygame.image.tobytes(ui._new, "RGB")
    rig.deck.say("Hello.")
    ui.draw()
    assert ui._old and pygame.image.tobytes(ui._new, "RGB") != without
    assert ui._new.get_at((500, 14))[:3] == (0, 0, 0)


def test_without_its_pictures_the_screens_just_change(rig, ui, tmp_path):
    ui.eject = Eject(tmp_path)
    press(rig, ui, "b")
    assert rig.app.screen == "shelf" and ui.eject.kind is None and not ui._old
    press(rig, ui, "start")
    assert rig.app.screen == "deck" and ui.eject.kind is None and not ui._old


def test_every_moment_has_a_real_place():
    for kind in (OUT, IN):
        for at in (0.0, POP, POP + WAIT, 0.36, DROP, DROP + PRESS):
            assert all(isinstance(v, (int, float)) for v in stance(kind, at))
