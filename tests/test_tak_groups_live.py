"""Groups and roles inside the running server (services/tak_groups.py wired into tak.py): stand-in TAK devices see
each other only through a group they share, a role decides what each may send, and a newcomer is given only what it
may see. The store's own rules are proven in tests/test_tak_groups.py; this is the wiring."""
import time
import pytest
from fastapi.testclient import TestClient
from meshfu.api.app import create_app
from meshfu.config import Config
from test_tak_files import free_port, H
from test_tak_server import Device, sa, chat, marker


@pytest.fixture
def server(tmp_path):
    port = free_port()
    with TestClient(create_app(Config(data_dir=str(tmp_path), demo=True, token="tok"))) as c:
        c.put("/api/plugins/takdevices", json={"enabled": True}, headers=H)
        c.put("/api/tak", json={"files": {"on": False}, "serve": {"on": True, "port": port}}, headers=H)
        c.port = port
        yield c
        c.put("/api/tak", json={"serve": {"on": False}}, headers=H)


def joined(port, uid, name):
    d = Device(port)
    d.send(sa(uid, name))
    return d


def test_devices_see_each_other_through_a_group_they_share(server):
    g = server.app.state.tak.groups
    search = g.add_group("Search")["id"]
    medical = g.add_group("Medical")["id"]
    g.set_member(search, "uid:ANDROID-a", "both")
    g.set_member(search, "uid:ANDROID-c", "both")
    g.set_member(medical, "uid:ANDROID-b", "both")
    g.set_member(medical, "uid:ANDROID-c", "in")                 # c hears Medical, but does not post to it
    a, b, c = joined(server.port, "ANDROID-a", "Alpha"), joined(server.port, "ANDROID-b", "Bravo"), joined(server.port, "ANDROID-c", "Charlie")
    time.sleep(0.8)
    got = {n: b"".join(d.read()) for n, d in (("a", a), ("b", b), ("c", c))}
    assert b'uid="ANDROID-c"' in got["a"] and b'uid="ANDROID-b"' not in got["a"]          # a: the newest report of c only (Search)
    assert b'uid="ANDROID-a"' not in got["b"] and b'uid="ANDROID-c"' not in got["b"]      # b: c is in Medical only to hear
    assert b'uid="ANDROID-a"' in got["c"] and b'uid="ANDROID-b"' in got["c"]
    a.send(marker("pin-a", "Trailhead"))
    b.send(marker("pin-b", "Aid station"))
    time.sleep(0.6)
    got = {n: b"".join(d.read()) for n, d in (("a", a), ("b", b), ("c", c))}
    assert b"pin-a" in got["c"] and b"pin-a" not in got["b"]
    assert b"pin-b" in got["c"] and b"pin-b" not in got["a"]
    # addressed to a group: its members only, and only from a member that may post to it
    c.send(marker("pin-c", "Cache").replace(b"</detail>", b'<marti><dest group="Medical"/></marti></detail>'))
    a.send(marker("pin-x", "Sneak").replace(b"</detail>", b'<marti><dest group="Medical"/></marti></detail>'))
    time.sleep(0.6)
    got = {n: b"".join(d.read()) for n, d in (("a", a), ("b", b), ("c", c))}
    assert b"pin-c" not in got["b"]                              # c only hears Medical: it may not post to it
    assert b"pin-x" not in got["b"] and b"pin-x" not in got["c"]  # a is not in Medical at all
    for d in (a, b, c):
        d.close()


def test_a_role_decides_what_a_member_may_send(server):
    g = server.app.state.tak.groups
    quiet = g.add_role("Observer", {"receive": True, "send": True, "chat": False})["id"]
    team = g.add_group("Team")["id"]
    g.set_member(team, "uid:ANDROID-a", "both", quiet, confirm_custom=True)
    g.set_member(team, "uid:ANDROID-b", "both")
    a, b = joined(server.port, "ANDROID-a", "Alpha"), joined(server.port, "ANDROID-b", "Bravo")
    time.sleep(0.6)
    a.read(); b.read()
    a.send(chat("ANDROID-a", "Alpha", "only watching"))
    a.send(marker("pin-a", "Seen here"))
    time.sleep(0.6)
    got = b"".join(b.read())
    assert b"only watching" not in got and b"pin-a" in got       # its role sends markers but not chat
    v = server.get("/api/tak", headers=H).json()
    row = next(c for c in v["clients"] if c["uid"] == "ANDROID-a")
    assert row["groups"] == [team] and row["listed"] is True
    a.close(); b.close()


def test_with_unlisted_devices_left_out_a_stranger_hears_nothing(server):
    g = server.app.state.tak.groups
    team = g.add_group("Team")["id"]
    g.set_member(team, "uid:ANDROID-a", "both")
    g.set_unlisted(False)
    a, x = joined(server.port, "ANDROID-a", "Alpha"), joined(server.port, "ANDROID-x", "Stranger")
    time.sleep(0.6)
    assert b'uid="ANDROID-a"' not in b"".join(x.read())
    x.send(marker("pin-x", "Hello"))
    a.send(marker("pin-a", "Team pin"))
    time.sleep(0.6)
    assert b"pin-x" not in b"".join(a.read()) and b"pin-a" not in b"".join(x.read())
    a.close(); x.close()
