"""What this machine and the processes MeshFu runs cost: the figures behind the Resources plugin (ctx.stats and
ctx.server_stats, scope stats:read). Raw figures only (processor ticks, memory, disk); the plugin works out shares
and keeps the history.

Processor figures of containers are shares of ONE core, as the container tool gives them: 100 % is one core fully
busy, and a machine with eight cores has 800 % to give.

Ports, connections and network figures come from /proc alone (no root, no outside tools): the sockets of MeshFu's own
processes (the server, radio drivers, plugin processes and everything they started), matched by inode to the kernel's
socket tables of each network namespace they are in, and the interfaces' counters of MeshFu's own namespace.
"""
import ipaddress, os, shutil, struct

TICKS = os.sysconf("SC_CLK_TCK") if hasattr(os, "sysconf") else 100


def _cpu_ticks(pid):
    try:
        with open("/proc/%d/stat" % pid) as fh:
            f = fh.read().rsplit(")", 1)[1].split()
        return int(f[11]) + int(f[12])              # user and system time of the process
    except (OSError, IndexError, ValueError):
        return None


def _rss_mb(pid):
    try:
        for line in open("/proc/%d/status" % pid):
            if line.startswith("VmRSS:"):
                return round(int(line.split()[1]) / 1024, 1)
    except OSError:
        pass
    return None


def _machine_ticks():
    try:
        f = [int(x) for x in open("/proc/stat").readline().split()[1:8]]
        return sum(f), f[3] + f[4]                  # all, idle (with waiting for disk)
    except (OSError, ValueError, IndexError):
        return None, None


def _memory():
    try:
        rows = dict(line.split(":", 1) for line in open("/proc/meminfo"))
        mb = lambda k: int(rows[k].split()[0]) / 1024
        return round(mb("MemTotal")), round(mb("MemTotal") - mb("MemAvailable"))
    except (OSError, KeyError, ValueError):
        return None, None


def parse_size(text):
    """'305.8MiB' or '2.9GiB' (as the container tool writes memory) -> megabytes."""
    text = (text or "").strip()
    for unit, k in (("GiB", 1024), ("MiB", 1), ("KiB", 1 / 1024), ("GB", 953.67), ("MB", 0.9537), ("kB", 0.00095), ("B", 1 / 1048576)):
        if text.endswith(unit):
            try:
                return round(float(text[:-len(unit)]) * k, 1)
            except ValueError:
                return None
    return None


# ---- /proc parsing (small functions, fed text, so they can be tested without the files)

TCP_STATES = {"01": "established", "0A": "listen", "07": "close"}


def parse_ppid(stat_text):
    """The parent's pid from the text of /proc/<pid>/stat (the name may hold spaces and brackets)."""
    try:
        return int(stat_text.rsplit(")", 1)[1].split()[1])
    except (IndexError, ValueError):
        return None


def parse_addr(hexaddr):
    """'0100007F' or a 32-digit IPv6 address as /proc/net/tcp writes it (each 32-bit word in the machine's own
    byte order) -> '127.0.0.1' / '::1'. An IPv4-mapped IPv6 address is given as the IPv4 address."""
    raw = b"".join(struct.pack("=I", int(hexaddr[i:i + 8], 16)) for i in range(0, len(hexaddr), 8))
    if len(raw) == 4:
        return str(ipaddress.IPv4Address(raw))
    a = ipaddress.IPv6Address(raw)
    return str(a.ipv4_mapped) if a.ipv4_mapped else str(a)


def parse_sockets(text, proto, v6=False):
    """The rows of /proc/net/tcp, tcp6, udp or udp6: [{proto, v6, address, port, remote, remote_port, state, inode}]."""
    out = []
    for line in text.splitlines()[1:]:
        f = line.split()
        if len(f) < 10:
            continue
        try:
            la, lp = f[1].split(":")
            ra, rp = f[2].split(":")
            out.append({"proto": proto, "v6": v6, "address": parse_addr(la), "port": int(lp, 16), "remote": parse_addr(ra), "remote_port": int(rp, 16),
                        "state": TCP_STATES.get(f[3].upper(), f[3].upper()) if proto == "tcp" else ("connected" if f[3] == "01" else "open"), "inode": int(f[9])})
        except (ValueError, IndexError):
            continue
    return out


def parse_net_dev(text):
    """/proc/net/dev -> [{name, rx_bytes, rx_packets, tx_bytes, tx_packets}]; lo is left out unless it is the only one."""
    out = []
    for line in text.splitlines()[2:]:
        if ":" not in line:
            continue
        name, rest = line.split(":", 1)
        f = rest.split()
        try:
            out.append({"name": name.strip(), "rx_bytes": int(f[0]), "rx_packets": int(f[1]), "tx_bytes": int(f[8]), "tx_packets": int(f[9])})
        except (IndexError, ValueError):
            continue
    real = [i for i in out if i["name"] != "lo"]
    return real or out


def socket_inode(link):
    """'socket:[12345]' (what /proc/<pid>/fd/<n> points to) -> 12345, anything else -> None."""
    if link.startswith("socket:[") and link.endswith("]"):
        try:
            return int(link[8:-1])
        except ValueError:
            return None
    return None


def _read(path):
    try:
        with open(path) as fh:
            return fh.read()
    except OSError:
        return ""


def _parents():
    """pid -> parent pid of every process that can be seen."""
    out = {}
    for name in os.listdir("/proc"):
        if name.isdigit():
            ppid = parse_ppid(_read("/proc/%s/stat" % name))
            if ppid is not None:
                out[int(name)] = ppid
    return out


def tree(root, parents):
    """root and every process below it."""
    kids = {}
    for pid, ppid in parents.items():
        kids.setdefault(ppid, []).append(pid)
    out, todo = [], [root]
    while todo:
        pid = todo.pop()
        if pid in out:
            continue
        out.append(pid)
        todo.extend(kids.get(pid, []))
    return out


def _inodes(pid):
    found = set()
    try:
        names = os.listdir("/proc/%d/fd" % pid)
    except OSError:
        return found
    for n in names:
        try:
            ino = socket_inode(os.readlink("/proc/%d/fd/%s" % (pid, n)))
        except OSError:
            continue
        if ino is not None:
            found.add(ino)
    return found


def _netns(pid):
    try:
        return os.readlink("/proc/%d/ns/net" % pid)
    except OSError:
        return None


def ports(parts, sockets_of=None, tables_of=None, netns_of=None):
    """The listening TCP sockets and the UDP sockets of MeshFu's parts, each with its owner and the TCP connections to
    it now, and each part's outgoing TCP connections. parts: [(kind, name, [pids])]. The three functions are there
    for tests: the socket inodes of a pid, the socket table rows of a pid's network namespace, that namespace's name."""
    sockets_of = sockets_of or _inodes
    netns_of = netns_of or _netns
    tables_of = tables_of or (lambda pid: [row for name, proto, v6 in (("tcp", "tcp", False), ("tcp6", "tcp", True), ("udp", "udp", False), ("udp6", "udp", True))
                                           for row in parse_sockets(_read("/proc/%d/net/%s" % (pid, name)), proto, v6)])
    tables, owner = {}, {}                                     # netns -> rows; (netns, inode) -> part index
    for i, (kind, name, pids) in enumerate(parts):
        for pid in pids:
            ns = netns_of(pid)
            if ns not in tables:
                tables[ns] = tables_of(pid)
            for ino in sockets_of(pid):
                owner.setdefault((ns, ino), i)
    rows, outgoing = [], [0] * len(parts)
    for ns, table in tables.items():
        listen = [r for r in table if r["proto"] == "tcp" and r["state"] == "listen"]
        established = [r for r in table if r["proto"] == "tcp" and r["state"] == "established"]
        for r in table:
            i = owner.get((ns, r["inode"]))
            if i is None or r["inode"] == 0:
                continue
            if r["proto"] == "udp" or r["state"] == "listen":
                row = {"proto": r["proto"].upper(), "ipv": 6 if r["v6"] else 4, "address": r["address"], "port": r["port"],
                       "owner_kind": parts[i][0], "owner": parts[i][1], "connections": None}
                if r["proto"] == "tcp":
                    any_addr = r["address"] in ("0.0.0.0", "::")
                    row["connections"] = sum(1 for c in established if c["v6"] == r["v6"] and c["port"] == r["port"] and (any_addr or c["address"] == r["address"]))
                rows.append(row)
            elif r["state"] == "established":
                served = any(l["v6"] == r["v6"] and l["port"] == r["port"] and l["address"] in ("0.0.0.0", "::", r["address"]) for l in listen)
                if not served:                             # a connection this part opened (an accepted one shares a listening port)
                    outgoing[i] += 1
    seen, unique = set(), []
    for row in sorted(rows, key=lambda x: (x["port"], x["proto"], x["ipv"], x["address"])):
        k = (row["proto"], row["ipv"], row["address"], row["port"], row["owner_kind"], row["owner"])
        if k not in seen:                                  # the same socket held by a parent and its child is one port
            seen.add(k)
            unique.append(row)
    return unique, [{"owner_kind": p[0], "owner": p[1], "outgoing": outgoing[i]} for i, p in enumerate(parts)]


def plugin_parts(phost, procs):
    """Every plugin with a server part that is switched on: its own process (pid) or inside MeshFu's.
    [{id, name, trust, inside, pid}]; pid None when it is in its own process and that is not running."""
    out = []
    if phost is None:
        return out
    running = dict(getattr(procs, "procs", None) or {})
    for pid, e in sorted(list(phost.entries.items())):
        try:
            if e.reason or "server" not in e.manifest["kind"] or not phost.enabled(pid):
                continue
        except Exception:
            continue
        row = {"id": pid, "name": e.manifest.get("name") or pid, "trust": e.trust, "inside": False, "pid": None}
        p = running.get(pid)
        if p is not None:
            proc = getattr(p, "proc", None)
            if proc is not None and proc.returncode is None and os.path.exists("/proc/%d" % proc.pid):
                row["pid"] = proc.pid
        elif pid in phost.ctxs:
            row["inside"] = True
        out.append(row)
    return out


def network():
    return parse_net_dev(_read("/proc/self/net/dev"))


def snapshot(store, host, data_dir, names=None, plugins=None):
    """{"tick_hz", "machine": {...}, "processes": [{id, name, kind, running, memory_mb, ticks}], "plugins": [...],
    "ports": [...], "outgoing": [...], "network": [...]} at this moment. plugins: plugin_parts() (or a function giving it)."""
    procs = [{"id": "server", "name": "MeshFu server", "kind": "server", "kind_name": "Server", "running": True, "memory_mb": _rss_mb(os.getpid()), "ticks": _cpu_ticks(os.getpid()), "pid_key": os.getpid()}]
    for r in store.radios():
        p = host.get(r["id"])
        pid = p.proc.pid if p is not None and getattr(p, "proc", None) is not None and p.proc.returncode is None else None
        procs.append({"id": r["id"], "name": r.get("label") or r["id"], "kind": r["protocol"], "kind_name": (names or {}).get(r["protocol"], r["protocol"]), "running": pid is not None,
                      "memory_mb": _rss_mb(pid) if pid else None, "ticks": _cpu_ticks(pid) if pid else None, "pid_key": pid})
    parents = _parents()
    me = os.getpid()
    parts = []                                         # (kind, name, pids): who owns which processes, for the ports
    for p in procs[1:]:
        if p["pid_key"]:
            parts.append(("radio", p["name"], tree(p["pid_key"], parents)))
    plugin_rows = []
    for pl in (plugins() if callable(plugins) else plugins) or []:
        row = {"id": pl["id"], "name": pl["name"], "trust": pl["trust"], "inside": bool(pl.get("inside")), "running": bool(pl.get("inside") or pl.get("pid")),
               "pid_key": pl.get("pid"), "processes": 0, "memory_mb": None, "ticks": None}
        if pl.get("pid"):
            pids = tree(pl["pid"], parents)
            mems = [m for m in (_rss_mb(x) for x in pids) if m is not None]
            ticks = [t for t in (_cpu_ticks(x) for x in pids) if t is not None]
            row.update(processes=len(pids), memory_mb=round(sum(mems), 1) if mems else None, ticks=sum(ticks) if ticks else None)
            parts.append(("plugin", pl["name"], pids))
        plugin_rows.append(row)
    claimed = {x for _, _, pids in parts for x in pids}
    parts.insert(0, ("server", "MeshFu server", [me]))
    others = [x for x in tree(me, parents) if x != me and x not in claimed]
    if others:
        parts.append(("other", "Other", others))
    try:
        port_rows, outgoing = ports(parts)
    except OSError:
        port_rows, outgoing = [], []
    total, idle = _machine_ticks()
    mem_total, mem_used = _memory()
    try:
        disk = shutil.disk_usage(data_dir)
        disk_free, disk_total = round(disk.free / 1024 ** 3, 1), round(disk.total / 1024 ** 3, 1)
    except OSError:
        disk_free = disk_total = None
    try:
        load = round(os.getloadavg()[0], 2)
    except OSError:
        load = None
    return {"tick_hz": TICKS, "processes": procs, "plugins": plugin_rows, "ports": port_rows, "outgoing": outgoing, "network": network(),
            "machine": {"cores": os.cpu_count() or 1, "ticks": total, "idle_ticks": idle, "load": load, "memory_total_mb": mem_total,
                        "memory_used_mb": mem_used, "disk_free_gb": disk_free, "disk_total_gb": disk_total}}


def servers(takadmin):
    """Every server MeshFu manages (TAK, voice, video), with its containers' figures: (servers, note). One call to
    the container tool for all of them, which takes a second or two."""
    conf = takadmin.conf()
    names = [n for s in conf["servers"] for n in s["containers"]]
    if not names:
        return [], ""
    from .takadmin import TakAdminError, KINDS
    try:
        out = takadmin._d("stats", "--no-stream", "--format", "{{.Name}}|{{.CPUPerc}}|{{.MemUsage}}", timeout=30, check=False)
    except TakAdminError as e:
        return [], str(e)
    seen = {}
    for line in out.splitlines():
        f = line.split("|")
        if len(f) == 3:
            try:
                cpu = float(f[1].strip().rstrip("%"))
            except ValueError:
                cpu = None
            seen[f[0]] = (cpu, parse_size(f[2].split("/")[0]))
    out = []
    for s in conf["servers"]:
        boxes = [{"name": n, "running": n in seen, "cpu": seen[n][0] if n in seen else None, "memory_mb": seen[n][1] if n in seen else None} for n in s["containers"]]
        out.append({"id": s["id"], "name": s["name"], "kind": s["kind"], "kind_name": KINDS[s["kind"]]["name"], "containers": boxes,
                    "running": sum(1 for b in boxes if b["running"]), "memory_mb": round(sum(b["memory_mb"] or 0 for b in boxes), 1), "cpu": round(sum(b["cpu"] or 0 for b in boxes), 1)})
    return out, ""
