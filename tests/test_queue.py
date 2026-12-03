import pytest

from tapedeck import app as app_module
from tapedeck.config import State
from tapedeck.upnext import queue_row
from tapedeck.voice import IDLE, LISTENING, THINKING

ALBUM = "library://album/album1"


@pytest.fixture
def queue(rig, monkeypatch):
    """The Queue tab, with an album playing from its third song."""
    monkeypatch.setattr(app_module, "LIST_SETTLE", 0.05)
    rig.play("den", ALBUM)
    rig.press("r1")
    rig.until(lambda: rig.deck.queues["den"]["current_index"] == 1)
    rig.press("r1")
    rig.until(lambda: rig.deck.queues["den"]["current_index"] == 2 and rig.deck.now().state == "playing")
    rig.press("b", "l1")
    rig.until(lambda: rig.app.queue_page.items and not rig.app.queue_page.loading)
    rig.run(0.2)
    rig.server.calls.clear()
    return rig


def shown(rig):
    """From the song that is playing."""
    return [i.item_id for i in rig.app.queue_page.items if i.kind != "played"]


def place(rig):
    """Where the cursor is, from the song that is playing."""
    return rig.app.queue_page.cursor - rig.app.queue_page.playing


def held(rig):
    return [t["item_id"] for t in rig.server.lists["den"]]


def pick(rig, words):
    rig.press("select")
    names = [w for w, _, _ in rig.app.menu.rows]
    rig.app.menu.cursor = names.index(words)
    rig.press("a")


def test_what_has_played_can_be_played_again(queue):
    page = queue.app.queue_page
    assert [i.kind for i in page.items[:3]] == ["played", "played", "now"]
    queue.press("up")
    assert page.current().item_id == held(queue)[1]
    queue.press("a")
    queue.until(lambda: queue.deck.queues["den"]["current_index"] == 1)
    assert queue.app.screen == "deck" and len(held(queue)) > 10


def test_what_has_played_can_be_queued_again_but_not_moved(queue):
    queue.press("up", "select")
    assert [w for w, _, _ in queue.app.menu.rows] == ["Play this now", "Play next", "Add to the end", "Like", "Clear the queue", "Refresh this list"]
    queue.press("b")
    want = queue.app.queue_page.current().uri
    pick(queue, "Play next")
    queue.until(lambda: queue.server.lists["den"][3]["uri"] == want)


def test_a_very_long_past_is_cut_short(queue, monkeypatch):
    from tapedeck import upnext

    monkeypatch.setattr(upnext, "BEHIND", 1)
    queue.app.queue_page.refresh()
    queue.until(lambda: [i.kind for i in queue.app.queue_page.items[:2]] == ["played", "now"])
    assert place(queue) == 0


def test_the_queue_starts_at_the_song_that_is_playing(queue):
    assert queue.app.shelf.names[-1] == "Queue" and queue.app.shelf.page is queue.app.queue_page
    items = queue.app.queue_page.items
    assert items[2].kind == "now" and {i.kind for i in items[3:]} == {"queued"} and queue.app.queue_page.cursor == 2
    assert shown(queue) == held(queue)[2:]


def test_an_empty_queue_says_what_to_do(rig):
    rig.press("b", "l1")
    rig.until(lambda: not rig.app.queue_page.loading and rig.app.queue_page.loaded_at is not None)
    assert not rig.app.queue_page.items and "SELECT" in rig.app.queue_page.empty
    rig.press("select")
    assert rig.app.menu is None


def test_choosing_a_queued_song_jumps_to_it(queue):
    want = shown(queue)[3]
    queue.press("down", "down", "down", "a")
    queue.until(lambda: queue.deck.now().state == "playing" and queue.deck.queues["den"]["current_index"] == 5)
    assert queue.server.commands("player_queues/play_index") == [{"queue_id": "den", "index": want}]
    assert queue.app.screen == "deck"


def test_the_song_that_is_playing_just_goes_back_to_the_tape(queue):
    queue.press("a")
    assert queue.app.screen == "deck" and not queue.server.commands("player_queues/play_index")


def test_play_next_moves_it_to_the_front(queue):
    want = shown(queue)[4]
    queue.press("down", "down", "down", "down")
    pick(queue, "Play next")
    queue.until(lambda: held(queue)[3] == want and len(shown(queue)) > 1 and shown(queue)[1] == want)
    assert queue.app.menu is None and queue.app.queue_page.current().item_id == want


def test_moving_keeps_hold_of_the_song_and_the_menu(queue):
    want = shown(queue)[4]
    queue.press("down", "down", "down", "down")
    pick(queue, "Move up")
    queue.until(lambda: shown(queue)[3] == want)
    assert queue.app.menu and queue.app.queue_page.current().item_id == want
    queue.press("a")
    queue.until(lambda: shown(queue)[2] == want)
    queue.app.menu.cursor = [w for w, _, _ in queue.app.menu.rows].index("Move down")
    queue.press("a")
    queue.until(lambda: shown(queue)[3] == want)
    queue.press("b")
    assert queue.app.menu is None and queue.app.screen == "shelf"


def test_remove(queue):
    gone = shown(queue)[2]
    queue.press("down", "down")
    pick(queue, "Remove")
    queue.until(lambda: gone not in held(queue) and gone not in shown(queue))
    assert queue.deck.now().state == "playing"


def test_clearing_asks_first(queue):
    pick(queue, "Clear the queue")
    queue.run(0.1)
    assert queue.deck.confirm and not queue.server.commands("player_queues/clear")
    queue.press("b")
    queue.run(0.1)
    assert held(queue)
    pick(queue, "Clear the queue")
    queue.press("a")
    queue.until(lambda: not held(queue))


def test_a_song_the_player_already_holds_can_not_move_and_says_so(queue):
    queue.deck.queue_move("den", queue.app.queue_page.items[2], 1)
    queue.until(lambda: "already played" in queue.deck.toast)


def test_the_list_follows_the_music(queue):
    first = shown(queue)[0]
    queue.server._load("den", 4)
    queue.server._event("queue_updated", "den", dict(queue.server.queues["den"]))
    queue.until(lambda: shown(queue) and shown(queue)[0] == held(queue)[4])
    assert shown(queue)[0] != first and place(queue) == 0


def test_a_change_made_on_a_phone_shows_up(queue):
    queue.server.lists["den"] = queue.server.lists["den"][:5]
    queue.server.queues["den"]["items"] = 5
    queue.server._event("queue_items_updated", "den", None)
    queue.until(lambda: len(shown(queue)) == 3)


def test_the_server_is_not_asked_when_the_tab_is_not_showing(queue):
    queue.press("r1")
    queue.server.calls.clear()
    queue.server._event("queue_items_updated", "den", None)
    queue.run(0.3)
    assert not queue.server.commands("player_queues/items")


def test_another_speaker_shows_its_own_queue(queue):
    queue.deck.choose("kitchen")
    queue.until(lambda: not shown(queue) and not queue.app.queue_page.loading)


def test_a_long_queue_loads_more_and_keeps_its_place(rig, monkeypatch):
    monkeypatch.setattr(app_module, "LIST_SETTLE", 0.05)
    rig.play("den", "library://playlist/playlist0")
    rig.press("b", "l1")
    rig.until(lambda: len(rig.app.queue_page.items) == 50)
    for _ in range(70):
        rig.press("down")
        rig.until(lambda: not rig.app.queue_page.loading)
    here = rig.app.queue_page.current().item_id
    pick(rig, "Move up")
    rig.until(lambda: rig.server.lists["den"][69]["item_id"] == here)
    rig.until(lambda: rig.app.queue_page.cursor == 69 and rig.app.queue_page.current().item_id == here)
    assert len(rig.app.queue_page.items) == 100


def browse_album(rig):
    rig.press("b")
    rig.app.shelf.switch(3)
    rig.until(lambda: rig.app.shelf.page.items and not rig.app.shelf.page.loading)


def test_adding_from_any_list(rig):
    rig.play("den", ALBUM)
    before = held(rig)
    browse_album(rig)
    item = rig.app.shelf.page.current()
    pick(rig, "Play next")
    rig.until(lambda: len(held(rig)) > len(before))
    assert rig.server.commands("player_queues/play_media")[-1] == {"queue_id": "den", "media": item.uri, "option": "next"}
    rig.until(lambda: rig.deck.toast == "Playing after this song.")
    pick(rig, "Add to the end")
    rig.until(lambda: rig.deck.toast == "Added to the queue.")
    assert rig.server.commands("player_queues/play_media")[-1]["option"] == "add"
    assert rig.deck.now().state == "playing" and rig.app.screen == "shelf"


def test_play_now_from_the_menu_is_the_same_as_a(rig):
    browse_album(rig)
    rig.press("a")
    rig.until(lambda: rig.app.shelf.depth == 2 and rig.app.shelf.page.items and not rig.app.shelf.page.loading)
    rig.press("down", "down", "down")
    song = rig.app.shelf.page.current()
    pick(rig, "Play now")
    rig.until(lambda: rig.server.commands("player_queues/play_media"))
    assert rig.server.commands("player_queues/play_media")[0]["start_item"] == song.uri and rig.app.screen == "deck"


def test_a_failed_add_says_why(rig):
    rig.play("den", ALBUM)
    browse_album(rig)
    rig.server.faults["fail"]["player_queues/play_media"] = (1, "Spotify is busy")
    pick(rig, "Add to the end")
    rig.until(lambda: rig.deck.toast == "Spotify is busy")


def test_radio_has_nothing_to_add(rig):
    rig.press("b", "r1", "r1")
    rig.until(lambda: rig.app.shelf.page.items and not rig.app.shelf.page.loading)
    rig.press("select")
    assert [w for w, _, _ in rig.app.menu.rows] == ["Play now", "Sort: A to Z", "Refresh this list"]


def test_adding_without_a_speaker_says_so(make_rig):
    rig = make_rig(player=None).start()
    rig.until(lambda: rig.app.screen == "players")
    rig.press("b")
    browse_album(rig)
    pick(rig, "Add to the end")
    assert rig.deck.toast == "Choose a speaker first."


def test_the_menu_takes_every_button_but_volume_and_quit(queue):
    queue.press("select")
    queue.press("x", "y", "l1", "start", "right")
    assert queue.app.menu and queue.app.screen == "shelf"
    queue.press("r2")
    assert queue.app.menu
    queue.press("quit")
    assert queue.app.quit


def saved_list(rig):
    full = rig.deck.queues["den"]["items"]
    rig.deck.rescue._jobs["den"] = {"uris": ["a"], "at": 0, "seconds": 0, "added": 0, "full": full, "when": int(rig.deck._wall())}


@pytest.mark.parametrize("what", ["Remove", "Move down", "Play this now"])
def test_a_list_still_to_be_put_back_is_never_spoiled(queue, what):
    saved_list(queue)
    queue.deck.queues["den"]["state"] = "paused"
    queue.deck._store_queue = lambda q: None
    queue.press("down")
    pick(queue, what)
    queue.run(0.2)
    assert "den" in queue.deck.rescue._jobs and "not back yet" in queue.deck.toast
    assert not [c for c, _ in queue.server.calls if c.startswith("player_queues/") and c != "player_queues/items"]


def test_adding_a_song_never_spoils_a_list_being_put_back(queue):
    item = queue.app.queue_page.items[3]
    saved_list(queue)
    queue.deck.queues["den"]["state"] = "paused"
    queue.deck.enqueue(item, "add", "Added.")
    queue.deck.rescue._busy["den"] = queue.deck.rescue.mark("den")
    queue.deck.enqueue(item, "add", "Added.")
    queue.run(0.2)
    assert "den" in queue.deck.rescue._jobs and not queue.server.commands("player_queues/play_media")
    assert queue.deck.toast == "Still putting your list back."


def test_clearing_is_still_allowed_then(queue):
    saved_list(queue)
    pick(queue, "Clear the queue")
    queue.press("a")
    queue.until(lambda: not held(queue))
    assert "den" not in queue.deck.rescue._jobs


def test_the_tab_fills_by_itself_if_opened_while_the_speakers_load(queue):
    queue.deck.client.reconnect()
    queue.until(lambda: not queue.deck.loaded)
    assert queue.app.queue_page.empty == "Loading."
    queue.server.calls.clear()
    queue.until(lambda: queue.server.commands("player_queues/items"))
    queue.until(lambda: shown(queue) == held(queue)[2:])


def test_rows_from_another_list_are_refused(queue):
    queue.press("down", "select")
    queue.app.queue_page.qid = "kitchen"
    queue.app.menu = None
    queue.press("a")
    assert "queue has changed" in queue.deck.toast and not queue.server.commands("player_queues/play_index")


def test_joining_a_group_shows_the_groups_queue(queue):
    queue.deck.players["den"]["synced_to"] = "kitchen"
    queue.until(lambda: queue.app.queue_page.qid == "kitchen")


def test_a_spotify_song_in_the_queue_asks_when_another_room_has_it(queue):
    queue.deck.spotify_elsewhere = lambda: "Kitchen"
    queue.press("down", "a")
    assert queue.deck.confirm and queue.app.screen == "shelf"
    queue.press("a")
    queue.until(lambda: queue.server.commands("player_queues/play_index"))


def test_moving_while_the_list_is_on_its_way_is_kept(queue):
    queue.server.faults["delay"] = 0.3
    queue.press("down")
    queue.app.queue_page.refresh()
    queue.press("down", "down", "down")
    want = queue.app.queue_page.current().item_id
    queue.until(lambda: not queue.app.queue_page.loading)
    assert place(queue) == 4 and queue.app.queue_page.current().item_id == want


def test_a_refused_move_is_not_shown(queue):
    before = shown(queue)
    queue.press("down", "select")
    saved_list(queue)
    queue.deck.queues["den"]["state"] = "paused"
    queue.app.menu.cursor = [w for w, _, _ in queue.app.menu.rows].index("Move down")
    queue.press("a")
    assert "not back yet" in queue.deck.toast and shown(queue) == before


def test_someone_elses_list_can_be_changed_while_one_of_ours_is_saved(queue):
    uris = [f"spotify://track/{n}" for n in range(60)]
    queue.deck.rescue._jobs["den"] = {"uris": uris, "at": 0, "seconds": 0, "added": 0, "full": 60, "when": int(queue.deck._wall())}
    assert not queue.deck.rescue.waiting("den")  # it is playing
    queue.deck.queues["den"]["state"] = "paused"
    assert not queue.deck.rescue.waiting("den")  # and not our songs
    assert queue.deck.rescue.again("den") is False


def test_an_old_answer_does_not_rename_the_list(queue):
    page = queue.app.queue_page
    answers = []
    page._client = type("C", (), {"read": lambda self, c, done, **a: answers.append((done, a["queue_id"]))})()
    page.refresh()
    queue.deck.choose("kitchen")
    queue.deck.queues["kitchen"]["items"] = 1
    page.refresh()
    answers[1][0]([], None)
    answers[0][0]([], None)
    assert page.qid == "kitchen"


def test_the_cursor_stays_put_after_a_remove(queue):
    queue.press("down", "down", "down")
    pick(queue, "Remove")
    queue.run(0.5)
    queue.server._event("queue_items_updated", "den", None)
    queue.run(0.5)
    assert place(queue) == 3


def test_the_next_song_can_not_move_up(queue):
    queue.press("down")
    pick(queue, "Move up")
    queue.run(0.1)
    assert "further" in queue.deck.toast and not queue.server.commands("player_queues/move_item")


def test_a_move_shows_at_once(queue):
    want = shown(queue)[1]
    queue.press("down")
    queue.server.faults["delay"] = 0.5
    pick(queue, "Move down")
    assert shown(queue)[2] == want and place(queue) == 2


def test_clear_only_clears_the_queue_it_was_asked_for(queue):
    pick(queue, "Clear the queue")
    go = queue.deck.confirm.on_yes
    queue.deck.choose("kitchen")
    assert queue.deck.confirm is None
    go()
    queue.run(0.1)
    assert not queue.server.commands("player_queues/clear")


def test_odd_media_is_no_trouble():
    assert queue_row({"queue_item_id": "1", "name": "A", "media_item": "x"}).name == "A"


@pytest.mark.parametrize("raw", [None, {}, "x", {"name": "no id"}])
def test_odd_queue_items_are_left_out(raw):
    assert queue_row(raw) is None


def test_a_song_marked_not_available_says_so():
    raw = {"queue_item_id": "1", "available": False, "media_item": {"name": "A", "artists": [{"name": "B"}]}}
    assert queue_row(raw).sub == "B, not available"


# ducking


class Talker:
    installed, level = True, 0.0

    def __init__(self):
        self.state = IDLE

    def poll(self):
        return None

    def favour(self, _names):
        pass

    def cancel(self):
        self.state = IDLE


class Brick:
    installed, on, client_id = True, True, "brick"

    def __init__(self):
        self.ducks = []
        self.words = "Ready."
        self.ducked = None
        self.works = True

    def text(self):
        return self.words

    def duck(self, on):
        self.ducks.append(on)
        if on or self.works:
            self.ducked = on

    def unduck_now(self):
        self.duck(False)
        return self.works


@pytest.fixture
def talk(rig):
    rig.app.voice, rig.app.local = Talker(), Brick()
    rig.play("brick", ALBUM)
    rig.run(0.05)
    return rig


def test_the_bricks_own_music_is_quiet_only_while_it_listens(talk):
    talk.app.voice.state = LISTENING
    talk.run(0.1)
    assert talk.app.local.ducks == [True] and State(talk.folder).get("ducked") is True
    talk.app.voice.state = THINKING
    talk.run(0.1)
    assert talk.app.local.ducks == [True, False] and State(talk.folder).get("ducked") is False


def test_the_sound_is_asked_back_until_it_comes(talk, monkeypatch):
    monkeypatch.setattr(app_module, "UNDUCK_AGAIN", 0.1)
    talk.app.local.works = False
    talk.app.voice.state = LISTENING
    talk.run(0.1)
    talk.app.voice.state = IDLE
    talk.run(0.3)
    assert talk.app.local.ducks.count(False) >= 2 and State(talk.folder).get("ducked") is True
    talk.app.local.works = True
    talk.until(lambda: State(talk.folder).get("ducked") is False)


def test_quitting_while_muted_brings_the_sound_back(talk):
    talk.app.voice.state = LISTENING
    talk.run(0.1)
    talk.app.unmute()
    assert talk.app.local.ducks[-1] is False and State(talk.folder).get("ducked") is False


def test_other_speakers_are_never_touched(rig):
    rig.app.voice, rig.app.local = Talker(), Brick()
    rig.play("den", ALBUM)
    rig.app.voice.state = LISTENING
    rig.run(0.1)
    assert not rig.app.local.ducks and not rig.server.commands("players/cmd/volume_mute")


def test_music_already_muted_is_left_muted(talk):
    talk.deck.players["brick"]["volume_muted"] = True
    talk.app.voice.state = LISTENING
    talk.run(0.05)
    talk.app.voice.state = IDLE
    talk.run(0.05)
    assert not talk.app.local.ducks


def test_a_crash_while_listening_is_put_right_next_time(make_rig, tmp_path):
    State(tmp_path).set("ducked", True)
    rig = make_rig().start()
    rig.app.voice, rig.app.local = Talker(), Brick()
    rig.app.local.words = "Starting."
    rig.run(0.1)
    assert not rig.app.local.ducks
    rig.app.local.words = "Ready."
    rig.run(0.1)
    assert rig.app.local.ducks == [False] and State(tmp_path).get("ducked") is False


def test_the_player_is_told_in_order_off_the_screens_thread(tmp_path):
    import subprocess
    import time

    from tapedeck.config import Config
    from tapedeck.localplayer import LocalPlayer

    said = []

    def ask(command, **_):
        time.sleep(0.1)
        said.append(command[1:3])
        return subprocess.CompletedProcess(command, 0, stdout="")

    p = LocalPlayer(tmp_path, Config(tmp_path), ask=ask)
    began = time.monotonic()
    p.duck(True)
    p.duck(False)
    assert time.monotonic() - began < 0.08 and p.ducked is True
    time.sleep(0.4)
    assert p.ducked is False
    assert said == [["player-mute", "on"], ["player-mute", "off"]]
