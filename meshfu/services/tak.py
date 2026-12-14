"""The TAK gateway: mesh nodes as markers in ATAK, WinTAK and iTAK, and TAK users on this map.

TAK speaks Cursor on Target (CoT): small XML events over a stream. Two ways out, one at a time:
  serve   "TAK devices", the server part of SifuTAK: TAK clients on the local network connect straight to this
          server, over TLS with certificates made here (each device gets a ready-made package to import) or, on a
          trusted network, plain TCP. Connected clients are passed each other's events, as a TAK server does;
  relay   this server connects to an outside TAK server (the uplink).
Both run at once (decided 2026-12-13; until then connecting outside paused serve). What passes between them is gated
by an administrator, each way, by kind and by group (services/tak_uplink.py): devices' positions, markers, chat for
everyone and alerts, what plugins show, and MeshFu's own mesh nodes and drawings. Who sees whom here is decided by
groups and roles (services/tak_groups.py).
serve also needs its feature enabled (self.allowed, the "TAK devices" switch in the Plugin manager).
Nothing leaves until a radio is opted in. A node is sent where the map of "every channel" shows it, with how
rough that position is, and goes stale by itself if it is not heard of again. What TAK users report of themselves
is kept as "units" for the map here.

Chat: one mesh channel can be tied to TAK's shared room, "All Chat Rooms". Out: what is heard on the channel is
said in the room with the sender's name in front. Both: what TAK users say in the room also goes onto the channel
as "»TAK Name: words", cut to one packet and through the radio's airtime gate. Direct chat stays where it is.

Shapes: what people draw on the map here (a flood, a fire line, a search area, a shared pin) goes to TAK as a
drawing or a spot marker, is sent again now and then so that it does not expire, and is deleted in TAK when it
is deleted here. Shapes and markers that TAK users draw are kept, while they are current, for the map here."""
import asyncio, ssl, time
import xml.etree.ElementTree as ET
from xml.sax.saxutils import escape, quoteattr

from .. import __version__
from . import tak_route as R
from . import tak_uplink as U

UNKNOWN = "9999999.0"
RESEND_S, STALE_S = 60, 300
SHAPES_EVERY, SHAPE_STALE_S, MAX_SHAPES_IN = 10, 86400, 500        # drawings go out on every tenth beat and last a day unless sent again
MAX_UNITS, MAX_UNIT_STALE_S = 2000, 86400                           # a sender cannot fill memory with new uids, or keep one on the map for years
# files: the devices' own web door for files (services/tak_api.py), open while devices are let in. TAK apps look for it
# on 8443 beside a TLS stream and on 8080 beside a plain one, so those are the ports unless an administrator moves them.
DEFAULTS = {"callsign": "MeshFu", "serve": {"on": False, "port": 8087, "tls": False}, "relay": {"on": False, "host": "", "port": 8087, "tls": False}, "radios": {},
            "files": {"on": True, "port": 8443, "plain_port": 8080},
            "enroll": {"on": False, "port": 8446},       # the door where a device asks for its own certificate (services/tak_enroll.py); with TLS only
            "chat": {"mode": "off", "radio": "", "channel": 0}, "share_self": "exact", "node_precision": "as_heard", "shapes": True,
            "uplink": U.defaults()}                      # what passes between this server and the outside one, each way (services/tak_uplink.py)
UP_KIND = {"positions": "position", "markers": "marker", "chat": "chat", "alerts": "alert"}      # the uplink's kinds as the groups name them
ROOM = "All Chat Rooms"
MARK = "»TAK "
CHAT_GAP_S = 10                     # at most one line from TAK onto the mesh in this time


def chat_event(uid, callsign, message_id, words, now, fix=None):
    """A line said by this server in TAK's shared room."""
    mid = "meshfu-%s" % message_id
    detail = ('<__chat parent="RootContactGroup" groupOwner="false" messageId=%s chatroom=%s id=%s senderCallsign=%s>'
              '<chatgrp uid0=%s uid1=%s id=%s/></__chat><link uid=%s type="a-f-G-U-C" relation="p-p"/><remarks source=%s to=%s time=%s>%s</remarks>'
              % (quoteattr(mid), quoteattr(ROOM), quoteattr(ROOM), quoteattr(callsign), quoteattr(uid), quoteattr(ROOM), quoteattr(ROOM),
                 quoteattr(uid), quoteattr("BAO.F.ATAK." + uid), quoteattr(ROOM), quoteattr(stamp(now)), escape(words)))
    return event("GeoChat.%s.%s.%s" % (uid, ROOM, mid), "b-t-f", fix["lat"] if fix else 0.0, fix["lon"] if fix else 0.0, now, now + 86400, detail, how="h-g-i-g-o")


def read_chat(xml):
    """A chat line said in the shared room by a TAK user -> (message id, callsign, words), or None."""
    if len(xml) > 65536 or b"b-t-f" not in xml or b"<!DOCTYPE" in xml or b"<!ENTITY" in xml:
        return None
    try:
        ev = ET.fromstring(xml)
    except ET.ParseError:
        return None
    chat, remarks = ev.find("detail/__chat"), ev.find("detail/remarks")
    if ev.get("type") != "b-t-f" or chat is None or remarks is None or chat.get("chatroom") != ROOM:
        return None                              # a private conversation between TAK users stays in TAK
    mid, words = chat.get("messageId") or ev.get("uid") or "", (remarks.text or "").strip()
    if not words or mid.startswith("meshfu-") or words.startswith("»"):
        return None
    return mid, (chat.get("senderCallsign") or "TAK")[:40], words


def to_mesh(sender, words, limit=200):
    text = "%s%s: %s" % (MARK, sender, " ".join(words.split()))
    raw = text.encode("utf-8")
    return text if len(raw) <= limit else raw[:limit - 3].decode("utf-8", "ignore") + "…"


def stamp(t):
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(t)) + ".%03dZ" % (int(t * 1000) % 1000)


def unstamp(s):
    try:
        import calendar
        return calendar.timegm(time.strptime(s.split(".")[0].rstrip("Z"), "%Y-%m-%dT%H:%M:%S"))
    except (ValueError, AttributeError):
        return None


def error_meters(precision):
    """How far off a position may be, from the bits of it that were sent: 32 bits is exact, 13 bits is within about 3 km."""
    if precision is None or precision >= 32:
        return 10.0
    if precision <= 0:
        return None
    return round(23_600_000 / 2 ** precision, 1)


def event(uid, kind, lat, lon, now, stale, detail, how="m-g", hae=None, ce=None):
    return ('<?xml version="1.0" encoding="UTF-8"?><event version="2.0" uid=%s type=%s how=%s time=%s start=%s stale=%s>'
            '<point lat="%.7f" lon="%.7f" hae="%s" ce="%s" le="%s"/><detail>%s</detail></event>'
            % (quoteattr(uid), quoteattr(kind), quoteattr(how), quoteattr(stamp(now)), quoteattr(stamp(now)), quoteattr(stamp(stale)),
               lat, lon, UNKNOWN if hae is None else "%.1f" % hae, UNKNOWN if ce is None else "%.1f" % ce, UNKNOWN, detail)).encode("utf-8")


NODE_KINDS = {"adsb": "a-n-A-C-F", "ais": "a-n-S-X-M"}      # what a receive-only radio hears is not one of ours: a neutral aircraft, a neutral vessel


def node_event(n, label, now, kind="a-f-G-U-C"):
    """The marker for one mesh node, or None when it has no place to show. kind: its CoT type (a friendly unit for a
    mesh node; an aircraft or a ship heard by a receiver is shown as what it is, and as neutral)."""
    corrected = n.get("pin_lat") is not None
    lat, lon = (n["pin_lat"], n["pin_lon"]) if corrected else (n.get("lat"), n.get("lon"))
    if lat is None or lon is None:
        return None
    ago = max(0, int(now - (n.get("last_heard") or now)))
    heard = "just now" if ago < 60 else "%d min ago" % (ago // 60) if ago < 3600 else "%d h ago" % (ago // 3600)
    ce = 10.0 if corrected else error_meters(n.get("precision"))
    if ce is None:
        return None                              # the node shares no position
    words = "%s; heard %s" % (label, heard)
    if corrected:
        words += "; position corrected by hand"
    elif ce > 10:
        words += "; position given to within about %s" % ("%.0f km" % (ce / 1000) if ce >= 1000 else "%.0f m" % ce)
    name = n.get("nickname") or n.get("long_name") or n.get("short_name") or n["node_id"][:12]
    detail = "<contact callsign=%s/>" % quoteattr(name)
    if n.get("battery") is not None:
        detail += '<status battery="%d"/>' % max(0, min(100, round(n["battery"])))
    detail += '<precisionlocation geopointsrc=%s altsrc="???"/><remarks>%s</remarks>' % (quoteattr("USER" if corrected else "GPS"), escape(words))
    return event("meshfu-%s-%s" % (n["radio_id"], n["node_id"].lstrip("!")), kind, lat, lon, now, now + STALE_S, detail,
                 how="h-e" if corrected else "m-g", hae=None if corrected else n.get("alt"), ce=ce)


def self_event(callsign, now, fix=None):
    """This server's own presence. A TAK server keeps a connection's other events only after one of these."""
    detail = ('<takv device="MeshFu" platform="meshfu" os="Linux" version=%s/><contact callsign=%s endpoint="*:-1:stcp"/><uid Droid=%s/>'
              '<__group name="Cyan" role="Team Member"/>' % (quoteattr(__version__), quoteattr(callsign), quoteattr(callsign)))
    return event("meshfu-server-" + callsign, "a-f-G-U-C", fix["lat"] if fix else 0.0, fix["lon"] if fix else 0.0, now, now + STALE_S, detail,
                 how="h-e" if fix else "h-g-i-g-o", ce=50.0 if fix else None)


def read_unit(xml):
    """One CoT event from a TAK user -> {uid, callsign, lat, lon, t, stale, team}, or None when it is not someone's own position."""
    if len(xml) > 65536 or b"<!DOCTYPE" in xml or b"<!ENTITY" in xml:
        return None
    try:
        ev = ET.fromstring(xml)
    except ET.ParseError:
        return None
    pt, uid, kind = ev.find("point"), ev.get("uid") or "", ev.get("type") or ""
    if ev.tag != "event" or pt is None or not uid or not kind.startswith("a-") or uid.startswith("meshfu-"):
        return None
    try:
        lat, lon = float(pt.get("lat")), float(pt.get("lon"))
    except (TypeError, ValueError):
        return None
    if not (-90 <= lat <= 90 and -180 <= lon <= 180) or (lat == 0 and lon == 0):
        return None
    contact, group = ev.find("detail/contact"), ev.find("detail/__group")
    return {"uid": uid[:120], "callsign": ((contact.get("callsign") if contact is not None else "") or uid)[:60], "lat": lat, "lon": lon, "kind": kind[:40],
            "t": time.time(), "stale": min(unstamp(ev.get("stale")) or time.time() + STALE_S, time.time() + MAX_UNIT_STALE_S), "team": (group.get("name") if group is not None else "") or ""}


# ---- drawings and markers
def argb(color, alpha=255):
    """'#rrggbb' -> the signed whole number TAK uses for a color."""
    try:
        v = (alpha << 24) | int(str(color).lstrip("#")[:6], 16)
    except ValueError:
        v = (alpha << 24) | 0xD0245A
    return v - (1 << 32) if v >= 1 << 31 else v


def color_of(value, default="#0b61d8"):
    try:
        return "#%06x" % (int(float(value)) & 0xFFFFFF)
    except (TypeError, ValueError):
        return default


def shape_event(uid, feature, now, stale=None):
    """One drawing as a CoT event: a point is a spot marker, a line or an area is a TAK drawing. None when it cannot be drawn."""
    g, p = feature.get("geometry") or {}, feature.get("properties") or {}
    name, color = str(p.get("name") or "Drawing")[:60], p.get("color") or "#d0245a"
    words = "; ".join(w for w in (p.get("kind_name"), p.get("note"), ("drawn by %s" % p["who"]) if p.get("who") else "") if w)
    tail = "<contact callsign=%s/><remarks>%s</remarks><archive/>" % (quoteattr(name), escape(words))
    stale = stale or now + SHAPE_STALE_S
    if g.get("type") == "Point":
        lon, lat = g["coordinates"][:2]
        c = argb(color)
        return event(uid, "b-m-p-s-m", lat, lon, now, stale, '<color argb="%d"/><usericon iconsetpath="COT_MAPPING_SPOTMAP/b-m-p-s-m/%d"/>%s' % (c, c, tail), how="h-g-i-g-o")
    pts = g.get("coordinates") if g.get("type") == "LineString" else (g.get("coordinates") or [[]])[0] if g.get("type") == "Polygon" else None
    if not pts or len(pts) < 2:
        return None
    area = g["type"] == "Polygon"
    ring = pts[:-1] if area and pts[0] == pts[-1] else pts
    lat, lon = sum(q[1] for q in ring) / len(ring), sum(q[0] for q in ring) / len(ring)
    links = "".join('<link point="%.7f,%.7f"/>' % (q[1], q[0]) for q in pts)
    detail = '%s<strokeColor value="%d"/><strokeWeight value="3.0"/><fillColor value="%d"/><labels_on value="true"/>%s' % (links, argb(color), argb(color, 0x40 if area else 0), tail)
    return event(uid, "u-d-f", lat, lon, now, stale, detail, how="h-e")


def delete_event(uid, now):
    """Tells TAK devices to take a drawing or marker off their maps."""
    return event("%s-gone-%d" % (uid, now), "t-x-d-d", 0.0, 0.0, now, now + 60, '<link uid=%s relation="none" type="none"/><__forcedelete/>' % quoteattr(uid), how="h-g-i-g-o")


def _circle(lat, lon, major, minor, angle, n=48):
    import math
    out, a = [], math.radians(angle)
    for i in range(n):
        t = 2 * math.pi * i / n
        x, y = major * math.cos(t), minor * math.sin(t)
        east, north = x * math.sin(a) + y * math.cos(a), x * math.cos(a) - y * math.sin(a)
        out.append([lon + east / (111320 * max(0.01, math.cos(math.radians(lat)))), lat + north / 110540])
    return out + [out[0]]


def read_shape(xml):
    """A drawing or marker from a TAK user -> ("add", GeoJSON feature), ("remove", uid) or None."""
    if len(xml) > 262144 or b"<!DOCTYPE" in xml or b"<!ENTITY" in xml:
        return None
    try:
        ev = ET.fromstring(xml)
    except ET.ParseError:
        return None
    uid, kind, detail, pt = ev.get("uid") or "", ev.get("type") or "", ev.find("detail"), ev.find("point")
    if ev.tag != "event" or not uid or detail is None:
        return None
    if kind == "t-x-d-d":
        link = detail.find("link")
        return ("remove", link.get("uid")[:120]) if link is not None and link.get("uid") else None
    if uid.startswith("meshfu-") or pt is None or not (kind.startswith("u-d-") or kind.startswith("b-m-p")):
        return None
    try:
        lat, lon = float(pt.get("lat")), float(pt.get("lon"))
        pts = []
        for link in detail.findall("link"):
            if link.get("point"):
                f = link.get("point").split(",")
                pts.append([float(f[1]), float(f[0])])
        ell = detail.find("shape/ellipse")
        if ell is not None:
            pts, closed = _circle(lat, lon, float(ell.get("major")), float(ell.get("minor")), float(ell.get("angle") or 0)), True
        else:
            closed = len(pts) >= 3 and (kind == "u-d-r" or pts[0] == pts[-1])
    except (TypeError, ValueError, IndexError):
        return None
    if any(not (-90 <= q[1] <= 90 and -180 <= q[0] <= 180) for q in pts) or len(pts) > 2000 or not (-90 <= lat <= 90 and -180 <= lon <= 180):
        return None
    if kind.startswith("b-m-p") or not pts:
        if kind.startswith("u-d-") or (lat == 0 and lon == 0):
            return None
        geometry = {"type": "Point", "coordinates": [lon, lat]}
    elif closed:
        geometry = {"type": "Polygon", "coordinates": [pts if pts[0] == pts[-1] else pts + [pts[0]]]}
    elif len(pts) >= 2:
        geometry = {"type": "LineString", "coordinates": pts}
    else:
        return None
    contact, remarks, stroke, col = detail.find("contact"), detail.find("remarks"), detail.find("strokeColor"), detail.find("color")
    color = color_of(stroke.get("value")) if stroke is not None else color_of(col.get("argb")) if col is not None else "#0b61d8"
    return ("add", {"type": "Feature", "geometry": geometry, "properties": {
        "uid": uid[:120], "name": ((contact.get("callsign") if contact is not None else "") or "TAK drawing")[:60], "note": ((remarks.text if remarks is not None else "") or "")[:500],
        "color": color, "kind": kind[:40], "t": time.time(), "stale": unstamp(ev.get("stale")) or time.time() + SHAPE_STALE_S}})


def split_events(buf):
    """Whole events at the front of a byte stream -> ([events], what is left)."""
    out = []
    while True:
        end = buf.find(b"</event>")
        if end < 0:
            return out, buf[-70000:]
        chunk, buf = buf[:end + 8], buf[end + 8:]
        start = chunk.find(b"<event")
        if start >= 0:
            out.append(chunk[start:])


class Tak:
    def __init__(self, cfg, store, radios, location):
        self.cfg, self.store, self.radios, self.location = cfg, store, radios, location
        self.conf = {k: (dict(v) if isinstance(v, dict) else v) for k, v in dict(DEFAULTS, **(store.pref("tak") or {})).items()}
        self.units, self.clients, self.note = {}, {}, {"serve": "", "relay": ""}
        self.repeated = R.Alerts()               # the alerts this server repeats until they are cancelled (services/tak_route.py)
        import threading
        from .tak_things import Things
        self.things, self._things_mu = Things(), threading.Lock()      # what plugins show to devices (services/tak_things.py)
        self.taps = {}                           # plugin id -> fn(data): plugins told what devices report (ctx.on("tak", ...))
        self.plugin_on = lambda pid: True        # set by the app: is that plugin still enabled
        import os as _os
        from .tak_files import Files
        from .tak_api import TakApi
        from .tak_http import Http
        self.files = Files(_os.path.join(cfg.data_dir, "tak", "files"))
        self.api = TakApi(self.files, lambda: list(self.clients.values()), __version__)
        self.api.changed = lambda: radios.hub.publish(None, "tak", {"files": True})
        from .tak_missions import Missions        # shared folders of map items and files (Data Sync): services/tak_missions.py
        self.missions = Missions(_os.path.join(cfg.data_dir, "tak", "missions"), self.files)
        self.files.keep = self.missions.hashes    # a file a mission holds is not let go by age
        self.missions.send = self._mission_send
        self.missions.on_change(lambda row: radios.hub.publish(None, "tak", {"missions": True}))
        from .tak_groups import Groups            # who sees whom, and what each member may do: services/tak_groups.py
        self.groups = Groups(lambda: store.pref("tak_groups"), lambda d: store.set_pref("tak_groups", d))
        self.groups.on_change(lambda: radios.hub.publish(None, "tak", {"groups": True}))
        self._thing_groups = {}                   # (plugin, thing id) -> the groups that see it (None: Everyone)
        self._alert_views = {}                    # an alert's event uid -> the View of the device that raised it
        self.gates = U.Gates(self.conf.get("uplink"))
        from .tak_certs import Certs
        from .tak_enroll import Enrollment
        self.certs = Certs(_os.path.join(cfg.data_dir, "tak"))
        self._http = Http(self._door, _os.path.join(cfg.data_dir, "tak", "files", ".incoming"), self.api.most_body, refused=self.certs.is_revoked)
        self.enroll = Enrollment(self.certs, lambda: store.pref("tak_enroll") or [], lambda rows: store.set_pref("tak_enroll", rows),
                                 audit=lambda text, detail: store.audit("TAK enrollment", text, detail), issued=self.certs.note_issued)
        self._enroll_http = Http(self.enroll.handle, _os.path.join(cfg.data_dir, "tak", "files", ".enrolling"), self.enroll.most_body)
        self.note["files"] = self.note["enroll"] = ""
        self.shapes_in, self.drawings, self._beats, self._loop = {}, None, 0, None         # drawings: set by the app, gives the map's drawings as GeoJSON
        self._server, self._tasks, self._relay_writer = None, [], None
        self._said, self._last_to_mesh = set(), 0
        self.account = None                      # services/takserver.py, when MeshFu is a user of a standard TAK Server
        self.allowed = lambda: True              # the "TAK devices" feature's switch (set by the app)
        self.alerts = None                       # services/incidents.py: where a device's alert becomes an incident (set by the app)
        radios.hub.listeners.append(self._on_event)

    def outside(self):
        """The outside TAK server MeshFu is set to connect to (its host), or ""."""
        r = self.conf["relay"]
        return r["host"] if r["on"] and r["host"] else ""

    def files_port(self):
        """The port of the devices' door for files as things stand: beside a TLS stream or beside a plain one."""
        return self.conf["files"]["port" if self.conf["serve"].get("tls") else "plain_port"]

    def paused(self):
        """Never since 2026-12-13: this server keeps serving its devices while connected outside (the uplink)."""
        return False

    def view(self):
        now = time.time()
        self.units = {k: u for k, u in self.units.items() if u["stale"] > now}
        self.shapes_in = {k: f for k, f in self.shapes_in.items() if f["properties"]["stale"] > now}
        return {"shapes": self.conf.get("shapes", True), "shapes_in": list(self.shapes_in.values()),
                "paused": False, "outside": self.outside(), "devices": bool(self.allowed()),
                "uplink": self.gates.conf, "uplink_says": U.describe(self.gates.conf, {g["id"]: g["name"] for g in self.groups.view()["groups"]}), "files": dict(self.conf["files"], port_now=self.files_port()),
                "enroll": dict(self.conf["enroll"]),
                "callsign": self.conf["callsign"], "serve": self.conf["serve"], "relay": self.conf["relay"], "radios": self.conf["radios"], "note": self.note, "chat": self.conf["chat"], "share_self": self.conf.get("share_self", "exact"),
                "clients": [dict({k: c.get(k, "") for k in ("peer", "since", "callsign", "uid", "team", "role", "app", "device", "battery", "last", "cert")},
                                 groups=sorted(self._view(c)["groups"]), listed=bool(self._view(c).get("listed"))) for c in list(self.clients.values())],
                "units": list(self.units.values()), "things": self.things.view()}

    async def configure(self, body):
        if isinstance(body.get("uplink"), dict):     # what passes each way: no restart, nobody is disconnected for it
            known = {g["id"] for g in self.groups.view()["groups"]}
            self.gates.conf = self.gates.clean(body["uplink"], known=known)
            self.conf["uplink"] = self.gates.conf
            if set(body) == {"uplink"}:
                self.store.set_pref("tak", self.conf)
                return
        if "callsign" in body:
            self.conf["callsign"] = "".join(c for c in str(body["callsign"]) if c.isalnum() or c in "-_ ")[:30] or "MeshFu"
        for part in ("serve", "relay"):
            if isinstance(body.get(part), dict):
                cur = dict(self.conf[part])
                for k, v in body[part].items():
                    if k in ("on", "tls"):
                        cur[k] = bool(v)
                    elif k == "port":
                        if not 1024 <= int(v) <= 65535:
                            raise ValueError("A port must be a number from 1024 to 65535.")
                        cur[k] = int(v)
                    elif k == "host" and part == "relay":
                        cur[k] = str(v or "").strip()[:200]
                self.conf[part] = cur
        if isinstance(body.get("files"), dict):
            cur = dict(self.conf["files"])
            for k, v in body["files"].items():
                if k == "on":
                    cur[k] = bool(v)
                elif k in ("port", "plain_port"):
                    if not 1024 <= int(v) <= 65535:
                        raise ValueError("A port must be a number from 1024 to 65535.")
                    cur[k] = int(v)
            if self.conf["serve"]["port"] in (cur["port"], cur["plain_port"]):
                raise ValueError("The port for files must differ from the port devices connect on.")
            self.conf["files"] = cur
        if isinstance(body.get("enroll"), dict):
            cur = dict(self.conf["enroll"])
            for k, v in body["enroll"].items():
                if k == "on":
                    cur[k] = bool(v)
                elif k == "port":
                    if not 1024 <= int(v) <= 65535:
                        raise ValueError("A port must be a number from 1024 to 65535.")
                    cur[k] = int(v)
            if cur["port"] in (self.conf["serve"]["port"], self.conf["files"]["port"], self.conf["files"]["plain_port"]):
                raise ValueError("The port for enrollment must differ from the other ports of TAK devices.")
            self.conf["enroll"] = cur
        if isinstance(body.get("chat"), dict):
            c = dict(self.conf["chat"], **{k: body["chat"][k] for k in ("mode", "radio", "channel") if k in body["chat"]})
            if c["mode"] not in ("off", "out", "both"):
                raise ValueError("Chat mode must be off, out or both.")
            c["channel"] = int(c.get("channel") or 0)
            self.conf["chat"] = c
        if "share_self" in body:
            if body["share_self"] not in ("exact", "1km", "10km", "off"):
                raise ValueError("Share the home base as exact, 1km, 10km or off.")
            self.conf["share_self"] = body["share_self"]
        if "shapes" in body:
            self.conf["shapes"] = bool(body["shapes"])
        if isinstance(body.get("radios"), dict):
            self.conf["radios"] = {str(k): True for k, v in body["radios"].items() if v}
        self.store.set_pref("tak", self.conf)
        await self.restart()

    # ---- life
    async def start(self):
        await self.restart()

    async def restart(self):
        await self.close()
        loop = asyncio.get_running_loop()
        self._loop = loop
        if self.conf["serve"]["on"] and not self.allowed():
            self.note["serve"] = ""                  # the feature is disabled: nothing listens, and the setting waits
        elif self.conf["serve"]["on"]:
            try:
                ctx = None
                if self.conf["serve"].get("tls"):
                    self.certs.ensure([self.cfg.host])
                    ctx = self.certs.server_context()
                self._server = await asyncio.start_server(self._client, self.cfg.host, self.conf["serve"]["port"], ssl=ctx)
                self.note["serve"] = "Listening on %s port %d%s" % (self.cfg.host, self.conf["serve"]["port"], ", TLS: only devices with a certificate issued here" if ctx else ", plain TCP")
            except OSError as e:
                self.note["serve"] = "Could not listen on port %d: %s" % (self.conf["serve"]["port"], e)
            self.note["files"] = ""
            if self._server and self.conf["files"]["on"]:           # the devices' door for files: the same certificates, a port of its own
                try:
                    self.api.scheme = "https" if ctx else "http"
                    await self._http.start(self.cfg.host, self.files_port(), ctx)
                    self.note["files"] = "Files on port %d" % self.files_port()
                except OSError as e:
                    self.note["files"] = "Could not listen for files on port %d: %s" % (self.files_port(), e)
            self.note["enroll"] = ""
            if self._server and ctx and self.conf["enroll"]["on"]:  # where a device asks for its own certificate: it has none yet, so this door asks for none
                try:
                    await self._enroll_http.start(self.cfg.host, self.conf["enroll"]["port"], self.certs.enroll_context())
                    self.note["enroll"] = "Enrollment on port %d" % self.conf["enroll"]["port"]
                except OSError as e:
                    self.note["enroll"] = "Could not listen for enrollment on port %d: %s" % (self.conf["enroll"]["port"], e)
        else:
            self.note["serve"] = ""
        if self.conf["relay"]["on"] and self.conf["relay"]["host"]:
            self._tasks.append(loop.create_task(self._relay()))
        else:
            self.note["relay"] = ""
        self._tasks.append(loop.create_task(self._beat()))
        self._tasks.append(loop.create_task(self._repeat()))

    async def close(self):
        for t in self._tasks:
            t.cancel()
        self._tasks = []
        if self._server:
            self._server.close()
            self._server = None
        await self._http.close()
        await self._enroll_http.close()
        self.note["files"] = self.note["enroll"] = ""
        for c in list(self.clients.values()):
            c["writer"].close()
        self.clients = {}
        if self._relay_writer:                   # relay off, settings changed or dark: the outside server must lose us now, not at its next write
            self._relay_writer.close()
            self._relay_writer = None

    # ---- what goes out
    def _shape_uid(self, drawing_id):
        return "meshfu-draw-%s-%s" % (self.conf["callsign"].replace(" ", "_"), drawing_id)

    def shape_events(self, now=None, only=None):
        """The map's drawings as events; only: just the drawing with that id."""
        if not self.conf.get("shapes", True) or not self.drawings:
            return []
        now, out = now or time.time(), []
        for f in self.drawings()["features"]:
            if only is None or f["id"] == only:
                ev = shape_event(self._shape_uid(f["id"]), f, now)
                if ev:
                    out.append(ev)
        return out

    def events(self, now=None, shapes=False):
        now = now or time.time()
        fix = self.location.best if self.location else None
        how = self.conf.get("share_self", "exact")
        if fix and how == "off":
            fix = None                               # TAK users see that MeshFu is there, not where
        elif fix and how != "exact":
            from .location import blur
            lat, lon = blur(fix["lat"], fix["lon"], {"1km": 1000, "10km": 10000}.get(how, 1000))
            fix = dict(fix, lat=lat, lon=lon)
        out = [self_event(self.conf["callsign"], now, fix)]
        for rid in self.conf["radios"]:
            radio = self.store.radio(rid)
            if not radio:
                continue
            for n in self.store.nodes(rid, since=now - 86400):
                ev = node_event(n, radio["label"] or rid, now, NODE_KINDS.get(radio.get("protocol"), "a-f-G-U-C"))
                if ev:
                    out.append(ev)
        if shapes:
            out += self.shape_events(now)
        return out

    async def _send(self, writer, events):
        writer.write(b"".join(events))
        await asyncio.wait_for(writer.drain(), 10)

    async def _beat(self):
        while True:
            await asyncio.sleep(RESEND_S)
            self._beats += 1
            events = self.events(shapes=self._beats % SHAPES_EVERY == 0)
            seeing = set(self._to_groups())          # MeshFu's own events: to the groups chosen for them
            for key, c in list(self.clients.items()):
                if key not in seeing:
                    continue
                try:
                    await self._send(c["writer"], events)
                except Exception:
                    c["writer"].close()
                    self.clients.pop(key, None)
            if self._relay_writer:                   # up: this server always (so the outside server knows who speaks); the mesh by its gate
                await self._up(events if self.gates.up_mesh() else events[:1], note=True)

    # ---- chat
    def _on_event(self, radio_id, kind, data):
        if kind == "drawings" and data and self.conf.get("shapes", True) and (self.clients or self._relay_writer):
            now = time.time()
            evs = [delete_event(self._shape_uid(data["removed"]), now)] if data.get("removed") else self.shape_events(now, only=data.get("changed"))
            if evs and self._loop:
                asyncio.run_coroutine_threadsafe(self._say(evs), self._loop)       # drawings are saved off the event loop
            return
        c = self.conf["chat"]
        if kind != "message" or c["mode"] == "off" or radio_id != c["radio"] or not data or data.get("direction") != "rx":
            return
        if data.get("peer") is not None or data.get("channel") != c["channel"] or (data.get("text") or "").startswith("»"):
            return
        from .bridges import MACHINE
        if MACHINE.match(data.get("text") or ""):    # a plugin's own line for another server's plugin: not people's words for TAK's room
            return
        n = self.store.node(radio_id, data["from_id"]) if data.get("from_id") else None
        who = (n or {}).get("nickname") or (n or {}).get("long_name") or data.get("from_name") or "someone"
        ev = chat_event("meshfu-server-" + self.conf["callsign"], self.conf["callsign"], data["id"], "%s: %s" % (who, data["text"]), time.time(), self.location.best if self.location else None)
        asyncio.get_running_loop().create_task(self._say([ev], kind="chat"))

    async def _say(self, events, skip=None, outside=True, groups=None, kind="marker"):
        """To the devices connected here that see these events (groups None: those MeshFu's own events go to; a
        plugin's thing: its groups), and to the outside server when asked."""
        seeing = set(self._to_groups(groups, kind))
        for key, cl in list(self.clients.items()):
            if cl is not skip and key in seeing:
                try:
                    await self._send(cl["writer"], events)
                except Exception:
                    pass
        if self._relay_writer and (outside is True and self.gates.up_mesh() or outside == "plugin"):
            await self._up(list(events), note=True)

    async def _chat_in(self, xml):
        c = self.conf["chat"]
        got = read_chat(xml)
        if not got or c["mode"] != "both" or got[0] in self._said:
            return
        self._said.add(got[0])
        if len(self._said) > 2000:
            self._said.clear()
        now = time.time()
        if now - self._last_to_mesh < CHAT_GAP_S:
            self.note["chat"] = "A TAK message was dropped: more than one in %d s" % CHAT_GAP_S
            return
        self._last_to_mesh = now
        try:
            limit = self.radios.proc(c["radio"]).about.get("max_text") or 200
            await self.radios.send_text(c["radio"], to_mesh(got[1], got[2], limit), channel=c["channel"], relay="tak|%s" % got[1], automatic=True)
            self.note["chat"] = "Relayed a message from %s" % got[1]
        except Exception as e:
            self.note["chat"] = "A TAK message was not relayed: %s" % (str(e)[:100] or "error")

    # ---- what comes in
    def _take(self, xml, client=None):
        if client is not None and not self._from_device(xml, client):
            return                                   # answered here, meant for one device only, or not an event at all
        if b"b-t-f" in xml:
            asyncio.get_running_loop().create_task(self._chat_in(xml))
        got = read_shape(xml)
        if got:
            if got[0] == "remove":
                changed = self.shapes_in.pop(got[1], None) is not None
            else:
                changed = len(self.shapes_in) < MAX_SHAPES_IN or got[1]["properties"]["uid"] in self.shapes_in
                if changed:
                    self.shapes_in[got[1]["properties"]["uid"]] = got[1]
            if changed:
                self.radios.hub.publish(None, "tak", {"shapes": len(self.shapes_in)})
            return
        u = read_unit(xml)
        if u:
            if u["uid"] not in self.units and len(self.units) >= MAX_UNITS:
                now = time.time()
                self.units = {k: v for k, v in self.units.items() if v["stale"] > now}
                if len(self.units) >= MAX_UNITS:
                    return                       # full of live units: updates to known ones still count
            self.units[u["uid"]] = u
            self.radios.hub.publish(None, "tak", {"unit": u})

    # ---- groups: who sees whom (services/tak_groups.py)
    def _view(self, c):
        """The groups a connected device is in, as of the latest change (made again when it is out of date)."""
        v = c.get("view")
        if self.groups.stale(v):
            v = c["view"] = self.groups.device_view(c)
        return v

    def _cands(self, sender=None):
        """The connected devices an event may go to, each with its View. While groups are in use, a device whose own
        report has not arrived yet (so its uid and callsign are not known) is given nothing: it might be listed by them."""
        open_ = self.groups.is_open()
        return {k: self._view(c) for k, c in list(self.clients.items()) if c is not sender and (open_ or c.get("uid"))}

    def _to_groups(self, groups=None, kind="marker"):
        """The connections that see what MeshFu itself or a plugin shows to those groups (None: MeshFu's own setting
        for its events; a plugin's thing without groups: Everyone)."""
        from .tak_groups import reach_things
        groups = self.groups.own_groups() if groups is None else groups
        return [k for k, v in self._cands().items() if reach_things(groups, v, kind)]

    async def _up(self, events, note=False):
        """To the outside server (the uplink). note: record each as gone up, so that its echo is not taken again (a
        device's event is recorded by the gate itself)."""
        if not self._relay_writer or not events:
            return
        if note:
            for xml in events:
                self.gates.echo.up(xml)
        try:
            await self._send(self._relay_writer, events)
        except Exception:
            self._relay_writer = None

    def _from_outside(self, xml):
        """An event from the outside server. False when it is not taken at all (our own coming back). Delivered to the
        devices here of the group the uplink's down gate names, never back to the device it is about."""
        head = R.read_any(xml)
        if head is None or self.gates.echo.went_up(head):
            return False
        uid, cs = head["uid"], self.conf["callsign"]
        if uid == "meshfu-server-" + cs or uid.startswith("meshfu-draw-%s-" % cs.replace(" ", "_")):
            return False                             # this server's own events, from another site of the same name or an echo
        grp = self.gates.down(head)
        km = UP_KIND.get(U.classify(head))
        if grp and km:
            from .tak_groups import reach_things
            keys = [k_ for k_, v in self._cands().items() if reach_things([grp], v, km) and self.clients.get(k_, {}).get("uid") != uid]
            if keys:
                asyncio.get_running_loop().create_task(self._forward(R.without_marti(xml), None, keys))
        return True

    def _welcome(self, client):
        """What a device is given when it is known: the mesh and drawings, the newest own report of each device it may
        see, and what plugins show to its groups (the official server's latest reachable reports)."""
        from .tak_groups import may_reach, reach_things
        v = self._view(client)
        client["welcomed"] = True
        out = self.events(shapes=True) if reach_things(self.groups.own_groups(), v) else []
        out += [c["sa"] for c in list(self.clients.values()) if c is not client and c.get("sa") and c.get("uid") and may_reach(self._view(c), v, "position")]
        self._things_now()                           # (it takes the things' lock itself)
        with self._things_mu:
            rows = list(self.things.rows.items())
        out += [r["xml"] for key, r in rows if reach_things(self._thing_groups.get(key), v)]
        return out

    async def _door(self, req):
        """What a device asks at the files door: a mission call is answered by the missions (in a thread: a password is
        checked slowly on purpose), everything else by the files door (services/tak_api.py)."""
        same = [c for c in self.clients.values() if req.device and c.get("cert") == req.device and c.get("uid")]
        if req.device:                               # a device that showed its certificate: what its role allows
            from .tak_groups import may
            from .tak_http import Reply
            v = self._view(same[0]) if len(same) == 1 else self.groups.device_view({"cert": req.device})
            making = req.method == "PUT" and req.path.count("/") == 4 and req.path.startswith("/Marti/api/missions/")
            if making and not may(v, "missions"):
                return Reply(403, "This device's role does not allow making missions.")
            if req.path.startswith(("/Marti/sync/", "/Marti/api/sync/")) and not may(v, "files"):
                return Reply(403, "This device's role does not allow files.")
        if req.path.startswith(("/Marti/api/missions", "/Marti/api/cot/xml/", "/Marti/api/sync/metadata/")):
            who = {"uid": "", "callsign": ""}
            if req.device:                           # a device that showed its certificate: the stream connection that showed the same one
                if len(same) == 1:
                    who = {"uid": same[0]["uid"], "callsign": same[0].get("callsign") or ""}
            got = await asyncio.to_thread(self.missions.handle, req, who)
            if got is not None:
                return got
        return self.api.handle(req)

    def _mission_send(self, xml, uids):
        """What a call at the door or an operator caused, to the devices it is for (by their uid); from any thread."""
        if not self._loop or not uids:
            return
        wanted = set(uids)
        keys = [k for k, c in list(self.clients.items()) if c.get("uid") in wanted]
        if keys:
            asyncio.run_coroutine_threadsafe(self._forward(xml, None, keys), self._loop)

    def _mission_out(self, got, client):
        """Deliver what the missions said an event or a change leads to: the item to the other live subscribers, the
        notices to whom each is for."""
        spawn = asyncio.get_running_loop().create_task
        by_uid = lambda uids: [k for k, c in self.clients.items() if c.get("uid") in set(uids)]
        if got.get("deliver") and got.get("to_uids"):
            keys = [k for k in by_uid(got["to_uids"]) if k != client["peer"]]
            if keys:
                spawn(self._forward(got["deliver"], client, keys))
        for x, uids in got.get("notices") or ():
            keys = by_uid(uids)
            if keys:
                spawn(self._forward(x, None, keys))

    def _from_device(self, xml, client):
        """An event from a connected device, as a TAK server treats it (services/tak_route.py). True when it is for
        everyone, and so also for the chat channel and the map here."""
        head = R.read_any(xml)
        if head is None:
            return False
        client["last"] = time.time()
        kind, spawn = head["type"], asyncio.get_running_loop().create_task
        if kind in R.CONTROL:                        # about the connection itself: answered or dropped here, never passed on
            if kind == R.PING:
                spawn(self._forward(R.pong(), None, [client["peer"]]))
            return False
        contact = head["contact"]
        if contact and contact["endpoint"] is not None and not client.get("uid"):
            client["uid"], client["callsign"] = head["uid"], contact["callsign"] or head["uid"]       # once for the connection, from its first report
            client.pop("view", None)                 # its uid and callsign may list it in groups
            self.missions.connected(client["uid"])
            self.radios.hub.publish(None, "tak", {"clients": len(self.clients)})
            if not client.get("welcomed"):
                spawn(self._send(client["writer"], self._welcome(client)))
        out = R.without_marti(xml)                   # as it is delivered: the addressees are the server's to read
        own = bool(contact and contact["callsign"] and contact["endpoint"] is not None and head["uid"] == client.get("uid"))
        if own:
            client["sa"], client["kind"] = out, kind                                               # its newest own report: what a device that connects later is given
            client.update(head["who"])
        me, cert = client.get("uid") or "", client.get("cert") or None
        from .tak_groups import kind_of, recipients, may_send
        view, k = self._view(client), kind_of(head, own)
        if any(t_ in ("mission", "mission-guid") for t_, _ in head["to"]):
            got = self.missions.from_stream(head, xml, me, cert=cert)   # to the mission's other subscribers only, never to everyone
            if got["ok"]:
                self._mission_out(got, client)
            cands = self._cands(client)
            others = list(recipients(view, {x: cands[x] for x in R.addressees(head["to"], self.clients) if x in cands}, k))
            if others:                               # a device named beside the mission in the same event
                spawn(self._forward(out, client, others))
            return False
        grp = next((v for t_, v in head["to"] if t_ == "group"), None)
        if grp is not None:                          # addressed to a group: its members only, and only from a member that may send to it
            if may_send(view, k, grp):
                keys = list(recipients(view, self._cands(client), k, grp))
                if keys:
                    spawn(self._forward(out, client, keys))
            return False
        if not own:
            got = self.missions.seen(head, xml, me, cert=cert)          # iTAK names an item at the door before (or after) its event
            if got:
                self._mission_out(got, client)
                return False
            if self.missions.strict and self.missions.holds(head["uid"]):
                return False                         # as the official server: a mission's item moves only through its mission
        if R.directed(head):                         # a direct chat, a file for one contact, a receipt: to those devices only
            cands = self._cands(client)                  # (and only those it shares a group with, as the official server)
            keys = list(recipients(view, {x: cands[x] for x in R.addressees(head["to"], self.clients) if x in cands}, k))
            if keys:
                spawn(self._forward(out, client, keys))
            mine = self.things.addressed(head["to"]) if may_send(view, k) else []     # and to the plugin behind a contact it made
            for row in mine:
                self._tell_addressed(row, head, out, client)
            if not keys and not mine and kind.startswith(R.CHAT) and kind != R.CHAT_FAILED:
                spawn(self._forward(R.failed_chat(xml), None, [client["peer"]]))                 # nobody it was for is here: the sender is told
            return False
        if head["alert"]:
            self._alert(head, out, client)
            self._alert_views[head["uid"]] = view    # repeated to whom the device's groups and role reach
        if self.taps:
            self._tell_all(head, out, client, own)
        if len(self.clients) > 1:                    # devices see each other, as through a TAK server: those that share a group
            keys = list(recipients(view, self._cands(client), k))
            if keys:
                spawn(self._forward(out, client, keys))
        if self._relay_writer:                       # and up to the outside server, as far as the uplink's gates let it
            km = UP_KIND.get(U.classify(head, client.get("uid")))
            if km and self.gates.up(head, view.send.get(km, ()), client.get("uid")):
                spawn(self._up([out]))
        return True

    def _alert(self, head, out, client):
        """A device's alert (911, ring the bell, in contact, geo-fence): repeated to every device until its cancel, as
        the official server does, and an incident here. A failure here must never stop the alert itself."""
        try:
            what, row = self.repeated.take(head, out, client.get("uid") or "", client.get("callsign") or "")
            if self.alerts is None or not what:
                return
            if what == "cancel":
                self.alerts.tak_clear(row["of"])
                return
            pt, lat, lon = head["ev"].find("point"), None, None
            try:
                lat, lon = float(pt.get("lat")), float(pt.get("lon"))
            except (TypeError, ValueError, AttributeError):
                pass
            name = next((c.get("callsign") for c in self.clients.values() if c.get("uid") == row["of"] and c.get("callsign")), None) or row["name"] or row["of"]
            self.alerts.tak_alert(row["of"], name[:60], row["kind"] or "Alert", lat, lon)
        except Exception:
            pass

    def stop_alerts(self, device_uid):
        """An operator resolved that device's alert here: it is no longer repeated, and every device is told it is cancelled."""
        rows = self.repeated.stop(device_uid)
        if rows and self._loop and self.clients:
            for r in rows:
                asyncio.run_coroutine_threadsafe(self._forward(R.cancel_event(r["uid"], r["name"]), None), self._loop)
        return len(rows)

    async def _repeat(self):
        """Alerts again, every few seconds, to every device: an alert lives ten seconds on a device unless it is repeated."""
        while True:
            await asyncio.sleep(R.ALERT_EVERY_S)
            for uid in [u for u in self._alert_views if u not in self.repeated.rows]:
                self._alert_views.pop(uid, None)
            if self.repeated.rows and self.clients:
                from .tak_groups import recipients
                cands = self._cands()
                for uid, row in list(self.repeated.rows.items()):
                    v = self._alert_views.get(uid)
                    keys = list(recipients(v, cands, "alert")) if v is not None else list(cands)
                    if keys:
                        await self._forward(R.restamped(row["xml"]), None, keys)

    async def _forward(self, xml, sender, only=None):
        """To every other device, or to the devices named (by their connection)."""
        for key, cl in list(self.clients.items()):
            if cl is not sender and (only is None or key in only):
                try:
                    await self._send(cl["writer"], [xml])
                except Exception:
                    pass

    def _gone(self, client):
        """A device disconnected: the others are told, so that it does not stay on their maps as if present."""
        uid = client.get("uid")
        if uid and not any(c.get("uid") == uid for c in self.clients.values()):
            self._tell({"what": "gone", "uid": uid, "callsign": client.get("callsign") or ""})
        if uid and client.get("sa") and self.clients and not any(c.get("uid") == uid for c in self.clients.values()):      # not when it is back already on a new connection
            from .tak_groups import recipients        # to those that could see it
            keys = list(recipients(self._view(client), self._cands(client), "position"))
            if keys:
                asyncio.get_running_loop().create_task(self._forward(R.gone_event(uid, client.get("kind")), None, keys))

    def package(self, name, host=None):
        """host: the address the person reached MeshFu at; used when MeshFu listens on every address (0.0.0.0, as in Docker)."""
        port = self.conf["serve"]["port"]
        addr = self.cfg.host
        if addr in ("0.0.0.0", "::", ""):
            addr = (host or "").strip("[]")
            if addr in ("", "0.0.0.0", "::", "localhost", "127.0.0.1", "::1"):
                raise ValueError("MeshFu cannot tell which address devices should use. Open MeshFu at this machine's network address (not localhost), then make the package again.")
        self.certs.ensure([self.cfg.host])
        files = self.conf.get("files") or {}
        return self.certs.client_package(name, addr, port, api_port=files.get("port") if files.get("on") else None)

    # ---- plugins: what they are told of the devices, what they show to them, what they say (plugin_host: ctx.tak_*)
    @staticmethod
    def _device(c):
        return {k: c.get(k) for k in ("uid", "callsign", "team", "role", "app", "device", "battery", "lat", "lon", "alt", "course", "speed", "since", "last")}

    def devices(self):
        """The devices connected now that have said who they are, each with the groups it sends to (out) and hears (in),
        by group name: what a plugin needs to pass on only the members of chosen groups (TAK over the mesh)."""
        out = []
        for c in list(self.clients.values()):
            if c.get("uid"):
                g = self._view(c)["groups"]
                names = {gid: row["name"] for gid, row in ((x["id"], x) for x in self.groups.view()["groups"])}
                out.append(dict(self._device(c), groups_out=sorted(names.get(gid, gid) for gid, e in g.items() if e["out"]),
                                groups_in=sorted(names.get(gid, gid) for gid, e in g.items() if e["in"])))
        return out

    def tap(self, plugin, fn):
        self.taps[plugin] = fn

    def _tell(self, data, only=None):
        for pid, fn in list(self.taps.items()):
            if (only is None or pid == only) and self.plugin_on(pid):
                try:
                    fn(data)
                except Exception:
                    pass

    def _tell_all(self, head, out, client, own):
        """An event meant for everyone, as plugins hear it: who reported, what was said in the shared room, anything else as it is."""
        try:
            who = {"uid": client.get("uid") or "", "callsign": client.get("callsign") or ""}
            if own:
                return self._tell({"what": "report", "device": self._device(client)})
            from .tak_things import read_chat_any
            said = read_chat_any(head["ev"]) if head["type"].startswith(R.CHAT) else None
            if said:
                return self._tell({"what": "chat", "to": None, "from": who, "text": said["text"], "id": said["id"], "room": said["room"]})
            if head["alert"]:
                return self._tell({"what": "alert", "from": who, "kind": head["alert"]["kind"], "cancel": head["alert"]["cancel"], "uid": head["uid"]})
            self._tell({"what": "event", "from": who, "type": head["type"], "uid": head["uid"], "xml": out.decode("utf-8", "replace")})
        except Exception:
            pass

    def _tell_addressed(self, row, head, out, client):
        """An event addressed to a contact a plugin made: to that plugin, and to no other."""
        try:
            from .tak_things import read_chat_any
            who = {"uid": client.get("uid") or "", "callsign": client.get("callsign") or ""}
            said = read_chat_any(head["ev"]) if head["type"].startswith(R.CHAT) and head["type"] == R.CHAT else None
            if said:
                self._tell({"what": "chat", "to": row["id"], "from": who, "text": said["text"], "id": said["id"], "room": said["room"]}, only=row["plugin"])
            elif not head["type"].startswith(R.CHAT):                               # receipts of its own lines are of no use to a plugin
                self._tell({"what": "event", "to": row["id"], "from": who, "type": head["type"], "uid": head["uid"], "xml": out.decode("utf-8", "replace")}, only=row["plugin"])
        except Exception:
            pass

    def _things_now(self):
        """What plugins show, to hand to a device that has just connected. Things of a plugin that is no longer enabled go."""
        with self._things_mu:
            for pid in {k[0] for k in self.things.rows}:
                if not self.plugin_on(pid):
                    self.things.drop_all(pid)
                    self.taps.pop(pid, None)
            return self.things.current()

    def _out(self, events, only=None, groups=False, kind="marker", plugin=None):
        """What a plugin shows or says, sent from any thread: to every device connected here, or to the devices named by
        their connection (only those whose groups see it). To an outside TAK server only when the uplink's plugins gate
        is on (off at first: an outside server did not ask for what they show, and much of it, aircraft and warnings,
        comes from sources with terms of their own); a line for one device never."""
        if not self._loop or not events:
            return
        if only is None:                             # groups False: Everyone (a plugin's thing without groups of its own)
            groups = [] if groups is False else groups
            up = "plugin" if plugin and self.gates.up_things(plugin, groups or None) else False      # up only by the plugins gate
            asyncio.run_coroutine_threadsafe(self._say(list(events), outside=up, groups=groups, kind=kind), self._loop)
        else:
            for xml in events:
                asyncio.run_coroutine_threadsafe(self._forward(xml, None, list(only)), self._loop)

    def thing_put(self, plugin, thing_id, spec):
        """A plugin shows a thing (or shows it anew): made into an event here, sent to every device, kept until it is stale."""
        from .tak_groups import clean_groups
        spec = dict(spec or {})
        groups = clean_groups(spec.pop("groups", None))   # who sees it: those groups (None: Everyone)
        with self._things_mu:
            row = self.things.put(plugin, thing_id, spec, server_uid="meshfu-server-" + self.conf["callsign"])
            before = self._thing_groups.get((plugin, str(thing_id)))
            self._thing_groups[(plugin, str(thing_id))] = groups
        if self.clients:
            from .tak_things import gone
            if before is not None and before != groups:  # devices that no longer see it are told it is gone
                self._out([gone(row["uid"])], groups=before, plugin=plugin)
            self._out([row["xml"]], groups=groups, plugin=plugin)
        return {"uid": row["uid"], "until": row["until"]}

    def thing_drop(self, plugin, thing_id):
        from .tak_things import gone
        with self._things_mu:
            row = self.things.drop(plugin, thing_id)
            groups = self._thing_groups.pop((plugin, str(thing_id)), None) or []
        if row and self.clients:
            self._out([gone(row["uid"])], groups=groups, plugin=plugin)
        return bool(row)

    def plugin_gone(self, plugin, forget=False):
        """A plugin was disabled: what it showed is taken off the devices' maps. Its listener stays (a disabled plugin
        is told nothing, and it hears again when it is enabled: its setup is not run a second time); forget=True drops
        the listener too, for a plugin that is removed."""
        from .tak_things import gone
        with self._things_mu:
            rows = self.things.drop_all(plugin)
            for key in [key for key in self._thing_groups if key[0] == plugin]:
                self._thing_groups.pop(key, None)
        if forget:
            self.taps.pop(plugin, None)
        if rows and self.clients:
            self._out([gone(r["uid"]) for r in rows], plugin=plugin)
        return len(rows)

    def plugin_say(self, plugin, text, sender=None, to=None):
        """A chat line from a plugin: from a contact it made (sender: that thing's id) or from this server; for everyone,
        or for one device (to: its uid or its name). Returns how many devices it went to."""
        from .tak_things import chat
        if sender is not None:
            row = self.things.rows.get((plugin, str(sender)))
            if not row or not row["contact"]:
                raise ValueError("That sender is not a contact this plugin made.")
            uid, name = row["uid"], row["name"]
        else:
            uid, name = "meshfu-server-" + self.conf["callsign"], self.conf["callsign"]
        if to is None:
            self._out([chat(uid, name, text)], kind="chat", plugin=plugin)
            return len(self.clients)
        keys = [k for k, c in self.clients.items() if c.get("uid") and (c["uid"] == to or c.get("callsign") == to)]
        if not keys:
            return 0
        c = self.clients[keys[0]]
        self._out([chat(uid, name, text, c["uid"], c.get("callsign") or c["uid"])], only=keys)
        return len(keys)

    # ---- a device's package behind a link, for a phone that scans a code instead of being handed a file
    LINK_S, LINK_USES = 15 * 60, 5

    def revoke(self, serial):
        """A device certificate is no longer let in, and a device connected with it is let go at once."""
        row = self.certs.revoke(serial)
        for c in list(self.clients.values()):
            if c.get("serial") == row["serial"]:
                # cut, not closed politely: a polite TLS close waits for the other side to agree, and this one is no longer welcome.
                # Asked from a request's own thread, so it is done on the loop that owns the connection
                if self._loop is not None:
                    self._loop.call_soon_threadsafe(c["writer"].transport.abort)
                else:
                    c["writer"].transport.abort()
        return row

    def address_for(self, host=None):
        """The address devices should use for this server: its own when it listens on one, else the one the person reached it at."""
        addr = self.cfg.host
        if addr in ("0.0.0.0", "::", ""):
            addr = (host or "").strip("[]")
            if addr in ("", "0.0.0.0", "::", "localhost", "127.0.0.1", "::1"):
                raise ValueError("MeshFu cannot tell which address devices should use. Open MeshFu at this machine's network address (not localhost), then make the package again.")
        return addr

    def trust_package(self, host=None):
        """The package every device can have: the authority to trust and the connection, with enrollment asked for."""
        self.certs.ensure([self.cfg.host])
        files = self.conf.get("files") or {}
        return self.certs.trust_package(self.address_for(host), self.conf["serve"]["port"], self.conf["enroll"]["port"], files.get("port") if files.get("on") else None)

    def package_link(self, name, host=None, data=None):
        """Makes the device's package now (or takes the one given) and keeps it for a quarter of an hour behind a token
        that cannot be guessed. Returns {token, until}. A few fetches are allowed, not one: a phone's scanner often
        looks at a link before its browser opens it."""
        import secrets
        data = data if data is not None else self.package(name, host)
        now = time.time()
        links = self.__dict__.setdefault("_links", {})
        for t in [t for t, l in links.items() if l["until"] < now]:
            del links[t]
        if len(links) >= 50:
            raise ValueError("Too many device links are waiting. Wait a few minutes.")
        token = secrets.token_urlsafe(24)
        links[token] = {"name": name, "data": data, "until": now + self.LINK_S, "uses": 0}
        return {"token": token, "until": now + self.LINK_S}

    def package_by_link(self, token):
        """(name, data) for a link that is still good, or None."""
        link = self.__dict__.get("_links", {}).get(str(token))
        if not link or link["until"] < time.time() or link["uses"] >= self.LINK_USES:
            self.__dict__.get("_links", {}).pop(str(token), None)
            return None
        link["uses"] += 1
        return link["name"], link["data"]

    async def _read(self, reader, client=None):
        buf = b""
        while True:
            data = await reader.read(8192)
            if not data:
                return
            events, buf = split_events(buf + data)
            for xml in events:
                if client is None and not self._from_outside(xml):
                    continue                         # from the outside server, and not to be taken (our own, come back)
                self._take(xml, client)

    async def _client(self, reader, writer):
        peer = "%s:%s" % writer.get_extra_info("peername")[:2]
        from .tak_http import _device_of
        ssl_object = writer.get_extra_info("ssl_object")
        shown = ssl_object.getpeercert() if ssl_object is not None else None
        if shown and self.certs.is_revoked(shown):   # a certificate that was revoked here is not let in
            writer.close()
            return
        client = self.clients[peer] = {"peer": peer, "since": time.time(), "writer": writer, "cert": _device_of(writer),   # cert: the name on its certificate
                                       "serial": format(int(str((shown or {}).get("serialNumber") or "0"), 16), "x") if shown else ""}
        self.radios.hub.publish(None, "tak", {"clients": len(self.clients)})
        try:
            # the mesh and the drawings, the newest own report of every device it may see, what plugins show: at once
            # while groups are not in use, else when its own report says who it is (it might be listed by uid or callsign)
            if self.groups.is_open():
                await self._send(writer, self._welcome(client))
            await self._read(reader, client)
        except Exception:
            pass
        finally:
            writer.close()
            self.clients.pop(peer, None)
            if client.get("uid"):
                self.missions.disconnected(client["uid"])                 # its live subscriptions end with its last connection
            self._gone(client)
            self.radios.hub.publish(None, "tak", {"clients": len(self.clients)})

    async def _relay(self):
        r = self.conf["relay"]
        while True:
            writer = None
            try:
                ctx, check = (ssl.create_default_context() if r.get("tls") else None), None
                acct = self.account
                if r.get("tls") and acct is not None and acct.has_cert() and acct.conf()["host"] == r["host"]:
                    ctx, check = acct.stream_context()          # a standard TAK Server: our certificate, and its certificate checked our way
                reader, writer = await asyncio.wait_for(asyncio.open_connection(r["host"], r["port"], ssl=ctx, server_hostname=r["host"] if ctx else None), 15)
                if check:
                    check(writer.get_extra_info("ssl_object"))
                await asyncio.sleep(1)           # some servers ignore a client that speaks in its first instant
                first = self.events(shapes=True)
                for xml in first:
                    self.gates.echo.up(xml)
                await self._send(writer, first[:1])          # who we are, alone: FreeTAKServer reads a new connection's first packet as exactly one event
                await asyncio.sleep(1.5)
                if self.gates.up_mesh():                      # the mesh and the drawings, by their gate
                    await self._send(writer, first[1:])
                with self._things_mu:                         # and what plugins show, by theirs
                    rows = [r_ for key, r_ in self.things.rows.items() if self.gates.up_things(key[0], self._thing_groups.get(key) or None)]
                if rows:
                    for r_ in rows:
                        self.gates.echo.up(r_["xml"])
                    await self._send(writer, [r_["xml"] for r_ in rows])
                self._relay_writer, self.note["relay"] = writer, "Connected to %s port %d" % (r["host"], r["port"])
                await self._read(reader)
                raise ConnectionError("the server closed the connection")
            except asyncio.CancelledError:
                raise
            except Exception as e:
                self._relay_writer = None
                self.note["relay"] = "Not connected to %s port %d: %s" % (r["host"], r["port"], str(e)[:100] or e.__class__.__name__)
            finally:
                if writer is not None:           # cancelled or failed: never leave the connection open behind us
                    writer.close()
                    if self._relay_writer is writer:
                        self._relay_writer = None
            await asyncio.sleep(20)
