"""Who may change the set. A player once got restarted and its queue filled by another program: that must stay impossible."""
import http.client
import json
import threading

import pytest

from licdj.live.server import WEB, Player, Server, make_handler
from licdj.live.session import Session

ME, OTHER = "window-one", "window-two"


@pytest.fixture
def server(music):
    player = Player(Session(1))
    srv = Server(("127.0.0.1", 0), make_handler(player))
    threading.Thread(target=srv.serve_forever, daemon=True).start()

    def ask(path, body=None, client=None, **headers):
        c = http.client.HTTPConnection("127.0.0.1", srv.server_address[1], timeout=20)
        h = {"X-LICDJ": client} if client else {}
        c.request("GET" if body is None else "POST", path, None if body is None else json.dumps(body), {**h, **{k.replace("_", "-"): v for k, v in headers.items()}})
        r = c.getresponse()
        return r.status, r.read()

    ask.player = player
    yield ask
    srv.shutdown()


def test_commands_need_a_window(server):
    for path, body in (("/api/start", {}), ("/api/queue", {"action": "add", "slug": "second"}), ("/api/claim", {}), ("/api/add", {"songs": ["x"]})):
        assert server(path, body)[0] == 403
    assert not server.player.session.started and not server.player.session.queue


def test_other_websites_are_refused(server):
    assert server("/api/claim", {}, ME, Origin="https://example.com")[0] == 403
    assert server("/api/state", Host="evil.example:8766")[0] == 403


def test_only_the_window_in_control_changes_anything(server):
    assert server("/api/start", {}, ME)[0] == 409           # not even the first one, before it asked for control
    assert server("/api/claim", {}, ME)[0] == 200
    assert server("/api/start", {"slug": "first"}, ME)[0] == 200
    assert server("/api/claim", {}, OTHER)[0] == 409
    session = server.player.session.id
    assert server("/api/queue", {"action": "add", "slug": "second"}, OTHER)[0] == 409
    assert server("/api/start", {"restart": True}, OTHER)[0] == 409
    assert server.player.session.id == session and not server.player.session.queue
    assert server("/api/claim", {"takeOver": True}, OTHER)[0] == 200
    assert server("/api/queue", {"action": "add", "slug": "second"}, ME)[0] == 409
    assert server("/api/queue", {"action": "add", "slug": "second"}, OTHER)[0] == 200


def test_a_running_set_is_not_restarted_by_accident(server):
    server("/api/claim", {}, ME)
    server("/api/start", {}, ME)
    session = server.player.session.id
    assert server("/api/start", {}, ME)[0] == 409 and server.player.session.id == session
    assert server("/api/start", {"restart": True}, ME)[0] == 200 and server.player.session.id != session


def test_looking_changes_nothing(server):
    for _ in range(3):
        assert server("/api/state?client=someone-else&uid=1&t=5&playing=1")[0] == 200
    s = server.player.session
    assert not s.started and not s.queue and s.rep is None


def test_pages_and_bad_input(server):
    for path in ("/", "/app.js", "/api.js", "/player.js", "/views.js", "/style.css"):
        assert server(path)[0] == 200
    assert "innerHTML" not in "".join(p.read_text(encoding="utf-8") for p in WEB.glob("*.js"))      # titles come from the internet
    assert server("/audio/../../song.json")[0] == 404
    server("/api/claim", {}, ME)
    assert server("/api/queue", {"action": "remove"}, ME)[0] == 400
    assert server("/api/queue", {"action": "nonsense"}, ME)[0] == 400
