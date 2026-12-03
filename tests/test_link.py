import threading
import time

import pytest

from fakeserver.fake_ma import TOKEN
from tapedeck import client as net
from tapedeck.app import App
from tapedeck.client import Client
from tapedeck.config import Config, State
from tapedeck.link import AUDIO_PORT, CONTROL_PORT, Link, same_server
from tapedeck.ws import WebSocket

BETWEEN = "tapedeck.link.BETWEEN"
OURS = {"server_id": "ours"}


class Process:
    def __init__(self):
        self.code = None

    def poll(self):
        return self.code

    def terminate(self):
        self.code = -15


@pytest.fixture
def kit(tmp_path, monkeypatch):
    monkeypatch.setattr(BETWEEN, 0.01)
    monkeypatch.setattr("tapedeck.link.OPEN_WAIT", 0.6)
    (tmp_path / "vendor").mkdir()
    (tmp_path / "vendor" / "cloudflared").write_text("x")
    (tmp_path / "cloudflare.txt").write_text("the-id\r\nthe-secret\r\n")
    config = Config(tmp_path)
    config.update(away_server="deck.example.org", away_audio="audio.example.org")
    started = []

    def run(command, env=None, **kw):
        started.append((command, env, Process()))
        return started[-1][2]

    def running(_port):
        return len(started) >= 2 and all(p.code is None for _, _, p in started[-2:])

    def make(info, up=running, server_id="ours"):
        return Link(tmp_path, config, server_id, run=run, info=info, up=up)

    make.started, make.folder, make.config = started, tmp_path, config
    return make


def settle(link):
    link.check()
    end = time.monotonic() + 5
    while link._busy and time.monotonic() < end:
        if link.poll():
            return True
        time.sleep(0.01)
    return False


def gone(base):
    """Away: home can't be reached, the link can."""
    if "127.0.0.1" in base:
        return OURS
    raise OSError("no route")


def test_at_home_nothing_is_started(kit):
    link = kit(lambda base: OURS)
    assert settle(link) is False and not link.away and not kit.started
    assert link.base == "http://homeassistant.local:8095" and link.audio == ("homeassistant.local", 8927)


def test_away_opens_both_links_with_the_secret_kept_off_the_command_line(kit):
    link = kit(gone)
    assert settle(link) is True and link.away
    assert [c[c.index("--hostname") + 1] for c, _, _ in kit.started] == ["deck.example.org", "audio.example.org"]
    assert [c[c.index("--url") + 1] for c, _, _ in kit.started] == [f"127.0.0.1:{p}" for p in (CONTROL_PORT, AUDIO_PORT)]
    for command, env, _ in kit.started:
        assert "the-secret" not in " ".join(command) and "the-id" not in " ".join(command)
        assert env["TUNNEL_SERVICE_TOKEN_ID"] == "the-id" and env["TUNNEL_SERVICE_TOKEN_SECRET"] == "the-secret"
    assert link.base == f"http://127.0.0.1:{CONTROL_PORT}" and link.audio == ("127.0.0.1", AUDIO_PORT)


def test_another_machine_at_the_home_address_is_not_home(kit):
    link = kit(lambda base: OURS if "127.0.0.1" in base else {"server_id": "someone else"})
    assert settle(link) is True and link.away


@pytest.mark.parametrize("info", [{}, [], "x", None, {"server_id": ""}])
def test_odd_answers_are_not_our_server(info):
    assert not same_server(info, "ours") and not same_server(info, "")


def test_first_time_any_music_assistant_counts(kit):
    assert same_server({"server_id": "new"}, "") and not same_server({"server_id": "new"}, "ours")


@pytest.mark.parametrize("missing", ["secret", "half", "binary", "address"])
def test_away_without_the_setup_does_nothing(kit, missing):
    link = kit(gone)
    if missing == "secret":
        (kit.folder / "cloudflare.txt").unlink()
    elif missing == "half":
        (kit.folder / "cloudflare.txt").write_text("the-id\n")
    elif missing == "binary":
        (kit.folder / "vendor" / "cloudflared").unlink()
    else:
        kit.config["away_audio"] = ""
    assert settle(link) is False and not kit.started


def test_coming_home_closes_the_link(kit):
    place = [gone]
    link = kit(lambda base: place[0](base))
    assert settle(link)
    place[0] = lambda base: OURS
    assert settle(link) and not link.away
    assert all(p.code for _, _, p in kit.started)


def test_a_dead_link_is_started_again(kit):
    link = kit(gone)
    assert settle(link)
    kit.started[0][2].code = 1
    settle(link)
    assert len(kit.started) == 4 and kit.started[1][2].code


def test_a_second_check_does_not_start_more(kit):
    hold = threading.Event()

    def slow(base):
        hold.wait(2)
        return gone(base)

    link = kit(slow)
    link.check()
    link.check()
    hold.set()
    settle(link)
    assert len(kit.started) == 2


def test_only_the_servers_own_covers_are_rerouted(kit):
    link = kit(gone)
    url = "http://homeassistant.local:8095/imageproxy?path=a%2Fb&size=512"
    assert link.picture(url) == url
    settle(link)
    assert link.picture(url) == f"http://127.0.0.1:{CONTROL_PORT}/imageproxy?path=a%2Fb&size=512"
    assert link.picture("https://example.org/x.jpg") == "https://example.org/x.jpg"


class Away:
    """A link that leads to a pretend server once it has looked."""

    def __init__(self, base):
        self.base, self.audio, self.away, self.server_id = base, ("127.0.0.1", 1), False, ""
        self.checks = 0

    def check(self):
        self.checks += 1

    def poll(self):
        if self.checks and not self.away:
            self.away = True
            return True
        return False


def test_the_app_moves_to_the_link_and_connects(make_rig, tmp_path):
    rig = make_rig()
    client = Client("http://127.0.0.1:9", TOKEN, backoff=(0.05,))
    moved = []
    local = type("Local", (), {"installed": True, "on": False, "client_id": "", "text": lambda s: "", "move": lambda s, *a: moved.append(a)})()
    app = App(client, Config(tmp_path), State(tmp_path / "x"), local, link=Away(rig.server.url))
    client.start()
    end = time.monotonic() + 6
    while client.state != net.READY and time.monotonic() < end:
        app.tick()
        time.sleep(0.01)
    assert client.state == net.READY and moved == [("127.0.0.1", 1)]
    app.tick()
    assert client.expect == app.link.server_id == "fake"
    client.stop()


class Connected:
    state, server_info, expect = net.READY, {"server_id": "ours"}, ""

    def __init__(self):
        self.bases = []

    def pump(self):
        pass

    def read(self, *a, **k):
        pass

    def set_base(self, base):
        self.bases.append(base)


def test_coming_home_goes_back_to_the_home_network_but_not_mid_song(tmp_path):
    now = [100.0]
    link = Away("http://home")
    link.away = True
    local = type("Local", (), {"installed": True, "on": True, "client_id": "c", "text": lambda s: "Ready.", "move": lambda s, *a: None, "start": lambda s: None})()
    app = App(Connected(), Config(tmp_path), State(tmp_path), local, clock=lambda: now[0], link=link)
    app.deck.players["b"] = {"player_id": "b", "available": True, "playback_state": "playing", "output_protocols": [{"output_protocol_id": "c"}]}
    for _ in range(5):
        app.tick()
        now[0] += 70
    assert link.checks == 0
    app.deck.players["b"]["playback_state"] = "paused"
    app.tick()
    app.tick()
    assert link.checks == 1
    now[0] += 70
    app.tick()
    assert link.checks == 2
    link.away = False
    now[0] += 70
    app.tick()
    assert link.checks == 2  # at home and connected, so nothing to look for


def test_the_token_is_never_sent_to_another_server(make_rig, monkeypatch):
    rig = make_rig()
    seen, sent = [], []
    real = WebSocket.send_text
    monkeypatch.setattr(WebSocket, "send_text", lambda self, text: (sent.append(text), real(self, text))[1])
    client = Client(rig.server.url, TOKEN, backoff=(0.05,))
    client.expect = "ours"
    client.on_state = seen.append
    client.start()
    end = time.monotonic() + 0.6
    while time.monotonic() < end:
        client.pump()
        time.sleep(0.01)
    assert net.READY not in seen and sent and not [x for x in sent if TOKEN in x]
    client.stop()


def test_the_server_is_remembered(rig):
    rig.until(lambda: State(rig.folder).get("server_id") == "fake")


def test_one_missed_answer_at_home_changes_nothing(kit):
    answers = [OSError("restarting"), OURS]

    def info(base):
        got = answers.pop(0)
        if isinstance(got, Exception):
            raise got
        return got

    link = kit(info)
    assert settle(link) is False and not link.away and not kit.started


def test_a_server_that_is_down_is_not_mistaken_for_being_away(kit):
    def down(_base):
        raise OSError("server restarting")

    link = kit(down)
    assert settle(link) is False and not link.away
    assert all(p.code for _, _, p in kit.started)  # and the link is not left running


def test_a_link_to_someone_else_is_not_used(kit):
    link = kit(lambda base: {"server_id": "someone else"})
    assert settle(link) is False and not link.away


def test_a_pair_left_by_a_hard_stop_is_used_not_doubled(kit):
    link = kit(gone, up=lambda port: True)
    assert settle(link) and link.away and not kit.started


def test_a_strange_answer_does_not_stop_it_looking(kit):
    import http.client

    def odd(base):
        raise http.client.IncompleteRead(b"")

    link = kit(odd)
    settle(link)
    assert not link._busy and not link.away


def test_quitting_while_it_is_opening_leaves_nothing_running(kit):
    link = kit(gone, up=lambda port: False)
    link.check()
    end = time.monotonic() + 2
    while not kit.started and time.monotonic() < end:
        time.sleep(0.005)
    link.stop()
    assert kit.started and all(p.code for _, _, p in kit.started)


def test_the_log_does_not_grow_for_ever(kit):
    (kit.folder / "link.log").write_bytes(b"x" * 300_000)
    settle(kit(gone))
    assert (kit.folder / "link.log").stat().st_size < 1000


def test_another_server_is_named_on_screen(make_rig):
    rig = make_rig()
    rig.client.expect = "ours"
    rig.client.start()
    rig.until(lambda: rig.client.refused and rig.client.state == net.LOST)
