"""Who can hear me? and My mesh (services/hearme.py): the test goes as a drill, to each friend or on a channel; an
open channel needs a yes; friends count as heard by their radio's answer or a reply; distances; My mesh figures."""
import asyncio, time

import pytest

from meshfu.core.store import Store
from meshfu.services.hearme import DRILL, MAX_FRIENDS, HearMe, NeedsConfirm
from meshfu.services.history import History

from test_history import rx
from test_services import H, client, wait  # noqa: F401  (the fixture)

ME = "!0000ffff"


def place(s, rid, node, lat, lon, name, t=None):
    s.record_packet(rid, {"t": t or time.time() - 60, "dir": "rx", "src": node, "dst": "^all", "kind": "position",
                          "facts": [{"fact": "node", "node_id": node, "long_name": name}, {"fact": "position", "node_id": node, "lat": lat, "lon": lon}]})


class Radios:
    """Sends by recording, as the real radios do; acks come later with ack()."""
    def __init__(self, s):
        self.s, self.sent, self.n = s, [], 0

    async def send_text(self, radio_id, text, channel=0, peer=None, **kw):
        if peer == "!dead":
            raise RuntimeError("The radio could not send it.")
        self.n += 1
        pid = str(9000 + self.n)
        self.s.record_packet(radio_id, {"t": time.time(), "dir": "tx", "src": ME, "dst": peer or "^all", "channel": channel, "kind": "text", "packet_id": pid,
                                        "facts": [{"fact": "message", "direction": "tx", "channel": None if peer else channel, "peer": peer, "from_id": ME,
                                                   "text": text, "packet_id": pid, "ack": "pending"}]})
        self.sent.append((text, channel, peer, pid))
        return self.s._one("SELECT * FROM messages ORDER BY id DESC LIMIT 1")

    def ack(self, radio_id, pid, ack="delivered"):
        self.s.record_packet(radio_id, {"t": time.time(), "dir": "rx", "kind": "routing", "nolog": True, "facts": [{"fact": "ack", "packet_id": pid, "ack": ack}]})


@pytest.fixture
def world():
    s = Store(":memory:")
    rid = s.add_radio("meshtastic", "tcp:1", "Base")["id"]
    place(s, rid, ME, 44.20, -72.50, "Home base")
    place(s, rid, "!0000aa01", 44.20, -72.45, "Alex radio")      # about 4 km east
    place(s, rid, "!0000bb02", 44.30, -72.50, "Sam radio")       # about 11 km north
    place(s, rid, "!0000cc03", 44.21, -72.50, "Stranger")        # not a contact
    alex = s.add_person("Alex", nodes=[{"radio": rid, "node_id": "!0000aa01"}])
    s.add_person("Sam", nodes=[{"radio": rid, "node_id": "!0000bb02"}])
    radios = Radios(s)
    h = History(s, me_of=lambda r: {"id": ME, "name": "Home base"})
    chans = [{"index": 0, "name": "", "private": False}, {"index": 1, "name": "Family", "private": True}]
    hm = HearMe(s, radios, h, me_of=lambda r: {"id": ME, "name": "Home base"}, channels=lambda r: chans)
    hm.gap = 0
    return s, rid, radios, hm, alex


def test_friends_are_contacts_radios_on_this_network_with_distances(world):
    s, rid, radios, hm, alex = world
    f = hm.friends(rid)
    assert [x["name"] for x in f] == ["Alex", "Sam"]
    assert 3.5 < f[0]["km"] < 4.5 and 10.5 < f[1]["km"] < 11.6


def test_a_test_to_each_friend_is_a_drill_and_counts_answers_and_replies(world):
    s, rid, radios, hm, alex = world
    out = asyncio.run(hm.start(rid))
    assert [p for _, _, p, _ in radios.sent] == ["!0000aa01", "!0000bb02"]
    assert all(text == DRILL % "Home base" and text.startswith("DRILL:") for text, _, _, _ in radios.sent)
    assert out["of"] == 2 and out["heard"] == 0 and out["waiting"] == 2 and not out["done"]
    radios.ack(rid, radios.sent[0][3])                                     # Alex's radio answered the message
    rx(s, rid, "got it", time.time() + 1, dm=True, frm="!0000bb02", name="Sam radio", hops=2)
    r = hm.result(out["id"])
    by = {x["name"]: x for x in r["friends"]}
    assert by["Alex"]["state"] == "heard" and by["Alex"]["seconds"] is not None
    assert by["Sam"]["state"] == "heard" and by["Sam"]["hops"] == 2
    assert r["heard"] == 2 and r["of"] == 2 and 10.5 < r["furthest_km"] < 11.6 and r["done"]


def test_unanswered_friends_are_not_heard_after_the_wait_and_failures_are_said(world):
    s, rid, radios, hm, alex = world
    out = asyncio.run(hm.start(rid, nodes=["!0000aa01", "!dead"]))
    by = {x["node_id"]: x for x in out["friends"]}
    assert by["!dead"]["state"] == "not sent" and "could not send" in by["!dead"]["error"]
    later = hm.result(out["id"], now=time.time() + 10 * 60)
    assert {x["node_id"]: x["state"] for x in later["friends"]} == {"!0000aa01": "not heard", "!dead": "not sent"}
    assert later["heard"] == 0 and later["furthest_km"] is None


def test_an_open_channel_needs_a_yes_and_a_private_one_does_not(world):
    s, rid, radios, hm, alex = world
    with pytest.raises(NeedsConfirm, match="open channel"):
        asyncio.run(hm.start(rid, how="channel", channel=0))
    assert radios.sent == []
    out = asyncio.run(hm.start(rid, how="channel", channel=1))
    assert radios.sent[-1][1] == 1 and radios.sent[-1][2] is None and out["of"] == 2 and out["waiting"] == 2
    rx(s, rid, "here", time.time() + 1, channel=1, frm="!0000aa01", name="Alex radio")
    rx(s, rid, "me too", time.time() + 1, channel=1, frm="!0000cc03", name="Stranger")      # not a friend: not counted
    r = hm.result(out["id"])
    assert r["heard"] == 1 and r["of"] == 2 and r["passed_on"] is False
    radios.ack(rid, radios.sent[-1][3], "sent")                            # another radio was heard repeating it
    assert hm.result(out["id"])["passed_on"] is True
    asyncio.run(hm.start(rid, how="channel", channel=0, open_ok=True))
    assert radios.sent[-1][1] == 0


def test_limits_and_nothing_to_send_to(world):
    s, rid, radios, hm, alex = world
    with pytest.raises(ValueError, match="At most"):
        asyncio.run(hm.start(rid, nodes=["!%08x" % i for i in range(MAX_FRIENDS + 1)]))
    s._run("UPDATE nodes SET person_id=NULL")
    with pytest.raises(ValueError, match="No friends"):
        asyncio.run(hm.start(rid))
    with pytest.raises(ValueError, match="channel is not on the radio"):
        asyncio.run(hm.start(rid, how="channel", channel=5))
    assert radios.sent == []


def test_my_mesh_figures(world):
    s, rid, radios, hm, alex = world
    day = time.mktime(time.strptime("2026-11-03 12:00", "%Y-%m-%d %H:%M"))
    for i in range(3):
        rx(s, rid, "hi %d" % i, day + i, dm=True, frm="!0000aa01", name="Alex radio")
    rx(s, rid, "far away", day + 10, frm="!0000bb02", name="Sam radio")
    rx(s, rid, "next day", day + 86400, frm="!0000cc03", name="Stranger")
    asyncio.run(radios.send_text(rid, "out", channel=0))
    s._run("INSERT INTO contact_days (radio_id, conv, day, first, last, sent, received) VALUES (?,?,?,?,?,?,?)", (rid, "c:0", "2026-10-01", day, day, 9, 9))
    m = hm.my_mesh()
    assert m["sent"] == 1 and m["received"] == 5 and m["nodes"] == 3
    assert m["most"]["name"] == "Alex" and m["most"]["n"] == 3 and m["most"]["contact"]
    assert m["busiest"] == {"day": "2026-10-01", "messages": 18}            # the dates kept count too
    assert m["furthest"]["name"] == "Sam" and 10.5 < m["furthest"]["km"] < 11.6            # the contact's name
    recent = hm.my_mesh(days=1)
    assert recent["received"] == 0 and recent["sent"] == 1 and recent["most"] is None


def test_the_routes(client):
    rid = client.post("/api/radios", json={"protocol": "demo", "conn": "x", "options": {"period": 3600}}, headers=H).json()["id"]
    wait(lambda: client.get("/api/radios", headers=H).json()[0]["status"]["state"] == "connected")
    assert client.get("/api/hearme/friends?radio=" + rid, headers=H).json() == []
    r = client.post("/api/hearme", json={"radio": rid}, headers=H)
    assert r.status_code == 400 and "No friends" in r.json()["detail"]
    chans = client.get("/api/radios/%s/channels" % rid, headers=H).json()
    open_ = next(c["index"] for c in chans if not c.get("private"))
    r = client.post("/api/hearme", json={"radio": rid, "how": "channel", "channel": open_}, headers=H)
    assert r.status_code == 409 and r.json()["code"] == "open_channel"
    r = client.post("/api/hearme", json={"radio": rid, "how": "channel", "channel": open_, "open_ok": True}, headers=H)
    assert r.status_code == 200, r.text
    tid = r.json()["id"]
    assert client.get("/api/hearme/tests/" + tid, headers=H).json()["how"] == "channel"
    assert client.get("/api/hearme/tests", headers=H).json()[0]["id"] == tid
    assert any(m["text"].startswith("DRILL: Who can hear me?") for m in client.get("/api/radios/%s/messages?channel=%d" % (rid, open_), headers=H).json())
    assert client.get("/api/hearme/tests/nope", headers=H).status_code == 404
    m = client.get("/api/mymesh?days=30", headers=H).json()
    assert {"sent", "received", "nodes", "busiest", "most", "furthest"} <= set(m)
