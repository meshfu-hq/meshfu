"""Reaching services on the computer itself from a container on a network of its own: the relay (meshfu.hostrelay) and
the GPS source's own try at the computer's address. Stand-ins on this machine's loopback addresses: 127.0.0.1 plays
the container, 127.0.0.2 the computer."""
import asyncio, json, socket, threading, time

import pytest
from fastapi.testclient import TestClient
from meshfu.api.app import create_app
from meshfu.config import Config
from meshfu import hostrelay as R
from meshfu.services import location as L

H = {"Authorization": "Bearer tok"}
TPV = json.dumps({"class": "TPV", "mode": 3, "lat": 44.26, "lon": -72.58, "altMSL": 180.0}) + "\n"


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def gps(address, port):
    """A stand-in gpsd at one address: greets, then says where it is, to each caller."""
    srv = socket.socket()
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind((address, port))
    srv.listen(4)

    def run():
        while True:
            try:
                c = srv.accept()[0]
            except OSError:
                return
            try:
                c.sendall(b'{"class":"VERSION","release":"3.25"}\n' + TPV.encode())
                c.settimeout(20)                       # as gpsd: the connection stays open until the caller goes
                while c.recv(200):
                    pass
            except OSError:
                pass
            finally:
                c.close()
    threading.Thread(target=run, daemon=True).start()
    return srv


def test_relay_settings_are_checked():
    assert R.settings(["172.23.0.1", "2947", "8001", "2947"], {}) == ("172.23.0.1", [2947, 8001])
    assert R.settings([], {"MESHFU_RELAY_LISTEN": "172.23.0.1", "MESHFU_RELAY_PORTS": "2947, 8001"}) == ("172.23.0.1", [2947, 8001])
    for argv, why in ((["8.8.8.8", "2947"], "not a private"), (["0.0.0.0", "2947"], "not a private"), (["127.0.0.1", "2947"], "not a private"),
                      (["the gateway", "2947"], "address"), (["172.23.0.1"], "at least one port"), (["172.23.0.1", "gps"], "number"), (["172.23.0.1", "70000"], "number")):
        with pytest.raises(ValueError, match=why):
            R.settings(argv, {})


def test_the_relay_passes_a_port_on_to_the_computers_own_address():
    port = free_port()
    real = gps("127.0.0.1", port)                      # the service, on the computer's 127.0.0.1 only

    async def go():
        started = asyncio.Event()
        task = asyncio.create_task(R.serve("127.0.0.2", [port], started=started))     # the relay, on "the container network's address"
        await asyncio.wait_for(started.wait(), 5)
        r, w = await asyncio.open_connection("127.0.0.2", port)
        first, second = await r.readline(), await r.readline()
        w.write(b'?WATCH={"enable":true}\n')
        await w.drain()
        w.close()
        real.close()                                   # the service stops: a caller is let go, not left waiting
        r2, w2 = await asyncio.open_connection("127.0.0.2", port)
        gone = await asyncio.wait_for(r2.read(10), 5)
        task.cancel()
        return first, second, gone
    first, second, gone = asyncio.run(go())
    assert json.loads(first)["class"] == "VERSION" and json.loads(second)["lat"] == 44.26 and gone == b""


def test_the_computers_addresses_from_inside_a_container(tmp_path):
    route = tmp_path / "route"
    route.write_text("Iface\tDestination\tGateway \tFlags\tRefCnt\tUse\tMetric\tMask\t\tMTU\tWindow\tIRTT\n"
                     "eth0\t00000000\t010017AC\t0003\t0\t0\t0\t00000000\t0\t0\t0\n"
                     "eth0\t000017AC\t00000000\t0001\t0\t0\t0\t0000FFFF\t0\t0\t0\n")

    def none(*a):
        raise OSError("no such name")
    assert L.the_computer(str(route), resolve=none) == ["172.23.0.1"]
    named = lambda *a: [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("192.168.65.254", 0))]
    assert L.the_computer(str(route), resolve=named) == ["192.168.65.254", "172.23.0.1"]
    assert L.the_computer(str(tmp_path / "missing"), resolve=none) == []


def test_the_gps_source_tries_the_computer_when_127_0_0_1_is_the_container(tmp_path, monkeypatch):
    """In a container on a network of its own, gpsd at the default 127.0.0.1:2947 is the container itself: MeshFu
    tries the same port on the computer and says which address it used. Outside such a container it does not."""
    port = free_port()
    there = gps("127.0.0.2", port)                     # gpsd (or the relay) on the computer's address; nothing at 127.0.0.1
    monkeypatch.setattr(L, "the_computer", lambda *a, **k: ["127.0.0.2"])
    try:
        monkeypatch.setattr(L, "own_network", lambda *a, **k: True)
        with TestClient(create_app(Config(data_dir=str(tmp_path / "a"), demo=True, token="tok"))) as c:
            c.put("/api/location", json={"gpsd": {"on": True, "addr": "127.0.0.1:%d" % port}, "order": ["gpsd"]}, headers=H)
            for _ in range(100):
                v = c.get("/api/location", headers=H).json()
                if v["fix"]:
                    break
                time.sleep(0.1)
            src = next(s for s in v["sources"] if s["kind"] == "gpsd")
            assert v["fix"] and v["fix"]["source"] == "gpsd" and abs(v["fix"]["lat"] - 44.26) < 1e-6, v
            assert "through the computer's address 127.0.0.2" in (c.app.state.location.notes.get("gpsd") or ""), src
        monkeypatch.setattr(L, "own_network", lambda *a, **k: False)                 # on the computer's own network: no such try
        with TestClient(create_app(Config(data_dir=str(tmp_path / "b"), demo=True, token="tok"))) as c:
            c.put("/api/location", json={"gpsd": {"on": True, "addr": "127.0.0.1:%d" % port}, "order": ["gpsd"]}, headers=H)
            time.sleep(1.5)
            assert c.get("/api/location", headers=H).json()["fix"] is None
            assert (c.app.state.location.notes.get("gpsd") or "").startswith("Can't reach 127.0.0.1")
    finally:
        there.close()
