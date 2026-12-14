"""Setting SifuTAK up in one go (services/sifutak.py, /api/sifutak): the parts are listed with their state; the ones
ticked are installed and enabled, with their own requirements only unless all their permissions are asked for; the
guided setup's settings for this server are applied; a part that cannot be had says why and the rest go on."""
import socket
import pytest
from fastapi.testclient import TestClient
from meshfu.api.app import create_app
from meshfu.config import Config

H = {"Authorization": "Bearer tok"}


def free_port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close()
    return p


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(Config(data_dir=str(tmp_path), demo=True, token="tok"))) as c:
        yield c
        c.put("/api/tak", json={"serve": {"on": False}}, headers=H)


def test_the_parts_are_listed_and_nothing_is_on(client):
    v = client.get("/api/sifutak", headers=H).json()
    parts = {p["id"]: p for p in v["parts"]}
    assert parts["takdevices"]["kind"] == "feature" and parts["takdevices"]["enabled"] is False and parts["takdevices"]["group"] == "server"
    assert {"tak-mesh", "tak-drones", "tak-coverage", "takserver", "voice", "takstress"} <= set(parts)
    assert parts["provision"]["kind"] == "feature" and parts["provision"]["group"] == "more"                  # offered with SifuTAK
    assert parts["weather"]["kind"] == "plugin" and parts["weather"]["group"] == "more" and parts["weather"]["installed"] is True
    assert parts["tak-mesh"]["kind"] == "plugin" and parts["tak-mesh"]["installed"] is True and parts["tak-mesh"]["enabled"] is False
    assert "coverage" in parts["tak-coverage"]["works_with"] and parts["coverage"]["group"] == "helpers"
    assert "tak-drones" not in v["recommended"] and "takdevices" in v["recommended"]
    assert client.post("/api/sifutak/install", json={"parts": []}, headers=H).status_code == 400
    assert client.post("/api/sifutak/install", json={"parts": ["not-a-part"]}, headers=H).status_code == 400


def test_ticked_parts_are_installed_and_enabled_and_the_setup_applied(client):
    port = free_port()
    r = client.post("/api/sifutak/install", json={"parts": ["takdevices", "tak-mesh", "tak-sensors"], "permissions": "required",
                                                  "setup": {"callsign": "Ridge Hut", "serve": {"on": True, "port": port, "tls": False}}}, headers=H).json()
    done = {x["id"]: x for x in r["results"]}
    assert done["takdevices"]["ok"] and done["takdevices"]["did"] == ["enabled"]
    assert done["tak-mesh"]["ok"] and "enabled" in done["tak-mesh"]["did"] and done["tak-sensors"]["ok"]
    parts = {p["id"]: p for p in r["parts"]}
    assert parts["takdevices"]["enabled"] and parts["tak-mesh"]["enabled"] and parts["tak-sensors"]["enabled"] and not parts["tak-tracks"]["enabled"]
    host = client.app.state.phost
    assert not [g for g in host.store.grants("tak-mesh") if g["allowed"] and g["scope"].startswith(("messages:", "packets:", "radios:control", "positions:"))]   # optional ones stay off
    tak = client.get("/api/tak", headers=H).json()
    assert tak["callsign"] == "Ridge Hut" and tak["serve"]["on"] is True and "Listening" in tak["note"]["serve"]
    socket.create_connection(("127.0.0.1", port), timeout=2).close()
    # again with everything each part asks for
    r = client.post("/api/sifutak/install", json={"parts": ["tak-tracks"], "permissions": "all"}, headers=H).json()
    assert r["results"] == [{"id": "tak-tracks", "ok": True, "did": ["enabled"]}]
    asked = {o["scope"] for o in host.entries["tak-tracks"].manifest["optional"]}
    assert asked and asked <= {g["scope"] for g in host.store.grants("tak-tracks") if g["allowed"]}
    # a part already enabled: nothing done to it
    r = client.post("/api/sifutak/install", json={"parts": ["takdevices", "tak-mesh"]}, headers=H).json()
    assert all(x["ok"] and x["did"] == [] for x in r["results"])


def test_a_part_that_cannot_be_had_says_why_and_the_rest_go_on(client):
    from meshfu.plugin_host.getter import GetError
    host = client.app.state.phost
    host.entries.pop("tak-drones")                   # as if it were not on this machine

    def nowhere(pid):
        raise GetError("The %s plugin is not on this machine." % pid)
    client.app.state.plugin_getter.get = nowhere
    host.scan = lambda: None                         # (a rescan would find it in the test's plugin folder again)
    r = client.post("/api/sifutak/install", json={"parts": ["tak-drones", "tak-hazards"]}, headers=H).json()
    done = {x["id"]: x for x in r["results"]}
    assert done["tak-drones"]["ok"] is False and "not on this machine" in done["tak-drones"]["error"]
    assert done["tak-hazards"]["ok"] is True and "enabled" in done["tak-hazards"]["did"]
