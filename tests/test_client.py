import socket
import threading

import pytest

from fakeserver.fake_ma import FakeMA
from tapedeck import client as net
from tapedeck.errors import OFFLINE, TIMEOUT, MAError, friendly
from tapedeck.ws import WebSocket, WSError, WSTimeout, _mask


def ask(rig, command, read=True, **args):
    out = []
    (rig.client.read if read else rig.client.call)(command, lambda r, e: out.append((r, e)), **args)
    rig.until(lambda: out)
    return out[0]


def test_mask_round_trip():
    for n in (0, 1, 3, 4, 5, 1000):
        data = bytes(range(256)) * 4
        assert _mask(_mask(data[:n], b"\x01\x02\x03\x04"), b"\x01\x02\x03\x04") == data[:n]


@pytest.mark.parametrize("size", [10, 200, 70000])
def test_frames_survive_small_pieces(size):
    a, b = socket.socketpair()
    left, right = WebSocket(a, True), WebSocket(b, False)
    b.settimeout(0.01)
    with pytest.raises(WSTimeout):
        right.recv()
    text = "x" * size + "é"
    raw = bytearray()

    class Capture:
        def sendall(self, data):
            raw.extend(data)

    left._sock = Capture()
    left.send_text(text)

    def drip():
        for i in range(0, len(raw), 4096):
            a.sendall(raw[i : i + 4096])

    threading.Thread(target=drip, daemon=True).start()
    while True:
        try:
            assert right.recv() == text
            break
        except WSTimeout:
            continue
    a.close()
    b.close()


def test_refused_address_is_an_error():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    with pytest.raises(WSError):
        WebSocket.connect(f"ws://127.0.0.1:{port}/ws", timeout=3)


def test_plain_web_page_is_not_a_websocket():
    server = FakeMA().start()
    try:
        with pytest.raises(WSError):
            WebSocket.connect(f"ws://127.0.0.1:{server.port}/nope")
    finally:
        server.stop()


def test_reads_players(rig):
    result, error = ask(rig, "players/all")
    assert error is None and {p["player_id"] for p in result} >= {"den", "brick"}


def test_wrong_token_is_reported_and_not_hammered(make_rig):
    rig = make_rig(token="wrong")
    rig.client.start()
    rig.until(lambda: rig.client.state == net.AUTH_FAILED)
    rig.run(0.5)
    assert rig.client.state == net.AUTH_FAILED
    assert not rig.server.calls


def test_no_token_never_connects(make_rig):
    rig = make_rig(token="")
    rig.client.start()
    rig.run(0.2)
    assert rig.client.state == net.NO_TOKEN
    assert not rig.client._threads


def test_split_results_are_joined(rig):
    rig.server.faults["partial"] = 20
    result, error = ask(rig, "music/tracks/library_items", limit=500)
    assert error is None and len(result) == 130 and result[129]["item_id"] == "track129"


def test_rate_limited_read_is_retried(rig):
    rig.server.faults["rate_limit"] = 2
    result, error = ask(rig, "music/albums/library_items")
    assert error is None and len(result) == 8
    assert len(rig.server.commands("music/albums/library_items")) == 3


def test_rate_limit_gives_up_with_a_plain_message(rig):
    rig.server.faults["rate_limit"] = 99
    result, error = ask(rig, "music/albums/library_items")
    assert result is None and "slow down" in friendly(error)
    assert len(rig.server.commands("music/albums/library_items")) == 3


def test_play_commands_are_never_repeated(rig):
    rig.server.faults["fail"]["player_queues/play_media"] = (999, "rate limit")
    _, error = ask(rig, "player_queues/play_media", read=False, queue_id="den", media="x")
    assert error.code == 999
    rig.run(0.5)
    assert len(rig.server.commands("player_queues/play_media")) == 1


def test_slow_answer_times_out_without_blocking(rig):
    rig.server.faults["delay"] = 1.0
    _, error = ask(rig, "players/all", timeout=0.1)
    assert error.code == TIMEOUT


def test_reconnects_and_fails_waiting_calls(rig):
    rig.server.faults["delay"] = 1.5
    out, seen = [], []
    rig.client.on_state = seen.append
    rig.client.call("players/all", lambda r, e: out.append(e))
    rig.run(0.1)
    rig.server.drop_all()
    rig.until(lambda: out)
    assert out[0].code == OFFLINE
    rig.until(lambda: net.LOST in seen and rig.client.state == net.READY)


def test_bad_command_is_an_error_not_a_crash(rig):
    _, error = ask(rig, "nonsense/command")
    assert error.code == 12


@pytest.mark.parametrize("code,words", [(22, "not allowed"), (23, "token"), (25, "slow down"), (29, "one place")])
def test_server_error_numbers(code, words):
    assert words in friendly(MAError(code, "some other wording"))


@pytest.mark.parametrize(
    "details,words",
    [
        ("Spotify stream already in use by another player", "one place"),
        ("429 Too Many Requests", "slow down"),
        ("", "did not work"),
        ("Player is not available\ntraceback", "Player is not available"),
    ],
)
def test_plain_messages(details, words):
    assert words in friendly(MAError(7, details))
    assert "traceback" not in friendly(MAError(7, details))
