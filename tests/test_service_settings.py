"""The other services MeshFu uses (map tiles, route engine, map print service) set in the page with the start-up
values as defaults and Reset to go back; and the network check: addresses, the way out, and radios and services
that answer or not, with why."""
import http.server, os, socket, threading

import pytest
from fastapi.testclient import TestClient

from meshfu.api.app import create_app
from meshfu.config import Config
from meshfu.services import netcheck as N

H = {"Authorization": "Bearer tok"}


@pytest.fixture
def web():
    class Q(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(404 if self.path == "/" else 200)
            self.end_headers()
            self.wfile.write(b"x")

        def log_message(self, *a):
            pass
    srv = http.server.HTTPServer(("127.0.0.1", 0), Q)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield "http://127.0.0.1:%d" % srv.server_address[1]
    srv.shutdown()


def closed_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def test_defaults_set_test_reset(tmp_path, web):
    with TestClient(create_app(Config(data_dir=str(tmp_path), demo=True, token="tok", router=web + "/", printer=""))) as c:
        v = c.get("/api/services", headers=H).json()
        assert v["router"]["source"] == "startup" and v["router"]["value"].rstrip("/") == web == v["router"]["startup"].rstrip("/")
        assert v["printer"]["source"] == "none" and v["tiles"]["source"] == "none"
        t = c.post("/api/services/router/test", json={}, headers=H).json()
        assert t["ok"] and t["status"] == 404 and t["ms"] is not None                 # any answer means it is there
        bad = c.post("/api/services/printer/test", json={"value": "http://127.0.0.1:%d" % closed_port()}, headers=H).json()
        assert not bad["ok"] and bad["why"]
        assert c.post("/api/services/printer/test", json={}, headers=H).json()["why"] == "No address is set."
        # set here: in force at once, also for the page's map
        tiles = web + "/t/{z}/{x}/{y}.png"
        v = c.put("/api/services/tiles", json={"value": tiles, "attribution": "  Test  maps "}, headers=H).json()
        assert v["tiles"]["source"] == "here" and v["tiles"]["attribution"] == "Test maps"
        assert c.get("/api/config").json()["tiles"] == "/api/layers/server/{z}/{x}/{y}"
        assert c.get("/api/layers/server/1/0/0", headers=H).status_code == 200
        assert c.post("/api/services/tiles/test", json={}, headers=H).json()["status"] == 200
        # an empty value switches a start-up service off; Reset brings it back
        assert c.put("/api/services/router", json={"value": ""}, headers=H).json()["router"]["source"] == "here"
        assert c.get("/api/services", headers=H).json()["router"]["value"] == ""
        assert c.delete("/api/services/router", headers=H).json()["router"]["source"] == "startup"
        # refused: not http, a tile address without its places, an unknown service
        assert c.put("/api/services/printer", json={"value": "ftp://x"}, headers=H).status_code == 400
        assert c.put("/api/services/tiles", json={"value": web + "/t.png"}, headers=H).status_code == 400
        assert c.put("/api/services/nope", json={"value": web}, headers=H).status_code == 404
        v = c.delete("/api/services", headers=H).json()
        assert v["tiles"]["source"] == "none" and v["router"]["value"].rstrip("/") == web
        log = [a["detail"] for a in c.get("/api/audit", headers=H).json() if a["what"] == "service settings"]
        assert any("tiles set to" in d for d in log) and any("all back to the defaults" in d for d in log)
    # kept across a restart
    with TestClient(create_app(Config(data_dir=str(tmp_path), demo=True, token="tok", router=web))) as c:
        c.put("/api/services/printer", json={"value": web + "/print/"}, headers=H)
    with TestClient(create_app(Config(data_dir=str(tmp_path), demo=True, token="tok", router=web))) as c:
        assert c.get("/api/services", headers=H).json()["printer"] == {"title": "Map print service", "value": web + "/print", "startup": "", "source": "here",
                                                                 "builtin": {"text": "Plan and print makes the map sheets itself.", "value": ""}}


def test_admin_only(tmp_path):
    with TestClient(create_app(Config(data_dir=str(tmp_path), demo=True, token="tok"))) as c:
        assert c.get("/api/services").status_code == 401
        assert c.get("/api/network-check").status_code == 401


def test_network_check(tmp_path, web):
    listening = socket.socket()
    listening.bind(("127.0.0.1", 0))
    listening.listen(1)
    up, down = listening.getsockname()[1], closed_port()
    try:
        with TestClient(create_app(Config(data_dir=str(tmp_path), demo=True, token="tok", router=web))) as c:
            for conn, label in (("tcp:127.0.0.1:%d" % up, "Up"), ("tcp:127.0.0.1:%d" % down, "Down")):
                c.post("/api/radios", json={"protocol": "demo", "conn": conn, "label": label}, headers=H)
            r = c.get("/api/network-check", headers=H).json()
            got = {x["label"]: x for x in r["radios"]}
            assert got["Up"]["ok"] and got["Up"]["source"] == "127.0.0.1" and got["Up"]["port"] == up
            assert not got["Down"]["ok"] and got["Down"]["why"] == "Nothing answers at that address and port."
            assert [s["name"] for s in r["services"]] == ["router"] and r["services"][0]["ok"]
            assert "default" in r and isinstance(r["addresses"], list) and r["container"] in (True, False)
    finally:
        listening.close()


def test_reading_proc_and_radio_addresses(tmp_path):
    route = tmp_path / "route"
    route.write_text("Iface\tDestination\tGateway \tFlags\tRefCnt\tUse\tMetric\tMask\t\tMTU\tWindow\tIRTT\n"
                     "eth0\t00000000\t01001BAC\t0003\t0\t0\t0\t00000000\t0\t0\t0\n"
                     "eth1\t000017AC\t00000000\t0001\t0\t0\t0\t0000FFFF\t0\t0\t0\n"
                     "eth0\t00001BAC\t00000000\t0001\t0\t0\t0\t0000FFFF\t0\t0\t0\n")
    t = N.routes(str(route))
    assert t[0] == {"iface": "eth0", "dest": "0.0.0.0", "mask": "0.0.0.0", "gateway": "172.27.0.1", "default": True}
    assert N.iface_of("172.23.0.2", t) == "eth1" and N.iface_of("172.27.0.6", t) == "eth0"
    trie = tmp_path / "trie"
    trie.write_text("Main:\n  +-- 0.0.0.0/0 3 0 5\n     |-- 172.23.0.2\n        /32 host LOCAL\n     |-- 127.0.0.1\n        /32 host LOCAL\n")
    assert N.addresses(str(trie)) == ["172.23.0.2"]
    assert N.target_of("meshtastic", "tcp:192.0.2.10:14403") == ("192.0.2.10", 14403)
    assert N.target_of("reticulum", "rns:192.0.2.10:14242") == ("192.0.2.10", 14242)
    assert N.target_of("aprs", "aprs:is:rotate.aprs2.net:14580") == ("rotate.aprs2.net", 14580)
    assert N.target_of("meshtastic", "serial:/dev/ttyUSB0") is None and N.target_of("meshcom", "meshcom:udp:1799") is None
    assert N.target_of("meshtastic-mqtt", "mqtt:broker.example.org") == ("broker.example.org", 1883)


def test_network_check_tries_no_outside_host_while_dark(monkeypatch):
    tried = []
    monkeypatch.setattr(N, "probe", lambda host, port, timeout=3.0: tried.append(host) or {"ok": True, "ms": 1, "why": "", "source": "127.0.0.1"})
    monkeypatch.setattr(N, "is_local", lambda host: host in ("127.0.0.1", "10.0.0.5"))
    radios = [{"id": "a", "protocol": "meshtastic", "conn": "tcp:10.0.0.5:4403"}, {"id": "b", "protocol": "meshtastic-mqtt", "conn": "mqtt:mqtt.example.org"}]
    services = {"tiles": {"title": "Map tiles", "value": "https://tile.example.org/{z}/{x}/{y}.png"}, "router": {"title": "Route engine", "value": "http://127.0.0.1:17777"}}
    r = N.network_check(radios, services, dark=True)
    assert tried == ["10.0.0.5", "127.0.0.1"]
    got = {x["id"]: x for x in r["radios"]}
    assert got["a"]["ok"] and got["a"]["tried"] and not got["b"]["tried"] and "dark" in got["b"]["why"]
    assert [s["tried"] for s in r["services"]] == [False, True]
    tried.clear()
    N.network_check(radios, services)
    assert len(tried) == 4
