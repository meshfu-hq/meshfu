"""Where this server is. One service takes fixes from every kind of source at once and hands out the best fresh one.

Sources (each can be switched on or off; the order of preference can be changed):
  gpsd     a GPS receiver read through gpsd
  nmea     an NMEA device: tcp:HOST:PORT (a vehicle or marine GPS, a phone app that shares NMEA) or a serial device
  modem    a built-in cellular modem, through ModemManager: its satellite fix where it has one. A modem without a
           satellite fix reports only which cell it is on, which is not a position; that is said, not guessed at
  radio    the position an attached radio reports for itself (its own GPS)
  browser  a signed-in phone or tablet that offers its own position while its page is open
  fixed    a place set by hand or by another program (PUT /api/location)

Every fix carries its source, its time and how good it is. Nothing here asks the internet where the server is."""
import os, re, asyncio, json, math, shutil, time

KINDS = ("gpsd", "nmea", "modem", "radio", "browser", "fixed")
MAX_AGE = {"gpsd": 30, "nmea": 30, "modem": 90, "radio": 900, "browser": 120, "fixed": None}
DEFAULTS = {"order": list(KINDS), "gpsd": {"on": True, "addr": "127.0.0.1:2947"}, "nmea": {"on": False, "addr": ""}, "modem": {"on": True},
            "radio": {"on": True}, "browser": {"on": True}, "fixed": None, "follow": {}, "written": {}}
FOLLOW_M, FOLLOW_S = 75, 300          # a radio that follows the server is rewritten after this much movement, at most this often


def distance_m(a, b):
    """Meters between two (lat, lon) points."""
    la1, lo1, la2, lo2 = map(math.radians, (a[0], a[1], b[0], b[1]))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 2 * 6371000 * math.asin(math.sqrt(h))


def valid(lat, lon):
    num = lambda v: isinstance(v, (int, float)) and not isinstance(v, bool)          # true and false are not coordinates
    return num(lat) and num(lon) and -90 <= lat <= 90 and -180 <= lon <= 180 and not (lat == 0 and lon == 0)


def in_container():
    """Whether MeshFu runs in a container (Docker or Podman)."""
    return os.path.exists("/.dockerenv") or os.path.exists("/run/.containerenv")


def own_network(netdev="/proc/net/dev"):
    """Whether MeshFu runs in a container with a network of its own, where 127.0.0.1 is the container and not the
    computer. A container on the computer's own network (network_mode: host, as compose.yaml has it) sees the
    computer's interfaces (enp3s0, wlan0, docker0...); one with its own network sees only lo and eth0, eth1..."""
    if not in_container():
        return False
    try:
        with open(netdev) as f:
            names = [line.split(":", 1)[0].strip() for line in f.readlines()[2:] if ":" in line]
    except OSError:
        return True
    return all(n == "lo" or re.fullmatch(r"eth\d+", n) for n in names)


LOOPBACK = ("127.0.0.1", "localhost", "::1")


def the_computer(route="/proc/net/route", resolve=None):
    """The addresses at which a container on a network of its own reaches the computer it runs on: the name Docker
    gives it where the setup has one (host.docker.internal), then the container network's gateway."""
    import socket
    out = []
    try:
        for info in (resolve or socket.getaddrinfo)("host.docker.internal", None, socket.AF_INET):
            if info[4][0] not in out:
                out.append(info[4][0])
    except OSError:
        pass
    try:
        with open(route) as f:
            for line in f.readlines()[1:]:
                parts = line.split()
                if len(parts) > 2 and parts[1] == "00000000" and parts[2] != "00000000":     # the default route: its gateway, low byte first
                    gw = ".".join(str(int(parts[2][i:i + 2], 16)) for i in (6, 4, 2, 0))
                    if gw not in out:
                        out.append(gw)
    except (OSError, ValueError):
        pass
    return out


def parse_gpsd(line):
    """One line of gpsd's JSON -> fix fields, or None."""
    try:
        d = json.loads(line)
    except (ValueError, RecursionError):
        return None
    num = lambda v: v if isinstance(v, (int, float)) and not isinstance(v, bool) and v == v and abs(v) != float("inf") else None
    if not isinstance(d, dict) or d.get("class") != "TPV" or (num(d.get("mode")) or 0) < 2 or not valid(d.get("lat"), d.get("lon")):
        return None                                  # one odd line is skipped: the link stays up
    acc = max((v for v in (num(d.get("epx")), num(d.get("epy"))) if v is not None), default=None)
    return {"lat": d["lat"], "lon": d["lon"], "alt": num(d.get("altMSL", d.get("alt"))) if d.get("mode") == 3 else None, "accuracy": acc, "speed": num(d.get("speed"))}


def _nmea_deg(value, hemi):
    if not value or "." not in value:
        return None
    dot = value.index(".")
    deg = float(value[:dot - 2] or 0) + float(value[dot - 2:]) / 60
    return -deg if hemi in ("S", "W") else deg


def parse_nmea(line):
    """One NMEA sentence (GGA or RMC, any talker) -> fix fields, or None. A bad checksum is refused."""
    line = line.strip()
    if not line.startswith("$") or "*" not in line:
        return None
    body, _, check = line[1:].partition("*")
    calc = 0
    for ch in body:
        calc ^= ord(ch)
    try:
        if int(check[:2], 16) != calc:
            return None
    except ValueError:
        return None
    f = body.split(",")
    try:
        if f[0][2:] == "GGA" and len(f) > 9 and f[6] not in ("", "0"):
            lat, lon = _nmea_deg(f[2], f[3]), _nmea_deg(f[4], f[5])
            hdop = float(f[8]) if f[8] else None
            out = {"lat": lat, "lon": lon, "alt": float(f[9]) if f[9] else None, "accuracy": hdop * 5 if hdop else None}
        elif f[0][2:] == "RMC" and len(f) > 6 and f[2] == "A":
            out = {"lat": _nmea_deg(f[3], f[4]), "lon": _nmea_deg(f[5], f[6]), "alt": None, "accuracy": None}
        else:
            return None
    except (ValueError, IndexError):
        return None
    return out if valid(out["lat"], out["lon"]) else None


MODEM_NOT_ALLOWED = ("ModemManager will not give MeshFu the modem's position: it answers root and people logged in at the computer. "
                     "If gpsd on the computer reads the modem's GPS, use the GPS (gpsd) source instead and disable this one "
                     "(see \"GPS and cellular modems\" in the container guide).")


def not_allowed(text):
    """Whether what a tool wrote says the computer's service refused the asker (polkit, the message bus)."""
    text = (text or "").lower()
    return any(w in text for w in ("not authorized", "unauthorized", "accessdenied", "access denied"))


def parse_mmcli(text):
    """Output of `mmcli -m any --location-get -J` -> (fix fields or None, words about what the modem gave)."""
    try:
        loc = json.loads(text)["modem"]["location"]
    except (ValueError, KeyError, TypeError):
        return None, "The modem returned no location report"
    gps = loc.get("gps") or {}
    num = lambda v: float(str(v).replace(",", ".")) if v not in (None, "", "--") else None
    try:
        lat, lon = num(gps.get("latitude")), num(gps.get("longitude"))
        if valid(lat, lon):
            return {"lat": lat, "lon": lon, "alt": num(gps.get("altitude")), "accuracy": None}, "Satellite fix from the modem"
    except ValueError:
        pass
    cell = loc.get("3gpp") or {}
    if cell.get("cid") not in (None, "", "--"):
        return None, "The modem has no satellite fix. It reports only its cell (%s-%s, cell %s), which is not a position" % (cell.get("mcc"), cell.get("mnc"), cell.get("cid"))
    return None, "The modem has no fix"


def blur(lat, lon, meters):
    """A position moved to the middle of its square on a grid about `meters` across, so that only the square is told."""
    if not meters:
        return lat, lon
    import math
    dy = meters / 110540.0
    mid = (math.floor(lat / dy) + 0.5) * dy                     # the row first, so that every place in a row uses the same column width
    dx = meters / (111320.0 * max(0.2, math.cos(math.radians(mid))))
    return mid, (math.floor(lon / dx) + 0.5) * dx


class Location:
    def __init__(self, store, radios, mmcli=None):
        self.store, self.radios = store, radios
        self.conf = dict(DEFAULTS, **(store.pref("location") or {}))
        self.fixes, self.notes = {}, {}             # kind -> latest fix; kind -> words about the source's state
        self.via = {}                               # kind -> the address it is read at, when not the one set
        self.best = None
        self._tasks, self._written = [], {}
        self._given_again = set()                   # waiting sources given their last position again (see _on_event)
        self._mmcli = mmcli or shutil.which("mmcli")
        self.modem_timeout = 15                  # seconds an mmcli call may take before it is stopped
        self.follow_s = lambda: FOLLOW_S         # set by the server: how often, at most, a following radio is rewritten
        radios.hub.listeners.append(self._on_event)
        # what is known at once (a fixed position) is the position from the start, so pages loaded while the server
        # is starting do not see "no position"; announcing it and following radios wait for the first choice
        self.best = next((f for f in (self._fresh(k, time.time()) for k in self.conf["order"]) if f), None)

    # ---- settings
    def save(self):
        self.store.set_pref("location", {k: self.conf[k] for k in DEFAULTS})

    def configure(self, body):
        if "order" in body:
            order = [k for k in body["order"] if k in KINDS]
            self.conf["order"] = order + [k for k in KINDS if k not in order]
        for kind in ("gpsd", "nmea", "modem", "radio", "browser"):
            if isinstance(body.get(kind), dict):
                cur = dict(self.conf[kind])
                if "on" in body[kind]:
                    cur["on"] = bool(body[kind]["on"])
                if "addr" in body[kind] and kind in ("gpsd", "nmea"):
                    cur["addr"] = str(body[kind]["addr"] or "").strip()[:200]
                self.conf[kind] = cur
        if "lat" in body or "fixed" in body:
            f = body.get("fixed") if "fixed" in body else body
            if f is None:
                self.conf["fixed"] = None
                self.fixes.pop("fixed", None)
            else:
                if not valid(f.get("lat"), f.get("lon")):
                    raise ValueError("A location requires a latitude from -90 to 90 and a longitude from -180 to 180.")
                self.conf["fixed"] = {"lat": float(f["lat"]), "lon": float(f["lon"]), "alt": f.get("alt"), "name": str(f.get("name") or "")[:80]}
        self.save()
        self.restart()
        self.choose()

    def set_follow(self, radio_id, on):
        follow = dict(self.conf.get("follow") or {})
        if on:
            follow[radio_id] = True
        else:
            follow.pop(radio_id, None)
        self.conf["follow"] = follow
        self.save()

    # ---- taking fixes
    def offer(self, kind, lat, lon, alt=None, accuracy=None, who="", t=None):
        if kind not in KINDS or not valid(lat, lon):
            return False
        self.fixes[kind] = {"lat": float(lat), "lon": float(lon), "alt": alt, "accuracy": accuracy, "t": t or time.time(), "source": kind, "who": who}
        self.choose()
        return True

    def _fresh(self, kind, now):
        f = self.fixes.get(kind)
        if kind == "fixed":
            f = self.conf.get("fixed") and dict(self.conf["fixed"], t=now, source="fixed", accuracy=None, who=self.conf["fixed"].get("name", ""))
        elif not (self.conf.get(kind) or {}).get("on", True):
            return None
        if f and (MAX_AGE[kind] is None or now - f["t"] <= MAX_AGE[kind]):
            return f
        return None

    def choose(self):
        now = time.time()
        best = next((f for f in (self._fresh(k, now) for k in self.conf["order"]) if f), None)
        old = self.best
        moved = bool(best) != bool(old) or (best and old and (best["source"] != old["source"] or distance_m((best["lat"], best["lon"]), (old["lat"], old["lon"])) > 10))
        self.best = best
        if moved:
            self.radios.hub.publish(None, "location", self.view())
            self._follow()
        return best

    def view(self):
        now = time.time()
        sources = []
        for k in self.conf["order"]:
            f = self._fresh(k, now)
            conf = self.conf.get(k) if isinstance(self.conf.get(k), dict) else {}
            sources.append({"kind": k, "on": k == "fixed" or bool(conf.get("on", True)), "addr": conf.get("addr"), "fix": f,
                            "via": self.via.get(k, ""),      # the address it is read at, when that is not the one set (a container on a network of its own)
                            "note": self.notes.get(k, "") if not f else "", "in_use": bool(f and self.best and f["source"] == self.best["source"])})
        return {"fix": self.best, "sources": sources, "order": self.conf["order"], "fixed": self.conf.get("fixed"), "follow": self.conf.get("follow") or {}, "blur": self.conf.get("blur") or {}}

    def _on_event(self, radio_id, kind, data):
        # a radio that follows the server and has not been given the position since MeshFu started (it was not ready
        # then): given it when it says it is there. A source that waits for a position to begin (online aircraft and
        # ships) says so while "connecting", and is stuck without this.
        if kind == "status" and radio_id and (self.conf.get("follow") or {}).get(radio_id) and radio_id not in self._written \
                and (data or {}).get("state") in ("connected", "connecting"):
            try:
                self._follow()
            except RuntimeError:
                pass                                 # not on the server's own loop: the next fix or state brings it
        # a source that waits for a position to begin (online aircraft and ships) and was given one once, not kept
        # updated: given the same one again after a restart (the driver keeps it only in memory, so every restart of
        # MeshFu left it waiting until someone gave it again). Only to a source that says it waits, so no radio's own
        # settings are written at each start.
        if kind == "status" and radio_id and (data or {}).get("state") == "connected":
            self._given_again.discard(radio_id)      # it has its area; should it wait again later (its driver restarted), again
        if kind == "status" and radio_id and (data or {}).get("state") == "connecting" \
                and str((data or {}).get("error") or "").startswith("Waiting for a position") \
                and not (self.conf.get("follow") or {}).get(radio_id) and (self.conf.get("written") or {}).get(radio_id) \
                and radio_id not in self._given_again:
            self._given_again.add(radio_id)
            lat, lon = self.conf["written"][radio_id][:2]
            try:
                asyncio.get_running_loop().create_task(self._give_again(radio_id, lat, lon))
            except RuntimeError:
                self._given_again.discard(radio_id)  # not on the server's own loop: its next word about its state brings it
        # a radio's own position counts as a source when it comes from the radio itself, not from what this server wrote to it
        if kind == "node" and radio_id and data and data.get("lat") is not None:
            p = self.radios.host.get(radio_id)
            wrote = (self.conf.get("written") or {}).get(radio_id)      # what this server last wrote to that radio is not news from it
            echo = wrote and distance_m((data["lat"], data["lon"]), wrote) < 30
            if p and p.status.get("me", {}).get("id") == data.get("node_id") and not echo and not (self.conf.get("follow") or {}).get(radio_id):
                self.offer("radio", data["lat"], data["lon"], data.get("alt"), who=radio_id, t=data.get("pos_time"))

    async def _give_again(self, radio_id, lat, lon):
        try:
            await self.radios.proc(radio_id).call("set_position", lat=lat, lon=lon, alt=None)
        except Exception:
            self._given_again.discard(radio_id)

    def _follow(self):
        """Keep the radios that follow the server set to where the server is."""
        if not self.best or self.best["source"] == "radio":
            return
        for rid in list(self.conf.get("follow") or {}):
            last = self._written.get(rid)
            here = (self.best["lat"], self.best["lon"])
            if last and (time.time() - last[2] < max(60, self.follow_s()) or distance_m(here, last[:2]) < FOLLOW_M):
                continue
            self._written[rid] = (here[0], here[1], time.time())
            asyncio.get_running_loop().create_task(self._write_follower(rid))

    async def _write_follower(self, rid):
        """Give a following radio the server's position. One that cannot take it now (not started yet, not connected)
        gets it when it is ready: its next word about its state brings it (see _on_event)."""
        try:
            await self.write(rid)
        except Exception:
            self._written.pop(rid, None)

    async def write(self, radio_id):
        """Tell a radio where the server is, once."""
        if not self.best:
            raise ValueError("The server's position is not known yet.")
        lat, lon, alt = blur(self.best["lat"], self.best["lon"], (self.conf.get("blur") or {}).get(radio_id) or 0) + (self.best.get("alt"),)
        self.conf["written"] = dict(self.conf.get("written") or {}, **{radio_id: [lat, lon]})
        self.save()
        await self.radios.proc(radio_id).call("set_position", lat=lat, lon=lon, alt=alt)
        self._written[radio_id] = (self.best["lat"], self.best["lon"], time.time())

    def set_blur(self, radio_id, meters):
        """How coarsely the server's position is given to a radio: 0 for exact, otherwise a grid of about this many meters."""
        meters = max(0, min(int(meters or 0), 50000))
        b = dict(self.conf.get("blur") or {})
        if meters:
            b[radio_id] = meters
        else:
            b.pop(radio_id, None)
        self.conf["blur"] = b
        self.save()

    # ---- the sources that have to be read
    def start(self):
        self.restart()

    def restart(self):
        for t in self._tasks:
            t.cancel()
        self._tasks = []
        loop = asyncio.get_running_loop()
        if self.conf["gpsd"]["on"] and self.conf["gpsd"].get("addr"):
            self._tasks.append(loop.create_task(self._lines("gpsd", self.conf["gpsd"]["addr"], parse_gpsd, b'?WATCH={"enable":true,"json":true}\n')))
        if self.conf["nmea"]["on"] and self.conf["nmea"].get("addr"):
            self._tasks.append(loop.create_task(self._lines("nmea", self.conf["nmea"]["addr"], parse_nmea)))
        if self.conf["modem"]["on"] and self._mmcli:
            self._tasks.append(loop.create_task(self._modem()))
        elif self.conf["modem"]["on"]:
            self.notes["modem"] = "ModemManager is not installed on this server"
        self._tasks.append(loop.create_task(self._tick()))

    async def close(self):
        for t in self._tasks:
            t.cancel()

    async def _tick(self):
        while True:                              # fixes age out even when nothing new arrives
            await asyncio.sleep(15)
            self.choose()

    async def _lines(self, kind, addr, parse, hello=None):
        """Read lines from tcp:HOST:PORT, HOST:PORT or a serial device, for as long as the source is on."""
        addr = addr[4:] if addr.startswith("tcp:") else addr
        while True:
            via, connected, writer, pipe = None, False, None, None
            try:
                if addr.startswith("/") or addr.startswith("serial:"):
                    reader, pipe = await self._serial(addr.replace("serial:", "", 1))
                else:
                    host, _, port = addr.rpartition(":")
                    try:
                        reader, writer = await asyncio.wait_for(asyncio.open_connection(host, int(port)), 8)
                    except (OSError, asyncio.TimeoutError):
                        # a container on a network of its own: 127.0.0.1 here is the container, so the same port is
                        # tried on the computer itself (where gpsd, or a relay to it, listens on the container network)
                        reader = None
                        if own_network() and host.strip("[]") in LOOPBACK:
                            for there in the_computer():
                                try:
                                    reader, writer = await asyncio.wait_for(asyncio.open_connection(there, int(port)), 5)
                                    via = there
                                    break
                                except (OSError, asyncio.TimeoutError):
                                    continue
                        if reader is None:
                            raise
                    if hello:
                        writer.write(hello)
                connected = True
                self.via[kind] = "%s:%s" % (via, port) if via else ""
                self.notes[kind] = "Connected through the computer's address %s, waiting for a fix" % via if via else "Connected, waiting for a fix"
                while True:
                    line = await asyncio.wait_for(reader.readline(), 60)
                    if not line:
                        raise ConnectionError("the source closed the connection")
                    fix = parse(line.decode("ascii", "replace"))
                    if fix:
                        self.offer(kind, fix["lat"], fix["lon"], fix.get("alt"), fix.get("accuracy"))
            except asyncio.CancelledError:
                raise
            except Exception as e:
                self.via.pop(kind, None)
                self.notes[kind] = "Can't reach %s (%s)" % (addr, str(e)[:80] or e.__class__.__name__)
                host = addr.rpartition(":")[0].strip("[]")
                if connected:                    # it was reached, then went quiet or closed: tried again shortly
                    self.notes[kind] = "The connection to %s stopped (%s). MeshFu will try again." % (via or addr, str(e)[:80] or e.__class__.__name__)
                elif own_network() and host in LOOPBACK:
                    # a container on a network of its own: gpsd runs on the computer, and 127.0.0.1 here is the container itself
                    self.notes[kind] = ("Can't reach %s. MeshFu runs in a container with a network of its own, where 127.0.0.1 is the container itself, not the computer. "
                                        "MeshFu also tried the computer's own address, where nothing answered on that port. "
                                        "Have gpsd on the computer also listen on the container network's address, or run the relay beside MeshFu "
                                        "(see \"GPS and cellular modems\" in the container guide)." % addr)
                elif in_container() and (addr.startswith("/") or addr.startswith("serial:")) and not os.path.exists(addr.replace("serial:", "", 1)):
                    self.notes[kind] = ("%s is not inside MeshFu's container. Pass the device into the container, or read it through gpsd on the computer "
                                        "(see \"GPS and cellular modems\" in the container guide)." % addr.replace("serial:", "", 1))
            finally:
                for end in (writer, pipe):               # the old connection is closed before a new one is opened
                    if end is not None:
                        try:
                            end.close()
                        except Exception:
                            pass
            await asyncio.sleep(20)

    async def _serial(self, device):
        """A reader on the device, and the pipe to close when done with it."""
        loop = asyncio.get_running_loop()
        reader = asyncio.StreamReader()
        f = await loop.run_in_executor(None, lambda: open(device, "rb", buffering=0))
        try:
            pipe, _ = await loop.connect_read_pipe(lambda: asyncio.StreamReaderProtocol(reader), f)
        except BaseException:
            f.close()
            raise
        return reader, pipe

    async def _modem(self):
        while True:
            try:
                proc = await asyncio.create_subprocess_exec(self._mmcli, "-m", "any", "--location-get", "-J", stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
                try:
                    out, err = await asyncio.wait_for(proc.communicate(), self.modem_timeout)
                except BaseException:
                    # a hung mmcli (ModemManager stuck) is stopped, not left running beside the next one
                    if proc.returncode is None:
                        try:
                            proc.kill()
                        except ProcessLookupError:
                            pass
                    raise
                fix, words = parse_mmcli(out.decode("utf-8", "replace")) if proc.returncode == 0 else (None, "No modem found")
                if proc.returncode != 0 and not_allowed(err.decode("utf-8", "replace")):
                    # the modem is there, but ModemManager answers only root and people logged in at the computer
                    words = MODEM_NOT_ALLOWED
                elif proc.returncode != 0 and in_container() and not os.path.exists("/run/dbus/system_bus_socket"):
                    # ModemManager runs on the computer and answers over its system message bus, which the container has not got
                    words = ("ModemManager on the computer can't be reached from inside MeshFu's container. If gpsd on the computer reads the "
                             "modem's GPS, use the GPS (gpsd) source instead and disable this one (see \"GPS and cellular modems\" in the container guide).")
                self.notes["modem"] = words
                if fix:
                    self.offer("modem", fix["lat"], fix["lon"], fix.get("alt"))
            except asyncio.CancelledError:
                raise
            except Exception as e:
                self.notes["modem"] = "Could not query the modem (%s)" % (str(e)[:80] or e.__class__.__name__)
            await asyncio.sleep(30)
