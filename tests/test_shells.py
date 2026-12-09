"""The tape shells (SHELL) and their labels (STICKER)."""

import json
from pathlib import Path

import pygame
import pytest

from tapedeck.cassette import ORIGINAL, PLATE_AT, REELS, Cassette, kinds
from tapedeck.eject import AT as TAPE_AT
from tapedeck.seethrough import MAPS, Still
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
    made.close()
    pygame.display.quit()


def label(c, title="One", sub="Artist, Album", cover=None, liked=False):
    c.set_label((c.font,) * 3, title, sub, (200, 40, 40), cover, lambda f, t, w: t, "key", 1990, liked)


def at(picture, xy):
    return tuple(picture.get_at(xy))


def bent(tape, name, progress=0.0):
    """A see-through shell with its bent inside, made in the background as once the tape is home."""
    tape.use(name)
    tape.prepare(name, progress)
    tape._making[name].join()
    assert tape.ripen()
    tape.finish(progress)  # the packs where the song is
    return tape.inside


def test_every_shell_has_its_pictures():
    assert list(kinds(ART))[0] == ORIGINAL and list(kinds(ART))[1:] == list(SPECS)
    shells = ART / "shells"
    for s in INFO["shells"]:
        assert (shells / f"{s['file']}.jpg").is_file() and (shells / f"{s['file']}-mask.png").is_file()
        assert (shells / f"pack-{s['tape']}.png").is_file()
        assert s["window"] in INFO["windows"] and s["label"] in ("art", "strip")
        if s.get("glass"):
            for name in (s["back"], s["veil"], *(f"{s['name']}-{m}.png" for m in MAPS)):
                assert (shells / "glass" / name).is_file(), name
    assert not (ART / "labels-holes").exists()
    for name in ("strip.png", "strip-shade.png", "strip-low.png", "strip-low-shade.png"):
        assert (shells / name).is_file()
    assert (ART / "fonts" / "Caveat.ttf").is_file() and (ART / "deck" / "deck.jpg").is_file()


def test_no_shell_has_a_small_window_or_none():
    """Chris: no tiny windows, and no shell with only the hub holes. A solid shell has the full-size window."""
    assert INFO["windows"] == {"standard": [380, 203, 236, 124]}
    assert {s["window"] for s in INFO["shells"]} == {"standard"}
    assert not {"white-small", "ceramic", "black-hi"} & set(SPECS)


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


def test_a_strip_shell_has_the_artwork_label_unless_its_real_label_is_chosen(tape):
    """Chris: the artwork labels by default, on every shell; the shell's real label is an option."""
    name = next(n for n, s in SPECS.items() if s["label"] == "strip" and n in SOLID)
    tape.use(name, "real")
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
    assert tape.use(name, "art")
    cover = pygame.Surface(tape.face, pygame.SRCALPHA)
    cover.fill((255, 0, 0, 255))
    label(tape, cover=cover)
    big = at(tape.front, below)
    assert big != at(bare, below) and big[0] > 120 and big[0] > big[1] * 2


def test_a_liked_song_has_its_heart_on_a_strip_shell_too(tape):
    tape.use(next(n for n, s in SPECS.items() if s["label"] == "strip"), "real")
    label(tape)
    plain = tape.front.copy()
    label(tape, liked=True)
    assert pygame.image.tobytes(plain, "RGBA") != pygame.image.tobytes(tape.front, "RGBA")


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


def test_random_picks_the_shell_of_a_song_nobody_saw_coming_ahead(rig):
    """Master: at an album's end the queue does not say what comes next. Random picks the shell that song will get
    ahead of time, so its tape loads ahead all the same; the songs the queue names keep their own shell."""
    import zlib

    from tapedeck.app import SHELLS

    rig.app.state.set("shell", "random")
    last = rig.app.shell_for("Last|Artist|Album")
    spare = rig.app.next_shell("Last|Artist|Album")
    assert rig.app.next_shell("Last|Artist|Album") == spare and rig.app.shell_for("Last|Artist|Album") == last
    assert rig.app.shell_for("First|Other|New album") == spare == rig.app.shell_for("First|Other|New album")
    names = list(SHELLS)
    assert rig.app.shell_for("Second|Other|New album") == names[zlib.crc32(b"Second|Other|New album") % len(names)]
    rig.app.state.set("shell", "white")
    assert rig.app.next_shell("Second|Other|New album") == "white"


def test_unknown_options_fall_back(rig):
    from tapedeck.app import SHELLS

    for key, value in (("shell", "gone"), ("sticker", "gone")):
        rig.app.state.set(key, value)
    assert (rig.app.shell, rig.app.sticker) == ("random", "art")  # a shell for each song by default: Chris
    rig.app.state.set("shell", "black-label")  # a shell that has gone (Chris did not like it)
    assert rig.app.shell == "random" and rig.app.shell_for("Song|Artist|Album") in SHELLS


def test_the_tape_rows_step_the_sticker(rig):
    from test_sections import open_section, to_row

    open_section(rig, "tape")
    to_row(rig, "STICKER")
    assert rig.app.sticker == "art"  # the artwork label by default
    rig.press("a")
    assert rig.app.sticker == "real" and rig.app.state.get("sticker") == "real"
    assert "LIGHT" not in [r[0] for k in ("music", "tape", "screen") for r in rig.app.section_rows(k)]  # the dark deck only: Chris


def test_the_playing_screen_redraws_when_the_shell_changes(rig):
    from tapedeck.ui import H, UI, W

    pygame.display.init()
    pygame.font.init()
    rig.play("den", "library://album/album0")
    ui = UI(rig.app, pygame.display.set_mode((W, H)), ART)
    rig.until(lambda: ui.eject.ready)
    rig.app.state.set("shell", "black-matte")
    ui.draw()
    black = pygame.image.tobytes(ui.screen, "RGB")
    assert ui.cassette.shell == "black-matte"
    rig.app.state.set("shell", "white")
    ui.draw()
    assert ui.cassette.shell == "white" and pygame.image.tobytes(ui.screen, "RGB") != black


def test_on_the_gpu_path_a_shell_has_holes_and_the_reels_show_through_them(gpu):
    from tapedeck import pixels
    from tapedeck.ui import TAPE_AT

    ui, screen = gpu
    ui.app.state.set("shell", "black-matte")
    ui.show(screen)
    c = ui.cassette
    assert c.shell == "black-matte"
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
    assert {"clear", "smoked-band", "metal-view"} <= set(SEE) and len(SOLID) == 8 and "black-label" not in SPECS


@pytest.mark.parametrize("name", SEE)
def test_a_see_through_shell_has_nothing_past_its_edge(tape, name):
    """Round the shell it is black, as the deck is round every tape: its back too, not only its front."""
    back = pygame.image.load(str(ART / "shells" / "glass" / SPECS[name]["back"]))
    veil = pygame.image.load(str(ART / "shells" / "glass" / SPECS[name]["veil"]))
    for xy in ((1, 1), (back.get_width() - 2, 1), (1, back.get_height() - 2)):  # the round corners
        assert max(back.get_at(xy)[:3]) < 16 and veil.get_at(xy).a < 16


def test_a_see_through_shell_bends_what_is_behind_it(tape):
    tape.use("clear")
    assert tape.inside.glass is None and not tape.inside.settled  # unbent at first: quick to put on
    inside = bent(tape, "clear", 0.4)
    label(tape)
    tape.draw(tape.screen, (16, 10), 0.4)
    flat = inside.behind
    assert inside.settled and not tape.bending
    curved = pygame.image.tobytes(inside.view, "RGB")
    assert curved != pygame.image.tobytes(flat, "RGB")
    # and the holes show the deck as the back has it: no plastic in them
    x, y = REELS[0]
    assert inside.view.get_at((x, y + 40)) == flat.get_at((x, y + 40))


def test_when_a_pack_grows_only_its_part_is_bent_again_and_drawn(tape, monkeypatch):
    from tapedeck import cassette

    monkeypatch.setattr(cassette, "BEND_MS", 0.01)  # a step a frame: the PC is many times quicker than the Brick
    bent(tape, "clear", 0.1)
    label(tape)
    tape.draw(tape.screen, (16, 10), 0.1)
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


def test_a_see_through_tape_moves_in_its_travel_look_bent_over_a_soft_dark_deck(tape):
    """Chris: unbent as it moved, the light bending came on only once it had sat a moment, and went off before it
    came out; bent over the deck at rest, the deck's mechanism went with it. Its travel look is bent too, over a
    soft, dark deck that has nothing sharp to go with it, and it is solid: the moving deck shows only in its holes."""
    tape.use("clear", "real")  # its own strip, not the artwork over its face
    label(tape)
    rest, travel = bent(tape, "clear", 0.4), tape.travel
    assert travel.settled and travel is not rest
    whole = tape.whole(0.4)
    x, y = REELS[0]
    assert whole.get_at((512, 540)).a == 255  # where the heads are: the soft deck, through the plastic, bent
    assert whole.get_at((x, y)).a < 16  # the hub's middle: the deck's sprocket shows through, as on the solid shells
    assert whole.get_at((x - 90, y)).a > 250  # a pack: solid
    assert whole.get_at((2, 2)).a < 16  # nothing past the corner
    assert pygame.image.tobytes(travel.view, "RGB") != pygame.image.tobytes(travel.behind, "RGB")  # bent
    # the deck behind it is soft and dark: far less fine detail, and less light, than the deck itself
    deck = pygame.image.load(str(ART / "deck" / "deck.jpg")).subsurface(pygame.Rect(TAPE_AT, tape.size))
    soft = tape._soft_deck()
    detail = lambda s: sum(abs(s.get_at((px, y))[1] - s.get_at((px + 1, y))[1]) for px in range(100, 900, 2) for y in (150, 300, 450))  # noqa: E731
    assert detail(soft) * 8 < detail(deck)
    assert pygame.transform.average_color(soft)[1] < pygame.transform.average_color(deck)[1] * 0.6


def test_a_see_through_shell_has_both_looks_made_in_the_background_as_a_tape_starts(tape):
    tape.use("white")
    tape.prepare("clear", 0.3)
    tape._making["clear"].join()
    tape.use("clear")
    assert tape.inside.settled and tape.travel.settled and not tape.bending  # as pictures, made ahead
    assert tape.inside.sizes == tape.travel.sizes == tape._sizes(0.0)  # the packs follow the song from there
    tape.prepare("clear", 0.3)  # home: its glass goes on, to bend on from those pictures
    tape._making["clear"].join()
    assert not tape.ripen()  # nothing to see changes
    assert tape.inside.glass is not None and tape.inside.glass is tape.travel.glass  # made once for both
    assert tape.inside.settled and tape.travel.settled


def test_a_see_through_look_is_made_in_short_goes_so_the_reels_keep_their_frames(tape, monkeypatch):
    """Made in one go, it held the frames up: on the PC the old tape went out in 43 frames, not 80."""
    from brick_ui import glass

    from tapedeck import cassette

    goes, rests = [], []
    real = glass.Bake.work
    monkeypatch.setattr(glass.Bake, "work", lambda self, ms=3.0: goes.append(ms) or real(self, ms))
    monkeypatch.setattr(cassette.time, "sleep", lambda s: rests.append(s))
    monkeypatch.setattr(cassette, "MAKE_MS", 0.5)  # the PC is many times quicker than the Brick
    tape.prepare("clear", 0.3)
    tape._making["clear"].join()
    assert len(goes) > 2 and max(goes) <= cassette.MAKE_MS and len(rests) == len(goes) - 2  # two looks
    tape.use("clear")
    assert tape.inside.settled


def test_the_tape_screen_keeps_frames_coming_while_a_shell_bends(rig, monkeypatch):
    from tapedeck import cassette
    from tapedeck.power import NORMAL, REELS as PACE
    from tapedeck.ui import H, UI, W

    monkeypatch.setattr(cassette, "BEND_MS", 0.01)  # a step a frame: the PC is many times quicker than the Brick

    pygame.display.init()
    pygame.font.init()
    rig.play("den", "library://album/album0")
    ui = UI(rig.app, pygame.display.set_mode((W, H)), ART)
    rig.until(lambda: ui.eject.ready)
    rig.app.state.set("shell", "smoked-band")
    rig.app.deck.reel_speed = lambda: 0  # paused: the reels do not keep it going
    ui.draw()
    while ui.cassette._making or ui.cassette.inside.bake is None:  # the next tape first, then this one's glass
        for thread in list(ui.cassette._making.values()):
            thread.join()
        ui.draw()  # its bent looks go in
    ui.cassette.inside.bake.dirty(ui.cassette.windows[0].inflate(200, 200))  # as when a pack grows
    ui.draw()
    assert ui.cassette.inside.glass and rig.app.bending and rig.app.pace(False) >= PACE > NORMAL
    for _ in range(20000):  # about 450 steps with numpy, 3600 without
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
    assert c.inside is not None  # unbent at first, and solid all the same
    ui.show(screen)
    for xy in ((496, 100), (REELS[0][0] - 90, REELS[0][1]), c.windows[0].center):
        assert screen.surface.get_at((TAPE_AT[0] + xy[0], TAPE_AT[1] + xy[1])).a == 255


def test_bending_while_the_tape_is_not_on_view_draws_the_reels_again(tape, monkeypatch):
    from tapedeck import cassette

    monkeypatch.setattr(cassette, "BEND_MS", 0.01)  # a step at a time, so the reels are made before it is all bent
    bent(tape, "clear", 0.4)
    label(tape)
    tape.draw(tape.screen, (16, 10), 0.4)
    tape.inside.bake.dirty(tape.windows[0].inflate(40, 40))
    tape.move(tape.screen, (16, 10), 0.4)
    assert any(k[0] == 0 for k in tape._spun)
    while tape.inside.bake.busy:
        tape.bend(50)
    assert not any(k[0] == 0 for k in tape._spun)  # made over the unbent inside: made again


def test_a_see_through_shell_is_made_in_the_background_before_it_goes_on(tape):
    tape.use("black-matte")
    tape.prepare("smoked-band")
    tape.prepare("smoked-band")  # once
    tape._making["smoked-band"].join()
    tape.use("smoked-band")
    assert (tape.inside, tape.travel) == tape._stills["smoked-band"] and not tape._making  # its pictures, at once
    assert isinstance(tape.inside, Still) and tape.inside.settled and tape.travel.settled
    tape.prepare("smoked-band")  # home: the looks with their glass, from those pictures
    tape._making["smoked-band"].join()
    assert not tape.ripen() and (tape.inside, tape.travel) == tape._benders["smoked-band"]
    assert tape.inside.glass is not None and tape.inside.settled
    tape.prepare("smoked-band")  # already made: nothing to do
    tape.prepare("white")  # a solid shell: nothing to make
    assert not tape._making


def test_a_tape_nobody_loaded_ahead_takes_its_kept_looks_from_the_card_not_unbent_ones(tape, tmp_path):
    """Master: a new album, or the shell changed at the skip: nothing was loaded ahead. Its looks kept on the card
    are bent already and load quicker than unbent ones are made (on a Brick about 90 ms against 155)."""
    maker = Cassette(ART, 1.0, tmp_path)
    maker.idle = True  # as an install's premake: a shell not wanted yet is made while the tape sits
    maker._stills_of(SPECS["smoked-band"], 0.0, hold=False)
    fresh = Cassette(ART, 1.0, tmp_path)
    fresh.use("smoked-band")
    assert isinstance(fresh.inside, Still) and fresh.inside.settled and fresh.travel.settled and not fresh._unbent
    assert (fresh.inside, fresh.travel) == fresh._stills["smoked-band"]
    fresh.use("clear")  # not on the card: unbent for now
    assert set(fresh._unbent) == {"clear"} and not fresh.inside.settled


def test_looks_made_for_a_song_part_way_through_bend_on_to_its_packs(tape, tmp_path):
    """Codex: a paused song part way through, its looks from the card: they kept the packs of a song's start, and
    nothing moved (paused), so the wrong packs showed for good. They bend on to where the song is."""
    maker = Cassette(ART, 1.0, tmp_path)
    maker.idle = True
    maker._stills_of(SPECS["smoked-band"], 0.0, hold=False)
    paused = Cassette(ART, 1.0, tmp_path)
    paused.use("smoked-band")
    paused.prepare("smoked-band", 0.6)
    paused._making["smoked-band"].join()
    paused.ripen()
    assert paused.bending  # so the frames go on (paused, the reels do not turn) until the packs are right
    screen = pygame.Surface(paused.size, pygame.SRCALPHA)
    for _ in range(2000):  # what the UI does while it bends: each frame, the windows that changed
        if not paused.bending:
            break
        paused.move(screen, (0, 0), 0.6)
    assert not paused.bending
    assert paused.inside.sizes == paused.travel.sizes == paused._sizes(0.6)


def test_only_this_tapes_and_the_next_tapes_looks_are_held(tape):
    """Master: memory climbed on a Brick over 20 skips. Each shell's looks hold MBs: only this tape's and the next's
    are held (one made for a song that went is let go; on the card it is kept, so it loads at once if it comes back),
    and a shell's unbent looks only until it has its made ones."""
    tape.use("black-matte")
    tape.prepare("smoked-band")
    tape.prepare("clear")  # the song changed while it was being made: one at a time
    assert list(tape._making) == ["smoked-band"]
    tape._making["smoked-band"].join()
    tape.prepare("clear")
    assert list(tape._making) == ["clear"]
    tape._making["clear"].join()
    assert set(tape._stills) == {"clear"}  # smoked-band's song went
    tape.use("clear")
    tape.ahead("smoked-label", "art", "key", 1990)
    tape._ahead.join()
    assert set(tape._stills) == {"clear", "smoked-label"}
    tape.use("smoked-label")
    tape.ahead("smoked-band", "art", "key", 1990)
    tape._ahead.join()
    assert set(tape._stills) == {"smoked-label", "smoked-band"}
    tape.use("smoked-wide")  # nothing made for it yet: unbent for now
    assert set(tape._unbent) == {"smoked-wide"}
    tape.prepare("smoked-wide")
    tape._making["smoked-wide"].join()
    assert tape.ripen() and not tape._unbent


def test_a_see_through_tape_fades_into_its_travel_look_goes_out_and_in_in_it_then_fades_into_its_look_at_rest(rig):
    """Chris: the bending effect never goes off. Before it comes out it fades from its look at rest into its travel
    look, it moves in that, and once home it fades back into its look at rest, ready by then."""
    from tapedeck.eject import DROP, FAST, IN, LAY, OUT, POP, PRESS, SLIDE, WAIT
    from tapedeck.ui import H, LAND, TURN, UI, W
    from test_eject import new_song

    pygame.display.init()
    pygame.font.init()
    rig.play("den", "library://album/album0")
    rig.app.state.set("shell", "clear")
    ui = UI(rig.app, pygame.display.set_mode((W, H)), ART)
    rig.until(lambda: ui.eject.ready)
    ui.now = [100.0]
    ui._clock = lambda: ui.now[0]
    ui.draw()
    ui.cassette._making["clear"].join()
    ui.draw()  # its bent looks go in, with a fade
    ui.now[0] += LAND + 0.01
    ui.draw()
    assert not ui._old and ui.cassette.inside.settled
    rest = ui.screen.copy()
    new_song(rig, ui)
    assert ui.eject.kind == OUT and ui._old and ui._fading == TURN  # fading into its travel look, not moving yet
    assert ui._later and ui.cassette._ahead_key  # loaded as it sat, so it is ready now; nothing is loaded as it fades
    tape = lambda: pygame.image.tobytes(ui.screen.subsurface(pygame.Rect(TAPE_AT, ui.cassette.size)), "RGB")  # noqa: E731
    seen = [pygame.image.tobytes(rest.subsurface(pygame.Rect(TAPE_AT, ui.cassette.size)), "RGB")]
    start, steps, real = ui._faded, [], ui.eject.step
    ui.eject.step = lambda *a: steps.append(1) or real(*a)
    for k in (0.5, 0.95):
        ui.now[0] = start + TURN * k
        shown = ui.draw()
        assert ui.eject.kind == OUT and ui._old
        assert shown == [pygame.Rect(TAPE_AT, ui.cassette.size)]  # only the tape is blended and shown
        seen.append(tape())
    assert not steps  # the tape sits as it was drawn: not drawn again each frame
    del ui.eject.step
    assert len(set(seen)) == 3  # from its look at rest, through half and half, into its travel look
    ui.now[0] = start + TURN + 0.01
    ui.draw()
    assert ui.eject.kind == OUT and not ui._old  # now it comes out
    ui.draw()
    assert not ui._later and ui.cassette._ahead_key  # loading from the next frame, as it slides out
    ui.now[0] += (POP + WAIT + SLIDE) / FAST + 0.01
    ui.draw()
    assert ui.eject.kind == IN and ui.cassette.travel.settled  # in, in its travel look, bent
    ui.now[0] += (DROP + LAY + PRESS) / FAST + 0.01
    ui.draw()
    assert ui.eject.kind is None and ui._old and ui._fading == LAND and ui.cassette.inside.settled  # home: into its look
    ui.now[0] += LAND + 0.01
    ui.draw()
    ui.draw()
    assert not ui._old  # and no second fade: it was ready when it landed


def test_the_travel_looks_packs_follow_the_song_once_the_look_at_rest_is_bent(tape, monkeypatch):
    """It goes out in its travel look, so its packs must be where the song has got to by then."""
    bent(tape, "clear", 0.0)
    label(tape)
    tape.draw(tape.screen, (16, 10), 0.0)
    progress = 0.0
    while tape._sizes(progress) == tape._sizes(0.0):
        progress += 0.002
    for _ in range(2000):
        tape.move(tape.screen, (16, 10), progress)
        if tape.travel.sizes == tape._sizes(progress) and not tape.bending:
            break
    assert tape.travel.sizes == tape.inside.sizes == tape._sizes(progress) and not tape.bending


def test_a_see_through_shells_looks_are_kept_on_the_card_and_load_at_once(tmp_path, monkeypatch):
    """Bending a look takes about a second on a Brick: once made, each is kept, and next time only loaded."""
    from brick_ui import glass

    first = Cassette(ART, 1.0, tmp_path)
    first.prepare("clear-band")
    first._making["clear-band"].join()
    kept = sorted(p.name.split("-")[2] for p in tmp_path.glob("clear-band-*.look"))
    assert kept == ["rest", "travel"]
    made = [pygame.image.tobytes(i.view, "RGB") for i in first._stills["clear-band"]]
    bends = []
    real = glass.Bake.work
    monkeypatch.setattr(glass.Bake, "work", lambda self, ms=3.0: bends.append(ms) or real(self, ms))
    again = Cassette(ART, 1.0, tmp_path)
    again.use("clear-band")  # on the card: its pictures at once, bent
    assert isinstance(again.inside, Still) and again.inside.settled and again.travel.settled
    assert [pygame.image.tobytes(i.view, "RGB") for i in (again.inside, again.travel)] == made
    again.prepare("clear-band")
    again._making["clear-band"].join()
    assert not again.ripen() and (again.inside, again.travel) == again._benders["clear-band"]  # nothing to see change
    assert [pygame.image.tobytes(i.view, "RGB") for i in (again.inside, again.travel)] == made
    assert not bends  # loaded, not bent again
    again.move(pygame.Surface((1024, 768)), (16, 10), 0.0)  # the glass goes on, and there is nothing to bend
    assert again.inside.glass is not None and not again.bending and not bends


def test_a_kept_look_is_made_again_when_anything_that_goes_into_it_changes(tmp_path, monkeypatch):
    from tapedeck import seethrough

    first = Cassette(ART, 1.0, tmp_path)
    first.prepare("clear")
    first._making["clear"].join()
    monkeypatch.setattr(seethrough, "BAKE", seethrough.BAKE + 1)
    again = Cassette(ART, 1.0, tmp_path)
    again.use("clear")
    again.prepare("clear")
    again._making["clear"].join()
    assert again.ripen() and again.inside.settled
    assert [len(list(tmp_path.glob(f"clear-{kind}-*.look"))) for kind in ("rest", "travel")] == [1, 1]  # the old gone
    assert Cassette(ART, 1.0, tmp_path)._kept.load(ART / "shells", SPECS["clear"], "rest", (8, 8), (992, 584)) is None


def test_the_kept_looks_take_no_more_than_their_room_on_the_card(tmp_path, monkeypatch):
    from tapedeck import seethrough

    monkeypatch.setattr(seethrough, "KEEP_MB", 2.5)  # room for about two
    (tmp_path / "half.tmp").write_bytes(b"x")  # left half written
    tape = Cassette(ART, 1.0, tmp_path)
    for name in ("clear", "clear-band"):
        tape.prepare(name)
        tape._making[name].join()
    kept = sorted(p.name for p in tmp_path.iterdir())
    assert len(kept) == 2 and all(n.startswith("clear-band-") for n in kept)  # the newest kept, the oldest gone


def test_the_kept_looks_are_next_to_the_state_not_in_the_code_an_install_replaces(rig):
    from tapedeck.ui import H, UI, W

    pygame.display.init()
    ui = UI(rig.app, pygame.display.set_mode((W, H)), ART)
    assert ui.cassette._kept.folder == rig.app.state.path.parent / "cache"
    gitignore = (Path(__file__).parent.parent / ".gitignore").read_text().split()
    assert "cache/" in gitignore


def test_an_install_can_make_all_the_looks_with_no_screen_and_the_app_only_loads_them(tmp_path, monkeypatch):
    """main.py --premake, run by an install with Tape Deck closed: its first run has them all, and none go in plain."""
    from brick_ui import glass

    from tapedeck import pixels, warm
    from tapedeck.ui import SCALE

    monkeypatch.setattr(pixels, "FRAME", None)
    pygame.display.quit()  # no screen, as on a Brick with the app closed
    said = []
    assert warm.premake(ART, tmp_path / "warm", said.append) == 0
    pygame.display.init()  # made as the app makes them (the GPU path's layout): the same to the byte
    monkeypatch.setattr(pixels, "FRAME", pygame.Surface((1024, 768), pygame.SRCALPHA, 32))
    app = Cassette(ART, SCALE, tmp_path / "app")
    app.idle = True
    spec, sizes = SPECS["smoked-band"], app._sizes(0.0)
    app._stills_of(spec, 0.0, hold=False)
    for kind, form in (("rest", "RGB"), ("travel", "RGBA")):
        made = [Cassette(ART, SCALE, tmp_path / d)._kept.load(ART / "shells", spec, kind, sizes, app.size) for d in ("warm", "app")]
        assert pygame.image.tobytes(made[0], form) == pygame.image.tobytes(made[1], form), kind
    tmp_path = tmp_path / "warm"
    assert said[-1].startswith(f"premake: {len(SEE)} made, 0 failed")
    for name in SEE:
        assert [len(list(tmp_path.glob(f"{name}-{kind}-*.look"))) for kind in ("rest", "travel")] == [1, 1], name
    assert warm.premake(ART, tmp_path, said.append) == 0 and said[-1].startswith("premake: 0 made")  # once only
    bends = []
    real = glass.Bake.work
    monkeypatch.setattr(glass.Bake, "work", lambda self, ms=3.0: bends.append(ms) or real(self, ms))
    tape = Cassette(ART, SCALE, tmp_path)
    for name in SEE:
        tape._stills_of(SPECS[name])
    assert not bends  # all loaded, none bent again


@pytest.mark.premake
def test_the_see_through_shells_are_all_made_and_kept_while_the_tape_sits(tmp_path, monkeypatch):
    from tapedeck import cassette

    monkeypatch.setattr(cassette, "IDLE_REST", 0.0)
    tape = Cassette(ART, 1.0, tmp_path)
    tape.use("white")
    tape.prepare("white")  # not idle: nothing
    assert tape._premaking is None
    tape.idle = True
    tape.prepare("white")
    tape._premaking.join(120)
    for name in SEE:
        assert [len(list(tmp_path.glob(f"{name}-{kind}-*.look"))) for kind in ("rest", "travel")] == [1, 1], name
    assert not tape._stills and not tape._benders  # only kept, not held


@pytest.mark.premake
def test_closing_stops_the_work_in_the_background_before_the_screen_goes(tmp_path, monkeypatch):
    """Pictures made as the screen closed could crash Tape Deck as it quit."""
    import threading

    from brick_ui import glass

    from tapedeck import cassette

    monkeypatch.setattr(cassette, "IDLE_REST", 0.01)
    monkeypatch.setattr(cassette, "MAKE_MS", 0.2)
    going = threading.Event()
    real = glass.Bake.work
    monkeypatch.setattr(glass.Bake, "work", lambda self, ms=3.0: going.set() or real(self, ms))
    tape = Cassette(ART, 1.0, tmp_path)
    tape.use("white")
    tape.idle = True
    tape._premake()
    assert going.wait(60)  # bending a look
    tape.close()
    assert not tape._premaking.is_alive()
    assert len(list(tmp_path.glob("*.look"))) < 2 * len(SEE)  # stopped part way, not run to the end


@pytest.mark.premake
def test_making_shells_not_wanted_yet_stops_while_a_tape_moves(tmp_path, monkeypatch):
    """A skip while they are being made: the slide has the Brick to itself."""
    import threading
    import time

    from brick_ui import glass

    from tapedeck import cassette

    monkeypatch.setattr(cassette, "IDLE_REST", 0.0)
    monkeypatch.setattr(cassette, "MAKE_MS", 0.2)
    goes, moving = [], threading.Event()
    real = glass.Bake.work

    def work(self, ms=3.0):
        goes.append(moving.is_set())
        if len(goes) == 5:
            tape.idle = False  # a skip: the tape starts to move
            moving.set()
        return real(self, ms)

    monkeypatch.setattr(glass.Bake, "work", work)
    tape = Cassette(ART, 1.0, tmp_path)
    tape.use("white")
    tape.idle = True
    tape._premake()
    moving.wait(60)
    time.sleep(0.3)
    stopped = len(goes)
    time.sleep(0.3)
    assert len(goes) == stopped and goes.count(True) <= 1  # at most the go it was in
    tape.idle = True
    tape._premaking.join(120)
    assert len(goes) > stopped


def test_making_shells_not_wanted_yet_loads_nothing_while_a_tape_moves(tmp_path, monkeypatch):
    """Master: on a new card its loading (glass, pictures), not just its bending, cost a Brick a 160 ms frame as
    the tape moved."""
    import threading
    import time

    from tapedeck import cassette

    loaded, real = [], cassette.make_glass
    monkeypatch.setattr(cassette, "make_glass", lambda *a: loaded.append(1) or real(*a))
    tape = Cassette(ART, 1.0, tmp_path)
    tape.idle = False  # a tape moves
    maker = threading.Thread(target=tape._stills_of, args=(SPECS["smoked-band"], 0.0, False), daemon=True)
    maker.start()
    time.sleep(0.3)
    assert not loaded and maker.is_alive()
    tape.idle = True  # home again
    maker.join(120)
    assert loaded and not maker.is_alive()


@pytest.mark.premake
def test_a_new_card_makes_this_tape_and_the_next_first(tmp_path, monkeypatch):
    """After an install the card has none kept: this tape's and the next tape's looks are made before the rest."""
    from tapedeck import cassette

    monkeypatch.setattr(cassette, "IDLE_REST", 0.0)
    made, real = [], Cassette._stills_of
    monkeypatch.setattr(Cassette, "_stills_of", lambda self, spec, *a, **k: made.append(spec["name"]) or real(self, spec, *a, **k))
    tape = Cassette(ART, 1.0, tmp_path)
    tape.use("smoked-band")
    tape._ahead_key = ("clear-band", "art", "", None)  # the next song's shell, as the queue said
    tape.idle = True
    tape._premake()
    tape._premaking.join(120)
    assert made[:2] == ["smoked-band", "clear-band"] and sorted(made) == sorted(SEE)


def test_the_next_tape_is_loaded_ahead_so_putting_it_on_reads_nothing(tape, monkeypatch):
    """On a Brick, loading the shell, its pack and its label's wear was most of the ~0.5 s the deck stood empty."""
    tape.use("white")
    tape.ahead("smoked-band", "art", "Album", 1990)
    tape._ahead.join()
    tape.ahead("smoked-band", "art", "Album", 1990)  # once
    assert not tape._ahead.is_alive()

    def nothing(*a, **k):
        raise AssertionError("read from the card as it went on")

    monkeypatch.setattr(pygame.image, "load", nothing)
    assert tape.use("smoked-band")
    tape.set_label((tape.font,) * 3, "One", "Artist, Album", (200, 40, 40), None, lambda f, t, w: t, "Album", 1990)
    assert isinstance(tape.inside, Still) and tape.inside.settled and tape.travel.settled  # both looks, made ahead


def test_on_brick_speed_the_packs_keep_up_with_the_song(tape, monkeypatch):
    """Chris: the tape on a see-through shell stopped going from one reel to the other. On the Brick a bend step
    takes about 1.1 ms (0.9 a ms, measured), and the packs fell behind. Here the bake runs at that speed.
    That rate is for numpy's steps, as on the Brick: without numpy a step is far smaller, so it does not apply."""
    pytest.importorskip("numpy")
    from brick_ui import glass

    real = glass.Bake.work

    def brick(self, ms=3.0):
        for _ in range(max(1, int(ms * 0.9))):
            if not self.busy:
                break
            real(self, 0.0)
        return self.busy

    monkeypatch.setattr(glass.Bake, "work", brick)
    bent(tape, "clear", 0.0)
    frames = 3 * 60 * 24  # a three minute song, at the reels' pace
    worst = 0
    for f in range(frames):
        tape.move(tape.screen, (16, 10), f / frames)
        worst = max(worst, *(abs(a - b) for a, b in zip(tape.inside.sizes, tape._sizes(f / frames))))
    assert worst <= 16  # a step or two behind at most (at 3 ms a frame, 24 px and growing)


def test_the_queue_says_which_song_is_coming(rig):
    rig.play("den", "library://album/album0")
    rig.until(lambda: rig.app.deck.coming())
    title, artist, album, year = rig.app.deck.coming()
    assert title and title != rig.app.deck.now().title


def test_the_next_tape_loads_as_soon_as_this_one_is_home(rig, monkeypatch):
    """So that a skip has it ready: loaded as the old tape went out, it cost the slide its frames on a Brick."""
    from tapedeck.ui import H, UI, W

    pygame.display.init()
    pygame.font.init()
    rig.play("den", "library://album/album0")
    rig.app.state.set("shell", "random")
    ui = UI(rig.app, pygame.display.set_mode((W, H)), ART)
    rig.until(lambda: ui.eject.ready and rig.app.deck.coming())
    asked = []
    monkeypatch.setattr(ui.cassette, "ahead", lambda *a: asked.append(a))
    ui.draw()
    title, artist, album, year = rig.app.deck.coming()
    assert asked and asked[-1] == (rig.app.shell_for(f"{title}|{artist}|{album}"), rig.app.sticker, album or title, year, False)


def test_at_an_albums_end_the_shell_random_picked_for_the_next_song_loads_ahead(rig, monkeypatch):
    """Master: the queue does not say what comes after an album, so the next tape could not load ahead and the
    deck stood empty 0.7 s on a Brick. With Random, the shell the next song will get is picked and loaded ahead."""
    from tapedeck.ui import H, UI, W

    pygame.display.init()
    pygame.font.init()
    rig.play("den", "library://album/album0")
    rig.app.state.set("shell", "random")
    ui = UI(rig.app, pygame.display.set_mode((W, H)), ART)
    rig.until(lambda: ui.eject.ready)
    monkeypatch.setattr(rig.app.deck, "coming", lambda: None)
    asked = []
    monkeypatch.setattr(ui.cassette, "ahead", lambda *a: asked.append(a))
    ui.draw()
    n = rig.app.deck.now()
    song = "|".join(str(x or "") for x in (n.title, n.artist, n.album))
    assert asked and asked[-1] == (rig.app.next_shell(song), rig.app.sticker, None, None)  # its shell, no label yet
    assert rig.app.shell_for("First|Someone|Next album") == asked[-1][0]  # the song that comes gets it
    rig.app.state.set("shell", "white")  # a shell chosen: nothing to pick ahead
    asked.clear()
    ui.draw()
    assert not asked


def test_the_next_tapes_load_waits_while_a_tape_moves_unless_the_song_has_changed(tape):
    """Master, option A: loaded on a guess it waits while a tape moves (it cost the slide its frames on a Brick);
    once the song has changed to it, it loads as the old tape goes out, or the deck stands empty for it (0.7 s)."""
    import time

    tape.use("white")
    tape.moving = True
    tape.ahead("smoked-band", "art", "Album", 1990)
    tape._ahead.join(0.3)
    assert tape._ahead.is_alive() and "smoked-band" not in tape._fronts  # waits
    tape.ahead("smoked-band", "art", "Album", 1990, urgent=True)  # the song changed to it
    end = time.monotonic() + 10
    while "smoked-band" not in tape._packs.get("smoked-band", {}) and "smoked-band" not in tape._fronts and time.monotonic() < end:
        time.sleep(0.01)
    assert "smoked-band" in tape._fronts  # loaded while the tape moves
    tape.moving = False
    tape._ahead.join()
    tape.moving = True
    tape.ahead("clear", "art", "Other", 1990, urgent=True)  # the song changed, nothing loaded ahead for it
    end = time.monotonic() + 10
    while "clear" not in tape._fronts and time.monotonic() < end:
        time.sleep(0.01)
    assert "clear" in tape._fronts
    tape.moving = False
    tape._ahead.join()


def test_a_see_through_tapes_glass_waits_for_the_next_tape_to_load(tape):
    """Its pictures look right for a while; the next tape loaded first is what a skip needs."""
    import threading

    tape.use("black-matte")
    tape.prepare("smoked-band")
    tape._making["smoked-band"].join()
    tape.use("smoked-band")  # home, in its pictures
    hold = threading.Event()
    tape._ahead = threading.Thread(target=hold.wait, daemon=True)  # the next tape loading
    tape._ahead.start()
    tape.prepare("smoked-band")
    assert not tape._making  # waits
    hold.set()
    tape._ahead.join()
    tape.prepare("smoked-band")
    assert list(tape._making) == ["smoked-band"]  # now its glass
    tape._making["smoked-band"].join()
