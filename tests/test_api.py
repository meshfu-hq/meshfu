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
