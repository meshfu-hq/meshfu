"""Sharing a contact (services/contact_card.py) and the email and SMS gateway (services/gateway.py)."""
import asyncio, json, time, types

import pytest
from fastapi.testclient import TestClient
from meshfu.api.app import create_app
from meshfu.config import Config
from meshfu.core.store import Store, PREFIX
from meshfu.drivers.base import RadioError
from meshfu.services import contact_card as K
from meshfu.services.gateway import Gateway, allowance, clean_allowance

H = {"Authorization": "Bearer tok"}
TITLES = {"meshtastic": "Meshtastic", "meshcore": "MeshCore"}


# ---- the card
def sam():
    return {"id": 1, "name": "Sam Lee; the 2nd", "phones": [{"number": "+15550100", "label": "mobile"}], "emails": ["sam@example.net"], "calls": ["K1ABC"],
            "lxmf": ["0123456789abcdef0123456789abcdef"], "notes": "Allergic to bees\nRadio on 2", "pending": [{"protocol": "meshcore", "node_id": "a1b2c3"}],
            "nodes": [{"radio": "mt1", "node_id": "!a1b2c3d4", "protocol": "meshtastic"}, {"radio": "sm1", "node_id": "+15550100", "protocol": "sms"},
                      {"radio": "mq1", "node_id": "!a1b2c3d4", "protocol": "meshtastic-mqtt"}]}


def test_only_the_name_unless_more_is_ticked():
    assert K.build(sam(), []) == {"name": "Sam Lee; the 2nd"}
    assert K.build(sam(), ["bogus"]) == {"name": "Sam Lee; the 2nd"}
    c = K.build(sam(), ["nodes", "phones"], keys={("meshtastic", "!a1b2c3d4"): "q8m2Zl0iB5D3v3Bmbbg6xQ7yX8UQx7c9Pq3b6WlKXg0="}, position=(44.26012345, -72.5754))
    # a phone heard through the SMS radio is not an identity; the same Meshtastic node heard over MQTT is one node
    assert c["nodes"] == [{"protocol": "meshtastic", "node_id": "!a1b2c3d4", "public_key": "q8m2Zl0iB5D3v3Bmbbg6xQ7yX8UQx7c9Pq3b6WlKXg0="},
                          {"protocol": "meshcore", "node_id": "a1b2c3"}]
    assert c["phones"] == [{"number": "+15550100", "label": "mobile"}] and "emails" not in c and "position" not in c and "notes" not in c


def test_the_mesh_line_goes_and_comes_back():
    every = K.build(sam(), list(K.FIELDS), position=(44.26012345, -72.5754))
    line = K.to_mesh(every, PREFIX)
    assert line.startswith("MFC1 n=Sam Lee%3B the 2nd;mt=!a1b2c3d4;mc=a1b2c3;tel=+15550100;em=sam@example.net;call=K1ABC;lx=0123")
    assert "pos=44.26012,-72.5754" in line and line.endswith("note=Allergic to bees%0ARadio on 2") and "\n" not in line
    back = K.parse_mesh(line, PREFIX)
    assert back["name"] == "Sam Lee; the 2nd" and back["notes"] == "Allergic to bees\nRadio on 2" and back["position"] == [44.26012, -72.5754]
    assert back["nodes"] == [{"protocol": "meshtastic", "node_id": "!a1b2c3d4"}, {"protocol": "meshcore", "node_id": "a1b2c3"}]
    assert back["phones"] == [{"number": "+15550100", "label": "mobile"}] and back["calls"] == ["K1ABC"]
    # the card's own keys win over a radio kind's two letters ("em" is also the Email radio's)
    with_email = dict(PREFIX, email="em")
    assert K.parse_mesh("MFC1 n=A;em=a@example.net", with_email) == {"name": "A", "emails": ["a@example.net"]}
    assert K.to_mesh({"name": "A", "nodes": [{"protocol": "email", "node_id": "a@example.net"}]}, with_email) == "MFC1 n=A"
    # what is not a card, or not valid on one, is left out
    assert K.parse_mesh("hello", PREFIX) is None and K.parse_mesh("MFC1 tel=+15550100", PREFIX) is None
    odd = K.parse_mesh("MFC1 n=X;tel=call me;em=nope;call=HELLO;zz=1;pos=99,1;mtk=short", PREFIX)
    assert odd == {"name": "X"}


def test_vcard_qr_and_plain_lines():
    card = K.build(sam(), ["phones", "nodes", "position"], position=(44.26, -72.57))
    v = K.to_vcard(card)
    assert v.startswith("BEGIN:VCARD") and "TEL;TYPE=CELL:+15550100" in v and "X-MESHFU-NODE:meshtastic:!a1b2c3d4" in v
    assert "Last known position on the card: 44.26\\, -72.57" in v.replace("\r\n ", "")
    assert K.qr_svg(v).lstrip().startswith("<?xml") or "<svg" in K.qr_svg(v)
    text = K.readable(card, TITLES)
    assert text.splitlines()[0] == "Contact: Sam Lee; the 2nd" and "Phone: +15550100" in text and "Meshtastic: !a1b2c3d4" in text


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


def test_a_card_made_sent_and_read_through_the_import(client):
    rid = client.post("/api/radios", json={"protocol": "demo", "conn": "x", "options": {"period": 3600}}, headers=H).json()["id"]
    nodes = wait(lambda: [n for n in client.get("/api/radios/%s/nodes" % rid, headers=H).json() if n["node_id"] != "!demo0000"])
    alpha, bravo = nodes[0]["node_id"], nodes[1]["node_id"]
    client.post("/api/people", json={"name": "Sam", "nodes": [{"radio": rid, "node_id": alpha}], "phones": [{"number": "+1 555 0100", "label": "mobile"}],
                                     "notes": "Medic"}, headers=H)
    client.post("/api/people", json={"name": "Kim", "nodes": [{"radio": rid, "node_id": bravo}]}, headers=H)
    people = {p["name"]: p for p in client.get("/api/people", headers=H).json()}
    assert people["Sam"]["gateway"] == {"sms": False, "email": False, "send": False, "limit": 6}
    c = client.post("/api/people/%d/card" % people["Sam"]["id"], json={"fields": ["phones"]}, headers=H).json()
    assert c["mesh"] == "MFC1 n=Sam;tel=+15550100" and c["mesh_bytes"] == len(c["mesh"]) and c["qr"] and "Medic" not in c["vcard"]
    out = client.post("/api/people/%d/share" % people["Sam"]["id"], json={"fields": ["phones", "nodes"], "to": people["Kim"]["id"], "radio": rid, "node_id": bravo}, headers=H)
    assert out.status_code == 200, out.text
    assert out.json()["text"] == "MFC1 n=Sam;tel=+15550100" and out.json()["message"]["peer"] == bravo     # a demo node is no identity
    bad = client.post("/api/people/%d/share" % people["Sam"]["id"], json={"fields": [], "to": people["Kim"]["id"], "radio": rid, "node_id": "!nobody"}, headers=H)
    assert bad.status_code == 400
    # received: read, then added only through the import's preview and apply
    r = client.post("/api/people/card/read", json={"text": "MFC1 n=Pat Doe;mt=!0badc0de;tel=+15550199;call=K1XYZ"}, headers=H).json()
    assert r["card"]["name"] == "Pat Doe" and "X-MESHFU-NODE:meshtastic:!0badc0de" in r["vcard"]
    assert "Pat Doe" not in [p["name"] for p in client.get("/api/people", headers=H).json()]
    plan = client.post("/api/people/import", json={"format": "vcf", "text": r["vcard"]}, headers=H).json()["rows"]
    assert plan[0]["action"] == "new"
    client.post("/api/people/import", json={"format": "vcf", "text": r["vcard"], "apply": True}, headers=H)
    pat = next(p for p in client.get("/api/people", headers=H).json() if p["name"] == "Pat Doe")
    assert pat["calls"] == ["K1XYZ"] and pat["pending"] == [{"protocol": "meshtastic", "node_id": "!0badc0de"}]
    assert client.post("/api/people/card/read", json={"text": "hello"}, headers=H).status_code == 400


def test_gateway_settings_and_allowances_are_for_admins(client):
    g = client.get("/api/gateway", headers=H).json()
    assert g["settings"] == {"on": False, "inbox": None, "confirm": True} and g["ways"] == {"sms": False, "email": False}
    pid = client.post("/api/people", json={"name": "Mom"}, headers=H).json()[0]["id"]
    assert client.put("/api/people/%d/gateway" % pid, json={"sms": True, "limit": 500}, headers=H).status_code == 400
    assert client.put("/api/people/%d/gateway" % pid, json={"sms": True, "limit": 3}, headers=H).json()["gateway"] == {"sms": True, "email": False, "send": False, "limit": 3}
    assert client.get("/api/gateway", headers=H).json()["people"][0]["gateway"]["sms"] is True
    assert client.put("/api/gateway", json={"on": True}, headers=H).json()["settings"]["on"] is True
    rid = client.post("/api/radios", json={"protocol": "demo", "conn": "x", "options": {"period": 3600}}, headers=H).json()["id"]
    wait(lambda: isinstance(client.get("/api/radios/%s/channels" % rid, headers=H).json(), list))
    # the demo radio's channel 0 is an open channel: never the gateway's
    r = client.put("/api/gateway", json={"inbox": {"radio": rid, "channel": 0}}, headers=H)
    assert r.status_code == 400 and "open channel" in r.json()["detail"]


# ---- the gateway itself, with stand-in radios
class Proc:
    def __init__(self, max_text=200, state="connected"):
        self.status, self.about = {"state": state}, {"max_text": max_text}


from meshfu.core.radios import Radios as RealRadios  # noqa: E402


class Radios:
    def __init__(self):
        self.hub = types.SimpleNamespace(listeners=[])
        self.sent, self.dark, self.procs, self.chans = [], False, {}, {}

    def is_dark(self):
        return self.dark

    def proc(self, rid):
        return self.procs.get(rid)

    def channels(self, rid):
        return self.chans.get(rid, [])

    call = {}                                    # radio -> call sign added to each message (station identification)

    def identify(self, rid, text):
        c = self.call.get(rid)
        return ((text + " de " + c) if text else "de " + c) if c else text

    text_room = RealRadios.text_room

    async def send_text(self, rid, text, channel=0, peer=None, relay=None, automatic=False, **_):
        if self.dark:
            raise RadioError("MeshFu is dark. Go live to send.")
        if self.procs[rid].about.get("refuse"):
            raise RadioError(self.procs[rid].about["refuse"])
        text = self.identify(rid, text)
        if len(text.encode()) > (self.procs[rid].about.get("max_text") or 200):
            raise RadioError("That message is too long for one packet.")
        self.sent.append({"radio": rid, "text": text, "channel": channel, "peer": peer, "relay": relay, "automatic": automatic})
        return self.sent[-1]


@pytest.fixture
def gw(tmp_path):
    store = Store(str(tmp_path / "g.db"))
    radios = Radios()
    mesh = store.add_radio("meshtastic", "serial:/dev/ttyACM0")["id"]
    sms = store.add_radio("sms", "sms:mm")["id"]
    mail = store.add_radio("email", "email:base@example.org")["id"]
    radios.procs = {mesh: Proc(200), sms: Proc(300), mail: Proc(4000)}
    store._run("INSERT INTO nodes (radio_id, node_id, long_name) VALUES (?,?,?)", (mesh, "!a1", "Alice's radio"))
    store._run("INSERT INTO nodes (radio_id, node_id, long_name) VALUES (?,?,?)", (mesh, "!b2", "Stranger"))
    alice = store.add_person("Alice", [{"radio": mesh, "node_id": "!a1"}])
    mom = store.add_person("Mom", phones=[{"number": "+15550100", "label": "mobile"}], emails=["mom@example.net"])
    store.add_person("Mo Smith")
    g = Gateway(store, radios)
    g.configure(on=True)
    return types.SimpleNamespace(g=g, store=store, radios=radios, mesh=mesh, sms=sms, mail=mail, alice=alice, mom=mom)


def allow(t, pid, **a):
    t.store.edit_person(pid, gateway=json.dumps(clean_allowance(a)))


def dm(t, text, node="!a1"):
    return {"direction": "rx", "peer": node, "from_id": node, "from_name": "radio", "text": text, "t": time.time()}


def run(coro):
    return asyncio.run(coro)


def test_nothing_is_allowed_at_first(gw):
    assert allowance(gw.store.person(gw.mom)) == {"sms": False, "email": False, "send": False, "limit": 6}
    run(gw.g.handle(gw.mesh, dm(gw, "@Mom hello")))
    assert [s["text"] for s in gw.radios.sent] == ["The gateway here is not open to you."]
    allow(gw, gw.alice, send=True)
    gw.radios.sent.clear()
    run(gw.g.handle(gw.mesh, dm(gw, "@Mom hello")))
    assert [s["text"] for s in gw.radios.sent] == ["Mom cannot be reached through the gateway now."]


def test_from_the_mesh_by_sms_and_the_answer_back(gw):
    allow(gw, gw.alice, send=True)
    allow(gw, gw.mom, sms=True, email=True)
    run(gw.g.handle(gw.mesh, dm(gw, "@mom: running late, home by six")))
    out, ok = gw.radios.sent
    assert out == {"radio": gw.sms, "text": "Alice (from the mesh): running late, home by six", "channel": 0, "peer": "+15550100",
                   "relay": "gateway|%s|!a1" % gw.mesh, "automatic": True}
    assert ok["peer"] == "!a1" and ok["text"] == "Sent to Mom by SMS." and ok["relay"] == "gateway"
    gw.radios.sent.clear()
    # Mom answers by SMS (the number written another way): back to Alice's node; a stranger's text stays where it is
    run(gw.g.handle(gw.sms, {"direction": "rx", "peer": "15550100", "from_id": "15550100", "text": "OK, drive safe", "t": time.time()}))
    run(gw.g.handle(gw.sms, {"direction": "rx", "peer": "+15559999", "from_id": "+15559999", "text": "spam", "t": time.time()}))
    assert gw.radios.sent == [{"radio": gw.mesh, "text": "Mom (SMS): OK, drive safe", "channel": 0, "peer": "!a1",
                               "relay": "gateway|%s|15550100" % gw.sms, "automatic": True}]
    assert [e["result"] for e in gw.g.view()["log"]][:2] == ["passed onto the mesh", "sent"]


def test_email_when_sms_is_not_allowed_and_long_answers_clipped(gw):
    allow(gw, gw.alice, send=True)
    allow(gw, gw.mom, email=True)
    run(gw.g.handle(gw.mesh, dm(gw, "@Mom where are you")))
    assert gw.radios.sent[0]["radio"] == gw.mail and gw.radios.sent[0]["peer"] == "mom@example.net" and gw.radios.sent[1]["text"] == "Sent to Mom by email."
    gw.radios.sent.clear()
    run(gw.g.handle(gw.mail, {"direction": "rx", "peer": "mom@example.net", "from_id": "Mom@Example.net", "text": "x" * 500, "t": time.time()}))
    assert len(gw.radios.sent[0]["text"].encode()) <= 200 and gw.radios.sent[0]["text"].startswith("Mom (email): xxx")
    # her SMS is not allowed: kept in its own conversation
    gw.radios.sent.clear()
    run(gw.g.handle(gw.sms, {"direction": "rx", "peer": "+15550100", "from_id": "+15550100", "text": "by text", "t": time.time()}))
    assert gw.radios.sent == []


def test_names_that_are_unclear_or_unknown(gw):
    allow(gw, gw.alice, send=True)
    run(gw.g.handle(gw.mesh, dm(gw, "@Mo hi")))            # "Mo" is not "Mom", and "Mo Smith" is not "Mo hi"
    run(gw.g.handle(gw.mesh, dm(gw, "@Zed hi")))
    run(gw.g.handle(gw.mesh, dm(gw, "@Mom")))
    texts = [s["text"] for s in gw.radios.sent]
    assert texts[0] == "More than one contact matches Mo: Mo Smith, Mom. Use more of the name."
    assert texts[1] == "No contact is called Zed." and texts[2] == "Nothing to send to Mom."
    gw.radios.sent.clear()
    run(gw.g.handle(gw.mesh, dm(gw, "no command here")))
    assert gw.radios.sent == []


def test_a_limit_an_hour_onto_the_mesh(gw):
    allow(gw, gw.alice, send=True)
    allow(gw, gw.mom, sms=True, limit=2)
    run(gw.g.handle(gw.mesh, dm(gw, "@Mom hi")))
    gw.radios.sent.clear()
    for i in range(4):
        run(gw.g.handle(gw.sms, {"direction": "rx", "peer": "+15550100", "from_id": "+15550100", "text": "reply %d" % i, "t": time.time()}))
    assert [s["text"] for s in gw.radios.sent] == ["Mom (SMS): reply 0", "Mom (SMS): reply 1"]
    assert gw.g.view()["log"][0]["result"] == "not passed on: over 2 an hour"


def test_with_no_exchange_open_only_a_private_channel_gets_it(gw):
    allow(gw, gw.mom, sms=True)
    run(gw.g.handle(gw.sms, {"direction": "rx", "peer": "+15550100", "from_id": "+15550100", "text": "anyone there?", "t": time.time()}))
    assert gw.radios.sent == []                         # no channel chosen: it stays in the SMS conversation
    gw.radios.chans[gw.mesh] = [{"index": 0, "name": "LongFast", "private": False, "fp": "aa"}, {"index": 2, "name": "Family", "private": True, "fp": "bb"}]
    with pytest.raises(RadioError, match="open channel"):
        gw.g.configure(inbox={"radio": gw.mesh, "channel": 0})
    gw.g.configure(inbox={"radio": gw.mesh, "channel": 2})
    run(gw.g.handle(gw.sms, {"direction": "rx", "peer": "+15550100", "from_id": "+15550100", "text": "anyone there?", "t": time.time()}))
    assert gw.radios.sent[0]["channel"] == 2 and gw.radios.sent[0]["peer"] is None and gw.radios.sent[0]["text"] == "Mom (SMS): anyone there?"
    gw.radios.chans[gw.mesh][1]["fp"] = "cc"            # the channel was re-keyed: nothing goes to it until chosen again
    gw.radios.sent.clear()
    run(gw.g.handle(gw.sms, {"direction": "rx", "peer": "+15550100", "from_id": "+15550100", "text": "again", "t": time.time()}))
    assert gw.radios.sent == []


def test_off_dark_and_its_own_messages_are_left_alone(gw):
    allow(gw, gw.alice, send=True)
    allow(gw, gw.mom, sms=True)

    async def through_events(m, rid):
        for f in gw.radios.hub.listeners:
            f(rid, "message", m)
        await asyncio.sleep(0.05)
    gw.g.configure(on=False)
    run(through_events(dm(gw, "@Mom hi"), gw.mesh))
    assert gw.radios.sent == []
    gw.g.configure(on=True)
    gw.radios.dark = True
    run(through_events(dm(gw, "@Mom hi"), gw.mesh))
    assert gw.radios.sent == []
    gw.radios.dark = False
    run(through_events(dict(dm(gw, "@Mom hi"), relay="gateway"), gw.mesh))
    assert gw.radios.sent == []
    run(through_events(dm(gw, "@Mom hi"), gw.mesh))
    assert [s["text"] for s in gw.radios.sent] == ["Alice (from the mesh): hi", "Sent to Mom by SMS."]
    # a refused send is said to the sender plainly
    gw.radios.sent.clear()
    gw.radios.procs[gw.sms].about["refuse"] = "The modem is not connected."
    run(gw.g.handle(gw.mesh, dm(gw, "@Mom hi")))
    assert [s["text"] for s in gw.radios.sent] == ["Not sent to Mom: The modem is not connected."]


def test_a_clipped_answer_leaves_room_for_the_call_sign(gw):
    """On a radio that adds " de CALL" to each message, text cut to the radio's limit would then be refused as too long."""
    gw.radios.call = {gw.mesh: "W1AW"}
    run(gw.g._answer(gw.mesh, "!a1", "x" * 400))
    (out,) = gw.radios.sent
    assert out["text"].endswith(" de W1AW") and len(out["text"].encode()) <= 200


def test_the_preferred_phone_counts_for_a_contact_from_the_list(gw):
    phones = [{"number": "+15550100", "label": "mobile"}, {"number": "+15550102", "label": "home"}]
    gw.store.edit_person(gw.mom, phones=phones, prefer=json.dumps({"phone": "+15550102"}))
    allow(gw, gw.mom, sms=True)
    person = next(p for p in gw.store.people() if p["name"] == "Mom")
    assert gw.g._way(person)[2] == "+15550102"
