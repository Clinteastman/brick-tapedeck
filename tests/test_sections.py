"""The Options page in sections, after FM-1's first screen, and the tape picker: a grid of pictures of the shells."""

from pathlib import Path

import pygame
import pytest
from brick_ui import looks

from tapedeck.app import SHELL_COLS, SHELLS, grid_step

ART = Path(__file__).parent.parent / "art"


def open_section(rig, key):
    """From the tape: START, down to the section, A."""
    rig.press("start")
    keys = [t[0] for t in rig.app.option_tiles()]
    while keys[rig.app.option_cursor] != key:  # the page stays on the section last opened
        rig.press("down")
    rig.press("a")
    assert rig.app.screen == "section" and rig.app.section == key


def to_row(rig, name):
    names = [r[0] for r in rig.app.section_rows()]
    for _ in range(len(names)):
        if names[rig.app.section_cursor] == name:
            return
        rig.press("down")
    raise AssertionError(f"no {name} row")


def names(rows):
    return [r[0] for r in rows]


# the sections


def test_options_is_a_page_of_sections(rig):
    rig.press("start")
    assert rig.app.screen == "options" and rig.app.option_cursor == 0
    tiles = rig.app.option_tiles()
    assert [t[0] for t in tiles] == ["music", "tape", "screen", "server"]
    assert [t[1] for t in tiles] == ["Music", "Tape", "Screen", "Server"]
    for key, label, picture, about, value in tiles:
        assert picture and about and len(about) <= 45  # dot-matrix fits about 45 letters on a line


def test_each_section_has_its_own_rows(rig):
    assert names(rig.app.section_rows("music")) == ["Shuffle", "Repeat", "Keep playing"]
    assert names(rig.app.section_rows("tape")) == ["TAPE", "SHELL", "STICKER", "Moving tape"]
    assert names(rig.app.section_rows("screen")) == ["LOOK", "COLOUR", "DIMMER", "This app only", "Screen off"]


def test_a_opens_a_section_and_b_goes_back_to_where_it_was(rig):
    open_section(rig, "tape")
    assert rig.app.section_cursor == 0
    rig.press("down")
    rig.press("b")
    assert rig.app.screen == "options" and rig.app.option_cursor == 1
    rig.press("a")
    assert rig.app.screen == "section" and rig.app.section_cursor == 0  # a section opens at its top
    rig.press("start")
    assert rig.app.screen == "options"
    rig.press("b")
    assert rig.app.screen == "deck"
    rig.press("start")
    assert rig.app.option_cursor == 1  # where it was left


def test_up_from_the_top_goes_round_to_the_last_section(rig):
    rig.press("start", "up")
    assert rig.app.option_tiles()[rig.app.option_cursor][0] == "server"
    rig.press("down")
    assert rig.app.option_cursor == 0


def test_server_opens_the_settings_page(rig):
    from tapedeck.setup import Setup

    rig.app.setup = Setup(rig.app.config, port=0)
    rig.press("start", "up", "a")
    assert rig.app.screen == "setup"
    rig.press("b")


def test_x_on_the_sections_is_the_speakers(rig):
    rig.press("start", "x")
    assert rig.app.screen == "players"


def test_the_music_rows_change_the_queue(rig):
    rig.play("den", "library://album/album0")
    open_section(rig, "music")
    rig.press("a")
    rig.until(lambda: rig.deck.options()[0][1] == "On")
    to_row(rig, "Repeat")
    rig.press("right")
    rig.until(lambda: rig.deck.options()[1][1] == "All")
    to_row(rig, "Keep playing")
    rig.press("a")
    rig.until(lambda: rig.deck.options()[2][1] == "On")
    assert rig.server.commands("player_queues/autoplay") == [{"queue_id": "den", "autoplay_enabled": True}]


def test_screen_off_is_in_the_screen_section(rig):
    open_section(rig, "screen")
    to_row(rig, "Screen off")
    rig.press("a")
    assert rig.app.screen_limit() == 300 and dict(r[:2] for r in rig.app.section_rows())["Screen off"] == "5 min"


def test_the_tiles_say_what_is_chosen(rig):
    rig.app.state.set("shell", "navy")
    values = {t[0]: t[4] for t in rig.app.option_tiles()}
    assert values["tape"] == "Navy"
    rig.app.state.set("shell", "random")
    assert {t[0]: t[4] for t in rig.app.option_tiles()}["tape"] == "Random"


# the tape picker


def test_the_shell_row_opens_the_picker_at_the_chosen_shell(rig):
    rig.app.state.set("shell", "navy")
    open_section(rig, "tape")
    to_row(rig, "SHELL")
    rig.press("a")
    assert rig.app.screen == "shells"
    keys = [k for k, _ in rig.app.shell_tiles()]
    assert keys == ["random", *SHELLS] and len(keys) == 18 and keys[1] == "original"
    assert keys[rig.app.shell_cursor] == "navy"


def test_left_and_right_on_the_shell_row_open_the_picker_too(rig):
    open_section(rig, "tape")
    to_row(rig, "SHELL")
    for button in ("left", "right"):
        rig.press(button)
        assert rig.app.screen == "shells" and rig.app.shell == "random"  # nothing changes until A
        rig.press("b")
        assert rig.app.screen == "section"


def test_a_picks_a_tape_and_b_leaves_it_as_it_was(rig):
    open_section(rig, "tape")
    to_row(rig, "SHELL")
    rig.press("a")
    assert rig.app.shell_cursor == 0  # Random, the first tile
    rig.press("right", "down")
    keys = [k for k, _ in rig.app.shell_tiles()]
    picked = keys[1 + SHELL_COLS]
    rig.press("b")
    assert rig.app.screen == "section" and rig.app.shell == "random"
    rig.press("a", "right", "down", "a")
    assert rig.app.screen == "section" and rig.app.shell == picked and rig.app.state.get("shell") == picked
    assert names(rig.app.section_rows())[rig.app.section_cursor] == "SHELL"  # back on the row it came from
    rig.press("a")
    assert keys[rig.app.shell_cursor] == picked


def test_random_can_be_picked_again(rig):
    rig.app.state.set("shell", "white")
    open_section(rig, "tape")
    to_row(rig, "SHELL")
    rig.press("a")
    while rig.app.shell_cursor:
        rig.press("left")
    rig.press("a")
    assert rig.app.shell == "random"


def test_the_grid_moves_round_its_rows_and_columns():
    n, cols = 18, 5  # rows of 5, the last of 3
    assert grid_step(0, n, cols, "right") == 1
    assert grid_step(17, n, cols, "right") == 0
    assert grid_step(0, n, cols, "left") == 17
    assert grid_step(2, n, cols, "down") == 7
    assert grid_step(17, n, cols, "down") == 2  # down a column, and round to its top
    assert grid_step(13, n, cols, "down") == 3  # the last row is short: column 3 ends at 13
    assert grid_step(4, n, cols, "up") == 14
    assert grid_step(2, n, cols, "up") == 17
    assert grid_step(7, n, cols, "a") == 7
    assert grid_step(0, 1, cols, "down") == 0


# drawing


@pytest.fixture
def ui(rig):
    from tapedeck.ui import H, UI, W

    pygame.display.init()
    pygame.font.init()
    display = pygame.display.set_mode((W, H))
    made = UI(rig.app, display, ART, look=rig.app.look)
    made.display = display
    made.frame(display)
    return made


def test_every_tile_has_a_picture_of_its_own(ui):
    from tapedeck.ui import THUMB

    seen = set()
    for key, _ in ui.app.shell_tiles():
        picture = ui.thumb(key)
        assert picture is not None and picture.get_size() == THUMB, key
        seen.add(pygame.image.tobytes(picture, "RGBA"))
    assert len(seen) == len(ui.app.shell_tiles())


@pytest.mark.parametrize("name", looks.READY)
def test_every_look_draws_the_sections_the_rows_and_the_picker(rig, ui, name):
    rig.app.look = looks.make(name)
    for screen in ("options", "section", "shells"):
        rig.app.section = "tape"
        rig.app.show(screen)
        ui._sig = None
        assert ui.frame(ui.display)


def test_the_picker_shows_the_shells_in_their_true_colours(rig, ui):
    from tapedeck.ui import THUMB

    rig.app.look = looks.make("vfd")
    rig.app.show("shells")
    ui._sig = None
    ui.draw()
    assert len(ui.kept) == len(rig.app.shell_tiles())  # each picture is kept out of the look
    assert all(r.size == THUMB for r in ui.kept)


def test_moving_in_the_picker_redraws(rig, ui):
    rig.app.show("shells")
    assert ui.draw()
    assert not ui.draw()
    rig.press("right")
    assert ui.draw()
