import pytest


from fakeserver.fake_ma import TRACKS
from tapedeck.errors import MAError
from tapedeck.likes import Likes, mark_of

ALBUM = "library://album/album0"
URI = "spotify--x://track/a"


def raw(liked=False, more=(), item_id="7"):
    maps = [{"provider_domain": "spotify", "provider_instance": "spotify--x", "item_id": "a", "in_library": liked or None}, *more]
    return {"media_type": "track", "item_id": item_id if liked else "a", "provider": "library" if liked else "spotify--x", "provider_mappings": maps}


class Client:
    def __init__(self):
        self.sent = []

    def call(self, command, done, timeout=0, **args):
        self.sent.append((command, done, args))

    read = call


@pytest.fixture
def likes():
    said = []
    out = Likes(Client(), said.append)
    out.said, out.sent = said, out._client.sent
    return out


def test_what_counts_as_liked():
    assert mark_of(raw()).liked is False and mark_of(raw(True)).liked is True
    assert mark_of(raw(True)).item_id == "7" and mark_of(raw(True)).home == URI
    assert mark_of({**raw(), "media_type": "radio"}) is None and mark_of(None) is None
    other = {"provider_domain": "filesystem_smb", "provider_instance": "filesystem_smb--y", "item_id": "b", "in_library": True}
    assert mark_of({**raw(), "provider": "library", "provider_mappings": [*raw()["provider_mappings"], other]}).liked is False
    assert mark_of({**raw(), "provider_mappings": [other]}) is None


def test_like_then_unlike(likes):
    likes.look(URI)
    likes.sent.pop()[1](raw(), None)
    likes.like(URI)
    command, done, args = likes.sent.pop()
    assert command == "music/library/add_item" and args["item"] == URI and likes.liked(URI)
    likes.unlike(URI)
    likes.like(URI)
    assert not likes.sent and likes.said[-1].startswith("Still saving")
    done(raw(True), None)
    assert likes.said[-1] == "Liked."
    likes.unlike(URI)
    command, done, args = likes.sent.pop()
    assert command == "music/item_by_uri" and args == {"uri": URI}
    done(raw(True, item_id="9"), None)
    command, done, args = likes.sent.pop()
    assert command == "music/library/remove_item" and args == {"media_type": "track", "library_item_id": "9"}  # as it is now
    assert likes.liked(URI) is False
    done(None, None)
    likes.like(URI)
    assert likes.sent.pop()[2]["item"] == URI


def test_a_like_that_fails_asks_what_is_true(likes):
    likes.like(URI)
    likes.sent.pop()[1](None, MAError(22, ""))
    assert likes.said == ["This token is not allowed to do that."] and likes.liked(URI) is None
    likes.sent.pop()[1](raw(), None)
    assert likes.liked(URI) is False


def test_an_answer_from_before_a_like_is_not_used(likes):
    likes.look(URI)
    late = likes.sent.pop()[1]
    likes.like(URI)
    late(raw(), None)
    assert likes.liked(URI)


def test_a_song_saved_in_another_place_is_not_removed(likes):
    other = {"provider_domain": "filesystem_smb", "provider_instance": "filesystem_smb--y", "item_id": "b", "in_library": True}
    likes.look(URI)
    likes.sent.pop()[1](raw(True, [other]), None)
    likes.unlike(URI)
    likes.sent.pop()[1](raw(True, [other]), None)
    assert not likes.sent and "another place" in likes.said[-1]


def test_a_song_liked_by_two_spotify_accounts_is_not_removed(likes):
    other = {"provider_domain": "spotify", "provider_instance": "spotify--two", "item_id": "a", "in_library": True}
    assert mark_of(raw(True, [other])).elsewhere
    first = mark_of({**raw(False, [other]), "provider": "library", "item_id": "7"})
    assert first.home == "spotify--two://track/a" and not first.elsewhere


@pytest.mark.parametrize("answer", [(raw(), None), (None, MAError(-1)), (raw(True) | {"media_type": "radio"}, None), ({**raw(True), "provider_mappings": [{**raw(True)["provider_mappings"][0], "item_id": "b"}]}, None)])
def test_nothing_is_removed_unless_it_is_still_the_same_liked_song(likes, answer):
    likes.look(URI)
    likes.sent.pop()[1](raw(True), None)
    likes.unlike(URI)
    likes.sent.pop()[1](*answer)
    assert not likes.sent and likes.said
    likes.like(URI)
    assert likes.sent  # not stuck


def test_a_library_address_that_has_gone_can_be_liked_again(likes):
    gone = "library://track/7"
    likes.look(gone)
    likes.sent.pop()[1](raw(True), None)
    likes.unlike(gone)
    likes.sent.pop()[1](raw(True), None)
    likes.sent.pop()[1](None, None)
    likes.forget()
    likes.look(gone)
    command, done, args = likes.sent.pop()
    assert args["uri"] == URI
    done(raw(), None)
    likes.like(gone)
    assert likes.sent.pop()[2]["item"] == URI


def test_a_look_that_times_out_keeps_what_was_known(likes):
    likes.look(URI)
    likes.sent.pop()[1](raw(True), None)
    likes.look(URI)
    likes.sent.pop()[1](None, MAError(-2))
    assert likes.liked(URI)
    likes.look(URI)
    likes.sent.pop()[1](None, MAError(2))
    assert likes.liked(URI) is False


def test_another_server_starts_afresh(likes):
    likes.look("library://track/7")
    likes.sent.pop()[1](raw(True), None)
    likes.clear()
    assert likes.liked("library://track/7") is None
    likes.look("library://track/7")
    assert likes.sent.pop()[2]["uri"] == "library://track/7"


def test_unlike_does_nothing_until_it_is_known(likes):
    likes.unlike(URI)
    assert not likes.sent and "Nothing was done" in likes.said[-1]


def rows(rig):
    return [w for w, _, _ in rig.app.menu.rows]


def test_liking_what_is_playing(rig):
    rig.play("den", ALBUM)
    song = rig.deck.song()
    rig.until(lambda: rig.app.likes.liked(song) is False)
    rig.press("logo")
    assert rig.app.menu is None
    rig.until(lambda: rig.deck.toast == "Liked.")
    assert rig.server.likes and rig.app.likes.liked(song)
    rig.press("logo")
    assert rows(rig) == ["Keep it", "Unlike it"] and rig.app.menu.title == rig.deck.now().title
    rig.press("a")
    rig.run(0.2)
    assert rig.app.menu is None and rig.server.likes
    rig.press("logo", "down", "a")
    rig.until(lambda: rig.deck.toast == "Not liked any more.")
    assert not rig.server.likes


def test_the_menu_follows_what_is_true_and_asks_again_when_it_must(rig):
    rig.play("den", ALBUM)
    rig.press("b", "l1")
    rig.until(lambda: rig.app.queue_page.items and not rig.app.queue_page.loading)
    rig.press("down", "select")
    song = rig.app.queue_page.current().uri
    at = rows(rig).index("Like")
    rig.server.likes.add(song.rsplit("/", 1)[1])
    rig.app.likes.forget()
    rig.until(lambda: rows(rig)[at] == "Unlike")
    rig.app.likes.forget()
    rig.until(lambda: rig.app.likes.liked(song) and rows(rig)[at] == "Unlike")


def test_changing_server_forgets_likes(rig):
    rig.play("den", ALBUM)
    song = rig.deck.song()
    rig.until(lambda: rig.app.likes.liked(song) is False)
    rig.app.likes._homes[song] = "wrong"
    rig.client.server_info = {**rig.client.server_info, "server_id": "another"}
    rig.app.tick()
    assert rig.app.likes._homes == {}


def test_radio_can_not_be_liked(rig):
    rig.play("den", "library://radio/radio0")
    assert rig.deck.song() == ""
    rig.press("logo")
    assert rig.deck.toast == "Only Spotify songs can be liked." and rig.app.menu is None


def test_liking_from_a_list_and_the_queue(rig):
    rig.play("den", ALBUM)
    rig.press("b", "l1")
    rig.until(lambda: rig.app.queue_page.items and not rig.app.queue_page.loading)
    rig.press("down", "select")
    at = rows(rig).index("Like")
    rig.press(*["down"] * at, "a")
    rig.until(lambda: rig.deck.toast == "Liked.")
    rig.press("r1")
    rig.app.shelf.switch(3)
    rig.until(lambda: rig.app.shelf.page.items and not rig.app.shelf.page.loading)
    rig.press("select")
    assert "Like" not in rows(rig)  # an album


def test_a_song_liked_in_another_app_is_seen_when_it_comes_round_again(rig):
    rig.play("den", ALBUM)
    first = rig.deck.song()
    rig.until(lambda: rig.app.likes.liked(first) is False)
    rig.server.likes.add(first.rsplit("/", 1)[1])
    rig.press("r1")
    rig.until(lambda: rig.deck.song() not in ("", first))
    rig.press("l1")
    rig.until(lambda: rig.deck.song() == first and rig.app.likes.liked(first))


def test_songs_that_are_not_from_spotify_have_no_like(rig):
    track = next(t for t in TRACKS)
    from tapedeck.media import make_item

    maps = [{"provider_domain": "filesystem_smb", "provider_instance": "filesystem_smb--y", "item_id": "b"}]
    assert rig.app._likeable(make_item(track)) and not rig.app._likeable(make_item({**track, "provider_mappings": maps}))


def test_a_liked_tape_has_a_sticker():
    from pathlib import Path

    import pygame

    from tapedeck.cassette import HEART, Cassette

    assert len({len(line) for line in HEART}) == 1
    pygame.init()
    pygame.display.set_mode((8, 8))
    tape = Cassette(Path(__file__).parent.parent / "art", 1.0)
    font = pygame.font.Font(None, 30)

    def picture(liked):
        tape.set_label((font, font, font), "Hey", "Pixies", (90, 90, 90), None, lambda f, words, room: words, "Doolittle", 1989, liked)
        return pygame.image.tobytes(tape.front, "RGB")

    assert picture(True) != picture(False) and picture(False) == picture(False)


def test_the_logo_button_is_a_quick_tap_on_its_own():
    import pygame

    from tapedeck.inputs import Inputs

    def run(*steps):
        inputs, out = Inputs(), []
        for down, button, at in steps:
            kind = pygame.JOYBUTTONDOWN if down else pygame.JOYBUTTONUP
            out += inputs.feed(pygame.event.Event(kind, button=button), at)
        return out

    assert run((1, 15, 0.0), (0, 15, 0.2)) == ["logo"]
    assert run((1, 15, 0.0), (0, 15, 2.0)) == []
    assert "logo" not in run((1, 15, 0.0), (1, 13, 0.1), (0, 13, 0.2), (0, 15, 0.3))
    assert "logo" not in run((1, 13, 0.0), (1, 15, 0.1), (0, 15, 0.2), (0, 13, 0.3))
    assert run((0, 15, 0.1)) == []
