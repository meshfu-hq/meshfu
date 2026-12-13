"""What a TAK server does with the events of the devices connected to it (the server part of SifuTAK, services/tak.py).

Written to behave as the official TAK Server does, from its published source and from the source of ATAK, the app on
the other end (the reading is recorded in the project's research notes; file and line are given there for each rule):
  control   events about the connection itself are answered or dropped here and never passed on: a ping (t-x-c-t) is
            answered with a pong to the device that sent it, and nothing of protocol negotiation is relayed (a device
            that saw another's offer would stop sending and reconnect);
  to whom   an event that names addressees (<marti><dest callsign="..."/></marti>, or dest uid="...") goes to those
            devices only, never back to its sender, and to nobody when none of them is connected. A name is matched
            exactly. The marti element is removed before delivery. A chat that reached nobody comes back to its
            sender as a delivery failure (type b-t-f-s). An event without addressees goes to every other device;
  who       the device behind a connection is the uid and name of the first event on it whose contact has an
            endpoint. It is not taken from the certificate, and it is not changed later on the same connection;
  late      a device that connects later is given the newest own report of every device connected at that moment,
            and nothing else: markers and shapes are not kept by the stream (that is what missions are for);
  gone      when a device disconnects the others are sent a t-x-d-d event that names it, so that it turns grey at once;
  alerts    a device sends an alert once, with ten seconds to live. The server repeats it every three seconds, each
            time with fifteen seconds to live, until the cancel with the same uid arrives.
Everything here is plain functions and two small stores, with no network, so that it can be tested by itself.
"""
import re, time, uuid
import xml.etree.ElementTree as ET
from xml.sax.saxutils import escape, quoteattr

MAX_EVENT = 65536                                 # a TAK app's own limit for one event; a longer one is not read (and so not passed on)
PING, PONG, DELETE = "t-x-c-t", "t-x-c-t-r", "t-x-d-d"
# consumed by the server, as the official one consumes them; the last two are the server's own side of negotiation
CONTROL = frozenset(("t-b", "t-b-a", "t-b-c", "t-b-q", "t-x-c-f", "t-x-c-t", "t-x-c-t-r", "t-x-takp-q", "t-x-c-m", "t-x-c-i-e", "t-x-c-i-d", "t-x-takp-v", "t-x-takp-r"))
EVERYONE = "All Streaming"                        # a legacy room name: an addressee list that holds it means everyone
CHAT, CHAT_FAILED = "b-t-f", "b-t-f-s"
ALERT_CANCEL = "b-a-o-can"
ALERT_EVERY_S, ALERT_LIVES_S, ALERTS_MOST = 3, 15, 50
DEST_KINDS = ("callsign", "publish", "uid", "mission", "mission-guid", "group")       # one meaning for each dest, the first that is there

_MARTI = re.compile(rb"<marti\b[^>]*/>|<marti\b[^>]*>.*?</marti\s*>", re.S)
_OPEN = re.compile(rb"<event\b[^>]*>", re.S)


def _stamp(t):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))


def _unstamp(s):
    try:
        import calendar
        return calendar.timegm(time.strptime(s.split(".")[0].rstrip("Z"), "%Y-%m-%dT%H:%M:%S"))
    except (ValueError, AttributeError):
        return None


def read_any(xml):
    """One event from a device, read once, or None when it cannot be read:
      type, uid, how, stale
      to        [(kind, value)]: the addressees, one for each dest; empty for an event meant for everyone
      contact   {"callsign", "endpoint"} when the event has a contact element (endpoint None when it has none)
      who       what a device's own report says of it: {team, role, app, device, battery}
      alert     {"kind", "cancel", "name", "of"} for an emergency event (of: the uid of the device it is about)
      target    the uid a deletion (t-x-d-d) names."""
    if not xml or len(xml) > MAX_EVENT or b"<!DOCTYPE" in xml or b"<!ENTITY" in xml:
        return None
    try:
        ev = ET.fromstring(xml)
    except ET.ParseError:
        return None
    if ev.tag != "event":
        return None
    kind, uid = (ev.get("type") or "")[:60], (ev.get("uid") or "")[:200]
    if not kind or not uid:
        return None
    to = []
    for d in ev.findall("detail/marti/dest"):
        for key in DEST_KINDS:
            if d.get(key) is not None:
                to.append((key, d.get(key)[:200]))
                break
    out = {"type": kind, "uid": uid, "how": ev.get("how") or "", "stale": _unstamp(ev.get("stale")), "to": to[:200], "target": "", "contact": None, "who": None, "alert": None, "ev": ev}
    link = ev.find("detail/link")
    if kind == DELETE:
        out["target"] = ((link.get("uid") if link is not None else "") or "")[:200]
    contact = ev.find("detail/contact")
    if contact is not None:
        out["contact"] = {"callsign": (contact.get("callsign") or "")[:60], "endpoint": contact.get("endpoint")}
        takv, group, status = ev.find("detail/takv"), ev.find("detail/__group"), ev.find("detail/status")
        app = " ".join(x for x in (((takv.get("platform") if takv is not None else "") or "").strip(), ((takv.get("version") if takv is not None else "") or "").strip()) if x)
        try:
            battery = max(0, min(100, int(float(status.get("battery"))))) if status is not None and status.get("battery") else None
        except ValueError:
            battery = None
        out["who"] = {"team": ((group.get("name") if group is not None else "") or "")[:30], "role": ((group.get("role") if group is not None else "") or "")[:30],
                      "app": app[:60], "device": ((takv.get("device") if takv is not None else "") or "")[:60], "battery": battery}
        out["who"].update(_place(ev))
    em = ev.find("detail/emergency")
    if em is not None and (em.get("type") or kind == ALERT_CANCEL or (em.get("cancel") or "").lower() == "true"):
        out["alert"] = {"kind": " ".join((em.get("type") or "").split())[:60], "cancel": kind == ALERT_CANCEL or (em.get("cancel") or "").lower() == "true",
                        "name": " ".join((em.text or "").split())[:60], "of": ((link.get("uid") if link is not None else "") or "")[:200]}
    elif kind == ALERT_CANCEL:
        out["alert"] = {"kind": "", "cancel": True, "name": "", "of": ""}
    return out


def _place(ev):
    """Where the event says it is, and how it moves: {lat, lon, alt, course, speed}, each None when not given or not a place."""
    out = {"lat": None, "lon": None, "alt": None, "course": None, "speed": None}
    pt, track = ev.find("point"), ev.find("detail/track")
    try:
        lat, lon = float(pt.get("lat")), float(pt.get("lon"))
        if -90 <= lat <= 90 and -180 <= lon <= 180 and not (lat == 0 and lon == 0):
            out["lat"], out["lon"] = lat, lon
            hae = float(pt.get("hae"))
            out["alt"] = hae if abs(hae) < 100000 else None
    except (TypeError, ValueError, AttributeError):
        pass
    for key in ("course", "speed"):
        try:
            out[key] = float(track.get(key)) if track is not None and track.get(key) not in (None, "") else None
        except ValueError:
            pass
    return out


def directed(head):
    """Does the event go to its addressees only? (An addressee list that holds "All Streaming" means everyone.)"""
    return bool(head["to"]) and not any(k == "callsign" and v == EVERYONE for k, v in head["to"])


def addressees(to, devices):
    """Which connected devices an event with those addressees goes to. devices: {key: {"uid", "callsign"}}. A name is
    matched exactly, as written; a mission, a group or anything else this server does not have is nobody."""
    keys = []
    for kind, value in to:
        if kind in ("callsign", "uid") and value:
            keys += [k for k, d in devices.items() if d.get(kind) == value and k not in keys]
    return keys


def without_marti(xml):
    """The event as it is delivered: the addressee list is the server's to read, not the receivers'."""
    return _MARTI.sub(b"", xml) if b"<marti" in xml else xml


def _attr(tag, name, value):
    """An opening tag with one attribute set to a new value (either kind of quote), added when it is not there."""
    new, n = re.subn(rb"(\s%s\s*=\s*)(\"[^\"]*\"|'[^']*')" % re.escape(name), lambda m: m.group(1) + quoteattr(value).encode("utf-8"), tag, count=1)
    return new if n else tag[:-1].rstrip(b"/ ") + b" " + name + b"=" + quoteattr(value).encode("utf-8") + (b"/>" if tag.endswith(b"/>") else b">")


def _retag(xml, **attrs):
    m = _OPEN.search(xml)
    if not m:
        return xml
    tag = m.group(0)
    for name, value in attrs.items():
        tag = _attr(tag, name.encode("ascii"), value)
    return xml[:m.start()] + tag + xml[m.end():]


def failed_chat(xml):
    """The sender's own chat event back to it, marked as not delivered: nobody it was addressed to is connected."""
    return _retag(without_marti(xml), type=CHAT_FAILED)


def restamped(xml, now=None, lives=ALERT_LIVES_S):
    """The same event as if sent now, with that long to live (how the server repeats an alert)."""
    now = now or time.time()
    return _retag(xml, time=_stamp(now), stale=_stamp(now + lives))


def _bare(uid, kind, now, lives, detail, how="h-g-i-g-o"):
    return ('<event version="2.0" uid=%s type=%s how=%s time=%s start=%s stale=%s><point lat="0" lon="0" hae="0" ce="9999999" le="9999999"/>%s</event>'
            % (quoteattr(uid), quoteattr(kind), quoteattr(how), quoteattr(_stamp(now)), quoteattr(_stamp(now)), quoteattr(_stamp(now + lives)), detail)).encode("utf-8")


def pong(now=None):
    """The answer to a device's ping."""
    return _bare("takPong", PONG, now or time.time(), 20, "")


def gone_event(uid, kind="a-f-G-U-C", now=None):
    """Tells the other devices that one has disconnected: they show it as gone at once. kind: the type of its last report."""
    return _bare(str(uuid.uuid4()), DELETE, now or time.time(), 20, '<detail><link relation="p-p" uid=%s type=%s/></detail>' % (quoteattr(uid), quoteattr(kind or "a-f-G-U-C")))


def cancel_event(uid, name="", now=None):
    """Cancels the alert with that event uid on every device (sent when an operator resolves it here)."""
    return _bare(uid, ALERT_CANCEL, now or time.time(), 10, '<detail><emergency cancel="true">%s</emergency></detail>' % escape(name))


class Alerts:
    """The alerts being repeated: the newest event of each alert, by its event uid, until its cancel. Bounded in number."""

    def __init__(self, most=ALERTS_MOST):
        self.most, self.rows = most, {}                   # event uid -> {"xml", "since", "of", "name", "kind"}

    def take(self, head, xml, device_uid="", device_name="", now=None):
        """An alert event from a device. Returns ("start"|"again"|"cancel", row) or (None, None). xml: as delivered."""
        a = head.get("alert")
        if not a:
            return None, None
        if a["cancel"]:
            row = self.rows.pop(head["uid"], None)
            return ("cancel", row) if row else (None, None)
        row = self.rows.get(head["uid"])
        if row is None and len(self.rows) >= self.most:
            return None, None
        new = {"xml": xml, "since": row["since"] if row else (now or time.time()), "of": a["of"] or device_uid or head["uid"], "name": a["name"] or device_name, "kind": a["kind"], "uid": head["uid"]}
        self.rows[head["uid"]] = new
        return ("again" if row else "start"), new

    def stop(self, device_uid):
        """An operator resolved that device's alerts here. Returns the rows that were being repeated."""
        gone = [u for u, r in self.rows.items() if r["of"] == device_uid]
        return [self.rows.pop(u) for u in gone]

    def due(self, now=None):
        """Every alert again, as if sent now."""
        return [restamped(r["xml"], now) for r in self.rows.values()]

    def clear(self):
        self.rows.clear()
