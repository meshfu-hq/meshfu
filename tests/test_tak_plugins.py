"""The plugin interface's part for TAK (ctx.tak_*, ctx.on("tak"); services/tak_things.py): a plugin shows things on
the TAK devices' maps, chats with them through contacts it makes, keeps files for them and hears what they report,
all within its grants, and never writes an event itself."""
import json, os, socket, time
import pytest
from fastapi.testclient import TestClient
from meshfu.api.app import create_app
from meshfu.config import Config
from meshfu.plugin_host import host as PH, scopes as S
from meshfu.services import tak_route as R, tak_things as T
from test_tak_server import Device, sa, chat, marker

H = {"Authorization": "Bearer tok"}


def test_the_permission_exists_and_reads_as_a_scope():
    assert S.Scope("tak:read").area == "tak" and S.Scope("tak:write").action == "write"
    with pytest.raises(S.ScopeError):
        S.Scope("tak:control")


def test_a_thing_becomes_an_event_a_tak_app_accepts():
    now = 1_800_000_000
    row = T.build("tracks", "n123ab", {"name": "N123AB", "lat": 44.5, "lon": -72.5, "alt": 3048, "type": "a-n-A-C-F", "course": 271.4, "speed": 77.2, "stale": 120, "remarks": "Cessna <172> & co"}, now, "meshfu-server-Hut")
    h = R.read_any(row["xml"])
    ev = h["ev"]
    assert row["uid"] == "meshfu-tracks-n123ab" == h["uid"] and h["type"] == "a-n-A-C-F" and h["stale"] == now + 120 and not row["contact"]
    assert ev.find("detail/contact").get("callsign") == "N123AB" and ev.find("detail/contact").get("endpoint") is None        # shown, not written to
    assert ev.find("detail/track").get("course") == "271.4" and ev.find("detail/remarks").text == "Cessna <172> & co" and ev.find("point").get("hae") == "3048.0"
    assert ev.find("detail/link").get("uid") == "meshfu-server-Hut" and row["xml"].startswith(b"<event ") and b"<?xml" not in row["xml"]
    # a contact can be written to: it names an endpoint
    c = T.build("far", "b1", {"name": "Far Bravo", "lat": 1, "lon": 2, "type": "a-f-G-U-C", "contact": True, "team": "Blue", "role": "Medic", "battery": 55}, now)
    ev = R.read_any(c["xml"])["ev"]
    assert c["contact"] and ev.find("detail/contact").get("endpoint") == "*:-1:stcp" and ev.find("detail/__group").get("name") == "Blue" and ev.find("detail/status").get("battery") == "55"
    # a drawing from a GeoJSON area
    area = T.build("hazards", "w1", {"name": "Flood warning", "geometry": {"type": "Polygon", "coordinates": [[[-72.6, 44.1], [-72.4, 44.1], [-72.4, 44.3], [-72.6, 44.1]]]}, "color": "#2563eb", "stale": 3600}, now)
    ev = R.read_any(area["xml"])["ev"]
    assert area["type"] == "u-d-f" and len(ev.findall("detail/link")) == 4 and ev.find("detail/link").get("point") == "44.1000000,-72.6000000" and abs(area["lat"] - 44.1667) < 0.01
    # what a plugin may not show or slip in
    for bad in ({"type": "t-x-c-t"}, {"type": "b-t-f"}, {"type": "b-a-o-tbl"}, {"type": "b-f-t-r"}, {"type": "x y"}, {"lat": 91}, {"lon": 181}, {"how": "M G"}, {"icon": "a\"b"},
                {"detail": "<marti><dest callsign='Alpha'/></marti>"}, {"detail": "<emergency type='911 Alert'>x</emergency>"}, {"detail": "<__chat/>"}, {"detail": "<a><contact callsign='x'/></a>"},
                {"detail": "<unclosed>"}, {"detail": "<!DOCTYPE x>"}, {"detail": "<x>" + "y" * 20000 + "</x>"}, {"geometry": {"type": "LineString", "coordinates": [[1, 2]]}}):
        with pytest.raises(ValueError):
            T.build("p", "t1", dict({"name": "x", "lat": 1, "lon": 2}, **bad), now)
    for bad_id in ("", "a b", "../x", "x" * 65):
        with pytest.raises(ValueError):
            T.build("p", bad_id, {"lat": 1, "lon": 2}, now)
    assert T.build("p", "s1", {"lat": 1, "lon": 2, "detail": '<sensor fov="45" azimuth="10"/>'}, now)["xml"].count(b"<sensor ") == 1
    assert T.build("p", "s1", {"lat": 1, "lon": 2, "stale": 1}, now)["until"] == now + T.STALE_LEAST and T.build("p", "s1", {"lat": 1, "lon": 2, "stale": 10 ** 8}, now)["until"] == now + T.STALE_MOST
    # chat lines: for everyone, and for one device
    room = R.read_any(T.chat("meshfu-far-b1", "Far Bravo", "hello all", now=now))
    assert room["type"] == "b-t-f" and room["to"] == [] and T.read_chat_any(room["ev"]) == {"id": room["ev"].find("detail/__chat").get("messageId"), "text": "hello all", "from_uid": "meshfu-far-b1",
                                                                                           "from": "Far Bravo", "room": "All Chat Rooms", "conversation": "All Chat Rooms"}
    one = R.read_any(T.chat("meshfu-far-b1", "Far Bravo", "for you", "ANDROID-a", "Alpha", now=now))["ev"]
    assert (one.find("detail/__chat").get("id"), one.find("detail/__chat").get("chatroom"), one.find("detail/__chat/chatgrp").get("uid1"), one.find("detail/remarks").get("to")) == ("ANDROID-a", "Alpha", "ANDROID-a", "ANDROID-a")
    gone = R.read_any(T.gone("meshfu-tracks-n123ab", now))
    assert gone["type"] == "t-x-d-d" and gone["target"] == "meshfu-tracks-n123ab" and gone["ev"].find("detail/__forcedelete") is not None


def test_the_things_of_all_plugins_are_bounded_and_end_by_themselves():
    t, now = T.Things(), 1_800_000_000
    t.put("a", "1", {"lat": 1, "lon": 2, "stale": 60}, now); t.put("a", "2", {"lat": 1, "lon": 2, "stale": 600, "contact": True, "name": "Far"}, now); t.put("b", "1", {"lat": 1, "lon": 2}, now)
    assert len(t.current(now + 30)) == 3 and len(t.current(now + 120)) == 2 and t.view(now + 120) == [{"plugin": "a", "things": 1, "contacts": 1}, {"plugin": "b", "things": 1, "contacts": 0}]
    assert [r["id"] for r in t.addressed([("callsign", "Far")])] == ["2"] and [r["id"] for r in t.addressed([("uid", "meshfu-a-2")])] == ["2"] and t.addressed([("callsign", "far")]) == []
    assert t.addressed([("callsign", "1")]) == []                                   # a thing that is not a contact cannot be written to
    assert len(t.drop_all("a")) == 1 and t.drop("b", "1") and t.rows == {}


@pytest.fixture
def server(tmp_path):
    s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
    with TestClient(create_app(Config(data_dir=str(tmp_path), demo=True, token="tok"))) as c:
        c.put("/api/plugins/takdevices", json={"enabled": True}, headers=H)
        c.put("/api/tak", json={"files": {"on": False}, "serve": {"on": True, "port": port}}, headers=H)
        c.port, c.dir = port, str(tmp_path)
        host = c.app.state.phost                                                     # the stand-in plugins below are not installed ones:
        was = host.enabled                                                          # they count as enabled, with the grants each test gives them
        host.enabled = lambda pid: pid in ("nogrant", "reader", "reader2", "far", "packs", "other") or was(pid)
        c.app.state.tak.plugin_on = host.enabled
        yield c
        c.put("/api/tak", json={"serve": {"on": False}}, headers=H)


def ctx_for(server, pid, *scopes):
    host = server.app.state.phost
    host.store.set_grants(pid, [(s, 1, 1) for s in scopes])
    return PH.Ctx(host, pid)


def test_a_plugin_shows_things_chats_and_hears_within_its_grants(server):
    a, b = Device(server.port), Device(server.port)
    a.send(sa("ANDROID-a", "Alpha", lat=44.5, lon=-72.5)); b.send(sa("ANDROID-b", "Bravo"))
    time.sleep(0.5); a.read(); b.read()
    bare = ctx_for(server, "nogrant")
    for call in (lambda: bare.tak_devices(), lambda: bare.tak_put("x", lat=1, lon=2), lambda: bare.tak_say("hi"), lambda: bare.on("tak", lambda r, d: None), lambda: bare.tak_drop("x")):
        with pytest.raises(S.PermissionDenied):
            call()
    reader = ctx_for(server, "reader", "tak:read")
    with pytest.raises(S.PermissionDenied):
        reader.tak_put("x", lat=1, lon=2)                                           # reading is not showing
    devs = {d["callsign"]: d for d in reader.tak_devices()}
    assert set(devs) == {"Alpha", "Bravo"} and devs["Alpha"]["uid"] == "ANDROID-a" and (devs["Alpha"]["lat"], devs["Alpha"]["lon"]) == (44.5, -72.5) and devs["Alpha"]["team"] == "Cyan"
    assert devs["Alpha"]["course"] == 12.5 and devs["Alpha"]["alt"] == 400.0 and devs["Alpha"]["battery"] == 87
    far = ctx_for(server, "far", "tak:read", "tak:write")
    heard, heard_reader = [], []
    far.on("tak", lambda radio, data: heard.append(data)); reader.on("tak", lambda radio, data: heard_reader.append(data))
    # a thing on every device's map, at once
    out = far.tak_put("b1", name="Far Bravo", lat=45.0, lon=-73.0, type="a-f-G-U-C", contact=True, team="Blue", stale=600)
    assert out["uid"] == "meshfu-far-b1"
    got = b"".join(a.read())
    assert b'uid="meshfu-far-b1"' in got and b'callsign="Far Bravo"' in got and b'endpoint="*:-1:stcp"' in got and b"meshfu-far-b1" in b"".join(b.read())
    assert [(t["plugin"], t["things"], t["contacts"]) for t in server.get("/api/tak", headers=H).json()["things"]] == [("far", 1, 1)]
    # a device that connects later gets it too
    late = Device(server.port)
    assert b'uid="meshfu-far-b1"' in b"".join(late.read(1.0))
    late.close(); time.sleep(0.3); a.read(); b.read()
    # Alpha writes to that contact: the plugin that made it hears it, nobody else does, and Alpha is not told it failed
    a.send(chat("ANDROID-a", "Alpha", "are you there", "meshfu-far-b1", "Far Bravo", mid="c1"))
    time.sleep(0.5)
    assert b.read() == [] and a.read() == []
    mine = [d for d in heard if d["what"] == "chat"]
    assert mine == [{"what": "chat", "to": "b1", "from": {"uid": "ANDROID-a", "callsign": "Alpha"}, "text": "are you there", "id": "c1", "room": "Far Bravo"}]
    assert not [d for d in heard_reader if d["what"] == "chat"]                      # what is for one plugin's contact is not for another plugin
    # the plugin answers from that contact, to Alpha alone
    assert far.tak_say("yes, at the bridge", sender="b1", to="ANDROID-a") == 1
    got = a.read()
    assert len(got) == 1 and b"yes, at the bridge" in got[0] and b'senderCallsign="Far Bravo"' in got[0] and b'uid0="meshfu-far-b1"' in got[0] and b.read() == []
    assert far.tak_say("nobody home", sender="b1", to="Zulu") == 0
    with pytest.raises(ValueError):
        far.tak_say("x", sender="not-a-contact")
    # for everyone, from the server itself
    assert far.tak_say("net at 1900") == 2
    assert b"net at 1900" in a.read()[0] and b"net at 1900" in b.read()[0]
    # what the devices say to everyone reaches every plugin that may read
    heard.clear(); heard_reader.clear()
    a.send(sa("ANDROID-a", "Alpha", lat=44.6, lon=-72.5) + chat("ANDROID-a", "Alpha", "hello all", mid="c2") + marker("mk1", "Bridge out"))
    a.send(chat("ANDROID-a", "Alpha", "private words", "ANDROID-b", "Bravo", mid="c3"))
    time.sleep(0.6)
    kinds = [d["what"] for d in heard_reader]
    assert kinds == ["report", "chat", "event"] and heard_reader[0]["device"]["lat"] == 44.6 and heard_reader[1]["text"] == "hello all" and heard_reader[1]["to"] is None
    assert heard_reader[2]["type"] == "a-h-G" and "Bridge out" in heard_reader[2]["xml"] and not any("private words" in json.dumps(d) for d in heard + heard_reader)
    a.read(); b.read()
    # taken off the maps again; and a device leaving is told
    assert far.tak_drop("b1") is True and far.tak_drop("b1") is False
    got = b"".join(a.read())
    assert b"t-x-d-d" in got and b'<link uid="meshfu-far-b1" relation="none" type="none"/>' in got and b"__forcedelete" in got
    b.close(); time.sleep(0.5)
    assert {"what": "gone", "uid": "ANDROID-b", "callsign": "Bravo"} in heard_reader
    # a plugin that stops takes what it showed with it
    far.tak_put("t1", lat=1, lon=2); far.tak_put("t2", lat=1, lon=2)
    a.read()
    assert server.app.state.tak.plugin_gone("far") == 2 and b"".join(a.read()).count(b"__forcedelete") == 2
    a.close()


def test_a_plugin_keeps_a_file_for_the_devices_from_its_own_folder_only(server):
    ctx = ctx_for(server, "packs", "tak:write")
    mine = os.path.join(ctx.data_dir, "dted.zip")
    open(mine, "wb").write(b"Z" * 4000)
    row = ctx.tak_file(mine, name="Elevation VT.zip")
    assert row["name"] == "Elevation VT.zip" and row["size"] == 4000 and os.path.isfile(mine)                 # copied: the plugin's own stays
    listed = server.get("/api/tak/files", headers=H).json()["files"]
    assert [(f["name"], f["tool"], f["creator"]) for f in listed] == [("Elevation VT.zip", "public", "packs")]
    for outside in (os.path.join(server.dir, "meshfu.db"), "/etc/hostname", os.path.join(ctx.data_dir, "..", "..", "meshfu.db"), os.path.join(ctx.data_dir, "missing.zip")):
        with pytest.raises(ValueError):
            ctx.tak_file(outside)
    other = ctx_for(server, "other", "tak:write")
    assert other.tak_file_drop(row["hash"]) is False and ctx.tak_file_drop(row["hash"]) is True               # only the plugin that kept it removes it
    assert server.get("/api/tak/files", headers=H).json()["files"] == []
    with pytest.raises(S.PermissionDenied):
        ctx_for(server, "reader2", "tak:read").tak_file(mine)


def test_what_a_plugin_showed_goes_when_the_plugin_is_disabled(server):
    """Disabling a plugin in the Plugin manager takes its things off the devices' maps at once: they are not left to go stale."""
    a = Device(server.port)
    a.send(sa("ANDROID-a", "Alpha")); time.sleep(0.4); a.read()
    ctx = ctx_for(server, "far", "tak:write")
    ctx.tak_put("t1", name="Thing", lat=1, lon=2, stale=3600)
    assert b"meshfu-far-t1" in b"".join(a.read())
    server.app.state.phost.disable("far", "tester")
    got = b"".join(a.read())
    assert b"t-x-d-d" in got and b'<link uid="meshfu-far-t1"' in got and server.get("/api/tak", headers=H).json()["things"] == []
    a.close()


def test_what_plugins_show_never_goes_to_an_outside_tak_server(server):
    """The plugins are SifuTAK's own: an outside TAK server MeshFu is connected to is sent nothing they show or say."""
    import threading
    srv = socket.socket(); srv.bind(("127.0.0.1", 0)); srv.listen(1); srv.settimeout(10)
    port, seen = srv.getsockname()[1], {"got": b""}

    def outside():
        conn, _ = srv.accept()
        conn.settimeout(15)
        try:
            while True:
                b = conn.recv(65536)
                if not b:
                    break
                seen["got"] += b
        except OSError:
            pass
        conn.close()

    th = threading.Thread(target=outside, daemon=True); th.start()
    ctx = ctx_for(server, "far", "tak:write")
    server.put("/api/tak", json={"relay": {"on": True, "host": "127.0.0.1", "port": port}}, headers=H)
    end = time.time() + 10
    while "Connected" not in server.get("/api/tak", headers=H).json()["note"]["relay"] and time.time() < end:
        time.sleep(0.1)
    assert "Connected" in server.get("/api/tak", headers=H).json()["note"]["relay"]
    ctx.tak_put("t1", name="Aircraft N123", lat=44.5, lon=-72.5, stale=3600)
    ctx.tak_say("a line from a plugin")
    ctx.tak_drop("t1")
    time.sleep(1.0)
    server.put("/api/tak", json={"relay": {"on": False}}, headers=H)
    th.join(10)
    srv.close()
    assert b"meshfu-far-t1" not in seen["got"] and b"a line from a plugin" not in seen["got"] and b"Aircraft N123" not in seen["got"]


def test_a_plugin_hears_the_devices_again_after_it_was_disabled_and_enabled(server):
    """Disabling a plugin does not drop its listener for good: its setup runs once, so it must hear again when enabled."""
    host, tak = server.app.state.phost, server.app.state.tak
    on = {"far"}
    tak.plugin_on = lambda pid: pid in on
    ctx = ctx_for(server, "far", "tak:read", "tak:write")
    heard = []
    ctx.on("tak", lambda radio, data: heard.append(data))
    a = Device(server.port)
    a.send(sa("ANDROID-a", "Alpha")); time.sleep(0.5); a.read()
    assert [h["what"] for h in heard] == ["report"]
    ctx.tak_put("t1", name="Thing", lat=1, lon=2, stale=3600)
    host.disable("far", "tester"); on.clear()                # as the Plugin manager does it
    assert b"t-x-d-d" in b"".join(a.read())                  # what it showed is gone from the device
    a.send(sa("ANDROID-a", "Alpha")); time.sleep(0.5)
    assert len(heard) == 1                                   # disabled: told nothing
    on.add("far")
    a.send(sa("ANDROID-a", "Alpha")); time.sleep(0.5)
    assert len(heard) == 2                                   # enabled again: the same listener hears
    a.close()
