from pathlib import Path

import pygame
import pytest

from tapedeck import eject
from tapedeck.eject import AT, DROP, FADE, FAST, IN, LAY, OUT, POP, PRESS, SIZE, SLIDE, SPRUNG, WAIT, Eject, place, stance

ART = Path(__file__).parent.parent / "art"


def test_a_tape_that_is_in_is_just_where_the_screen_has_it():
    top, size = place(SIZE[1], 0)
    bottom, _ = place(0, 0)
    assert (round(top), round(bottom)) == (AT[1], AT[1] + SIZE[1]) and size == 1


def test_as_it_sits_the_tape_is_drawn_whole_just_where_the_screen_has_it():
    """In 146 strips it cost a Brick about 40 ms, the first frame of a fade before it comes out."""
    pygame.display.init()
    tape = pygame.Surface(SIZE)
    tape.fill((200, 40, 40))
    e = Eject.__new__(Eject)
    e._tape = tape
    screen = pygame.Surface((eject.W, eject.H), pygame.SRCALPHA)  # clear, so where the tape went shows
    calls = []
    real = pygame.transform.scale
    pygame.transform.scale = lambda *a: calls.append(1) or real(*a)
    try:
        e._draw(screen, 0.0, 0.0, 0.0)
    finally:
        pygame.transform.scale = real
    assert not calls and screen.get_bounding_rect() == pygame.Rect(AT, SIZE)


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
    rig.app.state.set("shell", "original")  # not Random: a see-through shell made in the background waits (test_shells)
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


def new_song(rig, ui=None):
    """The next song, as R gives it. Returns what the frame drew, if there is a ui."""
    before = rig.app.deck.now().title
    if rig.app.screen == "deck":
        rig.press("r1")
    else:
        rig.app.deck.next()  # as choosing one in the lists does
    rig.until(lambda: rig.app.deck.now().title != before)
    return ui.draw() if ui else None


OUT_TIME, IN_TIME = (POP + WAIT + SLIDE) / FAST, (DROP + LAY + PRESS) / FAST


def test_b_goes_to_the_list_with_a_fade_and_the_tape_left_in(rig, ui):
    """Chris: the music carries on, so the tape does not come out for the lists."""
    deck = picture(ui)
    press(rig, ui, "b")
    assert rig.app.screen == "shelf" and ui.eject.kind is None and ui._old
    ui.now[0] += FADE / 2
    ui.draw()
    half = picture(ui)
    ui.now[0] += FADE
    ui.draw()
    assert ui.eject.kind is None and not ui._old and deck != half != picture(ui)  # the deck fades into the list


def test_coming_back_to_the_same_song_is_a_fade_and_no_tape_goes_in(rig, ui):
    listed(rig, ui)
    before = picture(ui)
    press(rig, ui, "start")
    assert ui.eject.kind is None and ui._old
    ui.now[0] += FADE / 2
    ui.draw()
    assert picture(ui) != before and ui.eject.kind is None


def test_a_new_song_takes_the_old_tape_out_and_puts_the_new_one_in_quickly(rig, ui):
    old = label(ui)
    assert new_song(rig, ui) == [eject.AREA] and ui.eject.kind == OUT
    ui.now[0] += OUT_TIME / 2
    ui.draw()
    assert ui.eject.kind == OUT
    ui.now[0] += OUT_TIME / 2 + 0.01
    ui.draw()
    assert ui.eject.kind == IN and not ui._old  # straight back in: the deck is the same screen
    ui.now[0] += IN_TIME + 0.01
    ui.draw()
    ui.draw()
    assert ui.eject.kind is None
    ended = label(ui)
    assert ended != old  # the new song's label
    ui._sig = None
    ui.draw()
    assert label(ui) == ended


def test_the_old_tape_goes_out_with_its_own_label(rig, ui):
    ui.now[0] += 0.1
    ui.draw()
    old = ui.cassette.front.copy()
    new_song(rig, ui)
    ui.now[0] += 0.1
    ui.draw()
    assert pygame.image.tobytes(ui.eject._front, "RGBA") == pygame.image.tobytes(old, "RGBA")


def test_a_song_chosen_in_the_lists_goes_in_once_back_at_the_deck(rig, ui):
    listed(rig, ui)
    new_song(rig)
    press(rig, ui, "start")
    assert ui.eject.kind == IN and ui._old  # the fade first, then the tape goes in
    ui.now[0] += FADE + IN_TIME + 0.1
    ui.draw()
    ui.draw()
    assert ui.eject.kind is None and not ui._old


def test_a_press_ends_a_fade(rig, ui):
    press(rig, ui, "b")
    assert ui._old
    rig.press("down")
    ui.draw()
    assert not ui._old


def test_any_press_ends_it(rig, ui):
    new_song(rig, ui)
    ui.now[0] += 0.1
    rig.press("down")
    assert ui.draw() is True and ui.eject.kind is None


def test_it_can_be_turned_off_and_other_screens_do_not_do_it(rig, ui):
    press(rig, ui, "x")
    assert ui.eject.kind is None
    press(rig, ui, "x")
    assert ui.eject.kind is None
    from test_sections import open_section, to_row

    open_section(rig, "tape")
    to_row(rig, "Moving tape")
    rig.press("a")
    assert dict((r[0], r[1]) for r in rig.app.section_rows())["Moving tape"] == "Off" and rig.app.state.get("tape_moves") is False
    rig.press("b")
    rig.press("b")
    assert rig.app.screen == "deck"
    ui.draw()
    new_song(rig, ui)
    assert ui.eject.kind is None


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
    new_song(rig, ui)
    assert ui.eject.kind == OUT
    rig.app.show("players")
    assert ui.draw() is True and ui.eject.kind is None


def test_a_message_is_not_hidden_behind_the_tape(rig, ui):
    new_song(rig, ui)
    ui.now[0] += OUT_TIME + 0.2
    ui.draw()
    ui.draw()
    assert ui.eject.kind == IN
    without = picture(ui)
    rig.deck.say("Hello.")
    ui.draw()
    assert picture(ui) != without and ui.screen.get_at((500, 14))[:3] == (0, 0, 0)  # inside the message box


def test_the_deck_itself_never_moves(rig, ui):
    """Away from the tape and its shade, every frame has the same deck in the same place."""
    new_song(rig, ui)
    start = ui.now[0]
    corners = []
    for at in (0.3, 0.38, 0.44, 0.49):
        ui.now[0] = start + at
        ui.draw()
        corners.append([ui.screen.get_at((x, 590))[:3] for x in range(0, 1024, 16)])
    assert ui.eject.kind == OUT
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
    new_song(rig, ui)
    if kind == IN:
        ui.now[0] += OUT_TIME + 0.05
        ui.draw()
    assert ui.eject.kind == kind
    ui.app.menu = object()
    ui._moving_tape(ui.now[0])
    ui.app.menu = None
    assert ui.eject.kind is None and not ui._old


def test_a_question_ends_it(rig, ui):
    new_song(rig, ui)
    rig.deck.confirm = object()
    ui._moving_tape(ui.now[0])
    rig.deck.confirm = None
    assert ui.eject.kind is None


def test_a_banner_ends_it(rig, ui, monkeypatch):
    new_song(rig, ui)
    monkeypatch.setattr(ui, "_banner", lambda: "No connection")
    ui._moving_tape(ui.now[0])
    assert ui.eject.kind is None


def test_a_message_shows_on_the_way_out_and_in_the_fade(rig, ui):
    rig.deck.say("Hello.")
    new_song(rig, ui)
    assert ui.eject.kind == OUT and ui.screen.get_at((500, 14))[:3] == (0, 0, 0)  # inside the message box
    rig.deck.toast = ""
    ui.now[0] += 2
    ui.draw()
    ui.now[0] += 2
    ui.draw()
    press(rig, ui, "b")
    ui.now[0] += FADE / 2
    ui.draw()
    without = pygame.image.tobytes(ui._new, "RGB")
    rig.deck.say("Hello.")
    ui.draw()
    assert ui._old and pygame.image.tobytes(ui._new, "RGB") != without
    assert ui._new.get_at((500, 14))[:3] == (0, 0, 0)


def test_without_its_pictures_the_tape_never_moves(rig, ui, tmp_path):
    ui.eject = Eject(tmp_path)
    new_song(rig, ui)
    assert ui.eject.kind is None
    press(rig, ui, "b")
    assert rig.app.screen == "shelf" and ui.eject.kind is None


def test_every_moment_has_a_real_place():
    for kind in (OUT, IN):
        for at in (0.0, POP, POP + WAIT, 0.36, DROP, DROP + PRESS):
            assert all(isinstance(v, (int, float)) for v in stance(kind, at))


# the key sounds that go with it


class Heard:
    def __init__(self):
        self.played = []

    def play(self, name, delay=0.0):
        self.played.append((name, delay))

    def drop(self, name):
        self.played = [(n, d) for n, d in self.played if n != name]

    def use(self, device):
        pass

    def loudness(self, level):
        pass

    def tick(self):
        pass


HOME_AT = (DROP + LAY) / FAST - 0.17  # insert.wav's click, as the tape is pressed home


def test_a_new_song_pops_the_old_tape_out_and_clicks_the_new_one_home(rig, ui):
    rig.app.sounds = Heard()
    new_song(rig, ui)
    assert rig.app.sounds.played == [("eject", 0.0)]
    ui.now[0] += OUT_TIME + 0.01
    ui.draw()
    name, delay = rig.app.sounds.played[-1]
    assert name == "insert" and delay == pytest.approx(HOME_AT)


def test_a_song_chosen_in_the_lists_clicks_home_after_the_fade(rig, ui):
    listed(rig, ui)
    rig.app.sounds = Heard()
    new_song(rig)
    press(rig, ui, "start")
    name, delay = rig.app.sounds.played[-1]
    assert name == "insert" and delay == pytest.approx(FADE + HOME_AT)


def test_the_lists_and_back_with_the_same_song_make_no_tape_sound(rig, ui):
    rig.app.sounds = Heard()
    listed(rig, ui)
    press(rig, ui, "start")
    assert rig.app.sounds.played == []


def test_a_tape_that_does_not_move_makes_no_sound(rig, ui):
    rig.app.sounds = Heard()
    rig.app.state.set("tape_moves", False)
    new_song(rig, ui)
    assert rig.app.sounds.played == []


def test_a_press_as_the_new_tape_goes_in_drops_its_click(rig, ui):
    rig.app.sounds = Heard()
    new_song(rig, ui)
    ui.now[0] += OUT_TIME + 0.01
    ui.draw()
    assert rig.app.sounds.played[-1][0] == "insert"
    press(rig, ui, "start")  # before it is home
    assert ui.eject.kind is None and rig.app.sounds.played == [("eject", 0.0)]


def test_a_press_in_the_fade_drops_the_click_to_come(rig, ui):
    listed(rig, ui)
    rig.app.sounds = Heard()
    new_song(rig)
    press(rig, ui, "start")
    assert rig.app.sounds.played[-1][0] == "insert"
    press(rig, ui, "b")
    assert ui.eject.kind is None and rig.app.sounds.played == []


def slow(ui, monkeypatch, seconds=0.4):
    """A label takes as long as on a Brick: the clock moves on while it is made."""
    made = []
    real = ui.cassette.set_label

    def set_label(*args):
        made.append(ui.now[0])
        ui.now[0] += seconds
        return real(*args)

    monkeypatch.setattr(ui.cassette, "set_label", set_label)
    return made


def test_a_new_tape_slow_to_make_is_made_before_it_moves_so_none_of_its_way_in_is_skipped(rig, ui, monkeypatch):
    """Chris: sometimes it lags so much you do not see the old tape go out or the new one come in. On a Brick the
    new tape's label and shell took ~400 ms in the slide's first frame, most of the 0.64 s it takes to go in."""
    made = slow(ui, monkeypatch)
    new_song(rig, ui)
    ui.now[0] += OUT_TIME + 0.01
    ui.draw()
    assert len(made) == 1 and ui.eject.kind == IN
    assert ui.eject._began == ui.now[0]  # its clock starts once it is made
    ui.now[0] += 0.02
    ui.draw()
    tipped, lifted, _ = stance(IN, (ui.now[0] - ui.eject._began) * FAST)
    assert lifted > eject.CLEAR * 0.8  # seen from near the very top of its way in (0.4 s late, it was nearly down)


def test_a_song_chosen_in_the_lists_is_made_before_the_fade_starts(rig, ui, monkeypatch):
    listed(rig, ui)
    new_song(rig)
    made = slow(ui, monkeypatch)
    press(rig, ui, "start")
    assert len(made) == 1 and ui._faded == ui.now[0] and ui.eject._began == ui.now[0] + FADE


def test_the_empty_deck_waits_a_moment_for_the_new_cover(rig, ui, monkeypatch):
    from tapedeck.ui import COVER_WAIT

    coming = [True]
    monkeypatch.setattr(ui.covers, "loading", lambda url: coming[0])
    new_song(rig, ui)
    ui.now[0] += OUT_TIME + 0.01
    assert ui.draw() == [] and ui.eject.kind is None and ui._swap  # out, and the deck empty while it comes
    ui.now[0] += COVER_WAIT / 2
    assert ui.draw() == [] and ui.eject.kind is None
    coming[0] = False
    ui.draw()
    assert ui.eject.kind == IN  # in as soon as it has come


def test_a_cover_that_never_comes_is_not_waited_for_long(rig, ui, monkeypatch):
    from tapedeck.ui import COVER_WAIT

    monkeypatch.setattr(ui.covers, "loading", lambda url: True)
    new_song(rig, ui)
    ui.now[0] += OUT_TIME + 0.01
    ui.draw()
    ui.now[0] += COVER_WAIT + 0.01
    ui.draw()
    assert ui.eject.kind == IN


def test_a_cover_that_comes_as_the_tape_goes_in_goes_on_once_it_is_home(rig, ui, monkeypatch):
    """A new label mid-slide would cost a Brick a skip in it."""
    cover = [None]
    monkeypatch.setattr(ui, "_cover", lambda n: cover[0])
    new_song(rig, ui)
    ui.now[0] += OUT_TIME + 0.01
    ui.draw()
    assert ui.eject.kind == IN
    made = slow(ui, monkeypatch, 0.0)
    cover[0] = pygame.Surface(ui.cassette.face, pygame.SRCALPHA)
    cover[0].fill((200, 30, 30, 255))
    ui.now[0] += IN_TIME / 2
    ui.draw()
    assert ui.eject.kind == IN and made == []
    ui.now[0] += IN_TIME
    ui.draw()
    ui.draw()
    assert ui.eject.kind is None and len(made) == 1  # home, then the cover


def test_the_old_tape_is_made_ready_before_it_starts_to_come_out(rig, ui, monkeypatch):
    """Its picture took ~90 ms on a Brick in the first frame of the way out."""
    real = ui.cassette.whole

    def whole(progress):
        ui.now[0] += 0.1
        return real(progress)

    monkeypatch.setattr(ui.cassette, "whole", whole)
    new_song(rig, ui)
    assert ui.eject.kind == OUT and ui.eject._began == ui.now[0]


def test_the_new_tape_starts_loading_as_the_old_one_goes_out(rig, ui, monkeypatch):
    asked = []
    monkeypatch.setattr(ui.cassette, "ahead", lambda *a: asked.append(a))
    new_song(rig, ui)
    n = rig.app.deck.now()
    assert ui.eject.kind == OUT and asked[-1][2:] == (n.album or n.title, n.year, True)  # urgent: it loads as it goes out
