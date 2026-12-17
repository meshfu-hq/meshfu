import json, time
import pytest
from fastapi.testclient import TestClient
from meshfu.api.app import create_app
from meshfu.config import Config
from meshfu.core.auth import Auth


@pytest.fixture
def client(tmp_path):
    app = create_app(Config(data_dir=str(tmp_path), demo=True, token="tok"))
    with TestClient(app) as c:
        c.app = app
        yield c


def wait(cond, seconds=10):
    end = time.time() + seconds
    while time.time() < end:
        v = cond()
        if v:
            return v
        time.sleep(0.05)
    raise AssertionError("timed out")


def test_setup_once_then_sign_in(client):
    assert client.get("/api/config").json()["setup"] is True
    assert client.get("/api/radios").status_code == 401
    assert client.post("/api/setup", json={"name": "ann", "password": "short"}).status_code == 400
    assert client.post("/api/setup", json={"name": "ann", "password": "correct horse"}).status_code == 200
    assert client.post("/api/setup", json={"name": "eve", "password": "correct horse"}).status_code == 403
    assert client.post("/api/login", json={"name": "ann", "password": "nope"}).status_code == 401
    assert client.post("/api/login", json={"name": "ann", "password": "correct horse"}).json()["role"] == "admin"
    assert client.get("/api/me").json()["name"] == "ann"
    assert client.get("/api/radios", headers={"Origin": "http://evil.example"}).status_code == 403


def test_levels_and_break_glass(client):
    H = {"Authorization": "Bearer tok"}
    client.post("/api/accounts", json={"name": "vic", "role": "viewer", "password": "viewer pass"}, headers=H)
    assert client.post("/api/login", json={"name": "vic", "password": "viewer pass"}).status_code == 200
    assert client.get("/api/radios").status_code == 200
    assert client.post("/api/radios", json={"protocol": "demo", "conn": "x"}).status_code == 403
    assert client.get("/api/accounts").status_code == 403
    code = Auth(client.app.state.store).glass_issue("operator", 10)
    client.cookies.clear()
    who = client.post("/api/login", json={"code": code}).json()
    assert who["kind"] == "breakglass" and who["role"] == "operator"
    assert client.post("/api/login", json={"code": code}).status_code == 401
    assert client.get("/api/me", headers=H).json()["glass_unreviewed"] == 1
    client.post("/api/audit/glass-reviewed", headers=H)
    assert client.get("/api/me", headers=H).json()["glass_unreviewed"] == 0


def test_a_demo_radio_end_to_end(client):
    H = {"Authorization": "Bearer tok"}
    assert client.post("/api/radios", json={"protocol": "nope", "conn": "x"}, headers=H).status_code == 400
    r = client.post("/api/radios", json={"protocol": "demo", "conn": "x", "options": {"period": 0.05}}, headers=H).json()
    assert r["id"] == "dm1"
    wait(lambda: client.get("/api/radios", headers=H).json()[0]["status"]["state"] == "connected")
    nodes = wait(lambda: (lambda n: n if len(n) == 5 else None)(client.get("/api/radios/dm1/nodes", headers=H).json()))
    assert {"radio_id", "node_id", "long_name", "last_heard", "lat", "lon", "precision", "nickname", "pin_lat"} <= set(nodes[0])
    n = client.patch("/api/radios/dm1/nodes/!demo0001", json={"nickname": "Al", "pin": {"lat": 1.5, "lon": 2.5}}, headers=H).json()
    assert (n["nickname"], n["pin_lat"]) == ("Al", 1.5)

    with client.websocket_connect("/ws", headers=H) as ws:
        assert json.loads(ws.receive_text())["kind"] == "status"
        m = client.post("/api/radios/dm1/messages", json={"text": "hello", "peer": "!demo0001"}, headers=H).json()
        assert (m["direction"], m["ack"], m["peer"], m["seen"]) == ("tx", "pending", "!demo0001", 1)
        kinds = set()
        while "message" not in kinds:
            kinds.add(json.loads(ws.receive_text())["kind"])
    wait(lambda: client.get("/api/radios/dm1/messages?peer=!demo0001", headers=H).json()[-1]["ack"] == "delivered")
    assert client.post("/api/radios/dm1/messages", json={"text": "x" * 500}, headers=H).status_code == 409
    assert wait(lambda: client.get("/api/threads", headers=H).json())
    assert client.get("/api/radios/dm1/packets?limit=5", headers=H).json()[0]["radio_id"] == "dm1"
    assert client.get("/api/nodes", headers=H).json()["me"]["dm1"]["id"] == "!demo0000"

    assert client.post("/api/radios/dm1/disconnect", headers=H).status_code == 200
    assert client.get("/api/radios", headers=H).json()[0]["status"]["state"] == "disconnected"
    assert client.post("/api/radios/dm1/messages", json={"text": "hi"}, headers=H).status_code == 409
    assert client.delete("/api/radios/dm1", headers=H).status_code == 200
    assert client.get("/api/radios/dm1/nodes", headers=H).status_code == 404


def test_a_radios_options_are_kept_sealed_and_never_shown(tmp_path):
    cfg = Config(data_dir=str(tmp_path), demo=True, token="tok")
    H = {"Authorization": "Bearer tok"}
    with TestClient(create_app(cfg)) as c:
        r = c.post("/api/radios", json={"protocol": "demo", "conn": "x", "options": {"period": 0.05, "password": "s3cret"}}, headers=H).json()
        assert "options" not in r
    with TestClient(create_app(cfg)) as c:                 # after a restart the driver still gets its options
        assert "options" not in c.get("/api/radios", headers=H).json()[0]
        raw = c.app.state.store._one("SELECT options FROM radios")["options"]
        assert raw.startswith("enc:") and "s3cret" not in raw
        assert c.app.state.host.get("dm1").options == {"period": 0.05, "password": "s3cret"}


def test_how_a_radio_is_reached_is_said(client):
    H = {"Authorization": "Bearer tok"}
    client.post("/api/kinds/reticulum", json={"accept": True}, headers=H)
    client.post("/api/radios", json={"protocol": "demo", "conn": "x"}, headers=H)
    r = client.post("/api/radios", json={"protocol": "meshtastic", "conn": "tcp:127.0.0.1:1"}, headers=H).json()
    rows = {x["protocol"]: x for x in client.get("/api/radios", headers=H).json()}
    assert rows["meshtastic"]["link"]["how"] == "network" and "still say connected" in rows["meshtastic"]["link"]["note"]
    assert rows["demo"]["link"]["how"] == "simulated radio" and "last_heard" in rows["demo"]
    client.delete("/api/radios/%s" % r["id"], headers=H)


def test_a_body_too_large_is_refused_before_it_is_read(client):
    H = {"Authorization": "Bearer tok"}
    big = b'{"name": "' + b"x" * (9 * 1024 * 1024) + b'"}'
    r = client.post("/api/accounts", content=big, headers={"Content-Type": "application/json"})      # no sign-in, by its length
    assert r.status_code == 413 and "8 MB at most" in r.json()["detail"]
    r = client.post("/api/accounts", content=iter([big[i:i + 65536] for i in range(0, len(big), 65536)]), headers={"Content-Type": "application/json"})
    assert r.status_code == 413                                           # streamed, with no length given
    assert client.post("/api/accounts", json={"name": "x"}).status_code == 401
    r = client.post("/api/history/import/preview", content=b"[" + b" " * (9 * 1024 * 1024) + b"]", headers=H)
    assert r.status_code != 413                                           # an upload route has its own, larger cap
    assert client.post("/api/history/import/preview", content=b" " * (81 * 1024 * 1024), headers=H).status_code == 413


def test_a_plugin_route_takes_more_only_from_a_signed_in_account():
    import asyncio
    from meshfu.api.body_limit import BodyLimit

    async def app(scope, receive, send):
        n = 0
        while True:
            m = await receive()
            n += len(m.get("body") or b"")
            if not m.get("more_body"):
                break
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": str(n).encode()})

    def run(mw, size):
        out, parts = [], [{"type": "http.request", "body": b"x" * 1000, "more_body": True} for _ in range(size // 1000)] + [{"type": "http.request", "body": b""}]

        async def receive():
            return parts.pop(0)

        async def send(m):
            out.append(m)
        asyncio.run(mw({"type": "http", "method": "PUT", "path": "/api/p/x/file", "headers": []}, receive, send))
        return out[0]["status"]
    assert run(BodyLimit(app, general=5000, more=lambda scope: None), 9000) == 413
    assert run(BodyLimit(app, general=5000, more=lambda scope: 20000), 9000) == 200
    assert run(BodyLimit(app, general=5000, more=lambda scope: 20000), 30000) == 413


def test_a_refused_radio_is_not_left_behind_and_connect_works_without_a_process(client):
    H = {"Authorization": "Bearer tok"}
    if client.post("/api/kinds/meshtastic-mqtt", json={"accept": True}, headers=H).status_code != 200:
        pytest.skip("the MQTT plugin is not here")
    r = client.post("/api/radios", json={"protocol": "meshtastic-mqtt", "conn": "mqtt:127.0.0.1:9", "options": {"channels": [{"lib_id": 999}]}}, headers=H)
    assert r.status_code == 404
    r = client.post("/api/radios", json={"protocol": "meshtastic-mqtt", "conn": "mqtt:127.0.0.1:9", "options": {"channels": ["LongFast"]}}, headers=H)
    assert r.status_code == 400
    assert client.get("/api/radios", headers=H).json() == []
    rid = client.post("/api/radios", json={"protocol": "demo", "conn": "x", "options": {"period": 0.05}}, headers=H).json()["id"]
    client.app.state.host.radios.pop(rid)                                 # a radio whose driver process is missing
    assert client.post("/api/radios/%s/disconnect" % rid, headers=H).status_code == 200
    assert client.post("/api/radios/%s/connect" % rid, headers=H).status_code == 200
    assert client.app.state.host.get(rid) is not None


def test_a_received_file_with_any_name_can_be_downloaded(client):
    import base64
    from urllib.parse import unquote
    H = {"Authorization": "Bearer tok"}
    rid = client.post("/api/radios", json={"protocol": "demo", "conn": "x", "options": {"period": 0.05}}, headers=H).json()["id"]
    p = client.app.state.host.get(rid)
    p.about = dict(p.about, extras=list(p.about.get("extras") or []) + ["files"])

    async def call(method, **kw):
        return {"name": 'café-文 "x"\r\n.txt', "data_b64": base64.b64encode(b"hello").decode()}
    p.call = call
    r = client.get("/api/radios/%s/files/1" % rid, headers=H)
    assert r.status_code == 200 and r.content == b"hello"
    cd = r.headers["content-disposition"]
    assert cd.startswith('attachment; filename="caf_-_ _x_.txt"') and unquote(cd.split("UTF-8''")[1]) == 'café-文 "x".txt'


def test_two_backups_in_one_second_and_a_missing_one(client, monkeypatch):
    H = {"Authorization": "Bearer tok"}
    rid = client.post("/api/radios", json={"protocol": "demo", "conn": "x", "options": {"period": 0.05}}, headers=H).json()["id"]
    wait(lambda: client.get("/api/radios", headers=H).json()[0]["status"]["state"] == "connected")
    monkeypatch.setattr(time, "strftime", lambda fmt, *a: "20261212-101010")         # both in the same second
    names = [client.post("/api/radios/%s/backups" % rid, json={}, headers=H) for _ in range(2)]
    assert [r.status_code for r in names] == [200, 200] and names[0].json()["file"] != names[1].json()["file"]
    monkeypatch.undo()
    assert client.get("/api/backups/nothing-here.json", headers=H).status_code == 404
    assert not any(a["what"] == "backup downloaded" for a in client.get("/api/audit", headers=H).json())


def test_a_token_with_other_characters_is_no_sign_in(client):
    assert client.get("/api/radios", headers={"Authorization": "Bearer café".encode("latin-1")}).status_code == 401
    assert client.post("/api/people", json={"name": "x"}, headers={"Authorization": "Bearer éé".encode("latin-1")}).status_code == 401


def test_sign_in_values_of_the_wrong_type_are_refused_in_words(client):
    H = {"Authorization": "Bearer tok"}
    assert client.post("/api/setup", json={"name": "ann", "password": 12345678}).status_code == 400
    assert client.post("/api/setup", json={"name": 7, "password": "correct horse"}).status_code == 400
    assert client.post("/api/login", json={"code": 123}).status_code == 401
    assert client.post("/api/login", json={"name": ["x"], "password": 5}).status_code == 401
    assert client.post("/api/accounts", json={"name": "vic", "role": "viewer", "password": 12345678}, headers=H).status_code == 400
    assert client.post("/api/accounts", json={"name": "vic", "role": ["viewer"], "password": "viewer pass"}, headers=H).status_code == 400
    vic = next(a for a in client.post("/api/accounts", json={"name": "vic", "role": "viewer", "password": "viewer pass"}, headers=H).json() if a["name"] == "vic")
    assert client.patch("/api/accounts/%d" % vic["id"], json={"password": 5}, headers=H).status_code == 400


# ---- second pass of the review fixes (api/app.py, api/simple_access.py, core/radios.py)
def demo_radio(c):
    rid = c.post("/api/radios", json={"protocol": "demo", "conn": "x", "options": {"period": 3600}}, headers={"Authorization": "Bearer tok"}).json()["id"]
    wait(lambda: c.app.state.host.get(rid).status["state"] == "connected")
    return rid


def test_the_live_socket_closes_when_its_session_ends(client, monkeypatch):
    from starlette.websockets import WebSocketDisconnect
    import meshfu.api.app as A
    monkeypatch.setattr(A, "SESSION_CHECK_S", 0.2)
    H = {"Authorization": "Bearer tok"}
    auth = client.app.state.auth
    for role in ("viewer", "adult"):
        client.post("/api/accounts", json={"name": "u" + role, "role": role, "password": "a long password"}, headers=H)
        tok = auth.login("u" + role, "a long password")
        with client.websocket_connect("/ws", headers={"Authorization": "Bearer " + tok}) as ws:
            auth.logout(tok)                           # signed out elsewhere: no more events on this socket
            with pytest.raises(WebSocketDisconnect) as e:
                for _ in range(100):
                    ws.receive_text()
            assert e.value.code == 1008, role


def test_an_import_that_fails_part_way_still_restarts(tmp_path, monkeypatch):
    from meshfu.services.instance import Instance
    app = create_app(Config(data_dir=str(tmp_path), demo=True, token="tok"))
    restarted = []
    with TestClient(app) as c:
        app.state.restart = lambda: restarted.append(True)
        H = {"Authorization": "Bearer tok"}
        monkeypatch.setattr(Instance, "read", lambda self, text, phrase=None: {})

        def broken(self, text, phrase=None):
            raise RuntimeError("disk full")
        monkeypatch.setattr(Instance, "apply", broken)
        r = c.post("/api/instance/import", json={"yaml": "x", "confirm": "IMPORT"}, headers=H)
        assert r.status_code == 500 and "before-import-" in r.json()["detail"]
        wait(lambda: restarted)                        # the radios were stopped: the server starts again with what is there


def test_the_backup_download_leaves_no_file(client):
    import os, glob
    H = {"Authorization": "Bearer tok"}
    r = client.get("/api/backup", headers=H)
    assert r.status_code == 200 and r.content[:2] == b"\x1f\x8b"
    d = client.app.state.store_dir
    assert not glob.glob(os.path.join(d, "install-backup*"))


def test_deleting_messages_needs_a_conversation(client):
    H = {"Authorization": "Bearer tok"}
    rid = demo_radio(client)
    s = client.app.state.store
    s.record_packet(rid, {"dir": "rx", "src": "!0000aa01", "dst": "^all", "channel": 0, "kind": "text", "packet_id": 77,
                          "facts": [{"fact": "message", "direction": "rx", "channel": 0, "peer": None, "from_id": "!0000aa01", "text": "keep me"}]})
    assert client.delete("/api/radios/%s/messages" % rid, headers=H).status_code == 400
    assert client.delete("/api/radios/nope/messages?channel=0", headers=H).status_code == 404
    assert [m["text"] for m in client.get("/api/radios/%s/messages?channel=0" % rid, headers=H).json()] == ["keep me"]


def test_tracks_hours_are_bounded(client, monkeypatch):
    H = {"Authorization": "Bearer tok"}
    rid = demo_radio(client)
    asked = []
    monkeypatch.setattr(client.app.state.store, "tracks", lambda r, hours, node=None: asked.append(hours) or [])
    client.get("/api/radios/%s/tracks?hours=1000000" % rid, headers=H)
    client.get("/api/radios/%s/tracks?hours=0" % rid, headers=H)
    assert asked == [720, 1]


def test_a_disabled_part_is_named_as_people_know_it(client):
    H = {"Authorization": "Bearer tok"}
    assert client.put("/api/plugins/takserver", json={"enabled": False}, headers=H).status_code == 200
    r = client.get("/api/takserver", headers=H)
    assert r.status_code == 404 and r.json()["detail"] == 'The plugin "TAK Server" is disabled.'


def test_network_check_probes_nothing_outside_while_dark(client, monkeypatch):
    from meshfu.services import netcheck
    H = {"Authorization": "Bearer tok"}
    seen = []
    monkeypatch.setattr(netcheck, "network_check", lambda radios, services, timeout=3.0, dark=False: seen.append(dark) or {})
    client.get("/api/network-check", headers=H)
    client.post("/api/dark", json={"on": True}, headers=H)
    client.get("/api/network-check", headers=H)
    assert seen == [False, True]


def test_a_tak_package_uses_the_address_the_person_came_in_at(client, monkeypatch):
    from meshfu.services.tak import Tak
    H = {"Authorization": "Bearer tok"}
    seen = []
    monkeypatch.setattr(Tak, "package", lambda self, name, host=None: seen.append(host) or b"PK")
    assert client.get("/api/tak/package?name=phone", headers=H).status_code == 404 and seen == []     # TAK devices is disabled on a fresh install
    client.put("/api/plugins/takdevices", json={"enabled": True}, headers=H)
    assert client.get("/api/tak/package?name=phone", headers=H).status_code == 200
    assert seen == ["testserver"]


def test_tak_server_certificate_password_comes_in_a_header(client, monkeypatch):
    from meshfu.services.takserver import TakServer
    H = {"Authorization": "Bearer tok"}
    client.put("/api/plugins/takserver", json={"enabled": True}, headers=H)
    seen = []
    monkeypatch.setattr(TakServer, "import_files", lambda self, **kw: seen.append(kw) or {"ok": True})
    r = client.post("/api/takserver/files?kind=client&password=inthelog", content=b"p12", headers=dict(H, **{"X-Password": "p%C3%A4ss%20word"}))
    assert r.status_code == 200 and seen[-1]["client_password"] == "päss word"


def test_large_answers_handed_over_as_files(client):
    import os, base64
    H = {"Authorization": "Bearer tok"}
    rid = demo_radio(client)
    p = client.app.state.host.get(rid)
    folder = os.path.join(client.app.state.store_dir, "reticulum", rid, "handover")
    os.makedirs(folder)
    inside, outside = os.path.join(folder, "abc"), os.path.join(client.app.state.store_dir, "secret")
    for f in (inside, outside):
        open(f, "wb").write(b"RIFF" + b"x" * 1000)
    answers = {"channels": []}

    async def call(method, timeout=30, **args):
        return answers[method]
    p.call, p.about = call, dict(p.about, extras=["files", "file_audio", "voicemail_list"])
    answers["file"] = {"name": "big.bin", "path": inside, "size": 1004}
    r = client.get("/api/radios/%s/files/f1" % rid, headers=H)
    assert r.status_code == 200 and r.content.startswith(b"RIFF") and "big.bin" in r.headers["content-disposition"]
    assert not os.path.exists(inside)                   # taken away once sent
    answers["file"] = {"name": "x", "path": outside, "size": 1004}
    assert client.get("/api/radios/%s/files/f1" % rid, headers=H).status_code == 502
    assert os.path.exists(outside)                      # a path outside the radio's handover folder is neither sent nor removed
    answers["file"] = {"name": "small", "data_b64": base64.b64encode(b"hi").decode()}
    assert client.get("/api/radios/%s/files/f1" % rid, headers=H).content == b"hi"
    open(inside, "wb").write(b"OggS" + b"y" * 10)
    answers["file_audio"] = {"type": "audio/ogg", "name": "n", "path": inside, "size": 14}
    r = client.get("/api/radios/%s/voice-note?file=f1" % rid, headers=H)
    assert r.status_code == 200 and r.headers["content-type"] == "audio/ogg" and r.content.startswith(b"OggS") and not os.path.exists(inside)
    open(inside, "wb").write(b"RIFFvm")
    answers["voicemail_audio"] = {"path": inside, "size": 6}
    r = client.get("/api/radios/%s/voicemail/1700000000-abcdef12" % rid, headers=H)
    assert r.status_code == 200 and r.content == b"RIFFvm" and not os.path.exists(inside)
    answers["voicemail_audio"] = base64.b64encode(b"RIFFsmall").decode()
    assert client.get("/api/radios/%s/voicemail/1700000000-abcdef12" % rid, headers=H).content == b"RIFFsmall"


def test_node_settings_through_a_radio_call_are_for_administrators(client):
    H = {"Authorization": "Bearer tok"}
    rid = demo_radio(client)
    p = client.app.state.host.get(rid)
    called = []

    async def call(method, timeout=30, **args):
        if method == "channels":                         # the host's own reading after connecting
            return []
        called.append(method)
        return {"setting": None}
    p.call, p.about = call, dict(p.about, extras=["contact_location", "set_propagation", "silence"])
    client.post("/api/accounts", json={"name": "opal", "role": "operator", "password": "a long password"}, headers=H)
    op = {"Authorization": "Bearer " + client.app.state.auth.login("opal", "a long password")}
    for body in ({"method": "silence"}, {"method": "set_propagation", "args": {"node": "x"}}, {"method": "contact_location", "args": {"node_id": "a" * 32, "bits": 0}}):
        assert client.post("/api/radios/%s/call" % rid, json=body, headers=op).status_code == 403, body
    assert client.post("/api/radios/%s/call" % rid, json={"method": "contact_location", "args": {"node_id": "a" * 32}}, headers=op).status_code == 200
    assert client.post("/api/radios/%s/call" % rid, json={"method": "silence"}, headers=H).status_code == 200
    assert called == ["contact_location", "silence"]


def test_a_message_event_says_which_account_wrote_it(client):
    import asyncio
    H = {"Authorization": "Bearer tok"}
    rid = demo_radio(client)
    seen, page = [], asyncio.Queue()
    page.dropped = False
    hub = client.app.state.hub
    hub.listeners.append(lambda r, kind, data: seen.append(data) if kind == "message" and data.get("direction") == "tx" else None)
    hub.clients.add(page)
    assert client.post("/api/radios/%s/messages" % rid, json={"text": "from the page", "channel": 0}, headers=H).status_code == 200
    m = wait(lambda: next((d for d in seen if d["text"] == "from the page"), None))
    assert m["account"] == "api"
    msgs = []
    while not page.empty():
        msgs.append(json.loads(page.get_nowait()))
    assert any(x["kind"] == "message" for x in msgs) and not any("account" in (x["data"] or {}) for x in msgs if x["kind"] == "message")
    # an automatic message (a plugin's, through the same provider ctx.send uses) carries none
    send = client.app.state.phost.providers["send"]
    client.portal.call(lambda: send(rid, "automatic one", channel=0, automatic=True))
    a = wait(lambda: next((d for d in seen if d["text"] == "automatic one"), None))
    assert "account" not in a


def test_the_call_sound_socket_closes_when_its_session_ends(client, monkeypatch):
    """The call audio relay (voice/audio) checks its session while it runs, also while the page sends nothing."""
    import asyncio, socket, threading
    from starlette.websockets import WebSocketDisconnect
    from websockets.asyncio.server import serve
    import meshfu.api.app as A
    monkeypatch.setattr(A, "SESSION_CHECK_S", 0.2)
    s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
    ready, stop = threading.Event(), None

    def upstream():                                      # a stand-in for Loom's Voice plugin: says nothing, takes anything
        nonlocal stop
        async def handler(ws):
            async for _ in ws:
                pass

        async def main():
            nonlocal stop
            stop = asyncio.get_running_loop().create_future()
            async with serve(handler, "127.0.0.1", port):
                ready.set()
                await stop
        loop = asyncio.new_event_loop()
        threading.current_thread().loop = loop
        loop.run_until_complete(main())
    t = threading.Thread(target=upstream, daemon=True)
    t.start()
    ready.wait(10)
    H = {"Authorization": "Bearer tok"}
    st, auth = client.app.state.store, client.app.state.auth
    rid = st.add_radio("reticulum", "loom:x")["id"]
    p = client.app.state.host.add(rid, "reticulum", "loom:x")

    async def call(method, timeout=30, **args):
        return {"url": "http://127.0.0.1:%d" % port, "token": "t"}
    p.call, p.about = call, {"extras": ["loom_endpoint"]}
    client.post("/api/accounts", json={"name": "opal", "role": "operator", "password": "a long password"}, headers=H)
    tok = auth.login("opal", "a long password")
    try:
        with client.websocket_connect("/api/radios/%s/voice/audio" % rid, headers={"Authorization": "Bearer " + tok}) as ws:
            ws.send_bytes(b"\0\0" * 10)
            auth.logout(tok)
            with pytest.raises(WebSocketDisconnect) as e:
                ws.receive_bytes()
            assert e.value.code == 1008
    finally:
        t.loop.call_soon_threadsafe(stop.set_result, None)


def test_a_radios_driver_log_is_for_administrators(client):
    """What a radio's driver wrote to its error output (a traceback of a crash) is kept and read back here."""
    H = {"Authorization": "Bearer tok"}
    rid = demo_radio(client)
    p = client.app.state.host.get(rid)
    p._stderr_line(b"Traceback (most recent call last):")
    p._stderr_line(b"ValueError: no")
    rows = client.get("/api/radios/%s/driver-log" % rid, headers=H).json()
    assert [x["line"] for x in rows][-2:] == ["Traceback (most recent call last):", "ValueError: no"] and all(x["t"] for x in rows)
    client.post("/api/accounts", json={"name": "opal", "role": "operator", "password": "a long password"}, headers=H)
    op = {"Authorization": "Bearer " + client.app.state.auth.login("opal", "a long password")}
    assert client.get("/api/radios/%s/driver-log" % rid, headers=op).status_code == 403
    assert client.get("/api/radios/nope/driver-log", headers=H).status_code == 404


def test_a_radios_regional_defaults(tmp_path):
    from fastapi.testclient import TestClient
    from meshfu.api.app import create_app
    from meshfu.config import Config
    import time
    H = {"Authorization": "Bearer tok"}
    with TestClient(create_app(Config(data_dir=str(tmp_path), demo=True, token="tok"))) as c:
        c.post("/api/kinds/demo", json={"accept": True}, headers=H)
        rid = c.post("/api/radios", json={"protocol": "demo", "conn": "demo:regions", "label": "R"}, headers=H).json()["id"]
        for _ in range(50):
            if next(r for r in c.get("/api/radios", headers=H).json() if r["id"] == rid)["status"]["state"] == "connected":
                break
            time.sleep(0.1)
        regions = c.get("/api/radios/%s/regions" % rid, headers=H).json()
        assert regions[0]["name"] == "Demo region" and regions[0]["values"] == {"name": "Demo default"}
        keys = {s["key"] for s in c.get("/api/radios/%s/settings" % rid, headers=H).json()}
        assert set(regions[0]["values"]) <= keys                    # every default fills a field the form has
        assert c.get("/api/radios/nope/regions", headers=H).status_code == 404


def test_live_events_come_one_per_frame_or_in_batches_when_asked(client):
    import json as J, time
    H = {"Authorization": "Bearer tok"}
    hub = client.app.state.hub
    with client.websocket_connect("/ws?batch=1", headers=H) as ws_b, client.websocket_connect("/ws", headers=H) as ws_1:
        time.sleep(0.2)
        for i in range(30):                                        # from this thread: handed to the server's loop
            hub.publish(None, "test", {"n": i})
        lines = []
        while len([l for l in lines if '"test"' in l]) < 30:
            lines += ws_b.receive_text().split("\n")
        assert [J.loads(l)["data"]["n"] for l in lines if '"test"' in l] == list(range(30))     # all, in order
        seen = []
        while len(seen) < 30:
            f = ws_1.receive_text()
            assert "\n" not in f
            e = J.loads(f)
            if e["kind"] == "test":
                seen.append(e["data"]["n"])
        assert seen == list(range(30))


def test_a_radio_added_while_dark_waits_for_going_live(client):
    import time
    H = {"Authorization": "Bearer tok"}
    assert client.post("/api/dark", json={"on": True}, headers=H).status_code == 200
    rid = client.post("/api/radios", json={"protocol": "demo", "conn": "dark-added", "options": {"period": 3600}}, headers=H).json()["id"]
    time.sleep(1.5)
    p = client.app.state.host.get(rid)
    assert p is not None and p.status.get("state") != "connected"           # no driver connects while dark
    assert client.post("/api/dark", json={"on": False}, headers=H).status_code == 200
    wait(lambda: client.app.state.host.get(rid).status["state"] == "connected")
