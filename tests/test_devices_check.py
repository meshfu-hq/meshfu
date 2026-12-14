"""Devices check: what MeshFu can reach of the computer (serial ports, Bluetooth, the modem, GPS, printers, Docker,
SDR receivers), each with what to do; and the container's own network told from the computer's."""
import asyncio, json, os, socket, threading

from fastapi.testclient import TestClient

from meshfu.api.app import create_app
from meshfu.config import Config
from meshfu.services import devices as D
from meshfu.services import location as L

H = {"Authorization": "Bearer tok"}


def run(coro):
    return asyncio.run(coro)


def test_every_sentence_fills(tmp_path):
    for k, v in D.T.items():
        n = v.count("{")
        assert D.say(k, *["x"] * n) and "{" not in D.say(k, *["x"] * n), k


def test_own_network_from_interfaces(tmp_path, monkeypatch):
    head = "Inter-|   Receive\n face |bytes\n"
    own, shared = tmp_path / "own", tmp_path / "shared"
    own.write_text(head + "    lo: 0 0\n  eth0: 0 0\n  eth1: 0 0\n")
    shared.write_text(head + "    lo: 0 0\nenp3s0: 0 0\ndocker0: 0 0\n  wlan0: 0 0\n")
    monkeypatch.setattr(L, "in_container", lambda: True)
    assert L.own_network(str(own)) and not L.own_network(str(shared))
    monkeypatch.setattr(L, "in_container", lambda: False)
    assert not L.own_network(str(own))


def test_serial_ports_listed_not_opened(tmp_path):
    dev = tmp_path / "dev"
    (dev / "serial" / "by-id").mkdir(parents=True)
    for n in ("ttyUSB0", "ttyACM0", "ttyAMA0", "rfcomm0", "tty1", "sda"):
        (dev / n).write_text("")
    os.symlink(str(dev / "ttyUSB0"), str(dev / "serial" / "by-id" / "usb-Heltec_V3-if00"))
    radios = [{"label": "Base", "conn": "serial:" + str(dev / "serial" / "by-id" / "usb-Heltec_V3-if00"), "state": "connected"},
              {"label": "Spare", "conn": "serial:" + str(dev / "ttyACM0"), "state": "connecting"}]
    rows = D.serial_rows(radios, dev=str(dev))
    by = {r["name"]: r for r in rows}
    assert set(by) == {"usb-Heltec_V3-if00", "ttyACM0", "ttyAMA0", "rfcomm0"}        # serial devices only
    assert by["usb-Heltec_V3-if00"]["state"] == "ok" and "Base" in by["usb-Heltec_V3-if00"]["detail"]
    assert by["ttyACM0"]["state"] == "no" and "Spare" in by["ttyACM0"]["detail"]
    assert by["ttyAMA0"]["state"] == "info" and "Not opened" in by["ttyAMA0"]["detail"]
    (dev / "ttyACM1").write_text("")
    by = {r["name"]: r for r in D.serial_rows([{"label": "Far", "conn": "serial:" + str(dev / "ttyACM12"), "state": "connected"}], dev=str(dev))}
    assert by["ttyACM1"]["state"] == "info"                                   # a radio on ttyACM12 does not use ttyACM1


def test_no_serial_ports_in_a_container(tmp_path):
    (tmp_path / "dev").mkdir()
    r = D.serial_rows([], dev=str(tmp_path / "dev"), container=True)
    assert len(r) == 1 and r[0]["state"] == "info" and "device rules" in r[0]["fix"]
    (tmp_path / "dev" / "bus").mkdir()                                       # the computer's /dev is there: nothing plugged in
    assert D.serial_rows([], dev=str(tmp_path / "dev"), container=True)[0]["fix"] == D.T["no_ports_fix"]


def test_bluetooth(tmp_path):
    bus, sysfs = tmp_path / "bus", tmp_path / "bluetooth"
    assert run(D.bluetooth_rows(bus=str(bus), container=True, sysfs=str(sysfs)))[0] == D.row("bluetooth", "Bluetooth", "info", D.T["bt_no_hardware"])
    (sysfs / "hci0").mkdir(parents=True)
    bt = lambda **a: run(D.bluetooth_rows(bus=str(bus), sysfs=str(sysfs), **a))
    assert bt(container=True)[0]["fix"].startswith("Give the container the computer's message bus")
    bus.write_text("")

    async def down():
        return "org.freedesktop.DBus.Error.ServiceUnknown", {}

    async def denied():
        return "org.freedesktop.DBus.Error.AccessDenied", {}

    async def adapters():
        return None, {"/org/bluez/hci0": {"org.bluez.Adapter1": {"Name": "box", "Address": "AA:BB", "Powered": True}},
                      "/org/bluez/hci1": {"org.bluez.Adapter1": {"Name": "usb", "Address": "CC:DD", "Powered": False}}}

    async def none():
        return None, {}
    assert "not running" in bt(query=down)[0]["detail"]
    assert "refused" in bt(query=denied)[0]["detail"]
    assert "no Bluetooth adapter it can use" in bt(query=none)[0]["detail"]
    got = bt(query=adapters)
    assert [(r["name"], r["state"]) for r in got] == [("box (AA:BB)", "ok"), ("usb (CC:DD)", "no")]


def fake_mmcli(answers):
    async def runner(cmd, timeout=10):
        for key, value in answers.items():
            if " ".join(cmd[1:]).startswith(key):
                return value
        return 1, "", "error: unexpected"
    return runner


MODEM = json.dumps({"modem": {"generic": {"manufacturer": "Dell", "model": "DW5821e", "state": "registered"}}})
FIX = json.dumps({"modem": {"location": {"gps": {"latitude": "44.2", "longitude": "-72.5"}}}})
CELL = json.dumps({"modem": {"location": {"3gpp": {"mcc": "310", "mnc": "410", "cid": "1"}, "gps": {}}}})


def test_modem(tmp_path):
    bus = tmp_path / "bus"
    assert run(D.modem_rows(mmcli="/bin/true", bus=str(bus), container=True, root=True))[0]["fix"] == D.T["no_bus_fix_c"]
    assert run(D.modem_rows(mmcli="/bin/true", bus=str(bus), container=True, root=False))[0]["fix"] == D.T["no_bus_fix_mm_c"]
    bus.write_text("")
    m = lambda **a: run(D.modem_rows(mmcli="/bin/true", bus=str(bus), **a))
    assert m(runner=fake_mmcli({"-L": (0, '{"modem-list": []}', "")}))[0]["detail"] == D.T["mm_none"]
    assert m(runner=fake_mmcli({"-L": (1, "", "error: couldn't find the ModemManager process in the bus")}))[0]["detail"] == D.T["mm_down"]
    denied = m(container=True, runner=fake_mmcli({"-L": (1, "", "GDBus.Error:org.freedesktop.ModemManager1.Error.Core.Unauthorized: Not authorized")}))
    assert denied[0]["detail"] == D.T["mm_denied"] and "as root" in denied[0]["fix"]
    base = {"-L": (0, '{"modem-list": ["/org/freedesktop/ModemManager1/Modem/0"]}', ""), "-m 0 -J": (0, MODEM, "")}
    got = m(runner=fake_mmcli(base))
    assert got == [D.row("modem", "Dell DW5821e", "ok", "State: registered.")]
    got = m(position=True, runner=fake_mmcli(dict(base, **{"-m 0 --location-get": (0, FIX, "")})))
    assert got[0]["state"] == "ok" and got[0]["detail"] == D.say("mm_modem_fix", "registered")
    got = m(position=True, runner=fake_mmcli(dict(base, **{"-m 0 --location-get": (0, CELL, "")})))
    assert got[0]["detail"] == D.say("mm_modem_nofix", "registered")
    got = m(position=True, container=True, runner=fake_mmcli(dict(base, **{"-m 0 --location-get": (1, "", "error: not authorized")})))
    assert got[0]["state"] == "no" and got[0]["detail"] == D.T["mm_loc_denied"] and got[0]["fix"] == D.T["mm_loc_denied_fix"]


def gpsd_stub(devices):
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(2)

    def serve():
        while True:
            try:
                c, _ = srv.accept()
            except OSError:
                return
            c.sendall(b'{"class":"VERSION","release":"3.25"}\n')
            c.recv(100)
            c.sendall(json.dumps({"class": "DEVICES", "devices": [{"path": p} for p in devices]}).encode() + b"\n")
            c.close()
    threading.Thread(target=serve, daemon=True).start()
    return srv


def test_gps(tmp_path):
    srv = gpsd_stub(["/dev/ttyACM0", "udp://127.0.0.1:29470"])
    try:
        addr = "127.0.0.1:%d" % srv.getsockname()[1]
        got = run(D.gps_rows({"gpsd": {"on": True, "addr": addr}}))
        assert got[0]["state"] == "ok" and "3.25" in got[0]["detail"] and "/dev/ttyACM0, udp://127.0.0.1:29470" in got[0]["detail"]
    finally:
        srv.close()
    empty = gpsd_stub([])
    try:
        got = run(D.gps_rows({"gpsd": {"on": True, "addr": "127.0.0.1:%d" % empty.getsockname()[1]}}))
        assert got[0]["state"] == "no" and got[0]["fix"] == D.T["gps_ok_none_fix"]
    finally:
        empty.close()
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    closed = s.getsockname()[1]
    s.close()
    away = run(D.gps_rows({"gpsd": {"on": True, "addr": "127.0.0.1:%d" % closed}}, container=True, own_net=True, computer=[]))[0]
    assert away["state"] == "no" and away["fix"] == D.T["gps_no_fix_c"]
    shared = run(D.gps_rows({"gpsd": {"on": True, "addr": "127.0.0.1:%d" % closed}}, container=True, own_net=False))[0]
    assert shared["fix"] == D.T["gps_no_fix"]                                  # on the computer's network 127.0.0.1 is the computer
    assert run(D.gps_rows({"gpsd": {"on": False, "addr": "127.0.0.1:2947"}}))[0]["detail"] == D.T["gps_off"]
    nmea = run(D.gps_rows({"gpsd": {"on": False}, "nmea": {"on": True, "addr": "/dev/ttyNOPE"}}, container=True))
    assert nmea[1]["state"] == "no" and "/dev/ttyNOPE" in nmea[1]["detail"]


def test_gps_at_the_computers_own_address():
    """In a container on a network of its own, Location reads 127.0.0.1's port on the computer itself; the check takes
    the same way, so it does not call unreachable what Location is reading (seen on a real machine)."""
    srv = gpsd_stub(["/dev/ttyACM0"])
    try:
        port = srv.getsockname()[1]
        got = run(D.gps_rows({"gpsd": {"on": True, "addr": "[::1]:%d" % port}}, container=True, own_net=True, computer=["127.0.0.1"]))[0]
        assert got["state"] == "ok" and got["detail"] == D.T["gps_ok_via"].format("3.25", "/dev/ttyACM0", "127.0.0.1:%d" % port)
        plain = run(D.gps_rows({"gpsd": {"on": True, "addr": "[::1]:%d" % port}}, container=True, own_net=False, computer=["127.0.0.1"]))[0]
        assert plain["state"] == "no"                  # on the computer's own network there is no other address to try
    finally:
        srv.close()


def test_gps_address_that_takes_the_connection_and_says_nothing():
    """gpsd serves only the first two network addresses systemd hands it: a third takes connections and never answers
    (seen with gpsd 3.25). The check says so instead of "can't reach"."""
    quiet = socket.socket()
    quiet.bind(("127.0.0.1", 0))
    quiet.listen(1)
    try:
        got = run(D.gps_rows({"gpsd": {"on": True, "addr": "127.0.0.1:%d" % quiet.getsockname()[1]}}))[0]
        assert got["state"] == "no" and got["fix"] == D.T["gps_silent_fix"] and "says nothing" in got["detail"]
    finally:
        quiet.close()


def test_print_socket_that_went_dead(tmp_path, monkeypatch):
    """A CUPS socket file handed into the container by itself is the old one after CUPS restarts on the computer
    (seen on a real machine: the printers were gone until MeshFu's own restart)."""
    monkeypatch.setattr(D.shutil, "which", lambda n: "/usr/bin/" + n)
    path = str(tmp_path / "cups.sock")
    old = socket.socket(socket.AF_UNIX)
    old.bind(path)
    old.close()                                        # the file stays, nothing listens behind it
    assert D.stale_socket(path) and not D.stale_socket(str(tmp_path / "none.sock"))
    down = lambda cmd, timeout=10: _done(1, "", "lpstat: Bad file descriptor")
    assert run(D.printer_rows(container=True, runner=down, sock=path))[0]["fix"] == D.T["lp_stale_fix"]
    assert run(D.printer_rows(container=True, runner=down, sock=str(tmp_path / "none.sock")))[0]["fix"] == D.T["lp_down_fix_c"]
    live = socket.socket(socket.AF_UNIX)
    live.bind(str(tmp_path / "live.sock"))
    live.listen(1)
    try:
        assert not D.stale_socket(str(tmp_path / "live.sock"))
    finally:
        live.close()


def test_printers_and_docker(monkeypatch):
    monkeypatch.setattr(D.shutil, "which", lambda n: "/usr/bin/" + n)
    def p(running, names):
        async def runner(cmd, timeout=10):
            return (0, running, "") if cmd[1] == "-r" else (0, names, "")
        return run(D.printer_rows(container=True, runner=runner))
    assert [r["name"] for r in p("scheduler is running\n", "Brother\nLabels\n")] == ["Brother", "Labels"]
    assert p("scheduler is running\n", "")[0]["detail"] == D.T["lp_none"]
    assert p("scheduler is not running\n", "")[0]["fix"] == D.T["lp_down_fix_c"]           # lpstat -e says nothing then
    assert run(D.printer_rows(container=True, own_net=False, runner=lambda cmd, timeout=10: _done(0, "scheduler is not running", "")))[0]["fix"] == D.T["lp_down_fix_hostnet"]
    d = lambda rc, out, err: run(D.docker_rows(runner=lambda cmd, timeout=10: _done(rc, out, err)))
    assert d(0, "29.1.2\n", "")[0]["detail"] == D.T["dk_ok"].format("29.1.2")
    assert d(1, "", "permission denied while trying to connect to the Docker daemon socket")[0]["state"] == "no"


async def _done(rc, out, err):
    return rc, out, err


def test_sdr_seen(tmp_path):
    for n, ids in (("1-2", ("0bda", "2838")), ("1-3", ("1a86", "55d4"))):
        (tmp_path / n).mkdir()
        (tmp_path / n / "idVendor").write_text(ids[0] + "\n")
        (tmp_path / n / "idProduct").write_text(ids[1] + "\n")
    got = D.sdr_rows(str(tmp_path))
    assert [r["name"] for r in got] == ["RTL-SDR (RTL2832U)"] and "cannot open" in got[0]["detail"] and "plugdev" in got[0]["fix"]
    # one MeshFu may open: the radios that run their decoder here can use it
    (tmp_path / "1-2" / "busnum").write_text("1\n"); (tmp_path / "1-2" / "devnum").write_text("5\n")
    node = tmp_path / "bus" / "001"; node.mkdir(parents=True); (node / "005").write_text("")
    got = D.sdr_rows(str(tmp_path), dev=str(tmp_path / "bus"), container=True)
    assert got[0]["state"] == "ok" and "can open it" in got[0]["detail"]
    (node / "005").chmod(0o400)
    got = D.sdr_rows(str(tmp_path), dev=str(tmp_path / "bus"), container=True)
    assert got[0]["state"] == "info" and "compose.sdr.yaml" in got[0]["fix"]
    (tmp_path / "1-4").mkdir(); (tmp_path / "1-4" / "idVendor").write_text("1d50\n"); (tmp_path / "1-4" / "idProduct").write_text("6089\n")
    assert [r["detail"] for r in D.sdr_rows(str(tmp_path)) if r["name"] == "HackRF One"][0].startswith("Seen on USB. MeshFu reads SDR receivers through a decoder")


def test_route(tmp_path):
    with TestClient(create_app(Config(data_dir=str(tmp_path), demo=True, token="tok"))) as c:
        assert c.get("/api/devices-check").status_code == 401
        r = c.get("/api/devices-check", headers=H).json()
        kinds = {x["kind"] for x in r["rows"]}
        assert {"bluetooth", "modem", "gps", "printer", "docker"} <= kinds and r["container"] in (True, False)
        assert set(r["about"]) == {"container", "own_network", "user", "groups", "root", "bus", "serial"}
        assert all(x["state"] in ("ok", "no", "info") for x in r["rows"])


def test_only_what_is_used_is_out_of_reach():
    rows = [D.row("bluetooth", "Bluetooth", "no", "x"), D.row("bluetooth", "hci1", "ok", "y")]
    assert D.unless_used(rows, True) == rows
    assert [r["state"] for r in D.unless_used(rows, False)] == ["info", "ok"]
