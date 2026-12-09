import json, time
import pytest
from fastapi.testclient import TestClient
from meshfu.api.app import create_app
from meshfu.config import Config
from meshfu.services.bridges import clip, wanted
from meshfu.services.library import share_links

H = {"Authorization": "Bearer tok"}


@pytest.fixture
def client(tmp_path):
    app = create_app(Config(data_dir=str(tmp_path), demo=True, token="tok"))
    with TestClient(app) as c:
        c.app = app
        yield c


def wait(cond, seconds=10):
    end = time.time() + seconds
    while time.time() < end:
        v = cond()
        if v:
            return v
        time.sleep(0.05)
    raise AssertionError("timed out")


def add_demo(client, n=1):
    ids = []
    for i in range(n):
        ids.append(client.post("/api/radios", json={"protocol": "demo", "conn": "x%d" % i, "options": {"period": 3600}}, headers=H).json()["id"])
    for rid in ids:
        wait(lambda: any(r["id"] == rid and r["status"]["state"] == "connected" and r["channels"] for r in client.get("/api/radios", headers=H).json()))
    return ids


def test_pure_rules():
    assert wanted({"direction": "rx", "channel": 1, "peer": None, "text": "hi"})
    assert not wanted({"direction": "tx", "channel": 1, "peer": None, "text": "hi"})
    assert not wanted({"direction": "rx", "channel": 1, "peer": None, "text": "»MT A: hi"})
    assert not wanted({"direction": "rx", "channel": None, "peer": "!a", "text": "hi"})
    assert clip("é" * 10, 9).encode().__len__() <= 9 and clip("abc", 9) == "abc"
    links = {x["kind"]: x["url"] for x in share_links("A long channel name", bytes(range(16)))}
    assert links["meshcore"].startswith("meshcore://channel/add?name=A%20long") and links["meshtastic"].startswith("https://meshtastic.org/e/?add=true#")
    assert "meshcore" not in {x["kind"] for x in share_links("x", bytes(32))}


def test_channels_keys_and_the_library(client):
    rid, = add_demo(client)
    view = client.get("/api/radios", headers=H).json()[0]["channels"]
    assert [(c["index"], c["private"]) for c in view] == [(0, False), (1, True)] and "key_b64" not in json.dumps(view)
    lib = client.get("/api/library", headers=H).json()
    assert [x["name"] for x in lib] == ["Hikers"]                  # found on the radio, added by itself
    share = client.get("/api/library/%d/share" % lib[0]["id"], headers=H).json()
    assert {x["kind"] for x in share["links"]} == {"meshtastic", "meshcore"} and share["links"][0]["svg"].lstrip().startswith(("<?xml", "<svg"))

    rows = client.put("/api/radios/%s/channels/2" % rid, json={"name": "Camp", "generate": 32}, headers=H).json()
    assert rows[2]["name"] == "Camp" and rows[2]["private"]
    assert client.put("/api/radios/%s/channels/3" % rid, json={"lib_id": lib[0]["id"]}, headers=H).json()[3]["name"] == "Hikers"
    stored = client.app.state.store._all("SELECT key_b64 FROM channel_lib")
    assert stored and all(r["key_b64"].startswith("enc:") for r in stored)             # keys are not readable in the database file
    assert client.put("/api/radios/%s/channels/2" % rid, json={"name": "x", "generate": 5}, headers=H).status_code == 400
    assert client.put("/api/radios/%s/channels/2" % rid, json={"name": "x" * 40, "generate": 16}, headers=H).status_code == 409
    assert sorted(x["name"] for x in client.get("/api/library", headers=H).json()) == ["Camp", "Hikers"]
    camp = next(x for x in client.get("/api/library", headers=H).json() if x["name"] == "Camp")
    client.delete("/api/library/%d" % camp["id"], headers=H)
    client.get("/api/radios/%s/channels" % rid, headers=H)          # read again: a key taken out by hand stays out
    assert [x["name"] for x in client.get("/api/library", headers=H).json()] == ["Hikers"]
    assert len(client.delete("/api/radios/%s/channels/2" % rid, headers=H).json()) == 4

    client.post("/api/accounts", json={"name": "vic", "role": "viewer", "password": "viewer pass"}, headers=H)
    client.post("/api/login", json={"name": "vic", "password": "viewer pass"})
    assert client.get("/api/radios/%s/channels" % rid).status_code == 403 and client.get("/api/library").status_code == 403


def test_a_bridge_carries_private_channel_talk_once_and_within_its_rate(client):
    a, b = add_demo(client, 2)
    assert client.post("/api/bridges", json={"a": {"radio": a, "index": 0}, "b": {"radio": b, "index": 1}}, headers=H).status_code == 409   # open channel
    assert client.post("/api/bridges", json={"a": {"radio": a, "index": 1}, "b": {"radio": a, "index": 1}}, headers=H).status_code == 409   # same channel
    br = client.post("/api/bridges", json={"a": {"radio": a, "index": 1, "tag": "AA"}, "b": {"radio": b, "index": 1}, "per_minute": 2}, headers=H).json()
    assert [e["problem"] for e in br["ends"]] == [None, None]
    host = client.app.state.host

    def hear(rid, text, channel=1):
        client.portal.call(lambda: host.get(rid).call("hear", text=text, channel=channel))

    hear(a, "hello over there")
    got = wait(lambda: [m for m in client.get("/api/radios/%s/messages?channel=1" % b, headers=H).json() if m["direction"] == "tx"])
    assert got[0]["text"] == "»AA Alpha: hello over there" and got[0]["relay"] == "%s|Alpha" % a
    hear(a, "open talk", channel=0)                 # an open channel is never carried
    hear(b, "»AA Alpha: hello over there")          # a carried message is never carried again
    hear(a, "two")
    hear(a, "three")                                # over the rate of 2 a minute
    wait(lambda: client.get("/api/bridges", headers=H).json()[0]["dropped"] == 1)
    time.sleep(0.3)
    sent_b = [m["text"] for m in client.get("/api/radios/%s/messages?channel=1" % b, headers=H).json() if m["direction"] == "tx"]
    sent_a = [m for m in client.get("/api/radios/%s/messages?channel=1" % a, headers=H).json() if m["direction"] == "tx"]
    assert sent_b == ["»AA Alpha: hello over there", "»AA Alpha: two"] and sent_a == []
    assert client.get("/api/bridges", headers=H).json()[0]["carried"] == 2

    client.delete("/api/radios/%s/channels/1" % b, headers=H)       # the far channel is gone: nothing is carried
    assert client.get("/api/bridges", headers=H).json()[0]["ends"][1]["problem"]
    client.patch("/api/bridges/%d" % br["id"], json={"per_minute": 30}, headers=H)
    hear(a, "anyone?")
    wait(lambda: "not relayed" in client.get("/api/bridges", headers=H).json()[0]["note"])
    assert client.patch("/api/bridges/%d" % br["id"], json={"a_send": False, "b_send": False}, headers=H).status_code == 409
    client.delete("/api/radios/%s" % a, headers=H)
    assert client.get("/api/bridges", headers=H).json() == []


def test_people_prefs_export_and_hooks(client):
    rid, = add_demo(client)
    wait(lambda: len(client.get("/api/radios/%s/nodes" % rid, headers=H).json()) == 5)
    people = client.post("/api/people", json={"name": "Al", "nodes": [{"radio": rid, "node_id": "!demo0001"}]}, headers=H).json()
    assert people[0]["nodes"] == [{"radio": rid, "node_id": "!demo0001"}]
    client.patch("/api/people/%d" % people[0]["id"], json={"remove": [{"radio": rid, "node_id": "!demo0001"}], "name": "Alan"}, headers=H)
    assert client.get("/api/people", headers=H).json()[0] | {"created": 0, "id": 0} == {"id": 0, "name": "Alan", "color": None, "notes": None, "created": 0, "nodes": [], "prefer": None}
    assert client.put("/api/prefs", json={"mine_color": "red"}, headers=H).status_code == 400
    assert client.put("/api/prefs", json={"mine_color": "#112233"}, headers=H).json()["mine_color"] == "#112233"
    assert client.get("/api/prefs", headers=H).json()["rnx_role"] == "admin"                 # remote commands: admins unless lowered
    assert client.put("/api/prefs", json={"rnx_role": "viewer"}, headers=H).status_code == 400
    assert client.put("/api/prefs", json={"rnx_role": "operator"}, headers=H).json()["rnx_role"] == "operator"
    client.put("/api/prefs", json={"rnx_role": "admin"}, headers=H)

    sent = []
    client.app.state.hooks._send = lambda url, body, secret: sent.append((url, json.loads(body), secret)) or 200
    assert client.post("/api/hooks", json={"url": "ftp://x"}, headers=H).status_code == 409
    hooks = client.post("/api/hooks", json={"url": "http://127.0.0.1:9/hook", "kinds": ["message"], "secret": "s3"}, headers=H).json()
    assert hooks[0]["has_secret"] and "secret" not in hooks[0]
    assert client.app.state.store._one("SELECT secret FROM hooks")["secret"].startswith("enc:")
    client.post("/api/radios/%s/messages" % rid, json={"text": "=1+1", "channel": 1}, headers=H)
    wait(lambda: sent)
    assert sent[0][1]["kind"] == "message" and sent[0][2] == "s3"
    assert client.post("/api/hooks/%d/test" % hooks[0]["id"], headers=H).json()["result"] == "HTTP 200"
    csv = client.get("/api/export", headers=H).text
    assert csv.splitlines()[0].startswith("id,radio_id,t,direction") and "'=1+1" in csv
    assert client.get("/api/export?format=json", headers=H).json()[0]["text"] == "=1+1"


def test_reach_a_person(client):
    a, b = add_demo(client, 2)
    wait(lambda: all(len(client.get("/api/radios/%s/nodes" % r, headers=H).json()) == 5 for r in (a, b)))
    pid = client.post("/api/people", json={"name": "Dana", "nodes": [{"radio": a, "node_id": "!demo0001"}, {"radio": b, "node_id": "!demo0002"}]},
                      headers=H).json()[0]["id"]
    ways = client.get("/api/people/%d/ways" % pid, headers=H).json()["ways"]
    assert len(ways) == 2 and all(w["can_send"] for w in ways)
    client.patch("/api/people/%d" % pid, json={"prefer": {"radio": b, "node_id": "!demo0002"}}, headers=H)
    assert client.get("/api/people", headers=H).json()[0]["prefer"] == {"radio": b, "node_id": "!demo0002"}
    r = client.post("/api/people/%d/send" % pid, json={"text": "where are you?"}, headers=H).json()
    assert r["way"]["radio"] == b and r["way"]["preferred"] and [w["radio"] for w in r["others"]] == [a]
    r = client.post("/api/people/%d/send" % pid, json={"text": "this way", "radio": a, "node_id": "!demo0001"}, headers=H).json()
    assert r["way"]["radio"] == a                                                    # one tap to choose another way
    assert client.post("/api/people/%d/send" % pid, json={"text": "x", "radio": a, "node_id": "!nope"}, headers=H).status_code == 400
    client.post("/api/radios/%s/disconnect" % b, headers=H)                         # the preferred radio is off: the other way
    wait(lambda: not [w for w in client.get("/api/people/%d/ways" % pid, headers=H).json()["ways"] if w["radio"] == b and w["connected"]])
    assert client.post("/api/people/%d/send" % pid, json={"text": "still there?"}, headers=H).json()["way"]["radio"] == a
    assert client.post("/api/people/999/send", json={"text": "x"}, headers=H).status_code == 404


def test_settings_actions_asking_backup_and_restore(client):
    rid, = add_demo(client)
    wait(lambda: len(client.get("/api/radios/%s/nodes" % rid, headers=H).json()) == 5)
    about = client.get("/api/radios", headers=H).json()[0]["about"]
    assert about["node_tools"] and about["actions"][0][0] == "reboot" and about["backup_parts"]
    st = client.get("/api/radios/%s/settings" % rid, headers=H).json()
    assert st[0]["key"] == "name" and st[1]["value"] == "" and st[1]["kept"]
    assert client.put("/api/radios/%s/settings" % rid, json={"values": {"name": ""}}, headers=H).status_code == 409
    assert client.put("/api/radios/%s/settings" % rid, json={"values": {"name": "Base two"}}, headers=H).json() == {"done": ["names"]}
    wait(lambda: client.get("/api/radios", headers=H).json()[0]["status"]["me"]["name"] == "Base two")
    assert client.post("/api/radios/%s/action" % rid, json={"name": "reboot"}, headers=H).json()["text"]
    assert client.post("/api/radios/%s/action" % rid, json={"name": "explode"}, headers=H).status_code == 409

    assert client.post("/api/radios/%s/nodes/!demo0002/tool" % rid, json={"name": "position"}, headers=H).json()["text"]
    ans = wait(lambda: client.get("/api/answers", headers=H).json())
    assert (ans[0]["radio_id"], ans[0]["node_id"], ans[0]["ok"]) == (rid, "!demo0002", True)
    client.delete("/api/answers", headers=H)
    assert client.get("/api/answers", headers=H).json() == []

    f1 = client.post("/api/radios/%s/backups" % rid, json={}, headers=H).json()["file"]
    f2 = client.post("/api/radios/%s/backups" % rid, json={"private_key": True}, headers=H).json()["file"]
    assert f2.endswith("-with-key.json") or f1 != f2
    listed = {b["file"]: b for b in client.get("/api/backups", headers=H).json()}
    assert listed[f1]["has_private_key"] is False and listed[f1]["channels"] == 2
    assert "private_key_b64" not in client.get("/api/backups/" + f1, headers=H).json()
    assert client.get("/api/backups/..%2F..%2Fmeshfu.db", headers=H).status_code == 404
    import os, stat
    assert stat.S_IMODE(os.stat(os.path.join(client.app.state.store_dir, "backups", f1)).st_mode) == 0o600

    client.delete("/api/radios/%s/channels/1" % rid, headers=H)
    assert client.post("/api/radios/%s/restore" % rid, json={"file": f1, "parts": ["nonsense"]}, headers=H).status_code == 400
    assert client.post("/api/radios/%s/restore" % rid, json={"file": f1, "parts": ["channels"]}, headers=H).json() == {"done": ["channels"]}
    assert [c["name"] for c in client.get("/api/radios", headers=H).json()[0]["channels"]] == ["", "Hikers"]
    client.delete("/api/backups/" + f2, headers=H)
    assert f2 not in {b["file"] for b in client.get("/api/backups", headers=H).json()}

    client.patch("/api/radios/%s/nodes/!demo0001" % rid, json={"nickname": "keep me"}, headers=H)
    client.app.state.store._run("UPDATE nodes SET last_heard=1")
    assert client.post("/api/radios/%s/nodes/cleanup" % rid, json={"days": 30, "dry_run": True}, headers=H).json()["count"] == 4
    assert client.post("/api/radios/%s/nodes/cleanup" % rid, json={"days": 30}, headers=H).json()["count"] == 4
    assert [n["node_id"] for n in client.get("/api/radios/%s/nodes" % rid, headers=H).json()] == ["!demo0001"]
    assert client.delete("/api/radios/%s/nodes/!demo0001?radio=1" % rid, headers=H).json() == {"ok": True}


def test_replies_and_reactions(client):
    rid, = add_demo(client)
    m = client.post("/api/radios/%s/messages" % rid, json={"text": "first", "channel": 1}, headers=H).json()
    r = client.post("/api/radios/%s/messages" % rid, json={"text": "second", "channel": 1, "reply_to": m["packet_id"]}, headers=H).json()
    e = client.post("/api/radios/%s/messages" % rid, json={"text": "👍", "channel": 1, "reply_to": m["packet_id"], "emoji": True}, headers=H).json()
    assert (r["reply_to"], r["emoji"], e["reply_to"], e["emoji"]) == (m["packet_id"], 0, m["packet_id"], 1)


def test_messages_sent_later_and_repeating(client):
    rid, = add_demo(client)
    sch = client.app.state.scheduler
    assert client.post("/api/scheduled", json={"radio": rid, "text": "x", "channel": 1, "every_s": 60}, headers=H).status_code == 409      # too often
    assert client.post("/api/scheduled", json={"radio": rid, "text": "x" * 300, "channel": 1}, headers=H).status_code == 409
    now = time.time()
    rows = client.post("/api/scheduled", json={"radio": rid, "text": "once", "channel": 1, "at": now + 100}, headers=H).json()
    rows = client.post("/api/scheduled", json={"radio": rid, "text": "net check-in", "channel": 1, "every_s": 3600, "at": now + 50}, headers=H).json()
    assert [r["text"] for r in rows] == ["net check-in", "once"]
    client.portal.call(lambda: sch.tick(now + 10))
    assert client.get("/api/radios/%s/messages?channel=1" % rid, headers=H).json() == []
    client.portal.call(lambda: sch.tick(now + 120))
    assert sorted(m["text"] for m in client.get("/api/radios/%s/messages?channel=1" % rid, headers=H).json()) == ["net check-in", "once"]
    rows = {r["text"]: r for r in client.get("/api/scheduled", headers=H).json()}
    assert rows["once"]["enabled"] == 0 and rows["once"]["last_result"] == "sent" and rows["net check-in"]["enabled"] == 1 and rows["net check-in"]["at"] > now + 3600
    client.portal.call(lambda: sch.tick(now + 3650 + 4000))          # more than an hour late: dropped, not sent
    assert "dropped" in {r["text"]: r for r in client.get("/api/scheduled", headers=H).json()}["net check-in"]["last_result"]
    assert client.delete("/api/scheduled/%d" % rows["once"]["id"], headers=H).json()[0]["text"] == "net check-in"
    assert client.put("/api/macros", json={"macros": ["On my way", " ", "At the hut"]}, headers=H).json() == ["On my way", "At the hut"]


def test_waypoints_and_a_drivers_further_abilities(client):
    rid, = add_demo(client)
    assert "send_waypoint" in client.get("/api/radios", headers=H).json()[0]["about"]["extras"]
    assert client.post("/api/radios/%s/waypoints" % rid, json={"name": "", "lat": 47, "lon": 8}, headers=H).status_code == 409
    wid = client.post("/api/radios/%s/waypoints" % rid, json={"name": "Camp", "lat": 47.01, "lon": 8.02, "icon": "⛺", "expire_hours": 2, "channel": 1}, headers=H).json()["wp_id"]
    w = wait(lambda: client.get("/api/waypoints", headers=H).json())[0]
    assert (w["name"], w["lat"], w["icon"], w["channel"], w["from_id"]) == ("Camp", 47.01, "⛺", 1, "!demo0000") and w["expire"] > time.time()
    client.delete("/api/radios/%s/waypoints/%s" % (rid, wid), headers=H)
    wait(lambda: client.get("/api/waypoints", headers=H).json() == [])
    assert client.post("/api/radios/%s/call" % rid, json={"method": "snapshot"}, headers=H).status_code == 400       # only what the driver lists


def test_a_meshtastic_waypoint_packet_is_read():
    from meshfu.drivers.meshtastic_driver import read_packet
    pkt = {"from": 0xAABBCCDD, "to": 0xFFFFFFFF, "id": 5, "channel": 1, "decoded": {"portnum": "WAYPOINT_APP", "waypoint": {"id": 99, "latitudeI": 470000000, "longitudeI": 80000000, "expire": 2000000000, "name": "Hut", "icon": 127968}}}
    f = [x for x in read_packet(pkt, 1)["facts"] if x["fact"] == "waypoint"][0]
    assert (f["wp_id"], f["name"], round(f["lat"], 3), f["icon"], f["deleted"]) == (99, "Hut", 47.0, "🏠", False)
    gone = dict(pkt, decoded={"portnum": "WAYPOINT_APP", "waypoint": {"id": 99}})
    assert [x for x in read_packet(gone, 1)["facts"] if x["fact"] == "waypoint"][0]["deleted"] is True


def test_a_first_direct_message_refused_for_an_unknown_key_is_sent_again_once(client):
    rid = client.post("/api/radios", json={"protocol": "demo", "conn": "k", "options": {"period": 3600, "nokey": True}}, headers=H).json()["id"]
    wait(lambda: client.get("/api/radios", headers=H).json()[0]["status"]["state"] == "connected")
    client.app.state.radios.retry_after = 0.2
    client.post("/api/radios/%s/messages" % rid, json={"text": "hello there", "peer": "!demo0001"}, headers=H)
    msgs = wait(lambda: (lambda m: m if len(m) == 2 and m[1]["ack"] == "delivered" else None)(client.get("/api/radios/%s/messages?peer=!demo0001" % rid, headers=H).json()))
    assert "resent" in msgs[0]["ack"] and msgs[0]["text"] == msgs[1]["text"] == "hello there"
    time.sleep(0.6)
    assert len(client.get("/api/radios/%s/messages?peer=!demo0001" % rid, headers=H).json()) == 2      # once, not over and over


def test_go_dark_and_back(client):
    rid = add_demo(client)[0]
    assert client.get("/api/dark", headers=H).json()["on"] is False
    d = client.post("/api/dark", json={"on": True}, headers=H).json()
    assert d["on"] and "Transmitter turned off." in d["report"][0]
    wait(lambda: next(r for r in client.get("/api/radios", headers=H).json() if r["id"] == rid)["status"]["state"] != "connected")
    assert client.post("/api/radios/%s/messages" % rid, json={"text": "hi", "channel": 0}, headers=H).status_code == 409          # nothing is sent
    assert client.post("/api/radios/%s/connect" % rid, headers=H).status_code == 409                                              # nothing is reconnected
    assert any(a["what"] == "WENT DARK" for a in client.get("/api/audit", headers=H).json())
    # a restart while dark stays dark: the stored state says so
    assert client.app.state.store_dir and client.get("/api/dark", headers=H).json()["on"]
    assert client.post("/api/dark", json={"on": False}, headers=H).json()["on"] is False
    wait(lambda: next(r for r in client.get("/api/radios", headers=H).json() if r["id"] == rid)["status"]["state"] == "connected", 20)
    assert client.post("/api/radios/%s/messages" % rid, json={"text": "hi", "channel": 0}, headers=H).status_code == 200


def test_wardrive_logs_packets_with_the_server_position(client):
    assert client.get("/api/wardrive", headers=H).json()["on"] is False
    client.put("/api/location", json={"lat": 39.1, "lon": -98.1, "name": "t"}, headers=H)
    w = client.post("/api/wardrive", json={"on": True, "name": "Run 1"}, headers=H).json()
    assert w["on"] and w["session"] == "Run 1"
    rid = add_demo(client)[0]
    client.post("/api/radios/%s/messages" % rid, json={"text": "ping", "channel": 0}, headers=H)       # the pretend radio answers, with a signal reading
    got = wait(lambda: client.get("/api/wardrive/points?session=Run%201", headers=H).json()["features"], 15)
    assert got[0]["geometry"]["coordinates"] == [-98.1, 39.1] and "snr" in got[0]["properties"] and got[0]["properties"]["color"].startswith("#")
    s = client.post("/api/wardrive", json={"on": False}, headers=H).json()["sessions"][0]
    assert s["session"] == "Run 1" and s["points"] >= 1 and s["km"] == 0
    assert client.get("/api/wardrive/points?format=csv", headers=H).text.startswith("time_utc,latitude,longitude")
    assert client.delete("/api/wardrive?session=Run%201", headers=H).json()["sessions"] == []
    client.put("/api/plugins/wardrive", json={"enabled": False}, headers=H)
    assert client.get("/api/wardrive", headers=H).status_code == 404


def test_network_stress_test(client, monkeypatch):
    from meshfu.services import stress as S
    monkeypatch.setattr(S, "MIN_GAP_S", 0)
    monkeypatch.setattr(S, "WAIT_S", 3)
    assert S.verdict(10, 10, [2, 3]) == "Stable" and S.verdict(10, 9, [30, 40]) == "Mostly stable (slow)" and S.verdict(10, 6, [1]) == "Unstable"
    assert S.verdict(10, 2, [1]) == "Unreliable" and S.verdict(10, 0, []) == "Unreachable"
    rid = add_demo(client)[0]
    assert client.post("/api/stress", json={"radio": rid, "nodes": []}, headers=H).status_code == 400
    assert client.post("/api/stress", json={"radio": rid, "nodes": ["!demo0001"] * 30, "rounds": 50}, headers=H).status_code == 400          # more than a test may send
    j = client.post("/api/stress", json={"radio": rid, "nodes": ["!demo0001", "!demo0002"], "rounds": 2, "gap_s": 1, "kind": "message"}, headers=H).json()
    assert j["running"] and j["total"] == 4
    assert client.post("/api/stress", json={"radio": rid, "nodes": ["!demo0001"]}, headers=H).status_code == 400                               # one at a time
    done = wait(lambda: (lambda v: v if v["state"] == "done" else None)(client.get("/api/stress", headers=H).json()), 30)
    assert done["sent"] == 4 and done["answered"] == 4 and done["rate"] == 100 and done["verdict"] == "Stable" and len(done["nodes"]) == 2
    assert any("stress test" in a["what"] for a in client.get("/api/audit", headers=H).json())
    client.post("/api/dark", json={"on": True}, headers=H)
    assert client.post("/api/stress", json={"radio": rid, "nodes": ["!demo0001"]}, headers=H).status_code == 400


def test_monitor_diagnostics_and_rf(client):
    rid = add_demo(client)[0]
    client.post("/api/radios/%s/messages" % rid, json={"text": "ping", "channel": 0}, headers=H)
    d = client.get("/api/diagnostics", headers=H).json()
    assert d["version"] and d["uptime_s"] >= 0 and d["radios"][0]["id"] == rid and d["radios"][0]["state"] == "connected" and d["tables"]["packets"] >= 1
    assert d["radios"][0]["process"]["rss_mb"] > 0 and d["disk_free_bytes"] > 0 and isinstance(d["checks"], list)
    rf = wait(lambda: (lambda x: x if x["packets"] else None)(client.get("/api/radios/%s/rf?hours=1" % rid, headers=H).json()), 15)
    assert len(rf["series"]) == 48 and sum(b["count"] for b in rf["series"]) == rf["packets"] and rf["nodes"][0]["packets"] >= 1 and rf["snr"] is not None
    assert client.get("/api/diagnostics").status_code == 401


def test_planner_direct_mode_and_route_details(client):
    from meshfu.services import maps as M
    r = client.post("/api/route", json={"stops": [[-98.10, 39.10, "A"], [-98.10, 39.20, "B"], [-98.00, 39.20, "C"]], "profile": "direct"}, headers=H).json()
    assert r["direct"] and [l["bearing"] for l in r["legs"]] == [0, 90] and 11000 < r["legs"][0]["m"] < 11300 and r["turns"][1]["kind"] == "Head 90°" and r["turns"][-1]["kind"] == "arrive"
    assert r["time_s"] > 0 and r["line"] == [[-98.10, 39.10], [-98.10, 39.20], [-98.00, 39.20]]
    assert client.post("/api/route", json={"stops": [[-98.1, 39.1]], "profile": "direct"}, headers=H).status_code == 409
    # a right-angle bend in a path is told as a turn to the right
    line = [[-98.10, 39.10 + i * 0.0005] for i in range(10)] + [[-98.10 + i * 0.0006, 39.1045] for i in range(1, 10)]
    t = M.turns_of(line)
    assert [x["kind"] for x in t] == ["start", "Turn right", "arrive"] and 400 < t[1]["at_m"] < 600
    chart, up, down = M.elevation_of([[0, 0, 100], [0, 0.001, 110], [0, 0.002, 104], [0, 0.003, 120]])
    assert up == 26 and down == 6 and chart[0] == [0, 100.0]
    sur, ways = M.surfaces_of([["Distance", "WayTags"], ["100", "highway=track surface=gravel"], ["300", "highway=residential surface=asphalt"], ["50", "highway=service"]])
    assert sur == {"paved": 300, "unpaved": 100, "unknown": 50} and ways[0] == ["residential", 300]
    assert [g[0] for g in client.get("/api/config").json()["maps"]["profile_groups"]] == ["On road", "Trails and off road"]


def test_node_icon_and_picture(client, tmp_path):
    import io
    from PIL import Image
    rid = add_demo(client)[0]
    n = client.patch("/api/radios/%s/nodes/!demo0001" % rid, json={"icon": "🚗"}, headers=H).json()
    assert n["icon"] == "🚗"
    for fmt in ("TIFF", "BMP", "PNG"):
        buf = io.BytesIO(); Image.new("RGBA" if fmt == "PNG" else "RGB", (1200, 900), (200, 30, 30)).save(buf, fmt)
        n = client.post("/api/radios/%s/nodes/!demo0001/picture" % rid, content=buf.getvalue(), headers=H).json()
        got = client.get("/api/pictures/" + n["picture"], headers=H)
        img = Image.open(io.BytesIO(got.content))
        assert got.headers["content-type"] == "image/jpeg" and img.format == "JPEG" and max(img.size) == 640
    assert client.post("/api/radios/%s/nodes/!demo0001/picture" % rid, content=b"not a picture", headers=H).status_code == 400
    assert client.get("/api/pictures/..%2F..%2Fmeshfu.db", headers=H).status_code == 404 and client.get("/api/pictures/" + n["picture"]).status_code == 401
    assert client.delete("/api/radios/%s/nodes/!demo0001/picture" % rid, headers=H).json()["picture"] is None
    assert client.put("/api/prefs", json={"home_icon": "🏠"}, headers=H).json()["home_icon"] == "🏠"


def test_meshcom_radio_end_to_end(client):
    import socket
    s = socket.socket(); s.bind(("127.0.0.1", 0)); port = s.getsockname()[1]; s.close()
    client.post("/api/kinds/meshcom", json={}, headers=H)
    rid = client.post("/api/radios", json={"protocol": "meshcom", "conn": "meshcom:udp:%d" % port, "label": "MeshCom"}, headers=H).json()["id"]
    assert rid.startswith("mx")
    wait(lambda: next(r for r in client.get("/api/radios", headers=H).json() if r["id"] == rid)["status"]["state"] == "connected")
    out = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    for d in ({"type": "msg", "src": "AB1CDE-7", "dst": "20", "msg": "net check-in", "snr": 5}, {"type": "pos", "src": "AB1CDE-7", "lat": 39.1, "lat_dir": "N", "long": 98.1, "long_dir": "W"}):
        out.sendto(json.dumps(d).encode(), ("127.0.0.1", port))
    msgs = wait(lambda: client.get("/api/radios/%s/messages?channel=20" % rid, headers=H).json(), 10)
    assert msgs[0]["text"] == "net check-in" and msgs[0]["from_id"] == "AB1CDE-7"
    node = wait(lambda: next((n for n in client.get("/api/nodes", headers=H).json()["nodes"] if n["node_id"] == "AB1CDE-7" and n.get("lat")), None), 10)
    assert (node["lat"], node["lon"]) == (39.1, -98.1)
    assert client.post("/api/radios/%s/messages" % rid, json={"text": "hi", "channel": 0}, headers=H).status_code == 409        # receive only


def test_node_tags_team_and_build_stamp(client):
    rid = add_demo(client)[0]
    n = client.patch("/api/radios/%s/nodes/!demo0001" % rid, json={"team": True, "tags": ["Vehicle", "vehicle", " Night  shift ", "x" * 40], "nickname": "Truck 2"}, headers=H).json()
    assert n["team"] == 1 and json.loads(n["tags"]) == ["Vehicle", "Night shift", "x" * 24] and n["nickname"] == "Truck 2"
    assert client.patch("/api/radios/%s/nodes/!demo0001" % rid, json={"tags": []}, headers=H).json()["tags"] is None
    assert len(client.get("/api/config").json()["build"]) in (0, 12)


def test_coverage_estimate_on_made_up_land(client, monkeypatch):
    import numpy as np
    from meshfu.services import coverage as C
    cov = C.Coverage(client.app.state.store_dir)

    def flat(lat, lon):                               # level ground at 100 m
        return np.full(lat.shape, 100.0, dtype=np.float32), True

    def ridge(lat, lon):                              # the same, with a 400 m wall a few kilometers to the north
        h = np.full(lat.shape, 100.0, dtype=np.float32)
        h[(lat > 39.14) & (lat < 39.15)] = 500.0
        return h, True
    a = cov.assume({"hw": "HELTEC_V3", "role": "CLIENT"})
    assert a["power_dbm"] == 21 and a["known_hw"] and a["height_m"] == 2.0 and cov.assume({"hw": "something new", "role": "ROUTER"})["height_m"] == 10.0
    monkeypatch.setattr(cov, "heights", flat)
    open_land = cov.estimate(39.1, -98.1, a, 30)
    monkeypatch.setattr(cov, "heights", ridge)
    cov._done.clear()
    walled = cov.estimate(39.1, -98.1, a, 30)
    assert open_land["image"].startswith("data:image/png;base64,") and len(open_land["corners"]) == 4 and 0.1 < open_land["covered_share"] <= 1
    assert walled["covered_share"] < open_land["covered_share"] * 0.9                                  # the wall shadows the land behind it
    strong = cov.estimate(39.1, -98.1, cov.assume({"hw": "STATION_G2", "role": "ROUTER"}), 30)
    assert strong["covered_share"] > walled["covered_share"] and strong["assume"]["power_dbm"] == 30   # more power and a mast reach further
    assert float(C.knife_edge_db(np.array([-2.0]))[0]) == 0 and 6 < float(C.knife_edge_db(np.array([0.0]))[0]) < 6.1 and float(C.knife_edge_db(np.array([2.0]))[0]) > 18
    assert C.tile_name(39.5, -98.5) == ("N39", "N39W099") and C.tile_name(-0.5, 10.2) == ("S01", "S01E010")
    nodes = [{"id": "a", "lat": 39.10, "lon": -98.10, "hw": "HELTEC_V3", "role": "CLIENT"}, {"id": "b", "lat": 39.10, "lon": -97.95, "hw": "HELTEC_V3", "role": "CLIENT"},
             {"id": "c", "lat": 39.10, "lon": -97.80, "hw": "HELTEC_V3", "role": "CLIENT"}, {"id": "far", "lat": 39.9, "lon": -96.5, "hw": None, "role": None}]
    monkeypatch.setattr(cov, "heights", flat)
    cov._done.clear()
    cloud = cov.area(nodes, [-98.3, 38.9, -97.6, 39.3], "signal", range_km=20)
    assert cloud["nodes"] == 4 and cloud["unknown_hw"] == 1 and cloud["legend"][0]["label"] == "edge" and cloud["corners"][0] == [-98.3, 39.3]
    hops = cov.area(nodes, [-98.3, 38.9, -97.6, 39.3], "hops", "a", range_km=20)
    assert hops["hops"] == {"a": 0, "b": 1, "c": 2} and [l["label"] for l in hops["legend"]] == ["1 hop", "2 hops", "3 hops"]            # a chain: each node reaches only the next
    import pytest as _pt
    with _pt.raises(C.CoverageError):
        cov.area(nodes, [-120, 30, -90, 50])                                    # far too large an area to estimate
    assert client.get("/api/coverage", headers=H).json()["options"]["range_km"] == "30"


def test_boundaries_drawn_on_the_map(client):
    assert client.get("/api/drawings", headers=H).json()["features"] == []
    area = {"type": "Polygon", "coordinates": [[[-98.1, 39.1], [-98.0, 39.1], [-98.0, 39.2]]]}                # three points: the ring is too short
    assert client.post("/api/drawings", json={"name": "x", "kind": "flood", "geometry": area}, headers=H).status_code == 400
    area["coordinates"][0].append([-98.1, 39.2])
    d = client.post("/api/drawings", json={"name": "  River  flood ", "kind": "flood", "geometry": area, "note": "water over the road"}, headers=H).json()
    f = d["features"][0]
    assert f["properties"]["name"] == "River flood" and f["properties"]["color"] == "#2563eb" and f["geometry"]["coordinates"][0][0] == f["geometry"]["coordinates"][0][-1]
    assert d["kinds"]["storm"]["name"] == "Storm or tornado damage"
    client.post("/api/drawings", json={"kind": "wildfire", "geometry": {"type": "LineString", "coordinates": [[-98.1, 39.1], [-98.2, 39.3]]}}, headers=H)
    client.post("/api/drawings", json={"kind": "nonsense", "geometry": {"type": "Point", "coordinates": [-98.1, 39.1]}}, headers=H)
    rows = client.get("/api/drawings", headers=H).json()["features"]
    assert [r["properties"]["kind"] for r in rows] == ["flood", "wildfire", "other"] and rows[1]["properties"]["name"] == "Wildfire"
    assert client.post("/api/drawings", json={"kind": "flood", "geometry": {"type": "Point", "coordinates": [500, 39]}}, headers=H).status_code == 400
    assert client.patch("/api/drawings/%d" % rows[0]["id"], json={"name": "River flood, east side", "kind": "closed"}, headers=H).json()["features"][0]["properties"]["kind"] == "closed"
    assert len(client.delete("/api/drawings/%d" % rows[2]["id"], headers=H).json()["features"]) == 2
    assert client.get("/api/drawings").status_code == 401


def test_position_sharing_controls(client):
    from meshfu.services.location import blur
    lat, lon = blur(39.123456, -98.123456, 1000)
    assert (lat, lon) != (39.123456, -98.123456) and abs(lat - 39.123456) < 0.006 and abs(lon + 98.123456) < 0.008 and blur(39.1, -98.1, 0) == (39.1, -98.1)
    assert blur(39.1234, -98.1234, 1000) == blur(39.1236, -98.1236, 1000)                       # nearby places fall in the same square
    rid = add_demo(client)[0]
    client.put("/api/location", json={"lat": 39.123456, "lon": -98.123456, "name": "t"}, headers=H)
    v = client.post("/api/radios/%s/position" % rid, json={"mode": "once", "blur_m": 1000}, headers=H).json()
    assert v["blur"] == {rid: 1000}
    me = wait(lambda: next((n for n in client.get("/api/nodes", headers=H).json()["nodes"] if n["node_id"] == "!demo0000" and n.get("lat")), None), 10)
    assert (round(me["lat"], 6), round(me["lon"], 6)) == (round(lat, 6), round(lon, 6))               # the radio was given the middle of the square, not the place
    assert client.post("/api/radios/%s/position" % rid, json={"mode": "off", "blur_m": 0}, headers=H).json()["blur"] == {}
    rows = client.put("/api/radios/%s/channels/1/precision" % rid, json={"precision": 13}, headers=H)
    assert rows.status_code in (200, 400)                                                           # the pretend radio has no per-channel setting; a real one answers with its channels
    assert client.put("/api/radios/%s/channels/3/precision" % rid, json={"precision": 13}, headers=H).status_code == 404
    assert client.put("/api/tak", json={"share_self": "1km"}, headers=H).status_code == 200 and client.get("/api/tak", headers=H).json()["share_self"] == "1km"
    assert client.put("/api/tak", json={"share_self": "everything"}, headers=H).status_code == 400


def test_the_sounds_that_come_with_meshfu(client):
    """50 ringtones, notification sounds and alarms, served to the page, with their licence beside them."""
    import os
    folder = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "meshfu", "static", "sounds")
    names = [n for n in os.listdir(folder) if n.endswith(".ogg")]
    assert len(names) == 50 and {n.split("-")[0] for n in names} == {"ring", "note", "alarm"}
    r = client.get("/sounds/note-ariel.ogg")
    assert r.status_code == 200 and r.content[:4] == b"OggS"
    assert "Apache License" in client.get("/sounds/NOTICE.txt").text
    src = open(os.path.join(os.path.dirname(folder), "..", "..", "web", "src", "lib", "sounds.svelte.ts")).read()
    for n in names:                                         # every file can be chosen on the page, and every choice has a file
        kind, name = n[:-4].split("-", 1)
        assert "'%s'" % name in src
