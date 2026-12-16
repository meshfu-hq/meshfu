"""The Resources figures: /proc parsing, plugin processes (with what they start), ports and network counters."""
import os, socket, subprocess, sys, time

from meshfu.services import sysstats as S

TCP = """  sl  local_address rem_address   st tx_queue rx_queue tr tm->when retrnsmt   uid  timeout inode
   0: 0100007F:1F90 00000000:0000 0A 00000000:00000000 00:00000000 00000000  1000        0 111 1 0000000000000000 100 0 0 10 0
   1: 0100007F:1F90 0100007F:C350 01 00000000:00000000 00:00000000 00000000  1000        0 112 1 0000000000000000 20 4 30 10 -1
   2: 0100007F:C350 0100007F:1F90 01 00000000:00000000 00:00000000 00000000  1000        0 113 1 0000000000000000 20 4 30 10 -1
   3: 0100007F:D000 08080808:01BB 01 00000000:00000000 00:00000000 00000000  1000        0 114 1 0000000000000000 20 4 30 10 -1
"""
TCP6 = """  sl  local_address                         remote_address                        st tx_queue rx_queue tr tm->when retrnsmt   uid  timeout inode
   0: 00000000000000000000000000000000:0050 00000000000000000000000000000000:0000 0A 00000000:00000000 00:00000000 00000000     0        0 121 1 0000000000000000 100 0 0 10 0
   1: 0000000000000000FFFF00000100007F:0050 0000000000000000FFFF00000200007F:D431 01 00000000:00000000 00:00000000 00000000     0        0 122 1 0000000000000000 20 4 30 10 -1
"""
UDP = """   sl  local_address rem_address   st tx_queue rx_queue tr tm->when retrnsmt   uid  timeout inode ref pointer drops
  5: 00000000:14E9 00000000:0000 07 00000000:00000000 00:00000000 00000000  1000        0 131 2 0000000000000000 0
"""
DEV = """Inter-|   Receive                                                |  Transmit
 face |bytes    packets errs drop fifo frame compressed multicast|bytes    packets errs drop fifo colls carrier compressed
    lo:  5000      50    0    0    0     0          0         0     5000      50    0    0    0     0       0          0
  eth0: 123456    789    0    0    0     0          0         0    65432     321    0    0    0     0       0          0
"""


def test_parse_addresses_and_tables():
    assert S.parse_addr("0100007F") == "127.0.0.1" and S.parse_addr("00000000") == "0.0.0.0"
    assert S.parse_addr("00000000000000000000000001000000") == "::1" and S.parse_addr("0" * 32) == "::"
    assert S.parse_addr("0000000000000000FFFF00000100007F") == "127.0.0.1"           # IPv4-mapped: given as IPv4
    rows = S.parse_sockets(TCP, "tcp")
    assert [(r["address"], r["port"], r["state"], r["inode"]) for r in rows[:2]] == [("127.0.0.1", 8080, "listen", 111), ("127.0.0.1", 8080, "established", 112)]
    assert rows[1]["remote_port"] == 50000 and rows[3]["remote"] == "8.8.8.8" and rows[3]["remote_port"] == 443
    six = S.parse_sockets(TCP6, "tcp", True)
    assert six[0]["address"] == "::" and six[1]["address"] == "127.0.0.1" and six[1]["remote"] == "127.0.0.2" and six[1]["v6"]
    assert S.parse_sockets(UDP, "udp")[0] == {"proto": "udp", "v6": False, "address": "0.0.0.0", "port": 5353, "remote": "0.0.0.0", "remote_port": 0, "state": "open", "inode": 131}
    assert S.parse_sockets("header\nnonsense line\n", "tcp") == []
    assert S.parse_ppid("42 (a (b) c) S 7 42 42 0 -1") == 7 and S.parse_ppid("") is None
    assert S.socket_inode("socket:[99]") == 99 and S.socket_inode("pipe:[99]") is None and S.socket_inode("/dev/null") is None


def test_parse_net_dev():
    assert S.parse_net_dev(DEV) == [{"name": "eth0", "rx_bytes": 123456, "rx_packets": 789, "tx_bytes": 65432, "tx_packets": 321}]
    only_lo = "\n".join(DEV.splitlines()[:3])
    assert [i["name"] for i in S.parse_net_dev(only_lo)] == ["lo"]                        # lo when it is the only one


def test_tree():
    parents = {1: 0, 10: 1, 11: 10, 12: 11, 20: 1}
    assert sorted(S.tree(10, parents)) == [10, 11, 12] and S.tree(99, parents) == [99]


def test_ports_owners_connections_outgoing():
    rows = S.parse_sockets(TCP, "tcp") + S.parse_sockets(TCP6, "tcp", True) + S.parse_sockets(UDP, "udp")
    inodes = {1: {111, 112}, 2: {121, 122, 114}, 3: {131}, 4: {111}}
    parts = [("server", "MeshFu server", [1, 4]), ("radio", "Base", [2]), ("plugin", "Weather", [3])]
    got, out = S.ports(parts, sockets_of=lambda pid: inodes.get(pid, set()), tables_of=lambda pid: rows, netns_of=lambda pid: "net:[1]")
    by = {(r["proto"], r["port"]): r for r in got}
    assert len(got) == 3                                                                   # 111 held by a parent and its child is one port
    assert by[("TCP", 8080)]["owner"] == "MeshFu server" and by[("TCP", 8080)]["connections"] == 1 and by[("TCP", 8080)]["ipv"] == 4
    assert by[("TCP", 80)]["owner_kind"] == "radio" and by[("TCP", 80)]["connections"] == 1 and by[("TCP", 80)]["address"] == "::"
    assert by[("UDP", 5353)]["owner"] == "Weather" and by[("UDP", 5353)]["connections"] is None
    assert {o["owner"]: o["outgoing"] for o in out} == {"MeshFu server": 0, "Base": 1, "Weather": 0}     # 114 to 8.8.8.8:443


CHILD = """
import socket, subprocess, sys, time
u = socket.socket(socket.AF_INET, socket.SOCK_DGRAM); u.bind(("127.0.0.1", 0))
kid = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
print(u.getsockname()[1], kid.pid, flush=True)
time.sleep(60)
"""


def test_snapshot_plugins_and_ports(tmp_path):
    class Store:
        def radios(self):
            return []
    child = subprocess.Popen([sys.executable, "-c", CHILD], stdout=subprocess.PIPE, text=True)
    srv = socket.socket(socket.AF_INET6, socket.SOCK_STREAM)
    srv.bind(("::", 0))
    srv.listen()
    port = srv.getsockname()[1]
    cli = socket.create_connection(("127.0.0.1", port))
    conn, _ = srv.accept()
    try:
        udp_port, grandchild = (int(x) for x in child.stdout.readline().split())
        plugins = [{"id": "weather", "name": "Weather", "trust": "approved", "pid": child.pid},
                   {"id": "map", "name": "Map", "trust": "official", "inside": True, "pid": None},
                   {"id": "gone", "name": "Gone", "trust": "unchecked", "pid": None}]
        snap = S.snapshot(Store(), None, str(tmp_path), plugins=lambda: plugins)
        pl = {p["id"]: p for p in snap["plugins"]}
        w = pl["weather"]
        assert w["running"] and not w["inside"] and w["processes"] == 2 and w["memory_mb"] > 5 and w["ticks"] is not None and w["pid_key"] == child.pid
        assert grandchild in S.tree(child.pid, S._parents())
        assert pl["map"]["inside"] and pl["map"]["running"] and pl["map"]["memory_mb"] is None
        assert not pl["gone"]["running"] and pl["gone"]["memory_mb"] is None
        ports = {(r["proto"], r["port"]): r for r in snap["ports"]}
        mine = ports[("TCP", port)]
        assert mine["owner_kind"] == "server" and mine["address"] == "::" and mine["ipv"] == 6 and mine["connections"] == 1
        assert ports[("UDP", udp_port)]["owner"] == "Weather" and ports[("UDP", udp_port)]["address"] == "127.0.0.1"
        out = {o["owner"]: o["outgoing"] for o in snap["outgoing"]}
        assert out["MeshFu server"] >= 1                                                    # cli: to the server's own port, but from an ephemeral one
        assert snap["network"] and all({"name", "rx_bytes", "tx_bytes", "rx_packets", "tx_packets"} <= set(i) for i in snap["network"])
    finally:
        for s in (cli, conn, srv):
            s.close()
        child.kill()
        child.wait()
        try:
            os.kill(grandchild, 9)
        except (OSError, UnboundLocalError):
            pass


def test_plugin_parts():
    class E:
        def __init__(self, pid, kind, trust="official", reason=None):
            self.manifest, self.trust, self.reason = {"name": pid.title(), "kind": kind}, trust, reason

    class P:
        def __init__(self, pid):
            self.proc = type("Popen", (), {"pid": pid, "returncode": None})()

    class Host:
        entries = {"inside": E("inside", ["server"]), "own": E("own", ["server", "page"], "approved"), "pageonly": E("pageonly", ["page"]),
                   "off": E("off", ["server"]), "broken": E("broken", ["server"], reason="no"), "dead": E("dead", ["server"], "unchecked")}
        ctxs = {"inside": object()}

        def enabled(self, pid):
            return pid != "off"
    procs = type("Procs", (), {"procs": {"own": P(os.getpid()), "dead": P(2 ** 22 + 7)}})()
    got = {r["id"]: r for r in S.plugin_parts(Host(), procs)}
    assert set(got) == {"inside", "own", "dead"}
    assert got["inside"]["inside"] and got["inside"]["pid"] is None
    assert got["own"]["pid"] == os.getpid() and got["own"]["trust"] == "approved" and not got["own"]["inside"]
    assert got["dead"]["pid"] is None and not got["dead"]["inside"]
    assert S.plugin_parts(None, None) == []
