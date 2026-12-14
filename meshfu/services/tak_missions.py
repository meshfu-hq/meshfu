"""Missions for TAK devices (the apps call it Data Sync): shared folders of map items and files that devices subscribe
to, kept by the server so that every subscriber has the same content and a device that was away can catch up. The
server part of SifuTAK: services/tak_api.py is the door the calls come through, services/tak.py the stream the events
travel on, services/tak_files.py the shelf the files are on. This module is the store and the rules, with no network.

How it goes: a device makes a mission (PUT /Marti/api/missions/NAME) and is its owner; others subscribe (PUT
.../subscription). A map item enters a mission as an event on the stream addressed to it (<marti><dest
mission="NAME"/></marti>); a file is uploaded to the shelf and then named by its SHA-256 (PUT .../contents). The
server keeps the newest event of every item, a list of changes, and who is subscribed; it passes an item's event on to
the other subscribers only, and tells every subscriber of each change with a small event of its own (t-x-m-c). A
device that was away asks for the mission, its changes and its items (GET .../NAME, .../changes, .../cot).

Paths, field names, date formats, status codes and the notices' XML are the ones TAK apps expect; they were taken from
the published source of the official TAK Server and compared with two other open servers (the reading, with file and
line for each fact, is in the project's research notes: research/tak/missions.md). Where those servers differ this
follows the official one. The mission tool of the apps themselves cannot be read, so nothing here has been checked
against a real TAK app.

Who is believed, and for what:
  the token       issued on create and subscribe (a JSON Web Token, HS256, signed with a secret made once and kept in
                  this store's folder). Sent back in "Authorization: Bearer" or "MissionAuthorization", it stands for
                  the subscription it names, with that subscription's role. One that cannot be checked, or is for
                  another mission, counts as no token, as on the official server; it is never an error.
  the certificate the name on the certificate a device shows at the files door (Request.device). A stored subscription
                  belongs to a device uid under a certificate name, as on the official server (client uid and user
                  name); the same uid under another certificate is another subscription with a token of its own.
  the caller      the dict given to handle(): the uid and callsign the caller knows for whoever asks (for instance from
                  the stream connection that showed the same certificate). When a uid is given it is used in place of
                  the one in the query, and it counts as proof. Give it only when it is known; leave it empty otherwise.
  the query       creatorUid / uid, what the device says of itself. Used as a name only: whom to subscribe, whom to
                  write down as the author, whom to leave out of a notice. By itself it never gives more than the
                  mission's default role and never opens a mission that has a password.
A request's role is found in the official order: a valid token decides; else a mission with a password gives no role
(403), and an open one its default role. One thing is added: a device that shows the certificate its subscription was
made under (or that the caller vouches for) acts with that subscription's role without a token, since some apps send
none. Without certificates (TLS off) a device is whoever it says it is, here as on the stream: the password still
guards joining, roles are then a courtesy. On the stream the sender must hold a stored subscription with write.
A name in the query never hands over more than the asker has: a subscription's token is given (on a repeated
subscribe, or GET .../subscription) only to the device it belongs to (shown as above) or to a request whose own role
is at least as strong, and a stored subscription is deleted (disconnectOnly=false) on the same terms; otherwise only
the live link ends. (The official server finds a subscription by uid and user name, so a stranger never finds
another's; here, without certificates, the user name is empty for everyone.)

Choices made where the sources leave a fact open or the servers differ (each the safer one for an app that expects
the official server):
  - a mission name: trimmed, 1 to 200 characters (the stream reads no longer addressee), printable, no slash or
    backslash (the door cannot tell an encoded slash from a path), none of the words the official paths use (all,
    logs, invitations, hierarchy, guid); two names that differ only in case are the same mission (the research does
    not say how the official server compares names; this keeps two folders that look alike from existing);
  - a mission's items are listed (in the mission, in .../cot, on the page) in the order they joined it; an update
    does not move one (the order is not given anywhere; a steady one is easier to read and to compare);
  - a repeated subscribe brings a stored role up to what the request is due now (the token's role or the mission's
    default role), never down. The official server returns the stored subscription unchanged; here roles are set
    by nothing but the default role and a token, so the difference shows only after an owner raised the default;
  - create on a name that exists is an update answered 200 (never 409); inviteOnly=true is refused with 400, because
    invitations are not kept here and a mission that only looked invite-only would be open; expiration is not kept
    (always -1: a mission stays until it is deleted);
  - defaultRole is left out of a mission that was made without one, lastEdited until something changed;
  - username in a subscription is the certificate's name, else the callsign the caller knows, else "anonymous";
  - the subscribe answer holds the mission only when the request has the header API_VERSION of 3 or more; a GET of
    one mission without read permission is 403, or the emptied mission with that header;
  - a full unsubscribe needs disconnectOnly=false; the default only ends the live link, as officially;
  - PUT contents: hashes and uids of one request are both taken (the official server takes only the uids then); a
    hash the shelf does not have is skipped without a word, as officially; a file the mission already has is not
    added twice; a uid is looked for among the events that device sent lately without a mission (how iTAK adds an
    item), and when it is not there yet the request is answered 200 and the item joins the mission if its event
    arrives within half a minute (the official server retries and then answers 404);
  - removing content that is not in the mission is answered 200 and changes nothing;
  - every event for a mission is a change and a notice, also an update of an item (official; the others tell once);
  - an item belongs to one mission (the official default, strict=True): for another mission it is refused. That an
    event of such an item sent without its mission is dropped is left to the stream (holds());
  - a chat line addressed to a mission goes to the subscribers and is not kept; a deletion (t-x-d-d) addressed to a
    mission goes to the subscribers and takes the item it names out of the mission (goatak's rule; the official
    source shows none); other events about the connection or the server's own (t-x-...) are refused;
  - the notice of a content change has no <missionGuid> inside <MissionChange>: that is the form of the captured
    events; a current official server probably writes one (CHANGE_HAS_GUID);
  - notices and events are written without an XML declaration, as everything else this server puts on the stream
    (the research's examples carry one; the official template has one in another spelling; between two events on a
    stream a declaration is not well-formed XML);
  - an item's summary is read as the official server reads it: no callsign unless the event has a contact;
  - a file's uid is its hash (the shelf knows it by nothing else), its groupVector the captured "000";
  - deleting a mission needs write, as officially (delete_needs_owner=True asks for the owner); deepDelete is
    checked as officially (owner) but the files stay on the shelf, which other devices may still use;
  - eight wrong passwords from one device in ten minutes and the next tries are answered 403 until the time has
    passed; counted against the uid the caller knows, else the certificate, else the address, never a name sent;
  - GET .../subscription (its own) needs read, though the official handler checks nothing: the answer can carry a
    token; a subscription by topic is not kept (no uid: 400);
  - a mission made without a creatorUid still gets its owner's subscription, under an empty uid (as officially:
    the parameter's default is ""), so that the answer can carry the owner's token;
  - group is not read (every device here is in __ANON__); a body that is not JSON on create (a mission package to
    import) is not read, and PUT .../contents/missionpackage is answered "nothing clashed" without unpacking it.
What is not here answers 404 as the smallest open server does: invitations (the two lists of them answer empty),
role and password changes, writing log entries, layer edits, feeds, map layers, external data, archives, the calls by
guid, and the parent/child calls. GET .../log, .../layers and .../contacts answer empty lists.

Bounds: 200 missions; in one mission 2000 map items, 500 files, 500 subscriptions and the newest 5000 changes (the
newest "added" of whatever the mission still holds is kept beyond that, so catching up stays whole); one event at most
65536 bytes, all kept events together 64 MB.
"""
import base64, hashlib, hmac, json, os, re, secrets, sqlite3, threading, time, uuid
import xml.etree.ElementTree as ET
from collections import OrderedDict
from datetime import datetime, timezone
from xml.sax.saxutils import escape, quoteattr

from . import tak_route as R
from .tak_files import HASH
from .tak_http import Reply

API_VERSION = "3"
GROUP = "__ANON__"                                 # the one group every device here is in (as services/tak_api.py answers)
BASE, ONE_EVENT = "/Marti/api/missions", "/Marti/api/cot/xml/"
FILE_KEYWORDS = re.compile(r"/Marti/api/sync/metadata/[0-9a-fA-F]{64}/keywords")
RESERVED = ("all", "logs", "invitations", "hierarchy", "guid")      # first words of official paths that are not a mission's name
XML_HEAD = b"<?xml version='1.0' encoding='UTF-8' standalone='yes'?>"

MISSIONS_MOST, ITEMS_MOST, FILES_MOST, CHANGES_MOST, SUBS_MOST = 200, 2000, 500, 5000, 500
EVENT_MOST, EVENTS_BYTES_MOST = R.MAX_EVENT, 64 * 1024 * 1024
NAME_MOST, TEXT_MOST, WORD_MOST, KEYWORDS_MOST, GONE_MOST, HERE_MOST = 200, 1024, 200, 20, 500, 5000
TRIES_MOST, TRIES_S, TRIERS_MOST = 8, 600, 1000    # wrong passwords from one device in that time; devices counted at once
SEEN_MOST, SEEN_BYTES_MOST, SEEN_S = 500, 8 * 1024 * 1024, 600       # events sent without a mission, kept a while for "add this uid"
WANTED_MOST, WANTED_S = 200, 30                    # uids asked for before their event arrived
NOTICE_LIVES_S = 20
PW_ROUNDS = 200_000
CHANGE_HAS_GUID = False                            # <missionGuid> inside a notice's <MissionChange>: not in the captured events

OWNER, SUBSCRIBER, READONLY = "MISSION_OWNER", "MISSION_SUBSCRIBER", "MISSION_READONLY_SUBSCRIBER"
READ, WRITE = "MISSION_READ", "MISSION_WRITE"
PERMISSIONS = {OWNER: ["MISSION_MANAGE_FEEDS", "MISSION_SET_PASSWORD", "MISSION_WRITE", "MISSION_MANAGE_LAYERS", "MISSION_UPDATE_GROUPS", "MISSION_READ", "MISSION_DELETE", "MISSION_SET_ROLE"],
               SUBSCRIBER: ["MISSION_READ", "MISSION_WRITE"], READONLY: ["MISSION_READ"]}
RANK = {READONLY: 1, SUBSCRIBER: 2, OWNER: 3}
CREATE, GONE, ADD, REMOVE = "CREATE_MISSION", "DELETE_MISSION", "ADD_CONTENT", "REMOVE_CONTENT"
SUBSCRIPTION_KIND, ROLE_KIND, LOG_KIND = "com.bbn.marti.sync.model.MissionSubscription", "com.bbn.marti.sync.model.MissionRole", "com.bbn.marti.sync.model.LogEntry"
FIELDS = {"description": "description", "chatRoom": "chat_room", "baseLayer": "base_layer", "bbox": "bbox", "path": "path", "classification": "classification"}

SCHEMA = """
CREATE TABLE IF NOT EXISTS missions (id INTEGER PRIMARY KEY AUTOINCREMENT, low TEXT NOT NULL UNIQUE, name TEXT NOT NULL, guid TEXT NOT NULL UNIQUE,
    description TEXT NOT NULL DEFAULT '', chat_room TEXT NOT NULL DEFAULT '', base_layer TEXT NOT NULL DEFAULT '', bbox TEXT NOT NULL DEFAULT '', path TEXT NOT NULL DEFAULT '',
    classification TEXT NOT NULL DEFAULT '', tool TEXT NOT NULL DEFAULT 'public', keywords TEXT NOT NULL DEFAULT '[]', creator TEXT NOT NULL DEFAULT '', created REAL NOT NULL,
    edited REAL, pw TEXT, default_role TEXT);
CREATE TABLE IF NOT EXISTS items (mission INTEGER NOT NULL, uid TEXT NOT NULL, t REAL NOT NULL, creator TEXT NOT NULL, xml BLOB NOT NULL, details TEXT NOT NULL, seq INTEGER NOT NULL,
    added INTEGER NOT NULL, PRIMARY KEY (mission, uid));
CREATE INDEX IF NOT EXISTS items_by_uid ON items (uid);
CREATE TABLE IF NOT EXISTS files (mission INTEGER NOT NULL, hash TEXT NOT NULL, t REAL NOT NULL, creator TEXT NOT NULL, meta TEXT NOT NULL, seq INTEGER NOT NULL, PRIMARY KEY (mission, hash));
CREATE TABLE IF NOT EXISTS changes (id INTEGER PRIMARY KEY AUTOINCREMENT, mission INTEGER NOT NULL, type TEXT NOT NULL, t REAL NOT NULL, creator TEXT NOT NULL, uid TEXT, hash TEXT, body TEXT);
CREATE INDEX IF NOT EXISTS changes_by_mission ON changes (mission, id);
CREATE TABLE IF NOT EXISTS subs (mission INTEGER NOT NULL, uid TEXT NOT NULL, username TEXT NOT NULL, sid TEXT NOT NULL, role TEXT NOT NULL, t REAL NOT NULL, callsign TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (mission, uid, username));
CREATE TABLE IF NOT EXISTS gone (low TEXT PRIMARY KEY, t REAL NOT NULL);
"""


class MissionError(Exception):
    """What cannot be done, in plain words, with the status the door answers."""

    def __init__(self, words="", status=400):
        super().__init__(words)
        self.status = status


# ---- small things: text, dates, names, roles
def _text(value, most=WORD_MOST):
    """What a device wrote, fit to keep and to put into XML and JSON: printable characters only (a line end becomes a
    space), and no longer than most."""
    return "".join(c if c.isprintable() else " " if c.isspace() else "" for c in str(value if value is not None else ""))[:most]


def _flag(value, default=False):
    text = str(value if value is not None else "").strip().lower()
    return text in ("true", "1", "yes", "on") if text else default


def _split(t):
    ms = int(round(float(t) * 1000))
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(ms // 1000)), ms % 1000


def iso3(t):
    """2026-12-12T22:40:11.000Z: how a mission, an item and a change give a time (always three digits)."""
    return "%s.%03dZ" % _split(t)


def iso1(t):
    """2026-12-12T22:41:07.5Z: how a subscription, a file and a notice's change give a time (milliseconds as a plain number)."""
    return "%s.%dZ" % _split(t)


def stamp(t):
    """2026-12-12T22:45:03Z: the time of an event on the stream."""
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t))


def _when(text):
    """An ISO date-time a device sent, as seconds; None when there is none."""
    if not text:
        return None
    try:
        d = datetime.fromisoformat(str(text).strip().replace("Z", "+00:00"))
        return (d if d.tzinfo else d.replace(tzinfo=timezone.utc)).timestamp()
    except (ValueError, OverflowError):
        raise MissionError("That is not a date and time (it is written as 2026-01-31T12:00:00.000Z).")


def clean_name(name):
    """A mission's name as it is kept, or MissionError. See the module's notes for the rule and why."""
    name = str(name or "").strip()
    if not name:
        raise MissionError("A mission needs a name.")
    if len(name) > NAME_MOST or name.lower() in RESERVED or any(not c.isprintable() or c in "/\\" for c in name):
        raise MissionError("A mission's name is at most %d characters, without slashes, and not one of: %s." % (NAME_MOST, ", ".join(RESERVED)))
    return name


def role_json(role):
    return {"type": role, "permissions": list(PERMISSIONS[role])}


def may(role, permission):
    return role in PERMISSIONS and permission in PERMISSIONS[role]


def _stronger(a, b):
    return a if RANK.get(a, 0) >= RANK.get(b, 0) else b


# ---- tokens and passwords
def _b64(raw):
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _unb64(text):
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def sign(secret, claims):
    """A JSON Web Token signed HS256 with that secret. The same claims give the same token, so a subscription's token
    need not be kept: it is made again from what is kept."""
    head = _b64(b'{"alg":"HS256"}')
    body = _b64(json.dumps(claims, separators=(",", ":")).encode("utf-8"))
    return "%s.%s.%s" % (head, body, _b64(hmac.new(secret, ("%s.%s" % (head, body)).encode("ascii"), hashlib.sha256).digest()))


def unsign(secret, token):
    """The claims of a token that secret signed, or None for anything else (another signature, another algorithm,
    "none", not a token at all)."""
    try:
        head, body, signature = str(token).split(".")
        if len(token) > 4096 or json.loads(_unb64(head)).get("alg") != "HS256":
            return None
        good = hmac.new(secret, ("%s.%s" % (head, body)).encode("ascii"), hashlib.sha256).digest()
        if not hmac.compare_digest(good, _unb64(signature)):
            return None
        claims = json.loads(_unb64(body))
        return claims if isinstance(claims, dict) else None
    except (ValueError, TypeError, AttributeError):
        return None


def hash_password(password):
    """A password as it is kept: never itself, only what proves a later one is the same."""
    salt = secrets.token_bytes(16)
    return "pbkdf2-sha256$%d$%s$%s" % (PW_ROUNDS, salt.hex(), hashlib.pbkdf2_hmac("sha256", str(password).encode("utf-8"), salt, PW_ROUNDS).hex())


def password_matches(password, kept):
    try:
        _, rounds, salt, good = str(kept).split("$")
        return hmac.compare_digest(hashlib.pbkdf2_hmac("sha256", str(password).encode("utf-8"), bytes.fromhex(salt), int(rounds)).hex(), good)
    except ValueError:
        return False


def _bearer(req):
    said = req.header("MissionAuthorization") or req.header("Authorization")
    return said[7:].strip() if said.startswith("Bearer ") else ""


def _api(req):
    """The API version a request asks for; 2 when it does not say, as the official server counts it."""
    try:
        return int(req.header("API_VERSION") or 2)
    except ValueError:
        return 2


def _body_json(req):
    try:
        return json.loads((req.body or b"").decode("utf-8"))
    except (ValueError, RecursionError):
        raise MissionError("That request's body is not readable JSON.")


def _strings(value, most):
    """The texts in a list a device sent, each once, in order; anything else in it is left out."""
    out = []
    for x in value if isinstance(value, list) else []:
        if isinstance(x, str) and x not in out and len(out) < most:
            out.append(x)
    return out


# ---- an item's event and its summary
def kept_form(xml):
    """An event as this store keeps it and hands it out: the event element alone, without its addressee list.
    Returns (bytes, element). MissionError when it cannot be read."""
    if not xml or b"<!DOCTYPE" in xml or b"<!ENTITY" in xml:
        raise MissionError("That event cannot be read.")
    xml = R.without_marti(xml).strip()
    try:
        ev = ET.fromstring(xml)
        if not (xml.startswith(b"<event") and xml.endswith((b"</event>", b"/>"))):     # something before or after it: written anew from what was read
            xml = ET.tostring(ev, encoding="unicode").encode("utf-8")
    except (ET.ParseError, ValueError, LookupError):
        raise MissionError("That event cannot be read.")
    if ev.tag != "event" or len(xml) > EVENT_MOST:
        raise MissionError("That event cannot be read.")
    return xml, ev


def details_of(ev):
    """The summary of a map item that goes with it in a mission's lists and notices, read from its event as the
    official server reads it: its type, name, icon, color, attachments, and its place unless that is 0/0."""
    out, detail = {"type": _text(ev.get("type"), 60)}, ev.find("detail")
    for el in (detail if detail is not None else ()):
        a = el.attrib
        if el.tag == "contact" and a.get("callsign"):
            out["callsign"] = _text(a["callsign"])
        elif el.tag == "title" and a.get("title"):
            out["title"] = _text(a["title"])
        elif el.tag == "usericon" and a.get("iconsetpath"):
            out["iconsetPath"] = _text(a["iconsetpath"])
        elif el.tag == "color" and (a.get("argb") or a.get("value")):
            out["color"] = _text(a.get("argb") or a.get("value"), 20)
        elif el.tag == "strokeColor" and a.get("value"):
            out["color"] = _text(a["value"], 20)
        elif el.tag == "link_attr" and a.get("color"):
            out["color"] = _text(a["color"], 20)
        elif el.tag == "attachment_list" and a.get("hashes"):
            out["attachments"] = [h for h in (_text(x.strip(' "'), 80) for x in a["hashes"].strip("[] ").split(",")[:20]) if h]
    try:
        pt = ev.find("point")
        lat, lon = float(pt.get("lat")), float(pt.get("lon"))
        if lat and lon and -90 <= lat <= 90 and -180 <= lon <= 180:
            out["location"] = {"lat": lat, "lon": lon}
    except (TypeError, ValueError, AttributeError):
        pass
    return {k: out[k] for k in ("type", "callsign", "title", "iconsetPath", "color", "attachments", "location") if k in out}


def file_meta(row):
    """What is kept of a file with a mission that holds it, from the shelf's own row (services/tak_files.py)."""
    return {"hash": row["hash"], "name": _text(row.get("name"), 120), "size": int(row.get("size") or 0), "mime": _text(row.get("mime") or "application/octet-stream", 100), "t": float(row.get("t") or 0),
            "submitter": _text(row.get("creator") or row.get("device"), 60), "creator_uid": _text(row.get("creator_uid")), "keywords": [_text(k, 40) for k in list(row.get("keywords") or [])[:10]]}


def file_json(f):
    """A file as a mission's contents and changes show it. Its uid is its hash: the shelf knows it by nothing else."""
    return {"filename": f["name"], "keywords": list(f["keywords"]), "mimeType": f["mime"], "name": f["name"], "submissionTime": iso1(f["t"]), "submitter": f["submitter"], "uid": f["hash"],
            "creatorUid": f["creator_uid"], "hash": f["hash"], "size": f["size"], "expiration": -1}


# ---- the server's own events about missions (research/tak/missions.md, section 4.2)
def notice(kind, what, name, guid, author="", tool="public", inner="", now=None, uid=None):
    """One of the server's own events about a mission, in the exact form TAK apps are sent by the official server:
    kind the event type (t-x-m-...), what the type on its mission element. A uid of its own each time, twenty seconds
    to live, a point at 0/0, no addressee list and no XML declaration."""
    now = time.time() if now is None else now
    mission = "<mission type=%s tool=%s name=%s guid=%s%s" % (quoteattr(what), quoteattr(tool or ""), quoteattr(name), quoteattr(guid), " authorUid=%s" % quoteattr(author) if author else "")
    return ('<event how="h-g-i-g-o" type=%s version="2.0" uid=%s start="%s" time="%s" stale="%s"><point ce="9999999" le="9999999" hae="0" lat="0" lon="0"/><detail>%s%s</detail></event>'
            % (quoteattr(kind), quoteattr(uid or str(uuid.uuid4())), stamp(now), stamp(now), stamp(now + NOTICE_LIVES_S), mission, ">%s</mission>" % inner if inner else "/>")).encode("utf-8")


def notice_created(name, guid, author="", tool="public", now=None, uid=None):
    """t-x-m-n: a mission was made. For every connected device except the one that made it."""
    return notice("t-x-m-n", "CREATE", name, guid, author, tool, "", now, uid)


def notice_deleted(name, guid, author="", tool="public", now=None, uid=None):
    """t-x-m-d: a mission was deleted. For every connected device except the one that deleted it."""
    return notice("t-x-m-d", "DELETE", name, guid, author, tool, "", now, uid)


def notice_content(name, guid, change, author="", tool="public", now=None, uid=None):
    """t-x-m-c: a map item or a file was added to a mission or removed from it. For every device with a live
    subscription to the mission, the author included. change: {"type": ADD_CONTENT or REMOVE_CONTENT, "t", "creator",
    and "uid" with "details" (a map item) or "file" (what file_meta gives)}."""
    return notice("t-x-m-c", "CHANGE", name, guid, author, tool, changes_xml(name, guid, change), now, uid)


def changes_xml(name, guid, change):
    """The <MissionChanges> inside a content notice: one change, its parts in the order the captured events have."""
    f, d = change.get("file"), change.get("details")
    if f:
        what = ("<contentResource><creatorUid>%s</creatorUid><expiration>-1</expiration><groupVector>000</groupVector><hash>%s</hash><mimeType>%s</mimeType><name>%s</name><size>%d</size>"
                "<submissionTime>%s</submissionTime><submitter>%s</submitter><uid>%s</uid></contentResource>"
                % (escape(f["creator_uid"]), escape(f["hash"]), escape(f["mime"]), escape(f["name"]), f["size"], iso1(f["t"]), escape(f["submitter"]), escape(f["hash"])))
    else:
        what = "<contentUid>%s</contentUid>" % escape(change.get("uid") or "")
    details = ""
    if d and not f:
        attrs = "".join(" %s=%s" % (k, quoteattr(str(d[k]))) for k in ("type", "callsign", "title", "iconsetPath", "color", "name", "category") if d.get(k))
        inner = "".join("<attachment>%s</attachment>" % escape(a) for a in d.get("attachments") or [])
        if d.get("location"):
            inner += '<location lat="%r" lon="%r"/>' % (float(d["location"]["lat"]), float(d["location"]["lon"]))
        details = "<details%s>%s</details>" % (attrs, inner) if inner else "<details%s/>" % attrs
    return ("<MissionChanges><MissionChange>%s<creatorUid>%s</creatorUid><isFederatedChange>false</isFederatedChange>%s<missionName>%s</missionName><timestamp>%s</timestamp><type>%s</type>%s"
            "</MissionChange></MissionChanges>" % (what, escape(change.get("creator") or ""), "<missionGuid>%s</missionGuid>" % escape(guid) if CHANGE_HAS_GUID else "", escape(name),
                                                   iso1(change["t"]), escape(change["type"]), details))


class _Caller:
    """Who asks, as far as it can be known (see "Who is believed" at the top)."""

    def __init__(self, req, device):
        device = device if isinstance(device, dict) else {}
        self.req, self.query = req, req.query
        self.known = _text(device.get("uid"))                       # what the caller of handle() knows: counts as proof
        self.callsign = _text(device.get("callsign"), 60)
        self.cert = _text(getattr(req, "device", ""), 60)           # the name on the certificate shown at the door: counts as proof
        self.door = self.known or self.cert or str(getattr(req, "peer", "") or "").rsplit(":", 1)[0] or "?"     # whom wrong passwords are counted against

    def uid(self, param):
        """Who this is by name: the uid the caller knows, else the one the device gives in that parameter."""
        return self.known or _text(self.query.get(param))


def _work():
    """What an action leaves to do once the database has taken it: events for the stream ("sends"), words for the
    listeners ("told"), the change in bytes of kept events, and what to change in memory ("after")."""
    return {"sends": [], "told": [], "bytes": 0, "after": []}


class Missions:
    def __init__(self, folder, files, clock=time.time, node="meshfu", most_missions=MISSIONS_MOST, most_items=ITEMS_MOST, most_files=FILES_MOST, most_changes=CHANGES_MOST,
                 most_bytes=EVENTS_BYTES_MOST, strict=True, delete_needs_owner=False):
        """folder: where the store keeps its one small database (missions.db) and the secret its tokens are signed
        with (secret.key, mode 0600). files: the tak_files.Files shelf; a mission names a file by its hash and keeps
        what the shelf knew of it. clock: the time, for tests. node: the nodeId of every answer and the tokens' issuer.
        strict, delete_needs_owner: the official server's two switches, with its defaults.
        Safe to call from several threads: one lock around everything, as the shelf has."""
        self.dir, self.files, self.clock, self.node = folder, files, clock, node
        self.most_missions, self.most_items, self.most_files, self.most_changes, self.most_bytes = most_missions, most_items, most_files, most_changes, most_bytes
        self.strict, self.delete_needs_owner = strict, delete_needs_owner
        self.send = None                                  # set by the stream: send(xml, [device uids]) for what a call at the door or an operator caused; from any thread
        self._listeners, self._mu = [], threading.RLock()
        self._live, self._here = {}, {}                   # mission id -> device uids with a live subscription; device uid -> its connections
        self._tries, self._seen, self._seen_bytes, self._wanted = {}, OrderedDict(), 0, OrderedDict()
        os.makedirs(folder, mode=0o700, exist_ok=True)
        self._secret = self._load_secret()
        path = os.path.join(folder, "missions.db")
        if not os.path.exists(path):
            os.close(os.open(path, os.O_WRONLY | os.O_CREAT, 0o600))      # password hashes and who is subscribed: for this user only
        self._db = sqlite3.connect(path, check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        self._db.execute("PRAGMA journal_mode=WAL")
        self._db.execute("PRAGMA synchronous=NORMAL")
        self._db.executescript(SCHEMA)
        self._bytes = 0
        self._recount()

    def _load_secret(self):
        """The secret every token is signed with: made once, kept beside the database, readable by this user only."""
        path = os.path.join(self.dir, "secret.key")
        try:
            with open(path, "rb") as fh:
                secret = fh.read()
            if len(secret) >= 32:
                return secret
        except OSError:
            pass
        secret = secrets.token_bytes(32)
        try:
            os.remove(path)
        except OSError:
            pass
        with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as fh:
            fh.write(secret)
        return secret

    def close(self):
        with self._mu:
            self._db.close()

    def _recount(self):
        self._bytes = self._db.execute("SELECT COALESCE(SUM(LENGTH(xml)), 0) FROM items").fetchone()[0]

    # ---- the seams
    def on_change(self, fn):
        """fn(dict) for every change, after it is kept: {"what": made | edited | deleted | added | removed |
        subscribed | unsubscribed, "mission": name, "by": uid, and "item": uid, "file": hash or "device": uid}.
        Called on the thread that made the change (for a stream event that is the stream's own): it must not wait."""
        self._listeners.append(fn)

    def connected(self, device_uid):
        """The stream knows who is behind a connection (its first own report). Notices for everyone go to these."""
        with self._mu:
            if device_uid and (device_uid in self._here or len(self._here) < HERE_MOST):
                self._here[device_uid] = self._here.get(device_uid, 0) + 1

    def disconnected(self, device_uid):
        """A connection of that device ended. With its last one its live subscriptions end, as on the official server:
        it is told of nothing until it subscribes again (the stored subscriptions, with role and token, stay). While
        another connection of the same device is still there they are kept: a device that is back and has subscribed
        before its old connection was noticed dead would otherwise lose what it just asked for."""
        with self._mu:
            left = self._here.get(device_uid, 0) - 1
            if left > 0:
                self._here[device_uid] = left
                return
            self._here.pop(device_uid, None)
            for uids in self._live.values():
                uids.discard(device_uid)

    def live(self, name):
        """The device uids with a live subscription to a mission: who a content notice and an item's event go to."""
        with self._mu:
            m = self._find(name)
            return sorted(self._live.get(m["id"], ())) if m is not None else []

    def everyone(self, but=""):
        """The connected devices except one (the author): who is told that a mission was made, changed or deleted."""
        with self._mu:
            return sorted(u for u in self._here if u.lower() != str(but or "").lower())

    def hashes(self):
        """The hashes of every file a mission holds: what the shelf must not let go by age."""
        with self._mu:
            return {r[0] for r in self._db.execute("SELECT DISTINCT hash FROM files")}

    def holds(self, uid):
        """The names of the missions that hold a map item. (The official server by default does not pass on an event
        of such an item unless it is addressed to its mission; the stream may ask this to do the same.)"""
        with self._mu:
            return [r[0] for r in self._db.execute("SELECT m.name FROM items i JOIN missions m ON m.id = i.mission WHERE i.uid=? ORDER BY m.id", (str(uid),))]

    def _emit(self, work, send=True):
        for xml, uids in work["sends"] if send and self.send else ():
            if uids:
                try:
                    self.send(xml, list(uids))
                except Exception:
                    pass                                  # a stream that cannot send now must not undo what is kept
        for row in work["told"]:
            for fn in list(self._listeners):
                try:
                    fn(dict(row))
                except Exception:
                    pass

    def _do(self, fn, *args, send=True):
        """One action as a whole: under the lock, kept or not at all, and only then said to the stream and the listeners."""
        work = _work()
        with self._mu:
            with self._db:
                got = fn(work, *args)
            self._bytes += work["bytes"]
            for step in work["after"]:
                step()
        self._emit(work, send)
        return got, work

    # ---- rows
    def _find(self, name):
        return self._db.execute("SELECT * FROM missions WHERE low=?", (str(name or "").strip().lower(),)).fetchone()

    def _need(self, name):
        """The mission of that name; else 404, or 410 when one of that name was deleted (both without a body, as officially)."""
        m = self._find(name)
        if m is None:
            raise MissionError("", 410 if self._db.execute("SELECT 1 FROM gone WHERE low=?", (str(name or "").strip().lower(),)).fetchone() else 404)
        return m

    def _mine(self, name):
        m = self._find(name)
        if m is None:
            raise MissionError("There is no mission of that name.", 404)
        return m

    def _count(self, table, mid):
        return self._db.execute("SELECT COUNT(*) FROM %s WHERE mission=?" % table, (mid,)).fetchone()[0]

    def _change(self, m, kind, by, now, uid=None, digest=None, body=None):
        cur = self._db.execute("INSERT INTO changes (mission, type, t, creator, uid, hash, body) VALUES (?,?,?,?,?,?,?)", (m["id"], kind, now, by, uid, digest, json.dumps(body) if body else None))
        if kind != CREATE:
            self._db.execute("UPDATE missions SET edited=? WHERE id=?", (now, m["id"]))
        return cur.lastrowid

    def _trim(self, mid):
        """The oldest changes go when a mission has more than it keeps. Not the newest "added" of what it still holds,
        nor its creation: the short list of changes a device catches up with must still name everything in it."""
        over = self._count("changes", mid) - self.most_changes
        if over > 0:
            self._db.execute("DELETE FROM changes WHERE id IN (SELECT id FROM changes WHERE mission=? AND type != 'CREATE_MISSION' AND id NOT IN (SELECT seq FROM items WHERE mission=?)"
                             " AND id NOT IN (SELECT seq FROM files WHERE mission=?) ORDER BY id LIMIT ?)", (mid, mid, mid, over))

    def _token(self, kind, ident, m, t):
        """The claims are the official server's: an id, when, the kind as subject and as the name of a claim that holds
        the id again, the issuer, and the mission by name and guid. No expiry."""
        return sign(self._secret, {"jti": ident, "iat": int(t), "sub": kind, "iss": self.node, kind: ident, "MISSION_NAME": m["name"], "MISSION_GUID": m["guid"]})

    # ---- who may do what
    def _token_role(self, m, req):
        """The role a request's token gives in this mission, or None: the role kept with the subscription it names, or
        the mission's default role for a token given for the password alone. (The official server compares the
        mission's name; the guid is compared too, so that a token does not outlive its mission in a later one of the
        same name.)"""
        claims = unsign(self._secret, _bearer(req))
        if not claims or claims.get("MISSION_NAME") != m["name"] or claims.get("MISSION_GUID") != m["guid"]:
            return None
        if claims.get("sub") == "SUBSCRIPTION":
            row = self._db.execute("SELECT role FROM subs WHERE mission=? AND sid=?", (m["id"], str(claims.get("SUBSCRIPTION") or ""))).fetchone()
            return row["role"] if row else None
        return (m["default_role"] or SUBSCRIBER) if claims.get("sub") == "ACCESS" else None

    def _own(self, m, me, c):
        """The role of the caller's own stored subscription, when something other than its word says who it is: the
        certificate it shows (the one the subscription was made under), or the caller of handle() knowing its uid."""
        if c.cert:
            rows = self._db.execute("SELECT role FROM subs WHERE mission=? AND username=?" + (" AND uid=?" if me else ""), (m["id"], c.cert) + ((me,) if me else ())).fetchall()
        elif c.known:
            rows = self._db.execute("SELECT role FROM subs WHERE mission=? AND uid=? AND username=''", (m["id"], c.known)).fetchall()
        else:
            return None
        return max((r["role"] for r in rows), key=lambda r: RANK.get(r, 0), default=None)

    @staticmethod
    def _its_own(c, s, role):
        """May this request have (or end) that stored subscription? Yes for the device it belongs to: one that shows
        the certificate it was made under (it was found by that name), or that the caller of handle() knows by its
        uid. Yes for a request whose own role is at least as strong: the token opens nothing new to it. Not for a
        uid in the query alone, which would let any device act as another (as the owner, say)."""
        return bool(s["username"]) or (bool(c.known) and c.known == s["uid"]) or RANK.get(s["role"], 0) <= RANK.get(role, 0)

    def _role(self, m, c, me=""):
        role = self._token_role(m, c.req)
        if role:
            return role
        own = self._own(m, me, c)
        return own if m["pw"] else _stronger(own, m["default_role"] or SUBSCRIBER)

    def _must(self, m, c, me, permission):
        role = self._role(m, c, me)
        if not may(role, permission):
            raise MissionError("That is not allowed in this mission for this device.", 403)
        return role

    def _password(self, m, password, c):
        """Is that the mission's password? A mission without one lets anything by, as the official check does. Wrong
        tries are counted against the device at the door; after eight in ten minutes the next are refused unread."""
        if not m["pw"]:
            return True
        if not password:
            return False
        now = self.clock()
        tries = [t for t in self._tries.get(c.door, ()) if t > now - TRIES_S]
        if c.door not in self._tries and len(self._tries) >= TRIERS_MOST:
            self._tries = {d: ts for d, ts in self._tries.items() if ts[-1] > now - TRIES_S}
        if len(tries) >= TRIES_MOST or (c.door not in self._tries and len(self._tries) >= TRIERS_MOST):
            raise MissionError("Too many wrong passwords from this device. Wait ten minutes and try again.", 403)
        if password_matches(str(password)[:WORD_MOST], m["pw"]):
            return True
        self._tries[c.door] = tries + [now]
        return False

    # ---- answers
    def _wrap(self, kind, data, status=200):
        return Reply(status, json.dumps({"version": API_VERSION, "type": kind, "data": data, "nodeId": self.node}), kind="application/json")

    def _json(self, m, details=False, clear=False, token=None, owner=False, changes=None, logs=False):
        """A mission as TAK apps read it. details: each item with its summary (the call for one mission; the list
        leaves them out). clear: without its content (a mission behind a password in the list, or one the device may
        not read)."""
        out = {"name": m["name"], "description": m["description"], "chatRoom": m["chat_room"], "baseLayer": m["base_layer"], "bbox": m["bbox"], "path": m["path"], "classification": m["classification"],
               "tool": m["tool"], "keywords": json.loads(m["keywords"]), "creatorUid": m["creator"], "createTime": iso3(m["created"]), "groups": [GROUP], "externalData": [], "feeds": [],
               "mapLayers": [], "inviteOnly": False, "expiration": -1, "guid": m["guid"], "uids": [], "contents": [], "passwordProtected": bool(m["pw"])}
        if m["edited"]:
            out["lastEdited"] = iso3(m["edited"])
        if m["default_role"]:
            out["defaultRole"] = role_json(m["default_role"])
        if owner:
            out["ownerRole"] = role_json(OWNER)
        if token:
            out["token"] = token
        if not clear:
            for r in self._db.execute("SELECT uid, t, creator, details FROM items WHERE mission=? ORDER BY added", (m["id"],)):
                out["uids"].append(dict({"data": r["uid"], "timestamp": iso3(r["t"]), "creatorUid": r["creator"]}, **({"details": json.loads(r["details"])} if details else {})))
            for r in self._db.execute("SELECT t, creator, meta FROM files WHERE mission=? ORDER BY seq", (m["id"],)):
                out["contents"].append({"data": file_json(json.loads(r["meta"])), "timestamp": iso3(r["t"]), "creatorUid": r["creator"]})
        if changes is not None:
            out["missionChanges"] = changes
        if logs:
            out["logs"] = []
        return out

    def _sub_json(self, m, s, token=True):
        out = {"clientUid": s["uid"], "username": s["username"] or s["callsign"] or "anonymous", "createTime": iso1(s["t"]), "role": role_json(s["role"])}
        if token:
            out["token"] = self._token("SUBSCRIPTION", s["sid"], m, s["t"])
        return out

    def _window(self, q):
        """The time span a device asks changes for: secago wins over start; no bound means everything."""
        try:
            secago = int(q.get("secago") or 0)
        except ValueError:
            raise MissionError("secago is a whole number of seconds.")
        start, end = (self.clock() - secago if secago > 0 else _when(q.get("start"))), _when(q.get("end"))
        if start is not None and end is not None and start >= end:
            raise MissionError("invalid time range")
        return start, end

    def _changes(self, m, start=None, end=None, squashed=False):
        """A mission's changes as TAK apps read them, newest first. squashed: where things stand, not how they got
        there: the newest "added" of each item and file the mission holds, the newest "removed" of each one it no
        longer holds, and its creation."""
        rows = [r for r in self._db.execute("SELECT * FROM changes WHERE mission=? ORDER BY id", (m["id"],)) if (start is None or r["t"] >= start) and (end is None or r["t"] <= end)]
        if squashed:
            held = {("u", r[0]) for r in self._db.execute("SELECT uid FROM items WHERE mission=?", (m["id"],))} | {("f", r[0]) for r in self._db.execute("SELECT hash FROM files WHERE mission=?", (m["id"],))}
            last = {}
            for r in rows:
                key = ("u", r["uid"]) if r["uid"] else ("f", r["hash"]) if r["hash"] else ("", r["id"])
                if not key[0] or (r["type"] == ADD) == (key in held):
                    last[key] = r
            rows = sorted(last.values(), key=lambda r: r["id"])
        out = []
        for r in reversed(rows):
            body = json.loads(r["body"] or "{}")
            row = {"isFederatedChange": False, "type": r["type"], "timestamp": iso3(r["t"]), "serverTime": iso3(r["t"]), "missionName": m["name"], "missionGuid": m["guid"], "creatorUid": r["creator"]}
            if r["uid"]:
                row["contentUid"] = r["uid"]
                if body.get("details"):
                    row["details"] = body["details"]
            elif r["hash"] and body.get("file"):
                row["contentResource"] = file_json(body["file"])
            out.append(row)
        return out

    # ---- the door: every call under /Marti/api/missions, and the one event of an item
    def handle(self, req, device=None):
        """One request from a TAK device -> Reply, or None when the path is not a mission's (the caller goes on to its
        other handlers). device: {"uid", "callsign"} as far as the caller knows who asks; either may be empty."""
        path = (req.path or "").rstrip("/")
        if not (path == BASE or path.startswith(BASE + "/") or (path.startswith(ONE_EVENT) and req.method in ("GET", "HEAD")) or (req.method == "PUT" and FILE_KEYWORDS.fullmatch(path))):
            return None
        try:
            return self._do(self._route, _Caller(req, device), path)[0]
        except MissionError as e:
            return Reply(e.status, str(e))

    def _route(self, work, c, path):
        q, method = c.query, ("GET" if c.req.method == "HEAD" else c.req.method)
        if path.startswith(ONE_EVENT):
            return self._one_event(c, path[len(ONE_EVENT):])
        if not path.startswith(BASE):
            return Reply(200, "")                         # keywords for a file on the shelf: taken and not kept (the shelf has no way to set them)
        parts = [p for p in path[len(BASE):].split("/") if p]
        nothing = Reply(404, "")
        if not parts:
            return self._list(q) if method == "GET" else nothing
        name, sub = parts[0].strip(), "/".join(parts[1:])
        if name.lower() in RESERVED:                      # no invitations are kept here: the two lists a device asks for are empty
            return self._wrap("MissionInvitation", []) if method == "GET" and (name, sub) in (("all", "invitations"), ("invitations", "")) else nothing
        if not sub:
            if method == "GET":
                return self._get(c, name)
            if method in ("PUT", "POST"):
                return self._create(work, c, name)
            return self._delete(work, c, name) if method == "DELETE" else nothing
        m = self._need(name)
        call = (method, sub)
        if call == ("PUT", "subscription"):
            return self._subscribe(work, c, m)
        if call == ("GET", "subscription"):
            me = c.uid("uid")
            role = self._must(m, c, me, READ)             # it carries the token, so not for one who may not read
            s = self._db.execute("SELECT * FROM subs WHERE mission=? AND uid=? AND username=?", (m["id"], me, c.cert)).fetchone()
            if s is None:
                raise MissionError("Mission subscription not found", 404)
            return self._wrap(SUBSCRIPTION_KIND, self._sub_json(m, s, token=self._its_own(c, s, role)))
        if call == ("DELETE", "subscription"):
            return self._unsubscribe(work, c, m)
        if call == ("PUT", "contents"):
            return self._add(work, c, m)
        if call == ("DELETE", "contents"):
            return self._take_out(work, c, m)
        if call == ("PUT", "keywords"):
            return self._keywords(work, c, m)
        if call == ("PUT", "contents/missionpackage"):    # a data package unpacked into a mission: not done here; answered as "nothing clashed"
            self._must(m, c, c.uid("creatorUid"), WRITE)
            return self._wrap("MissionChange", [])
        if call == ("GET", "token"):                      # a token for the password alone; it gives the mission's default role
            if not self._password(m, q.get("password") or "", c):
                raise MissionError("That is not this mission's password.", 403)
            return self._wrap("java.lang.String", self._token("ACCESS", str(uuid.uuid4()), m, self.clock()), 201)
        if method != "GET" or sub not in ("subscriptions", "subscriptions/roles", "role", "cot", "changes", "log", "layers", "contacts"):
            return nothing
        role = self._must(m, c, c.uid("uid"), READ)
        if sub == "subscriptions":
            return self._wrap("MissionSubscription", [r[0] for r in self._db.execute("SELECT DISTINCT uid FROM subs WHERE mission=? ORDER BY t", (m["id"],))])
        if sub == "subscriptions/roles":
            return self._wrap("MissionSubscription", [self._sub_json(m, s, token=False) for s in self._db.execute("SELECT * FROM subs WHERE mission=? ORDER BY t", (m["id"],))])
        if sub == "role":
            return self._wrap(ROLE_KIND, role_json(role))
        if sub == "cot":                                  # the newest event of every item, for a device that subscribes later or was away
            return Reply(200, XML_HEAD + b"<events>" + b"".join(bytes(r[0]) + b"\n" for r in self._db.execute("SELECT xml FROM items WHERE mission=? ORDER BY added", (m["id"],))) + b"</events>",
                         kind="application/xml")
        if sub == "changes":
            return self._wrap("MissionChange", self._changes(m, *self._window(q), squashed=_flag(q.get("squashed"), True)))
        if sub == "contacts":
            return Reply(200, "[]", kind="application/json")
        return self._wrap(LOG_KIND if sub == "log" else "MissionLayer", [])

    def _one_event(self, c, uid):
        """GET /Marti/api/cot/xml/UID: the newest event of an item, from a mission this device may read."""
        for r in self._db.execute("SELECT mission, xml FROM items WHERE uid=? ORDER BY t DESC", (uid,)).fetchall():
            m = self._db.execute("SELECT * FROM missions WHERE id=?", (r["mission"],)).fetchone()
            if m is not None and may(self._role(m, c, c.known), READ):
                return Reply(200, XML_HEAD + bytes(r["xml"]), kind="application/xml")
        return Reply(404, "")

    def _list(self, q):
        """Every mission of the tool asked for ("public" unless said). Left out unless asked for: those behind a
        password (passwordProtected=true; they come without content) and those whose default role is not the plain
        subscriber (defaultRole=true)."""
        with_password, any_role = _flag(q.get("passwordProtected")), _flag(q.get("defaultRole"))
        rows = self._db.execute("SELECT * FROM missions WHERE tool=? ORDER BY id", (q.get("tool") or "public",)).fetchall()
        return self._wrap("Mission", [self._json(m, clear=bool(m["pw"])) for m in rows if (with_password or not m["pw"]) and (any_role or (m["default_role"] or SUBSCRIBER) == SUBSCRIBER)])

    def _get(self, c, name):
        m, q, token, refused = self._need(name), c.query, None, False
        if q.get("password"):                             # the right password gives the mission and a token for it
            if self._password(m, q["password"], c):
                token = self._token("ACCESS", str(uuid.uuid4()), m, self.clock())
            else:
                refused = True
        elif not may(self._role(m, c, c.uid("uid")), READ):
            refused = True
        if refused and _api(c.req) <= 2:
            raise MissionError("This mission is not open to this device.", 403)
        changes = self._changes(m, *self._window(q)) if _flag(q.get("changes")) and not refused else None
        return self._wrap("Mission", [self._json(m, details=True, clear=refused, token=token, changes=changes, logs=_flag(q.get("logs")) and not refused)])

    def _create(self, work, c, name):
        """PUT /Marti/api/missions/NAME: a new mission (201, with the owner's token), or new values for one that is
        there (200). Values come from the query and, when the body is JSON, from the mission written there."""
        q, me = dict(c.query), c.uid("creatorUid")
        if "application/json" in c.req.header("content-type").lower() and (c.req.body or b"").strip():
            said = _body_json(c.req)
            if not isinstance(said, dict):
                raise MissionError("exception parsing mission json!")
            q.update({k: said[k] for k in list(FIELDS) + ["tool", "inviteOnly"] if said.get(k) is not None})
            if said.get("defaultRole") is not None:
                q["defaultRole"] = said["defaultRole"].get("type") if isinstance(said["defaultRole"], dict) else said["defaultRole"]
        fields = {col: _text(q.get(key), TEXT_MOST if key == "description" else WORD_MOST) for key, col in FIELDS.items()}
        role, password = (str(q["defaultRole"]) if q.get("defaultRole") else None), str(q.get("password") or "")[:WORD_MOST]
        if role is not None and role not in PERMISSIONS:
            raise MissionError("A default role is one of: %s." % ", ".join(PERMISSIONS))
        m = self._find(name)
        if m is not None:
            return self._update(work, c, m, me, fields, role, password)
        if _flag(q.get("inviteOnly")):
            raise MissionError("This server keeps no invitations, so it cannot keep an invite-only mission. Use a password instead.")
        m = self._new(work, name, me, fields, password, role, _text(q.get("tool") or "public", 60))
        now = m["created"]
        self._db.execute("INSERT INTO subs (mission, uid, username, sid, role, t, callsign) VALUES (?,?,?,?,?,?,?)", (m["id"], me, c.cert, str(uuid.uuid4()), OWNER, now, c.callsign))
        s = self._db.execute("SELECT * FROM subs WHERE mission=? AND uid=? AND username=?", (m["id"], me, c.cert)).fetchone()
        if me:                                            # the maker is told of changes without subscribing first
            work["after"].append(lambda: self._live.setdefault(m["id"], set()).add(me))
        return self._wrap("Mission", [self._json(m, details=True, token=self._token("SUBSCRIPTION", s["sid"], m, s["t"]), owner=True)], 201)

    def _new(self, work, name, by, fields, password, role, tool):
        name = clean_name(name)
        if self._db.execute("SELECT COUNT(*) FROM missions").fetchone()[0] >= self.most_missions:
            raise MissionError("This server keeps at most %d missions. Delete one first." % self.most_missions, 507)
        now = self.clock()
        self._db.execute("INSERT INTO missions (low, name, guid, description, chat_room, base_layer, bbox, path, classification, tool, creator, created, pw, default_role) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                         (name.lower(), name, str(uuid.uuid4()), fields.get("description", ""), fields.get("chat_room", ""), fields.get("base_layer", ""), fields.get("bbox", ""), fields.get("path", ""),
                          fields.get("classification", ""), tool or "public", by, now, hash_password(password) if password else None, role))
        self._db.execute("DELETE FROM gone WHERE low=?", (name.lower(),))
        m = self._find(name)
        self._change(m, CREATE, by, now)
        work["sends"].append((notice_created(m["name"], m["guid"], by, m["tool"], now), self.everyone(by)))
        work["told"].append({"what": "made", "mission": m["name"], "by": by})
        return m

    def _update(self, work, c, m, me, fields, role, password):
        """A mission that exists is given the values of the request, as the official server does it (a value the
        request leaves out becomes empty). A new password or default role is the owner's to set."""
        mine, now = self._must(m, c, me, WRITE), self.clock()
        sets = {col: v for col, v in fields.items() if v != m[col]}
        if password:
            if not may(mine, "MISSION_SET_PASSWORD"):
                raise MissionError("Only the mission's owner sets its password.", 403)
            sets["pw"] = hash_password(password)
        if role and role != m["default_role"]:
            if not may(mine, "MISSION_SET_ROLE") or RANK[role] > RANK[mine]:
                raise MissionError("Only the mission's owner sets its default role.", 403)
            sets["default_role"] = role
        if sets:
            self._db.execute("UPDATE missions SET %s, edited=? WHERE id=?" % ", ".join("%s=?" % col for col in sets), list(sets.values()) + [now, m["id"]])
            m = self._find(m["name"])
            work["sends"].append((notice("t-x-m-c-m", "CHANGE", m["name"], m["guid"], me, m["tool"], "", now), self.everyone(me)))
            work["told"].append({"what": "edited", "mission": m["name"], "by": me})
        return self._wrap("Mission", [self._json(m, details=True)])

    def _delete(self, work, c, name):
        m, me = self._need(name), c.uid("creatorUid")
        role = self._must(m, c, me, WRITE)
        if (self.delete_needs_owner or _flag(c.query.get("deepDelete"))) and not may(role, "MISSION_DELETE"):
            raise MissionError("Only the mission's owner may do that.", 403)
        gone = self._json(m, details=True)
        self._remove(work, m, me)
        return self._wrap("Mission", [gone])

    def _remove(self, work, m, by):
        """A mission goes, with its items, its list of changes and its subscriptions. Its files stay on the shelf."""
        now = self.clock()
        work["bytes"] -= self._db.execute("SELECT COALESCE(SUM(LENGTH(xml)), 0) FROM items WHERE mission=?", (m["id"],)).fetchone()[0]
        for table in ("items", "files", "changes", "subs"):
            self._db.execute("DELETE FROM %s WHERE mission=?" % table, (m["id"],))
        self._db.execute("DELETE FROM missions WHERE id=?", (m["id"],))
        self._db.execute("INSERT OR REPLACE INTO gone (low, t) VALUES (?,?)", (m["low"], now))      # so that its name answers 410, not 404
        self._db.execute("DELETE FROM gone WHERE low NOT IN (SELECT low FROM gone ORDER BY t DESC LIMIT ?)", (GONE_MOST,))
        work["after"].append(lambda: self._live.pop(m["id"], None))
        work["sends"].append((notice_deleted(m["name"], m["guid"], by, m["tool"], now), self.everyone(by)))
        work["told"].append({"what": "deleted", "mission": m["name"], "by": by})

    def _subscribe(self, work, c, m):
        """PUT .../subscription?uid=: 201 every time, also for one that is there already (the same token again).
        A mission with a password wants it, or a token, or a device known by its certificate; a password given for a
        mission that has none is refused, as officially. The live link is made here and nowhere else."""
        q, me = c.query, c.uid("uid")
        window = self._window(q) if _api(c.req) >= 3 else None
        due, own, password = self._token_role(m, c.req), self._own(m, me, c), q.get("password") or ""
        if m["pw"]:
            if password:
                if not self._password(m, password, c):
                    raise MissionError("That is not this mission's password.", 403)
            elif not due and not own:
                raise MissionError("This mission needs its password.", 403)
        elif password:
            raise MissionError("This mission has no password.", 403)
        if not me:
            raise MissionError("either 'uid' or 'topic' parameter must be specified")
        due, now = due or m["default_role"] or SUBSCRIBER, self.clock()
        s = self._db.execute("SELECT * FROM subs WHERE mission=? AND uid=? AND username=?", (m["id"], me, c.cert)).fetchone()
        if s is None:
            if self._count("subs", m["id"]) >= SUBS_MOST:
                raise MissionError("This mission has as many subscribers as this server keeps for one (%d)." % SUBS_MOST, 507)
            self._db.execute("INSERT INTO subs (mission, uid, username, sid, role, t, callsign) VALUES (?,?,?,?,?,?,?)", (m["id"], me, c.cert, str(uuid.uuid4()), due, now, c.callsign))
        else:                                             # a role is raised by a later subscribe, never lowered (see the module's notes)
            self._db.execute("UPDATE subs SET role=?, callsign=? WHERE mission=? AND uid=? AND username=?", (_stronger(s["role"], due), c.callsign or s["callsign"], m["id"], me, c.cert))
        s = self._db.execute("SELECT * FROM subs WHERE mission=? AND uid=? AND username=?", (m["id"], me, c.cert)).fetchone()
        work["after"].append(lambda: self._live.setdefault(m["id"], set()).add(me))
        work["told"].append({"what": "subscribed", "mission": m["name"], "device": me, "by": me})
        data = self._sub_json(m, s, token=self._its_own(c, s, due))      # the token of a stronger subscription only to its own device
        if window is not None:                            # only for a device that says it reads the newer answer
            data["mission"] = self._json(m, details=True, changes=self._changes(m, *window), logs=True)
        return self._wrap(SUBSCRIPTION_KIND, data, 201)

    def _unsubscribe(self, work, c, m):
        """DELETE .../subscription?uid=: the live link ends; the stored subscription too only with disconnectOnly=false,
        and only when it is the asker's own or no stronger than the asker's role (else only the live link ends). 200
        with nothing in it either way, also when there was nothing to end."""
        me = c.uid("uid")
        role = self._must(m, c, me, READ)
        if not me:
            raise MissionError("either 'uid' or 'topic' parameter must be specified")
        s = self._db.execute("SELECT * FROM subs WHERE mission=? AND uid=? AND username=?", (m["id"], me, c.cert)).fetchone()
        if s is None:                                     # not this device's (under this certificate): nothing of anyone else's is touched
            return Reply(200, "")
        kept = _flag(c.query.get("disconnectOnly"), True) or not self._its_own(c, s, role)
        if not kept:
            self._db.execute("DELETE FROM subs WHERE mission=? AND uid=? AND username=?", (m["id"], me, c.cert))
        work["after"].append(lambda: self._live.get(m["id"], set()).discard(me))
        work["told"].append({"what": "unsubscribed", "mission": m["name"], "device": me, "by": me, "kept": kept})
        return Reply(200, "")

    def _add(self, work, c, m):
        """PUT .../contents {"hashes": [...], "uids": [...]}: files from the shelf and map items into the mission."""
        me = c.uid("creatorUid")
        self._must(m, c, me, WRITE)
        said = _body_json(c.req)
        said = said if isinstance(said, dict) else {}
        folders = said.get("paths") if isinstance(said.get("paths"), dict) else {}      # folders are not kept: what is in them is
        parts = ([said] + [p for ps in folders.values() if isinstance(ps, list) for p in ps if isinstance(p, dict)])[:50]
        hashes = _strings([h for p in parts for h in _strings(p.get("hashes"), FILES_MOST)], FILES_MOST)
        uids = _strings([u for p in parts for u in _strings(p.get("uids"), ITEMS_MOST)], ITEMS_MOST)
        if not hashes and not uids:
            raise MissionError("at least one hash or uid must be provided in request")
        now = self.clock()
        for digest in hashes:
            got = self.files.get(digest) if HASH.match(digest.lower()) else None
            if got:                                       # a file the shelf does not have is passed over without a word (official)
                self._put_file(work, m, file_meta(got[1]), me, now)
        for uid in uids:
            self._add_uid(work, c, m, uid, me, now)
        return self._wrap("Mission", [self._json(self._find(m["name"]), details=True)])

    def _add_uid(self, work, c, m, uid, me, now):
        """A map item named by its uid (how iTAK adds one: the event first, as any event, then this). Its event is
        the newest that device sent without a mission; when none has come yet it is waited for a short while."""
        if not uid or _text(uid) != uid or not me:
            return
        key, got = (me, uid), self._seen.get((me, uid))
        if got and got["t"] > now - SEEN_S and got["cert"] in (None, c.cert):
            try:
                work["sends"].append((got["xml"], sorted(self._live.get(m["id"], set()) - {me})))     # the event itself to the other subscribers, as if it had come for the mission
                self._put_item(work, m, uid, got["xml"], ET.fromstring(got["xml"]), me, now)
                work["after"].append(lambda: self._forget_seen(key))
            except MissionError as e:
                work["sends"].pop()
                if e.status == 507:                       # full is said; an item of another mission is passed over without a word (official)
                    raise
        elif not self._db.execute("SELECT 1 FROM items WHERE mission=? AND uid=?", (m["id"], uid)).fetchone():
            work["after"].append(lambda: self._want(key, m["id"], now, c.cert))

    def _want(self, key, mid, now, cert):
        for old in [k for k, w in self._wanted.items() if w["t"] < now - WANTED_S]:
            del self._wanted[old]
        if key in self._wanted or len(self._wanted) < WANTED_MOST:
            self._wanted[key] = {"mission": mid, "t": now, "cert": cert}

    def _take_out(self, work, c, m):
        """DELETE .../contents?uid= or ?hash=: out of the mission. The file itself stays on the shelf."""
        q, me = c.query, c.uid("creatorUid")
        self._must(m, c, me, WRITE)
        digest, uid = (q.get("hash") or "").lower(), q.get("uid") or ""
        if not digest and not uid:
            raise MissionError("either hash or uid parameter must be specified")
        if digest and uid:
            raise MissionError("both hash and uid specified")
        if digest:
            self._drop_file(work, m, digest, me, self.clock())
        else:
            self._drop_item(work, m, uid, me, self.clock())
        return self._wrap("Mission", [self._json(self._find(m["name"]), details=True)])

    def _keywords(self, work, c, m):
        """PUT .../keywords with a JSON list: the mission's keywords, all of them replaced."""
        me = c.uid("creatorUid")
        self._must(m, c, me, WRITE)
        said = _body_json(c.req)
        if not isinstance(said, list):
            raise MissionError("Keywords come as a JSON list of words.")
        words, now = [w for w in (_text(x, 40).strip() for x in _strings(said, KEYWORDS_MOST)) if w], self.clock()
        self._db.execute("UPDATE missions SET keywords=?, edited=? WHERE id=?", (json.dumps(words), now, m["id"]))
        work["sends"].append((notice("t-x-m-c-k", "CHANGE", m["name"], m["guid"], me, m["tool"], "", now), self.everyone(me)))
        work["told"].append({"what": "edited", "mission": m["name"], "by": me})
        return self._wrap("Mission", [self._json(self._find(m["name"]), details=True)])

    # ---- content: the same for a device at the door, a device on the stream and an operator
    def _told_content(self, work, m, kind, by, now, uid=None, details=None, file=None):
        change = {"type": kind, "t": now, "creator": by, "uid": uid, "details": details, "file": file}
        work["sends"].append((notice_content(m["name"], m["guid"], change, by, m["tool"], now), sorted(self._live.get(m["id"], ()))))
        work["told"].append(dict({"what": "added" if kind == ADD else "removed", "mission": m["name"], "by": by}, **({"file": file["hash"]} if file else {"item": uid})))

    def _put_item(self, work, m, uid, xml, ev, by, now):
        """An item's event into a mission: kept as the newest of its uid, written down as a change, and every live
        subscriber told. Each event counts, an update of a known item too. MissionError when it may not be kept.
        seq: the change that brought its newest event (kept from trimming); added: the change it joined with (its
        place in the mission's lists, which an update does not move)."""
        mid = m["id"]
        old = self._db.execute("SELECT LENGTH(xml) FROM items WHERE mission=? AND uid=?", (mid, uid)).fetchone()
        if old is None:
            if self.strict and self._db.execute("SELECT 1 FROM items WHERE uid=? AND mission != ? LIMIT 1", (uid, mid)).fetchone():
                raise MissionError("That map item belongs to another mission.", 409)
            if self._count("items", mid) >= self.most_items:
                raise MissionError("The mission holds as many map items as this server keeps in one (%d)." % self.most_items, 507)
        if self._bytes + work["bytes"] - (old[0] if old else 0) + len(xml) > self.most_bytes:
            raise MissionError("This server holds as many map items as it keeps.", 507)
        details = details_of(ev)
        seq = self._change(m, ADD, by, now, uid=uid, body={"details": details})
        self._db.execute("INSERT INTO items (mission, uid, t, creator, xml, details, seq, added) VALUES (?,?,?,?,?,?,?,?) ON CONFLICT (mission, uid) DO UPDATE SET"
                         " t=excluded.t, creator=excluded.creator, xml=excluded.xml, details=excluded.details, seq=excluded.seq", (mid, uid, now, by, xml, json.dumps(details), seq, seq))
        work["bytes"] += len(xml) - (old[0] if old else 0)
        self._trim(mid)
        self._told_content(work, m, ADD, by, now, uid=uid, details=details)

    def _drop_item(self, work, m, uid, by, now):
        row = self._db.execute("SELECT LENGTH(xml), details FROM items WHERE mission=? AND uid=?", (m["id"], uid)).fetchone()
        if row is None:
            return False
        details = json.loads(row["details"])
        self._db.execute("DELETE FROM items WHERE mission=? AND uid=?", (m["id"], uid))
        work["bytes"] -= row[0]
        self._change(m, REMOVE, by, now, uid=uid, body={"details": details})
        self._trim(m["id"])
        self._told_content(work, m, REMOVE, by, now, uid=uid, details=details)
        return True

    def _put_file(self, work, m, meta, by, now):
        if self._db.execute("SELECT 1 FROM files WHERE mission=? AND hash=?", (m["id"], meta["hash"])).fetchone():
            return False                                  # there already: not a change
        if self._count("files", m["id"]) >= self.most_files:
            raise MissionError("The mission holds as many files as this server keeps in one (%d)." % self.most_files, 507)
        seq = self._change(m, ADD, by, now, digest=meta["hash"], body={"file": meta})
        self._db.execute("INSERT INTO files (mission, hash, t, creator, meta, seq) VALUES (?,?,?,?,?,?)", (m["id"], meta["hash"], now, by, json.dumps(meta), seq))
        self._trim(m["id"])
        self._told_content(work, m, ADD, by, now, file=meta)
        return True

    def _drop_file(self, work, m, digest, by, now):
        row = self._db.execute("SELECT meta FROM files WHERE mission=? AND hash=?", (m["id"], digest)).fetchone()
        if row is None:
            return False
        meta = json.loads(row["meta"])
        self._db.execute("DELETE FROM files WHERE mission=? AND hash=?", (m["id"], digest))
        self._change(m, REMOVE, by, now, digest=digest, body={"file": meta})
        self._trim(m["id"])
        self._told_content(work, m, REMOVE, by, now, file=meta)
        return True

    # ---- the stream side: plain data in, plain data out; the stream code does the sending
    def from_stream(self, head, xml, device_uid, cert=None):
        """An event from a connected device whose addressee list names a mission (head: what tak_route.read_any gives;
        its "to" holds ("mission", name) or ("mission-guid", guid)). Returns what the stream must then do:
          {"ok": True, "deliver": the event without its addressee list, "to_uids": the other devices with a live
           subscription (never the sender), "notices": [(xml, [uids]), ...] the server's own events about the change
           (to every live subscriber, the sender included), "missions": [names], "reason": ""}
        or a refusal {"ok": False, "reason": words, "deliver": None, "to_uids": [], "notices": [], "missions": []}.
        Either way the event goes to nobody else: an event for a mission is never for everyone.
        The official rules: the sender must hold a stored subscription to the mission, with write (a live one is not
        asked for); the item's uid and this event, its newest, are kept; a change is written down; every live
        subscriber is told. device_uid: the uid the stream has for the connection. cert: the name on the certificate
        that connection showed, when the stream wants the subscription to be one made under the same certificate."""
        result = {"ok": False, "reason": "", "deliver": None, "to_uids": [], "notices": [], "missions": []}
        dests = [(k, v) for k, v in ((head or {}).get("to") or []) if k in ("mission", "mission-guid")][:8]
        if not dests:
            return dict(result, reason="That event names no mission.")
        if not xml or len(xml) > EVENT_MOST:
            return dict(result, reason="That event is larger than this server takes (%d bytes at most)." % EVENT_MOST)
        device_uid = str(device_uid or "")
        try:
            kept, ev = kept_form(xml)
            if ev.get("uid") != head.get("uid") or _text(head["uid"]) != head["uid"]:
                raise MissionError("That event cannot be read.")
            (taken, to, why), work = self._do(self._from_stream, dests, head, kept, ev, device_uid, cert, send=False)
        except MissionError as e:
            return dict(result, reason=str(e))
        except sqlite3.Error:
            return dict(result, reason="This server could not keep that.")
        if not taken:
            return dict(result, reason=why[0] if why else "There is no such mission.")
        return dict(result, ok=True, deliver=kept, to_uids=sorted(to), notices=[(x, u) for x, u in work["sends"] if u], missions=taken)

    def _from_stream(self, work, dests, head, kept, ev, device_uid, cert):
        taken, to, why, now = [], set(), [], self.clock()
        for kind, value in dests:
            try:
                m = self._find(value) if kind == "mission" else self._db.execute("SELECT * FROM missions WHERE guid=?", (str(value).lower(),)).fetchone()
                if m is None:
                    raise MissionError("There is no such mission.")
                rows = self._db.execute("SELECT role FROM subs WHERE mission=? AND uid=?" + ("" if cert is None else " AND username=?"), (m["id"], device_uid) + (() if cert is None else (cert,))).fetchall()
                if not device_uid or not rows:
                    raise MissionError("That device is not subscribed to the mission.")
                if not any(may(r["role"], WRITE) for r in rows):
                    raise MissionError("That device may only read the mission.")
                self._event(work, m, head["type"], head["uid"], head.get("target") or "", kept, ev, device_uid, now)
            except MissionError as e:
                why.append(str(e))
                continue
            taken.append(m["name"])
            to |= self._live.get(m["id"], set()) - {device_uid}
        return taken, to, why

    def _event(self, work, m, kind, uid, target, kept, ev, by, now):
        """One event for a mission from a device that may write to it."""
        if kind.startswith(R.CHAT):
            return                                        # a chat line: said to the subscribers, not kept
        if kind == R.DELETE:                              # "take this off the map": the item it names leaves the mission
            self._drop_item(work, m, target, by, now)
        elif kind.startswith("t-x-"):
            raise MissionError("That is not a map item.")  # about a connection, or passing for one of the server's own notices
        else:
            self._put_item(work, m, uid, kept, ev, by, now)

    def seen(self, head, xml, device_uid, cert=None):
        """Any other event from a connected device that could be a map item: one for everyone, or addressed to the
        sender alone. iTAK adds an item to a mission by sending it like that and then naming its uid at the door (PUT
        .../contents), so the newest of each is remembered for ten minutes, in memory, for that device only.
        Returns None, or, when the device had named the uid before its event got here, what from_stream returns for
        the mission it was meant for."""
        device_uid = str(device_uid or "")
        if not head or not device_uid or not xml or len(xml) > EVENT_MOST or head["type"].startswith(("t-x-", R.CHAT)) or any(d != ("uid", device_uid) for d in head.get("to") or ()):
            return None
        if (head.get("contact") or {}).get("endpoint") is not None:
            return None                                   # a device's own report is not something it draws
        try:
            kept, ev = kept_form(xml)
            if ev.get("uid") != head["uid"] or _text(head["uid"]) != head["uid"]:
                return None
            (m, to), work = self._do(self._seen_one, head["uid"], kept, ev, device_uid, cert, send=False)
        except (MissionError, sqlite3.Error):
            return None
        if m is None:
            return None
        return {"ok": True, "reason": "", "deliver": kept, "to_uids": sorted(to), "notices": [(x, u) for x, u in work["sends"] if u], "missions": [m["name"]]}

    def _seen_one(self, work, uid, kept, ev, device_uid, cert):
        now, key = self.clock(), (device_uid, uid)
        want = self._wanted.pop(key, None)
        if want and want["t"] >= now - WANTED_S and cert in (None, want["cert"]):
            m = self._db.execute("SELECT * FROM missions WHERE id=?", (want["mission"],)).fetchone()
            if m is not None:
                self._put_item(work, m, uid, kept, ev, device_uid, now)
                return m, self._live.get(m["id"], set()) - {device_uid}
        self._forget_seen(key)
        self._seen[key] = {"xml": kept, "t": now, "cert": cert}
        self._seen_bytes += len(kept)
        while self._seen and (len(self._seen) > SEEN_MOST or self._seen_bytes > SEEN_BYTES_MOST or next(iter(self._seen.values()))["t"] < now - SEEN_S):
            self._forget_seen(next(iter(self._seen)))
        return None, ()

    def _forget_seen(self, key):
        row = self._seen.pop(key, None)
        if row:
            self._seen_bytes -= len(row["xml"])

    # ---- the page: what an operator sees and does, with the same rules and notices as when a device does it
    def view(self):
        """Every mission with its counts, sizes, subscribers and last change, for MeshFu's own page."""
        with self._mu:
            out = []
            for m in self._db.execute("SELECT * FROM missions ORDER BY id").fetchall():
                items = self._db.execute("SELECT COUNT(*), COALESCE(SUM(LENGTH(xml)), 0) FROM items WHERE mission=?", (m["id"],)).fetchone()
                files = [json.loads(r[0]) for r in self._db.execute("SELECT meta FROM files WHERE mission=?", (m["id"],))]
                last, live = self._db.execute("SELECT * FROM changes WHERE mission=? ORDER BY id DESC LIMIT 1", (m["id"],)).fetchone(), self._live.get(m["id"], set())
                what = "" if last is None else last["uid"] or (json.loads(last["body"] or "{}").get("file") or {}).get("name") or ""
                out.append({"name": m["name"], "guid": m["guid"], "description": m["description"], "creator": m["creator"], "created": m["created"], "edited": m["edited"], "tool": m["tool"],
                            "keywords": json.loads(m["keywords"]), "protected": bool(m["pw"]), "default_role": m["default_role"] or SUBSCRIBER, "items": items[0], "item_bytes": items[1],
                            "files": len(files), "file_bytes": sum(f["size"] for f in files), "changes": self._count("changes", m["id"]),
                            "last": None if last is None else {"type": last["type"], "t": last["t"], "by": last["creator"], "what": what},
                            "subscribers": [{"uid": s["uid"], "callsign": s["callsign"], "cert": s["username"], "role": s["role"], "since": s["t"], "live": s["uid"] in live, "connected": s["uid"] in self._here}
                                            for s in self._db.execute("SELECT * FROM subs WHERE mission=? ORDER BY t", (m["id"],))]})
            return {"missions": out, "most": {"missions": self.most_missions, "items": self.most_items, "files": self.most_files, "changes": self.most_changes, "event": EVENT_MOST},
                    "item_bytes": self._bytes, "most_item_bytes": self.most_bytes}

    def contents(self, name):
        """What one mission holds, for the page: its map items and its files."""
        with self._mu:
            m = self._mine(name)
            items = [dict(json.loads(r["details"]), uid=r["uid"], t=r["t"], by=r["creator"]) for r in self._db.execute("SELECT uid, t, creator, details FROM items WHERE mission=? ORDER BY added", (m["id"],))]
            files = [dict(json.loads(r["meta"]), added=r["t"], by=r["creator"]) for r in self._db.execute("SELECT t, creator, meta FROM files WHERE mission=? ORDER BY seq", (m["id"],))]
            return {"name": m["name"], "items": items, "files": files}

    def make(self, name, description="", password=None, by="operator"):
        """An operator makes a mission. No subscription is made for the operator: there is no device to tell."""
        def go(work):
            if self._find(name) is not None:
                raise MissionError("There is a mission of that name already.", 409)
            return self._new(work, name, _text(by), {"description": _text(description, TEXT_MOST)}, str(password or "")[:WORD_MOST], None, "public")["name"]
        return self._do(go)[0]

    def remove(self, name, by="operator"):
        self._do(lambda work: self._remove(work, self._mine(name), _text(by)))
        return True

    def add_file(self, name, digest, by="operator"):
        """A file on the shelf into a mission. False when the mission has it already."""
        digest = str(digest or "").lower()
        got = self.files.get(digest) if HASH.match(digest) else None
        if not got:
            raise MissionError("There is no such file here.", 404)
        return self._do(lambda work: self._put_file(work, self._mine(name), file_meta(got[1]), _text(by), self.clock()))[0]

    def drop(self, name, uid_or_hash, by="operator"):
        """A map item (by its uid) or a file (by its hash) out of a mission."""
        def go(work):
            m, what, now = self._mine(name), str(uid_or_hash or ""), self.clock()
            if not (self._drop_file(work, m, what.lower(), _text(by), now) or self._drop_item(work, m, what, _text(by), now)):
                raise MissionError("The mission holds nothing of that name.", 404)
            return True
        return self._do(go)[0]

    def kick(self, name, device_uid, by="operator"):
        """A device's subscription ends, stored and live. The device is told as the official server tells one whose
        subscription was taken away: a role notice (t-x-m-r) that names no role."""
        def go(work):
            m, now = self._mine(name), self.clock()
            n = self._db.execute("DELETE FROM subs WHERE mission=? AND uid=?", (m["id"], str(device_uid))).rowcount
            if not n and str(device_uid) not in self._live.get(m["id"], set()):
                raise MissionError("That device is not subscribed to the mission.", 404)
            work["after"].append(lambda: self._live.get(m["id"], set()).discard(str(device_uid)))
            work["sends"].append((notice("t-x-m-r", "INVITE", m["name"], m["guid"], _text(by), m["tool"], "", now), [str(device_uid)]))
            work["told"].append({"what": "unsubscribed", "mission": m["name"], "device": str(device_uid), "by": _text(by), "kept": False})
            return True
        return self._do(go)[0]
