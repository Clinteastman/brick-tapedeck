import json
import time
import urllib.error
import urllib.parse
import urllib.request

import pytest

from fakeserver.fake_ma import TOKEN, FakeMA
from tapedeck import client as net
from tapedeck import qr
from tapedeck import setup as web
from tapedeck.config import Config, State
from tapedeck.setup import Setup, clean, is_local


@pytest.fixture
def page(rig):
    rig.app.setup = Setup(rig.app.config, port=0)
    rig.app.config["server"] = rig.server.url
    rig.app.open_setup()
    yield rig
    rig.app.setup.close()


def base(rig):
    return f"http://127.0.0.1:{rig.app.setup._server.server_address[1]}/"


def send(rig, code=None, **fields):
    data = urllib.parse.urlencode({"code": rig.app.setup.code if code is None else code, **fields}).encode()
    with urllib.request.urlopen(base(rig), data, timeout=5) as r:
        return r.read().decode()


def get(rig, path=""):
    with urllib.request.urlopen(base(rig) + path, timeout=5) as r:
        return r.read().decode()


def saved(rig, name):
    path = rig.folder / name
    return path.read_text() if path.exists() else None


def test_the_page_only_runs_while_the_screen_is_open(page):
    assert "Tape Deck settings" in get(page)
    where = base(page)
    page.press("b")
    assert page.app.screen == "deck" and not page.app.setup.open_now
    time.sleep(0.5)
    with pytest.raises(OSError):
        urllib.request.urlopen(where, timeout=2)


def test_the_code_is_new_each_time_and_not_on_the_page(page):
    first = page.app.setup.code
    assert len(first) == 6 and first.isdigit() and first not in get(page)
    page.press("b")
    codes = set()
    for _ in range(5):
        page.app.open_setup()
        codes.add(page.app.setup.code)
        page.press("b")
    assert len(codes) > 1


def test_a_good_token_is_tried_then_saved(page):
    page.server.token = "another-token"
    assert "Sent." in send(page, token=" another-\ntoken ")
    page.until(lambda: page.app.setup.status == "Saved.")
    assert saved(page, "token.txt") == "another-token\n" and page.client.state == net.READY
    assert not page.app.setup.open_now and saved(page, "config.json") is None


def test_a_bad_token_changes_nothing(page):
    (page.folder / "token.txt").write_text(TOKEN)
    send(page, token="wrong")
    page.until(lambda: "did not accept" in page.app.setup.status)
    assert saved(page, "token.txt") == TOKEN
    page.until(lambda: page.client.state == net.READY)


def test_an_address_that_can_not_be_reached_changes_nothing(page, monkeypatch):
    monkeypatch.setattr("tapedeck.app.TRIAL", 0.6)
    (page.folder / "token.txt").write_text(TOKEN)
    send(page, server="http://127.0.0.1:9", token=TOKEN)
    page.until(lambda: "Could not reach" in page.app.setup.status)
    assert saved(page, "config.json") is None and page.app.config["server"] == page.server.url
    page.until(lambda: page.client.state == net.READY)


def test_moving_to_a_new_server_learns_it(page):
    other = FakeMA(speed=20).start()
    other.token = "other-token"
    try:
        send(page, server=other.url, token="other-token")
        page.until(lambda: page.app.setup.status == "Saved.")
        assert json.loads(saved(page, "config.json"))["server"] == other.url
        assert State(page.folder).get("server_id") == "fake" and page.client.expect == "fake"
    finally:
        other.stop()


def test_the_saved_token_never_goes_to_a_new_address(page, monkeypatch):
    """Even one that claims to be the same server."""
    from tapedeck.ws import WebSocket

    (page.folder / "token.txt").write_text(TOKEN)
    sent, real = [], WebSocket.send_text
    monkeypatch.setattr(WebSocket, "send_text", lambda self, text: (sent.append(text), real(self, text))[1])
    other = FakeMA(speed=20).start()
    try:
        send(page, server=other.url)
        page.until(lambda: "needs its token" in page.app.setup.status)
        page.run(0.3)
    finally:
        other.stop()
    assert not [x for x in sent if TOKEN in x] and saved(page, "config.json") is None


def test_a_connection_already_on_its_way_does_not_count_as_success(page, monkeypatch):
    """A typed address must not be kept because the old server answered just then."""
    from tapedeck import ws

    monkeypatch.setattr("tapedeck.app.TRIAL", 1.0)
    (page.folder / "token.txt").write_text(TOKEN)
    real = ws.WebSocket.connect.__func__
    seen = []

    def slow(cls, url, *a, **k):
        got = real(cls, url, *a, **k)
        seen.append(url)
        time.sleep(0.4)
        return got

    monkeypatch.setattr(ws.WebSocket, "connect", classmethod(slow))
    page.client.reconnect()
    page.until(lambda: seen)
    send(page, server="http://127.0.0.1:9", token="typed-token")
    page.until(lambda: "Could not reach" in page.app.setup.status)
    assert saved(page, "config.json") is None and saved(page, "token.txt") == TOKEN


def test_leaving_the_screen_any_way_closes_the_page(page):
    for screen in ("players", "deck", "shelf"):
        page.app.open_setup()
        assert page.app.setup.open_now
        page.app.show(screen)
        assert not page.app.setup.open_now


def test_it_opens_again_at_once_on_the_same_port(page):
    port = page.app.setup._server.server_address[1]
    page.app.setup._port = port
    for _ in range(5):
        page.app.setup.close()
        page.app.setup.open()
        assert page.app.setup.open_now, page.app.setup.status
        assert "Tape Deck settings" in get(page)


def test_a_second_set_is_not_silently_lost(page):
    page.app.setup.busy = True
    assert "Still trying" in send(page, token="x")
    assert page.app.setup.poll() is None


def test_addresses_are_not_shown_to_someone_without_the_code(page):
    page.app.config.update(away_server="deck.example.org", away_audio="audio.example.org")
    text = get(page)
    assert "deck.example.org" not in text and page.server.url not in text


def test_a_flood_of_connections_is_limited(page):
    import socket
    import threading

    port = page.app.setup._server.server_address[1]
    before = threading.active_count()
    open_ones = [socket.create_connection(("127.0.0.1", port), 2) for _ in range(20)]
    time.sleep(0.4)
    assert threading.active_count() - before <= web.AT_ONCE * 2  # each visitor and its time limit
    for s in open_ones:
        s.close()
    page.run(0.3)
    assert "Tape Deck settings" in get(page)


def test_a_visitor_that_dribbles_is_cut_off(page, monkeypatch):
    import socket

    monkeypatch.setattr(web, "WHOLE", 0.5)
    port = page.app.setup._server.server_address[1]
    slow = [socket.create_connection(("127.0.0.1", port), 2) for _ in range(web.AT_ONCE)]
    end = time.monotonic() + 2
    while time.monotonic() < end:
        for s in slow:
            try:
                s.send(b"G")
            except OSError:
                pass
        time.sleep(0.1)
    assert "Tape Deck settings" in get(page)
    for s in slow:
        s.close()


def test_an_unreadable_token_file_is_looked_for_again(page):
    """Pressing A while the card hiccups must not leave it waiting for ever."""
    page.press("b")
    page.client.use_token("")
    assert page.client.state == net.NO_TOKEN
    (page.folder / "token.txt").write_text(TOKEN)
    page.until(lambda: page.client.state == net.READY)


def test_something_odd_at_the_address_does_not_stop_it_trying(page, monkeypatch):
    from tapedeck.ws import WebSocket

    real, odd = WebSocket.recv, ['["not", "a", "server"]', "5", "null"]
    monkeypatch.setattr(WebSocket, "recv", lambda self: odd.pop(0) if odd else real(self))
    page.client.reconnect()
    page.until(lambda: not odd and page.client.state == net.READY)


def test_a_card_that_can_not_be_written_changes_nothing(page, monkeypatch):
    (page.folder / "token.txt").write_text(TOKEN)
    other = FakeMA(speed=20).start()
    other.token = "other-token"

    def full(_changes):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(page.app.config, "save", full)
    try:
        send(page, server=other.url, token="other-token")
        page.until(lambda: "could not be saved" in page.app.setup.status)
        assert saved(page, "token.txt").strip() == TOKEN and page.app.config["server"] == page.server.url
        page.until(lambda: page.client.state == net.READY)
    finally:
        other.stop()


def test_a_broken_config_file_is_kept_aside(page):
    (page.folder / "token.txt").write_text(TOKEN)
    (page.folder / "config.json").write_text('{"volume_step": 4,,}')
    send(page, away_server="deck.example.org", away_audio="audio.example.org")
    page.until(lambda: page.app.setup.status == "Saved.")
    assert saved(page, "config.bad") == '{"volume_step": 4,,}'


def test_going_back_to_no_token_waits_for_one(tmp_path):
    from tapedeck.app import App
    from tapedeck.client import Client

    server = FakeMA(speed=20).start()
    config = Config(tmp_path)
    config["server"] = server.url
    client = Client(server.url, "", backoff=(0.05,))
    app = App(client, config, State(tmp_path))
    app.setup = Setup(config, port=0)
    app.setup._sent.put(clean({"token": "wrong"}))
    end = time.monotonic() + 6
    while "did not accept" not in app.setup.status and time.monotonic() < end:
        app.tick()
        time.sleep(0.01)
    assert client.state == net.NO_TOKEN
    (tmp_path / "token.txt").write_text(TOKEN)
    while client.state != net.READY and time.monotonic() < end:
        app.tick()
        time.sleep(0.01)
    assert client.state == net.READY
    client.stop()
    server.stop()


def test_an_address_by_name_is_never_looked_up_on_the_screens_thread(monkeypatch):
    import socket

    def no(*_a, **_k):
        raise AssertionError("looked a name up")

    monkeypatch.setattr(socket, "getaddrinfo", no)
    web.local_address("http://homeassistant.local:8095")


def test_away_settings_are_kept_apart_from_the_rest(page):
    (page.folder / "token.txt").write_text(TOKEN)
    (page.folder / "config.json").write_text('{"volume_step": 4}')
    send(page, away_server="https://deck.example.org/", away_audio="audio.example.org", away_id="i.access", away_secret="s3cret")
    page.until(lambda: page.app.setup.status == "Saved.")
    kept = json.loads(saved(page, "config.json"))
    assert kept == {"volume_step": 4, "away_server": "deck.example.org", "away_audio": "audio.example.org"}
    assert saved(page, "cloudflare.txt") == "i.access\ns3cret\n"


def test_wrong_codes_lock_it(page):
    real = page.app.setup.code
    wrong = "000000" if real != "000000" else "111111"
    for _ in range(5):
        assert "not the code" in send(page, code=wrong, token="x")
    assert "Too many" in send(page, code=real, token="x")
    page.run(0.1)
    assert saved(page, "token.txt") is None and page.app.setup.poll() is None
    assert not page.app.setup.locked  # one machine can't shut everyone out
    page.app.setup._tries = {f"192.168.1.{n}": 5 for n in range(8)}
    assert page.app.setup.locked and "Too many" in send(page, token="x")
    page.press("a")
    assert not page.app.setup.locked and page.app.setup.open_now


@pytest.mark.parametrize("code", ["", "١٢", "x" * 5000])
def test_odd_codes_are_just_wrong(page, code):
    assert "not the code" in send(page, code=code, token="x")


def test_saved_secrets_are_never_shown(page):
    (page.folder / "token.txt").write_text("very-secret-token")
    (page.folder / "cloudflare.txt").write_text("id\nvery-secret-link\n")
    assert "very-secret" not in get(page)


def test_what_is_shown_can_not_break_out_of_the_page(page):
    assert "<script>" not in page.app.setup.page("<script>alert(1)</script>", True)


def test_other_paths_and_big_bodies_are_refused(page):
    with pytest.raises(urllib.error.HTTPError):
        get(page, "token.txt")
    with pytest.raises((urllib.error.HTTPError, OSError)):
        send(page, token="x" * 20000)
    assert page.app.setup.poll() is None


def test_only_machines_on_the_local_network_are_answered(page, monkeypatch):
    for address in ("192.168.1.4", "10.1.2.3", "172.16.0.9", "127.0.0.1", "169.254.1.1", "::1", "::ffff:192.168.1.4", "fe80::1"):
        assert is_local(address)
    for address in ("8.8.8.8", "100.64.0.1", "172.32.0.1", "::ffff:8.8.8.8", "2606:4700::1", "nonsense"):
        assert not is_local(address)
    monkeypatch.setattr(web, "is_local", lambda a: False)
    with pytest.raises(OSError):
        get(page)
    with pytest.raises(OSError):
        send(page, token="x")
    assert page.app.setup.poll() is None


@pytest.mark.parametrize(
    "server, want",
    [
        ("192.168.1.10", "http://192.168.1.10:8095"),
        ("http://ma.local:9000/", "http://ma.local:9000"),
        ("https://ma.example.org", "https://ma.example.org:443"),
    ],
)
def test_addresses_are_tidied(server, want):
    assert clean({"server": server})["server"] == want


@pytest.mark.parametrize(
    "form",
    [
        {"server": "ftp://x"}, {"server": "http://u:p@x"}, {"server": "http://x:99999"}, {"server": "http://x/ws"},
        {"server": "http://x?a=1"}, {"away_server": "a.example.org"}, {"away_server": "a b", "away_audio": "c"},
        {"away_server": "--x;rm", "away_audio": "c"}, {"away_id": "x"}, {"away_id": "a b", "away_secret": "c"},
        {"away_id": "a\nb", "away_secret": "c"}, {"token": "x" * 5000},
    ],
)  # fmt: skip
def test_bad_settings_are_refused(form):
    assert isinstance(clean(form), str)


def test_start_opens_settings_when_there_is_no_token(tmp_path):
    from tapedeck.app import App
    from tapedeck.client import Client

    config = Config(tmp_path)
    app = App(Client(config["server"], ""), config, State(tmp_path))
    app.setup = Setup(config, port=0)
    app.press("start")
    assert app.screen == "setup" and app.setup.open_now
    app.press("b")
    assert app.screen == "deck" and not app.setup.open_now


def test_a_first_token_sets_everything_up(tmp_path):
    from tapedeck.app import App
    from tapedeck.client import Client

    server = FakeMA(speed=20).start()
    config = Config(tmp_path)
    client = Client(config["server"], "", backoff=(0.05,))
    app = App(client, config, State(tmp_path))
    app.setup = Setup(config, port=0)
    app.open_setup()
    app.setup._sent.put(clean({"server": server.url, "token": TOKEN}))
    end = time.monotonic() + 6
    while app.setup.status != "Saved." and time.monotonic() < end:
        app.tick()
        time.sleep(0.01)
    assert client.state == net.READY and (tmp_path / "token.txt").read_text() == TOKEN + "\n"
    assert json.loads((tmp_path / "config.json").read_text()) == {"server": server.url}
    client.stop()
    server.stop()


def test_settings_is_the_last_option(rig):
    rig.app.setup = Setup(rig.app.config, port=0)
    rig.press("start", "up", "a")
    assert rig.app.screen == "setup"
    rig.press("b")


def test_the_qr_code_has_its_fixed_parts_and_changes_with_the_text():
    m = qr.matrix("http://192.168.1.20:8765/")
    assert len(m) == qr.SIZE and all(type(v) is bool for row in m for v in row)
    for top, left in ((0, 0), (0, 22), (22, 0)):
        assert all(m[top][left : left + 7]) and not any(m[top + 1][left + 1 : left + 6])
    assert m != qr.matrix("http://192.168.1.21:8765/")
    with pytest.raises(ValueError):
        qr.matrix("x" * 54)
