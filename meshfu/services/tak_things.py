"""What plugins show to TAK devices, and how they talk with them (the plugin interface's ctx.tak_* calls end here;
services/tak.py sends what this makes).

A plugin never writes an event itself. It describes a thing (a track, a marker, a shape, a contact) in plain values and
this module makes the event a TAK app accepts: the required fields, times in the one form the app reads, a size under
the app's limit. So a mistake in a plugin cannot put something on the stream that makes a device drop its connection,
and nothing a plugin shows can pass for a device, an alert or a chat line of someone else:
  - every thing's uid begins with meshfu-<plugin>-, which no device has;
  - its type is never one of the connection's own (t-...), a chat (b-t-f) or an emergency (b-a-...);
  - extra detail a plugin adds is read as XML first and may not carry addressees, chat, alerts or protocol control.
A thing lasts until its stale time; the plugin puts it again to keep it. A thing marked as a contact can be written
to from a TAK app: what is addressed to it goes to the plugin that made it, and to nobody else.
"""
import re, time, uuid
import xml.etree.ElementTree as ET
from xml.sax.saxutils import escape, quoteattr

MOST_EACH, MOST = 3000, 8000                      # things of one plugin, and of all of them
STALE_LEAST, STALE_MOST, STALE_USUAL = 10, 7 * 86400, 300
DETAIL_MOST, POINTS_MOST, EVENT_MOST = 16 * 1024, 500, 60000
ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,63}$")
TYPE = re.compile(r"^[a-zA-Z](-[a-zA-Z0-9]+){1,14}$")
HOW = re.compile(r"^[a-z](-[a-z0-9]+){1,6}$")
ICON = re.compile(r"^[A-Za-z0-9_./ -]{1,200}$")
NOT_IN_DETAIL = {"marti", "__chat", "chatgrp", "emergency", "TakControl", "fileshare", "ackrequest", "__serverdestination", "_flow-tags_", "__forcedelete"}
ROOM = "All Chat Rooms"
UNKNOWN = "9999999"


def stamp(t):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))


def _number(v, lo, hi, what):
    try:
        v = float(v)
    except (TypeError, ValueError):
        raise ValueError("%s must be a number." % what)
    if not lo <= v <= hi:
        raise ValueError("%s must be from %s to %s." % (what, lo, hi))
    return v


def _argb(color, alpha=255):
    try:
        v = (alpha << 24) | int(str(color).lstrip("#")[:6], 16)
    except ValueError:
        v = (alpha << 24) | 0x0B61D8
    return v - (1 << 32) if v >= 1 << 31 else v


def checked_detail(text):
    """Extra detail from a plugin, as it will stand inside <detail>: well-formed, small, and nothing that addresses,
    chats, alerts or steers a connection."""
    text = str(text or "")
    if not text:
        return ""
    if len(text.encode("utf-8")) > DETAIL_MOST or "<!DOCTYPE" in text or "<!ENTITY" in text or "<?" in text:
        raise ValueError("The extra detail is too long or not plain XML.")
    try:
        root = ET.fromstring("<detail>%s</detail>" % text)
    except ET.ParseError:
        raise ValueError("The extra detail is not well-formed XML.")
    for el in root.iter():
        if el is not root and el.tag in NOT_IN_DETAIL | {"contact", "remarks"}:
            raise ValueError("The extra detail may not contain <%s>." % el.tag)
    return text


def build(plugin, thing_id, spec, now=None, server_uid=""):
    """The event for one thing, and what to remember of it: {"uid", "xml", "until", "name", "contact", "type"}.
    spec (all but lat and lon optional): name, lat, lon, alt, type, how, course, speed, battery, team, role, remarks,
    color, icon, stale (seconds), contact (may it be written to from a TAK app), geometry (a GeoJSON LineString or
    Polygon: the thing is a drawing), detail (extra XML)."""
    now = now or time.time()
    if not ID.match(str(thing_id or "")):
        raise ValueError("A thing's id is 1 to 64 letters, digits, dots, colons, dashes or underscores.")
    uid = "meshfu-%s-%s" % (plugin, thing_id)
    name = " ".join(str(spec.get("name") or thing_id).split())[:60]
    kind = str(spec.get("type") or "a-u-G")
    if not TYPE.match(kind) or kind.startswith(("t-", "b-t-f", "b-a-", "b-f-t")):
        raise ValueError("That is not a type a plugin may show (%s)." % kind[:40])
    how = str(spec.get("how") or "m-g")
    if not HOW.match(how):
        raise ValueError("That is not a way of knowing a position (%s)." % how[:20])
    stale = now + min(STALE_MOST, max(STALE_LEAST, _number(spec.get("stale", STALE_USUAL), 0, 10 ** 9, "stale")))
    remarks = str(spec.get("remarks") or "")[:1000]
    contact = bool(spec.get("contact"))
    tail = "<contact callsign=%s%s/>" % (quoteattr(name), ' endpoint="*:-1:stcp"' if contact else "")
    if remarks:
        tail += "<remarks>%s</remarks>" % escape(remarks)
    tail += checked_detail(spec.get("detail"))
    geometry = spec.get("geometry")
    if geometry:
        pts = geometry.get("coordinates") if geometry.get("type") == "LineString" else (geometry.get("coordinates") or [[]])[0] if geometry.get("type") == "Polygon" else None
        if not pts or not 2 <= len(pts) <= POINTS_MOST:
            raise ValueError("A drawing is a line or an area of 2 to %d points." % POINTS_MOST)
        pts = [(_number(q[1], -90, 90, "latitude"), _number(q[0], -180, 180, "longitude")) for q in pts]
        area = geometry["type"] == "Polygon"
        ring = pts[:-1] if area and pts[0] == pts[-1] and len(pts) > 2 else pts
        lat, lon = sum(q[0] for q in ring) / len(ring), sum(q[1] for q in ring) / len(ring)
        c = spec.get("color") or "#d0245a"
        detail = "".join('<link point="%.7f,%.7f"/>' % q for q in pts) + '<strokeColor value="%d"/><strokeWeight value="3.0"/><fillColor value="%d"/><labels_on value="true"/>' % (
            _argb(c), _argb(c, 0x40 if area else 0)) + tail
        kind, how, hae, ce = "u-d-f", "h-e", UNKNOWN, UNKNOWN
    else:
        lat, lon = _number(spec.get("lat"), -90, 90, "latitude"), _number(spec.get("lon"), -180, 180, "longitude")
        hae = "%.1f" % _number(spec["alt"], -1000, 100000, "altitude") if spec.get("alt") is not None else UNKNOWN
        ce = "%.1f" % _number(spec["ce"], 0, 10 ** 7, "ce") if spec.get("ce") is not None else UNKNOWN
        detail = tail
        if spec.get("course") is not None or spec.get("speed") is not None:
            detail += '<track course="%.1f" speed="%.2f"/>' % (_number(spec.get("course") or 0, 0, 360, "course"), _number(spec.get("speed") or 0, 0, 2000, "speed"))
        if spec.get("battery") is not None:
            detail += '<status battery="%d"/>' % _number(spec["battery"], 0, 100, "battery")
        if spec.get("team") or spec.get("role"):
            detail += "<__group name=%s role=%s/>" % (quoteattr(str(spec.get("team") or "Cyan")[:30]), quoteattr(str(spec.get("role") or "Team Member")[:30]))
        if spec.get("color"):
            detail += '<color argb="%d"/>' % _argb(spec["color"])
        if spec.get("icon"):
            if not ICON.match(str(spec["icon"])):
                raise ValueError("That is not an icon's path.")
            detail += "<usericon iconsetpath=%s/>" % quoteattr(str(spec["icon"]))
        if contact:
            detail += "<uid Droid=%s/>" % quoteattr(name)
        if server_uid:                           # who put it there: this server, as its parent
            detail += '<link uid=%s type="a-f-G-U-C" relation="p-p"/>' % quoteattr(server_uid)
    xml = ('<event version="2.0" uid=%s type=%s how=%s time=%s start=%s stale=%s><point lat="%.7f" lon="%.7f" hae="%s" ce="%s" le="%s"/><detail>%s</detail></event>'
           % (quoteattr(uid), quoteattr(kind), quoteattr(how), quoteattr(stamp(now)), quoteattr(stamp(now)), quoteattr(stamp(stale)), lat, lon, hae, ce, UNKNOWN, detail)).encode("utf-8")
    if len(xml) > EVENT_MOST:
        raise ValueError("That is more than a TAK app takes in one event.")
    return {"uid": uid, "xml": xml, "until": stale, "name": name, "contact": contact, "type": kind, "plugin": plugin, "id": str(thing_id),
            "lat": lat, "lon": lon}


def gone(uid, now=None):
    """Takes a thing off every device's map at once."""
    now = now or time.time()
    return ('<event version="2.0" uid=%s type="t-x-d-d" how="h-g-i-g-o" time=%s start=%s stale=%s><point lat="0" lon="0" hae="0" ce="9999999" le="9999999"/>'
            '<detail><link uid=%s relation="none" type="none"/><__forcedelete/></detail></event>'
            % (quoteattr(str(uuid.uuid4())), quoteattr(stamp(now)), quoteattr(stamp(now)), quoteattr(stamp(now + 20)), quoteattr(uid))).encode("utf-8")


def chat(sender_uid, sender_name, text, to_uid=None, to_name=None, now=None, lat=0.0, lon=0.0, message_id=None):
    """A chat line as a TAK app writes it: for everyone ("All Chat Rooms"), or for one device (its uid and name)."""
    now = now or time.time()
    text = " ".join(str(text or "").split())[:1000] if "\n" not in str(text or "") else str(text)[:1000]
    if not text.strip():
        raise ValueError("There is nothing to say.")
    mid = message_id or str(uuid.uuid4())
    conv, room = (to_uid, to_name or to_uid) if to_uid else (ROOM, ROOM)
    detail = ('<__chat id=%s messageId=%s senderCallsign=%s chatroom=%s parent="RootContactGroup" groupOwner="false"><chatgrp id=%s uid0=%s uid1=%s/></__chat>'
              '<link uid=%s type="a-f-G-U-C" relation="p-p"/><remarks source=%s to=%s time=%s>%s</remarks>'
              % (quoteattr(conv), quoteattr(mid), quoteattr(sender_name), quoteattr(room), quoteattr(conv), quoteattr(sender_uid), quoteattr(conv),
                 quoteattr(sender_uid), quoteattr("BAO.F.ATAK." + sender_uid), quoteattr(conv), quoteattr(stamp(now)), escape(text)))
    return ('<event version="2.0" uid=%s type="b-t-f" how="h-g-i-g-o" time=%s start=%s stale=%s><point lat="%.7f" lon="%.7f" hae="%s" ce="%s" le="%s"/><detail>%s</detail></event>'
            % (quoteattr("GeoChat.%s.%s.%s" % (sender_uid, conv, mid)), quoteattr(stamp(now)), quoteattr(stamp(now)), quoteattr(stamp(now + 86400)), lat, lon, UNKNOWN, UNKNOWN, UNKNOWN, detail)).encode("utf-8")


def read_chat_any(ev):
    """A chat event (already parsed) in plain values: {"id", "text", "from_uid", "from", "room", "conversation"}, or None."""
    chat_el, remarks = ev.find("detail/__chat"), ev.find("detail/remarks")
    if not (ev.get("type") or "").startswith("b-t-f") or chat_el is None or remarks is None:
        return None
    source = remarks.get("sourceID") or (remarks.get("source") or "")
    for lead in ("BAO.F.ATAK.", "BAO.F.WinTAK."):
        if source.startswith(lead):
            source = source[len(lead):]
    parts = (ev.get("uid") or "").split(".")
    return {"id": (chat_el.get("messageId") or parts[-1])[:80], "text": (remarks.text or "")[:2000], "from_uid": (source or (parts[1] if len(parts) > 1 else ""))[:200],
            "from": (chat_el.get("senderCallsign") or "")[:60], "room": (chat_el.get("chatroom") or "")[:80], "conversation": (chat_el.get("id") or "")[:200]}


class Things:
    def __init__(self):
        self.rows = {}                                    # (plugin, id) -> what build() returns

    def put(self, plugin, thing_id, spec, now=None, server_uid=""):
        key = (plugin, str(thing_id))
        if key not in self.rows:
            if sum(1 for p, _ in self.rows if p == plugin) >= MOST_EACH or len(self.rows) >= MOST:
                self.tidy(now)
                if sum(1 for p, _ in self.rows if p == plugin) >= MOST_EACH or len(self.rows) >= MOST:
                    raise ValueError("That is more than a plugin may show at once (%d)." % MOST_EACH)
        row = build(plugin, thing_id, spec, now, server_uid)
        self.rows[key] = row
        return row

    def drop(self, plugin, thing_id):
        return self.rows.pop((plugin, str(thing_id)), None)

    def drop_all(self, plugin):
        return [self.rows.pop(k) for k in [k for k in self.rows if k[0] == plugin]]

    def tidy(self, now=None):
        now = now or time.time()
        for k in [k for k, r in self.rows.items() if r["until"] <= now]:
            del self.rows[k]

    def current(self, now=None):
        self.tidy(now)
        return [r["xml"] for r in self.rows.values()]

    def addressed(self, to):
        """The contacts among the things that an event with those addressees is for: [row]."""
        out = []
        for kind, value in to:
            for r in self.rows.values():
                if r["contact"] and ((kind == "callsign" and r["name"] == value) or (kind == "uid" and r["uid"] == value)) and r not in out:
                    out.append(r)
        return out

    def view(self, now=None):
        self.tidy(now)
        counts = {}
        for (plugin, _), r in self.rows.items():
            c = counts.setdefault(plugin, {"plugin": plugin, "things": 0, "contacts": 0})
            c["things"] += 1
            c["contacts"] += 1 if r["contact"] else 0
        return sorted(counts.values(), key=lambda c: c["plugin"])
