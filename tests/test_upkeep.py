import io, json, time, zipfile

import pytest
from fastapi.testclient import TestClient
from meshfu.api.app import create_app
from meshfu.config import Config

H = {"Authorization": "Bearer tok"}


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(Config(data_dir=str(tmp_path), demo=True, token="tok"))) as c:
        yield c


def heard(c, src, text=None, t=None, radio="dm1", name=None):
    facts = [{"fact": "node", "node_id": src, **({"long_name": name} if name else {})}]
    if text:
        facts.append({"fact": "message", "direction": "rx", "channel": 0, "peer": None, "from_id": src, "from_name": name or src, "text": text})
    c.app.state.radios.record(radio, {"t": t or time.time(), "dir": "rx", "src": src, "dst": "^all", "channel": 0, "kind": "text", "facts": facts})


def radio(c, conn="x", **options):
    return c.post("/api/radios", json={"protocol": "demo", "conn": conn, "options": dict({"period": 3600}, **options)}, headers=H).json()["id"]


def test_kinds_of_radio_are_switched_on_one_by_one(client):
    kinds = {k["id"]: k for k in client.get("/api/kinds", headers=H).json()}
    assert {k for k, v in kinds.items() if v["on"]} == {"meshtastic", "demo"}                    # what a new install starts with
    assert len(client.get("/api/config").json()["protocols"]) == len(kinds)                    # every kind is offered, on or not
    r = client.post("/api/radios", json={"protocol": "meshcom", "conn": "meshcom:udp:1"}, headers=H)
    assert r.status_code == 409 and "not enabled" in r.json()["detail"]
    assert {k["id"]: k["on"] for k in client.post("/api/kinds/meshcom", json={}, headers=H).json()}["meshcom"]
    assert client.post("/api/kinds/reticulum", json={}, headers=H).status_code == 400          # its conditions come first
    assert not {k["id"]: k["on"] for k in client.get("/api/kinds", headers=H).json()}["reticulum"]
    on = {k["id"]: k for k in client.post("/api/kinds/reticulum", json={"accept": True}, headers=H).json()}
    assert on["reticulum"]["on"] and "harm to human beings" in on["reticulum"]["accept"]
    assert any("conditions of use accepted" in a["detail"] for a in client.get("/api/audit", headers=H).json())
    rid = radio(client)
    off = {k["id"]: k for k in client.delete("/api/kinds/demo", headers=H).json()}
    assert not off["demo"]["on"] and off["demo"]["radios"] == 1
    assert client.post("/api/radios", json={"protocol": "demo", "conn": "y"}, headers=H).status_code == 409
    assert client.post("/api/radios/%s/connect" % rid, headers=H).status_code == 409
    client.post("/api/kinds/demo", json={}, headers=H)
    assert client.post("/api/radios/%s/connect" % rid, headers=H).status_code == 200
    assert client.post("/api/kinds/nope", json={}, headers=H).status_code == 404 and client.post("/api/kinds/aprs", json={}).status_code == 401


def test_an_older_install_keeps_the_kinds_it_uses(tmp_path):
    cfg = Config(data_dir=str(tmp_path), demo=True, token="tok")
    with TestClient(create_app(cfg)) as c:
        c.post("/api/kinds/meshcom", json={}, headers=H)
        c.post("/api/radios", json={"protocol": "meshcom", "conn": "meshcom:udp:1"}, headers=H)
        conf = c.app.state.store.pref("upkeep")
        c.app.state.store.set_pref("upkeep", dict(conf, protocols_on=None))                      # as left by a version before the switches
    with TestClient(create_app(cfg)) as c:
        on = {k["id"] for k in c.get("/api/kinds", headers=H).json() if k["on"]}
        assert on == {"meshtastic", "demo", "meshcom"}


def test_blocked_node_is_not_kept(client):
    rid = radio(client)
    client.put("/api/upkeep", json={"blocked": ["%s|!bad" % rid]}, headers=H)
    heard(client, "!bad", "spam")
    heard(client, "!good", "hello")
    texts = [m["text"] for m in client.get("/api/radios/%s/messages?channel=0" % rid, headers=H).json()]
    assert "hello" in texts and "spam" not in texts
    assert any(n["node_id"] == "!bad" for n in client.get("/api/radios/%s/nodes" % rid, headers=H).json())      # it is still on the node list


def test_retention(client):
    rid, up, now = radio(client), client.app.state.upkeep, time.time()
    heard(client, "!old", t=now - 40 * 86400, name="Old")
    heard(client, "!kept", t=now - 40 * 86400, name="Saved")
    heard(client, "!anon", t=now - 5 * 86400)
    heard(client, "!new", "one", name="New")
    heard(client, "!new", "two")
    client.app.state.store.edit_node(rid, "!kept", nickname="mine")
    client.put("/api/upkeep", json={"retention": {"unnamed_days": 3, "unheard_days": 30, "max_messages": 1}}, headers=H)
    assert up.conf["retention"]["max_messages"] == 50                                    # too low a limit is raised
    up.conf["retention"]["max_messages"] = 1
    dry = client.post("/api/upkeep/tidy", json={"dry_run": True}, headers=H).json()
    assert (dry["unnamed"], dry["unheard"], dry["messages"]) == (1, 1, 1)
    assert len(client.get("/api/radios/%s/nodes" % rid, headers=H).json()) >= 4
    client.post("/api/upkeep/tidy", json={}, headers=H)
    ids = {n["node_id"] for n in client.get("/api/radios/%s/nodes" % rid, headers=H).json()}
    assert "!kept" in ids and "!new" in ids and "!old" not in ids and "!anon" not in ids
    assert [m["text"] for m in client.get("/api/radios/%s/messages?channel=0" % rid, headers=H).json()] == ["two"]


def test_alerts(client):
    rid, up, now = radio(client), client.app.state.upkeep, time.time()
    heard(client, "!ours", t=now - 8 * 3600, name="Ours")
    client.app.state.store.edit_node(rid, "!ours", owned=1)
    client.put("/api/upkeep", json={"alerts": {"silence_on": True, "silence_hours": 6, "link_on": True, "link_minutes": 5, "callsigns": ["dl1abc"]}}, headers=H)
    client.app.state.host.get(rid).status["state"] = "error"
    up.watch(now)
    up.watch(now + 400)
    up.watch(now + 800)
    kinds = [a["kind"] for a in client.get("/api/upkeep/alerts", headers=H).json()]
    assert kinds.count("link") == 1 and kinds.count("silence") == 1                      # each said once
    client.app.state.host.get(rid).status["state"] = "connected"
    up.watch(now + 900)
    client.app.state.host.get(rid).status["state"] = "error"
    up.watch(now + 1000)
    up.watch(now + 1400)
    assert [a["kind"] for a in up.alerts].count("link") == 2                             # and again after it had recovered
    heard(client, "DL1ABC-12", name="DL1ABC-12")
    heard(client, "DL9XYZ-1", name="DL9XYZ-1")
    calls = [a for a in up.alerts if a["kind"] == "callsign"]
    assert len(calls) == 1 and calls[0]["node_id"] == "DL1ABC-12"


class FakeProc:
    def __init__(self):
        self.status, self.about, self.calls, self.restarts = {"state": "connected"}, {"actions": [["advert", "Send advert"], ["advert_flood", "Flood"]]}, [], 0

    async def call(self, method, **args):
        self.calls.append((method, args))


def test_advert_schedule(client):
    import asyncio
    rid, up = radio(client), client.app.state.upkeep
    v = client.put("/api/upkeep", json={"advert": {rid: {"name": "advert_flood", "every_h": 1}, "nope": {"name": "advert", "every_h": 2}}}, headers=H).json()
    assert v["advert"] == {rid: {"name": "advert_flood", "every_h": 6}}                 # a flood advert no more often than every 6 hours
    fake, real = FakeProc(), client.app.state.host.get
    client.app.state.host.get = lambda r: fake if r == rid else real(r)
    try:
        now = time.time()
        asyncio.run(up.adverts(now + 60))
        assert fake.calls == []                                                          # never at once
        asyncio.run(up.adverts(now + 6 * 3600 + 5))
        asyncio.run(up.adverts(now + 6 * 3600 + 65))
        assert fake.calls == [("action", {"name": "advert_flood"})]
    finally:
        client.app.state.host.get = real


def test_mecp_blocked_and_log(client):
    rid = radio(client)
    client.put("/api/upkeep", json={"mecp": {"blocked": ["%s|!prank" % rid], "ic": True, "repeat_s": 5}}, headers=H)
    heard(client, "!prank", "MECP/0/M01 help")
    heard(client, "!real", "MECP/1/M01 help")
    rows = client.get("/api/incidents", headers=H).json()
    assert [r["from_id"] for r in rows] == ["!real"]
    csv = client.get("/api/incidents.csv", headers=H).text
    assert "!real" in csv and "!prank" not in csv
    pub = client.app.state.upkeep.public()
    assert pub["mecp"] == {"buttons": True, "ic": True, "repeat_s": 15}


def test_export_merge_snapshot_clear(client, tmp_path):
    rid = radio(client)
    heard(client, "!a", "first", name="Alpha")
    client.app.state.store.edit_node(rid, "!a", notes="tower")
    data = client.get("/api/upkeep/export", headers=H).json()
    assert data["meshfu_export"] == 1 and any(m["text"] == "first" for m in data["messages"])
    assert client.post("/api/upkeep/clear", json={"what": "messages"}, headers=H).status_code == 400          # not without the typed word
    assert client.post("/api/upkeep/clear", json={"what": "nodes", "confirm": "DELETE"}, headers=H).json()["rows"] >= 1
    client.post("/api/upkeep/clear", json={"what": "messages", "confirm": "DELETE", "radio": rid}, headers=H)
    data["nodes"].append({"radio_id": "zz9", "node_id": "!other"})
    data["people"] = [{"id": 1, "name": "Ann"}]
    out = client.post("/api/upkeep/merge", content=json.dumps(data), headers=H).json()
    assert out["nodes_added"] >= 1 and out["messages_added"] >= 1 and out["skipped_other_radios"] == 1
    assert out["people_skipped"] == 1                                                   # people are not merged, and that is said
    again = client.post("/api/upkeep/merge", content=json.dumps(data), headers=H).json()
    assert again["nodes_added"] == 0 and again["messages_added"] == 0
    assert client.app.state.store.node(rid, "!a")["notes"] == "tower"
    assert client.post("/api/upkeep/merge", content=b'{"x":1}', headers=H).status_code == 400
    snap = client.get("/api/upkeep/snapshot", headers=H).json()
    text = json.dumps(snap)
    assert snap["radios"][0]["connection_kind"] and "tower" not in text and "first" not in text
    z = zipfile.ZipFile(io.BytesIO(client.get("/api/upkeep/bundle", headers=H).content))
    assert set(z.namelist()) == {"README.txt", "snapshot.json", "log.txt"}
    about = client.get("/api/upkeep/about", headers=H).json()
    assert about["license"] == "GPL-3.0-only" and any(p["name"] == "fastapi" for p in about["parts"])


def test_log_and_file(client, tmp_path):
    client.put("/api/upkeep", json={"log_file": True, "log_level": "debug"}, headers=H)
    client.app.state.upkeep.note("warning", "something odd", "test")
    lines = client.get("/api/upkeep/log?level=warning", headers=H).json()
    assert lines[-1]["text"] == "something odd"
    assert "something odd" in open(tmp_path / "logs" / "meshfu.log").read()
    assert "something odd" in client.get("/api/upkeep/log.txt", headers=H).text
    client.put("/api/upkeep", json={"log_file": False}, headers=H)
    assert client.get("/api/upkeep/log").status_code == 401


def test_others_get_only_the_public_part(client):
    from meshfu.core.auth import Auth
    code = Auth(client.app.state.store).glass_issue("operator", 10)
    c2 = TestClient(client.app)
    assert c2.post("/api/login", json={"code": code}, headers={"Origin": "http://testserver"}).status_code == 200
    assert set(c2.get("/api/upkeep").json()) == {"mecp", "blocked", "protocols_on"}
    assert c2.put("/api/upkeep", json={"blocked": []}).status_code == 403


def test_mecp_rebroadcast_bridge(client):
    a, b = radio(client), radio(client, conn="y")       # two radios: the same connection twice would be one
    for _ in range(100):
        if all((client.app.state.host.get(r).status or {}).get("state") == "connected" for r in (a, b)):
            break
        time.sleep(0.1)
    client.put("/api/upkeep", json={"mecp": {"rebroadcast": [{"radio": a, "channel": 0}, {"radio": b, "channel": 0}, {"radio": "nope", "channel": 0}]}}, headers=H)
    assert len(client.app.state.upkeep.conf["mecp"]["rebroadcast"]) == 2
    heard(client, "!far", "MECP/1/M01 two hurt", radio=a)
    sent = lambda r: [m for m in client.get("/api/radios/%s/messages?channel=0" % r, headers=H).json() if m["direction"] == "tx"]
    for _ in range(50):
        if sent(b):
            break
        time.sleep(0.1)
    assert [m["text"] for m in sent(b)] == ["MECP/1/M01 two hurt"] and sent(a) == []          # passed on to the other radio only
    heard(client, "!far", "MECP/1/M01 two hurt", radio=a)
    time.sleep(0.5)
    assert len(sent(b)) == 1                                                                 # the same report is not passed on twice
    rows = client.get("/api/incidents", headers=H).json()
    assert len([r for r in rows if not r["mine"]]) >= 1 and not [r for r in rows if r["mine"]]   # and the copy sent is not an incident of ours
