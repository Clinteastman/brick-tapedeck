"""The tape shells (SHELL) and their labels (STICKER)."""

import json
from pathlib import Path

import pygame
import pytest

from tapedeck.cassette import ORIGINAL, PLATE_AT, REELS, Cassette, kinds
from tapedeck.eject import AT as TAPE_AT
from tapedeck.seethrough import MAPS
from test_looks import gpu  # noqa: F401  (the GPU path, as on the Brick)

ART = Path(__file__).parent.parent / "art"
INFO = json.loads((ART / "shells" / "shells.json").read_bytes())
SPECS = {s["name"]: s for s in INFO["shells"]}
SEE = [n for n, s in SPECS.items() if s.get("glass")]  # the see-through shells
SOLID = [n for n in SPECS if n not in SEE]


@pytest.fixture
def tape(monkeypatch):
    monkeypatch.setenv("SDL_VIDEODRIVER", "dummy")
    pygame.display.init()
    pygame.font.init()
    screen = pygame.display.set_mode((1024, 768))
    made = Cassette(ART, 1.0)
    made.screen = screen
    made.font = pygame.font.Font(None, 20)
    yield made
    pygame.display.quit()


def label(c, title="One", sub="Artist, Album", cover=None, liked=False):
    c.set_label((c.font,) * 3, title, sub, (200, 40, 40), cover, lambda f, t, w: t, "key", 1990, liked)


def at(picture, xy):
    return tuple(picture.get_at(xy))


def test_every_shell_has_its_pictures():
    assert list(kinds(ART))[0] == ORIGINAL and list(kinds(ART))[1:] == list(SPECS)
    shells = ART / "shells"
    for s in INFO["shells"]:
        assert (shells / f"{s['file']}.jpg").is_file() and (shells / f"{s['file']}-mask.png").is_file()
        assert (shells / f"pack-{s['tape']}.png").is_file()
        assert s["window"] in INFO["windows"] and s["label"] in ("art", "strip")
        if s.get("glass"):
            for name in (s["back"], s["veil"], s["light"], *(f"{s['name']}-{m}.png" for m in MAPS)):
                assert (shells / "glass" / name).is_file(), name
    for window in ("holes",):
        assert {p.name for p in (ART / f"labels-{window}").glob("*.png")} == {p.name for p in (ART / "labels").glob("*.png")}
    for name in ("strip.png", "strip-shade.png", "strip-low.png", "strip-low-shade.png"):
        assert (shells / name).is_file()
    assert (ART / "fonts" / "Caveat.ttf").is_file() and (ART / "deck" / "deck.jpg").is_file()


def test_no_shell_has_a_small_window():
    """Chris: no tiny windows. A shell has the full-size window, or none."""
    assert set(INFO["windows"]) == {"standard", "holes"} and INFO["windows"]["standard"] == [380, 203, 236, 124]
    assert {s["window"] for s in INFO["shells"]} <= {"standard", "holes"}


def test_with_no_shells_there_is_just_the_original(tmp_path):
    assert kinds(tmp_path) == {ORIGINAL: "Original"}


@pytest.mark.parametrize("name", list(SPECS))
def test_each_shell_goes_on_and_draws(tape, name):
    assert tape.use(name) and not tape.use(name)
    assert tape.front.get_size() == tape.size
    spec = SPECS[name]
    assert len(tape.windows) == (2 if spec.get("glass") or INFO["windows"][spec["window"]] is None else 3)
    assert (tape.inside is not None) == bool(spec.get("glass"))
    label(tape)
    tape.draw(tape.screen, (16, 10), 0.4)
    whole = tape.whole(0.4)
    assert whole.get_size() == tape.size and whole.get_at(REELS[0]).a < 120  # a hole for the sprocket


def test_an_unknown_shell_is_the_original(tape):
    tape.use("black")
    assert tape.use("no-such-shell") and tape.shell == ORIGINAL


def test_a_strip_shell_has_the_song_written_on_its_strip_unless_the_big_label_is_chosen(tape):
    name = next(n for n, s in SPECS.items() if s["label"] == "strip" and s["window"] == "standard")
    tape.use(name)
    bare = tape.front.copy()
    label(tape)
    x0, y0, x1, y1 = INFO["strip"]
    strip = pygame.Rect(x0, y0, x1 - x0, y1 - y0)
    below = (PLATE_AT[0] + 120, PLATE_AT[1] + 220)  # on a big label, not on the strip
    assert at(tape.front, below) == at(bare, below)
    assert pygame.image.tobytes(tape.front.subsurface(strip), "RGBA") != pygame.image.tobytes(bare.subsurface(strip), "RGBA")
    written = tape.front.copy()
    label(tape, title="Two")
    assert pygame.image.tobytes(tape.front.subsurface(strip), "RGBA") != pygame.image.tobytes(written.subsurface(strip), "RGBA")
    assert tape.use(name, "big")
    cover = pygame.Surface(tape.face, pygame.SRCALPHA)
    cover.fill((255, 0, 0, 255))
    label(tape, cover=cover)
    big = at(tape.front, below)
    assert big != at(bare, below) and big[0] > 120 and big[0] > big[1] * 2


def test_a_liked_song_has_its_heart_on_a_strip_shell_too(tape):
    tape.use(next(n for n, s in SPECS.items() if s["label"] == "strip"))
    label(tape)
    plain = tape.front.copy()
    label(tape, liked=True)
    assert pygame.image.tobytes(plain, "RGBA") != pygame.image.tobytes(tape.front, "RGBA")


def test_a_shell_with_no_window_shows_no_tape_through_it(tape):
    name = next(n for n, s in SPECS.items() if INFO["windows"][s["window"]] is None)
    tape.use(name)
    label(tape)
    tape.draw(tape.screen, (16, 10), 0.4)
    assert tape.move(tape.screen, (16, 10), 0.4) == []
    tape.turn(0.1, 0.4)
    assert len(tape.move(tape.screen, (16, 10), 0.9)) == 2  # the reels, and no window


def test_the_deck_behind_the_tape_is_used_and_a_new_one_redraws_the_reels(tape):
    deck = pygame.Surface((1024, 600))
    deck.fill((10, 200, 10))
    tape.use("black")
    label(tape)
    tape.behind(deck, (16, 10))
    tape.draw(tape.screen, (16, 10), 0.4)
    assert tape._spun
    other = deck.copy()
    tape.behind(other, (16, 10))
    assert not tape._spun
    tape.draw(tape.screen, (16, 10), 0.4)
    tape.behind(other, (16, 10))
    assert tape._spun  # the same deck again changes nothing


@pytest.mark.parametrize("window", ["holes"])
def test_a_window_s_own_wear_is_the_usual_wear_outside_its_patch(tape, window):
    x, y, w, h = INFO["patches"][window]
    name = next(n for n, s in SPECS.items() if s["window"] == window)
    patched = 0
    for look in ((0, 0, False), (3, 1, False), (2, 2, False)):
        tape.use(ORIGINAL)
        usual = tape._layers(look)[1].copy()
        tape.use(name)
        own = tape._layers(look)[1]
        own_patch = pygame.image.tobytes(own.subsurface((x, y, w, h)), "RGBA")
        patched += own_patch != pygame.image.tobytes(usual.subsurface((x, y, w, h)), "RGBA")
        for box in ((0, 0, tape.face[0], y), (0, y + h, tape.face[0], tape.face[1] - y - h), (0, y, x, h), (x + w, y, tape.face[0] - x - w, h)):
            if box[2] > 0 and box[3] > 0:
                assert pygame.image.tobytes(own.subsurface(box), "RGBA") == pygame.image.tobytes(usual.subsurface(box), "RGBA")
        saved = pygame.image.load(str(ART / f"labels-{window}" / f"wear{look[0]}{look[1]}.png")).convert_alpha()
        assert own_patch == pygame.image.tobytes(saved, "RGBA")
    assert patched  # the patch is not the usual wear



# the options


def test_random_gives_each_song_its_own_shell_and_always_the_same_one(rig):
    from tapedeck.app import SHELLS

    rig.app.state.set("shell", "random")
    songs = [f"Song {i}|Artist|Album" for i in range(80)]
    picked = [rig.app.shell_for(s) for s in songs]
    assert picked == [rig.app.shell_for(s) for s in songs]
    assert set(picked) <= set(SHELLS) and len(set(picked)) > len(SHELLS) // 2
    rig.app.state.set("shell", "white")
    assert {rig.app.shell_for(s) for s in songs} == {"white"}


def test_unknown_options_fall_back(rig):
    for key, value in (("shell", "gone"), ("sticker", "gone")):
        rig.app.state.set(key, value)
    assert (rig.app.shell, rig.app.sticker) == ("black-label", "own")


def test_the_display_rows_step_shell_and_sticker(rig):
    from tapedeck.app import SHELL_CHOICES
    from test_looks import open_display, to_row

    open_display(rig)
    to_row(rig, "SHELL")
    first = rig.app.shell
    rig.press("right")
    names = list(SHELL_CHOICES)
    assert rig.app.shell == names[(names.index(first) + 1) % len(names)]
    rig.press("left")
    assert rig.app.shell == first
    to_row(rig, "STICKER")
    rig.press("a")
    assert rig.app.sticker == "big" and rig.app.state.get("sticker") == "big"
    assert "LIGHT" not in [r[0] for r in rig.app.display_rows()]  # the dark deck only: Chris


def test_the_playing_screen_redraws_when_the_shell_changes(rig):
    from tapedeck.ui import H, UI, W

    pygame.display.init()
    pygame.font.init()
    rig.play("den", "library://album/album0")
    ui = UI(rig.app, pygame.display.set_mode((W, H)), ART)
    rig.until(lambda: ui.eject.ready)
    rig.app.state.set("shell", "black-label")
    ui.draw()
    black = pygame.image.tobytes(ui.screen, "RGB")
    assert ui.cassette.shell == "black-label"
    rig.app.state.set("shell", "white")
    ui.draw()
    assert ui.cassette.shell == "white" and pygame.image.tobytes(ui.screen, "RGB") != black


def test_on_the_gpu_path_a_shell_has_holes_and_the_reels_show_through_them(gpu):
    from tapedeck import pixels
    from tapedeck.ui import TAPE_AT

    ui, screen = gpu
    ui.app.state.set("shell", "black-label")
    ui.show(screen)
    c = ui.cassette
    assert c.shell == "black-label"
    assert c.front.get_at(c.windows[0].center).a < 120  # the mask cut a hole in the JPEG front
    assert c.front.get_at((2, 2)).a < 120  # and its round corners: no grey square of the JPEG past the shell
    assert c._spun and all(t.get_at((x, y)).a == 255 for t in c._spun.values() for x, y in ((2, 2), (t.get_width() // 2, t.get_height() // 2)))
    assert screen.surface.get_at(c.windows[0].move(TAPE_AT).center).a == 255  # solid on the frame the GPU is sent
    jpeg = pixels.ready(pygame.Surface((2, 2), 0, 24))
    assert jpeg.get_flags() & pygame.SRCALPHA


def test_none_of_the_deck_shows_beside_a_solid_tape():
    """Chris: round the tape it goes to black. The deck is cut to what every tape covers, so it shows only through a
    shell's holes, and while the tape is out."""
    pygame.display.init()
    pygame.display.set_mode((8, 8))
    try:
        deck = pygame.image.load(str(ART / "deck" / "deck.jpg")).convert()
        for s in (SPECS[n] for n in SOLID):
            mask = pygame.image.load(str(ART / "shells" / f"{s['file']}-mask.png")).convert_alpha()
            screen = deck.copy()
            cover = pygame.Surface(mask.get_size(), pygame.SRCALPHA)
            cover.fill((0, 0, 0, 255))
            cover.blit(mask, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)
            screen.blit(cover, TAPE_AT)  # the shell, as black: what is left is the deck beside it
            w, h = screen.get_size()
            for box in ((0, 0, 40, h), (w - 40, 0, 40, h), (0, 0, w, 14)):  # left, right, top
                seen = pygame.image.tobytes(screen.subsurface(box), "RGB")
                assert max(seen) < 24, (s["name"], box)
    finally:
        pygame.display.quit()


# the see-through shells


def test_there_are_see_through_shells_clear_smoked_and_metal():
    assert {"clear", "smoked-band", "metal-view"} <= set(SEE) and len(SOLID) >= 10


@pytest.mark.parametrize("name", SEE)
def test_a_see_through_shell_has_nothing_past_its_edge(tape, name):
    """Round the shell it is black, as the deck is round every tape: its back too, not only its front."""
    back = pygame.image.load(str(ART / "shells" / "glass" / SPECS[name]["back"]))
    veil = pygame.image.load(str(ART / "shells" / "glass" / SPECS[name]["veil"]))
    for xy in ((1, 1), (back.get_width() - 2, 1), (1, back.get_height() - 2)):  # the round corners
        assert max(back.get_at(xy)[:3]) < 16 and veil.get_at(xy).a < 16


def test_a_see_through_shell_bends_what_is_behind_it(tape):
    tape.use("clear")
    label(tape)
    tape.draw(tape.screen, (16, 10), 0.4)
    inside = tape.inside
    assert inside.bake is not None and tape.bending and not inside.settled
    flat = inside.behind.copy()
    inside.bake.finish()
    assert inside.settled and not tape.bending
    bent = pygame.image.tobytes(inside.view, "RGB")
    assert bent != pygame.image.tobytes(flat, "RGB")
    # and the holes show the deck as the back has it: no plastic in them
    x, y = REELS[0]
    assert inside.view.get_at((x, y + 40)) == flat.get_at((x, y + 40))


def test_when_a_pack_grows_only_its_part_is_bent_again_and_drawn(tape):
    tape.use("clear")
    label(tape)
    tape.draw(tape.screen, (16, 10), 0.1)
    tape.inside.bake.finish()
    tape.move(tape.screen, (16, 10), 0.1)
    before = tape.inside.sizes
    progress = 0.1
    while tape._sizes(progress) == before:
        progress += 0.002
    tape.move(tape.screen, (16, 10), progress)
    assert tape.bending
    changed = [i for i in (0, 1) if tape.inside.sizes[i] != before[i]]
    assert changed and tape.inside.bake.busy
    tape.inside.bake.finish()
    places = tape.move(tape.screen, (16, 10), progress)
    shown = [p for p in places if p.w > 130]  # the parts bent again, not the reels in their holes
    assert shown and all(p.colliderect(tape.windows[changed[0]].move(16, 10)) for p in shown)
    assert all(p.w < tape.size[0] * 0.75 for p in shown)  # a pack's part, not the whole tape


def test_a_see_through_tape_lets_the_deck_through_while_it_slides(tape):
    tape.use("clear")
    label(tape)
    whole = tape.whole(0.4)
    x, y = REELS[0]
    assert whole.get_at((496, 170)).a < 200  # the plastic above the window: the deck shows through
    assert whole.get_at((x - 90, y)).a > 250  # a pack: solid
    assert whole.get_at((2, 2)).a < 16  # nothing past the corner


def test_the_tape_screen_keeps_frames_coming_while_a_shell_bends(rig, monkeypatch):
    from tapedeck import cassette
    from tapedeck.power import NORMAL, REELS as PACE
    from tapedeck.ui import H, UI, W

    monkeypatch.setattr(cassette, "FIRST_MS", 0.01)  # a step a frame: the PC is many times quicker than the Brick

    pygame.display.init()
    pygame.font.init()
    rig.play("den", "library://album/album0")
    ui = UI(rig.app, pygame.display.set_mode((W, H)), ART)
    rig.until(lambda: ui.eject.ready)
    rig.app.state.set("shell", "smoked-band")
    rig.app.deck.reel_speed = lambda: 0  # paused: the reels do not keep it going
    ui.draw()
    ui.draw()
    assert ui.cassette.inside and rig.app.bending and rig.app.pace(False) >= PACE > NORMAL
    for _ in range(2000):
        if not rig.app.bending:
            break
        ui.draw()
    assert ui.cassette.inside.settled and not rig.app.bending


def test_on_the_gpu_path_a_see_through_shell_is_solid_on_the_frame(gpu):
    from tapedeck.ui import TAPE_AT

    ui, screen = gpu
    ui.app.state.set("shell", "clear")
    ui.show(screen)
    c = ui.cassette
    assert c.inside is not None
    c.inside.bake.finish()
    ui.show(screen)
    for xy in ((496, 100), (REELS[0][0] - 90, REELS[0][1]), c.windows[0].center):
        assert screen.surface.get_at((TAPE_AT[0] + xy[0], TAPE_AT[1] + xy[1])).a == 255


def test_bending_while_the_tape_is_not_on_view_draws_the_reels_again(tape, monkeypatch):
    from tapedeck import cassette

    monkeypatch.setattr(cassette, "FIRST_MS", 0.01)  # a step at a time, so the reels are made before it is all bent
    tape.use("clear")
    label(tape)
    tape.draw(tape.screen, (16, 10), 0.4)
    tape.move(tape.screen, (16, 10), 0.4)
    assert any(k[0] == 0 for k in tape._spun)
    while tape.bending:
        tape.bend(50)
    assert not any(k[0] == 0 for k in tape._spun)  # made over the unbent inside: made again
