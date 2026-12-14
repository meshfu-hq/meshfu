"""The other services MeshFu uses, and a check of this server's network.

Services: map tiles (a tile server), a route engine (BRouter) and a map print service. Each is set when MeshFu
starts (MESHFU_TILES with MESHFU_TILES_ATTRIBUTION, MESHFU_ROUTER, MESHFU_PRINTER), which is its default; an
administrator can set another in Settings, Server (kept in the preference "services"), and Reset brings the start-up
value back. A change is in force at once: the values live on the one Config object everything reads.

Network check: this server's addresses and its default route (read from /proc, so it works inside a container with no
extra tools), and for each radio with a network address and each service set: whether it answers, from which of this
server's addresses, and why not. In a container on more than one network the wrong one can become the default route,
which is said plainly when a radio does not answer. While MeshFu is dark, only hosts on this machine or the local
network are tried.
"""
import ipaddress, os, re, socket, struct, time, urllib.error, urllib.parse, urllib.request

NAMES = ("tiles", "router", "printer")
TITLES = {"tiles": "Map tiles", "router": "Route engine", "printer": "Map print service"}
GUIDE = "https://github.com/meshfu-hq/meshfu/blob/main/docs/CONTAINER.md#reaching-other-services"


class ServiceError(ValueError):
    pass


class Services:
    def __init__(self, cfg, store):
        self.cfg, self.store = cfg, store
        self.startup = {"tiles": cfg.tiles or "", "tiles_attribution": cfg.tiles_attribution or "", "router": cfg.router or "", "printer": cfg.printer or ""}
        self.apply()

    def saved(self):
        s = self.store.pref("services")
        return {k: v for k, v in (s or {}).items() if k in NAMES and isinstance(v, dict)} if isinstance(s, dict) else {}

    def apply(self):
        """Put the values in force on the Config object: a value set here, else the start-up one."""
        s = self.saved()
        self.cfg.tiles = s["tiles"].get("value", "") if "tiles" in s else self.startup["tiles"]
        self.cfg.tiles_attribution = s["tiles"].get("attribution", "") if "tiles" in s else self.startup["tiles_attribution"]
        self.cfg.router = s["router"].get("value", "") if "router" in s else self.startup["router"]
        self.cfg.printer = s["printer"].get("value", "") if "printer" in s else self.startup["printer"]

    def view(self):
        s = self.saved()
        out = {}
        for n in NAMES:
            here = n in s
            row = {"title": TITLES[n], "value": getattr(self.cfg, n) or "", "startup": self.startup[n], "source": "here" if here else "startup" if self.startup[n] else "none"}
            if n == "tiles":
                row.update(attribution=self.cfg.tiles_attribution or "", startup_attribution=self.startup["tiles_attribution"])
            out[n] = row
        return out

    @staticmethod
    def check(name, value):
        """A value as it will be kept, or ServiceError. Empty means none (no such service here)."""
        v = (value or "").strip()
        if not v:
            return ""
        if len(v) > 500:
            raise ServiceError("That address is too long.")
        u = urllib.parse.urlsplit(v)
        if u.scheme not in ("http", "https") or not u.hostname:
            raise ServiceError("Give an address that starts with http:// or https://.")
        if name == "tiles":
            if not all(p in v for p in ("{z}", "{x}", "{y}")):
                raise ServiceError("A tile address has {z}, {x} and {y} where the zoom level and the tile go, like http://tiles:8080/styles/basic/{z}/{x}/{y}.png.")
            return v
        return v.rstrip("/")

    def set(self, name, value, attribution=None):
        if name not in NAMES:
            raise ServiceError("Service not found.")
        s = self.saved()
        row = {"value": self.check(name, value)}
        if name == "tiles":
            row["attribution"] = " ".join(str(attribution or "").split())[:200]
        s[name] = row
        self.store.set_pref("services", s)
        self.apply()
        return self.view()

    def reset(self, name=None):
        if name is not None and name not in NAMES:
            raise ServiceError("Service not found.")
        s = self.saved()
        for n in ([name] if name else list(NAMES)):
            s.pop(n, None)
        self.store.set_pref("services", s)
        self.apply()
        return self.view()

    def test(self, name, value=None, timeout=5.0, dark=False):
        """Whether a service's address answers: {ok, ms, status, why}. Any HTTP answer counts (a route engine answers
        its root with an error, which still says it is there)."""
        if name not in NAMES:
            raise ServiceError("Service not found.")
        v = self.check(name, getattr(self.cfg, name) if value is None else value)
        if not v:
            return {"ok": False, "tried": False, "ms": None, "status": None, "why": "No address is set."}
        url = v.replace("{z}", "0").replace("{x}", "0").replace("{y}", "0").replace("{s}", "a") if name == "tiles" else v + "/"
        host = urllib.parse.urlsplit(url).hostname or ""
        if dark and not is_local(host):
            return {"ok": False, "tried": False, "ms": None, "status": None, "why": DARK}
        t0 = time.monotonic()
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "MeshFu service check"}), timeout=timeout) as r:
                status = r.status
        except urllib.error.HTTPError as e:
            status = e.code
        except (urllib.error.URLError, OSError, ValueError) as e:
            why = getattr(e, "reason", e)
            return {"ok": False, "tried": True, "ms": None, "status": None, "why": plain(why)}
        return {"ok": True, "tried": True, "ms": round((time.monotonic() - t0) * 1000), "status": status, "why": ""}


def plain(e):
    """An error as a few plain words."""
    s = str(e)
    if isinstance(e, socket.timeout) or "timed out" in s:
        return "No answer in time."
    if "refused" in s.lower():
        return "Nothing answers at that address and port."
    if "Name or service not known" in s or "nodename nor servname" in s or "Temporary failure in name resolution" in s or isinstance(e, socket.gaierror):
        return "That name is not known here."
    if "No route to host" in s or "Network is unreachable" in s:
        return "No route from this server to that address."
    return s[:120] or e.__class__.__name__


def is_local(host):
    """Whether a host is this machine or on a private network (so it may be tried while MeshFu is dark)."""
    try:
        infos = socket.getaddrinfo(host, None)
    except OSError:
        return False
    try:
        return all(ipaddress.ip_address(i[4][0]).is_private or ipaddress.ip_address(i[4][0]).is_loopback for i in infos)
    except ValueError:
        return False


# ---- this server's network, from /proc
def _ip(hexle):
    return socket.inet_ntoa(struct.pack("<I", int(hexle, 16)))


def routes(path="/proc/net/route"):
    """IPv4 routes: [{iface, dest, mask, gateway, default}]."""
    out = []
    try:
        lines = open(path).read().splitlines()[1:]
    except OSError:
        return out
    for line in lines:
        f = line.split()
        if len(f) < 8:
            continue
        dest, gw, mask = _ip(f[1]), _ip(f[2]), _ip(f[7])
        out.append({"iface": f[0], "dest": dest, "mask": mask, "gateway": gw if gw != "0.0.0.0" else "", "default": dest == "0.0.0.0" and mask == "0.0.0.0"})
    return out


def addresses(path="/proc/net/fib_trie"):
    """This server's own IPv4 addresses (not loopback)."""
    found, last = [], None
    try:
        lines = open(path).read().splitlines()
    except OSError:
        return found
    for line in lines:
        m = re.search(r"\|-- (\d+\.\d+\.\d+\.\d+)", line)
        if m:
            last = m.group(1)
        elif "/32 host LOCAL" in line and last and not last.startswith("127.") and last not in found:
            found.append(last)
    return found


def iface_of(addr, table):
    """The interface whose network holds an address, from the routes."""
    try:
        a = ipaddress.ip_address(addr)
    except ValueError:
        return ""
    best, bits = "", -1
    for r in table:
        if r["default"]:
            continue
        try:
            net = ipaddress.ip_network("%s/%s" % (r["dest"], r["mask"]), strict=False)
        except ValueError:
            continue
        if a in net and net.prefixlen > bits:
            best, bits = r["iface"], net.prefixlen
    return best


def in_container():
    return os.path.exists("/.dockerenv") or os.path.exists("/run/.containerenv")


TARGET = re.compile(r"(?:^|:)(\[[0-9A-Fa-f:]+\]|[A-Za-z0-9][A-Za-z0-9.\-]*):(\d{1,5})$")


def target_of(protocol, conn):
    """(host, port) a radio connects to over the network, or None (USB, Bluetooth, a port it listens on)."""
    conn = str(conn or "")
    if not conn or re.match(r"^(serial|ble|usb|sms|iridium:serial|demo)\b", conn) or ":udp:" in conn or conn.startswith("udp:"):
        return None
    m = TARGET.search(conn)
    if not m:
        if conn.startswith("mqtt:") and re.fullmatch(r"mqtt:[A-Za-z0-9.\-]+", conn):
            return conn[5:], 1883
        return None
    return m.group(1).strip("[]"), int(m.group(2))


def probe(host, port, timeout=3.0):
    """Whether a TCP connection opens: {ok, ms, why, source} (source: this server's address used to get there)."""
    out = {"ok": False, "ms": None, "why": "", "source": ""}
    try:
        info = socket.getaddrinfo(host, port, socket.AF_UNSPEC, socket.SOCK_STREAM)[0]
    except OSError as e:
        out["why"] = plain(e)
        return out
    fam, addr = info[0], info[4]
    try:                                               # which of this server's addresses is used: nothing is sent
        u = socket.socket(fam, socket.SOCK_DGRAM)
        u.connect(addr)
        out["source"] = u.getsockname()[0]
        u.close()
    except OSError:
        pass
    t0 = time.monotonic()
    try:
        s = socket.create_connection((host, port), timeout=timeout)
        s.close()
        out.update(ok=True, ms=round((time.monotonic() - t0) * 1000))
    except OSError as e:
        out["why"] = plain(e)
    return out


DARK = "MeshFu is dark: only services on this machine or the local network are tried."


def network_check(radios, services, timeout=3.0, dark=False):
    """Everything the page shows under Network check. While dark, a host on the internet is not even looked up further
    or connected to: going dark stops every outside request."""
    table = routes()
    default = next((r for r in table if r["default"]), None)
    mine = addresses()
    ifaces = sorted({r["iface"] for r in table if r["iface"] != "lo"})
    out = {"container": in_container(), "addresses": [{"address": a, "iface": iface_of(a, table)} for a in mine],
           "default": {"iface": default["iface"], "gateway": default["gateway"]} if default else None,
           "networks": len(ifaces), "radios": [], "services": [], "hint": ""}
    for r in radios:
        t = target_of(r.get("protocol"), r.get("conn"))
        if not t:
            continue
        p = dict(probe(t[0], t[1], timeout), tried=True) if not dark or is_local(t[0]) else {"ok": False, "ms": None, "why": DARK, "source": "", "tried": False}
        out["radios"].append(dict(p, id=r["id"], label=r.get("label") or r["id"], protocol=r.get("protocol"), host=t[0], port=t[1],
                                  enabled=bool(r.get("enabled", 1)), iface=iface_of(p["source"], table) if p["source"] else ""))
    for name, row in services.items():
        if not row.get("value"):
            continue
        u = urllib.parse.urlsplit(row["value"].replace("{z}", "0").replace("{x}", "0").replace("{y}", "0"))
        port = u.port or (443 if u.scheme == "https" else 80)
        p = dict(probe(u.hostname or "", port, timeout), tried=True) if not dark or is_local(u.hostname or "") else {"ok": False, "ms": None, "why": DARK, "source": "", "tried": False}
        out["services"].append(dict(p, name=name, title=row["title"], host=u.hostname or "", port=port, iface=iface_of(p["source"], table) if p["source"] else ""))
    if any(not x["ok"] and x["tried"] for x in out["radios"]) and out["container"] and out["networks"] > 1:
        out["hint"] = "MeshFu is connected to more than one network, and only one of them is its default route. If the radios can only be reached on MeshFu's own network, make that network the default route: with Docker Engine 28 or newer, give it the highest gw_priority in the compose file."
    return out
