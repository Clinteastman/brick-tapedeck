import json

import pytest

from fakeserver.fake_ma import EVERYTHING as TRACKS_BY_URI
from fakeserver.fake_ma import TOKEN
from tapedeck import client as net
from tapedeck.config import Config, State
from tapedeck.media import make_item, make_items

TRACK, RADIO, ALBUM = "library://track/track3", "library://radio/radio0", "library://album/album1"


def loaded(rig):
    return lambda: rig.app.shelf.page.items and not rig.app.shelf.page.loading


# choosing a speaker


def test_first_run_asks_for_a_speaker_and_plays_nothing(make_rig):
    rig = make_rig(player=None).start()
    rig.until(lambda: rig.app.screen == "players")
    assert rig.deck.player() is None
    rig.press("b", "a")
    rig.run(0.1)
    assert not [c for c, _ in rig.server.calls if c.startswith("players/cmd") or "play_media" in c]
    assert rig.deck.toast == "Choose a speaker first."


def test_choosing_a_speaker_is_remembered(make_rig):
    rig = make_rig(player=None).start()
    rig.until(lambda: rig.app.screen == "players")
    names = [p["name"] for p in rig.deck.choices()]
    assert names == ["Den", "Kitchen display", "Tape Deck Brick"]
    rig.press("down", "a")
    assert rig.deck.selected == "kitchen" and rig.app.screen == "deck"
    assert State(rig.folder).get("player") == "kitchen"


def test_choosing_follows_the_speaker_when_the_list_reorders(rig):
    rig.press("x", "down", "down")
    rig.play("kitchen", RADIO)
    assert [p["name"] for p in rig.deck.choices()][0] == "Kitchen display"
    rig.press("a")
    assert rig.deck.selected == "brick"


def test_missing_speaker_gives_a_message(make_rig):
    rig = make_rig(player="shed").start()
    rig.press("a")
    assert "lost touch with Shed" in rig.deck.toast


class FakeLocal:
    installed = True
    client_id = "brick"

    def __init__(self):
        self.on = False

    def start(self):
        self.on = True

    def stop(self):
        self.on = False

    def text(self):
        return "Ready." if self.on else ""


def test_this_brick_is_first_off_and_only_starts_when_asked(rig):
    rig.app.local = local = FakeLocal()
    rig.press("x")
    assert rig.app.rows()[0] == {"player_id": "@brick", "name": "This Brick", "is_brick": True}
    assert not local.on and rig.deck.selected == "den"
    rig.press("up", "up", "up", "a")
    assert local.on and State(rig.folder).get("brick_player") is True
    assert rig.app.rows()[0]["player_id"] == "brick" and rig.app.player_row() == 0
    assert [p["player_id"] for p in rig.app.rows()].count("brick") == 1
    rig.press("a")
    assert rig.deck.selected == "brick" and rig.app.screen == "deck"


NATIVE = [{"output_protocol_id": "native", "is_native": True}]


@pytest.mark.parametrize(
    "record",
    [
        {"output_protocols": [{"output_protocol_id": "own-id", "is_native": False}]},  # just paired
        {"output_protocols": NATIVE, "protocols": [{"protocol_id": "own-id"}]},  # after it reconnects
        {"output_protocols": NATIVE, "device_info": {"identifiers": {"uuid": "own-id"}}},
    ],
)
def test_this_brick_is_found_inside_the_player_music_assistant_wraps_it_in(rig, record):
    rig.app.local = local = FakeLocal()
    local.client_id = "own-id"
    rig.deck.players["brick"].update(record)
    rig.press("x", "up", "up", "up", "a")
    assert rig.app.rows()[0]["player_id"] == "brick"
    assert [p["player_id"] for p in rig.app.rows()].count("brick") == 1
    rig.press("a")
    assert rig.deck.selected == "brick"


def test_turning_this_brick_on_chooses_it_once_it_is_ready(rig):
    rig.app.local = local = FakeLocal()
    local.text = lambda: "Not paired yet."
    rig.press("x", "up", "up", "up", "a", "b")
    rig.run(0.1)
    assert rig.deck.selected == "den" and rig.app.screen == "deck"
    local.text = lambda: "Ready."
    rig.until(lambda: rig.deck.selected == "brick")
    assert State(rig.folder).get("player") == "brick"
    assert not [c for c, _ in rig.server.calls if c.startswith("players/cmd") or "play_media" in c]


def test_opening_with_this_brick_on_and_nothing_chosen_chooses_it(make_rig):
    rig = make_rig(player=None)
    local = FakeLocal()
    State(rig.folder).set("brick_player", True)
    app = type(rig.app)(rig.app.client, rig.app.config, State(rig.folder), local)
    assert local.on and app._want_brick
    app = type(rig.app)(rig.app.client, rig.app.config, State(rig.folder), None)
    assert not app._want_brick


def test_choosing_another_speaker_beats_waiting_for_this_brick(rig):
    rig.app.local = local = FakeLocal()
    local.text = lambda: "Not paired yet."
    rig.press("x", "up", "up", "up", "a", "down", "down", "a")
    picked = rig.deck.selected
    local.text = lambda: "Ready."
    rig.run(0.1)
    assert rig.deck.selected == picked != "brick"


def test_this_brick_can_be_turned_off(rig):
    rig.app.local = local = FakeLocal()
    local.on = True
    rig.press("x", "up", "up", "up", "select")
    assert not local.on and State(rig.folder).get("brick_player") is False


def test_this_brick_waits_until_it_is_paired(rig):
    rig.app.local = local = FakeLocal()
    local.on = True
    rig.deck.players["brick"]["needs_setup"] = True
    rig.press("x", "up", "up", "up", "a")
    assert rig.app.rows()[0]["player_id"] == "@brick" and rig.deck.selected == "den"
    local.text = lambda: "Not paired yet."
    rig.deck.players["brick"]["needs_setup"] = False
    rig.press("a")
    assert rig.deck.selected == "den" and rig.deck.toast == "Not paired yet."


# transport


def test_play_pause_next_previous(rig):
    rig.play("den", ALBUM)
    rig.press("a")
    rig.until(lambda: rig.deck.now().state == "paused")
    rig.press("a")
    rig.until(lambda: rig.deck.now().state == "playing")
    first = rig.deck.now().title
    rig.press("r1")
    rig.until(lambda: rig.deck.now().title != first)
    rig.press("l1")
    rig.until(lambda: rig.deck.now().title == first)


def test_commands_only_go_to_the_chosen_speaker(rig):
    rig.play("den", ALBUM)
    rig.press("a", "r1", "r2", "select")
    rig.run(0.4)
    sent = [a for c, a in rig.server.calls if c.startswith("players/cmd")]
    assert sent and all(a["player_id"] == "den" for a in sent)


def test_next_at_the_end_says_so_and_does_nothing(rig):
    rig.play("den", TRACK)
    rig.press("r1")
    assert rig.deck.toast == "That is the last one in the queue." and rig.deck.cue is None
    rig.run(0.1)
    assert not rig.server.commands("players/cmd/next")


@pytest.mark.parametrize("change", [{"repeat_mode": "all"}, {"autoplay_enabled": True}, {"active": False}])
def test_next_at_the_end_is_still_sent_when_something_may_follow(rig, change):
    rig.play("den", TRACK)
    rig.deck.queues["den"].update(change)
    rig.press("r1")
    rig.until(lambda: rig.server.commands("players/cmd/next"))


def artist_songs(rig):
    rig.press("b")
    rig.app.shelf.switch(4)
    rig.until(loaded(rig))
    rig.press("a")
    rig.until(lambda: rig.app.shelf.depth == 2 and loaded(rig)() and not rig.app.shelf.page.looking)
    return [i for i in rig.app.shelf.page.items if i.kind == "track"]


def test_a_song_on_an_artists_page_lines_up_the_ones_below_it(rig):
    songs = artist_songs(rig)
    page = rig.app.shelf.page
    page.cursor = page.items.index(songs[1])
    rig.press("a")
    rig.until(lambda: len(rig.server.commands("player_queues/play_media")) == 2)
    first, rest = rig.server.commands("player_queues/play_media")
    assert first["media"] == songs[1].uri and first["option"] == "play" and "start_item" not in first
    assert rest == {"queue_id": "den", "media": [s.uri for s in songs[2:]], "option": "replace_next"}
    rig.until(lambda: rig.deck.queues["den"]["items"] == len(songs) - 1 and rig.deck.now().state == "playing")
    rig.press("r1")
    rig.until(lambda: rig.deck.queues["den"]["current_index"] == 1)


def test_nothing_is_lined_up_behind_something_newer(rig):
    songs = artist_songs(rig)
    page = rig.app.shelf.page
    page.cursor = page.items.index(songs[0])
    rig.server.faults["delay"] = 0.2
    rig.press("a")
    rig.deck.forget_presses()
    rig.run(0.6)
    assert len(rig.server.commands("player_queues/play_media")) == 1


def test_pausing_at_once_still_lines_up_the_rest(rig):
    songs = artist_songs(rig)
    page = rig.app.shelf.page
    page.cursor = page.items.index(songs[0])
    rig.server.faults["delay"] = 0.2
    rig.press("a")
    rig.deck._new_turn()
    rig.until(lambda: len(rig.server.commands("player_queues/play_media")) == 2)


def test_the_last_song_and_search_results_stand_alone(rig):
    songs = artist_songs(rig)
    page = rig.app.shelf.page
    assert rig.app._after(page, songs[-1], None) == []
    rig.app.screen, rig.app.search.stack = "search", [page]
    assert rig.app._after(page, songs[0], None) is None


def names(rig):
    return [t["name"] for t in rig.server.lists["den"]]


def test_picking_a_song_keeps_what_has_played_and_replaces_what_was_to_come(rig):
    rig.play("den", ALBUM)
    rig.press("r1")
    rig.until(lambda: rig.deck.queues["den"]["current_index"] == 1 and rig.deck.now().state == "playing")
    before = names(rig)[:2]
    songs = artist_songs(rig)
    rig.app.shelf.page.cursor = rig.app.shelf.page.items.index(songs[0])
    rig.press("a")
    rig.until(lambda: names(rig) == before + [s.name for s in songs])
    rig.until(lambda: rig.deck.now().title == songs[0].name)
    rig.press("l1")
    rig.until(lambda: rig.deck.now().title == before[1])


@pytest.mark.parametrize("late", [False, True])
def test_songs_added_by_hand_meanwhile_are_never_taken_out(rig, late):
    rig.play("den", ALBUM)
    songs = artist_songs(rig)
    real = rig.deck._store_queue
    if late:
        rig.deck._store_queue = lambda q: real({**q, "index_in_buffer": 99})
    rig.deck.play(songs[0], None, songs[1:3])
    if late:
        rig.until(lambda: rig.deck._behind["den"].until)
    mine = make_item({**TRACKS_BY_URI["library://track/track100"]})
    rig.deck.enqueue(mine, "add", "Added.")
    rig.deck._store_queue = real
    rig.until(lambda: names(rig)[-1] == songs[2].name)
    assert mine.name in names(rig) and "replace_next" not in [a.get("option") for a in rig.server.commands("player_queues/play_media")]


def test_songs_to_line_up_are_dropped_by_a_sleep_a_transfer_or_a_lost_connection(rig):
    from tapedeck.deck import Behind

    def waiting():
        rig.deck._behind["den"] = Behind("library://track/nope", ["library://track/track1"], rig.deck._clock() + 0.2)

    waiting()
    rig.deck.forget_presses()
    assert not rig.deck._behind
    rig.play("den", ALBUM)
    waiting()
    rig.deck.transfer("kitchen")
    rig.deck.answer(True)
    assert not rig.deck._behind
    waiting()
    rig.client.reconnect()
    rig.until(lambda: not rig.deck.loaded)
    rig.until(lambda: rig.deck.loaded)
    rig.run(0.4)
    assert not rig.server.commands("player_queues/play_media")


def test_two_speakers_can_each_have_songs_to_line_up(rig):
    rig.server.faults["one_stream"] = False
    songs = artist_songs(rig)
    rig.deck.play(songs[0], None, songs[1:])
    rig.deck.choose("kitchen")
    rig.deck.confirm = None
    rig.deck._play(songs[1], None, songs[2:])
    rig.until(lambda: len(rig.server.commands("player_queues/play_media")) == 4)
    lined = {a["queue_id"] for a in rig.server.commands("player_queues/play_media") if a["option"] != "play"}
    assert lined == {"den", "kitchen"}


def test_a_song_is_known_by_any_of_its_addresses():
    from tapedeck.deck import addresses

    media = {"uri": "library://track/5", "media_type": "track", "provider_mappings": [{"provider_instance": "spotify--a", "provider_domain": "spotify", "item_id": "x"}]}
    assert addresses({"media_item": media}) == {"library://track/5", "spotify--a://track/x", "spotify://track/x"}
    assert addresses(None) == set()


def test_songs_go_at_the_end_when_it_can_not_be_told_where_the_new_one_is(rig, monkeypatch):
    from tapedeck import deck as deck_module

    monkeypatch.setattr(deck_module, "LINE_UP_WAIT", 0.2)
    rig.play("den", ALBUM)
    songs = artist_songs(rig)
    real = rig.deck._store_queue
    rig.deck._store_queue = lambda q: real({**q, "index_in_buffer": 99})
    rig.deck.play(songs[0], None, songs[1:])
    rig.until(lambda: len(rig.server.commands("player_queues/play_media")) == 2)
    assert rig.server.commands("player_queues/play_media")[1]["option"] == "add"


# carrying on at the end


def test_music_started_here_carries_on_at_the_end(rig):
    rig.deck._play(make_item({**TRACKS_BY_URI[ALBUM]}), None)
    rig.until(lambda: rig.deck.queues["den"].get("autoplay_enabled"))
    rig.deck._play(make_item({**TRACKS_BY_URI[ALBUM]}), None)
    rig.run(0.3)
    assert rig.server.commands("player_queues/autoplay") == [{"queue_id": "den", "autoplay_enabled": True}]


def test_moving_along_someone_elses_queue_does_not_turn_it_on(denon):
    denon.press("r1")
    denon.until(lambda: denon.server.commands("player_queues/play_index"))
    denon.run(0.3)
    assert not denon.server.commands("player_queues/autoplay")


def test_turning_it_off_is_remembered(rig):
    rig.deck._play(make_item({**TRACKS_BY_URI[ALBUM]}), None)
    rig.until(lambda: rig.deck.queues["den"].get("autoplay_enabled"))
    rig.deck.change_option(2)
    rig.until(lambda: not rig.deck.queues["den"].get("autoplay_enabled"))
    rig.server.calls.clear()
    rig.deck._play(make_item({**TRACKS_BY_URI[ALBUM]}), None)
    rig.run(0.3)
    assert not rig.server.commands("player_queues/autoplay") and State(rig.folder).get("keep_playing") is False


def test_the_end_of_the_queue_on_a_denon_waits_for_more(denon):
    rig = denon
    last = len(rig.server.lists["den"]) - 1
    rig.server._load("den", last)
    rig.until(lambda: rig.deck.queues["den"]["current_index"] == last and rig.deck.now().state == "playing")
    rig.deck.queues["den"]["autoplay_enabled"] = True
    rig.server.calls.clear()
    rig.press("r1")
    rig.run(0.2)
    assert not order(rig) and "Finding something" in rig.deck.toast


def test_spotify_songs_lined_up_behind_another_ask_first_too(rig):
    rig.play("kitchen", "library://track/track1")
    rig.until(lambda: rig.deck.spotify_elsewhere())
    songs = artist_songs(rig)
    other = songs[0].__class__(**{**songs[0].__dict__, "spotify": False})
    assert rig.deck.play(other, None, songs[1:]) is False and rig.deck.confirm


def test_volume_presses_are_joined(rig):
    rig.press(*["up"] * 5)
    assert rig.deck.volume() == 42
    rig.until(lambda: rig.server.players["den"]["volume_level"] == 42)
    assert len(rig.server.commands("players/cmd/volume_set")) == 1


def test_volume_stays_in_range(rig):
    rig.press(*["l2"] * 40)
    rig.until(lambda: rig.server.players["den"]["volume_level"] == 0)
    rig.press(*["r2"] * 80)
    rig.until(lambda: rig.server.players["den"]["volume_level"] == 100)


def test_volume_without_a_level_uses_up_and_down(rig):
    rig.deck.players["den"]["volume_level"] = None
    rig.press("up")
    rig.until(lambda: rig.server.commands("players/cmd/volume_up"))


def test_mute(rig):
    rig.press("select")
    rig.until(lambda: rig.server.players["den"]["volume_muted"])


def test_seek_presses_are_joined(rig):
    rig.play("den", TRACK)
    rig.press(*["right"] * 4)
    assert rig.deck.now().elapsed >= 40
    rig.until(lambda: rig.server.commands("players/cmd/seek"))
    rig.run(0.2)
    seeks = rig.server.commands("players/cmd/seek")
    assert len(seeks) == 1 and 40 <= seeks[0]["position"] < 60


def test_radio_cannot_be_wound(rig):
    rig.play("den", RADIO)
    rig.until(lambda: rig.deck.now().live)
    rig.press("right")
    assert "cannot be wound" in rig.deck.toast
    rig.run(0.8)
    assert not rig.server.commands("players/cmd/seek")


def test_seek_stays_inside_the_track(rig):
    rig.play("den", TRACK)
    rig.press(*["left"] * 10)
    assert rig.deck.now().elapsed == 0
    rig.press(*["right"] * 60)
    assert rig.deck.now().elapsed <= rig.deck.now().duration - 2


# slow starts


def test_cueing_until_the_server_really_plays(rig):
    rig.server.faults["start_delay"] = 0.6
    rig.press("b")
    rig.until(loaded(rig))
    rig.press("down", "down", "down", "a")
    assert rig.app.screen == "deck" and rig.deck.cue
    rig.run(0.3)
    assert rig.deck.cue and rig.deck.now().elapsed == 0
    rig.until(lambda: rig.deck.cue is None)
    assert rig.deck.now().state == "playing"


def test_cueing_gives_up_politely(rig):
    rig.server.faults["start_delay"] = 60
    rig.press("b")
    rig.until(loaded(rig))
    rig.press("a")
    rig.until(lambda: rig.app.shelf.depth == 2 and loaded(rig)())
    rig.press("a")
    assert rig.deck.cue
    rig.deck.cue.since -= 31
    rig.until(lambda: rig.deck.cue is None)
    assert "Nothing has started" in rig.deck.toast


def test_spotify_in_two_places_asks_first(rig):
    rig.play("kitchen", ALBUM)
    rig.press("b")
    rig.until(loaded(rig))
    rig.press("down", "down", "down", "a")
    assert "one place" in rig.deck.confirm.text and "Kitchen display" in rig.deck.confirm.text
    rig.press("b")
    rig.run(0.1)
    assert not rig.server.commands("player_queues/play_media")
    rig.press("a", "a")
    rig.until(lambda: rig.deck.toast)
    assert "one place" in rig.deck.toast and rig.deck.cue is None


def test_radio_does_not_ask_about_spotify(rig):
    rig.play("kitchen", ALBUM)
    rig.press("b")
    rig.until(loaded(rig))
    rig.press("down", "a")
    assert rig.deck.confirm is None
    rig.until(lambda: rig.deck.now().title == "Harbour FM")


def test_move_music_asks_then_moves(rig):
    rig.play("den", ALBUM)
    rig.press("x", "down", "y")
    assert "Move the music from Den to Kitchen display" in rig.deck.confirm.text
    rig.press("a")
    rig.until(lambda: rig.deck.queues["kitchen"]["state"] == "playing")
    assert rig.deck.selected == "kitchen"
    assert rig.server.queues["den"]["state"] == "idle"


def test_nothing_to_move(rig):
    rig.press("x", "down", "y")
    assert rig.deck.confirm is None and "nothing here to move" in rig.deck.toast


# browsing


def test_every_tab_loads(rig):
    rig.press("b")
    for _ in rig.app.shelf.names[:-1]:  # the queue is empty
        rig.until(loaded(rig))
        assert not rig.app.shelf.page.error
        rig.press("r1")


def test_album_opens_and_plays_from_the_chosen_track(rig):
    rig.press("b")
    rig.app.shelf.switch(3)
    rig.until(loaded(rig))
    rig.press("a")
    rig.until(lambda: rig.app.shelf.depth == 2 and loaded(rig)())
    assert rig.app.shelf.page.items[0].kind == "play_all"
    third = rig.app.shelf.page.items[3]
    rig.press("down", "down", "down", "a")
    rig.until(lambda: rig.deck.now().title == third.name)
    sent = rig.server.commands("player_queues/play_media")[0]
    assert sent == {"queue_id": "den", "media": "library://album/album0", "start_item": third.uri}


def open_artist(rig):
    rig.press("b")
    rig.app.shelf.switch(4)
    rig.until(loaded(rig))
    rig.press("a")
    rig.until(lambda: rig.app.shelf.depth == 2 and loaded(rig)())
    return rig.app.shelf.page


def test_artist_shows_songs_then_albums_beyond_the_library(rig):
    page = open_artist(rig)
    rig.until(lambda: not page.looking)
    kinds = [i.kind for i in page.items]
    assert kinds == ["play_all", "shuffle_all"] + ["track"] * 6 + ["album"] * 4  # 3 saved songs and 2 saved albums, then the rest
    assert len({i.uri for i in page.items[2:]}) == 10
    assert [i.name for i in page.items if i.name.startswith("More ")]


def test_more_songs_arriving_do_not_move_the_cursor(rig):
    rig.server.faults["fail"]["music/artists/top_tracks"] = (25, "Slow down")
    page = open_artist(rig)
    rig.press("down", "down", "down", "down")
    here = page.current()
    page._add(make_items([{"name": "New", "uri": "spotify://track/new", "media_type": "track"}]))
    assert page.current() == here and page.items[5].name == "New"


def test_artist_still_shows_the_library_when_the_service_fails(rig):
    rig.server.faults["fail"]["music/artists/top_tracks"] = (1, "Spotify is busy")
    page = open_artist(rig)
    rig.until(lambda: not page.looking)
    assert page.note == "Spotify is busy" and not page.error
    assert [i.kind for i in page.items].count("track") == 6  # 3 saved, and 3 more from the quick search


def test_a_slow_list_of_albums_is_asked_for_again():
    from tapedeck import shelf
    from tapedeck.media import Item

    asked = []

    class Client:
        def read(self, command, done, **args):
            asked.append((command, done, args))

        call = read

    item = Item("Pixies", kind="artist", uri="library://artist/1", item_id="1", provider="library", sources=(("spotify--x", "p"),))
    now = [0.0]
    page = shelf.open_item(Client(), item, clock=lambda: now[0])
    page.open()
    for _ in range(2):  # nothing saved in the library
        asked.pop(0)[1]([], None)
    page.tick()
    top, albums = asked
    asked.clear()
    top[1](None, net.MAError(25, "slow down"))
    now[0] = 8.0
    albums[1]([], None)
    page.tick()
    asked.pop()[1]({}, None)  # the quick search
    assert page.looking
    now[0] = 8.0 + shelf.ASK_AGAIN[0]
    page.tick()
    again = asked.pop()
    assert again[2]["provider_instance_id_or_domain"] == "spotify--x"
    now[0] += 1
    again[1]([{"name": "Doolittle", "uri": "spotify://album/d", "media_type": "album"}], None)
    assert not page.looking and [i.name for i in page.items if i.kind == "album"] == ["Doolittle"]


def test_artist_song_is_played_as_itself(rig):
    page = open_artist(rig)
    rig.until(lambda: not page.looking)
    rig.press("down", "down", "down")
    last = page.current()
    assert last.kind == "track"
    rig.press("a")
    rig.until(lambda: rig.deck.now().title == last.name)
    assert rig.server.commands("player_queues/play_media")[0] == {"queue_id": "den", "media": last.uri, "option": "play"}


def test_unnamed_playlist_still_shows():
    assert make_item({"name": "", "uri": "library://playlist/30", "media_type": "playlist"}).name == "Untitled"


def test_long_list_loads_more_near_the_end_without_repeats(rig):
    rig.press("b", "r1")
    rig.until(loaded(rig))
    rig.press("a")
    rig.until(lambda: rig.app.shelf.depth == 2 and loaded(rig)())
    page = rig.app.shelf.page
    assert len(page.items) == 52
    for _ in range(140):
        rig.press("down")
        rig.until(lambda: not page.loading)
    assert len(page.items) == 132 and not page.more
    assert len({i.uri for i in page.items}) == 131


def test_server_that_ignores_paging_does_not_loop(rig):
    from tapedeck.shelf import Page

    item = make_item({"name": "x", "uri": "library://track/1", "media_type": "track"})
    asked = []

    def fetch(offset, done):
        asked.append(offset)
        done([item] * 50, 50, True, None)

    page = Page("t", fetch)
    page.open()
    for _ in range(200):
        page.move(1)
    assert asked == [0, 50] and len(page.items) == 50


def test_failed_page_keeps_old_items_and_can_be_retried(rig):
    rig.press("b")
    rig.until(loaded(rig))
    rig.server.faults["fail"]["music/recently_played_items"] = (1, "Source is down")
    rig.press("select", "up", "a")  # Refresh is the last in the menu
    rig.until(lambda: rig.app.shelf.page.error)
    assert rig.app.shelf.page.items and rig.app.shelf.page.error == "Source is down"
    rig.server.faults["fail"].clear()
    rig.press("select", "up", "a")  # Refresh is the last in the menu
    rig.until(lambda: not rig.app.shelf.page.error and not rig.app.shelf.page.loading)


def test_slow_source_does_not_block_other_buttons(rig):
    rig.play("den", ALBUM)
    rig.server.faults["delay"] = 0.5
    rig.press("b")
    assert rig.app.shelf.page.loading
    rig.press("b", "a")
    assert rig.app.screen == "deck"


def test_sources_hide_the_go_up_row(rig):
    rig.press("b", "l1", "l1")
    rig.until(loaded(rig))
    rig.press("a")
    rig.until(lambda: rig.app.shelf.depth == 2 and loaded(rig)())
    assert [i.name for i in rig.app.shelf.page.items] == ["Night Desk"]
    rig.press("b")
    assert rig.app.shelf.depth == 1


# searching


def test_search_only_asks_when_told_and_plays_a_result(rig):
    rig.press("y")
    for ch in "jazz":
        rig.app.search.type(ch)
    rig.run(0.1)
    assert not rig.server.commands("music/search")
    rig.press("start")
    rig.until(lambda: rig.app.search.page.items)
    rig.app.search.page.cursor = [i.name for i in rig.app.search.page.items].index("Valley Jazz")
    rig.press("a")
    rig.until(lambda: rig.deck.now().title == "Valley Jazz")
    assert rig.app.screen == "deck"


def test_keyboard_reaches_every_key(rig):
    from tapedeck.shelf import ACTIONS, ROWS

    s = rig.app.search
    seen = set()
    for _ in range(len(ROWS) + 1):
        for _ in range(s.width()):
            seen.add((s.row, s.col))
            s.move(1, 0)
        s.move(0, 1)
    assert len(seen) == sum(len(r) for r in ROWS) + len(ACTIONS)


def test_recent_keeps_its_order(rig):
    rig.press("b")
    rig.until(loaded(rig))
    assert [i.kind for i in rig.app.shelf.page.items] == ["album", "radio", "playlist", "track"]


def test_search_shows_the_library_then_every_service(rig):
    s = rig.app.search
    s.query = "song number 12"
    s.go()
    rig.until(lambda: s.page.items)
    rig.until(lambda: not s.page.looking)
    names = [i.name for i in s.page.items]
    assert names[:2] == ["Song number 12", "song number 12 everywhere"] and len(names) == len(set(names)) == 12
    sent = [(a.get("providers"), "playlist" in a["media_types"]) for a in rig.server.commands("music/search")]
    assert sent[0] == (["library"], True)
    each = (["spotify--abc123"], ["radiobrowser--abc123"])
    # Spotify playlists go through Spotify's shared allowance, so only when asked for
    assert sorted(sent[1:]) == sorted([*((n, False) for n in each), (["radiobrowser--abc123"], True)])
    assert len(s.page.held) == 1
    rig.app._open_menu(s.page)  # SELECT on the results
    words = [r[0] for r in rig.app.menu.rows]
    assert "Find playlists on Spotify too" in words
    for _ in range(words.index("Find playlists on Spotify too")):
        rig.press("down")
    rig.press("a")
    rig.until(lambda: len(rig.server.commands("music/search")) == len(sent) + 1 and not s.page.looking)
    last = rig.server.commands("music/search")[-1]
    assert last["providers"] == ["spotify--abc123"] and last["media_types"] == ["playlist"] and not s.page.held
    s.page.refresh()  # the same list, filled again
    rig.until(lambda: s.page.held and not s.page.loading)


def test_spotify_playlists_are_sent_once_waited_for_and_asked_again_when_slow():
    from tapedeck import shelf

    now, asked, held = [0.0], [], []

    class Client:
        def read(self, command, done, **args):
            if command == "providers":
                done([{"instance_id": "spotify--x", "type": "music", "supported_features": ["search"]}], None)
            else:
                asked.append(("read", args, done))

        def call(self, command, done, **args):
            asked.append(("call", args, done))

    page = shelf.Page("t", lambda _o, done: done([], 0, False, None), clock=lambda: now[0], extras=shelf.search_extras(Client(), "q", held))
    page.held = held
    page.open()
    page.tick()
    page.tick()
    assert [a["media_types"] for _, a, _ in asked] == [shelf.SEARCH_TYPES] and len(page.held) == 1
    page.ask_held()
    page.tick()
    how, args, done = asked[-1]
    assert how == "call" and args["media_types"] == ["playlist"] and args["timeout"] >= 60
    now[0] += 9  # the server gave up on it, and finishes it meanwhile
    done({}, None)
    now[0] += shelf.LATE[0]
    page.tick()
    assert asked[-1][1]["media_types"] == ["playlist"] and len(asked) == 3


def test_a_new_load_starts_its_own_wait():
    from tapedeck.shelf import STALE, WAITED, Page

    now, answers = [0.0], []
    page = Page("t", lambda _o, done: answers.append(done), clock=lambda: now[0])
    page.open()
    assert not page.waited
    answers.pop()([], 0, False, None)  # done while nobody looked
    now[0] += STALE + WAITED
    page.open()
    assert page.loading and not page.waited


def test_a_long_wait_is_said_and_top_songs_are_not_sent_again(rig):
    from tapedeck.shelf import WAITED, Page

    now = [0.0]
    page = Page("t", lambda _o, _done: None, clock=lambda: now[0])
    page.open()
    assert page.loading and not page.waited
    now[0] += WAITED
    assert page.waited
    _, asked = artist_page()
    assert asked["top_tracks"][1].get("sent_by") == "call"


def test_search_still_works_when_the_services_are_not_listed(rig):
    rig.server.faults["fail"]["providers"] = (22, "Not allowed")
    s = rig.app.search
    s.query = "valley"
    s.go()
    rig.until(lambda: s.page.items and not s.page.looking)
    assert [i.name for i in s.page.items] == ["Valley Jazz"]
    assert [a.get("providers") for a in rig.server.commands("music/search")] == [["library"], None, None]


def test_a_slow_service_is_asked_again_and_adds_what_was_missing():
    from tapedeck.media import Item
    from tapedeck.shelf import ASK_AGAIN, Page

    now, asked = [0.0], []
    song, radio, late = Item("Low Tide", uri="a"), Item("R", kind="radio", uri="b"), Item("Two", uri="c")
    page = Page("t", lambda _o, done: done([song, radio], 2, False, None), clock=lambda: now[0], extras=[(asked.append, ASK_AGAIN, 0)])
    page.open()
    page.move(1)
    page.tick()
    now[0] = 8.1
    asked.pop()([], None)
    assert page.looking and page.current() == radio
    page.tick()
    assert not asked
    now[0] = 8.2 + ASK_AGAIN[0]
    page.tick()
    asked.pop()([song, late], None)
    assert not page.looking and page.current() == radio
    assert page.items == [song, late, radio]


def test_the_same_artist_from_two_services_shows_both_with_the_archive_last():
    from tapedeck.media import Item
    from tapedeck.shelf import Page, search_order

    saved = Item("Aim", kind="artist", uri="library://artist/1", provider="library")
    page = Page("t", lambda _o, done: done([saved], 1, False, None), order=search_order("khruangbin"))
    page.open()
    page._add([Item("Khruangbin", kind="artist", uri="ia://artist/1", provider="internet_archive")])
    page._add([Item(n, kind="artist", uri=f"s://artist/{n}", provider="spotify--abc") for n in ("Khruangbin", "Aim")])
    assert [i.uri for i in page.items] == ["library://artist/1", "s://artist/Khruangbin", "ia://artist/1"]


def test_an_untouched_search_stays_at_its_best_match():
    """Playlists can come first: the highlight must not follow one down the list."""
    from tapedeck.media import Item
    from tapedeck.shelf import Page, search_match, search_order

    q = "the charlatans weirdo"
    page = Page("t", lambda _o, done: done([], 0, False, None), order=search_order(q), match=search_match(q))
    page.open()
    page._add([Item("The Charlatans - Weirdo", kind="playlist", uri="p1"), Item("Best of", kind="playlist", uri="p2")])
    songs = [Item("Weirdo", "Track, Someone Else", uri="t1"), Item("Weirdo", "Track, The Charlatans", uri="t2")]
    page._add([Item("The Only One", "Track, The Charlatans", uri="t0"), *songs])
    assert page.current().uri == "t2" and page.cursor == 0
    assert [i.kind for i in page.items] == ["track"] * 3 + ["playlist"] * 2


def test_a_chosen_row_is_followed_when_more_arrives():
    from tapedeck.media import Item
    from tapedeck.shelf import Page, search_order

    page = Page("t", lambda _o, done: done([], 0, False, None), order=search_order("x"))
    page.open()
    page._add([Item("A", kind="playlist", uri="p1"), Item("B", kind="playlist", uri="p2")])
    page.move(1)
    page._add([Item("Song", uri="t1")])
    assert page.current().uri == "p2"


def test_a_service_that_stays_slow_is_not_asked_for_ever():
    from tapedeck.shelf import ASK_AGAIN, Page

    now, asked, count = [0.0], [], 0
    page = Page("t", lambda _o, done: done([], 0, False, None), clock=lambda: now[0], extras=[(asked.append, ASK_AGAIN, 0)])
    page.open()
    while page.looking and count < 20:
        page.tick()
        now[0] += 8.0
        if asked:
            asked.pop()([], net.MAError(1, "Spotify is busy"))
            count += 1
        now[0] += 31.0
    assert count == 1 + len(ASK_AGAIN) and page.note == "Spotify is busy"


def test_searching_an_artist_name_puts_the_artist_first(rig):
    s = rig.app.search
    s.query = "low tide radio"
    s.go()
    rig.until(lambda: s.page.items and not s.page.looking)
    assert [i.kind for i in s.page.items][:2] == ["artist", "track"]


def test_new_search_ignores_the_old_answer(rig):
    s = rig.app.search
    s.query = "song"
    rig.server.faults["delay"] = 0.3
    s.go()
    s.query = "valley"
    s.go()
    rig.until(lambda: s.page.items)
    rig.run(0.5)
    assert not [i.name for i in s.page.items if i.name.lower().startswith("song")]


def test_back_from_search_goes_where_you_came_from(rig):
    rig.press("b", "y", "b")
    assert rig.app.screen == "shelf"


# connection


def test_server_restart_recovers_without_losing_the_speaker(rig):
    rig.play("den", RADIO)
    seen = []
    old = rig.client.on_state
    rig.client.on_state = lambda s: (seen.append(s), old(s))
    rig.server.drop_all()
    rig.until(lambda: net.LOST in seen and rig.client.state == net.READY)
    rig.until(lambda: rig.deck.now().title == "Harbour FM")
    assert rig.deck.selected == "den"


def test_buttons_while_offline_say_so(make_rig):
    rig = make_rig(token="wrong")
    rig.client.start()
    rig.until(lambda: rig.client.state == net.AUTH_FAILED)
    rig.press("r1")
    assert rig.deck.toast == "Not connected to Music Assistant."


def test_failed_first_load_is_tried_again(make_rig, monkeypatch):
    monkeypatch.setattr("tapedeck.deck.LOAD_RETRY", 0.2)
    rig = make_rig()
    rig.server.faults["fail"]["players/all"] = (1, "Not ready yet")
    rig.client.start()
    rig.until(lambda: rig.deck.toast)
    rig.press("up")
    rig.run(0.3)
    assert not rig.deck.loaded and not rig.server.commands("players/cmd/volume_set")
    rig.server.faults["fail"].clear()
    rig.until(lambda: rig.deck.loaded)
    assert rig.deck.player()["name"] == "Den"


def test_old_queues_are_forgotten_after_a_reconnect(rig):
    rig.play("kitchen", ALBUM)
    assert rig.deck.spotify_elsewhere() == "Kitchen display"
    with rig.server._lock:
        del rig.server.queues["kitchen"]
    rig.server.drop_all()
    rig.until(lambda: not rig.deck.loaded)
    rig.until(lambda: rig.deck.loaded)
    assert rig.deck.spotify_elsewhere() is None


def test_records_without_an_id_are_skipped(rig):
    rig.deck._event("player_updated", "x", {"name": "odd"})
    rig.deck._event("queue_updated", "x", {"state": "playing"})
    rig.deck._got_players([{"name": "odd"}, {"player_id": "den", "name": "Den"}], None)
    assert list(rig.deck.players) == ["den"]


def test_reels_turn_stop_and_wind(rig):
    assert rig.deck.reel_speed() == 0
    rig.play("den", ALBUM)
    rig.until(lambda: rig.deck.reel_speed() == 1)
    rig.press("right")
    assert rig.deck.reel_speed() > 1
    rig.press("left")
    assert rig.deck.reel_speed() < -1
    rig.until(lambda: rig.deck.reel_speed() == 1)
    rig.press("r1")
    assert rig.deck.reel_speed() > 1
    rig.until(lambda: rig.deck.reel_speed() == 1)
    rig.press("a")
    rig.until(lambda: rig.deck.reel_speed() == 0)


def test_token_added_while_running_is_picked_up(make_rig, monkeypatch):
    monkeypatch.setattr("tapedeck.app.TOKEN_CHECK", 0.05)
    rig = make_rig(token="")
    rig.client.start()
    rig.run(0.2)
    assert rig.client.state == net.NO_TOKEN
    (rig.folder / "token.txt").write_text(TOKEN)
    rig.until(lambda: rig.deck.loaded)


def test_wrong_token_can_be_fixed_without_restarting(make_rig):
    rig = make_rig(token="wrong")
    rig.client.start()
    rig.until(lambda: rig.client.state == net.AUTH_FAILED)
    (rig.folder / "token.txt").write_text(TOKEN)
    rig.press("a")
    rig.until(lambda: rig.deck.loaded)


# settings


@pytest.mark.parametrize("given,used", [(100, 5), (0, 1), (3, 3)])
def test_volume_step_is_kept_small(tmp_path, given, used):
    (tmp_path / "config.json").write_text(json.dumps({"volume_step": given}))
    assert Config(tmp_path)["volume_step"] == used


def test_bad_config_falls_back(tmp_path):
    (tmp_path / "config.json").write_text("{oops")
    c = Config(tmp_path)
    assert c.problem and c["volume_step"] == 2


def test_config_ignores_wrong_types(tmp_path):
    (tmp_path / "config.json").write_text(json.dumps({"volume_step": "loud", "server": "http://x:1", "junk": 1}))
    c = Config(tmp_path)
    assert c["volume_step"] == 2 and c["server"] == "http://x:1" and "junk" not in c


def test_token_is_trimmed_and_optional(tmp_path):
    assert Config(tmp_path).token() == ""
    (tmp_path / "token.txt").write_text(f"﻿{TOKEN}\r\n", encoding="utf-8")
    assert Config(tmp_path).token() == TOKEN


def test_broken_state_file_is_ignored(tmp_path):
    (tmp_path / "state.json").write_text("[1]")
    assert State(tmp_path).get("player") is None


@pytest.mark.parametrize("bad", [None, {}, {"name": "x"}, {"name": "..", "media_type": "folder", "path": "a"}, "text"])
def test_odd_items_are_skipped(bad):
    assert make_item(bad) is None


# options


def test_options_change_shuffle_repeat_and_keep_playing(rig):
    rig.play("den", ALBUM)
    rig.press("start", "a")
    assert rig.app.section == "music" and [v for _, v, _ in rig.deck.options()] == ["Off", "Off", "Off"]
    rig.press("a")
    rig.until(lambda: rig.deck.options()[0][1] == "On")
    for want in ("All", "One song", "Off", "All"):
        rig.app.section_cursor = 1
        rig.press("a")
        rig.until(lambda: rig.deck.options()[1][1] == want)  # noqa: B023
    assert rig.deck.badges() == ["Shuf", "Rpt"]
    rig.press("down", "a")
    rig.until(lambda: rig.deck.options()[2][1] == "On")
    assert rig.server.commands("player_queues/shuffle") == [{"queue_id": "den", "shuffle_enabled": True}]
    assert rig.server.commands("player_queues/autoplay") == [{"queue_id": "den", "autoplay_enabled": True}]
    rig.press("b", "b")
    assert rig.app.screen == "deck"


def test_options_without_a_speaker_say_so(make_rig):
    rig = make_rig(player=None).start()
    rig.until(lambda: rig.app.screen == "players")
    rig.press("b", "start", "a", "a")
    assert rig.deck.toast == "Choose a speaker first." and not rig.server.commands("player_queues/shuffle")


def test_an_unknown_repeat_mode_does_no_harm(rig):
    rig.deck.queues["den"]["repeat_mode"] = "backwards"
    assert rig.deck.options()[1][1] == "Off" and rig.deck.badges() == []
    rig.deck.change_option(1)
    rig.until(lambda: rig.deck.options()[1][1] == "All")


def test_speakers_from_options_goes_back_to_the_tape(rig):
    rig.press("start", "x", "b")
    assert rig.app.screen == "deck"


def test_shuffle_all_asks_for_a_shuffled_start(rig):
    rig.press("b", "r1")
    rig.until(loaded(rig))
    rig.press("a")
    rig.until(lambda: rig.app.shelf.depth == 2 and loaded(rig)())
    rig.press("down")
    item = rig.app.shelf.page.current()
    assert item.name == "Shuffle all"
    rig.press("a")
    rig.until(lambda: rig.server.commands("player_queues/play_media"))
    assert rig.server.commands("player_queues/play_media")[0] == {"queue_id": "den", "media": item.uri, "shuffle": True}


# battery


class FakePower:
    def __init__(self):
        self.dark, self.seen = False, []

    def update(self, *a):
        self.seen.append(a)

    def wake(self):
        self.dark = False


def test_the_press_that_wakes_the_screen_does_nothing_else(rig):
    rig.app.power = FakePower()
    rig.app.power.dark = True
    rig.press("b")
    assert rig.app.screen == "deck" and not rig.app.power.dark
    rig.press("b")
    assert rig.app.screen == "shelf"


def test_only_the_brick_playing_counts_for_staying_awake(rig):
    rig.app.power = FakePower()
    rig.app.local = local = FakeLocal()
    local.on = True
    rig.play("den", ALBUM)
    rig.run(0.05)
    assert rig.app.power.seen[-1][0] is False
    rig.play("brick", RADIO)
    rig.until(lambda: rig.app.power.seen[-1][0] is True)
    assert rig.app.power.seen[-1][2] == 60


def test_screen_off_can_be_changed_and_is_remembered(rig):
    from test_sections import open_section, to_row

    open_section(rig, "screen")
    to_row(rig, "Screen off")
    for want, word in ((300, "5 min"), (0, "Never"), (30, "30 sec"), (60, "1 min")):
        rig.press("a")
        assert rig.app.screen_limit() == want and dict(r[:2] for r in rig.app.section_rows())["Screen off"] == word
        assert State(rig.folder).get("screen_off") == want
    rig.app.state.data["screen_off"] = "rubbish"
    assert rig.app.screen_limit() == 60


def test_it_works_less_when_there_is_less_to_do(rig):
    rig.app._clock = lambda: rig.app.last_press + 60
    assert rig.app.pace(False) == 15 and rig.app.pace(True) == 30
    rig.play("den", ALBUM)
    rig.app._clock = lambda: rig.app.last_press + 60
    assert rig.app.pace(False) == 24
    rig.app.power = FakePower()
    rig.app.power.dark = True
    assert rig.app.pace(False) < 10
    rig.app.power = None
    rig.app._clock = lambda: rig.app.last_press + 0.5
    assert rig.app.pace(False) == 30


# a speaker that drops a song as it starts


@pytest.fixture
def dropper(rig, monkeypatch):
    from tapedeck import deck as deck_module

    monkeypatch.setattr(deck_module, "GAVE_UP", 0.3)
    rig.server.speed = 1
    rig.deck._play(make_item({**TRACKS_BY_URI[ALBUM]}), None)
    rig.until(lambda: rig.deck.now().state == "playing")
    rig.run(0.05)
    return rig


def retries(rig):
    return rig.server.commands("player_queues/play_index")


def test_a_dropped_start_is_tried_once_more(dropper):
    rig = dropper
    rig.server._set("den", "idle", elapsed=0)
    rig.until(lambda: retries(rig))
    assert retries(rig) == [{"queue_id": "den", "index": 0}]
    rig.until(lambda: rig.deck.now().state == "playing")
    rig.run(0.05)
    rig.server._set("den", "idle", elapsed=0)
    rig.until(lambda: "stopped soon after" in rig.deck.toast)
    rig.run(0.5)
    assert len(retries(rig)) == 1


def test_a_song_that_stops_a_bit_later_is_reported_not_restarted(dropper, monkeypatch):
    from tapedeck import deck as deck_module

    monkeypatch.setattr(deck_module, "QUICK", 0.2)
    rig = dropper
    rig.until(lambda: rig.deck._start.seen)
    rig.run(0.4)
    rig.server._set("den", "idle", elapsed=0)
    rig.until(lambda: "stopped soon after" in rig.deck.toast)
    assert not retries(rig)


def test_the_song_before_is_not_taken_for_the_new_one(rig, monkeypatch):
    from tapedeck import deck as deck_module

    monkeypatch.setattr(deck_module, "GAVE_UP", 0.1)
    rig.play("den", ALBUM)
    rig.server.faults["delay"] = 0.8
    rig.deck._play(make_item({**TRACKS_BY_URI["library://album/album2"]}), None)
    rig.run(0.1)
    rig.deck.players["den"]["playback_state"] = "idle"
    rig.run(0.5)
    assert not retries(rig)


def test_a_retry_never_takes_spotify_from_another_room(dropper):
    rig = dropper
    rig.until(lambda: rig.deck._start.seen)
    rig.deck.spotify_elsewhere = lambda: "Kitchen"
    rig.deck.queues["den"]["current_item"]["streamdetails"] = {"provider": "spotify--x"}
    rig.deck.players["den"]["playback_state"] = "idle"
    rig.until(lambda: "stopped soon after" in rig.deck.toast)
    assert not retries(rig)


def test_a_refused_song_is_not_watched(rig):
    rig.server.faults["fail"]["player_queues/play_media"] = (1, "Nope")
    rig.deck._play(make_item({**TRACKS_BY_URI[ALBUM]}), None)
    rig.until(lambda: rig.deck.toast == "Nope")
    assert rig.deck._start is None


def test_the_flicker_of_a_normal_start_is_not_a_drop(dropper):
    rig = dropper
    rig.server._set("den", "idle", elapsed=0)
    rig.run(0.1)
    rig.server._set("den", "playing")
    rig.run(0.6)
    assert not retries(rig)


def test_a_slow_start_is_left_to_get_on_with_it(rig, monkeypatch):
    from tapedeck import deck as deck_module

    monkeypatch.setattr(deck_module, "GAVE_UP", 0.2)
    rig.server.faults["start_delay"] = 1.0
    rig.deck._play(make_item({**TRACKS_BY_URI[ALBUM]}), None)
    rig.run(0.8)
    assert not retries(rig)
    rig.until(lambda: rig.deck.now().state == "playing")


def test_music_that_got_going_and_then_stops_is_not_restarted(dropper):
    rig = dropper
    rig.server._set("den", "playing", elapsed=30)
    rig.until(lambda: rig.deck.now().elapsed >= 30)
    rig.run(0.05)
    rig.server._set("den", "idle", elapsed=0)
    rig.run(0.6)
    assert not retries(rig)


@pytest.mark.parametrize("what", ["pause", "choose", "wake"])
def test_anything_the_user_does_ends_the_watch(dropper, what):
    rig = dropper
    if what == "pause":
        rig.press("a")
        rig.until(lambda: rig.deck.now().state == "paused")
    elif what == "choose":
        rig.deck.choose("kitchen")
    else:
        rig.deck.forget_presses()
    rig.server._set("den", "idle", elapsed=0)
    rig.run(0.6)
    assert not retries(rig)


# Denon (HEOS) speakers


@pytest.fixture
def denon(rig, monkeypatch):
    from tapedeck import deck as deck_module

    monkeypatch.setattr(deck_module, "SETTLE", 0.2)
    rig.server.players["den"]["provider"] = "heos--x1"
    rig.deck.players["den"]["provider"] = "heos--x1"
    rig.play("den", ALBUM)
    rig.until(lambda: rig.deck.player().get("playback_state") == "playing")
    rig.server.calls.clear()
    return rig


def order(rig):
    return [c for c, _ in rig.server.calls if c.startswith(("players/cmd", "player_queues/play"))]


def test_a_new_song_on_a_denon_waits_for_it_to_stop(denon):
    rig = denon
    rig.deck._play(make_item({**TRACKS_BY_URI["library://album/album2"]}), None)
    rig.until(lambda: "player_queues/play_media" in order(rig))
    assert order(rig) == ["players/cmd/stop", "player_queues/play_media"]
    rig.until(lambda: rig.deck.now().state == "playing")


def test_next_and_previous_on_a_denon_also_start_from_a_stop(denon):
    rig = denon
    rig.press("r1")
    rig.until(lambda: rig.deck.queues["den"]["current_index"] == 1 and rig.deck.now().state == "playing")
    assert order(rig) == ["players/cmd/stop", "player_queues/play_index"]
    rig.server.calls.clear()
    rig.press("l1")
    rig.until(lambda: rig.deck.queues["den"]["current_index"] == 0 and rig.deck.now().state == "playing")
    assert rig.server.commands("player_queues/play_index")[0]["index"] == 0


def test_a_denon_that_is_not_playing_is_not_stopped(denon):
    rig = denon
    rig.server._set("den", "paused")
    rig.until(lambda: rig.deck.now().state == "paused")
    rig.server.calls.clear()
    rig.deck._play(make_item({**TRACKS_BY_URI["library://album/album2"]}), None)
    rig.until(lambda: rig.server.commands("player_queues/play_media"))
    assert "players/cmd/stop" not in order(rig)


def test_other_speakers_change_songs_as_before(rig):
    rig.play("den", ALBUM)
    rig.server.calls.clear()
    rig.press("r1")
    rig.until(lambda: rig.server.commands("players/cmd/next"))
    assert "players/cmd/stop" not in order(rig)


def test_a_denon_played_to_another_way_is_not_stopped(denon):
    rig = denon
    rig.deck.players["den"]["active_output_protocol"] = "airplay-x"
    rig.deck._play(make_item({**TRACKS_BY_URI["library://album/album2"]}), None)
    rig.until(lambda: rig.server.commands("player_queues/play_media"))
    assert "players/cmd/stop" not in order(rig)


@pytest.mark.parametrize("what", ["choose", "pause", "again"])
def test_a_waiting_song_is_dropped_by_anything_newer(denon, monkeypatch, what):
    from tapedeck import deck as deck_module

    monkeypatch.setattr(deck_module, "SETTLE", 0.6)
    rig = denon
    rig.deck._play(make_item({**TRACKS_BY_URI["library://album/album2"]}), None)
    rig.until(lambda: rig.deck._after)
    if what == "choose":
        rig.deck.choose("kitchen")
    elif what == "pause":
        rig.press("a")
    else:
        rig.deck._play(make_item({**TRACKS_BY_URI["library://album/album3"]}), None)
    rig.run(1.0)
    played = [a["media"] for a in rig.server.commands("player_queues/play_media")]
    assert played == (["library://album/album3"] if what == "again" else [])


def test_the_last_song_on_a_denon_has_no_next(denon):
    rig = denon
    last = len(rig.server.lists["den"]) - 1
    rig.server._load("den", last)
    rig.server._set("den", "playing")
    rig.until(lambda: rig.deck.queues["den"]["current_index"] == last)
    rig.server.calls.clear()
    rig.press("r1")
    rig.run(0.3)
    assert not order(rig) and "last one" in rig.deck.toast


@pytest.mark.parametrize("late", [True, False])
def test_pressing_next_twice_moves_two_songs(denon, late):
    rig = denon
    rig.press("r1")
    if late:
        rig.until(lambda: rig.deck._after)
    rig.press("r1")
    rig.until(lambda: rig.deck.queues["den"]["current_index"] == 2 and rig.deck.now().state == "playing")
    rig.run(0.4)
    assert order(rig) == ["players/cmd/stop", "player_queues/play_index"]
    assert rig.server.commands("player_queues/play_index")[0]["index"] == 2


def test_next_counts_from_where_the_server_really_is(denon):
    rig = denon
    rig.press("r1")
    rig.until(lambda: rig.deck.queues["den"]["current_index"] == 1 and rig.deck.now().state == "playing")
    rig.server._load("den", 4)  # it skipped a song or two
    rig.until(lambda: rig.deck.queues["den"]["current_index"] == 4)
    rig.server.calls.clear()
    rig.press("r1")
    rig.until(lambda: rig.server.commands("player_queues/play_index"))
    assert rig.server.commands("player_queues/play_index")[0]["index"] == 5


def test_next_again_while_the_song_is_still_loading_on_a_denon(denon):
    rig = denon
    rig.press("r1")
    rig.until(lambda: rig.deck._went)
    rig.press("r1")
    rig.until(lambda: [a["index"] for a in rig.server.commands("player_queues/play_index")] == [1, 2])
    assert order(rig) == ["players/cmd/stop", "player_queues/play_index"] * 2


@pytest.mark.parametrize("late", [True, False])
def test_pause_calls_off_a_song_that_is_waiting_for_a_denon(denon, late):
    rig = denon
    rig.press("r1")
    if late:
        rig.until(lambda: rig.deck._after)
    rig.press("a")
    rig.run(0.6)
    assert order(rig) == ["players/cmd/stop"] and rig.deck.now().state == "idle"
    rig.press("a")
    rig.until(lambda: rig.deck.now().state == "playing")


def test_a_late_stop_answer_does_not_bring_an_old_song_back(denon):
    rig = denon
    rig.server.faults["delay"] = 0.3
    rig.deck._play(make_item({**TRACKS_BY_URI["library://album/album2"]}), None)
    rig.deck._play(make_item({**TRACKS_BY_URI["library://album/album3"]}), None)
    rig.run(1.5)
    assert [a["media"] for a in rig.server.commands("player_queues/play_media")] == ["library://album/album3"]


def test_changing_the_queue_does_not_call_off_a_song_on_its_way(denon):
    rig = denon
    rig.deck._play(make_item({**TRACKS_BY_URI["library://album/album2"]}), None)
    rig.deck.enqueue(make_item({**TRACKS_BY_URI["library://album/album3"]}), "add", "Added.")
    rig.until(lambda: any(a["media"].endswith("album2") for a in rig.server.commands("player_queues/play_media")))


def test_a_denon_playing_something_else_is_not_given_an_old_list(denon):
    rig = denon
    rig.deck.queues["den"]["active"] = False
    rig.press("r1")
    rig.until(lambda: rig.server.commands("players/cmd/next"))
    assert order(rig) == ["players/cmd/next"]


# a speaker Music Assistant has lost touch with


def test_a_speaker_out_of_touch_says_so_and_says_when_it_is_back(rig):
    rig.play("den", ALBUM)
    rig.server.calls.clear()
    with rig.server._lock:
        rig.server.players["den"]["available"] = False
        rig.server._event("player_updated", "den", dict(rig.server.players["den"]))
    rig.until(lambda: rig.deck.out_of_touch)
    rig.press("a")
    assert "lost touch with Den" in rig.deck.toast
    rig.run(0.1)
    assert not [c for c, _ in rig.server.calls if c.startswith("players/cmd")]
    with rig.server._lock:
        rig.server.players["den"]["available"] = True
        rig.server._event("player_updated", "den", dict(rig.server.players["den"]))
    rig.until(lambda: rig.deck.toast == "Den is back.")
    assert not rig.deck.out_of_touch


def test_a_speaker_back_without_a_word_is_seen_by_asking_again(rig, monkeypatch):
    """Music Assistant can say a speaker is lost, then mark it back and not say so."""
    monkeypatch.setattr("tapedeck.deck.RECHECK", 0.2)
    rig.play("den", ALBUM)
    with rig.server._lock:
        rig.server.players["den"]["available"] = False
        rig.server._event("player_updated", "den", dict(rig.server.players["den"]))
        rig.server.calls.clear()
    rig.until(lambda: rig.deck.out_of_touch)
    rig.press("a")
    with rig.server._lock:
        rig.server.players["den"]["available"] = True  # and no event
    rig.until(lambda: not rig.deck.out_of_touch, 3.0)
    assert rig.deck.toast == "Den is back."
    asked = [c for c, _ in rig.server.calls if c == "players/all"]
    rig.run(0.6)
    assert [c for c, _ in rig.server.calls if c == "players/all"] == asked  # stops asking once it is back


def test_a_speaker_still_out_of_touch_is_asked_about_now_and_then_not_all_the_time(rig, monkeypatch):
    monkeypatch.setattr("tapedeck.deck.RECHECK", 0.2)
    rig.play("den", ALBUM)
    with rig.server._lock:
        rig.server.players["den"]["available"] = False
        rig.server._event("player_updated", "den", dict(rig.server.players["den"]))
        rig.server.calls.clear()
    rig.until(lambda: rig.deck.out_of_touch)
    rig.run(1.1)
    asked = len([c for c, _ in rig.server.calls if c == "players/all"])
    assert 2 <= asked <= 6 and rig.deck.out_of_touch


# songs on an artist's page, and sorting


def artist_page(sources=(("spotify--x", "p"),), state=None, albums=(), tracks=(), clock=None, rest=None, later=2.0):
    """An artist's page with nothing slow answered yet, and what it asks for by then."""
    from tapedeck import shelf
    from tapedeck.media import Item

    asked = {}

    class Client:
        def read(self, command, done, **args):
            asked[command.split("/")[-1]] = (done, args)

        def call(self, command, done, **args):  # sent once: not again when Spotify says no
            asked[command.split("/")[-1]] = (done, {**args, "sent_by": "call"})

    item = Item("Pixies", kind="artist", uri="library://artist/1", item_id="1", provider="library", sources=sources)
    clock = clock or [0.0]
    page = shelf.open_item(Client(), item, clock=lambda: clock[0], state=state, rest=rest)
    page.open()
    asked["artist_albums"][0](list(albums), None)
    asked["artist_tracks"][0](list(tracks), None)
    page.tick()
    clock[0] += later
    page.tick()
    return page, asked


def song(name, uri=None, artist="p", provider="spotify--x"):
    return {"name": name, "uri": uri or f"spotify://track/{name}", "media_type": "track", "provider": provider, "artists": [{"name": "Pixies", "item_id": artist}]}


def record(name, year):
    return {"name": name, "uri": f"spotify://album/{name}", "media_type": "album", "year": year, "provider": "spotify--x"}


def shown(page, kind="track"):
    return [i.name for i in page.items if i.kind == kind]


def test_found_songs_show_while_top_songs_are_slow_then_the_popular_ones_go_first():
    page, asked = artist_page(tracks=[song("Hey", "library://track/1", "1", "library"), song("Tame", "library://track/2", "1", "library")])
    done, args = asked["search"]
    assert args["search_query"] == "Pixies" and args["providers"] == ["spotify--x"] and args["media_types"] == ["track"]
    done({"tracks": [song("Debaser"), song("Cover", artist="other"), song("Gigantic"), song("Hey", "spotify://track/hey"), song("Debaser", "spotify://track/again")]}, None)
    assert shown(page) == ["Hey", "Tame", "Debaser", "Gigantic"] and page.looking
    asked["top_tracks"][0]([song("Where"), song("Gigantic", "spotify://track/other"), song("Hey", "spotify://track/hey2")], None)
    assert shown(page) == ["Where", "Gigantic", "Hey", "Tame", "Debaser"]
    assert [i.uri for i in page.items if i.name == "Hey"] == ["library://track/1"]


def test_no_quick_search_when_the_top_songs_are_remembered():
    clock = [0.0]
    page, asked = artist_page(clock=clock, later=0.5)
    assert "search" not in asked
    asked["top_tracks"][0]([song("Where"), song("Hey")], None)
    clock[0] = 5.0
    page.tick()
    assert "search" not in asked and shown(page) == ["Where", "Hey"]


def test_a_quick_search_asks_spotify_once_and_rests_when_it_is_not_quick():
    from tapedeck.shelf import REST, Rest

    clock, rest = [0.0], Rest()
    _, asked = artist_page(clock=clock, rest=rest)
    assert asked["search"][1]["limit"] <= 10  # Spotify gives ten at a time
    clock[0] += 8.0
    asked["search"][0]({}, None)
    _, asked = artist_page(clock=clock, rest=rest)
    assert "search" not in asked
    clock[0] += REST
    _, asked = artist_page(clock=clock, rest=rest)
    assert "search" in asked


def test_one_quick_search_at_a_time():
    from tapedeck.shelf import Rest

    clock, rest = [0.0], Rest()
    _, first = artist_page(clock=clock, rest=rest)
    _, second = artist_page(clock=clock, rest=rest)
    assert "search" in first and "search" not in second
    first["search"][0]({}, None)
    assert "search" in artist_page(clock=clock, rest=rest)[1]


@pytest.mark.parametrize("error, rests", [(net.MAError(25, "slow down"), True), (net.MAError(net.OFFLINE), False)])
def test_a_refused_quick_search_rests_but_lost_wifi_does_not(error, rests):
    from tapedeck.shelf import Rest

    clock, rest = [0.0], Rest()
    _, asked = artist_page(clock=clock, rest=rest)
    clock[0] += 7.0
    asked["search"][0](None, error)
    assert ("search" not in artist_page(clock=clock, rest=rest)[1]) == rests


def test_top_songs_are_waited_for_again_after_a_refresh():
    clock = [0.0]
    page, asked = artist_page(clock=clock, later=0.5)
    old = asked["top_tracks"][0]
    old([song("Where")], None)
    page.refresh()
    asked["artist_albums"][0]([], None)
    asked["artist_tracks"][0]([], None)
    page.tick()
    old([song("Where")], None)  # late, from before
    clock[0] += 2.0
    page.tick()
    assert "search" in asked


@pytest.mark.parametrize("error", [net.MAError(net.TIMEOUT), net.MAError(25, "slow down")])
def test_a_list_that_never_came_is_not_asked_for_twice(error):
    from tapedeck import shelf

    clock = [0.0]
    page, asked = artist_page(clock=clock)
    asked["search"][0]({}, None)
    asked["top_tracks"][0]([], None)
    clock[0] = 91.0
    asked.pop("artist_albums")[0](None, error)
    assert not page.looking and page.note
    clock[0] += sum(shelf.ASK_AGAIN)
    page.tick()
    assert "artist_albums" not in asked


def test_an_artist_who_is_not_saved_shows_at_once():
    from tapedeck import shelf
    from tapedeck.media import Item

    asked = []

    class Client:
        def read(self, command, done, **args):
            asked.append((command, args))

        call = read

    item = Item("Pixies", kind="artist", uri="spotify--x://artist/p", item_id="p", provider="spotify--x")
    page = shelf.open_item(Client(), item, clock=lambda: 0.0)
    page.open()
    assert [i.kind for i in page.items] == ["play_all", "shuffle_all"] and not page.loading
    page.tick()
    assert [c for c, _ in asked] == ["music/artists/top_tracks", "music/artists/artist_albums"]
    asked.clear()
    page = shelf.open_item(Client(), Item("Pixies", kind="artist", uri="ytmusic--y://artist/p", item_id="p", provider="ytmusic--y"), clock=lambda: 0.0)
    page.open()
    assert page.loading and [c for c, _ in asked] == ["music/artists/artist_albums"]  # then its songs


def test_a_chosen_song_stays_chosen_when_the_popular_ones_arrive():
    page, asked = artist_page()
    asked["search"][0]({"tracks": [song("Tame"), song("Hey")]}, None)
    page.move(2)
    assert page.current().name == "Tame"
    asked["top_tracks"][0]([song("Where"), song("Hey")], None)
    assert page.current().name == "Tame" and shown(page) == ["Where", "Hey", "Tame"]


def test_a_quick_search_that_fails_says_nothing_and_only_spotify_is_searched():
    page, asked = artist_page()
    asked["search"][0](None, net.MAError(1, "no"))
    assert page.note == ""
    assert "search" not in artist_page(sources=(("ytmusic--y", "p"),))[1]


def test_slow_top_songs_are_waited_for():
    _, asked = artist_page()
    assert asked["top_tracks"][1]["timeout"] >= 60 and asked["artist_albums"][1]["timeout"] >= 60


def test_an_artists_albums_can_be_sorted_and_put_back(tmp_path):
    from tapedeck.config import State

    page, asked = artist_page(state=State(tmp_path), tracks=[song("Tame"), song("Hey")], albums=[record("Bossanova", 1990), record("Unknown", None), record("Doolittle", 1989)])
    page.sort_by("Newest albums")
    assert [i.kind for i in page.items][2] == "album" and shown(page, "album") == ["Bossanova", "Doolittle", "Unknown"]
    page.sort_by("Oldest albums")
    assert shown(page, "album") == ["Doolittle", "Bossanova", "Unknown"] and shown(page) == ["Tame", "Hey"]
    asked["artist_albums"][0]([record("Surfer Rosa", 1988)], None)
    assert shown(page, "album") == ["Surfer Rosa", "Doolittle", "Bossanova", "Unknown"]
    page.sort_by("A to Z")
    assert shown(page) == ["Hey", "Tame"] and [i.kind for i in page.items][:3] == ["play_all", "shuffle_all", "track"]
    assert artist_page(state=State(tmp_path), tracks=[song("Tame"), song("Hey")])[0].sorting.now == "A to Z"
    page.sort_by("Popular")
    assert shown(page) == ["Tame", "Hey"] and shown(page, "album") == ["Bossanova", "Unknown", "Doolittle", "Surfer Rosa"]


def test_a_list_is_sorted_from_its_menu_and_remembers(rig):
    rig.press("b")
    rig.app.shelf.switch(3)
    rig.until(loaded(rig))
    page = rig.app.shelf.page
    first = page.items[0].name
    rig.press("down", "select")
    rows = [w for w, _, _ in rig.app.menu.rows]
    assert "Sort: A to Z" in rows
    rig.press(*["down"] * rows.index("Sort: A to Z"), "a")
    assert rig.app.menu.title == "Sort" and rig.app.menu.rows[rig.app.menu.cursor][0] == "A to Z *"
    ways = [w for w, _, _ in rig.app.menu.rows]
    rig.press(*["down"] * ways.index("Newest"), "a")
    assert rig.app.menu is None and page.cursor == 0
    rig.until(lambda: not page.loading)
    assert page.items[0].year == max(i.year for i in page.items) and page.items[0].name != first
    sent = rig.server.commands("music/albums/library_items")[-1]
    assert sent["sort_field"] == "year" and sent["sort_direction"] == "desc"
    from tapedeck.shelf import Shelf

    again = Shelf(rig.client, state=rig.app.state)
    again.switch(3)
    assert again.page.sorting.now == "Newest"


def test_a_sort_the_server_will_not_do_can_be_changed_back(rig):
    rig.app.state.set("sort_albums", "Newest")
    rig.app.state.set("sort_artists", ["odd"])
    from tapedeck.shelf import Shelf

    rig.app.shelf = Shelf(rig.client, extra=(rig.app.queue_page,), state=rig.app.state)
    rig.server.faults["fail"]["music/albums/library_items"] = (1, "No such sort")
    rig.press("b")
    rig.app.shelf.switch(3)
    page = rig.app.shelf.page
    rig.until(lambda: page.error)
    rig.press("select")
    assert [w for w, _, _ in rig.app.menu.rows] == ["Sort: Newest", "Refresh this list"]


def test_lists_played_in_their_own_order_have_no_sort(rig):
    rig.press("b")
    rig.app.shelf.switch(3)
    rig.until(loaded(rig))
    rig.press("a")
    rig.until(lambda: rig.app.shelf.depth == 2 and loaded(rig)())
    rig.press("down", "select")
    assert not [w for w, _, _ in rig.app.menu.rows if w.startswith("Sort")]
