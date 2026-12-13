"""Devices for MeshFu's container through the device helper (tools/host/meshfu-devices.py) and MeshFu's side of it
(services/hostdevices.py, /api/host-devices): off until enabled in MeshFu; a fixed list of device kinds; the helper
writes only its own two files, never privileged or the Docker socket; a link planted for its files is replaced, not
followed. "docker" is a stand-in here."""
import importlib.util, json, os, stat, sys
import pytest
from fastapi.testclient import TestClient
from meshfu.api.app import create_app
from meshfu.config import Config

H = {"Authorization": "Bearer tok"}
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def helper(monkeypatch, docker):
    monkeypatch.setenv("MESHFU_HELPER_DOCKER", docker)
    spec = importlib.util.spec_from_file_location("meshfu_devices_helper", os.path.join(HERE, "tools", "host", "meshfu-devices.py"))
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    return m


def install(tmp_path, privileged=False):
    d = tmp_path / "meshfu"
    (d / "data").mkdir(parents=True)
    (d / "compose.yaml").write_text("services:\n  meshfu:\n    image: meshfu\n" + ("    privileged: true\n" if privileged else ""))
    return d


def ask(d, devices, rid="r1"):
    (d / "data" / "host").mkdir(exist_ok=True)
    (d / "data" / "host" / "request.json").write_text(json.dumps({"id": rid, "devices": devices}))


def test_the_helper_does_only_what_its_list_allows(tmp_path, monkeypatch):
    log = tmp_path / "calls"
    fake = tmp_path / "docker"; fake.write_text("#!/bin/sh\necho \"$@\" >> %s\n" % log); fake.chmod(0o755)
    m = helper(monkeypatch, str(fake))
    d = install(tmp_path)
    s = m.init(str(d), [])
    assert s["current"] == ["usb-serial"] and (d / ".env").read_text().strip() == "COMPOSE_FILE=compose.yaml:compose.devices.yaml"
    ask(d, ["serial", "usb"])
    s = m.apply(str(d))
    assert s["last"]["ok"] is True and s["current"] == ["usb-serial", "serial", "usb"] and log.read_text().strip() == "compose up -d"
    text = (d / "compose.devices.yaml").read_text()
    assert '"c 189:* rmw"' in text and '"c 4:64 rmw"' in text and "privileged" not in text and "docker.sock" not in text and "cap_add" not in text
    assert "./host:/host:ro" in text and json.loads((d / "host" / "status.json").read_text())["current"] == s["current"]
    # the same request again: nothing; a new one within the minute: refused
    assert m.apply(str(d))["last"]["id"] == "r1" and log.read_text().count("compose") == 1
    ask(d, ["bluetooth-serial"], "r2")
    assert "one change a minute" in m.apply(str(d))["last"]["message"]
    # anything not on the list: refused, nothing changed
    s0 = json.loads((d / "host" / "status.json").read_text()); s0["last"]["t"] = 0; (d / "host" / "status.json").write_text(json.dumps(s0))
    ask(d, ["privileged"], "r3")
    s = m.apply(str(d))
    assert s["last"]["ok"] is False and "Only these kinds" in s["last"]["message"] and s["current"] == ["usb-serial", "serial", "usb"]


def test_the_helper_never_follows_a_planted_link(tmp_path, monkeypatch):
    m = helper(monkeypatch, "true")
    d = install(tmp_path)
    secret = tmp_path / "secret.txt"; secret.write_text("keep me")
    (d / "data" / "host").mkdir()
    os.symlink(secret, d / "data" / "host" / "request.json")      # a request that is a link: not read
    s = m.apply(str(d))
    assert not (s.get("last") or {}).get("ok") and secret.read_text() == "keep me" and not (d / "compose.devices.yaml").exists()      # not read: nothing done
    m.init(str(d), [])
    os.remove(d / "host" / "status.json")
    os.symlink(secret, d / "host" / "status.json")               # its own status file replaced by a link: replaced, never written through
    m.init(str(d), [])
    assert secret.read_text() == "keep me" and not os.path.islink(d / "host" / "status.json")


def test_the_full_setup_needs_nothing(tmp_path, monkeypatch):
    m = helper(monkeypatch, "false")
    d = install(tmp_path, privileged=True)
    m.init(str(d), [])
    ask(d, ["usb"])
    assert "already has every device" in m.apply(str(d))["last"]["message"]


def test_meshfu_asks_only_when_enabled(tmp_path, monkeypatch):
    status = tmp_path / "status.json"
    monkeypatch.setenv("MESHFU_HOST_STATUS", str(status))
    import meshfu.services.hostdevices as HD
    monkeypatch.setattr(HD, "STATUS", str(status))
    with TestClient(create_app(Config(data_dir=str(tmp_path / "data"), demo=True, token="tok"))) as c:
        v = c.get("/api/host-devices", headers=H).json()
        assert v["enabled"] is False and v["helper"] is False and [k["id"] for k in v["kinds"]] == ["usb-serial", "serial", "bluetooth-serial", "usb"]
        r = c.put("/api/host-devices", json={"devices": ["usb"]}, headers=H)
        assert r.status_code == 409 and "disabled" in r.json()["detail"]                       # off at first: nothing asked
        assert c.put("/api/host-devices", json={"enabled": True}, headers=H).json()["enabled"] is True
        r = c.put("/api/host-devices", json={"devices": ["usb"]}, headers=H)
        assert r.status_code == 409 and "not installed" in r.json()["detail"]                  # no helper on this machine
        status.write_text(json.dumps({"version": 1, "current": ["usb-serial"], "setup": "standard", "last": None}))
        v = c.put("/api/host-devices", json={"devices": ["usb"]}, headers=H).json()
        req = json.loads((tmp_path / "data" / "host" / "request.json").read_text())
        assert req["devices"] == ["usb-serial", "usb"] and v["pending"] is True and v["asked"] == ["usb-serial", "usb"]
        assert c.put("/api/host-devices", json={"devices": ["everything"]}, headers=H).status_code == 409


def test_services_have_their_built_in_defaults(tmp_path):
    with TestClient(create_app(Config(data_dir=str(tmp_path), demo=True, token="tok"))) as c:
        v = c.get("/api/services", headers=H).json()
        assert v["tiles"]["builtin"]["text"].startswith("The base maps under Map layers") and v["printer"]["builtin"]["text"].startswith("Plan and print makes")
        assert "route planner of Plan and print" in v["router"]["builtin"]["text"]
