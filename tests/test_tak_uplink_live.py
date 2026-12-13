"""The uplink inside the running server (services/tak_uplink.py wired into tak.py): MeshFu keeps serving its own TAK
devices while connected to an outside TAK server (a stand-in here), and what passes each way is what the gates and
groups allow: a device's position goes up only when that gate is on and the device is in a group chosen for up; what
comes down goes to the members of the group chosen for down; an echo of what went up is not taken again."""
import socket, threading, time
import pytest
from fastapi.testclient import TestClient
from meshfu.api.app import create_app
from meshfu.config import Config
from test_tak_files import free_port, H
from test_tak_server import Device, sa, chat, marker


class Outside:
    """A stand-in outside TAK server: takes one connection, keeps what arrives, and sends what the test gives it."""
    def __init__(self):
        self.srv = socket.socket(); self.srv.bind(("127.0.0.1", 0)); self.srv.listen(1); self.srv.settimeout(15)
        self.port, self.got, self.conn = self.srv.getsockname()[1], b"", None
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        try:
            self.conn, _ = self.srv.accept()
            self.conn.settimeout(30)
            while True:
                b = self.conn.recv(65536)
                if not b:
                    break
                self.got += b
        except OSError:
            pass

    def send(self, xml):
        self.conn.sendall(xml)

    def close(self):
        for s in (self.conn, self.srv):
            try:
                s and s.close()
            except OSError:
                pass


@pytest.fixture
def server(tmp_path):
    port = free_port()
    with TestClient(create_app(Config(data_dir=str(tmp_path), demo=True, token="tok"))) as c:
        c.put("/api/plugins/takdevices", json={"enabled": True}, headers=H)
        c.put("/api/tak", json={"files": {"on": False}, "serve": {"on": True, "port": port}}, headers=H)
        c.port = port
        yield c
        c.put("/api/tak", json={"serve": {"on": False}, "relay": {"on": False}}, headers=H)


def test_both_run_and_the_gates_decide_what_passes(server):
    g = server.app.state.tak.groups
    search = g.add_group("Search")["id"]
    base = g.add_group("Base")["id"]
    g.set_member(search, "uid:ANDROID-a", "both")
    g.set_member(base, "uid:ANDROID-b", "both")
    out = Outside()
    v = server.put("/api/tak", json={"relay": {"on": True, "host": "127.0.0.1", "port": out.port}}, headers=H).json()
    assert v["paused"] is False
    end = time.time() + 10
    while "Connected" not in server.get("/api/tak", headers=H).json()["note"]["relay"] and time.time() < end:
        time.sleep(0.1)
    a, b = Device(server.port), Device(server.port)
    a.send(sa("ANDROID-a", "Alpha")); b.send(sa("ANDROID-b", "Bravo"))
    time.sleep(0.8)
    assert b'uid="ANDROID-a"' not in out.got                     # every gate for devices is off at first
    # up: positions of the Search group only
    r = server.put("/api/tak", json={"uplink": {"up": {"positions": True, "groups": [search]}, "down": {"positions": True, "markers": True, "group": base}}}, headers=H)
    assert r.status_code == 200 and r.json()["uplink"]["up"]["groups"] == [search] and r.json()["uplink_says"]
    a.send(sa("ANDROID-a", "Alpha", lat=47.2)); b.send(sa("ANDROID-b", "Bravo", lat=47.3))
    a.send(chat("ANDROID-a", "Alpha", "not for outside"))
    time.sleep(0.8)
    assert b'uid="ANDROID-a"' in out.got and b'uid="ANDROID-b"' not in out.got and b"not for outside" not in out.got
    # down: a unit of the outside server reaches the Base group (b), not a (Search)
    a.read(); b.read()
    out.send(marker("far-1", "Outside unit", kind="a-f-G-U-C"))
    time.sleep(0.8)
    assert b"far-1" in b"".join(b.read()) and b"far-1" not in b"".join(a.read())
    # the outside server echoes a's report back: it is not taken again, nor delivered here
    echo = out.got[out.got.index(b'<event'):]
    first = echo[:echo.index(b"</event>") + len(b"</event>")]
    if b'uid="ANDROID-a"' in first:
        out.send(first)
        time.sleep(0.6)
        assert b'uid="ANDROID-a"' not in b"".join(b.read())
    server.put("/api/tak", json={"relay": {"on": False}}, headers=H)
    a.close(); b.close(); out.close()


def test_a_bad_uplink_setting_is_refused_in_words(server):
    r = server.put("/api/tak", json={"uplink": {"up": {"positions": "yes"}}}, headers=H)
    assert r.status_code == 400 and r.json()["detail"].endswith(".")
    r = server.put("/api/tak", json={"uplink": {"down": {"group": "no-such-group"}}}, headers=H)
    assert r.status_code == 400
