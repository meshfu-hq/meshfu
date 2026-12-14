"""The server part of SifuTAK as a TAK server behaves (services/tak_route.py, services/tak.py): an event goes to its
addressees only, a device that connects later is given what the others last said and drew, the others are told when
one disconnects, a ping is answered, and the device behind a connection is known from its own report. The devices
here are stand-ins: plain connections on this machine sending the events a TAK app sends."""
import socket, time
import pytest
from fastapi.testclient import TestClient
from meshfu.api.app import create_app
from meshfu.config import Config
from meshfu.services import tak_route as R

H = {"Authorization": "Bearer tok"}


def sa(uid, callsign, team="Cyan", lat=47.1, lon=8.1, stale="2099-01-01T00:00:00Z"):
    """A device's own position report, as ATAK sends it."""
    return ('<?xml version="1.0" encoding="UTF-8"?><event version="2.0" uid="%s" type="a-f-G-U-C" how="m-g" time="2026-01-01T00:00:00Z" start="2026-01-01T00:00:00Z" stale="%s">'
            '<point lat="%s" lon="%s" hae="400" ce="5" le="5"/><detail><takv os="34" version="5.2.0.6 (abc).1719" device="GOOGLE PIXEL 8" platform="ATAK-CIV"/>'
            '<contact endpoint="*:-1:stcp" callsign="%s"/><uid Droid="%s"/><__group role="Team Member" name="%s"/><status battery="87"/><track course="12.5" speed="1.2"/></detail></event>'
            % (uid, stale, lat, lon, callsign, callsign, team)).encode()


def chat(sender_uid, sender, words, to_uid=None, to=None, mid="m1"):
    """A chat line: to everyone ("All Chat Rooms") or, with to, to one contact."""
    room, rid = (to, to_uid) if to else ("All Chat Rooms", "All Chat Rooms")
    dest = '<marti><dest callsign="%s"/></marti>' % to if to else ""
    return ('<?xml version="1.0" encoding="UTF-8"?><event version="2.0" uid="GeoChat.%s.%s.%s" type="b-t-f" how="h-g-i-g-o" time="2026-01-01T00:00:00Z" start="2026-01-01T00:00:00Z" stale="2099-01-01T00:00:00Z">'
            '<point lat="47.1" lon="8.1" hae="400" ce="5" le="5"/><detail><__chat parent="RootContactGroup" groupOwner="false" messageId="%s" chatroom="%s" id="%s" senderCallsign="%s">'
            '<chatgrp uid0="%s" uid1="%s" id="%s"/></__chat><link uid="%s" type="a-f-G-U-C" relation="p-p"/><remarks source="BAO.F.ATAK.%s" to="%s" time="2026-01-01T00:00:00Z">%s</remarks>%s</detail></event>'
            % (sender_uid, rid, mid, mid, room, rid, sender, sender_uid, rid, rid, sender_uid, sender_uid, rid, words, dest)).encode()


def marker(uid, name, kind="a-h-G", stale="2099-01-01T00:00:00Z"):
    return ('<event version="2.0" uid="%s" type="%s" how="h-g-i-g-o" time="2026-01-01T00:00:00Z" start="2026-01-01T00:00:00Z" stale="%s"><point lat="47.2" lon="8.2" hae="400" ce="5" le="5"/>'
            '<detail><contact callsign="%s"/><link uid="ANDROID-a" type="a-f-G-U-C" relation="p-p"/></detail></event>' % (uid, kind, stale, name)).encode()


DELETE = lambda uid: ('<event version="2.0" uid="del-1" type="t-x-d-d" how="m-g" time="2026-01-01T00:00:00Z" start="2026-01-01T00:00:00Z" stale="2099-01-01T00:00:00Z">'
                      '<point lat="0" lon="0" hae="0" ce="9999999" le="9999999"/><detail><link uid="%s" relation="none" type="none"/><__forcedelete/></detail></event>' % uid).encode()
PING = (b'<event version="2.0" uid="ANDROID-a-ping" type="t-x-c-t" how="m-g" time="2026-01-01T00:00:00Z" start="2026-01-01T00:00:00Z" stale="2099-01-01T00:00:00Z">'
        b'<point lat="0.0" lon="0.0" hae="0.0" ce="9999999" le="9999999"/><detail/></event>')
OFFER = PING.replace(b"t-x-c-t", b"t-x-takp-q").replace(b"-ping", b"-takp")
ALERT = lambda uid, kind="b-a-o-tbl", words="911 Alert": ('<event version="2.0" uid="%s-9-1-1" type="%s" how="m-g" time="2026-01-01T00:00:00Z" start="2026-01-01T00:00:00Z" stale="2099-01-01T00:00:00Z">'
                                                          '<point lat="47.1" lon="8.1" hae="400" ce="5" le="5"/><detail><link uid="%s" type="a-f-G-U-C" relation="p-p"/><contact callsign="Alpha-Alert"/>'
                                                          '<emergency type="%s">Alpha</emergency></detail></event>' % (uid, kind, uid, words)).encode()


def test_reading_an_event():
    h = R.read_any(sa("ANDROID-a", "Alpha", "Blue"))
    assert h["type"] == "a-f-G-U-C" and h["to"] == [] and h["contact"] == {"callsign": "Alpha", "endpoint": "*:-1:stcp"}
    assert h["who"] == {"team": "Blue", "role": "Team Member", "app": "ATAK-CIV 5.2.0.6 (abc).1719", "device": "GOOGLE PIXEL 8", "battery": 87,
                        "lat": 47.1, "lon": 8.1, "alt": 400.0, "course": 12.5, "speed": 1.2}
    assert R.read_any(marker("m-1", "Enemy"))["contact"]["endpoint"] is None        # something a device drew names no endpoint: it is not the device
    direct = R.read_any(chat("ANDROID-a", "Alpha", "hi", "ANDROID-b", "Bravo"))
    assert direct["to"] == [("callsign", "Bravo")] and R.directed(direct) and not R.directed(h)
    assert R.read_any(DELETE("m-1"))["target"] == "m-1"
    for bad in (b"", b"<event", b"<notevent/>", b'<!DOCTYPE x [<!ENTITY a "b">]>' + PING, b"<event/>", b"x" * (R.MAX_EVENT + 1)):
        assert R.read_any(bad) is None
    # one meaning for each dest, the first that is there; a mission or a group this server does not have is an addressee that is nobody
    multi = R.read_any(marker("m", "M").replace(b"<detail>", b'<detail><marti><dest callsign="Bravo" uid="ANDROID-c"/><dest uid="ANDROID-a"/><dest mission="jimmy"/></marti>'))
    assert multi["to"] == [("callsign", "Bravo"), ("uid", "ANDROID-a"), ("mission", "jimmy")]
    devices = {"1": {"uid": "ANDROID-a", "callsign": "Alpha"}, "2": {"uid": "ANDROID-b", "callsign": "Bravo"}, "3": {"uid": "ANDROID-c", "callsign": "bravo"}}
    assert R.addressees(multi["to"], devices) == ["2", "1"]
    assert R.addressees([("callsign", "BRAVO")], devices) == [] and R.addressees([("callsign", "bravo")], devices) == ["3"]      # a name is matched exactly
    assert R.addressees([("mission", "jimmy")], devices) == [] and R.addressees([("callsign", "ffffffff-ffff-ffff-ffff-ffffffffffff")], devices) == []
    everyone = R.read_any(marker("m", "M").replace(b"<detail>", b'<detail><marti><dest callsign="All Streaming"/></marti>'))
    assert everyone["to"] and not R.directed(everyone)                               # the old room name means everyone
    only_mission = R.read_any(marker("m", "M").replace(b"<detail>", b'<detail><marti><dest mission="jimmy"/></marti>'))
    assert R.directed(only_mission)                                                  # not for everyone, though nobody here has it


def test_what_the_server_writes():
    """Each of these must pass a TAK app's strict reader: uid, type, how, time, start, stale, a point with five numbers;
    times as 2026-01-01T00:00:00Z; no XML declaration, so that nothing can come before one."""
    import re
    now = 1_800_000_000
    for xml in (R.pong(now), R.gone_event("ANDROID-a", "a-f-G-U-C", now), R.cancel_event("ANDROID-a-9-1-1", "Alpha", now)):
        assert xml.startswith(b"<event ") and xml.endswith(b"</event>") and b"<?xml" not in xml
        ev = R.read_any(xml)["ev"]
        assert all(ev.get(k) for k in ("uid", "type", "how", "time", "start", "stale")) and all(re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ", ev.get(k)) for k in ("time", "start", "stale"))
        assert all(float(ev.find("point").get(k)) is not None for k in ("lat", "lon", "hae", "ce", "le"))
    pong, gone = R.read_any(R.pong(now)), R.read_any(R.gone_event("ANDROID-a", "a-f-G-U-K", now))
    assert (pong["type"], pong["uid"], pong["how"], pong["stale"]) == ("t-x-c-t-r", "takPong", "h-g-i-g-o", now + 20)
    link = gone["ev"].find("detail/link")
    assert gone["type"] == "t-x-d-d" and gone["stale"] == now + 20 and (link.get("uid"), link.get("relation"), link.get("type")) == ("ANDROID-a", "p-p", "a-f-G-U-K")
    assert len(gone["uid"]) == 36 and gone["uid"] != R.read_any(R.gone_event("ANDROID-a"))["uid"] and gone["ev"].find("detail/__forcedelete") is None
    cancel = R.read_any(R.cancel_event("ANDROID-a-9-1-1", "Alpha"))
    assert cancel["type"] == "b-a-o-can" and cancel["alert"] == {"kind": "", "cancel": True, "name": "Alpha", "of": ""}
    # what is changed in a device's own event before it goes on: the addressees taken out, nothing else touched
    direct = chat("ANDROID-a", "Alpha", "hi &lt;&amp;&gt; there", "ANDROID-b", "Bravo")
    assert b"<marti" not in R.without_marti(direct) and R.without_marti(direct) == direct.replace(b'<marti><dest callsign="Bravo"/></marti>', b"")
    assert R.without_marti(b"<event><detail><marti/></detail></event>") == b"<event><detail></detail></event>" and R.without_marti(PING) is PING
    failed = R.read_any(R.failed_chat(direct))
    assert failed["type"] == "b-t-f-s" and failed["to"] == [] and failed["uid"] == R.read_any(direct)["uid"] and b"hi &lt;&amp;&gt; there" in R.failed_chat(direct)
    assert R.read_any(R.failed_chat(direct.replace(b'type="b-t-f"', b"type='b-t-f'")))["type"] == "b-t-f-s"      # either kind of quote
    again = R.read_any(R.restamped(ALERT("ANDROID-a"), now))
    assert again["ev"].get("time") == "2027-01-15T08:00:00Z" and again["stale"] == now + 15 and again["ev"].get("start") == "2026-01-01T00:00:00Z" and again["alert"]["kind"] == "911 Alert"


def test_alerts_are_repeated_until_their_cancel():
    a, now = R.Alerts(most=2), 1_800_000_000
    alert = ALERT("ANDROID-a")
    what, row = a.take(R.read_any(alert), alert, "ANDROID-a", "Alpha", now)
    assert what == "start" and row["of"] == "ANDROID-a" and row["kind"] == "911 Alert" and row["name"] == "Alpha" and row["uid"] == "ANDROID-a-9-1-1"
    assert a.take(R.read_any(alert), alert, "ANDROID-a", "Alpha", now + 5)[0] == "again" and a.rows["ANDROID-a-9-1-1"]["since"] == now
    assert a.take(R.read_any(sa("ANDROID-a", "Alpha")), b"", "ANDROID-a") == (None, None)
    due = a.due(now + 60)
    assert len(due) == 1 and R.read_any(due[0])["stale"] == now + 75
    other = ALERT("ANDROID-b", "b-a-o-pan", "Ring The Bell")
    assert a.take(R.read_any(other), other)[0] == "start" and a.take(R.read_any(ALERT("ANDROID-c")), ALERT("ANDROID-c")) == (None, None)     # bounded
    cancel = ALERT("ANDROID-a", "b-a-o-can", "x").replace(b'<emergency type="x">', b'<emergency cancel="true">')
    what, row = a.take(R.read_any(cancel), cancel)
    assert what == "cancel" and row["of"] == "ANDROID-a" and list(a.rows) == ["ANDROID-b-9-1-1"]
    assert a.take(R.read_any(cancel), cancel) == (None, None)                        # a cancel of nothing
    assert [r["uid"] for r in a.stop("ANDROID-b")] == ["ANDROID-b-9-1-1"] and a.due() == []


class Device:
    def __init__(self, port):
        self.s = socket.create_connection(("127.0.0.1", port), timeout=5)
        self.buf = b""

    def send(self, xml):
        self.s.sendall(xml)

    def read(self, wait=0.6):
        """Everything that arrives within the wait, as a list of events."""
        end = time.time() + wait
        try:
            while time.time() < end:
                self.s.settimeout(max(0.05, end - time.time()))
                got = self.s.recv(65536)
                if not got:
                    break
                self.buf += got
        except (socket.timeout, OSError):
            pass
        out, self.buf = self.buf.split(b"</event>")[:-1], b""
        return out

    def close(self):
        self.s.close()


@pytest.fixture
def server(tmp_path):
    s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
    with TestClient(create_app(Config(data_dir=str(tmp_path), demo=True, token="tok"))) as c:
        c.put("/api/plugins/takdevices", json={"enabled": True}, headers=H)
        assert "Listening" in c.put("/api/tak", json={"serve": {"on": True, "port": port}}, headers=H).json()["note"]["serve"]
        c.port = port
        yield c
        c.put("/api/tak", json={"serve": {"on": False}}, headers=H)


def test_addressed_events_reach_only_their_addressees(server):
    a, b, c = Device(server.port), Device(server.port), Device(server.port)
    for d, uid, name in ((a, "ANDROID-a", "Alpha"), (b, "ANDROID-b", "Bravo"), (c, "ANDROID-c", "Charlie")):
        d.send(sa(uid, name))
    time.sleep(0.5)
    for d in (a, b, c):
        d.read()
    seen = {x["callsign"]: x for x in server.get("/api/tak", headers=H).json()["clients"]}
    assert set(seen) == {"Alpha", "Bravo", "Charlie"} and seen["Alpha"]["uid"] == "ANDROID-a" and seen["Alpha"]["team"] == "Cyan" and seen["Alpha"]["app"].startswith("ATAK-CIV")
    assert seen["Alpha"]["battery"] == 87 and seen["Alpha"]["last"] > 0
    # the name of a connection is the one of its first report: a later one under another name does not move it
    a.send(sa("ANDROID-a", "Renamed"))
    time.sleep(0.3)
    assert "Alpha" in {x["callsign"] for x in server.get("/api/tak", headers=H).json()["clients"]}
    for d in (a, b, c):
        d.read()
    # a direct chat: to Bravo alone, with the addressee list taken out
    a.send(chat("ANDROID-a", "Alpha", "only for you", "ANDROID-b", "Bravo"))
    got_b, got_c, got_a = b.read(), c.read(), a.read()
    assert len(got_b) == 1 and b"only for you" in got_b[0] and b"<marti" not in got_b[0] and got_c == [] and got_a == []
    # by uid, as some apps address, and to two at once
    a.send(chat("ANDROID-a", "Alpha", "by uid", "ANDROID-c", "Charlie", mid="u1").replace(b'<dest callsign="Charlie"/>', b'<dest uid="ANDROID-c"/>'))
    assert b"by uid" in c.read()[0] and b.read() == []
    a.send(marker("mk-two", "For two").replace(b"</detail>", b'<marti><dest callsign="Bravo"/><dest callsign="Charlie"/></marti></detail>'))
    assert b"For two" in b.read()[0] and b"For two" in c.read()[0]
    # a name is matched exactly: "bravo" is not Bravo
    a.send(chat("ANDROID-a", "Alpha", "wrong case", "ANDROID-b", "bravo", mid="w1"))
    assert b.read() == []
    assert b"b-t-f-s" in a.read()[0]
    # a chat for everyone: to the others, not back to the sender
    a.send(chat("ANDROID-a", "Alpha", "hello all", mid="m2"))
    assert b"hello all" in b.read()[0] and b"hello all" in c.read()[0] and a.read() == []
    # a chat addressed to someone who is not here: to nobody, and the sender gets it back marked as not delivered
    a.send(chat("ANDROID-a", "Alpha", "anyone", "ANDROID-z", "Zulu", mid="m3"))
    back = a.read()
    assert b.read() == [] and c.read() == [] and len(back) == 1 and b'type="b-t-f-s"' in back[0] and b"anyone" in back[0] and b"<marti" not in back[0]
    # anything else addressed to nobody here is simply dropped: a marker, something for the server alone, a mission this server does not have
    a.send(marker("mk-z", "For Zulu").replace(b"</detail>", b'<marti><dest callsign="Zulu"/></marti></detail>'))
    a.send(marker("mk-s", "Server only").replace(b"</detail>", b'<marti><dest callsign="ffffffff-ffff-ffff-ffff-ffffffffffff"/></marti></detail>'))
    a.send(marker("mk-m", "Mission").replace(b"</detail>", b'<marti><dest mission="jimmy"/></marti></detail>'))
    assert a.read() == [] and b.read() == [] and c.read() == []
    # the old room name among the addressees means everyone
    a.send(marker("mk-all", "All of you").replace(b"</detail>", b'<marti><dest callsign="All Streaming"/></marti></detail>'))
    assert b"All of you" in b.read()[0] and b"All of you" in c.read()[0]
    # a ping is answered, to the one who asked; nothing of protocol negotiation is passed on (a device that saw it would stop sending)
    a.send(PING + OFFER + OFFER.replace(b"t-x-takp-q", b"t-x-takp-v") + OFFER.replace(b"t-x-takp-q", b"t-x-takp-r"))
    got = a.read()
    assert len(got) == 1 and b't-x-c-t-r' in got[0] and b'uid="takPong"' in got[0] and b.read() == [] and c.read() == []
    # a sign-in line before the first event is not an event, and is skipped
    d = Device(server.port)
    d.send(b'<?xml version="1.0"?>\n<auth><cot username="u" password="p" uid="ANDROID-d"/></auth>' + sa("ANDROID-d", "Delta"))
    time.sleep(0.4)
    assert "Delta" in {x["callsign"] for x in server.get("/api/tak", headers=H).json()["clients"]}
    d.close()
    for d in (a, b, c):
        d.close()


def test_a_device_that_connects_later_and_one_that_leaves(server):
    a, b = Device(server.port), Device(server.port)
    a.send(sa("ANDROID-a", "Alpha")); b.send(sa("ANDROID-b", "Bravo"))
    time.sleep(0.4)
    a.send(marker("marker-1", "Bridge out") + chat("ANDROID-a", "Alpha", "earlier words") + sa("ANDROID-a", "Alpha", lat=48.5))
    time.sleep(0.4)
    late = Device(server.port)
    got = b"".join(late.read(1.0))
    # the newest own report of each device connected now, and the server itself as before
    assert b'<event version="2.0" uid="ANDROID-a"' in got and b'lat="48.5"' in got and b'lat="47.1" lon="8.1" hae="400" ce="5" le="5"/><detail><takv' in got and b'uid="ANDROID-b"' in got
    assert got.count(b'<event version="2.0" uid="ANDROID-a"') == 1 and b"meshfu-server-" in got
    # and nothing else: markers, shapes and chat are not kept by the stream
    assert b"Bridge out" not in got and b"earlier words" not in got
    # every event the newcomer was sent can be read by a TAK app: nothing before an XML declaration but the end of the event before it
    assert b"</event>\n<?xml" not in got and b"</event> <?xml" not in got
    for d in (b, late):
        d.read()
    # Alpha leaves: the others are told who, and a newcomer is not given Alpha
    a.close()
    told = b"".join(b.read(1.0))
    assert told.count(b"t-x-d-d") == 1 and b'<link relation="p-p" uid="ANDROID-a" type="a-f-G-U-C"/>' in told and b"__forcedelete" not in told
    last = Device(server.port)
    got = b"".join(last.read(1.0))
    assert b'<event version="2.0" uid="ANDROID-a"' not in got and b'<event version="2.0" uid="ANDROID-b"' in got
    assert [x["callsign"] for x in server.get("/api/tak", headers=H).json()["clients"] if x["callsign"]] == ["Bravo"]
    # a connection that never said who it is leaves without a word to the others
    for d in (b, late, last):
        d.read()
    quiet = Device(server.port); quiet.send(marker("mk-q", "From nobody")); time.sleep(0.3); quiet.close()
    assert b"t-x-d-d" not in b"".join(b.read(1.0))
    for d in (b, late, last):
        d.close()


def test_an_alert_is_repeated_to_every_device_and_is_an_incident_here(server):
    """A TAK app sends its alert once, with ten seconds to live: the server repeats it every three seconds until its
    cancel (so a device that connects later gets it too). Here it is also an incident: opened once for the device and
    the kind, resolved by the cancel; and resolving it here cancels it on the devices."""
    a, b = Device(server.port), Device(server.port)
    a.send(sa("ANDROID-a", "Alpha")); b.send(sa("ANDROID-b", "Bravo"))
    time.sleep(0.4)
    b.read()
    a.send(ALERT("ANDROID-a"))
    time.sleep(0.5)
    rows = [i for i in server.get("/api/incidents", headers=H).json() if i["radio_id"] == "tak"]
    assert len(rows) == 1 and rows[0]["state"] == "open" and rows[0]["severity"] == 0 and rows[0]["from_name"] == "Alpha" and rows[0]["from_id"] == "ANDROID-a"
    assert rows[0]["codes"] == "911 alert" and abs(rows[0]["lat"] - 47.1) < 1e-6 and not rows[0]["mine"] and not rows[0]["seen"]
    time.sleep(3.6)                                                                 # one repetition later
    got = b.read()
    alerts = [x for x in got if b"b-a-o-tbl" in x]
    assert len(alerts) >= 2 and all(b"911 Alert" in x and b'uid="ANDROID-a-9-1-1"' in x for x in alerts)
    assert alerts[-1] != alerts[0] and b'stale="2099' not in alerts[-1]              # repeated with a time of its own to live
    late = Device(server.port)
    assert b"911 Alert" in b"".join(late.read(4.0))                                  # a device that connects later is told too
    assert [i for i in server.get("/api/incidents", headers=H).json() if i["radio_id"] == "tak" and i["state"] == "open"][0]["id"] == rows[0]["id"]      # still one incident
    assert server.post("/api/incidents/%d/acknowledge" % rows[0]["id"], headers=H).status_code == 400
    # the cancel from the device: passed on once, no more repetitions, the incident resolved
    a.send(ALERT("ANDROID-a", "b-a-o-can", "x").replace(b'<emergency type="x">', b'<emergency cancel="true">'))
    time.sleep(0.6)
    assert b"b-a-o-can" in b"".join(b.read())
    time.sleep(3.5)
    assert not [x for x in b.read() if b"b-a-o-tbl" in x]
    rows = [i for i in server.get("/api/incidents", headers=H).json() if i["radio_id"] == "tak"]
    assert len(rows) == 1 and rows[0]["state"] == "resolved" and "cancelled" in rows[0]["note"]
    # another kind, resolved by an operator here: cancelled on the devices, and not repeated again
    a.send(ALERT("ANDROID-a", "b-a-o-pan", "Ring The Bell"))
    time.sleep(0.6)
    bell = [i for i in server.get("/api/incidents", headers=H).json() if i["radio_id"] == "tak" and i["state"] == "open"]
    assert len(bell) == 1 and bell[0]["codes"] == "Ring the bell" and bell[0]["severity"] == 1
    b.read()
    assert server.post("/api/incidents/%d/resolve" % bell[0]["id"], headers=H).status_code == 200
    time.sleep(0.6)
    got = b"".join(b.read())
    assert b"b-a-o-can" in got and b'uid="ANDROID-a-9-1-1"' in got and b'cancel="true"' in got
    time.sleep(3.5)
    assert not [x for x in b.read() if b"b-a-o-pan" in x]
    for d in (a, b, late):
        d.close()


def test_a_device_package_behind_a_link(server):
    """A phone scans a code and fetches its package with no sign-in: the link cannot be guessed, hands out the same
    package a few times within a quarter of an hour, and then nothing."""
    import io, zipfile
    server.put("/api/tak", json={"serve": {"tls": True}}, headers=H)
    assert server.post("/api/tak/package-link", json={"name": "bad/name"}, headers=H).status_code == 400
    assert server.post("/api/tak/package-link", json={"name": "Pixel"}).status_code == 401
    link = server.post("/api/tak/package-link", json={"name": "Pixel 8"}, headers=H).json()
    assert link["name"] == "Pixel 8" and "/tak/get/" in link["url"] and link["qr"].startswith("<?xml") or "<svg" in link["qr"]
    token = link["url"].rsplit("/", 1)[1]
    assert len(token) >= 30 and link["until"] > time.time() + 600
    first = server.get("/tak/get/" + token)                                         # no sign-in
    assert first.status_code == 200 and first.headers["content-type"] == "application/zip" and "meshfu-Pixel_8.zip" in first.headers["content-disposition"]
    names = zipfile.ZipFile(io.BytesIO(first.content)).namelist()
    assert "cert/Pixel_8.p12" in names and "cert/truststore.p12" in names
    assert server.get("/tak/get/" + token).content == first.content                # the same package again, not a second certificate
    assert server.get("/tak/get/" + "x" * 32).status_code == 404
    for _ in range(3):
        assert server.get("/tak/get/" + token).status_code == 200
    assert server.get("/tak/get/" + token).status_code == 404                      # used up
    tak = server.app.state.tak
    link = server.post("/api/tak/package-link", json={"name": "Tablet"}, headers=H).json()
    tak._links[link["url"].rsplit("/", 1)[1]]["until"] = time.time() - 1
    assert server.get("/tak/get/" + link["url"].rsplit("/", 1)[1]).status_code == 404   # too late
    server.put("/api/plugins/takdevices", json={"enabled": False}, headers=H)
    assert server.post("/api/tak/package-link", json={"name": "Pixel 8"}, headers=H).status_code == 404
    server.put("/api/plugins/takdevices", json={"enabled": True}, headers=H)
    server.put("/api/tak", json={"serve": {"tls": False}}, headers=H)


def test_a_plugins_own_line_on_the_chat_channel_is_not_said_to_the_devices(server):
    """The mesh channel tied to TAK's room may also carry lines one MeshFu plugin writes for another server's plugin
    ("MFT1 ..."). People's words are said to the devices; those lines are not."""
    tak = server.app.state.tak
    tak.conf["chat"] = {"mode": "both", "radio": "r1", "channel": 1}
    a = Device(server.port)
    a.send(sa("ANDROID-a", "Alpha")); time.sleep(0.4); a.read()
    for i, text in enumerate(("MFT1 I5;Pk3f7ab,Far,44.50000,-72.50000;", "at the hut")):
        tak._loop.call_soon_threadsafe(tak._on_event, "r1", "message", {"direction": "rx", "peer": None, "channel": 1, "text": text, "id": 900 + i, "from_id": "", "from_name": "Hiker"})
    time.sleep(0.6)
    got = b"".join(a.read())
    assert b"Hiker: at the hut" in got and b"MFT1" not in got
    a.close()


def test_a_plugin_is_told_the_longest_text_a_radio_carries(server):
    rid = server.post("/api/radios", json={"protocol": "demo", "conn": "x", "options": {"period": 3600}}, headers=H).json()["id"]
    for _ in range(100):
        if (server.app.state.host.get(rid).status or {}).get("state") == "connected":
            break
        time.sleep(0.1)
    row = server.app.state.phost.providers["radio_state"](rid)
    assert row["max_text"] == 200 and row["state"] == "connected"


def test_a_tak_packet_a_plugin_sends_obeys_dark_and_the_rate(server):
    """ctx.call(radio, "send_tak", ...) goes out over the air: refused while MeshFu is dark, and counted and limited like
    every automatic message, before the driver is asked."""
    import asyncio
    from meshfu.drivers.base import RadioError
    call = server.app.state.phost.providers["call"]
    radios = server.app.state.radios
    asked = []

    class Stand:
        async def call(self, method, **args):
            asked.append(method)
            return {"ok": True}
    was = server.app.state.host.get
    server.app.state.host.get = lambda rid: Stand() if rid == "r9" else was(rid)
    try:
        assert asyncio.run(call("r9", "send_tak", {"channel": 1})) == {"ok": True} and asked == ["send_tak"]
        radios.gate._sent["r9"].extend([time.time()] * radios.gate.per_minute)
        with pytest.raises(RadioError, match="Rate limit"):
            asyncio.run(call("r9", "send_tak", {"channel": 1}))
        radios.gate._sent["r9"].clear()
        server.post("/api/dark", json={"on": True}, headers=H)
        with pytest.raises(RadioError, match="dark"):
            asyncio.run(call("r9", "send_tak", {"channel": 1}))
        assert asked == ["send_tak"]                                   # the driver was asked once only
    finally:
        server.post("/api/dark", json={"on": False}, headers=H)
        server.app.state.host.get = was
