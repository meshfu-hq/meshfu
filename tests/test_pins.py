"""Pinned sites (the Waypoints pane): added, changed and removed through /api/pins, checked on the way in, kept across a
restart, and shown to TAK devices only when chosen (as a TAK marker, taken off again when unticked or removed)."""
import pytest
from fastapi.testclient import TestClient

from meshfu.api.app import create_app
from meshfu.config import Config

H = {"Authorization": "Bearer tok"}


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(Config(data_dir=str(tmp_path), demo=True, token="tok"))) as c:
        c.tmp = tmp_path
        yield c


def tak_things(c):
    return [r for (plugin, _), r in c.app.state.tak.things.rows.items() if plugin == "pins"]


def test_add_change_remove(client):
    r = client.post("/api/pins", json={"name": "Rally point", "lat": 44.2, "lon": -72.5, "note": "North lot"}, headers=H)
    assert r.status_code == 200, r.text
    p = r.json()
    assert p["name"] == "Rally point" and p["icon"] == "📌" and p["tak"] is False and p["note"] == "North lot"
    assert [x["id"] for x in client.get("/api/pins", headers=H).json()] == [p["id"]]
    r = client.put("/api/pins/" + p["id"], json={"name": "Rally point B", "icon": "⛺"}, headers=H)
    assert r.json()["name"] == "Rally point B" and r.json()["icon"] == "⛺" and r.json()["lat"] == 44.2
    assert client.delete("/api/pins/" + p["id"], headers=H).status_code == 200
    assert client.get("/api/pins", headers=H).json() == []
    assert client.delete("/api/pins/" + p["id"], headers=H).status_code == 404


@pytest.mark.parametrize("body", [{"lat": 1, "lon": 1}, {"name": "x", "lat": 91, "lon": 0}, {"name": "x", "lat": 0, "lon": "east"},
                                  {"name": "x", "lat": "nan", "lon": 0}])
def test_checked(client, body):
    r = client.post("/api/pins", json=body, headers=H)
    assert r.status_code == 400


def test_odd_icon_and_color_are_dropped(client):
    p = client.post("/api/pins", json={"name": "x", "lat": 0, "lon": 0, "icon": "<b>", "color": "red"}, headers=H).json()
    assert p["icon"] == "📌" and p["color"] == ""


def test_shown_to_tak_only_when_chosen(client):
    p = client.post("/api/pins", json={"name": "Water", "lat": 44.1, "lon": -72.4}, headers=H).json()
    assert tak_things(client) == []
    client.put("/api/pins/" + p["id"], json={"tak": True}, headers=H)
    things = tak_things(client)
    assert len(things) == 1 and "Water" in str(things[0]) and things[0]["uid"].startswith("meshfu-pins-")
    client.put("/api/pins/" + p["id"], json={"tak": False}, headers=H)
    assert tak_things(client) == []
    client.put("/api/pins/" + p["id"], json={"tak": True}, headers=H)
    client.delete("/api/pins/" + p["id"], headers=H)
    assert tak_things(client) == []


def test_kept_across_a_restart(tmp_path):
    with TestClient(create_app(Config(data_dir=str(tmp_path), demo=True, token="tok"))) as c:
        c.post("/api/pins", json={"name": "Cache", "lat": 1.5, "lon": 2.5, "tak": True}, headers=H)
    with TestClient(create_app(Config(data_dir=str(tmp_path), demo=True, token="tok"))) as c:
        rows = c.get("/api/pins", headers=H).json()
        assert [(r["name"], r["tak"]) for r in rows] == [("Cache", True)]
        assert c.app.state.pins.keep_on_tak(now=10**10) == 1          # put on the TAK devices again after the restart
        assert len(tak_things(c)) == 1


def test_viewer_cannot_change(client):
    assert client.post("/api/pins", json={"name": "x", "lat": 0, "lon": 0}).status_code in (401, 403)
