"""The simplified levels, adult and kid (api/simple_access.py): every route not opened for them refuses them, an adult
sees and talks only in its own conversations and sees only its people, a kid can do only its three things, the live
stream carries only what each may see, other sign-ins refuse both, and accounts are made with either level."""
import json
import re
import types

from fastapi.routing import APIRoute

from meshfu.api import simple_access as SA

from test_history import rx
from test_services import H, client, wait  # noqa: F401  (the fixture)

PW = "a long password"


def sign_in(c, name, role):
    assert c.post("/api/accounts", json={"name": name, "role": role, "password": PW}, headers=H).status_code == 200
    return {"Authorization": "Bearer " + c.app.state.auth.login(name, PW)}


def demo(c):
    rid = c.post("/api/radios", json={"protocol": "demo", "conn": "x", "options": {"period": 3600}}, headers=H).json()["id"]
    wait(lambda: c.get("/api/radios", headers=H).json()[0]["status"]["state"] == "connected")
    return rid


def test_every_route_not_opened_refuses_both_levels(client):
    """A walk over every route of the app, plugins' included: anything not opened answers 403 to both levels, so a
    route added later is closed to them until it is opened on purpose."""
    assert client.put("/api/plugins/v2/safety", json={"enabled": True, "optional": []}, headers=H).status_code in (200, 404)
    adult, kid = sign_in(client, "Ann", "adult"), sign_in(client, "Kit", "kid")
    tried, routes = 0, set()
    for r in client.app.routes:
        if not isinstance(r, APIRoute):
            continue
        path = re.sub(r"\{[^}]+\}", "1", r.path)
        for m in sorted(r.methods - {"HEAD", "OPTIONS"}):
            for role, h in (("adult", adult), ("kid", kid)):
                if SA.opened(role, m, path, {"base_layer": lambda hit: True}) or SA.page_file(path):
                    continue
                res = client.request(m, path, headers=h)
                assert res.status_code == 403, (role, m, r.path, res.status_code, res.text[:200])
                assert res.json().get("code") == "not_for_this_level"
                tried += 1
            routes.add(r.path)
    assert tried > 600 and len(routes) > 300
    # plugins' routes (a plugin in its own process is reached through one forwarding route): every route every plugin
    # declares, read from its source, Safety's switched on
    import glob, os
    plugins = os.environ.get("MESHFU_PLUGINS") or os.path.join(os.path.dirname(__file__), "..", "..", "meshfu-plugins")
    declared = set()
    for f in glob.glob(os.path.join(plugins, "*", "server", "*.py")):
        for m, path in re.findall(r"@ctx\.router\.(get|post|put|delete|patch)\(\s*[\"']([^\"']+)[\"']", open(f, encoding="utf-8").read()):
            declared.add((m.upper(), re.sub(r"\{[^}]+\}", "1", path)))
    safety = {d for d in declared if d[1].startswith("/api/safety")}
    assert len(declared) > 100 and len(safety) > 20
    for m, path in sorted(declared):
        for role, h in (("adult", adult), ("kid", kid)):
            if SA.opened(role, m, path):
                continue
            res = client.request(m, path, headers=h)
            assert res.status_code == 403, (role, m, path, res.status_code, res.text[:200])
    # what is opened of Safety's reaches it (the adult's own bar), what is not is refused before it
    assert client.get("/api/safety/bar", headers=adult).status_code == 200
    assert client.put("/api/safety/setup", json={}, headers=adult).status_code == 403
    # and the levels themselves: below viewer for every check MeshFu makes
    from meshfu.core.auth import rank
    assert rank("kid") < rank("adult") < rank("viewer") < rank("operator") < rank("admin")


def test_an_adult_sees_and_talks_only_in_its_own_conversations(client):
    rid = demo(client)
    s = client.app.state.store
    rx(s, rid, "family news", 1_800_000_000, channel=1, frm="!0000aa01", name="Alpha")
    rx(s, rid, "town chatter", 1_800_000_001, channel=2, frm="!0000aa02", name="Bravo")
    rx(s, rid, "hi from Alpha", 1_800_000_002, dm=True, frm="!0000aa01", name="Alpha")
    rx(s, rid, "hi from Bravo", 1_800_000_003, dm=True, frm="!0000aa02", name="Bravo")
    mom, other = s.add_person("Mom"), s.add_person("Stranger")
    s._run("UPDATE nodes SET person_id=?, lat=44.2, lon=-72.5 WHERE radio_id=? AND node_id='!0000aa01'", (mom, rid))
    s._run("UPDATE nodes SET person_id=?, lat=44.3, lon=-72.6 WHERE radio_id=? AND node_id='!0000aa02'", (other, rid))
    ann = sign_in(client, "Ann", "adult")
    assert client.put("/api/simple/access/Ann", json={"people": [mom], "channels": [[rid, 1]]}, headers=H).json()["people"] == [mom]

    st = client.get("/api/simple/state", headers=ann).json()
    assert [p["id"] for p in st["people"]] == [mom] and [n["node_id"] for n in st["nodes"]] == ["!0000aa01"]
    assert sorted(((t["channel"], t["peer"]) for t in st["threads"]), key=str) == [(1, None), (None, "!0000aa01")]
    assert [c["index"] for c in st["radios"][0]["channels"]] == [1] and "key" not in json.dumps(st["radios"])

    ok = client.get("/api/simple/messages", params={"radio": rid, "channel": 1}, headers=ann)
    assert ok.status_code == 200 and [m["text"] for m in ok.json()] == ["family news"]
    assert client.get("/api/simple/messages", params={"radio": rid, "peer": "!0000aa01"}, headers=ann).status_code == 200
    for q in ({"channel": 2}, {"peer": "!0000aa02"}):
        assert client.get("/api/simple/messages", params=dict(q, radio=rid), headers=ann).status_code == 403
        assert client.post("/api/simple/messages", json=dict(q, radio=rid, text="hello"), headers=ann).status_code == 403
    assert client.post("/api/simple/messages", json={"radio": rid, "channel": 1, "text": "home soon"}, headers=ann).status_code == 200
    assert client.post("/api/simple/seen", json={"radio": rid, "channel": 1}, headers=ann).status_code == 200
    # MeshFu's own routes for the same things stay closed
    for path in ("/api/nodes", "/api/people", "/api/threads", "/api/radios", "/api/radios/%s/messages?channel=2" % rid, "/api/inbox", "/api/search?q=town"):
        assert client.get(path, headers=ann).status_code == 403, path

    # a Safety circle adds its members and its channel
    phost = client.app.state.phost
    phost.services[("safety", "circles")] = lambda account: [{"id": "c1", "name": "Family", "members": [other], "channel": {"radio": rid, "index": 2}}] if account == "Ann" else []
    phost.enabled = lambda pid, _was=phost.enabled: True if pid == "safety" else _was(pid)
    client.app.state.simple_access.forget()
    st = client.get("/api/simple/state", headers=ann).json()
    assert sorted(p["id"] for p in st["people"]) == sorted([mom, other]) and st["circles"] == [{"id": "c1", "name": "Family"}]
    assert client.get("/api/simple/messages", params={"radio": rid, "channel": 2}, headers=ann).status_code == 200


def test_a_kid_can_do_only_its_three_things(client):
    kit = sign_in(client, "Kit", "kid")
    me = client.get("/api/me", headers=kit).json()
    assert me["role"] == "kid" and me["view"]["mode"] == "kids" and not me["view"]["may_leave"]
    st = client.get("/api/simple/state", headers=kit).json()
    assert st["level"] == "kid" and set(st) == {"level", "layers", "safety"} and st["safety"] is False
    assert client.post("/api/simple/status", json={"state": "ok"}, headers=kit).status_code == 409          # Safety is off
    sent = []
    phost = client.app.state.phost
    phost.services[("safety", "status")] = lambda **a: sent.append(a) or {"ok": True}
    phost.enabled = lambda pid, _was=phost.enabled: True if pid == "safety" else _was(pid)
    assert client.post("/api/simple/status", json={"state": "help"}, headers=kit).status_code == 400
    assert client.post("/api/simple/status", json={"state": "pickup", "lat": 44.1, "lon": -72.4}, headers=kit).status_code == 200
    assert client.post("/api/simple/status", json={"state": "ok", "lat": 44.1, "lon": -72.4, "where": True}, headers=kit).status_code == 200
    assert sent == [{"account": "Kit", "state": "pickup", "lat": 44.1, "lon": -72.4, "note": ""},
                    {"account": "Kit", "state": "ok", "lat": 44.1, "lon": -72.4, "note": "Sending where I am."}]
    for m, path in (("GET", "/api/safety"), ("POST", "/api/safety/status"), ("GET", "/api/simple/messages"), ("POST", "/api/simple/messages"),
                    ("POST", "/api/view"), ("GET", "/api/layers"), ("GET", "/plugins/safety/1.0.0/index.js")):
        assert client.request(m, path, headers=kit).status_code == 403, path
    assert client.get("/api/places/near", params={"lat": 44.1, "lon": -72.4}, headers=kit).status_code == 200
    assert client.get("/api/places/at", params={"lat": 44.1, "lon": -72.4}, headers=kit).status_code == 200       # "In X" on the child's view
    assert client.get("/", headers=kit).status_code in (200, 404)                                    # the page itself (built or not)


def test_the_live_stream_carries_only_what_each_may_see(client):
    rid = demo(client)
    s = client.app.state.store
    rx(s, rid, "family news", 1_800_000_000, channel=1, frm="!0000aa01", name="Alpha")
    sign_in(client, "Ann", "adult")
    client.put("/api/simple/access/Ann", json={"people": [], "channels": [[rid, 1]]}, headers=H)
    ann = {"Authorization": "Bearer " + client.app.state.auth.login("Ann", PW)}
    kit = sign_in(client, "Kit", "kid")
    hub = client.app.state.hub
    with client.websocket_connect("/ws", headers=ann) as ws:
        client.portal.call(lambda: hub.publish(rid, "status", {"state": "connected"}))
        client.portal.call(lambda: hub.publish(rid, "message", {"radio_id": rid, "channel": 2, "peer": None, "text": "town chatter"}))
        client.portal.call(lambda: hub.publish(rid, "message", {"radio_id": rid, "channel": 1, "peer": None, "text": "family news"}))
        got = json.loads(ws.receive_text())
        assert got["kind"] == "message" and got["data"]["channel"] == 1
    with client.websocket_connect("/ws", headers=kit) as ws:
        client.portal.call(lambda: hub.publish(rid, "message", {"radio_id": rid, "channel": 1, "peer": None, "text": "family news"}))
        client.portal.call(lambda: hub.publish(rid, "node", {"radio_id": rid, "node_id": "!0000aa01", "lat": 1, "lon": 2}))
        client.portal.call(lambda: hub.publish(None, "views", None))
        assert json.loads(ws.receive_text())["kind"] == "views"
    wait(lambda: len(hub.clients) == 0)                              # a closed tab leaves the hub though nothing it may see was sent


def test_accounts_with_either_level_and_their_views(client):
    for name, role in (("Ann", "adult"), ("Kit", "kid")):
        sign_in(client, name, role)
    rows = {a["name"]: a for a in client.get("/api/accounts", headers=H).json()}
    assert rows["Ann"]["role"] == "adult" and rows["Kit"]["role"] == "kid"
    assert client.post("/api/accounts", json={"name": "Zed", "role": "child", "password": PW}, headers=H).status_code == 400
    views = {a["name"]: a for a in client.get("/api/views", headers=H).json()["accounts"]}
    assert views["Ann"]["start"] == "simple" and views["Kit"]["start"] == "kids" and views["Ann"]["by_level"]
    assert client.put("/api/views/Ann", json={"start": "full"}, headers=H).status_code == 400
    ann = {"Authorization": "Bearer " + client.app.state.auth.login("Ann", PW)}
    assert client.get("/api/me", headers=ann).json()["view"]["mode"] == "simple"
    assert client.get("/api/view", headers=ann).json()["may_leave"] is False
    assert client.post("/api/view", json={"mode": "full"}, headers=ann).status_code == 403
    # an ordinary account's own choice of view still works
    sign_in(client, "Vic", "viewer")
    vic = {"Authorization": "Bearer " + client.app.state.auth.login("Vic", PW)}
    assert client.post("/api/view", json={"mode": "simple"}, headers=vic).json()["mode"] == "simple"
    # only adult accounts have a list of people and channels
    assert client.put("/api/simple/access/Kit", json={"people": []}, headers=H).status_code == 400
    assert client.get("/api/simple/access", headers=H).json()["accounts"] == [{"name": "Ann", "people": [], "channels": []}]
    # an ordinary account is not answered by the /api/simple routes
    assert client.get("/api/simple/state", headers=vic).status_code == 403


def test_other_sign_ins_refuse_both_levels():
    """A plugin that checks names and passwords (IRC, for one) never lets an adult or kid account in."""
    from meshfu.plugin_host.host import Ctx
    said = []
    for role, expect in (("adult", None), ("kid", None), ("viewer", {"name": "Sam", "role": "viewer"})):
        host = types.SimpleNamespace(store=types.SimpleNamespace(audit=lambda *a: said.append(a)), providers={"check_password": lambda n, p, h, r=role: {"name": "Sam", "role": r}})
        ctx = Ctx(host, "irc")
        ctx._check = lambda scope: None
        assert ctx.sign_in("Sam", "x") == expect
    assert len(said) == 2 and "refused" in said[0][1]


def test_a_message_an_adult_sends_carries_its_account_to_the_services(client):
    rid = demo(client)
    seen = []
    client.app.state.hub.listeners.append(lambda r, kind, data: seen.append(data) if kind == "message" and data.get("direction") == "tx" else None)
    ann = sign_in(client, "Ann", "adult")
    client.put("/api/simple/access/Ann", json={"people": [], "channels": [[rid, 1]]}, headers=H)
    assert client.post("/api/simple/messages", json={"radio": rid, "channel": 1, "text": "home soon"}, headers=ann).status_code == 200
    assert wait(lambda: next((d for d in seen if d["text"] == "home soon"), None))["account"] == "Ann"
    # the history keeps no account
    assert all("account" not in m for m in client.get("/api/radios/%s/messages?channel=1" % rid, headers=H).json())
