"""The Options page in sections, after FM-1's first screen, and the tape picker: a grid of pictures of the shells."""

from pathlib import Path

import pygame
import pytest
from brick_ui import looks

from tapedeck.app import SHELL_COLS, SHELLS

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
    from brick_ui.pictures import PICTURES

    import tapedeck.ui  # noqa: F401  (Tape Deck's own pictures are added with it)

    for key, label, picture, about, value in tiles:
        assert picture in PICTURES and about and len(about) <= 45  # dot-matrix fits about 45 letters on a line
    assert [t[2] for t in tiles] == ["speaker", "cassette", "screen", "link"]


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


@pytest.mark.parametrize("key", ["music", "tape", "screen", "server", "extras"])
def test_b_from_every_section_goes_back_to_the_options_page(rig, tmp_path, key):
    """Chris: B in Server dropped him out of Options to the tape. B in every section, Server and Extras too,
    steps back to the Options page, on the section it came from."""
    from test_extras import make

    from tapedeck.setup import Setup

    rig.app.setup = Setup(rig.app.config, port=0)
    rig.app.extras = make(tmp_path / "x")
    rig.press("start")
    keys = [t[0] for t in rig.app.option_tiles()]
    assert key in keys
    while keys[rig.app.option_cursor] != key:
        rig.press("down")
    rig.press("a")
    assert rig.app.screen == {"server": "setup", "extras": "extras"}.get(key, "section")
    rig.press("b")
    assert rig.app.screen == "options" and keys[rig.app.option_cursor] == key
    assert not rig.app.setup.open_now  # the settings page stops when it is left
    rig.press("b")
    assert rig.app.screen == "deck"


def test_the_settings_page_opened_from_the_tape_goes_back_to_the_tape(make_rig):
    """With no token, START on the tape opens the settings page straight away: B goes back to the tape."""
    from tapedeck import client as net
    from tapedeck.setup import Setup

    rig = make_rig(token="")
    rig.app.setup = Setup(rig.app.config, port=0)
    rig.client.start()
    rig.until(lambda: rig.client.state == net.NO_TOKEN)
    rig.press("start")
    assert rig.app.screen == "setup"
    rig.press("b")
    assert rig.app.screen == "deck" and not rig.app.setup.open_now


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


def test_the_picker_moves_as_brick_uis_grid_does(rig):
    """brick-ui's grid_move: along the rows and on to the next, up and down a row, never past either end."""
    open_section(rig, "tape")
    to_row(rig, "SHELL")
    rig.press("a")
    rig.press("left", "up")
    assert rig.app.shell_cursor == 0
    rig.press("right", "right", "down")
    assert rig.app.shell_cursor == 2 + SHELL_COLS
    rig.press("down", "down")
    assert rig.app.shell_cursor == 17  # the last row is short: down goes to its last tape
    rig.press("right", "down")
    assert rig.app.shell_cursor == 17


def test_the_screen_section_has_mesh_in_the_vfd_look(rig):
    open_section(rig, "screen")
    to_row(rig, "LOOK")
    while rig.app.look.name != "vfd":
        rig.press("right")
    rows = names(rig.app.section_rows())
    assert rows[:4] == ["LOOK", "COLOUR", "DIMMER", "MESH"] and "Screen off" in rows
    mesh = rig.app.look.mesh_name
    to_row(rig, "MESH")
    rig.press("right")
    assert rig.app.look.mesh_name != mesh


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
    assert len(ui.kept) == len(rig.app.shell_tiles())  # each picture is kept out of the look, all on one page
    assert len({r.size for r in ui.kept}) == 1 and all(r.w <= THUMB[0] and r.h <= THUMB[1] for r in ui.kept)
    assert not ui.p.over  # and not left for brick-ui to put on top as well


def test_moving_in_the_picker_redraws(rig, ui):
    rig.app.show("shells")
    assert ui.draw()
    assert not ui.draw()
    rig.press("right")
    assert ui.draw()


def test_the_options_page_shows_one_big_picture_for_the_chosen_section(rig, ui, monkeypatch):
    """Master: no grid of small pictures with a lone one and a gap. The list on the left, and beside it one big
    picture of the section chosen, as FM-1 shows its chosen one."""
    from brick_ui import parts

    from tapedeck import ui as ui_module

    seen, small = [], []
    monkeypatch.setattr(ui_module.pictures, "pictogram", lambda p, name, cx, cy, size, *a, **k: seen.append((name, size)))
    monkeypatch.setattr(parts, "pictogram", lambda p, name, *a, **k: small.append(name) if name else None)
    rig.press("start", "down")
    ui._sig = None
    ui.draw()
    assert seen == [("cassette", seen[0][1])] and seen[0][1] >= 250 and not small


def test_the_picker_names_are_short(rig):
    names = [name for _, name in rig.app.shell_tiles()]
    assert names == ["Random", "Original", "Black matte", "Black ribbed", "Navy", "Black strip", "Grey", "Slate", "White", "Red",
                     "Smoked label", "Smoked band", "Smoked wide", "Tinted oval", "Clear", "Clear band", "Metal 8", "Metal window"]
    assert all(len(word) <= 8 for name in names for word in name.split())  # dot-matrix fits 8 letters a line


@pytest.mark.parametrize("name", looks.READY)
def test_no_picker_name_is_cut_short(rig, ui, name):
    """Master: no "..." anywhere. Every word of every name is drawn, on one line or two, on every page."""
    rig.app.look = looks.make(name)
    ui.frame(ui.display)  # the painter takes the new look
    rig.app.show("shells")
    drawn = []
    text = ui.p.text
    ui.p.text = lambda x, y, words, *a, **k: drawn.append(words) or text(x, y, words, *a, **k)
    for at in (0, len(rig.app.shell_tiles()) - 1):  # the first page and the last
        rig.app.shell_cursor = at
        ui._sig = None
        ui.draw()
    assert not [words for words in drawn if "..." in words]
    shown = " ".join(drawn).split()
    for _, label in rig.app.shell_tiles():
        assert all(word in shown for word in label.split()), label


def test_dot_matrix_shows_fewer_tapes_a_page_so_they_stay_big(rig, ui):
    """Two-line names take room from the pictures; on dot-matrix the picker shows 3 rows a page, not 4."""
    from tapedeck.ui import THUMB

    sizes = {}
    for name in ("plain", "dotmatrix"):
        rig.app.look = looks.make(name)
        ui.frame(ui.display)
        rig.app.shell_cursor = 0
        rig.app.show("shells")
        ui._sig = None
        ui.draw()
        sizes[name] = (len(ui.kept), ui.kept[0].w)
    assert sizes["plain"][0] == len(rig.app.shell_tiles()) and sizes["dotmatrix"][0] == 3 * SHELL_COLS
    assert sizes["dotmatrix"][1] >= THUMB[0] * 0.75


def test_the_picker_says_which_tape_is_in_use(rig, ui):
    rig.app.state.set("shell", "navy")
    rig.app.show("shells")
    titles = []
    ui.p.title = lambda title, *a, right="", **k: titles.append((title, right))
    ui._sig = None
    ui.draw()
    assert titles == [("Pick a tape", "In use: Navy")]
