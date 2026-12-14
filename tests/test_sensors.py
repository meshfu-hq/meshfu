"""The Sensor manager's server part: readings from nodes' sensors (not their own health, not aircraft or ship tracks),
limits checked against the latest readings, an alert once per crossing and again only after a return within the limit."""
import time

import pytest
from fastapi.testclient import TestClient

from meshfu.api.app import create_app
from meshfu.config import Config

H = {"Authorization": "Bearer tok"}


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(Config(data_dir=str(tmp_path), demo=True, token="tok"))) as c:
        st = c.app.state.store
        c.mt = st.add_radio("meshtastic", "tcp:127.0.0.1:1", "Test")
        c.ac = st.add_radio("adsb", "http://127.0.0.1:1", "Planes")
        yield c


def put(c, radio, node, key, value, ago=0):
    c.app.state.store._run("INSERT INTO metrics (radio_id, node_id, t, key, value) VALUES (?,?,?,?,?)", (radio, node, time.time() - ago, key, value))


def rid(r):
    return r if isinstance(r, str) else r["id"]


def test_readings_leave_out_health_and_tracks(client):
    mt, ac = rid(client.mt), rid(client.ac)
    put(client, mt, "!a1", "temperature", 21.5, 600); put(client, mt, "!a1", "temperature", 19.0, 60); put(client, mt, "!a1", "battery", 80)
    put(client, mt, "!a1", "num_packets_rx", 9); put(client, mt, "!b2", "relative_humidity", 55); put(client, ac, "abc123", "speed_kn", 300)
    rows = client.get("/api/sensors", headers=H).json()
    got = {(r["node_id"], r["key"]): r for r in rows}
    assert set(got) == {("!a1", "temperature"), ("!b2", "relative_humidity")}
    t = got[("!a1", "temperature")]
    assert t["value"] == 19.0 and t["lo"] == 19.0 and t["hi"] == 21.5 and t["n"] == 2
    h = client.get("/api/sensors/history", params={"radio": mt, "node": "!a1", "key": "temperature"}, headers=H).json()
    assert [v for _, v in h] == [21.5, 19.0]


@pytest.mark.parametrize("body", [{"key": "temperature", "op": "below"}, {"key": "battery", "op": "below", "value": 10},
                                  {"key": "temperature", "op": "under", "value": 1}, {"key": "temperature", "op": "below", "value": 1, "radio": "mt1"},
                                  {"key": "Bad Key", "op": "below", "value": 1}])
def test_limits_are_checked(client, body):
    assert client.post("/api/sensors/rules", json=body, headers=H).status_code == 400


def test_alert_once_per_crossing(client):
    mt = rid(client.mt)
    sens, up = client.app.state.sensors, client.app.state.upkeep
    r = client.post("/api/sensors/rules", json={"key": "temperature", "op": "below", "value": 2, "name": "Freezing"}, headers=H).json()
    put(client, mt, "!a1", "temperature", 1.0)
    assert len(sens.check()) == 1
    assert "Freezing" in up.alerts[0]["text"] and up.alerts[0]["node_id"] == "!a1"
    assert sens.check() == []                                         # still below: no second alert
    put(client, mt, "!a1", "temperature", 5.0); sens.check()          # back within the limit
    put(client, mt, "!a1", "temperature", 0.5)
    assert len(sens.check()) == 1                                     # crossed again: alerted again
    client.delete("/api/sensors/rules/" + r["id"], headers=H)
    assert client.get("/api/sensors/rules", headers=H).json() == []


def test_a_limit_for_one_node(client):
    mt = rid(client.mt)
    client.post("/api/sensors/rules", json={"key": "relative_humidity", "op": "above", "value": 90, "radio": mt, "node": "!b2"}, headers=H)
    put(client, mt, "!a1", "relative_humidity", 95); put(client, mt, "!b2", "relative_humidity", 80)
    assert client.app.state.sensors.check() == []
    put(client, mt, "!b2", "relative_humidity", 96)
    assert [a["node_id"] for a in client.app.state.sensors.check()] == ["!b2"]


def test_old_readings_do_not_alert(client):
    mt = rid(client.mt)
    client.post("/api/sensors/rules", json={"key": "temperature", "op": "below", "value": 2}, headers=H)
    put(client, mt, "!a1", "temperature", 1.0, ago=5 * 3600)
    assert client.app.state.sensors.check() == []
