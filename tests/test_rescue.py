import pytest

from fakeserver.fake_ma import EVERYTHING
from tapedeck import client as net
from tapedeck import rescue
from tapedeck.config import State
from tapedeck.media import make_item

PLAYLIST = "library://playlist/playlist0"
PLAY = "players/cmd/play_pause"
HELD = "players/cmd/play"
OTHER = "library://album/album1"


@pytest.fixture(autouse=True)
def quick(monkeypatch):
    monkeypatch.setattr(rescue, "LOOK_AGAIN", 0.1)


def playing_song_two_at(rig, seconds):
    """Song 2 of a 130 song list, paused part way in."""
    rig.play("den", PLAYLIST)
    rig.press("r1")
    rig.until(lambda: rig.deck.queues["den"]["current_index"] == 1 and rig.deck.now().state == "playing" and not rig.deck.cue)
    rig.server._command("players/cmd/seek", {"player_id": "den", "position": seconds})
    rig.until(lambda: rig.deck.now().elapsed >= seconds)
    rig.run(0.1)
    rig.press("a")
    rig.until(lambda: rig.deck.now().state == "paused")
    rig.run(0.1)
    rig.server.calls.clear()


def names(rig):
    return [t["uri"] for t in rig.server.lists["den"]]


def test_play_waits_until_the_service_is_back(rig):
    playing_song_two_at(rig, 40)
    rig.server.faults["services_down"].add("spotify")
    rig.press("a")
    rig.until(lambda: "still starting" in rig.deck.toast)
    rig.run(0.4)
    assert not rig.server.commands(PLAY) and not rig.server.stuck
    rig.server.faults["services_down"].clear()
    rig.until(lambda: rig.deck.now().state == "playing")
    assert len(rig.server.commands(HELD)) == 1 and not rig.server.commands(PLAY)
    assert not rig.server.commands("player_queues/clear")


def test_waiting_stops_when_another_speaker_is_chosen(rig):
    playing_song_two_at(rig, 40)
    rig.server.faults["services_down"].add("spotify")
    rig.press("a")
    rig.until(lambda: "still starting" in rig.deck.toast)
    rig.deck.choose("kitchen")
    rig.server.faults["services_down"].clear()
    rig.run(0.5)
    assert not rig.server.commands(PLAY)


def test_waiting_gives_up_in_the_end(rig, monkeypatch):
    monkeypatch.setattr(rescue, "HOLD_LIMIT", 0.3)
    playing_song_two_at(rig, 40)
    rig.server.faults["services_down"].add("spotify")
    rig.press("a")
    rig.until(lambda: "has not come back" in rig.deck.toast)
    assert not rig.server.commands(PLAY)


def test_play_is_not_held_up_once_connected_for_a_while(rig, monkeypatch):
    monkeypatch.setattr(rescue, "FRESH", -1)
    playing_song_two_at(rig, 40)
    rig.press("a")
    rig.until(lambda: rig.deck.now().state == "playing")
    assert not rig.server.commands("providers")


def test_play_still_works_when_the_services_can_not_be_listed(rig):
    playing_song_two_at(rig, 40)
    rig.server.faults["fail"]["providers"] = (22, "Not allowed")
    rig.press("a")
    rig.until(lambda: rig.deck.now().state == "playing")


def test_a_marked_list_comes_back_the_same_at_the_same_point(rig):
    playing_song_two_at(rig, 40)
    before, title = names(rig), rig.deck.now().title
    rig.server.stuck.add("den")
    rig.server.queues["den"]["current_index"] = 1
    rig.press("a")
    rig.until(lambda: rig.server.commands("player_queues/play_index"))
    sent = rig.server.commands("player_queues/play_index")[0]
    assert sent["queue_id"] == "den" and sent["index"] == 1 and 40 <= sent["seek_position"] <= 100
    rig.until(lambda: names(rig) == before)
    rig.until(lambda: rig.deck.now().state == "playing")
    assert rig.deck.now().title == title and not rig.deck.confirm
    assert rig.server.commands("player_queues/clear") == [{"queue_id": "den", "skip_stop": True}]
    rig.until(lambda: not State(rig.folder).get("rescue"))


def test_the_song_is_found_even_if_the_server_lost_its_place(rig):
    playing_song_two_at(rig, 40)
    rig.server.stuck.add("den")
    rig.server.queues["den"]["current_index"] = 5
    rig.deck.queues["den"]["current_index"] = 5
    rig.press("a")
    rig.until(lambda: rig.server.commands("player_queues/play_index"))
    assert rig.server.commands("player_queues/play_index")[0]["index"] == 1


def test_an_old_place_is_not_used(rig):
    playing_song_two_at(rig, 40)
    rig.deck.rescue._spots["den"][2] -= 13 * 3600
    rig.server.stuck.add("den")
    rig.press("a")
    rig.until(lambda: rig.server.commands("player_queues/play_index"))
    assert rig.server.commands("player_queues/play_index")[0]["seek_position"] == 0


def test_a_marked_list_is_left_alone_while_the_service_is_down(rig, monkeypatch):
    playing_song_two_at(rig, 40)
    monkeypatch.setattr(rescue, "FRESH", -1)
    rig.server.faults["services_down"].add("spotify")
    rig.press("a")
    rig.until(lambda: "again in a minute" in rig.deck.toast)
    assert not rig.server.commands("player_queues/clear") and len(names(rig)) == 130


def test_songs_that_really_are_gone_are_not_tried_for_ever(rig):
    playing_song_two_at(rig, 40)
    rig.server.faults["fail"][PLAY] = (2, "The requested media can not be found")
    rig.server.stuck.add("den")
    rig.press("a")
    rig.until(lambda: len(rig.server.commands("player_queues/clear")) == 1 and len(names(rig)) == 130)
    rig.server.stuck.add("den")
    rig.server._set("den", "paused")
    rig.until(lambda: rig.deck.now().state == "paused")
    rig.press("a")
    rig.run(0.4)
    assert len(rig.server.commands("player_queues/clear")) == 1


def test_a_list_that_could_not_be_put_back_is_kept_and_finished_later(rig):
    playing_song_two_at(rig, 40)
    before = names(rig)
    rig.server.stuck.add("den")
    rig.server.faults["fail"]["player_queues/play_media"] = (1, "Spotify is busy")
    rig.press("a")
    rig.until(lambda: "Your list is safe" in rig.deck.toast)
    kept = State(rig.folder).get("rescue")["den"]
    assert kept["uris"] == before and kept["at"] == 1 and kept["seconds"] >= 40
    rig.server.faults["fail"].clear()
    rig.press("a")
    rig.until(lambda: names(rig) == before and rig.deck.now().state == "playing")
    rig.until(lambda: not State(rig.folder).get("rescue"))
    assert rig.server.commands("player_queues/play_index")[-1]["index"] == 1


def test_a_server_that_only_takes_addresses_still_gets_the_list(rig):
    playing_song_two_at(rig, 40)
    before = names(rig)
    rig.server.faults["addresses_only"] = True
    rig.server.stuck.add("den")
    rig.press("a")
    rig.until(lambda: names(rig) == before and rig.deck.now().state == "playing")


def test_a_not_found_message_with_a_good_list_changes_nothing(rig):
    playing_song_two_at(rig, 40)
    rig.server.faults["fail"][PLAY] = (2, "The requested media can not be found")
    rig.press("a")
    rig.until(lambda: rig.deck.toast)
    rig.run(0.3)
    assert not rig.server.commands("player_queues/clear") and "can not be found" in rig.deck.toast


def test_another_speaker_using_spotify_is_asked_about_first(rig):
    playing_song_two_at(rig, 40)
    before = names(rig)
    rig.server.stuck.add("den")
    rig.deck.queues["kitchen"].update(state="playing", current_item={"streamdetails": {"provider": "spotify--abc123"}})
    rig.press("a")
    rig.until(lambda: rig.deck.confirm)
    rig.run(0.2)
    assert not rig.server.commands("player_queues/clear")
    rig.press("a")
    rig.until(lambda: names(rig) == before and rig.deck.now().state == "playing")
    assert len(rig.server.commands("player_queues/clear")) == 1


def browse_and_play(rig, uri=OTHER):
    rig.deck._play(make_item({**EVERYTHING[uri]}), None)


def test_choosing_something_else_drops_an_unfinished_list(rig):
    playing_song_two_at(rig, 40)
    rig.server.stuck.add("den")
    rig.server.faults["fail"]["player_queues/play_media"] = (1, "Spotify is busy")
    rig.press("a")
    rig.until(lambda: "Your list is safe" in rig.deck.toast)
    rig.server.faults["fail"].clear()
    browse_and_play(rig)
    rig.until(lambda: rig.deck.now().state == "playing")
    new = names(rig)
    rig.press("a")
    rig.until(lambda: rig.deck.now().state == "paused")
    rig.press("a")
    rig.until(lambda: rig.deck.now().state == "playing")
    rig.run(0.2)
    assert names(rig) == new and not State(rig.folder).get("rescue")


def test_an_unfinished_list_is_dropped_if_something_else_filled_the_queue(rig):
    playing_song_two_at(rig, 40)
    rig.server.stuck.add("den")
    rig.server.faults["fail"]["player_queues/play_media"] = (1, "Spotify is busy")
    rig.press("a")
    rig.until(lambda: "Your list is safe" in rig.deck.toast)
    rig.server.faults["fail"].clear()
    rig.server.lists["den"] = [EVERYTHING[PLAYLIST.replace("playlist/playlist0", f"track/track{i}")] for i in range(99)]
    rig.server._load("den", 0)
    rig.server._set("den", "paused")
    rig.until(lambda: rig.deck.queues["den"]["items"] == 99)
    rig.server.calls.clear()
    rig.press("a")
    rig.until(lambda: rig.deck.now().state == "playing")
    assert not rig.server.commands("player_queues/clear") and len(names(rig)) == 99


@pytest.mark.parametrize(
    "job",
    [
        None, [], "x", {"uris": []}, {"uris": ["a"], "at": 5, "seconds": 0, "added": 0, "full": 1, "when": 1},
        {"uris": ["a"], "at": 0, "seconds": -1, "added": 0, "full": 1, "when": 1}, {"uris": [3], "at": 0, "seconds": 0, "added": 0, "full": 1, "when": 1},
    ],
)  # fmt: skip
def test_a_damaged_saved_job_is_ignored(job):
    assert not rescue.job_ok(job)


def test_an_old_saved_job_is_ignored(make_rig, tmp_path):
    State(tmp_path).set("rescue", {"den": {"uris": ["library://track/track1"], "at": 0, "seconds": 0, "added": 0, "full": 1, "when": 1000}})
    rig = make_rig().start()
    assert not rig.deck.rescue._jobs


def test_pressing_play_again_meanwhile_does_not_run_it_twice(rig):
    playing_song_two_at(rig, 40)
    before = names(rig)
    rig.server.stuck.add("den")
    rig.server.faults["delay"] = 0.05
    rig.press("a")
    rig.until(lambda: rig.deck.rescue.busy("den"))
    for _ in range(6):
        rig.press("a")
        rig.press("r1")
    rig.until(lambda: not rig.deck.rescue.busy("den"))
    rig.server.faults["delay"] = 0
    rig.run(0.3)
    assert names(rig) == before and len(rig.server.commands("player_queues/clear")) == 1
    assert len(rig.server.commands("player_queues/play_index")) == 1
    assert not rig.server.commands("players/cmd/next")


def test_music_started_from_a_phone_meanwhile_is_left_alone(rig, monkeypatch):
    playing_song_two_at(rig, 40)
    monkeypatch.setattr(rescue, "FRESH", -1)
    rig.server.stuck.add("den")
    late, real = [], rig.client.read
    monkeypatch.setattr(
        rig.client, "read", lambda c, done, **a: late.append((c, done, a)) if c == "providers" else real(c, done, **a)
    )
    rig.press("a")
    rig.until(lambda: late)
    rig.server._play_media({"queue_id": "den", "media": OTHER})
    rig.until(lambda: rig.deck.queues["den"]["state"] == "playing")
    new = names(rig)
    c, done, a = late[0]
    real(c, done, **a)
    rig.run(0.4)
    assert names(rig) == new and not rig.server.commands("player_queues/clear")


@pytest.mark.parametrize("when", ["items", "providers"])
def test_a_late_answer_never_undoes_a_newer_choice(rig, monkeypatch, when):
    playing_song_two_at(rig, 40)
    monkeypatch.setattr(rescue, "FRESH", -1)
    rig.server.stuck.add("den")
    late, real = [], rig.client.read
    slow = "player_queues/items" if when == "items" else "providers"
    monkeypatch.setattr(
        rig.client, "read", lambda c, done, **a: late.append((c, done, a)) if c == slow else real(c, done, **a)
    )
    rig.press("a")
    rig.until(lambda: late)
    browse_and_play(rig)
    rig.until(lambda: rig.deck.now().state == "playing")
    new = names(rig)
    for c, done, a in late:
        real(c, done, **a)
    rig.run(0.5)
    assert names(rig) == new and not rig.server.commands("player_queues/clear")


def test_a_held_press_never_touches_newer_music(rig):
    playing_song_two_at(rig, 40)
    rig.server.faults["services_down"].add("spotify")
    rig.press("a")
    rig.until(lambda: rig.deck.rescue._hold)
    browse_and_play(rig, "library://radio/radio0")
    rig.until(lambda: rig.deck.now().state == "playing")
    rig.server.faults["services_down"].clear()
    rig.run(0.5)
    assert rig.deck.now().state == "playing" and not rig.server.commands(PLAY) and not rig.server.commands(HELD)


def test_a_held_press_is_dropped_if_something_else_started_the_music(rig):
    playing_song_two_at(rig, 40)
    rig.server.faults["services_down"].add("spotify")
    rig.press("a")
    rig.until(lambda: rig.deck.rescue._hold)
    rig.server._set("den", "playing")
    rig.until(lambda: not rig.deck.rescue._hold)
    rig.server.faults["services_down"].clear()
    rig.run(0.4)
    assert not rig.server.commands(HELD)


def test_next_while_the_service_is_down_is_not_sent_late(rig):
    playing_song_two_at(rig, 40)
    rig.server.faults["services_down"].add("spotify")
    rig.press("r1")
    rig.until(lambda: "Try again in a moment" in rig.deck.toast)
    rig.server.faults["services_down"].clear()
    rig.run(0.4)
    assert not rig.server.commands("players/cmd/next")


def test_one_dead_song_does_not_rebuild_the_list(rig):
    playing_song_two_at(rig, 40)
    rig.server.faults["fail"][PLAY] = (2, "The requested media can not be found")
    real = rig.server._command

    def one_dead(command, args):
        out = real(command, args)
        if command == "player_queues/items":
            out[1]["available"] = False
        return out

    rig.server._command = one_dead
    rig.press("a")
    rig.until(lambda: rig.server.commands("player_queues/items"))
    rig.run(0.3)
    assert not rig.server.commands("player_queues/clear")


def test_a_lost_answer_to_clear_never_loses_the_list(rig, monkeypatch):
    playing_song_two_at(rig, 40)
    before = names(rig)
    rig.server.stuck.add("den")
    real = rig.client.call

    def lose(command, done=None, *a, **k):
        if command != "player_queues/clear":
            return real(command, done, *a, **k)
        return real(command, lambda r, e: done(None, net.MAError(net.TIMEOUT)), *a, **k)

    monkeypatch.setattr(rig.client, "call", lose)
    rig.press("a")
    rig.until(lambda: "Your list is safe" in rig.deck.toast and not names(rig))
    monkeypatch.setattr(rig.client, "call", real)
    rig.until(lambda: rig.deck.queues["den"]["items"] == 0)
    rig.press("a")
    rig.until(lambda: names(rig) == before and not State(rig.folder).get("rescue"))


def test_losing_the_connection_half_way_keeps_the_list_for_later(rig):
    playing_song_two_at(rig, 40)
    before = names(rig)
    rig.server.stuck.add("den")
    rig.server.faults["delay"] = 0.1
    rig.press("a")
    rig.until(lambda: rig.server.commands("player_queues/play_media"))
    rig.client.reconnect()
    rig.server.faults["delay"] = 0
    rig.until(lambda: rig.client.state == "ready" and rig.deck.loaded)
    rig.run(0.5)
    assert not rig.deck.rescue.busy("den") and State(rig.folder).get("rescue")["den"]["uris"] == before
    rig.server._set("den", "paused")
    rig.until(lambda: rig.deck.now().state != "playing")
    rig.press("a")
    rig.until(lambda: names(rig) == before and not State(rig.folder).get("rescue"))


def test_your_place_is_remembered_after_quitting(rig):
    playing_song_two_at(rig, 40)
    rig.until(lambda: "den" in (State(rig.folder).get("spots") or {}))
    rig.app.state.flush()
    uri, seconds, _ = State(rig.folder).get("spots")["den"]
    assert uri == names(rig)[1] and seconds >= 40
