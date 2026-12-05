"""The Speakers screen says when some speakers are off the top or bottom of it."""

from pathlib import Path

import pytest

pygame = pytest.importorskip("pygame")

from tapedeck.ui import SPEAKER_ROWS, off_screen  # noqa: E402

ART = Path(__file__).parent.parent / "art"


def test_words_for_speakers_that_do_not_fit():
    assert off_screen(0, 7, 7) == "" and off_screen(0, 7, 3) == ""
    assert off_screen(0, 7, 8) == "1 more below"
    assert off_screen(1, 7, 8) == "1 more above"
    assert off_screen(2, 7, 12) == "2 more above, 3 more below"


def amber_line(ui):
    """Is anything drawn where the words go?"""
    return any(ui.screen.get_at((x, y))[:3] != (0, 0, 0) for x in range(74, 600, 2) for y in range(656, 672, 2))


@pytest.fixture
def ui(rig):
    from tapedeck.ui import H, UI, W

    pygame.display.init()
    pygame.font.init()
    made = UI(rig.app, pygame.display.set_mode((W, H)), ART)
    rig.start()
    return made


def test_an_idle_speaker_past_the_bottom_is_not_hidden_without_a_word(rig, ui):
    rig.app.show("players")
    ui.draw()
    shown = len(rig.app.rows())
    assert shown <= SPEAKER_ROWS and not amber_line(ui)
    for n in range(SPEAKER_ROWS + 1 - shown):
        rig.deck.players[f"extra{n}"] = {"player_id": f"extra{n}", "name": f"Zz speaker {n}", "available": True, "type": "player", "playback_state": "idle"}
    ui.draw()
    assert len(rig.app.rows()) == SPEAKER_ROWS + 1 and rig.app.rows()[-1]["name"].startswith("Zz") and amber_line(ui)
