"""Missions inside the running server (services/tak_missions.py wired into tak.py and the files door): stand-in TAK
devices make a mission at the door, subscribe, and send a map item to it on the stream. The store's own rules are
proven in tests/test_tak_missions.py; this is the wiring: who is sent what, and what the shelf keeps."""
import hashlib, http.client, json, time
import pytest
from fastapi.testclient import TestClient
from meshfu.api.app import create_app
from meshfu.config import Config
from test_tak_files import free_port, multipart, ask, H
from test_tak_server import Device, sa, marker


@pytest.fixture
def server(tmp_path):
    port, files = free_port(), free_port()
    with TestClient(create_app(Config(data_dir=str(tmp_path), demo=True, token="tok"))) as c:
        c.put("/api/plugins/takdevices", json={"enabled": True}, headers=H)
        c.put("/api/tak", json={"files": {"plain_port": files, "port": free_port()}, "serve": {"on": True, "port": port}}, headers=H)
        c.port, c.files = port, files
        yield c
        c.put("/api/tak", json={"serve": {"on": False}}, headers=H)


def door(server):
    return http.client.HTTPConnection("127.0.0.1", server.files, timeout=5)


def in_mission(uid, name, mission):
    """A map item addressed to a mission, as ATAK sends one it adds to a Data Sync mission."""
    return marker(uid, name).replace(b"</detail>", b'<marti><dest mission="%s"/></marti></detail>' % mission.encode())


def test_an_item_for_a_mission_reaches_its_subscribers_only(server):
    a, b, c = Device(server.port), Device(server.port), Device(server.port)
    for d, uid, name in ((a, "ANDROID-a", "Alpha"), (b, "ANDROID-b", "Bravo"), (c, "ANDROID-c", "Charlie")):
        d.send(sa(uid, name))
    time.sleep(0.6)
    for d in (a, b, c):
        d.read()
    st, body, _ = ask(door(server), "PUT", "/Marti/api/missions/Search%20north?creatorUid=ANDROID-a&description=Grid%20B&tool=public")
    assert st in (200, 201) and json.loads(body)["data"][0]["name"] == "Search north"
    st, body, _ = ask(door(server), "PUT", "/Marti/api/missions/Search%20north/subscription?uid=ANDROID-b")
    assert st == 201 and json.loads(body)["data"]["token"]
    time.sleep(0.3)
    for d in (a, b, c):
        d.read()
    a.send(in_mission("pin-1", "Cache", "Search north"))
    got_a, got_b, got_c = b"".join(a.read(1.0)), b"".join(b.read()), b"".join(c.read())
    assert b'uid="pin-1"' in got_b and b"<marti" not in got_b                       # to the other subscriber, without the addressee list
    assert b'uid="pin-1"' not in got_c                                               # not to a device that did not subscribe
    assert b'uid="pin-1"' not in got_a and b"t-x-m-c" in got_a and b"t-x-m-c" in got_b  # the author is told of the change, as every live subscriber
    st, body, _ = ask(door(server), "GET", "/Marti/api/missions/Search%20north/cot")
    assert st == 200 and b'uid="pin-1"' in body                                      # a device that was away gets it from the door
    m = server.get("/api/tak/missions", headers=H).json()["missions"][0]
    assert m["name"] == "Search north" and m["items"] == 1 and {s["uid"] for s in m["subscribers"]} >= {"ANDROID-a", "ANDROID-b"}
    # an item of a mission moves only through its mission, as on the official server
    c.send(marker("pin-1", "Cache moved"))
    assert b"Cache moved" not in b"".join(b.read())
    # the author's connection ends: its live subscription with it; the stored one stays
    a.close(); time.sleep(0.5)
    b.send(in_mission("pin-2", "Trail", "Search north"))
    time.sleep(0.4)
    assert server.get("/api/tak/missions", headers=H).json()["missions"][0]["items"] == 2
    b.close(); c.close()


def test_the_page_makes_a_mission_adds_a_file_and_the_shelf_keeps_it(server):
    data = b"mission plan " * 1000
    digest = hashlib.sha256(data).hexdigest()
    body, kind = multipart("plan.zip", data)
    st, url, _ = ask(door(server), "POST", "/Marti/sync/missionupload?hash=%s&filename=plan.zip&creatorUid=ANDROID-a" % digest, body, {"Content-Type": kind})
    assert st == 200
    assert server.post("/api/tak/missions", json={"name": "Base", "description": "Supplies"}, headers=H).status_code == 200
    assert server.post("/api/tak/missions/Base/files", json={"hash": digest}, headers=H).status_code == 200
    got = server.get("/api/tak/missions/Base", headers=H).json()
    assert [f["hash"] for f in got["files"]] == [digest]
    r = server.delete("/api/tak/files/%s" % digest, headers=H)
    assert r.status_code == 409 and "mission" in r.json()["detail"]                 # a file a mission holds stays on the shelf
    tak = server.app.state.tak
    tak.files.tidy(now=time.time() + 400 * 86400)                                    # long past the age the shelf keeps files
    assert tak.files.has(digest)
    assert server.delete("/api/tak/missions/Base/content/%s" % digest, headers=H).status_code == 200
    assert server.delete("/api/tak/files/%s" % digest, headers=H).status_code == 200
    assert server.delete("/api/tak/missions/Base", headers=H).status_code == 200
    assert server.get("/api/tak/missions", headers=H).json()["missions"] == []
    # a viewer reads, an operator changes
    assert server.post("/api/tak/missions", json={"name": "../x"}, headers=H).status_code == 400
