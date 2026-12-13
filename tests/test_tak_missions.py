"""Missions for TAK devices (services/tak_missions.py): the shared folders of map items and files that TAK apps call
Data Sync. Each call's answer is checked field by field against what the official TAK Server gives (the project's
research notes, research/tak/missions.md), and so are the token and password rules, the roles, the bounds, what the
stream is told to do with an event for a mission, the notices' XML, and that everything but the live subscriptions
survives a restart. The devices here are stand-ins: requests built as services/tak_http.py hands them to a handler,
and events as a TAK app writes them. Nothing here starts MeshFu or opens a connection."""
import base64, hashlib, hmac, json, os, re, threading
import xml.etree.ElementTree as ET
import pytest
from meshfu.services import tak_missions as M
from meshfu.services import tak_route as R
from meshfu.services.tak_files import Files
from meshfu.services.tak_http import Request

ALDER, BIRCH, CEDAR = "ANDROID-a1a1a1a1a1a1a1a1", "ANDROID-b2b2b2b2b2b2b2b2", "ANDROID-c3c3c3c3c3c3c3c3"
T0 = 1_800_000_000                                   # 2027-01-15T08:00:00Z
BASE = "/Marti/api/missions"
TRAIL = BASE + "/Trail%20Check"
UUID = r"[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}"
OWNER_MAY = ["MISSION_MANAGE_FEEDS", "MISSION_SET_PASSWORD", "MISSION_WRITE", "MISSION_MANAGE_LAYERS", "MISSION_UPDATE_GROUPS", "MISSION_READ", "MISSION_DELETE", "MISSION_SET_ROLE"]
SUBSCRIBER = {"type": "MISSION_SUBSCRIBER", "permissions": ["MISSION_READ", "MISSION_WRITE"]}
READONLY = {"type": "MISSION_READONLY_SUBSCRIBER", "permissions": ["MISSION_READ"]}
DETAILS = {"type": "a-u-G", "callsign": "Ford marker", "iconsetPath": "COT_MAPPING_2525B/a-u/a-u-G", "color": "-1", "location": {"lat": 44.5, "lon": -72.5}}


class Clock:
    def __init__(self):
        self.t = T0

    def __call__(self):
        return self.t


class Rig:
    """A store with its shelf, a clock that only moves when told, and what it handed the stream and the listeners."""

    def __init__(self, folder, **more):
        self.folder, self.clock, self.sent, self.told = str(folder), Clock(), [], []
        self.files = Files(os.path.join(self.folder, "files"))
        self.open(**more)

    def open(self, **more):
        self.store = M.Missions(os.path.join(self.folder, "missions"), self.files, clock=self.clock, **more)
        self.store.send = lambda xml, uids: self.sent.append((xml, uids))
        self.store.on_change(self.told.append)
        return self.store

    def ask(self, method, target, body=None, headers=None, device=None, cert="", peer="192.0.2.7:40000"):
        """One request as services/tak_http.py hands it to a handler: the same Request, a small body as bytes."""
        req = Request(method, target, {k.lower(): v for k, v in (headers or {}).items()}, peer, cert)
        if body is not None:
            if not isinstance(body, bytes):
                req.headers.setdefault("content-type", "application/json")
                body = json.dumps(body).encode()
            req.body, req.size = body, len(body)
        return self.store.handle(req, device)

    def data(self, method, target, body=None, status=200, kind="Mission", **more):
        """The data of an answer, after its envelope is checked: {"version": "3", "type", "data", "nodeId"}."""
        r = self.ask(method, target, body, **more)
        assert r.status == status, (r.status, r.body)
        env = json.loads(r.body)
        assert r.kind == "application/json" and set(env) == {"version", "type", "data", "nodeId"} and env["version"] == "3" and env["type"] == kind and env["nodeId"] == "meshfu"
        return env["data"]

    def upload(self, name, data, uid=ALDER, callsign="Alder", t=None):
        path = os.path.join(self.folder, "upload")
        with open(path, "wb") as fh:
            fh.write(data)
        return self.files.take(path, name, creator_uid=uid, creator=callsign, keywords=["missionpackage"], now=t)

    def make(self, name="Trail Check", by=ALDER, query="", **more):
        """A device makes a mission. Returns it as answered: with the owner's token."""
        return self.data("PUT", "%s/%s?creatorUid=%s%s" % (BASE, name.replace(" ", "%20"), by, query), b"", status=201, **more)[0]

    def join(self, uid, name="Trail Check", query="", **more):
        return self.data("PUT", "%s/%s/subscription?uid=%s%s" % (BASE, name.replace(" ", "%20"), uid, query), b"", status=201, kind=M.SUBSCRIPTION_KIND, **more)

    def stream(self, xml, uid, **more):
        return self.store.from_stream(R.read_any(xml), xml, uid, **more)


@pytest.fixture(autouse=True)
def quick_passwords(monkeypatch):
    monkeypatch.setattr(M, "PW_ROUNDS", 1000)       # the real number of rounds takes a tenth of a second for each password


@pytest.fixture
def rig(tmp_path):
    r = Rig(tmp_path)
    yield r
    r.store.close()


def item(uid, name="Ford marker", mission="Trail Check", kind="a-u-G", lat=44.5, lon=-72.5, dest=None, more=""):
    """A marker as a TAK app sends it for a mission: the addressee list names the mission and nothing else."""
    dest = dest if dest is not None else ('<marti><dest mission="%s"/></marti>' % mission if mission else "")
    return ('<event version="2.0" uid="%s" type="%s" how="h-g-i-g-o" time="2027-01-15T08:00:00Z" start="2027-01-15T08:00:00Z" stale="2028-01-15T08:00:00Z"><point lat="%s" lon="%s" hae="210.5" ce="9.5" le="9999999.0"/>'
            '<detail><contact callsign="%s"/><usericon iconsetpath="COT_MAPPING_2525B/a-u/a-u-G"/><color argb="-1"/>%s%s</detail></event>' % (uid, kind, lat, lon, name, more, dest)).encode()


def claims(token):
    return json.loads(base64.urlsafe_b64decode(token.split(".")[1] + "=="))


def bearer(token):
    return {"Authorization": "Bearer " + token}


def slurp(path):
    with open(path, "rb") as fh:
        return fh.read()


def plain(xml):
    """A notice with its own random uid taken out, so that the rest can be compared letter for letter."""
    return re.sub(rb' uid="%s"' % UUID.encode(), b' uid="U"', xml)


def test_times_names_and_the_token_itself(tmp_path):
    # the three ways of writing a time, each where the official server uses it
    assert M.iso3(T0) == "2027-01-15T08:00:00.000Z" and M.iso3(T0 + 0.05) == "2027-01-15T08:00:00.050Z"       # a mission, an item, a change
    assert M.iso1(T0) == "2027-01-15T08:00:00.0Z" and M.iso1(T0 + 0.05) == "2027-01-15T08:00:00.50Z" and M.iso1(T0 + 0.312) == "2027-01-15T08:00:00.312Z"   # a subscription, a file: not padded
    assert M.stamp(T0 + 0.9) == "2027-01-15T08:00:00Z"                                                         # an event on the stream
    # a name: trimmed; bounded; printable; no slash (the door cannot tell it from a path); not a word the official paths use
    assert M.clean_name("  Trail Check ") == "Trail Check" and M.clean_name("x" * 200) == "x" * 200 and M.clean_name("Brücke <7> & \"Furt\"") == "Brücke <7> & \"Furt\""
    for bad in ("", "   ", "x" * 201, "a/b", "a\\b", "two\nlines", "tab\there", "all", "Logs", "invitations", "hierarchy", "GUID", None):
        with pytest.raises(M.MissionError):
            M.clean_name(bad)
    # the token: a JSON Web Token, HS256, that any JWT reader accepts: checked here with nothing of the module
    secret = b"s" * 32
    token = M.sign(secret, {"jti": "id-1", "iat": T0, "sub": "SUBSCRIPTION", "iss": "meshfu", "SUBSCRIPTION": "id-1", "MISSION_NAME": "Trail Check", "MISSION_GUID": "g-1"})
    head, body, sig = token.split(".")
    assert head == "eyJhbGciOiJIUzI1NiJ9" and json.loads(base64.urlsafe_b64decode(head + "=")) == {"alg": "HS256"} and "=" not in token
    assert base64.urlsafe_b64decode(sig + "=") == hmac.new(secret, (head + "." + body).encode(), hashlib.sha256).digest()
    assert M.unsign(secret, token)["MISSION_NAME"] == "Trail Check" and M.sign(secret, M.unsign(secret, token)) == token       # the same claims, the same token
    forged = base64.urlsafe_b64encode(json.dumps(dict(M.unsign(secret, token), sub="ACCESS")).encode()).rstrip(b"=").decode()
    unsigned = base64.urlsafe_b64encode(b'{"alg":"none"}').rstrip(b"=").decode() + "." + body + "."
    for bad in (token[:-2] + "xx", head + "." + forged + "." + sig, unsigned, unsigned + sig, "", "a.b", "a.b.c", "Bearer", None, token + "." + sig, "x" * 5000 + "." + body + "." + sig):
        assert M.unsign(secret, bad) is None, bad
    assert M.unsign(b"t" * 32, token) is None
    # the secret: made once, kept in the store's folder for this user only, the same after a restart
    rig = Rig(tmp_path)
    folder = os.path.join(rig.folder, "missions")
    first = slurp(os.path.join(folder, "secret.key"))
    assert len(first) == 32 and os.stat(os.path.join(folder, "secret.key")).st_mode & 0o777 == 0o600 and os.stat(os.path.join(folder, "missions.db")).st_mode & 0o777 == 0o600
    assert os.stat(folder).st_mode & 0o777 == 0o700
    rig.store.close()
    rig.open()
    assert slurp(os.path.join(folder, "secret.key")) == first and rig.store._secret == first
    rig.store.close()
    other = Rig(tmp_path / "other")
    assert other.store._secret != first                                             # and no two stores share one
    other.store.close()


def test_create(rig):
    """PUT /Marti/api/missions/NAME: 201 and the mission with the owner's token and role (research 2.3)."""
    rig.store.connected(ALDER), rig.store.connected(BIRCH)
    m = rig.data("PUT", TRAIL + "?creatorUid=%s&description=Bridges%%20and%%20fords&tool=public" % ALDER, b"", status=201)[0]       # no token, no body, as MeshFu's own client asks
    assert re.fullmatch(UUID, m["guid"]) and m == {
        "name": "Trail Check", "description": "Bridges and fords", "chatRoom": "", "baseLayer": "", "bbox": "", "path": "", "classification": "", "tool": "public", "keywords": [],
        "creatorUid": ALDER, "createTime": "2027-01-15T08:00:00.000Z", "groups": ["__ANON__"], "externalData": [], "feeds": [], "mapLayers": [],
        "ownerRole": {"type": "MISSION_OWNER", "permissions": OWNER_MAY}, "inviteOnly": False, "expiration": -1, "guid": m["guid"], "uids": [], "contents": [], "token": m["token"],
        "passwordProtected": False}                                               # no defaultRole (none was set), no lastEdited (nothing changed yet)
    sid = claims(m["token"])["jti"]                                                 # the token's claims are the official server's
    assert m["token"].startswith("eyJhbGciOiJIUzI1NiJ9.") and re.fullmatch(UUID, sid)
    assert claims(m["token"]) == {"jti": sid, "iat": T0, "sub": "SUBSCRIPTION", "iss": "meshfu", "SUBSCRIPTION": sid, "MISSION_NAME": "Trail Check", "MISSION_GUID": m["guid"]}
    # everyone connected is told, except the one who made it; the listeners too; and the maker has a live subscription without asking
    assert len(rig.sent) == 1 and rig.sent[0][1] == [BIRCH] and b't-x-m-n' in rig.sent[0][0]
    assert rig.told == [{"what": "made", "mission": "Trail Check", "by": ALDER}] and rig.store.live("Trail Check") == [ALDER]
    # the same name again is an update answered 200 (the official server never answers 409): the values of the request, no new token
    rig.clock.t += 5
    again = rig.data("PUT", TRAIL + "?creatorUid=%s&description=Fords%%20only" % BIRCH, b"")[0]
    assert again["description"] == "Fords only" and again["guid"] == m["guid"] and again["creatorUid"] == ALDER and "token" not in again and "ownerRole" not in again
    assert again["lastEdited"] == "2027-01-15T08:00:05.000Z" and rig.sent[-1][1] == [ALDER] and b't-x-m-c-m' in rig.sent[-1][0] and rig.told[-1] == {"what": "edited", "mission": "Trail Check", "by": BIRCH}
    assert rig.data("POST", BASE + "/trail%20check?creatorUid=" + ALDER, b"")[0]["guid"] == m["guid"]      # POST is the same call; a name differs by more than its case
    assert len(rig.data("GET", BASE)) == 1
    # a JSON body is the mission written out: its values win over the query's
    body = {"description": "From the body", "chatRoom": "room-7", "tool": "public", "defaultRole": {"type": "MISSION_READONLY_SUBSCRIBER", "permissions": ["MISSION_READ"]}, "groups": ["__ANON__"]}
    b = rig.data("PUT", BASE + "/Night%%20Watch?creatorUid=%s&description=from%%20the%%20query" % BIRCH, body, status=201)[0]
    assert b["description"] == "From the body" and b["chatRoom"] == "room-7" and b["defaultRole"] == READONLY and b["creatorUid"] == BIRCH
    # what is refused, each with a status a TAK app reads as "no"
    for bad in ("/all?creatorUid=x", "/guid?creatorUid=x", "/%20?creatorUid=x", "/" + "x" * 201, "/Bad%5Cname", "/Two%0Alines", "/Closed?inviteOnly=true", "/Odd?defaultRole=MISSION_KING"):
        r = rig.ask("PUT", BASE + bad, b"")
        assert r.status in (400, 404) and r.status != 409, (bad, r.status)
    assert rig.ask("PUT", BASE + "/Closed?inviteOnly=true", b"").status == 400 and b"invite" in rig.ask("PUT", BASE + "/Closed?inviteOnly=true", b"").body
    assert rig.ask("PUT", BASE + "/Broken", b"{not json", headers={"Content-Type": "application/json"}).status == 400
    assert sorted(x["name"] for x in rig.data("GET", BASE + "?defaultRole=true")) == ["Night Watch", "Trail Check"]


def test_one_mission_its_changes_and_its_items(rig):
    """GET .../NAME, .../changes and .../cot for a mission with one map item and one file (research 2.2, 2.7, 2.8, 2.12)."""
    guid = rig.make()["guid"]
    rig.clock.t = T0 + 60.12
    xml = item("marker-ford-1")
    assert rig.stream(xml, ALDER)["ok"]
    f = rig.upload("ford.jpg", b"J" * 1500, t=T0 + 90.412)
    rig.clock.t = T0 + 91.05
    rig.data("PUT", TRAIL + "/contents?creatorUid=" + ALDER, {"hashes": [f["hash"]]})
    file = {"filename": "ford.jpg", "keywords": ["missionpackage"], "mimeType": "image/jpeg", "name": "ford.jpg", "submissionTime": "2027-01-15T08:01:30.412Z", "submitter": "Alder", "uid": f["hash"],
            "creatorUid": ALDER, "hash": f["hash"], "size": 1500, "expiration": -1}
    one = rig.data("GET", TRAIL)
    assert isinstance(one, list) and len(one) == 1 and one[0] == {                # a list of one, as the official server answers
        "name": "Trail Check", "description": "", "chatRoom": "", "baseLayer": "", "bbox": "", "path": "", "classification": "", "tool": "public", "keywords": [], "creatorUid": ALDER,
        "createTime": "2027-01-15T08:00:00.000Z", "lastEdited": "2027-01-15T08:01:31.050Z", "groups": ["__ANON__"], "externalData": [], "feeds": [], "mapLayers": [], "inviteOnly": False,
        "expiration": -1, "guid": guid, "passwordProtected": False,
        "uids": [{"data": "marker-ford-1", "timestamp": "2027-01-15T08:01:00.120Z", "creatorUid": ALDER, "details": DETAILS}],
        "contents": [{"data": file, "timestamp": "2027-01-15T08:01:31.050Z", "creatorUid": ALDER}]}
    assert isinstance(one[0]["uids"][0]["details"]["color"], str) and isinstance(one[0]["contents"][0]["data"]["size"], int)      # a color is text, a size a number
    listed = rig.data("GET", BASE)                                                 # the list: the same missions, their items without the summary
    assert len(listed) == 1 and listed[0]["uids"] == [{"data": "marker-ford-1", "timestamp": "2027-01-15T08:01:00.120Z", "creatorUid": ALDER}] and listed[0]["contents"] == one[0]["contents"]
    # the changes: newest first, the file's hash inside contentResource and nowhere else
    head = {"isFederatedChange": False, "missionName": "Trail Check", "missionGuid": guid, "creatorUid": ALDER}
    all_three = [dict(head, type="ADD_CONTENT", timestamp="2027-01-15T08:01:31.050Z", serverTime="2027-01-15T08:01:31.050Z", contentResource=file),
                 dict(head, type="ADD_CONTENT", timestamp="2027-01-15T08:01:00.120Z", serverTime="2027-01-15T08:01:00.120Z", contentUid="marker-ford-1", details=DETAILS),
                 dict(head, type="CREATE_MISSION", timestamp="2027-01-15T08:00:00.000Z", serverTime="2027-01-15T08:00:00.000Z")]
    assert rig.data("GET", TRAIL + "/changes", kind="MissionChange") == all_three
    # the item moves and is then taken out; the file stays
    rig.clock.t = T0 + 120
    assert rig.stream(item("marker-ford-1", lat=44.6), BIRCH)["reason"] == "That device is not subscribed to the mission." and rig.join(BIRCH)
    assert rig.stream(item("marker-ford-1", lat=44.6), BIRCH)["ok"]
    rig.clock.t = T0 + 180
    gone = rig.data("DELETE", TRAIL + "/contents?uid=marker-ford-1&creatorUid=" + BIRCH)[0]
    assert gone["uids"] == [] and len(gone["contents"]) == 1
    moved = dict(DETAILS, location={"lat": 44.6, "lon": -72.5})
    full = rig.data("GET", TRAIL + "/changes?squashed=false", kind="MissionChange")           # everything that happened
    assert [(c["type"], c.get("contentUid"), c["creatorUid"]) for c in full] == [("REMOVE_CONTENT", "marker-ford-1", BIRCH), ("ADD_CONTENT", "marker-ford-1", BIRCH), ("ADD_CONTENT", None, ALDER),
                                                                                  ("ADD_CONTENT", "marker-ford-1", ALDER), ("CREATE_MISSION", None, ALDER)]
    assert full[0]["details"] == moved and full[0]["timestamp"] == "2027-01-15T08:03:00.000Z"       # what was removed is still described
    short = rig.data("GET", TRAIL + "/changes", kind="MissionChange")              # squashed, the default: where things stand
    assert [(c["type"], c.get("contentUid")) for c in short] == [("REMOVE_CONTENT", "marker-ford-1"), ("ADD_CONTENT", None), ("CREATE_MISSION", None)] and short[1]["contentResource"] == file
    # a time span: the last so many seconds, or from start to end
    rig.clock.t = T0 + 200
    assert [c["type"] for c in rig.data("GET", TRAIL + "/changes?secago=30&squashed=false", kind="MissionChange")] == ["REMOVE_CONTENT"]
    assert [c["timestamp"] for c in rig.data("GET", TRAIL + "/changes?squashed=false&start=2027-01-15T08:01:00.000Z&end=2027-01-15T08:01:40.000Z", kind="MissionChange")] == [
        "2027-01-15T08:01:31.050Z", "2027-01-15T08:01:00.120Z"]
    assert len(rig.data("GET", TRAIL + "/changes?secago=30&start=2027-01-15T08:00:00.000Z&squashed=false", kind="MissionChange")) == 1      # secago wins over start
    for bad in ("?secago=soon", "?start=yesterday", "?start=2027-01-15T09:00:00Z&end=2027-01-15T08:00:00Z"):
        assert rig.ask("GET", TRAIL + "/changes" + bad).status == 400
    # one mission with its changes and logs, when asked for: the whole history in the span
    with_changes = rig.data("GET", TRAIL + "?changes=true&logs=true&secago=30")[0]
    assert [c["type"] for c in with_changes["missionChanges"]] == ["REMOVE_CONTENT"] and with_changes["logs"] == []
    assert "missionChanges" not in rig.data("GET", TRAIL)[0] and "logs" not in rig.data("GET", TRAIL)[0]
    # unknown: 404 with no body, for the mission and for anything under it
    for path in ("/Nowhere", "/Nowhere/changes", "/Nowhere/cot", "/Nowhere/subscription?uid=x"):
        r = rig.ask("GET", BASE + path)
        assert (r.status, r.body) == (404, b""), path
    assert rig.ask("PUT", BASE + "/Nowhere/contents", {"hashes": [f["hash"]]}).status == 404 and rig.ask("DELETE", BASE + "/Nowhere").status == 404


def test_items_as_events(rig):
    """GET .../cot: the newest event of every item between <events>; GET /Marti/api/cot/xml/UID: one of them (research 2.8)."""
    rig.make()
    head = b"<?xml version='1.0' encoding='UTF-8' standalone='yes'?>"
    r = rig.ask("GET", TRAIL + "/cot")
    assert (r.status, r.kind, r.body) == (200, "application/xml", head + b"<events></events>")
    first, second = item("marker-ford-1"), item("marker-bridge-2", "Foot bridge", lat=44.51, more="<remarks>planks loose &amp; wet</remarks>")
    assert rig.stream(first, ALDER)["ok"] and rig.stream(second, ALDER)["ok"] and rig.stream(item("marker-ford-1", "Ford marker", lat=44.7), ALDER)["ok"]
    kept_first, kept_second = item("marker-ford-1", lat=44.7, dest=""), item("marker-bridge-2", "Foot bridge", lat=44.51, more="<remarks>planks loose &amp; wet</remarks>", dest="")
    body = rig.ask("GET", TRAIL + "/cot").body
    assert body == head + b"<events>" + kept_first + b"\n" + kept_second + b"\n</events>" and b"<marti" not in body      # as the device wrote them, the addressees taken out, the newest of each
    events = ET.fromstring(body)
    assert events.tag == "events" and [e.get("uid") for e in events] == ["marker-ford-1", "marker-bridge-2"] and events[1].find("detail/remarks").text == "planks loose & wet"
    one = rig.ask("GET", "/Marti/api/cot/xml/marker-bridge-2")
    assert (one.status, one.kind, one.body) == (200, "application/xml", head + kept_second)
    gone = rig.ask("GET", "/Marti/api/cot/xml/marker-nowhere")
    assert (gone.status, gone.body) == (404, b"")
    assert rig.ask("HEAD", TRAIL + "/cot").status == 200 and rig.ask("POST", "/Marti/api/cot/xml/marker-bridge-2", b"") is None      # only the reading of it is a mission's call
    # an event that came with something before it is kept as the event alone, so that the list stays one well-formed document
    odd = b'<?xml version="1.0" encoding="UTF-8"?>\n<!-- from a tablet -->' + item("marker-odd-3", "Odd one")
    assert rig.store.from_stream(R.read_any(odd[odd.index(b"<event"):]), odd, ALDER)["ok"]
    assert [e.get("uid") for e in ET.fromstring(rig.ask("GET", TRAIL + "/cot").body)] == ["marker-ford-1", "marker-bridge-2", "marker-odd-3"]      # in the order they joined: an update moves none
    assert [u["data"] for u in rig.data("GET", TRAIL)[0]["uids"]] == ["marker-ford-1", "marker-bridge-2", "marker-odd-3"]
    assert rig.ask("DELETE", TRAIL + "/contents?uid=marker-ford-1").status == 200 and rig.stream(item("marker-ford-1"), ALDER)["ok"]      # out and in again: last
    assert [u["data"] for u in rig.data("GET", TRAIL)[0]["uids"]] == ["marker-bridge-2", "marker-odd-3", "marker-ford-1"]
    assert rig.ask("GET", "/Marti/api/cot/xml/marker-odd-3").body.startswith(head + b"<event ")


def test_subscribe_and_unsubscribe(rig):
    """PUT, GET and DELETE .../subscription, and the lists (research 2.5)."""
    m = rig.make()
    rig.clock.t = T0 + 67.312
    r = rig.ask("PUT", TRAIL + "/subscription?uid=" + BIRCH, b"", device={"uid": "", "callsign": "Birch"})
    env = json.loads(r.body)
    assert r.status == 201 and env["version"] == "3" and env["type"] == "com.bbn.marti.sync.model.MissionSubscription" and env["nodeId"] == "meshfu"
    sub = env["data"]
    assert sub == {"token": sub["token"], "clientUid": BIRCH, "username": "Birch", "createTime": "2027-01-15T08:01:07.312Z", "role": SUBSCRIBER}      # no mission inside: the request named no API version
    sid = claims(sub["token"])["jti"]
    assert claims(sub["token"]) == {"jti": sid, "iat": T0 + 67, "sub": "SUBSCRIPTION", "iss": "meshfu", "SUBSCRIPTION": sid, "MISSION_NAME": "Trail Check", "MISSION_GUID": m["guid"]}
    assert sub["token"] != m["token"] and rig.told[-1] == {"what": "subscribed", "mission": "Trail Check", "device": BIRCH, "by": BIRCH}
    rig.clock.t = T0 + 500
    again = rig.join(BIRCH)                                                         # 201 again, and the stored subscription with the same token
    assert again["token"] == sub["token"] and again["createTime"] == "2027-01-15T08:01:07.312Z" and again["username"] == "Birch"
    assert rig.ask("PUT", TRAIL + "/subscription", b"").status == 400 and rig.ask("PUT", TRAIL + "/subscription?topic=news", b"").status == 400      # neither uid nor a topic this server has
    assert rig.ask("PUT", TRAIL + "/subscription?uid=%s&password=guess" % CEDAR, b"").status == 403         # a password for a mission that has none (official)
    # a device that says it reads the newer answer is given the mission too, with all its changes and its logs
    newer = rig.join(CEDAR, headers={"API_VERSION": "3"})
    assert set(newer) == {"token", "clientUid", "username", "createTime", "role", "mission"} and newer["username"] == "anonymous" and newer["createTime"] == "2027-01-15T08:08:20.0Z"
    assert newer["mission"]["name"] == "Trail Check" and [c["type"] for c in newer["mission"]["missionChanges"]] == ["CREATE_MISSION"] and newer["mission"]["logs"] == []
    assert "mission" not in rig.join(CEDAR, headers={"API_VERSION": "2"}) and "mission" not in rig.join(CEDAR, headers={"API_VERSION": "new"})
    # its own subscription, read back
    assert rig.data("GET", TRAIL + "/subscription?uid=" + BIRCH, kind=M.SUBSCRIPTION_KIND) == sub
    missing = rig.ask("GET", TRAIL + "/subscription?uid=ANDROID-nobody")
    assert missing.status == 404 and missing.body == b"Mission subscription not found"
    # the lists: uids; subscriptions without their tokens; the role of whoever asks
    assert rig.data("GET", TRAIL + "/subscriptions", kind="MissionSubscription") == [ALDER, BIRCH, CEDAR]
    roles = rig.data("GET", TRAIL + "/subscriptions/roles", kind="MissionSubscription")
    assert roles == [{"clientUid": ALDER, "username": "anonymous", "createTime": "2027-01-15T08:00:00.0Z", "role": {"type": "MISSION_OWNER", "permissions": OWNER_MAY}},
                     {"clientUid": BIRCH, "username": "Birch", "createTime": "2027-01-15T08:01:07.312Z", "role": SUBSCRIBER},
                     {"clientUid": CEDAR, "username": "anonymous", "createTime": "2027-01-15T08:08:20.0Z", "role": SUBSCRIBER}]
    assert rig.data("GET", TRAIL + "/role", kind="com.bbn.marti.sync.model.MissionRole") == SUBSCRIBER
    assert rig.data("GET", TRAIL + "/role", kind="com.bbn.marti.sync.model.MissionRole", headers=bearer(m["token"])) == {"type": "MISSION_OWNER", "permissions": OWNER_MAY}
    # unsubscribe: 200 with nothing in it. By default only the live link ends (the stored subscription, its role and token stay)
    assert rig.store.live("Trail Check") == [ALDER, BIRCH, CEDAR]
    r = rig.ask("DELETE", TRAIL + "/subscription?uid=" + BIRCH)
    assert (r.status, r.body) == (200, b"") and rig.store.live("Trail Check") == [ALDER, CEDAR] and rig.told[-1]["what"] == "unsubscribed" and rig.told[-1]["kept"] is True
    assert rig.data("GET", TRAIL + "/subscriptions", kind="MissionSubscription") == [ALDER, BIRCH, CEDAR] and rig.join(BIRCH)["token"] == sub["token"]
    r = rig.ask("DELETE", TRAIL + "/subscription?uid=%s&disconnectOnly=false" % BIRCH)       # and all of it only when asked so
    assert (r.status, r.body) == (200, b"") and rig.data("GET", TRAIL + "/subscriptions", kind="MissionSubscription") == [ALDER, CEDAR] and rig.told[-1]["kept"] is False
    assert rig.ask("DELETE", TRAIL + "/subscription").status == 400
    fresh = rig.join(BIRCH)                                                         # a new subscription then, with a token of its own; the old one is worth nothing more
    assert fresh["token"] != sub["token"] and rig.data("GET", TRAIL + "/role", kind=M.ROLE_KIND, headers=bearer(sub["token"])) == SUBSCRIBER


def test_the_token_is_taken_and_never_asked_for_in_an_open_mission(rig):
    """What a device that sends no token at all must be able to do (MeshFu's own client, and one TAK app): everything."""
    f = rig.upload("ford.jpg", b"J" * 900)
    assert rig.ask("PUT", TRAIL + "?creatorUid=%s&description=No%%20token" % ALDER, b"").status == 201      # the calls of services/takserver.py, in its order
    assert rig.ask("PUT", TRAIL + "/subscription?uid=" + ALDER, b"").status == 201
    assert rig.ask("PUT", TRAIL + "/contents?creatorUid=" + ALDER, {"hashes": [f["hash"]]}).status == 200
    got = rig.data("GET", TRAIL)[0]
    assert (got["name"], got["description"], got["creatorUid"], got["groups"], got["passwordProtected"]) == ("Trail Check", "No token", ALDER, ["__ANON__"], False)
    assert [(c["data"]["hash"], c["data"]["name"], c["data"]["size"], c["creatorUid"]) for c in got["contents"]] == [(f["hash"], "ford.jpg", 900, ALDER)] and got["uids"] == []
    changes = rig.data("GET", TRAIL + "/changes", kind="MissionChange")
    assert [(c["type"], (c.get("contentResource") or {}).get("name")) for c in changes] == [("ADD_CONTENT", "ford.jpg"), ("CREATE_MISSION", None)]
    assert rig.ask("DELETE", TRAIL + "/subscription?uid=" + ALDER, b"").status == 200 and isinstance(rig.data("GET", BASE), list)
    # a stranger without a token acts with the mission's default role: it reads, writes, and may even delete (the official rule)
    assert rig.data("GET", TRAIL + "/role", kind=M.ROLE_KIND) == SUBSCRIBER and rig.ask("GET", TRAIL + "/cot").status == 200
    # the token is taken in either header; one that cannot be checked, or is for another mission, counts as none and is no error
    m2 = rig.make("Night Watch", by=BIRCH)
    owner = {"type": "MISSION_OWNER", "permissions": OWNER_MAY}
    night = BASE + "/Night%20Watch/role"
    assert rig.data("GET", night, kind=M.ROLE_KIND, headers={"Authorization": "Bearer " + m2["token"]}) == owner
    assert rig.data("GET", night, kind=M.ROLE_KIND, headers={"MissionAuthorization": "Bearer " + m2["token"]}) == owner
    assert rig.data("GET", night, kind=M.ROLE_KIND, headers={"MissionAuthorization": "Bearer " + m2["token"], "Authorization": "Basic dXNlcjpwYXNz"}) == owner
    for dud in ("Bearer " + m2["token"][:-3] + "abc", "Bearer nonsense", "Basic dXNlcjpwYXNz", m2["token"], "Bearer"):
        assert rig.data("GET", night, kind=M.ROLE_KIND, headers={"Authorization": dud}) == SUBSCRIBER, dud
    assert rig.data("GET", TRAIL + "/role", kind=M.ROLE_KIND, headers=bearer(m2["token"])) == SUBSCRIBER      # the owner of one mission is nobody special in another
    # a token of a mission that is gone gives nothing in a later one of the same name
    assert rig.ask("DELETE", BASE + "/Night%20Watch?creatorUid=" + BIRCH).status == 200
    rig.make("Night Watch", by=CEDAR)
    assert rig.data("GET", night, kind=M.ROLE_KIND, headers=bearer(m2["token"])) == SUBSCRIBER


def test_a_mission_with_a_password(rig):
    """The password guards joining; after that the token is what counts (research 3.2, 3.3)."""
    m = rig.make("Night Watch", query="&password=river-otter-7")
    night = BASE + "/Night%20Watch"
    assert m["passwordProtected"] is True and "river-otter-7" not in json.dumps(m) and [k for k in m if "password" in k.lower()] == ["passwordProtected"]
    kept = b"".join(slurp(os.path.join(rig.folder, "missions", f)) for f in os.listdir(os.path.join(rig.folder, "missions")))
    assert b"river-otter-7" not in kept and b"pbkdf2-sha256$" in kept                # kept only as a hash
    rig.make("Trail Check")
    # the list leaves it out unless asked, and then gives it without its content
    assert rig.stream(item("marker-night-1", mission="Night Watch"), ALDER)["ok"]
    assert [x["name"] for x in rig.data("GET", BASE)] == ["Trail Check"]
    listed = {x["name"]: x for x in rig.data("GET", BASE + "?passwordProtected=true")}
    assert set(listed) == {"Night Watch", "Trail Check"} and listed["Night Watch"]["uids"] == [] and listed["Night Watch"]["passwordProtected"] is True
    # joining: the password, or nothing doing
    assert rig.ask("PUT", night + "/subscription?uid=" + BIRCH, b"").status == 403
    assert rig.ask("PUT", night + "/subscription?uid=%s&password=river-otter-8" % BIRCH, b"").status == 403
    assert rig.ask("PUT", night + "/subscription?uid=%s&password=" % BIRCH, b"").status == 403
    assert rig.store.live("Night Watch") == [ALDER] and rig.data("GET", night + "/subscriptions", kind="MissionSubscription", headers=bearer(m["token"])) == [ALDER]
    sub = rig.join(BIRCH, "Night Watch", "&password=river-otter-7")
    assert sub["role"] == SUBSCRIBER and rig.store.live("Night Watch") == [ALDER, BIRCH]
    # afterwards every call needs the token: a name in the query proves nothing, not even the owner's
    for method, path in (("GET", ""), ("GET", "/cot"), ("GET", "/changes"), ("GET", "/role"), ("GET", "/subscriptions"), ("GET", "/subscription?uid=" + ALDER), ("DELETE", "/subscription?uid=" + BIRCH),
                         ("DELETE", "/contents?uid=marker-night-1&creatorUid=" + ALDER), ("DELETE", "?creatorUid=" + ALDER), ("PUT", "?creatorUid=%s&description=mine%%20now" % ALDER)):
        assert rig.ask(method, night + path, b"" if method == "PUT" else None).status == 403, (method, path)
        assert rig.ask(method, night + path, b"" if method == "PUT" else None, headers={"Authorization": "Bearer " + rig.make.__name__}).status == 403
    assert rig.ask("PUT", night + "/contents?creatorUid=" + ALDER, {"uids": ["marker-night-1"]}).status == 403
    assert rig.ask("GET", "/Marti/api/cot/xml/marker-night-1").status == 404         # nor is its item given to one who may not read it
    with_token = bearer(sub["token"])
    assert rig.data("GET", night, headers=with_token)[0]["uids"][0]["data"] == "marker-night-1" and rig.ask("GET", night + "/cot", headers=with_token).body.count(b"<event ") == 1
    assert rig.ask("GET", "/Marti/api/cot/xml/marker-night-1", headers=with_token).status == 200
    assert rig.data("GET", night + "/role", kind=M.ROLE_KIND, headers=with_token) == SUBSCRIBER
    assert rig.join(BIRCH, "Night Watch", headers=with_token)["token"] == sub["token"]      # subscribing again after a reconnect: the token is enough
    # a device that reads the newer answer is given the mission emptied instead of a 403
    emptied = rig.data("GET", night, headers={"API_VERSION": "3"})[0]
    assert emptied["name"] == "Night Watch" and emptied["uids"] == [] and emptied["contents"] == [] and "token" not in emptied
    # the password in a GET gives the mission and a token for it, which stands for the default role
    opened = rig.data("GET", night + "?password=river-otter-7")[0]
    assert opened["uids"][0]["data"] == "marker-night-1" and claims(opened["token"])["sub"] == "ACCESS" and claims(opened["token"])["MISSION_NAME"] == "Night Watch"
    assert rig.data("GET", night + "/role", kind=M.ROLE_KIND, headers=bearer(opened["token"])) == SUBSCRIBER
    assert rig.ask("GET", night + "?password=wrong").status == 403 and rig.data("GET", night + "?password=wrong", headers={"API_VERSION": "3"})[0]["uids"] == []
    token = rig.data("GET", night + "/token?password=river-otter-7", status=201, kind="java.lang.String")
    assert claims(token)["sub"] == "ACCESS" and claims(token)["ACCESS"] == claims(token)["jti"] and rig.ask("GET", night + "/token?password=nope").status == 403 and rig.ask("GET", night + "/token").status == 403
    assert rig.join(CEDAR, "Night Watch", headers=bearer(token))["role"] == SUBSCRIBER   # and is enough to join
    # only the owner changes the password; then the old one is worth nothing
    assert rig.ask("PUT", night + "?creatorUid=%s&password=taken-over" % BIRCH, b"", headers=with_token).status == 403
    assert rig.ask("PUT", night + "?creatorUid=%s&password=heron-pond-3" % ALDER, b"", headers=bearer(m["token"])).status == 200
    assert rig.ask("PUT", night + "/subscription?uid=ANDROID-d4&password=river-otter-7", b"").status == 403 and rig.join("ANDROID-d4", "Night Watch", "&password=heron-pond-3")
    # an operator's mission with a password, and a device that is known by its certificate instead of a token
    rig.store.make("Depot", "Stores", password="salt-lick-9")
    depot = BASE + "/Depot"
    assert rig.ask("PUT", depot + "/subscription?uid=" + BIRCH, b"", cert="birch-tablet").status == 403
    rig.join(BIRCH, "Depot", "&password=salt-lick-9", cert="birch-tablet")
    assert rig.ask("GET", depot + "/cot", cert="birch-tablet").status == 200 and rig.ask("GET", depot + "/cot?uid=" + BIRCH, cert="birch-tablet").status == 200      # the certificate it subscribed under
    assert rig.ask("GET", depot + "/cot", cert="cedar-phone").status == 403 and rig.ask("GET", depot + "/cot?uid=" + BIRCH, cert="cedar-phone").status == 403        # not another one, whatever it says
    assert rig.join(BIRCH, "Depot", cert="birch-tablet")["username"] == "birch-tablet"                   # back after a reconnect, no password, no token
    assert rig.ask("PUT", depot + "/subscription?uid=" + BIRCH, b"", cert="cedar-phone").status == 403


def test_wrong_passwords_are_counted_for_each_device(rig):
    rig.make("Night Watch", query="&password=river-otter-7")
    night = BASE + "/Night%20Watch"
    for i in range(8):                                                              # a new name each time does not start the count again: it is the device at the door that is counted
        assert rig.ask("PUT", night + "/subscription?uid=ANDROID-guess-%d&password=guess-%d" % (i, i), b"").status == 403
        rig.clock.t += 10
    r = rig.ask("PUT", night + "/subscription?uid=%s&password=river-otter-7" % BIRCH, b"")       # the right one now comes too late
    assert r.status == 403 and b"Too many wrong passwords" in r.body and rig.store.live("Night Watch") == [ALDER]
    assert rig.ask("GET", night + "?password=river-otter-7").status == 403 and rig.ask("GET", night + "/token?password=river-otter-7").status == 403
    assert rig.ask("PUT", night + "/subscription?uid=%s&password=river-otter-7" % BIRCH, b"", peer="192.0.2.7:51234").status == 403      # the same address, another connection
    assert rig.join(CEDAR, "Night Watch", "&password=river-otter-7", peer="192.0.2.8:40000")["clientUid"] == CEDAR                        # another device is not held up
    assert rig.join("ANDROID-e5", "Night Watch", "&password=river-otter-7", cert="elm-phone")["clientUid"] == "ANDROID-e5"                # nor one known by its certificate
    for i in range(8):
        assert rig.ask("GET", night + "/token?password=no-%d" % i, device={"uid": "ANDROID-f6", "callsign": "Fir"}, peer="192.0.2.9:40000").status == 403
    assert rig.ask("GET", night + "/token?password=river-otter-7", device={"uid": "ANDROID-f6", "callsign": "Fir"}, peer="192.0.2.10:40000").status == 403     # counted for the device, wherever it asks from
    assert rig.ask("GET", night + "/token?password=river-otter-7", peer="192.0.2.9:40000").status == 201
    rig.clock.t += 600 - 80 + 1                                                     # ten minutes after the first of the eight: one more try is open
    assert rig.join(BIRCH, "Night Watch", "&password=river-otter-7")["clientUid"] == BIRCH
    rig.clock.t += 700
    for i in range(7):                                                              # seven wrong and then the right one is fine
        assert rig.ask("PUT", night + "/subscription?uid=%s&password=almost-%d" % (BIRCH, i), b"").status == 403
    assert rig.join(BIRCH, "Night Watch", "&password=river-otter-7")["clientUid"] == BIRCH
    # the table of who is counted is itself bounded: when it is full of fresh entries nobody new may guess
    rig.store._tries = {"door-%d" % i: [rig.clock.t] for i in range(M.TRIERS_MOST)}
    assert b"Too many" in rig.ask("PUT", night + "/subscription?uid=x&password=guess", b"", peer="192.0.2.99:1").body
    rig.clock.t += 601
    assert b"not this mission's password" in rig.ask("PUT", night + "/subscription?uid=x&password=guess", b"", peer="192.0.2.99:1").body and len(rig.store._tries) == 1


def test_a_name_alone_gets_nobody_elses_token(rig):
    """Without certificates every device's user name is empty, so a uid in the query is all that names a subscription.
    It must not hand over, or take away, a subscription stronger than the asker's own role (the owner's, say)."""
    m = rig.make()
    birch = rig.join(BIRCH)
    owner = {"type": "MISSION_OWNER", "permissions": OWNER_MAY}
    # a stranger that names the owner: the subscription is answered, its token is not; nothing is changed
    seen = rig.data("GET", TRAIL + "/subscription?uid=" + ALDER, kind=M.SUBSCRIPTION_KIND)
    assert "token" not in seen and seen["clientUid"] == ALDER and seen["role"] == owner
    again = rig.join(ALDER)
    assert "token" not in again and again["role"] == owner and rig.data("GET", TRAIL + "/role", kind=M.ROLE_KIND, headers=bearer(m["token"])) == owner
    # the owner itself: by its token, or known to the caller of handle(); and a subscriber's token is no secret from another subscriber
    assert rig.data("GET", TRAIL + "/subscription?uid=" + ALDER, kind=M.SUBSCRIPTION_KIND, headers=bearer(m["token"]))["token"] == m["token"]
    assert rig.join(ALDER, headers=bearer(m["token"]))["token"] == m["token"] and rig.join(ALDER, device={"uid": ALDER, "callsign": "Alder"})["token"] == m["token"]
    assert rig.data("GET", TRAIL + "/subscription?uid=" + BIRCH, kind=M.SUBSCRIPTION_KIND)["token"] == birch["token"]
    # a stranger that asks for the owner's subscription to be deleted ends only its live link; the owner's token still stands
    assert rig.store.live("Trail Check") == [ALDER, BIRCH]
    r = rig.ask("DELETE", TRAIL + "/subscription?uid=%s&disconnectOnly=false" % ALDER)
    assert (r.status, r.body) == (200, b"") and rig.told[-1]["kept"] is True and rig.store.live("Trail Check") == [BIRCH]
    assert rig.data("GET", TRAIL + "/subscriptions", kind="MissionSubscription") == [ALDER, BIRCH] and rig.data("GET", TRAIL + "/role", kind=M.ROLE_KIND, headers=bearer(m["token"])) == owner
    assert rig.ask("DELETE", TRAIL + "/subscription?uid=%s&disconnectOnly=false" % ALDER, headers=bearer(m["token"])).status == 200 and rig.told[-1]["kept"] is False
    assert rig.data("GET", TRAIL + "/subscriptions", kind="MissionSubscription") == [BIRCH] and rig.data("GET", TRAIL + "/role", kind=M.ROLE_KIND, headers=bearer(m["token"])) == SUBSCRIBER
    # with certificates a subscription is found under the asker's own certificate only: another one's is not touched at all
    rig.make("Night Watch", by=CEDAR, cert="cedar-phone")
    night = BASE + "/Night%20Watch"
    n = len(rig.told)
    assert rig.ask("DELETE", night + "/subscription?uid=%s&disconnectOnly=false" % CEDAR, cert="birch-tablet").status == 200 and len(rig.told) == n
    assert rig.store.live("Night Watch") == [CEDAR] and rig.ask("GET", night + "/subscription?uid=" + CEDAR, cert="birch-tablet").status == 404
    assert "token" in rig.data("GET", night + "/subscription?uid=" + CEDAR, kind=M.SUBSCRIPTION_KIND, cert="cedar-phone")


def test_roles(tmp_path):
    """Owner, subscriber, read-only subscriber: who may read, write and delete (research 3.1, 3.2)."""
    rig = Rig(tmp_path)
    m = rig.make(query="&defaultRole=MISSION_READONLY_SUBSCRIBER", cert="alder-tablet")
    owner = bearer(m["token"])
    assert m["defaultRole"] == READONLY and m["ownerRole"]["type"] == "MISSION_OWNER"
    assert rig.data("GET", BASE) == [] and [x["name"] for x in rig.data("GET", BASE + "?defaultRole=true")] == ["Trail Check"]      # kept from apps that know only the plain subscriber
    sub = rig.join(BIRCH)
    assert sub["role"] == READONLY and rig.data("GET", TRAIL + "/role", kind=M.ROLE_KIND) == READONLY
    f = rig.upload("ford.jpg", b"J" * 700)
    # a read-only subscriber reads, and may leave; it changes nothing
    reader = bearer(sub["token"])
    assert rig.data("GET", TRAIL, headers=reader)[0]["name"] == "Trail Check" and rig.ask("GET", TRAIL + "/cot", headers=reader).status == 200 and rig.ask("GET", TRAIL + "/changes", headers=reader).status == 200
    for method, path, body in (("PUT", "/contents?creatorUid=" + BIRCH, {"hashes": [f["hash"]]}), ("PUT", "/contents?creatorUid=" + BIRCH, {"uids": ["marker-ford-1"]}),
                               ("DELETE", "/contents?hash=%s&creatorUid=%s" % (f["hash"], BIRCH), None), ("PUT", "/keywords", ["river"]), ("PUT", "/contents/missionpackage?creatorUid=" + BIRCH, b"PK"),
                               ("PUT", "?creatorUid=%s&description=Mine" % BIRCH, b""), ("DELETE", "?creatorUid=" + BIRCH, None)):
        assert rig.ask(method, TRAIL + path, body, headers=reader).status == 403, (method, path)
        assert rig.ask(method, TRAIL + path, body).status == 403, (method, path)                 # nor a stranger: the default role is all it has
    assert rig.ask("DELETE", TRAIL + "/subscription?uid=" + BIRCH, headers=reader).status == 200
    # the owner is the owner by its token, or by the certificate it made the mission under; its name alone makes it nobody
    assert rig.ask("PUT", TRAIL + "/contents?creatorUid=" + ALDER, {"hashes": [f["hash"]]}).status == 403
    assert rig.ask("PUT", TRAIL + "/contents?creatorUid=" + ALDER, {"hashes": [f["hash"]]}, cert="cedar-phone").status == 403
    assert rig.ask("PUT", TRAIL + "/contents?creatorUid=" + ALDER, {"hashes": [f["hash"]]}, headers=owner).status == 200
    assert rig.data("GET", TRAIL + "/role", kind=M.ROLE_KIND, cert="alder-tablet")["type"] == "MISSION_OWNER"
    assert rig.ask("DELETE", TRAIL + "/contents?hash=%s&creatorUid=%s" % (f["hash"], ALDER), cert="alder-tablet").status == 200
    assert rig.ask("PUT", TRAIL + "/keywords", ["river", "river", "", "ford", 7], cert="alder-tablet").status == 200 and rig.data("GET", TRAIL + "?x=1", cert="alder-tablet")[0]["keywords"] == ["river", "ford"]
    # or when the caller of handle() says who it is (it knows the device from its stream connection)
    assert rig.data("GET", TRAIL + "/role", kind=M.ROLE_KIND, device={"uid": ALDER, "callsign": "Alder"}, cert="alder-tablet")["type"] == "MISSION_OWNER"
    assert rig.data("GET", TRAIL + "/role?uid=" + ALDER, kind=M.ROLE_KIND, device={"uid": BIRCH, "callsign": "Birch"}) == READONLY       # and then the name in the query is not looked at
    # the same uid under another certificate is another subscription, with the default role and a token of its own (official: client uid and user name)
    other = rig.join(ALDER, cert="cedar-phone")
    assert other["role"] == READONLY and other["token"] != m["token"] and other["username"] == "cedar-phone" and rig.join(ALDER, cert="alder-tablet")["token"] == m["token"]
    # a later subscribe raises a role and never lowers it; the default role is the owner's to change
    assert rig.ask("PUT", TRAIL + "?creatorUid=%s&defaultRole=MISSION_SUBSCRIBER" % BIRCH, b"", headers=reader).status == 403
    assert rig.data("PUT", TRAIL + "?creatorUid=%s&defaultRole=MISSION_SUBSCRIBER" % ALDER, b"", headers=owner)[0]["defaultRole"] == SUBSCRIBER
    assert rig.join(BIRCH)["role"] == SUBSCRIBER and rig.join(BIRCH)["token"] == sub["token"] and rig.join(ALDER, cert="alder-tablet")["role"]["type"] == "MISSION_OWNER"
    # deleting a mission needs write and no more, as officially; a deep delete is the owner's
    assert rig.ask("DELETE", TRAIL + "?creatorUid=%s&deepDelete=true" % BIRCH, headers=reader).status == 403
    assert rig.ask("DELETE", TRAIL + "?creatorUid=" + BIRCH, headers=reader).status == 200
    rig.store.close()
    # the official server's switch for "only the owner deletes"
    careful = Rig(tmp_path / "careful", delete_needs_owner=True)
    m = careful.make()
    assert careful.ask("DELETE", TRAIL + "?creatorUid=" + BIRCH).status == 403 and careful.ask("DELETE", TRAIL + "?creatorUid=" + ALDER).status == 403
    assert careful.ask("DELETE", TRAIL + "?creatorUid=%s&deepDelete=true" % ALDER, headers=bearer(m["token"])).status == 200
    careful.store.close()


def test_files_in_a_mission(rig):
    """PUT and DELETE .../contents by hash, and the notice each change sends (research 2.6, 4.2)."""
    m = rig.make()
    rig.join(BIRCH)
    f = rig.upload("ford.jpg", b"J" * 48213, t=T0 + 30.412)
    rig.clock.t = T0 + 31.05
    del rig.sent[:], rig.told[:]
    got = rig.data("PUT", TRAIL + "/contents?creatorUid=" + ALDER, {"hashes": [f["hash"].upper(), "0" * 64, "not a hash", 7]})[0]       # what the shelf does not have is passed over without a word
    assert [c["data"]["hash"] for c in got["contents"]] == [f["hash"]] and got["contents"][0]["timestamp"] == "2027-01-15T08:00:31.050Z" and got["lastEdited"] == "2027-01-15T08:00:31.050Z"
    resource = ("<contentResource><creatorUid>%s</creatorUid><expiration>-1</expiration><groupVector>000</groupVector><hash>%s</hash><mimeType>image/jpeg</mimeType><name>ford.jpg</name><size>48213</size>"
                "<submissionTime>2027-01-15T08:00:30.412Z</submissionTime><submitter>Alder</submitter><uid>%s</uid></contentResource>" % (ALDER, f["hash"], f["hash"]))
    added = ('<event how="h-g-i-g-o" type="t-x-m-c" version="2.0" uid="U" start="2027-01-15T08:00:31Z" time="2027-01-15T08:00:31Z" stale="2027-01-15T08:00:51Z"><point ce="9999999" le="9999999" hae="0" lat="0" lon="0"/>'
             '<detail><mission type="CHANGE" tool="public" name="Trail Check" guid="%s" authorUid="%s"><MissionChanges><MissionChange>%s<creatorUid>%s</creatorUid><isFederatedChange>false</isFederatedChange>'
             '<missionName>Trail Check</missionName><timestamp>2027-01-15T08:00:31.50Z</timestamp><type>ADD_CONTENT</type></MissionChange></MissionChanges></mission></detail></event>'
             % (m["guid"], ALDER, resource, ALDER)).encode()
    assert len(rig.sent) == 1 and plain(rig.sent[0][0]) == added and rig.sent[0][1] == [ALDER, BIRCH]         # to every live subscriber, the one who added it too
    assert rig.told == [{"what": "added", "mission": "Trail Check", "by": ALDER, "file": f["hash"]}] and rig.store.hashes() == {f["hash"]}
    rig.data("PUT", TRAIL + "/contents?creatorUid=" + BIRCH, {"hashes": [f["hash"]]})                         # there already: not a change, nobody told
    assert len(rig.sent) == 1 and len(rig.data("GET", TRAIL)[0]["contents"]) == 1
    # an empty request is a 400 in the official server's words; so is a removal that names nothing, or both
    for body in ({}, {"hashes": [], "uids": []}, [], {"hashes": "abc"}):
        r = rig.ask("PUT", TRAIL + "/contents?creatorUid=" + ALDER, body)
        assert r.status == 400 and r.body == b"at least one hash or uid must be provided in request"
    assert rig.ask("PUT", TRAIL + "/contents?creatorUid=" + ALDER, b"{").status == 400
    assert rig.ask("DELETE", TRAIL + "/contents?creatorUid=" + ALDER).status == 400 and rig.ask("DELETE", TRAIL + "/contents?uid=x&hash=" + f["hash"]).status == 400
    # files named inside folders are taken too (the folders themselves are not kept)
    g = rig.upload("notes.txt", b"plank count", uid=BIRCH, callsign="Birch")
    rig.clock.t = T0 + 40
    got = rig.data("PUT", TRAIL + "/contents?creatorUid=" + BIRCH, {"hashes": [], "paths": {"/photos": [{"hashes": [g["hash"]], "after": f["hash"]}], "/bad": "x"}})[0]
    assert [c["data"]["name"] for c in got["contents"]] == ["ford.jpg", "notes.txt"] and got["contents"][1]["creatorUid"] == BIRCH and got["contents"][1]["data"]["mimeType"] == "text/plain"
    # removal: out of the mission, the notice says what it was; the file itself stays on the shelf
    rig.clock.t = T0 + 50
    left = rig.data("DELETE", TRAIL + "/contents?hash=%s&creatorUid=%s" % (f["hash"], BIRCH))[0]
    assert [c["data"]["name"] for c in left["contents"]] == ["notes.txt"] and rig.files.has(f["hash"]) and rig.store.hashes() == {g["hash"]}
    removed = (added.replace(b"ADD_CONTENT", b"REMOVE_CONTENT").replace(b"08:00:31Z", b"08:00:50Z").replace(b"08:00:51Z", b"08:01:10Z").replace(b"08:00:31.50Z", b"08:00:50.0Z")
               .replace(b'authorUid="%s"' % ALDER.encode(), b'authorUid="%s"' % BIRCH.encode()).replace(b"</contentResource><creatorUid>%s" % ALDER.encode(), b"</contentResource><creatorUid>%s" % BIRCH.encode()))
    assert plain(rig.sent[-1][0]) == removed and rig.sent[-1][1] == [ALDER, BIRCH] and rig.told[-1] == {"what": "removed", "mission": "Trail Check", "by": BIRCH, "file": f["hash"]}
    n = len(rig.sent)
    assert rig.ask("DELETE", TRAIL + "/contents?hash=%s&creatorUid=%s" % (f["hash"], BIRCH)).status == 200 and len(rig.sent) == n      # not there: 200, and nothing happened
    # the stubs around files: keywords for a file on the shelf, and a data package to unpack into the mission
    r = rig.ask("PUT", "/Marti/api/sync/metadata/%s/keywords" % g["hash"], ["notes"])
    assert (r.status, r.body) == (200, b"") and rig.ask("PUT", "/Marti/api/sync/metadata/%s/tool" % g["hash"], b"public") is None and rig.ask("GET", "/Marti/api/sync/metadata/%s/keywords" % g["hash"]) is None
    assert rig.data("PUT", TRAIL + "/contents/missionpackage?creatorUid=" + ALDER, b"PK\x03\x04", kind="MissionChange") == []


def test_an_event_for_a_mission(rig):
    """What the stream is told to do with <marti><dest mission="NAME"/></marti> (research 5): for a subscriber with
    write, a read-only one and a stranger."""
    m = rig.make()
    reading = rig.make("Reading Room", by=ALDER, query="&defaultRole=MISSION_READONLY_SUBSCRIBER")
    rig.join(BIRCH), rig.join(CEDAR), rig.join(BIRCH, "Reading Room")
    for uid in (ALDER, BIRCH, CEDAR, "ANDROID-stranger"):
        rig.store.connected(uid)
    rig.clock.t = T0 + 60.12
    del rig.sent[:], rig.told[:]
    xml = item("marker-ford-1")
    # a subscriber with write
    got = rig.stream(xml, BIRCH)
    assert set(got) == {"ok", "reason", "deliver", "to_uids", "notices", "missions"} and got["ok"] is True and got["reason"] == "" and got["missions"] == ["Trail Check"]
    assert got["deliver"] == item("marker-ford-1", dest="") and b"<marti" not in got["deliver"]      # the event as it came, the addressee list taken out
    assert got["to_uids"] == [ALDER, CEDAR]                                           # the other live subscribers, never the sender, nobody else
    notice = ('<event how="h-g-i-g-o" type="t-x-m-c" version="2.0" uid="U" start="2027-01-15T08:01:00Z" time="2027-01-15T08:01:00Z" stale="2027-01-15T08:01:20Z"><point ce="9999999" le="9999999" hae="0" lat="0" lon="0"/>'
              '<detail><mission type="CHANGE" tool="public" name="Trail Check" guid="%s" authorUid="%s"><MissionChanges><MissionChange><contentUid>marker-ford-1</contentUid><creatorUid>%s</creatorUid>'
              '<isFederatedChange>false</isFederatedChange><missionName>Trail Check</missionName><timestamp>2027-01-15T08:01:00.120Z</timestamp><type>ADD_CONTENT</type>'
              '<details type="a-u-G" callsign="Ford marker" iconsetPath="COT_MAPPING_2525B/a-u/a-u-G" color="-1"><location lat="44.5" lon="-72.5"/></details></MissionChange></MissionChanges></mission></detail></event>'
              % (m["guid"], BIRCH, BIRCH)).encode()
    assert len(got["notices"]) == 1 and plain(got["notices"][0][0]) == notice and got["notices"][0][1] == [ALDER, BIRCH, CEDAR]      # every live subscriber, the sender included
    assert rig.sent == [] and rig.told == [{"what": "added", "mission": "Trail Check", "by": BIRCH, "item": "marker-ford-1"}]       # the stream does the sending; the listeners are told
    assert rig.data("GET", TRAIL)[0]["uids"] == [{"data": "marker-ford-1", "timestamp": "2027-01-15T08:01:00.120Z", "creatorUid": BIRCH, "details": DETAILS}]
    assert rig.store.holds("marker-ford-1") == ["Trail Check"] and rig.store.holds("marker-nowhere") == []
    # every later event of the item is a change and a notice again (official), and the newest is what is kept
    rig.clock.t = T0 + 90
    again = rig.stream(item("marker-ford-1", "Ford, moved", lat=44.52), CEDAR)
    assert again["ok"] and again["to_uids"] == [ALDER, BIRCH] and b"Ford, moved" in again["notices"][0][0] and b'<location lat="44.52" lon="-72.5"/>' in again["notices"][0][0]
    assert len(rig.data("GET", TRAIL)[0]["uids"]) == 1 and rig.data("GET", TRAIL)[0]["uids"][0]["creatorUid"] == CEDAR and b'lat="44.52"' in rig.ask("GET", TRAIL + "/cot").body
    assert len(rig.data("GET", TRAIL + "/changes?squashed=false", kind="MissionChange")) == 3
    # by the mission's guid instead of its name
    assert rig.stream(item("marker-guid-2", dest='<marti><dest mission-guid="%s"/></marti>' % m["guid"]), BIRCH)["missions"] == ["Trail Check"]
    # a read-only subscriber, a stranger, and a device that has not said who it is: refused with the reason, nothing for anybody
    refused = {"ok": False, "deliver": None, "to_uids": [], "notices": [], "missions": []}
    assert rig.stream(item("marker-r-1", mission="Reading Room"), BIRCH) == dict(refused, reason="That device may only read the mission.")
    assert rig.stream(xml, "ANDROID-stranger") == dict(refused, reason="That device is not subscribed to the mission.")
    assert rig.stream(xml, "") == dict(refused, reason="That device is not subscribed to the mission.")
    assert rig.stream(item("marker-x", mission="Nowhere"), BIRCH) == dict(refused, reason="There is no such mission.")
    assert rig.stream(item("marker-x", dest='<marti><dest callsign="Birch"/></marti>'), BIRCH) == dict(refused, reason="That event names no mission.")
    assert rig.store.from_stream(None, xml, BIRCH)["ok"] is False and rig.data("GET", BASE + "/Reading%20Room?x=1", headers=bearer(reading["token"]))[0]["uids"] == []
    # the certificate, when the stream gives it: the subscription must be one made under the same
    rig.join("ANDROID-e5", cert="elm-phone")
    assert rig.stream(item("marker-e-1"), "ANDROID-e5", cert="elm-phone")["ok"] and rig.stream(item("marker-e-2"), "ANDROID-e5")["ok"]
    assert rig.stream(item("marker-e-3"), "ANDROID-e5", cert="cedar-phone")["reason"] == "That device is not subscribed to the mission."
    assert rig.stream(item("marker-e-3"), BIRCH, cert="")["ok"] and rig.stream(item("marker-e-4"), BIRCH, cert="elm-phone")["ok"] is False
    # an item belongs to one mission (the official default)
    rig.make("Night Watch", by=BIRCH)
    assert rig.stream(item("marker-ford-1", mission="Night Watch"), BIRCH) == dict(refused, reason="That map item belongs to another mission.")
    both = rig.stream(item("marker-new-9", dest='<marti><dest mission="Night Watch"/><dest mission="Reading Room"/><dest mission="Nowhere"/></marti>'), BIRCH)
    assert both["ok"] and both["missions"] == ["Night Watch"] and both["to_uids"] == [] and both["notices"][0][1] == [BIRCH]
    # a chat line for a mission goes to its subscribers and is not kept
    n = len(rig.data("GET", TRAIL)[0]["uids"])
    chat = item("GeoChat.%s.Trail Check.c1" % BIRCH, kind="b-t-f", more="<remarks>at the ford</remarks>")
    said = rig.stream(chat, BIRCH)
    assert said["ok"] and said["to_uids"] == [ALDER, CEDAR, "ANDROID-e5"] and said["notices"] == [] and b"at the ford" in said["deliver"] and len(rig.data("GET", TRAIL)[0]["uids"]) == n
    # "take this off the map", addressed to the mission: passed on, and the item it names leaves the mission
    rig.clock.t = T0 + 120
    delete = ('<event version="2.0" uid="del-77" type="t-x-d-d" how="m-g" time="2027-01-15T08:00:00Z" start="2027-01-15T08:00:00Z" stale="2027-01-15T08:01:00Z"><point lat="0" lon="0" hae="0" ce="9999999" le="9999999"/>'
              '<detail><link uid="marker-ford-1" relation="p-p" type="a-u-G"/><marti><dest mission="Trail Check"/></marti></detail></event>').encode()
    took = rig.stream(delete, BIRCH)
    assert took["ok"] and took["to_uids"] == [ALDER, CEDAR, "ANDROID-e5"] and b"<type>REMOVE_CONTENT</type>" in took["notices"][0][0] and b'callsign="Ford, moved"' in took["notices"][0][0]
    assert "marker-ford-1" not in [u["data"] for u in rig.data("GET", TRAIL)[0]["uids"]] and "del-77" not in [u["data"] for u in rig.data("GET", TRAIL)[0]["uids"]]
    assert rig.stream(delete, BIRCH)["notices"] == [] and rig.stream(item("marker-ford-1", mission="Night Watch"), BIRCH)["ok"]       # gone from the first, it may join another
    # nothing that passes for the server's own notices or is about a connection gets in or through this way
    for kind in ("t-x-m-c", "t-x-m-d", "t-x-c-t", "t-x-takp-v"):
        assert rig.stream(item("fake-1", kind=kind), BIRCH) == dict(refused, reason="That is not a map item.")
    # what cannot be read is refused, never kept
    for bad in (b'<!DOCTYPE x [<!ENTITY a "b">]>' + xml, xml.replace(b"</event>", b"</evnt>"), b""):
        assert rig.store.from_stream(R.read_any(xml), bad, BIRCH)["ok"] is False
    assert rig.store.from_stream(R.read_any(xml), item("marker-other-uid"), BIRCH)["ok"] is False          # the event is not the one that was read


def test_the_notices(rig):
    """The server's own events about missions, letter for letter as the official server writes them (research 4.2):
    attribute order, the point at 0/0, twenty seconds to live, a uid of its own each time, no XML declaration."""
    guid, now = "6f0a2c1e-5b7d-4e2a-9c3f-1d2e3f4a5b6c", T0 + 3.9
    shell = ('<event how="h-g-i-g-o" type="%s" version="2.0" uid="0b6f4b1e-3a52-4f0c-9d77-5a4f2c1e8b90" start="2027-01-15T08:00:03Z" time="2027-01-15T08:00:03Z" stale="2027-01-15T08:00:23Z">'
             '<point ce="9999999" le="9999999" hae="0" lat="0" lon="0"/><detail><mission type="%s" tool="public" name="Trail Check" guid="6f0a2c1e-5b7d-4e2a-9c3f-1d2e3f4a5b6c" authorUid="%s"%s</detail></event>')
    made = M.notice_created("Trail Check", guid, ALDER, "public", now, uid="0b6f4b1e-3a52-4f0c-9d77-5a4f2c1e8b90")
    assert made == (shell % ("t-x-m-n", "CREATE", ALDER, "/>")).encode()
    assert M.notice_deleted("Trail Check", guid, ALDER, "public", now, uid="0b6f4b1e-3a52-4f0c-9d77-5a4f2c1e8b90") == (shell % ("t-x-m-d", "DELETE", ALDER, "/>")).encode()
    # a map item added, and removed: the same but for the type; the summary is still there
    change = {"type": "ADD_CONTENT", "t": T0 + 3.12, "creator": ALDER, "uid": "marker-ford-1", "details": DETAILS}
    inner = ('><MissionChanges><MissionChange><contentUid>marker-ford-1</contentUid><creatorUid>%s</creatorUid><isFederatedChange>false</isFederatedChange><missionName>Trail Check</missionName>'
             '<timestamp>2027-01-15T08:00:03.120Z</timestamp><type>%s</type><details type="a-u-G" callsign="Ford marker" iconsetPath="COT_MAPPING_2525B/a-u/a-u-G" color="-1"><location lat="44.5" lon="-72.5"/></details>'
             '</MissionChange></MissionChanges></mission>')
    added = M.notice_content("Trail Check", guid, change, ALDER, "public", now, uid="0b6f4b1e-3a52-4f0c-9d77-5a4f2c1e8b90")
    assert added == (shell % ("t-x-m-c", "CHANGE", ALDER, inner % (ALDER, "ADD_CONTENT"))).encode()
    removed = M.notice_content("Trail Check", guid, dict(change, type="REMOVE_CONTENT"), ALDER, "public", now, uid="0b6f4b1e-3a52-4f0c-9d77-5a4f2c1e8b90")
    assert removed == (shell % ("t-x-m-c", "CHANGE", ALDER, inner % (ALDER, "REMOVE_CONTENT"))).encode()
    # a file added, and removed
    digest = "3f2a9c0d5e6b7a8091a2b3c4d5e6f708192a3b4c5d6e7f8091a2b3c4d5e6f701"
    file = {"hash": digest, "name": "ford.jpg", "size": 48213, "mime": "image/jpeg", "t": T0 + 2.412, "submitter": "Alder", "creator_uid": ALDER, "keywords": []}
    inner = ('><MissionChanges><MissionChange><contentResource><creatorUid>%s</creatorUid><expiration>-1</expiration><groupVector>000</groupVector><hash>%s</hash><mimeType>image/jpeg</mimeType><name>ford.jpg</name>'
             '<size>48213</size><submissionTime>2027-01-15T08:00:02.412Z</submissionTime><submitter>Alder</submitter><uid>%s</uid></contentResource><creatorUid>%s</creatorUid><isFederatedChange>false</isFederatedChange>'
             '<missionName>Trail Check</missionName><timestamp>2027-01-15T08:00:03.50Z</timestamp><type>%s</type></MissionChange></MissionChanges></mission>')
    for kind in ("ADD_CONTENT", "REMOVE_CONTENT"):
        got = M.notice_content("Trail Check", guid, {"type": kind, "t": T0 + 3.05, "creator": BIRCH, "file": file}, BIRCH, "public", now, uid="0b6f4b1e-3a52-4f0c-9d77-5a4f2c1e8b90")
        assert got == (shell % ("t-x-m-c", "CHANGE", BIRCH, inner % (ALDER, digest, digest, BIRCH, kind))).encode()
    # each passes the stream's own reader and a TAK app's strict one: no declaration, every time field, a point with five numbers
    for xml in (made, added, removed, got, M.notice_created("A & B <\"quoted\" 'name'>", guid, "", "", now)):
        head = R.read_any(xml)
        assert xml.startswith(b"<event ") and xml.endswith(b"</event>") and b"<?xml" not in xml and b"<marti" not in xml and head["to"] == [] and head["how"] == "h-g-i-g-o" and head["stale"] == T0 + 23
        assert all(float(head["ev"].find("point").get(k)) is not None for k in ("lat", "lon", "hae", "ce", "le"))
    odd = R.read_any(xml)["ev"].find("detail/mission")
    assert odd.get("name") == "A & B <\"quoted\" 'name'>" and odd.get("tool") == "" and odd.get("authorUid") is None and odd.get("type") == "CREATE"       # no author: no attribute; the tool always
    one, two = M.notice_created("Trail Check", guid), M.notice_created("Trail Check", guid)
    assert re.search(rb' uid="%s"' % UUID.encode(), one) and one != two              # a uid of its own each time
    # the summary of an item, read from its event as the official server reads it
    ev = ET.fromstring(item("x", "Culvert", more='<title title="ignored: there is a callsign"/><strokeColor value="-65536"/><attachment_list hashes="[&quot;aa11&quot;,&quot;bb22&quot;]"/>'))
    assert M.details_of(ev) == {"type": "a-u-G", "callsign": "Culvert", "title": "ignored: there is a callsign", "iconsetPath": "COT_MAPPING_2525B/a-u/a-u-G", "color": "-65536", "attachments": ["aa11", "bb22"],
                                "location": {"lat": 44.5, "lon": -72.5}}
    bare = ET.fromstring(b'<event version="2.0" uid="x" type="u-d-f" how="h-e" time="t" start="t" stale="t"><point lat="0.0" lon="0.0" hae="0" ce="0" le="0"/><detail><title title="Search area"/><link_attr color="-256"/></detail></event>')
    assert M.details_of(bare) == {"type": "u-d-f", "title": "Search area", "color": "-256"}       # no place at 0/0; no callsign without a contact (official)
    with_guid = M.changes_xml("Trail Check", guid, change)
    assert "<missionGuid>" not in with_guid and M.CHANGE_HAS_GUID is False            # the captured form; see the module's notes


def test_who_is_told_live_subscriptions_end_with_the_connection(rig):
    """The official server keeps live subscriptions for each connection: after a reconnect a device is told nothing
    until it subscribes again, while its stored subscription (role, token) stays (research 4.3)."""
    for uid in (ALDER, BIRCH, CEDAR):
        rig.store.connected(uid)
    m = rig.make()                                                                   # made: everyone connected but the maker
    assert [(R.read_any(x)["type"], to) for x, to in rig.sent] == [("t-x-m-n", [BIRCH, CEDAR])]
    token = rig.join(BIRCH)["token"]
    assert rig.store.live("Trail Check") == [ALDER, BIRCH]                            # the maker without asking, Birch by subscribing; Cedar is connected and not subscribed
    got = rig.stream(item("marker-1"), ALDER)
    assert got["to_uids"] == [BIRCH] and got["notices"][0][1] == [ALDER, BIRCH]
    # Birch's connection ends
    rig.store.disconnected(BIRCH)
    assert rig.store.live("Trail Check") == [ALDER]
    got = rig.stream(item("marker-2"), ALDER)
    assert got["ok"] and got["to_uids"] == [] and got["notices"][0][1] == [ALDER]
    assert rig.data("GET", TRAIL + "/subscriptions", kind="MissionSubscription") == [ALDER, BIRCH]      # the stored subscription is still there
    rig.store.connected(BIRCH)                                                        # back: still told nothing
    assert rig.stream(item("marker-3"), ALDER)["to_uids"] == [] and rig.store.live("Trail Check") == [ALDER]
    mine = rig.stream(item("marker-4"), BIRCH)                                        # yet it may write: for that the stored subscription is what counts
    assert mine["ok"] and mine["to_uids"] == [ALDER] and mine["notices"][0][1] == [ALDER]
    assert rig.join(BIRCH)["token"] == token and rig.store.live("Trail Check") == [ALDER, BIRCH]      # it subscribes again: the same token, and it is told again
    assert rig.stream(item("marker-5"), ALDER)["to_uids"] == [BIRCH]
    assert len(rig.data("GET", TRAIL)[0]["uids"]) == 5                                # what it missed it fetches: nothing is sent again
    # a device that is back before its old connection was noticed dead keeps what it asked for on the new one
    rig.store.connected(BIRCH)
    rig.store.disconnected(BIRCH)
    assert rig.store.live("Trail Check") == [ALDER, BIRCH]
    rig.store.disconnected(BIRCH)
    assert rig.store.live("Trail Check") == [ALDER] and rig.store.everyone() == [ALDER, CEDAR]
    rig.store.disconnected("ANDROID-never-seen"), rig.store.connected("")             # neither is an error
    # deleted: everyone connected but the one who did it, subscribed or not; and the name answers 410 from then on
    del rig.sent[:]
    gone = rig.data("DELETE", TRAIL + "?creatorUid=" + ALDER)
    assert gone[0]["name"] == "Trail Check" and gone[0]["guid"] == m["guid"] and len(gone[0]["uids"]) == 5      # answered with the mission that was deleted
    assert [(R.read_any(x)["type"], to) for x, to in rig.sent] == [("t-x-m-d", [CEDAR])] and rig.told[-1] == {"what": "deleted", "mission": "Trail Check", "by": ALDER}
    for method, path in (("GET", ""), ("GET", "/cot"), ("GET", "/changes"), ("DELETE", ""), ("PUT", "/subscription?uid=" + BIRCH), ("PUT", "/contents")):
        r = rig.ask(method, TRAIL + path, b"" if method == "PUT" else None)
        assert (r.status, r.body) == (410, b""), (method, path)
    assert rig.data("GET", BASE) == [] and rig.store.live("Trail Check") == [] and rig.ask("GET", "/Marti/api/cot/xml/marker-1").status == 404
    assert rig.stream(item("marker-6"), ALDER)["reason"] == "There is no such mission."
    again = rig.make(by=BIRCH)                                                        # the name may be used again: a new mission
    assert again["guid"] != m["guid"] and again["uids"] == [] and rig.ask("GET", TRAIL).status == 200 and rig.store.live("Trail Check") == [BIRCH]
    assert [c["type"] for c in rig.data("GET", TRAIL + "/changes?squashed=false", kind="MissionChange")] == ["CREATE_MISSION"]


def test_an_item_added_by_its_uid(rig):
    """How iTAK adds a map item: the event as any other (addressed to itself), then PUT .../contents {"uids": [...]}
    (research 5, "the iTAK path"). Either may arrive first."""
    rig.make()
    rig.join(BIRCH), rig.join(CEDAR)
    own = lambda uid, who, **k: item(uid, dest='<marti><dest uid="%s"/></marti>' % who, **k)
    assert rig.store.seen(R.read_any(own("marker-i-1", BIRCH)), own("marker-i-1", BIRCH), BIRCH) is None      # the stream carries on as usual
    rig.clock.t = T0 + 5
    del rig.sent[:]
    got = rig.data("PUT", TRAIL + "/contents?creatorUid=" + BIRCH, {"uids": ["marker-i-1"]})[0]
    assert [u["data"] for u in got["uids"]] == ["marker-i-1"] and got["uids"][0]["creatorUid"] == BIRCH and got["uids"][0]["details"] == DETAILS
    # the event itself to the other subscribers, then the notice to all of them: the same as when it comes addressed to the mission
    assert rig.sent[0] == (item("marker-i-1", dest=""), [ALDER, CEDAR]) and R.read_any(rig.sent[1][0])["type"] == "t-x-m-c" and rig.sent[1][1] == [ALDER, BIRCH, CEDAR] and len(rig.sent) == 2
    assert rig.ask("GET", "/Marti/api/cot/xml/marker-i-1").body.endswith(item("marker-i-1", dest=""))
    rig.data("PUT", TRAIL + "/contents?creatorUid=" + BIRCH, {"uids": ["marker-i-1"]})          # again, with nothing new: nothing happens
    assert len(rig.sent) == 2
    assert rig.store.seen(R.read_any(own("marker-i-1", BIRCH, lat=44.9)), own("marker-i-1", BIRCH, lat=44.9), BIRCH) is None      # it moves the item: event, then the call again
    rig.data("PUT", TRAIL + "/contents?creatorUid=" + BIRCH, {"uids": ["marker-i-1"]})
    assert len(rig.sent) == 4 and b'lat="44.9"' in rig.ask("GET", TRAIL + "/cot").body
    # the call first, the event a moment later: answered 200 at once, and the item joins when its event comes
    rig.clock.t = T0 + 20
    got = rig.data("PUT", TRAIL + "/contents?creatorUid=" + BIRCH, {"uids": ["marker-i-2", "marker-i-never"]})[0]
    assert [u["data"] for u in got["uids"]] == ["marker-i-1"] and len(rig.sent) == 4
    rig.clock.t = T0 + 22
    late = rig.store.seen(R.read_any(own("marker-i-2", BIRCH)), own("marker-i-2", BIRCH), BIRCH)
    assert late["ok"] and late["missions"] == ["Trail Check"] and late["deliver"] == item("marker-i-2", dest="") and late["to_uids"] == [ALDER, CEDAR] and late["notices"][0][1] == [ALDER, BIRCH, CEDAR]
    assert [u["data"] for u in rig.data("GET", TRAIL)[0]["uids"]] == ["marker-i-1", "marker-i-2"] and len(rig.sent) == 4      # said through the stream's own hands this time
    rig.clock.t = T0 + 22 + 31                                                        # an event that comes too late for the call is not put anywhere
    assert rig.store.seen(R.read_any(own("marker-i-never", BIRCH)), own("marker-i-never", BIRCH), BIRCH) is None and len(rig.data("GET", TRAIL)[0]["uids"]) == 2
    # only its own events, and only those meant for everyone or for itself: nothing a device sent to somebody else can be pulled into a mission
    private = item("marker-p-1", "For Cedar only", dest='<marti><dest callsign="Cedar"/></marti>')
    assert rig.store.seen(R.read_any(private), private, ALDER) is None and rig.store.seen(R.read_any(own("marker-a-1", ALDER)), own("marker-a-1", ALDER), ALDER) is None
    rig.data("PUT", TRAIL + "/contents?creatorUid=" + ALDER, {"uids": ["marker-p-1"]}), rig.data("PUT", TRAIL + "/contents?creatorUid=" + BIRCH, {"uids": ["marker-a-1"]})
    assert [u["data"] for u in rig.data("GET", TRAIL)[0]["uids"]] == ["marker-i-1", "marker-i-2"]
    everyone = item("marker-all-1", "Seen by all", mission=None)
    assert rig.store.seen(R.read_any(everyone), everyone, ALDER) is None
    assert [u["data"] for u in rig.data("PUT", TRAIL + "/contents?creatorUid=" + ALDER, {"uids": ["marker-all-1"]})[0]["uids"]][-1] == "marker-all-1"
    # with certificates: the event and the call must come from the same one
    assert rig.store.seen(R.read_any(own("marker-c-1", CEDAR)), own("marker-c-1", CEDAR), CEDAR, cert="cedar-phone") is None
    rig.join(CEDAR, cert="birch-tablet"), rig.join(CEDAR, cert="cedar-phone")
    assert "marker-c-1" not in [u["data"] for u in rig.data("PUT", TRAIL + "/contents?creatorUid=" + CEDAR, {"uids": ["marker-c-1"]}, cert="birch-tablet")[0]["uids"]]
    assert "marker-c-1" in [u["data"] for u in rig.data("PUT", TRAIL + "/contents?creatorUid=" + CEDAR, {"uids": ["marker-c-1"]}, cert="cedar-phone")[0]["uids"]]
    # not remembered: a device's own report, chat, anything about a connection, and nothing for long or without bound
    report = item(ALDER, "Alder", mission=None).replace(b'<contact callsign="Alder"/>', b'<contact callsign="Alder" endpoint="*:-1:stcp"/>')
    for xml in (report, item("GeoChat.x", kind="b-t-f", mission=None), item("ping-1", kind="t-x-c-t", mission=None)):
        assert rig.store.seen(R.read_any(xml), xml, ALDER) is None
    assert not [k for k in rig.store._seen if k[1] in (ALDER, "GeoChat.x", "ping-1", "marker-p-1")]
    for i in range(M.SEEN_MOST + 20):
        xml = item("marker-many-%d" % i, mission=None)
        rig.store.seen(R.read_any(xml), xml, ALDER)
    assert len(rig.store._seen) == M.SEEN_MOST and rig.store._seen_bytes == sum(len(v["xml"]) for v in rig.store._seen.values())
    rig.clock.t += M.SEEN_S + 1
    rig.store.seen(R.read_any(everyone), everyone, ALDER)
    assert list(rig.store._seen) == [(ALDER, "marker-all-1")]


def test_the_bounds(tmp_path):
    rig = Rig(tmp_path, most_missions=3, most_items=3, most_files=2, most_changes=6)
    m = rig.make()
    rig.join(BIRCH)
    # one event: 65536 bytes at most
    pad = lambda n: item("marker-big", more="<remarks>%s</remarks>" % ("x" * 70000))[:0] or item("marker-big", more="<remarks>%s</remarks>" % ("x" * n))
    exact = pad(M.EVENT_MOST - len(pad(0)))
    assert len(exact) == 65536 == R.MAX_EVENT and rig.stream(exact, ALDER)["ok"]
    over = exact.replace(b"<remarks>", b"<remarks>y")
    assert R.read_any(over) is None and rig.store.from_stream(R.read_any(exact), over, ALDER) == {
        "ok": False, "reason": "That event is larger than this server takes (65536 bytes at most).", "deliver": None, "to_uids": [], "notices": [], "missions": []}
    assert rig.store.seen({"type": "a-u-G", "uid": "marker-big", "to": [], "contact": None}, over, ALDER) is None and not rig.store._seen
    # items in a mission: a known one may still change when it is full; a new one is refused, on the stream and at the door
    assert rig.stream(item("marker-2"), ALDER)["ok"] and rig.stream(item("marker-3"), BIRCH)["ok"]
    full = rig.stream(item("marker-4"), ALDER)
    assert full["ok"] is False and full["reason"] == "The mission holds as many map items as this server keeps in one (3)." and rig.stream(item("marker-2", "Moved"), ALDER)["ok"]
    rig.store.seen(R.read_any(item("marker-5", mission=None)), item("marker-5", mission=None), ALDER)
    assert rig.ask("PUT", TRAIL + "/contents?creatorUid=" + ALDER, {"uids": ["marker-5"]}).status == 507 and len(rig.data("GET", TRAIL)[0]["uids"]) == 3
    assert (ALDER, "marker-5") in rig.store._seen                                     # and what was refused is not lost: it can be added once there is room
    assert rig.ask("DELETE", TRAIL + "/contents?uid=marker-3").status == 200 and rig.ask("PUT", TRAIL + "/contents?creatorUid=" + ALDER, {"uids": ["marker-5"]}).status == 200
    assert [u["data"] for u in rig.data("GET", TRAIL)[0]["uids"]] == ["marker-big", "marker-2", "marker-5"]
    # changes: the newest six; older ones go, but never the newest "added" of what the mission still holds, nor its creation
    for i in range(20):
        rig.clock.t += 1
        assert rig.stream(item("marker-2", "Move %d" % i), ALDER)["ok"]
    full = rig.data("GET", TRAIL + "/changes?squashed=false", kind="MissionChange")
    assert len(full) == 6 and [(c["type"], c.get("contentUid")) for c in full[3:]] == [("ADD_CONTENT", "marker-5"), ("ADD_CONTENT", "marker-big"), ("CREATE_MISSION", None)]
    assert [c["details"]["callsign"] for c in full[:3]] == ["Move 19", "Move 18", "Move 17"]
    short = rig.data("GET", TRAIL + "/changes", kind="MissionChange")                 # so the short list still names everything in the mission
    assert sorted(c["contentUid"] for c in short if c["type"] == "ADD_CONTENT") == ["marker-2", "marker-5", "marker-big"] and len(short) == 4
    # files in a mission
    files = [rig.upload("f%d.txt" % i, b"file %d" % i) for i in range(3)]
    assert rig.ask("PUT", TRAIL + "/contents?creatorUid=" + ALDER, {"hashes": [f["hash"] for f in files]}).status == 507 and rig.data("GET", TRAIL)[0]["contents"] == []      # all or nothing
    assert rig.ask("PUT", TRAIL + "/contents?creatorUid=" + ALDER, {"hashes": [f["hash"] for f in files[:2]]}).status == 200
    with pytest.raises(M.MissionError, match="as many files"):
        rig.store.add_file("Trail Check", files[2]["hash"])
    # missions on the server
    rig.make("Second"), rig.make("Third")
    r = rig.ask("PUT", BASE + "/Fourth?creatorUid=" + ALDER, b"")
    assert r.status == 507 and b"at most 3 missions" in r.body
    with pytest.raises(M.MissionError, match="at most 3 missions"):
        rig.store.make("Fourth")
    assert rig.ask("DELETE", BASE + "/Third").status == 200 and rig.ask("PUT", BASE + "/Fourth?creatorUid=" + ALDER, b"").status == 201
    # all kept events together
    rig.store.most_bytes = rig.store._bytes + 600
    assert rig.store._bytes == sum(len(x) for x in re.findall(rb"<event .*?</event>", rig.ask("GET", TRAIL + "/cot").body, re.S)) and rig.stream(item("s-1", mission="Second"), ALDER)["ok"]
    assert rig.stream(item("s-2", mission="Second"), ALDER)["reason"] == "This server holds as many map items as it keeps." and rig.stream(item("s-1", "Renamed", mission="Second"), ALDER)["ok"]
    assert rig.ask("DELETE", BASE + "/Second").status == 200 and rig.stream(item("f-1", mission="Fourth"), ALDER)["ok"]       # a deleted mission gives its room back
    # what a device writes is cut to size and to what can be printed, wherever it ends up
    long = rig.data("PUT", BASE + "/Fourth?creatorUid=%s&description=%s&chatRoom=%s" % (ALDER, "d" * 3000, "c" * 3000), b"")[0]
    assert len(long["description"]) == 1024 and len(long["chatRoom"]) == 200
    rig.store.connected(BIRCH)                                                          # someone to be told that a mission was made
    odd = rig.make("Fifth%0A", by="ANDROID-%09tab%07%00")                               # a tab becomes a space, a bell and a zero go (after Third and Second went there is room again)
    assert odd["name"] == "Fifth" and odd["creatorUid"] == "ANDROID- tab" and rig.sent[-1][1] == [BIRCH] and ET.fromstring(rig.sent[-1][0]).find("detail/mission").get("authorUid") == "ANDROID- tab"
    assert rig.ask("PUT", TRAIL + "/keywords", ["k%d" % i for i in range(50)] + ["w" * 90]).status == 200 and len(rig.data("GET", TRAIL)[0]["keywords"]) == 20
    assert m["guid"] == rig.data("GET", TRAIL)[0]["guid"]
    rig.store.close()


def test_a_restart(tmp_path):
    """A mission, its contents, its changes and its subscriptions are kept; the live subscriptions are not."""
    rig = Rig(tmp_path)
    m = rig.make(query="&description=Bridges")
    night = rig.make("Night Watch", by=BIRCH, query="&password=river-otter-7&defaultRole=MISSION_READONLY_SUBSCRIBER")
    sub = rig.join(BIRCH, cert="birch-tablet", device={"uid": "", "callsign": "Birch"})
    rig.clock.t = T0 + 10
    assert rig.stream(item("marker-ford-1"), ALDER)["ok"] and rig.stream(item("marker-2"), BIRCH)["ok"]
    f = rig.upload("ford.jpg", b"J" * 321)
    rig.data("PUT", TRAIL + "/contents?creatorUid=" + ALDER, {"hashes": [f["hash"]]})
    rig.data("PUT", TRAIL + "/keywords", ["river"])
    rig.data("DELETE", TRAIL + "/contents?uid=marker-2")
    assert rig.ask("DELETE", BASE + "/Old%20One").status == 404 and rig.make("Old One") and rig.ask("DELETE", BASE + "/Old%20One").status == 200
    before = {path: rig.ask("GET", path).body for path in (TRAIL, TRAIL + "/changes", TRAIL + "/changes?squashed=false", TRAIL + "/cot", TRAIL + "/subscriptions", TRAIL + "/subscriptions/roles",
                                                           BASE + "?passwordProtected=true&defaultRole=true", "/Marti/api/cot/xml/marker-ford-1")}
    view = rig.store.view()
    assert rig.store.live("Trail Check") == [ALDER, BIRCH]
    rig.store.close()
    rig.sent, rig.told = [], []
    rig.open()
    assert {path: rig.ask("GET", path).body for path in before} == before             # every answer the same, to the letter
    assert json.loads(before[TRAIL])["data"][0]["description"] == "Bridges" and b"marker-ford-1" in before[TRAIL + "/cot"] and f["hash"].encode() in before[TRAIL]
    assert rig.ask("GET", BASE + "/Old%20One").status == 410 and rig.store.hashes() == {f["hash"]} and rig.store._bytes == len(item("marker-ford-1", dest=""))
    # the tokens still stand for the same subscriptions, and the same ones are handed out again
    assert rig.data("GET", TRAIL + "/role", kind=M.ROLE_KIND, headers=bearer(m["token"]))["type"] == "MISSION_OWNER" and rig.join(BIRCH, cert="birch-tablet")["token"] == sub["token"]
    assert rig.data("GET", BASE + "/Night%20Watch/role", kind=M.ROLE_KIND, headers=bearer(night["token"]))["type"] == "MISSION_OWNER" and rig.ask("GET", BASE + "/Night%20Watch").status == 403
    assert rig.join(CEDAR, "Night Watch", "&password=river-otter-7")["role"] == READONLY
    # nobody is live after a restart until it subscribes again; the stored subscriptions let the devices write at once
    after = rig.store.view()
    strip = lambda v: [dict(x, subscribers=[dict(s, live=False) for s in x["subscribers"]]) for x in v["missions"]]
    assert strip(after)[:1] == strip(view)[:1] and [s["live"] for s in after["missions"][0]["subscribers"]] == [False, True]       # (Birch has just subscribed again)
    assert rig.store.live("Night Watch") == [CEDAR]
    got = rig.stream(item("marker-3"), ALDER)
    assert got["ok"] and got["to_uids"] == [BIRCH] and got["notices"][0][1] == [BIRCH]
    rig.store.close()


def test_the_page(rig):
    """What MeshFu's own page shows and does: the same rules and notices as when a device does it."""
    for uid in (ALDER, BIRCH):
        rig.store.connected(uid)
    assert rig.store.view() == {"missions": [], "most": {"missions": 200, "items": 2000, "files": 500, "changes": 5000, "event": 65536}, "item_bytes": 0, "most_item_bytes": 64 * 1024 * 1024}
    assert rig.store.make("  Depot ", "Stores and fuel") == "Depot"
    assert [(R.read_any(x)["type"], to) for x, to in rig.sent] == [("t-x-m-n", [ALDER, BIRCH])] and rig.told == [{"what": "made", "mission": "Depot", "by": "operator"}]
    mission = ET.fromstring(rig.sent[0][0]).find("detail/mission")
    assert (mission.get("type"), mission.get("name"), mission.get("authorUid"), mission.get("tool")) == ("CREATE", "Depot", "operator", "public")
    listed = rig.data("GET", BASE)[0]
    assert (listed["name"], listed["description"], listed["creatorUid"], listed["passwordProtected"]) == ("Depot", "Stores and fuel", "operator", False)
    assert rig.data("GET", BASE + "/Depot/subscriptions", kind="MissionSubscription") == []      # no subscription for the operator: there is no device to tell
    for bad, words in (("Depot", "already"), ("depot", "already"), ("a/b", "at most 200 characters"), ("", "needs a name"), ("all", "not one of")):
        with pytest.raises(M.MissionError, match=words):
            rig.store.make(bad)
    rig.join(ALDER, "Depot", device={"uid": ALDER, "callsign": "Alder"}), rig.join(BIRCH, "Depot", cert="birch-tablet")
    f = rig.upload("fuel-list.pdf", b"P" * 4000)
    rig.clock.t = T0 + 30
    del rig.sent[:], rig.told[:]
    assert rig.store.add_file("Depot", f["hash"]) is True and rig.store.add_file("Depot", f["hash"].upper()) is False
    assert len(rig.sent) == 1 and rig.sent[0][1] == [ALDER, BIRCH] and b"<name>fuel-list.pdf</name>" in rig.sent[0][0] and b"<type>ADD_CONTENT</type>" in rig.sent[0][0] and b'authorUid="operator"' in rig.sent[0][0]
    assert rig.told == [{"what": "added", "mission": "Depot", "by": "operator", "file": f["hash"]}]
    with pytest.raises(M.MissionError, match="no such file"):
        rig.store.add_file("Depot", "0" * 64)
    with pytest.raises(M.MissionError, match="no mission of that name"):
        rig.store.add_file("Nowhere", f["hash"])
    assert rig.stream(item("marker-pump-1", "Pump", mission="Depot"), BIRCH, cert="birch-tablet")["ok"]
    rig.clock.t = T0 + 40
    view = rig.store.view()
    assert view["item_bytes"] == len(item("marker-pump-1", "Pump", dest="")) and view["missions"] == [{
        "name": "Depot", "guid": listed["guid"], "description": "Stores and fuel", "creator": "operator", "created": T0, "edited": T0 + 30, "tool": "public", "keywords": [], "protected": False,
        "default_role": "MISSION_SUBSCRIBER", "items": 1, "item_bytes": view["item_bytes"], "files": 1, "file_bytes": 4000, "changes": 3,
        "last": {"type": "ADD_CONTENT", "t": T0 + 30, "by": BIRCH, "what": "marker-pump-1"},
        "subscribers": [{"uid": ALDER, "callsign": "Alder", "cert": "", "role": "MISSION_SUBSCRIBER", "since": T0, "live": True, "connected": True},
                        {"uid": BIRCH, "callsign": "", "cert": "birch-tablet", "role": "MISSION_SUBSCRIBER", "since": T0, "live": True, "connected": True}]}]
    inside = rig.store.contents("depot")
    assert inside["name"] == "Depot" and [(i["uid"], i["callsign"], i["type"], i["by"]) for i in inside["items"]] == [("marker-pump-1", "Pump", "a-u-G", BIRCH)]
    assert [(x["hash"], x["name"], x["size"], x["by"]) for x in inside["files"]] == [(f["hash"], "fuel-list.pdf", 4000, "operator")]
    # taking things out, by uid or by hash
    del rig.sent[:], rig.told[:]
    assert rig.store.drop("Depot", "marker-pump-1") is True and rig.store.drop("Depot", f["hash"]) is True
    assert [(b"<type>REMOVE_CONTENT</type>" in x, to) for x, to in rig.sent] == [(True, [ALDER, BIRCH])] * 2 and b"<contentUid>marker-pump-1</contentUid>" in rig.sent[0][0] and b"<hash>" in rig.sent[1][0]
    assert rig.told == [{"what": "removed", "mission": "Depot", "by": "operator", "item": "marker-pump-1"}, {"what": "removed", "mission": "Depot", "by": "operator", "file": f["hash"]}]
    with pytest.raises(M.MissionError, match="holds nothing"):
        rig.store.drop("Depot", "marker-pump-1")
    assert rig.store.contents("Depot") == {"name": "Depot", "items": [], "files": []} and rig.files.has(f["hash"])
    # a device's subscription ended by the operator: stored and live; the device is told with a role notice that names no role
    del rig.sent[:]
    token = rig.join(BIRCH, "Depot", cert="birch-tablet")["token"]
    assert rig.store.kick("Depot", BIRCH) is True and rig.store.live("Depot") == [ALDER] and rig.data("GET", BASE + "/Depot/subscriptions", kind="MissionSubscription") == [ALDER]
    told = ET.fromstring(rig.sent[-1][0])
    assert rig.sent[-1][1] == [BIRCH] and told.get("type") == "t-x-m-r" and told.find("detail/mission").get("type") == "INVITE" and len(told.find("detail/mission")) == 0
    assert rig.told[-1] == {"what": "unsubscribed", "mission": "Depot", "device": BIRCH, "by": "operator", "kept": False}
    assert rig.stream(item("marker-late", mission="Depot"), BIRCH)["reason"] == "That device is not subscribed to the mission."
    assert rig.data("GET", BASE + "/Depot/role", kind=M.ROLE_KIND, headers=bearer(token), cert="birch-tablet") == SUBSCRIBER      # its token is worth nothing more than no token
    with pytest.raises(M.MissionError, match="not subscribed"):
        rig.store.kick("Depot", BIRCH)
    # a mission with a password, made here; and removing one
    assert rig.store.make("Night Watch", password="river-otter-7", by="meshfu-server-Home") == "Night Watch"
    assert [(x["name"], x["protected"], x["creator"]) for x in rig.store.view()["missions"]] == [("Depot", False, "operator"), ("Night Watch", True, "meshfu-server-Home")]
    assert rig.ask("PUT", BASE + "/Night%20Watch/subscription?uid=" + ALDER, b"").status == 403 and rig.join(ALDER, "Night Watch", "&password=river-otter-7")
    del rig.sent[:]
    assert rig.store.remove("Depot") is True and [(R.read_any(x)["type"], to) for x, to in rig.sent] == [("t-x-m-d", [ALDER, BIRCH])] and rig.ask("GET", BASE + "/Depot").status == 410
    with pytest.raises(M.MissionError, match="no mission of that name"):
        rig.store.remove("Depot")
    # a listener or a stream that fails does not stop the store
    rig.store.on_change(lambda row: 1 / 0)
    rig.store.send = lambda xml, uids: 1 / 0
    assert rig.store.make("Third") == "Third" and rig.told[-1] == {"what": "made", "mission": "Third", "by": "operator"}
    rig.store.send = None
    assert rig.store.remove("Third") is True


def test_the_other_calls(rig):
    """The answers that keep a TAK app quiet (research 7.2), what is not here (7.3), and what is not a mission's path."""
    rig.make()
    rig.store.connected(BIRCH)
    assert rig.data("GET", BASE + "/all/invitations?clientUid=" + BIRCH, kind="MissionInvitation") == [] and rig.data("GET", BASE + "/invitations?clientUid=" + BIRCH, kind="MissionInvitation") == []
    assert rig.data("GET", TRAIL + "/log", kind="com.bbn.marti.sync.model.LogEntry") == [] and rig.data("GET", TRAIL + "/layers", kind="MissionLayer") == []
    r = rig.ask("GET", TRAIL + "/contacts")
    assert (r.status, r.kind, json.loads(r.body)) == (200, "application/json", [])
    got = rig.data("PUT", TRAIL + "/keywords", ["river", "ford"])
    assert got[0]["keywords"] == ["river", "ford"] and R.read_any(rig.sent[-1][0])["type"] == "t-x-m-c-k" and rig.sent[-1][1] == [BIRCH]      # to everyone connected
    assert rig.ask("PUT", TRAIL + "/keywords", {"not": "a list"}).status == 400
    assert rig.ask("GET", TRAIL + "/").status == 200 and rig.ask("GET", BASE + "/").status == 200 and rig.ask("HEAD", BASE).status == 200
    # not kept here: answered 404 with nothing, as the smallest open server answers them
    for method, path in (("PUT", "/invite/clientUid/" + BIRCH), ("POST", "/invite"), ("PUT", "/password?password=x"), ("DELETE", "/password"), ("PUT", "/role?clientUid=" + BIRCH), ("POST", "/subscription"),
                         ("GET", "/archive"), ("GET", "/kml"), ("POST", "/feed"), ("PUT", "/expiration?expiration=5"), ("GET", "/children"), ("POST", "/externaldata"), ("DELETE", "/keywords"), ("POST", "/cot")):
        r = rig.ask(method, TRAIL + path, b"" if method != "GET" else None)
        assert (r.status, r.body) == (404, b""), (method, path)
    for method, path in (("POST", "/logs/entries"), ("GET", "/guid/6f0a2c1e-5b7d-4e2a-9c3f-1d2e3f4a5b6c"), ("GET", "/hierarchy"), ("DELETE", "?guid=6f0a2c1e-5b7d-4e2a-9c3f-1d2e3f4a5b6c"), ("POST", ""), ("GET", "/all")):
        assert rig.ask(method, BASE + path, b"" if method != "GET" else None).status == 404, (method, path)
    # not a mission's path at all: None, so that the door goes on to its other handlers
    for method, path in (("GET", "/Marti/api/version"), ("GET", "/Marti/api/missionsx"), ("GET", "/Marti/sync/content?hash=" + "a" * 64), ("POST", "/Marti/sync/missionupload"), ("GET", "/Marti/api/cot/xml"),
                         ("GET", "/Marti/api/cot/xml/"), ("PUT", "/Marti/api/sync/metadata/%s/tool" % ("a" * 64)), ("GET", "/"), ("GET", "/marti/api/missions")):
        assert rig.ask(method, path) is None, (method, path)


def test_several_threads_at_once(rig):
    """The door, the stream and the page call the store from different threads."""
    rig.make()
    for i in range(6):
        rig.join("ANDROID-t%d" % i)
    errors = []

    def work(i):
        try:
            uid = "ANDROID-t%d" % i
            for n in range(25):
                assert rig.stream(item("marker-%d-%d" % (i, n)), uid)["ok"]
                assert rig.ask("GET", TRAIL + "/changes").status == 200 and rig.store.view()["missions"]
                if n % 5 == 0:
                    assert rig.ask("DELETE", TRAIL + "/contents?uid=marker-%d-%d&creatorUid=%s" % (i, n, uid)).status == 200
                    rig.store.connected(uid), rig.store.disconnected(uid), rig.join(uid)
        except Exception as e:                                                        # an assert in a thread is otherwise lost
            errors.append(e)

    threads = [threading.Thread(target=work, args=(i,)) for i in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    got = rig.data("GET", TRAIL)[0]
    assert errors == [] and len(got["uids"]) == 6 * 20 and len(rig.data("GET", TRAIL + "/changes?squashed=false", kind="MissionChange")) == 1 + 6 * 30
    assert rig.store._bytes == sum(len(x) for x in re.findall(rb"<event .*?</event>", rig.ask("GET", TRAIL + "/cot").body, re.S)) and rig.store.live("Trail Check") == [ALDER] + ["ANDROID-t%d" % i for i in range(6)]
