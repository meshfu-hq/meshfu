"""Message history (services/history.py): the three levels per contact and per channel, the window, lowering a level,
search, packet travel and export. For each level, nothing is kept beyond what it allows."""
import csv, io, json, time, zipfile

import pytest

from meshfu.core.store import STEPS, Store
from meshfu.services.history import History, conv_key

from test_services import H, client, wait  # noqa: F401  (the fixture)

NOW = float(int(time.time()))        # now: MeshFu stores no packet dated far ahead of its clock
OLD = NOW - 3 * 86400              # well past the window
NEW = NOW - 600                    # inside it


def rx(s, rid, text, t, channel=0, dm=False, frm="!0000aa01", name="Alpha", hops=0, packet_id=None, snr=4.5, rssi=-90, info=None, via="radio"):
    peer = frm if dm else None                 # a direct message's conversation is named by the other node
    s.record_packet(rid, {"t": t, "dir": "rx", "via": via, "src": frm, "dst": "^all" if peer is None else "!0000ffff", "channel": channel, "kind": "text",
                          "packet_id": packet_id, "hops": hops, "hop_limit": 3 - hops, "snr": snr, "rssi": rssi, "raw": b"words: " + text.encode(), "info": info,
                          "facts": [{"fact": "node", "node_id": frm, "long_name": name},
                                    {"fact": "message", "direction": "rx", "channel": None if peer else channel, "peer": peer, "from_id": frm, "from_name": name, "text": text}]})
    return s._one("SELECT * FROM messages ORDER BY id DESC LIMIT 1")


def tx(s, rid, text, t, channel=0, peer=None, packet_id=None):
    s.record_packet(rid, {"t": t, "dir": "tx", "src": "!0000ffff", "dst": peer or "^all", "channel": channel, "kind": "text", "packet_id": packet_id,
                          "facts": [{"fact": "message", "direction": "tx", "channel": None if peer else channel, "peer": peer, "from_id": "!0000ffff",
                                     "text": text, "packet_id": packet_id, "ack": "pending"}]})
    return s._one("SELECT * FROM messages ORDER BY id DESC LIMIT 1")


@pytest.fixture
def s():
    st = Store(":memory:")
    st.add_radio("meshtastic", "tcp:1", "Base")
    return st


def texts(s):
    return sorted(r["text"] for r in s._all("SELECT text FROM messages"))


def test_a_new_install_keeps_no_history_and_an_upgraded_one_keeps_it_all(tmp_path):
    h = History(Store(":memory:"))
    assert h.defaults(h.levels()) == {"contacts": "none", "channels": "none"}
    path = str(tmp_path / "old.db")
    old = Store(path)
    old.migrate(next(i for i, st in enumerate(STEPS) if "CREATE TABLE history_levels" in st[0]))     # as it was before history levels
    old.add_radio("meshtastic", "tcp:1")
    old._run("INSERT INTO messages (radio_id, t, direction, channel, text) VALUES ('mt1', 1, 'rx', 0, 'kept before')")
    old.migrate()
    h = History(old)
    assert h.defaults(h.levels()) == {"contacts": "full", "channels": "full"}
    assert h.prune(now=NOW)["messages"] == 0 and texts(old) == ["kept before"]


def test_no_history_keeps_messages_only_for_the_window(s):
    h = History(s)
    rx(s, "mt1", "old words", OLD)
    rx(s, "mt1", "new words", NEW)
    tx(s, "mt1", "my old reply", OLD, peer="!0000aa01")
    out = h.prune(now=NOW)
    assert out == {"messages": 2, "dated": 0, "days": 0}
    assert texts(s) == ["new words"]
    assert s._all("SELECT * FROM contact_days") == []
    # the packet's raw bytes held the words: gone with the message; its routing details stay in the packet log
    raw = [r["raw"] for r in s._all("SELECT raw FROM packets WHERE dir='rx' ORDER BY id")]
    assert raw[0] is None and raw[1] is not None


def test_contact_dates_keep_when_and_where_but_not_what(s):
    h = History(s)
    h.set_level("default", "", "contacts", "dates")
    rx(s, "mt1", "secret plan", OLD, dm=True)
    tx(s, "mt1", "agreed", OLD + 60, peer="!0000aa01")
    rx(s, "mt1", "fresh", NEW, dm=True)
    out = h.prune(now=NOW)
    assert out["messages"] == 2 and out["dated"] == 2
    assert texts(s) == ["fresh"]
    days = s._all("SELECT * FROM contact_days")
    assert len(days) == 1 and days[0]["conv"] == conv_key(None, "!0000aa01") and days[0]["sent"] == 1 and days[0]["received"] == 1
    assert "secret" not in json.dumps(days)
    shown = h.days("mt1", None, "!0000aa01")
    assert [d["day"] for d in shown][-1] == time.strftime("%Y-%m-%d", time.localtime(OLD)) and shown[0]["protocol"] == "meshtastic"
    # the channel is still at "none": nothing of it stays
    rx(s, "mt1", "channel chatter", OLD)
    h.prune(now=NOW)
    assert "channel chatter" not in texts(s) and len(s._all("SELECT * FROM contact_days")) == 1


def test_full_history_keeps_everything(s):
    h = History(s)
    h.set_level("channel", "mt1", 0, "full")
    rx(s, "mt1", "a year ago", NOW - 365 * 86400)
    assert h.prune(now=NOW)["messages"] == 0 and texts(s) == ["a year ago"]


def test_a_persons_level_covers_all_their_nodes_and_comes_first(s):
    h = History(s)
    s.add_radio("meshcore", "tcp:2", "Second")
    rx(s, "mt1", "on meshtastic", OLD, dm=True, frm="!0000aa01")
    rx(s, "mc1", "on meshcore", OLD, dm=True, frm="abcdef")
    rx(s, "mt1", "a stranger", OLD, dm=True, frm="!0000bb02")
    pid = s.add_person("Ann", nodes=[{"radio": "mt1", "node_id": "!0000aa01"}, {"radio": "mc1", "node_id": "abcdef"}])
    h.set_level("peer", "mt1", "!0000aa01", "none")             # the node's own level yields to the person's
    h.set_level("person", "", pid, "full")
    assert h.resolve("mt1", None, "!0000aa01")[:2] == ("full", "person")
    assert h.resolve("mt1", None, "!0000bb02")[:2] == ("none", "default")
    h.prune(now=NOW)
    assert texts(s) == ["on meshcore", "on meshtastic"]
    # taken back: the node's own level counts again
    h.set_level("person", "", pid, None)
    assert h.resolve("mt1", None, "!0000aa01")[:2] == ("none", "own")


def test_lowering_says_first_what_goes_then_removes_it_at_once(s):
    h = History(s)
    h.set_level("channel", "mt1", 0, "full")
    for i in range(3):
        rx(s, "mt1", "old %d" % i, OLD + i)
    rx(s, "mt1", "new", NEW)
    pre = h.set_level("channel", "mt1", 0, "dates", dry_run=True, now=NOW)
    assert pre == {"messages": 3, "dated": 3, "days": 0, "lowered": True}
    assert len(texts(s)) == 4 and h.resolve("mt1", 0)[0] == "full"          # a preview changes nothing
    assert h.set_level("channel", "mt1", 0, "dates", now=NOW)["dated"] == 3
    assert texts(s) == ["new"] and len(s._all("SELECT * FROM contact_days")) == 1
    # down to none: the contact dates go too
    assert h.set_level("channel", "mt1", 0, "none", dry_run=True, now=NOW) == {"messages": 0, "dated": 0, "days": 1, "lowered": True}
    h.set_level("channel", "mt1", 0, "none", now=NOW)
    assert s._all("SELECT * FROM contact_days") == [] and texts(s) == ["new"]
    # raising never brings anything back and removes nothing
    assert h.set_level("channel", "mt1", 0, "full", now=NOW) == {"messages": 0, "dated": 0, "days": 0, "lowered": False}


def test_bad_settings_are_refused(s):
    h = History(s)
    for args in (("default", "", "contacts", None), ("default", "", "other", "full"), ("channel", "mt1", "x", "full"), ("peer", "", "!a", "full"),
                 ("person", "", "ann", "full"), ("nobody", "", "1", "full"), ("channel", "mt1", 0, "most")):
        with pytest.raises(ValueError):
            h.set_level(*args)
    with pytest.raises(ValueError):
        h.set_keep_hours(0)
    with pytest.raises(ValueError):
        h.set_keep_hours(169)
    assert h.set_keep_hours(2) == 2 and h.keep_hours() == 2


def test_the_window_is_the_administrators_choice(s):
    h = History(s)
    rx(s, "mt1", "two hours ago", NOW - 7200)
    h.prune(now=NOW)
    assert texts(s) == ["two hours ago"]
    h.set_keep_hours(1)
    h.prune(now=NOW)
    assert texts(s) == []


def test_search_by_words_person_network_dates_and_route(s):
    h = History(s)
    s.add_radio("meshcore", "tcp:2", "Second")
    rx(s, "mt1", "water at the ford", NOW - 50, frm="!0000aa01", hops=0)
    rx(s, "mt1", "the ford is high", NOW - 40, frm="!0000bb02", hops=2, info={"relay_node": 0x7c})
    rx(s, "mt1", "over the internet", NOW - 30, frm="!0000bb02", via="mqtt")
    rx(s, "mc1", "ford crossing", NOW - 20, frm="abcdef", dm=True)
    pid = s.add_person("Bo", nodes=[{"radio": "mt1", "node_id": "!0000bb02"}])
    words = lambda rows: [r["text"] for r in rows]
    assert words(h.search("ford")) == ["ford crossing", "the ford is high", "water at the ford"]
    assert words(h.search("ford the")) == ["the ford is high", "water at the ford"]          # every word
    assert words(h.search("", person=pid)) == ["over the internet", "the ford is high"]
    assert words(h.search("ford", protocol="meshcore")) == ["ford crossing"]
    assert words(h.search("", since=NOW - 45, until=NOW - 25)) == ["over the internet", "the ford is high"]
    assert words(h.search("ford", route="direct", protocol="meshtastic")) == ["water at the ford"]
    assert words(h.search("", route="relayed")) == ["the ford is high"]
    assert words(h.search("", route="mqtt")) == ["over the internet"]
    assert words(h.search("", relay="!1234567c")) == ["the ford is high"]
    assert words(h.search("", radio="mt1", channel=0, direction="rx")) == ["over the internet", "the ford is high", "water at the ford"]
    assert words(h.search("50%")) == []                                                        # LIKE's own signs are plain letters


def test_packet_travel_of_a_received_message(s):
    s.add_radio("meshtastic", "tcp:9", "Second base")
    me = {"mt1": {"id": "!0000ffff", "name": "Base"}, "mt2": {"id": "!0000eeee", "name": "Second base"}}
    h = History(s, me_of=me.get, about_of=lambda rid: {"title": "Meshtastic", "preset": "LongFast"}, channel_title=lambda rid, ch: "LongFast")
    s.record_packet("mt1", {"t": NOW - 900, "dir": "rx", "src": "!0000aa01", "facts": [{"fact": "position", "node_id": "!0000aa01", "lat": 42.36, "lon": -71.06}]})
    s.record_packet("mt1", {"t": NOW - 900, "dir": "rx", "src": "!0000ffff", "facts": [{"fact": "position", "node_id": "!0000ffff", "lat": 42.40, "lon": -71.10}]})
    s.record_packet("mt1", {"t": NOW - 900, "dir": "rx", "src": "!0000cc7c", "facts": [{"fact": "node", "node_id": "!0000cc7c", "long_name": "Hilltop"},
                                                                                      {"fact": "position", "node_id": "!0000cc7c", "lat": 42.38, "lon": -71.08}]})
    s.record_packet("mt1", {"t": NOW - 800, "dir": "rx", "src": "!0000ffff", "facts": [{"fact": "metric", "node_id": "!0000ffff", "values": {"channelUtilization": 12.34}}]})
    m = rx(s, "mt1", "hello", NOW - 60, frm="!0000aa01", hops=1, packet_id=777, info={"relay_node": 0x7c})
    rx(s, "mt2", "hello", NOW - 59, frm="!0000aa01", hops=2, packet_id=777, snr=-3.0, rssi=-118)                # the second radio heard it too
    out = h.travel(m["id"])
    assert out["network"] == {"protocol": "meshtastic", "title": "Meshtastic", "radio": "Base", "channel": "LongFast", "settings": {"preset": "LongFast"}}
    assert out["sender"]["name"] == "Alpha" and out["sender"]["position"]["lat"] == 42.36
    assert [x["radio"] for x in out["heard"]] == ["Base", "Second base"]
    first = out["heard"][0]
    assert (first["snr"], first["rssi"], first["hops"], first["hop_start"]) == (4.5, -90, 1, 3)
    assert first["relay"]["byte"] == "7c" and [n["name"] for n in first["relay"]["nodes"]] == ["Hilltop"]
    assert first["busy"]["utilization"] == 12.3 and first["km"] == pytest.approx(5.6, abs=0.2)
    assert [p["kind"] for p in out["points"]] == ["sender", "hop", "radio"]
    assert h.travel(999999) is None


def test_packet_travel_follows_a_reported_path_and_a_delivery(s):
    h = History(s, me_of=lambda rid: {"id": "!0000ffff"})
    for nid, name in (("!0000d001", "Ridge"), ("!0000d002", "Valley")):
        s.record_packet("mt1", {"t": NOW - 900, "dir": "rx", "src": nid, "facts": [{"fact": "node", "node_id": nid, "long_name": name},
                                                                                     {"fact": "position", "node_id": nid, "lat": 42.0, "lon": -71.0}]})
    m = rx(s, "mt1", "via the hills", NOW - 60, hops=2, packet_id=5, info={"path": ["0000d001", "!0000d002"]})
    out = h.travel(m["id"])
    assert [[n["name"] for n in p["nodes"]] for p in out["path"]] == [["Ridge"], ["Valley"]]
    sent = tx(s, "mt1", "thanks", NOW - 30, peer="!0000aa01", packet_id=900)
    s.record_packet("mt1", {"t": NOW - 25.5, "dir": "rx", "src": "!0000aa01", "kind": "routing", "facts": [{"fact": "ack", "packet_id": 900, "ack": "delivered"}]})
    d = h.travel(sent["id"])["delivery"]
    assert d["ack"] == "delivered" and d["seconds"] == 4.5


def test_export_one_csv_per_conversation_with_travel_and_the_dates(s):
    h = History(s, channel_title=lambda rid, ch: "LongFast" if ch == 0 else "")
    h.set_level("default", "", "contacts", "dates")
    rx(s, "mt1", "=SUM(A1)", NOW - 60, hops=1, info={"relay_node": 0x7c})
    rx(s, "mt1", "on two", NOW - 50, channel=2)
    rx(s, "mt1", "direct one", NOW - 40, dm=True)
    rx(s, "mt1", "gone to dates", OLD, dm=True, frm="!0000bb02", name="Bo")
    h.prune(now=NOW)
    z = zipfile.ZipFile(io.BytesIO(h.export_zip()))
    names = sorted(z.namelist())
    assert names == ["Base - Alpha (!0000aa01).csv", "Base - channel 0 LongFast.csv", "Base - channel 2.csv", "contact dates.csv"]
    rows = list(csv.DictReader(io.StringIO(z.read("Base - channel 0 LongFast.csv").decode("utf-8-sig"))))
    assert rows[0]["text"] == "'=SUM(A1)" and rows[0]["last relay"] == "7c" and rows[0]["rssi (dBm)"] == "-90.0" and rows[0]["network"] == "meshtastic"
    dates = list(csv.DictReader(io.StringIO(z.read("contact dates.csv").decode("utf-8-sig"))))
    assert [d["conversation"] for d in dates] == ["Alpha (!0000aa01)", "channel 2", "channel 0 LongFast", "Bo (!0000bb02)"]
    assert "gone to dates" not in json.dumps(dates)
    j = h.export_json(since=NOW - 55)
    assert [c["title"] for c in j["conversations"]] == ["channel 2", "Alpha (!0000aa01)"] and j["conversations"][1]["history"] == "dates"


def test_removing_a_radio_takes_its_history_settings_and_dates(s):
    h = History(s)
    h.set_level("default", "", "channels", "dates")
    h.set_level("channel", "mt1", 1, "full")
    rx(s, "mt1", "old", OLD)
    h.prune(now=NOW)
    s.remove_radio("mt1")
    assert s._all("SELECT * FROM contact_days") == [] and [r["scope"] for r in s._all("SELECT scope FROM history_levels")] == ["default"]


# ---- through the API

def test_the_history_routes(client):
    c = client
    rid = c.post("/api/radios", json={"protocol": "demo", "conn": "h1", "options": {"period": 3600}}, headers=H).json()["id"]
    wait(lambda: next(r for r in c.get("/api/radios", headers=H).json() if r["id"] == rid)["status"]["state"] == "connected")
    store = c.app.state.store
    wait(lambda: store._one("SELECT COUNT(*) AS n FROM nodes WHERE radio_id=?", (rid,))["n"] >= 2)
    store.record_packet(rid, {"t": time.time() - 30, "dir": "rx", "src": "!demo0001", "channel": 0, "kind": "text", "packet_id": 4242, "hops": 1, "hop_limit": 2,
                              "snr": 2.0, "rssi": -100, "info": {"path": ["!demo0002"]},
                              "facts": [{"fact": "message", "direction": "rx", "channel": 0, "from_id": "!demo0001", "text": "meet at the bridge"}]})
    store.record_packet(rid, {"t": time.time() - 5 * 86400, "dir": "rx", "src": "!demo0001", "channel": 0, "kind": "text",
                              "facts": [{"fact": "message", "direction": "rx", "channel": 0, "from_id": "!demo0001", "text": "last week"}]})
    ov = c.get("/api/history", headers=H).json()
    assert ov["defaults"] == {"contacts": "none", "channels": "none"} and ov["keep_hours"] == 24
    row = next(r for r in ov["conversations"] if r["radio_id"] == rid and r["channel"] == 0)
    assert row["level"] == "none" and row["source"] == "default" and row["messages"] >= 2
    of = c.get("/api/history/of?radio=%s&channel=0" % rid, headers=H).json()
    assert of["level"] == "none" and of["keep_hours"] == 24 and of["days"]
    # search
    found = c.get("/api/search?q=bridge&network=demo", headers=H).json()
    assert [m["text"] for m in found] == ["meet at the bridge"]
    assert c.get("/api/search", headers=H).json() == []
    # travel
    tr = c.get("/api/messages/%d/travel" % found[0]["id"], headers=H).json()
    assert tr["heard"][0]["rssi"] == -100 and tr["path"][0]["nodes"][0]["node_id"] == "!demo0002"
    assert c.get("/api/messages/99999999/travel", headers=H).status_code == 404
    # lowering: preview, then the change; the old message goes, the new one stays for the window
    body = {"scope": "channel", "radio": rid, "channel": 0, "level": "full"}
    assert c.put("/api/history/level", json=body, headers=H).json()["lowered"] is False
    pre = c.post("/api/history/preview", json=dict(body, level="dates"), headers=H).json()
    assert pre["messages"] == 1 and pre["dated"] == 1 and pre["lowered"]
    assert c.put("/api/history/level", json=dict(body, level="dates"), headers=H).json()["dated"] == 1
    assert [m["text"] for m in c.get("/api/search?q=last", headers=H).json()] == []
    assert any(a["what"] == "history level set" for a in store.audit_list())
    assert c.put("/api/history/level", json=dict(body, level="most"), headers=H).status_code == 400
    assert c.put("/api/history/level", json={"scope": "channel", "radio": rid, "level": "full"}, headers=H).status_code == 400
    assert c.put("/api/history/settings", json={"keep_hours": 500}, headers=H).status_code == 400
    assert c.put("/api/history/settings", json={"keep_hours": 6}, headers=H).json()["keep_hours"] == 6
    # export
    z = c.get("/api/history/export?format=zip", headers=H)
    assert z.status_code == 200 and z.headers["content-type"] == "application/zip"
    assert "contact dates.csv" in zipfile.ZipFile(io.BytesIO(z.content)).namelist()
    j = c.get("/api/history/export?format=json&radio=%s" % rid, headers=H).json()
    assert j["meshfu"] == "history" and any(m["text"] == "meet at the bridge" for cv in j["conversations"] for m in cv["messages"])
    assert c.get("/api/history/export?format=xls", headers=H).status_code == 400


# ---- import: a history file brought back
def test_a_history_file_restores_a_channel_and_a_contact(s):
    """What "History as JSON" wrote can be read back: a channel's or a contact's messages restored into the radio they
    came from, or into another radio of the same network when that one is gone, with their own times and marks.
    Reading the same file twice adds nothing, and a file that is not MeshFu's is refused in plain words."""
    h = History(s, channel_title=lambda rid, ch: "LongFast" if ch == 0 else "")
    h.set_level("default", "", "channels", "full")
    h.set_level("default", "", "contacts", "full")
    rx(s, "mt1", "on the channel", NOW - 300, hops=2)
    tx(s, "mt1", "an answer", NOW - 290)
    rx(s, "mt1", "direct one", NOW - 200, dm=True)
    rx(s, "mt1", "direct two", NOW - 100, dm=True)
    doc = json.loads(json.dumps(h.export_json(), default=str))
    pre = h.import_preview(doc)
    assert [(c["title"], c["messages"], c["here"], c["to"]) for c in pre["conversations"]] == [("channel 0 LongFast", 2, 2, "mt1"), ("Alpha (!0000aa01)", 2, 2, "mt1")]
    assert h.import_apply(doc, [{"key": 0, "to": "mt1"}, {"key": 1, "to": "mt1"}]) == {"restored": 0, "skipped": 4, "conversations": 2, "radios": ["mt1"]}

    # the contact's conversation lost, then restored
    s._run("DELETE FROM messages WHERE peer IS NOT NULL")
    pre = h.import_preview(doc)
    assert [(c["messages"], c["here"]) for c in pre["conversations"]] == [(2, 2), (2, 0)]
    out = h.import_apply(doc, [{"key": 1, "to": "mt1"}])
    assert (out["restored"], out["skipped"], out["conversations"]) == (2, 0, 1)
    back = s._all("SELECT * FROM messages WHERE peer IS NOT NULL ORDER BY t")
    assert [(m["text"], m["t"], m["direction"], m["from_id"], m["seen"]) for m in back] == [("direct one", NOW - 200, "rx", "!0000aa01", 1), ("direct two", NOW - 100, "rx", "!0000aa01", 1)]
    assert h.import_apply(doc, [{"key": 1, "to": "mt1"}])["restored"] == 0          # the same file again: nothing twice

    # the radio it came from is gone: restored into another of the same network, never into one of another
    other = s.add_radio("meshtastic", "tcp:2", "Second")["id"]
    lora = s.add_radio("meshcore", "tcp:3", "Core")["id"]
    s.remove_radio("mt1")
    pre = h.import_preview(doc)
    assert [t["id"] for t in pre["conversations"][0]["targets"]] == [other] and pre["conversations"][0]["to"] == other and pre["conversations"][0]["here"] == 0
    with pytest.raises(ValueError):
        h.import_apply(doc, [{"key": 0, "to": lora}])
    assert h.import_apply(doc, [{"key": 0, "to": other}])["restored"] == 2
    got = s._all("SELECT text, hops, ack, direction FROM messages WHERE radio_id=? AND peer IS NULL ORDER BY t", (other,))
    assert [(m["text"], m["direction"]) for m in got] == [("on the channel", "rx"), ("an answer", "tx")] and got[0]["hops"] == 2

    for bad in ({}, {"meshfu": "contacts"}, {"meshfu": "history", "conversations": "x"}, []):
        with pytest.raises(ValueError):
            h.import_preview(bad)
    with pytest.raises(ValueError):
        h.import_apply(doc, [{"key": 99, "to": other}])


def test_the_history_import_routes(client):
    c = client
    rid = c.post("/api/radios", json={"protocol": "demo", "conn": "hi1", "options": {"period": 3600}}, headers=H).json()["id"]
    wait(lambda: next(r for r in c.get("/api/radios", headers=H).json() if r["id"] == rid)["status"]["state"] == "connected")
    c.put("/api/history/level", json={"scope": "default", "key": "channels", "level": "full"}, headers=H)
    c.post("/api/radios/%s/call" % rid, json={"method": "hear", "args": {"text": "keep this", "channel": 0}}, headers=H)
    wait(lambda: any(m["text"] == "keep this" for m in c.get("/api/radios/%s/messages?channel=0" % rid, headers=H).json()))
    raw = c.get("/api/history/export?format=json", headers=H).content
    c.app.state.store._run("DELETE FROM messages")
    pre = c.post("/api/history/import/preview", content=raw, headers=H).json()
    row = next(r for r in pre["conversations"] if r["channel"] == 0)
    assert row["here"] == 0 and row["messages"] >= 1 and row["to"] == rid
    assert c.post("/api/history/import", content=raw, headers=H).status_code == 400                    # nothing chosen
    out = c.post("/api/history/import?picks=%d:%s" % (row["key"], rid), content=raw, headers=H).json()
    assert out["restored"] == row["messages"] and any(m["text"] == "keep this" for m in c.get("/api/radios/%s/messages?channel=0" % rid, headers=H).json())
    assert c.post("/api/history/import/preview", content=b"not json", headers=H).status_code == 400
    assert any(a["what"] == "history restored" for a in c.app.state.store.audit_list())


def test_a_restored_message_that_waited_for_a_key_is_not_sent_again(client):
    import json as _json
    c = client
    rid = c.post("/api/radios", json={"protocol": "demo", "conn": "hi2", "options": {"period": 3600}}, headers=H).json()["id"]
    wait(lambda: next(r for r in c.get("/api/radios", headers=H).json() if r["id"] == rid)["status"]["state"] == "connected")
    c.put("/api/history/level", json={"scope": "default", "key": "channels", "level": "full"}, headers=H)
    c.post("/api/radios/%s/call" % rid, json={"method": "hear", "args": {"text": "kept back", "channel": 0}}, headers=H)
    wait(lambda: any(m["text"] == "kept back" for m in c.get("/api/radios/%s/messages?channel=0" % rid, headers=H).json()))
    doc = _json.loads(c.get("/api/history/export?format=json", headers=H).content)

    def mark(x):
        if isinstance(x, dict):
            if x.get("text") == "kept back":
                x.update(direction="tx", ack="waiting: its key")
            for v in x.values():
                mark(v)
        elif isinstance(x, list):
            for v in x:
                mark(v)
    mark(doc)
    raw = _json.dumps(doc).encode()
    c.app.state.store._run("DELETE FROM messages")
    row = next(r for r in c.post("/api/history/import/preview", content=raw, headers=H).json()["conversations"] if r["channel"] == 0)
    c.post("/api/history/import?picks=%d:%s" % (row["key"], rid), content=raw, headers=H)
    (m,) = [m for m in c.get("/api/radios/%s/messages?channel=0" % rid, headers=H).json() if m["text"] == "kept back"]
    assert m["ack"] == "failed: KEY_NOT_RECEIVED" and not c.app.state.store.waiting_messages()
