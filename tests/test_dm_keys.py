"""Direct messages and the other node's key: newer Meshtastic firmware refuses a direct message to a node whose public
key the radio has not received (PKI_SEND_FAIL_PUBLIC_KEY) and sends nothing. MeshFu puts a key it already knows into the
radio, or asks the node for it and keeps the message back until it arrives (the demo radio's "pki" option acts so)."""
import time

from test_services import H, client, wait  # noqa: F401  (the fixture)


def add(client, conn, **opts):
    rid = client.post("/api/radios", json={"protocol": "demo", "conn": conn, "options": dict({"period": 3600, "pki": True}, **opts)}, headers=H).json()["id"]
    wait(lambda: next(r for r in client.get("/api/radios", headers=H).json() if r["id"] == rid)["status"]["state"] == "connected")
    return rid


def msgs(client, rid, peer):
    return client.get("/api/radios/%s/messages?peer=%s" % (rid, peer), headers=H).json()


def test_a_message_waits_for_the_key_then_goes_as_the_same_message(client):
    rid = add(client, "k1", answer_after=0.4)
    m = client.post("/api/radios/%s/messages" % rid, json={"text": "meet at the ridge", "peer": "!demo0001"}, headers=H).json()
    assert m["ack"].startswith("waiting") and m["packet_id"] is None          # nothing was sent yet
    done = wait(lambda: (lambda r: r if r and r[0]["ack"] == "delivered" else None)(msgs(client, rid, "!demo0001")))
    assert len(done) == 1 and done[0]["id"] == m["id"] and done[0]["packet_id"]  # the same message, now with its packet id
    # the key is there now: the next one goes at once
    n = client.post("/api/radios/%s/messages" % rid, json={"text": "on my way", "peer": "!demo0001"}, headers=H).json()
    assert not n["ack"].startswith("waiting") and n["packet_id"]


def test_a_key_meshfu_already_knows_is_put_into_the_radio(client):
    a = add(client, "k2", answer_after=0.1)
    client.post("/api/radios/%s/messages" % a, json={"text": "hello", "peer": "!demo0002"}, headers=H)
    wait(lambda: msgs(client, a, "!demo0002")[0]["ack"] == "delivered")       # radio a learned the key of !demo0002
    b = add(client, "k3", silent=["!demo0002"])                               # radio b would never hear an answer
    m = client.post("/api/radios/%s/messages" % b, json={"text": "hello from b", "peer": "!demo0002"}, headers=H).json()
    assert not m["ack"].startswith("waiting") and m["packet_id"]              # sent at once: the key came from MeshFu's records
    wait(lambda: msgs(client, b, "!demo0002")[0]["ack"] == "delivered")


def test_no_key_in_time_and_ask_again(client):
    client.app.state.radios.key_wait = 0.6
    rid = add(client, "k4", silent=["!demo0003"])
    m = client.post("/api/radios/%s/messages" % rid, json={"text": "anyone?", "peer": "!demo0003"}, headers=H).json()
    assert m["ack"].startswith("waiting")
    wait(lambda: msgs(client, rid, "!demo0003")[0]["ack"] == "failed: KEY_NOT_RECEIVED")
    again = client.post("/api/radios/%s/messages/%d/ask-again" % (rid, m["id"]), headers=H)
    assert again.status_code == 200 and again.json()["ack"].startswith("waiting")
    wait(lambda: msgs(client, rid, "!demo0003")[0]["ack"] == "failed: KEY_NOT_RECEIVED")
    assert len(msgs(client, rid, "!demo0003")) == 1                            # still one message, never sent
    assert client.post("/api/radios/%s/messages/999999/ask-again" % rid, headers=H).status_code == 409


def test_opening_a_conversation_fetches_the_key_before_the_first_message(client):
    """The first message to a new contact must not wait: the key is asked for when the conversation is opened, so it
    is usually there by the time the message is written. Opening it again does not ask the node again."""
    rid = add(client, "k6", answer_after=0.4)
    radios = client.app.state.radios
    first = client.post("/api/radios/%s/keys/ready" % rid, json={"peer": "!demo0003"}, headers=H).json()
    assert (first["needed"], first["ready"], first["asked"]) == (True, False, True)
    assert abs(first["asked_at"] - time.time()) < 5 and first["ask_again_at"] == first["asked_at"] + 12 * 3600     # the page says when
    when = radios._key_asked[(rid, "!demo0003")]
    again = client.post("/api/radios/%s/keys/ready" % rid, json={"peer": "!demo0003"}, headers=H).json()
    assert again["asked"] and radios._key_asked[(rid, "!demo0003")] == when            # not asked twice
    wait(lambda: client.post("/api/radios/%s/keys/ready" % rid, json={"peer": "!demo0003"}, headers=H).json()["ready"])
    m = client.post("/api/radios/%s/messages" % rid, json={"text": "first words", "peer": "!demo0003"}, headers=H).json()
    assert not m["ack"].startswith("waiting") and m["packet_id"]                       # the first message goes at once
    # sending straight after opening (the answer still on its way): the message waits, and the node is not asked twice
    client.post("/api/radios/%s/keys/ready" % rid, json={"peer": "!demo0004"}, headers=H)
    when = radios._key_asked[(rid, "!demo0004")]
    m = client.post("/api/radios/%s/messages" % rid, json={"text": "quick", "peer": "!demo0004"}, headers=H).json()
    assert m["ack"].startswith("waiting") and radios._key_asked[(rid, "!demo0004")] == when
    wait(lambda: msgs(client, rid, "!demo0004")[0]["ack"] == "delivered")
    # a radio set to send direct messages without keys (as a licensed amateur radio is): ready at once, nobody is asked
    plain = client.post("/api/radios", json={"protocol": "demo", "conn": "k7", "options": {"period": 3600}}, headers=H).json()["id"]
    wait(lambda: next(r for r in client.get("/api/radios", headers=H).json() if r["id"] == plain)["status"]["state"] == "connected")
    assert client.post("/api/radios/%s/keys/ready" % plain, json={"peer": "!demo0001"}, headers=H).json() == {"needed": True, "ready": True, "asked": False}
    assert (plain, "!demo0001") not in radios._key_asked


def test_keys_ahead_of_time_off_at_first_then_for_contacts_or_nodes_heard_directly(client):
    rid = add(client, "k8", answer_after=0.2)
    radios, store = client.app.state.radios, client.app.state.radios.store
    wait(lambda: len(client.get("/api/radios/%s/nodes" % rid, headers=H).json()) >= 5)
    assert client.get("/api/radios/%s/keys" % rid, headers=H).json() == {"mode": "off", "mqtt": False, "mqtt_sources": 0, "applies": True, "code": True,
                                                                        "keep": False, "keep_applies": True, "keep_note": ""}
    assert client.portal.call(radios.collect_keys) == []                               # off: nothing is asked by itself
    assert client.put("/api/radios/%s/keys" % rid, json={"mode": "everyone"}, headers=H).status_code == 400
    client.post("/api/people", json={"name": "Ann", "nodes": [{"radio": rid, "node_id": "!demo0002"}]}, headers=H)
    assert client.put("/api/radios/%s/keys" % rid, json={"mode": "contacts"}, headers=H).json()["mode"] == "contacts"
    assert client.portal.call(radios.collect_keys) == [(rid, "!demo0002")]             # the contact's node, and only it
    assert client.portal.call(radios.collect_keys) == []                               # paced: not again within minutes
    radios.collect_every = 0
    wait(lambda: client.post("/api/radios/%s/keys/ready" % rid, json={"peer": "!demo0002"}, headers=H).json()["ready"])
    assert client.portal.call(radios.collect_keys) == []                               # it has that key now, and no other contact
    # every node heard directly: one at a time, each once a day, never one heard long ago or through other nodes
    store._run("UPDATE nodes SET hops=0 WHERE radio_id=? AND node_id IN ('!demo0001', '!demo0003', '!demo0004')", (rid,))
    store._run("UPDATE nodes SET hops=2 WHERE radio_id=? AND node_id='!demo0005'", (rid,))
    store._run("UPDATE nodes SET last_heard=? WHERE radio_id=? AND node_id='!demo0004'", (time.time() - 3 * 3600, rid))
    client.put("/api/radios/%s/keys" % rid, json={"mode": "direct"}, headers=H)
    got = [client.portal.call(radios.collect_keys) for _ in range(3)]
    assert sorted(x[0][1] for x in got if x) == ["!demo0001", "!demo0003"] and got[2] == []
    client.put("/api/radios/%s/keys" % rid, json={"mode": "off"}, headers=H)
    assert client.get("/api/radios/%s/keys" % rid, headers=H).json()["mode"] == "off" and not (store.pref("key_collect") or {})


# ---- contact codes: a link or QR code that carries a node's key (services/contact_codes.py)
def test_a_contact_code_gives_the_key_with_no_radio_traffic(client):
    from meshfu.drivers.demo import DemoDriver
    rid = add(client, "k9", silent=["!demo0004"])                             # that node would never answer when asked
    code = DemoDriver.code_for("!demo0004", "Dana Field", "DANA")
    seen = client.post("/api/contact-code/read", json={"text": code}, headers=H).json()
    assert (seen["kind"], seen["node_id"], seen["long_name"], seen["person"]) == ("demo", "!demo0004", "Dana Field", None)
    assert seen["radios"] == [{"id": rid, "label": seen["radios"][0]["label"], "connected": True, "own": False, "has": "none"}]
    assert not client.app.state.radios.store.node(rid, "!demo0004").get("public_key")   # reading changes nothing
    out = client.post("/api/contact-code/add", json={"text": code, "name": "Dana"}, headers=H).json()
    assert out["person"]["name"] == "Dana" and out["new"] and out["radios"] == [{"id": rid, "label": seen["radios"][0]["label"], "in_radio": True}]
    row = client.app.state.radios.store.node(rid, "!demo0004")
    assert row["public_key"] == seen["public_key"] and row["key_from"] == "code" and row["person_id"] == out["person"]["id"] and row["long_name"] == "Dana Field"
    # the first message goes at once, and nobody was asked for anything
    ready = client.post("/api/radios/%s/keys/ready" % rid, json={"peer": "!demo0004"}, headers=H).json()
    assert ready == {"needed": True, "ready": True, "asked": False, "from": "code"}
    m = client.post("/api/radios/%s/messages" % rid, json={"text": "hello Dana", "peer": "!demo0004"}, headers=H).json()
    assert not m["ack"].startswith("waiting") and m["packet_id"] and (rid, "!demo0004") not in client.app.state.radios._key_asked
    # read again: the radio has this key, and the node is Dana's; added again: the same contact, not a second one
    again = client.post("/api/contact-code/read", json={"text": code}, headers=H).json()
    assert again["radios"][0]["has"] == "same" and again["person"] == out["person"]
    twice = client.post("/api/contact-code/add", json={"text": code}, headers=H).json()
    assert twice["person"] == out["person"] and not twice["new"]
    assert sum(1 for p in client.get("/api/people", headers=H).json() if p["name"] == "Dana") == 1
    # a second radio gets the same code: the node is Dana's there too, as the reading says, not a second contact
    other = add(client, "k9b")
    again = client.post("/api/contact-code/read", json={"text": code}, headers=H).json()
    assert again["person"] == out["person"] and {r["id"]: r["has"] for r in again["radios"]} == {rid: "same", other: "none"}
    third = client.post("/api/contact-code/add", json={"text": code, "radios": [other], "name": "Someone else"}, headers=H).json()
    assert third["person"] == out["person"] and not third["new"] and client.app.state.radios.store.node(other, "!demo0004")["person_id"] == out["person"]["id"]
    assert [p["name"] for p in client.get("/api/people", headers=H).json()] == ["Dana"]


def test_a_key_from_a_code_stays_and_bad_codes_are_refused_in_plain_words(client):
    import base64
    from meshfu.drivers.demo import DemoDriver
    rid = add(client, "k10")
    store = client.app.state.radios.store
    other = base64.b64encode(bytes(32 * [7])).decode()
    code = DemoDriver.code_for("!demo0002", "Bo", "BO", key=other)
    client.post("/api/contact-code/add", json={"text": code}, headers=H)
    assert store.node(rid, "!demo0002")["public_key"] == other
    # other details heard later, with another key: the key from the code stays, as it does in the radio itself
    client.post("/api/radios/%s/call" % rid, json={"method": "hear_node", "args": {"node_id": "!demo0002", "key": base64.b64encode(bytes(32 * [9])).decode()}}, headers=H)
    wait(lambda: store._one("SELECT COUNT(*) AS n FROM packets WHERE radio_id=? AND src='!demo0002' AND kind='nodeinfo'", (rid,))["n"] >= 2)
    row = store.node(rid, "!demo0002")
    assert row["public_key"] == other and row["key_from"] == "code"
    assert client.post("/api/contact-code/read", json={"text": DemoDriver.code_for("!demo0002", "Bo", "BO")}, headers=H).json()["radios"][0]["has"] == "other"
    for text, word in (("", "Paste a contact link"), ("hello there", "not a demo contact code"), ("meshfu-demo://v/#!!", "could not be read"), ("x" * 5000, "too long")):
        r = client.post("/api/contact-code/read", json={"text": text}, headers=H)
        assert r.status_code == 400 and word in r.json()["detail"], r.json()
    # a radio's own code is not a contact of that radio
    own = client.get("/api/radios/%s/contact-code" % rid, headers=H).json()
    assert own["node_id"] == "!demo0000" and own["link"].startswith("meshfu-demo://v/#") and own["qr"].lstrip().startswith("<?xml")
    assert client.post("/api/contact-code/read", json={"text": own["link"]}, headers=H).json()["radios"][0]["own"]
    r = client.post("/api/contact-code/add", json={"text": own["link"]}, headers=H)
    assert r.status_code == 400 and "own code" in r.json()["detail"]


def test_keys_that_came_over_mqtt_are_used_only_on_a_radio_set_to_it(client):
    import base64
    radios, store = client.app.state.radios, client.app.state.radios.store
    src = add(client, "k11")                                                  # stands for an MQTT connection: it hears details through MQTT
    rid = add(client, "k12", silent=["!demo0005"])
    key = base64.b64encode(bytes(32 * [5])).decode()
    client.post("/api/radios/%s/call" % src, json={"method": "hear_node", "args": {"node_id": "!demo0005", "key": key, "via": "mqtt"}}, headers=H)
    wait(lambda: (store.node(src, "!demo0005") or {}).get("public_key") == key)
    assert store.node(src, "!demo0005")["key_from"] == "mqtt"
    view = client.get("/api/radios/%s/keys" % rid, headers=H).json()
    assert view["mqtt"] is False and view["mqtt_sources"] == 1                # off unless set
    m = client.post("/api/radios/%s/messages" % rid, json={"text": "one", "peer": "!demo0005"}, headers=H).json()
    assert m["ack"].startswith("waiting")                                     # the key from MQTT is not used
    assert client.put("/api/radios/%s/keys" % rid, json={"mqtt": True}, headers=H).json()["mqtt"] is True
    ready = client.post("/api/radios/%s/keys/ready" % rid, json={"peer": "!demo0005"}, headers=H).json()
    assert ready["ready"] and ready["from"] == "mqtt"                         # used now, and the page is told where it came from
    assert store.node(rid, "!demo0005")["key_from"] == "mqtt"
    wait(lambda: not msgs(client, rid, "!demo0005")[0]["ack"].startswith("waiting"))   # what waited has gone
    # the node's own details heard over the air with another key: that key takes the place of the one from MQTT
    air = base64.b64encode(bytes(32 * [6])).decode()
    client.post("/api/radios/%s/call" % rid, json={"method": "hear_node", "args": {"node_id": "!demo0005", "key": air}}, headers=H)
    wait(lambda: store.node(rid, "!demo0005")["public_key"] == air)
    assert store.node(rid, "!demo0005")["key_from"] is None
    assert "from" not in client.post("/api/radios/%s/keys/ready" % rid, json={"peer": "!demo0005"}, headers=H).json()
    # and a key through MQTT never takes the place of one heard over the air
    client.post("/api/radios/%s/call" % rid, json={"method": "hear_node", "args": {"node_id": "!demo0005", "key": key, "via": "mqtt"}}, headers=H)
    wait(lambda: store._one("SELECT COUNT(*) AS n FROM packets WHERE radio_id=? AND src='!demo0005' AND via='mqtt'", (rid,))["n"] >= 1)
    assert store.node(rid, "!demo0005")["public_key"] == air and store.node(rid, "!demo0005")["key_from"] is None
    client.put("/api/radios/%s/keys" % rid, json={"mqtt": False}, headers=H)
    assert not (store.pref("key_mqtt") or {})


def test_which_stored_key_is_offered_to_a_radio():
    from meshfu.core.store import Store
    s = Store(":memory:")
    for rid, kind in (("mt1", "meshtastic"), ("mt2", "meshtastic"), ("mq1", "meshtastic-mqtt")):
        s._run("INSERT INTO radios (id, protocol, conn, label, created) VALUES (?,?,?,?,?)", (rid, kind, "x", rid, time.time()))
    s.record_packet("mq1", {"dir": "rx", "via": "mqtt", "src": "!0000000a", "kind": "nodeinfo", "facts": [{"fact": "node", "node_id": "!0000000a", "public_key": "TVFUVA=="}]})
    assert s.known_key("!0000000a", "meshtastic") is None                     # heard only over MQTT: not offered
    assert s.known_key("!0000000a", "meshtastic", mqtt=("meshtastic-mqtt",))["key_from"] == "mqtt"
    s.record_packet("mt1", {"dir": "rx", "via": "radio", "src": "!0000000a", "kind": "nodeinfo", "facts": [{"fact": "node", "node_id": "!0000000a", "public_key": "QUlS"}]})
    for mqtt in ((), ("meshtastic-mqtt",)):                                   # heard over the air too: that one, whatever MQTT says
        k = s.known_key("!0000000a", "meshtastic", mqtt=mqtt)
        assert (k["public_key"], k["key_from"]) == ("QUlS", None)
    s.record_packet("mt2", {"nolog": True, "facts": [{"fact": "node", "node_id": "!0000000a", "public_key": "Q09ERQ==", "key_from": "code", "heard": False}]})
    assert s.known_key("!0000000a", "meshtastic")["public_key"] == "Q09ERQ=="  # from a contact code: first of all


def test_a_radio_that_dropped_the_node_unnoticed_is_given_the_key_again_and_the_message_goes(client):
    """Seen on a real radio: its own node list had dropped a node (forgotten there, or pushed out when the list was full)
    while this program still believed it held that node's key. The radio then refuses the message
    (PKI_SEND_FAIL_PUBLIC_KEY) and nothing goes on the air. Once, by itself, MeshFu puts the key back and the same
    message goes; with no key of its own, it asks the node and the message waits for it."""
    import base64
    radios, store = client.app.state.radios, client.app.state.radios.store
    rid = add(client, "k13", stale=["!demo0002", "!demo0003"], answer_after=0.3)
    key = base64.b64encode(bytes(32 * [2])).decode()
    client.post("/api/radios/%s/call" % rid, json={"method": "hear_node", "args": {"node_id": "!demo0002", "key": key}}, headers=H)
    wait(lambda: (store.node(rid, "!demo0002") or {}).get("public_key") == key)        # MeshFu holds this node's key
    m = client.post("/api/radios/%s/messages" % rid, json={"text": "are you there", "peer": "!demo0002"}, headers=H).json()
    assert m["packet_id"] and not m["ack"].startswith("waiting")                       # it was thought ready
    done = wait(lambda: (lambda r: r if r and r[0]["ack"] == "delivered" else None)(msgs(client, rid, "!demo0002")))
    assert len(done) == 1 and done[0]["id"] == m["id"] and done[0]["packet_id"] != m["packet_id"]   # the same message, sent again
    assert (rid, "!demo0002") not in radios._key_asked                                  # with the key MeshFu held: nobody was asked
    # a node MeshFu holds no key for: asked, the message waits, then goes
    n = client.post("/api/radios/%s/messages" % rid, json={"text": "and you", "peer": "!demo0003"}, headers=H).json()
    done = wait(lambda: (lambda r: r if r and r[0]["ack"] == "delivered" else None)(msgs(client, rid, "!demo0003")))
    assert len(done) == 1 and done[0]["id"] == n["id"] and (rid, "!demo0003") in radios._key_asked
    # the next message to each goes at once
    again = client.post("/api/radios/%s/messages" % rid, json={"text": "good", "peer": "!demo0002"}, headers=H).json()
    wait(lambda: msgs(client, rid, "!demo0002")[-1]["ack"] == "delivered")
    assert again["packet_id"] and len(msgs(client, rid, "!demo0002")) == 2


def test_a_message_the_radio_never_reported_on_becomes_not_confirmed(client):
    """Seen on real radios: the firmware dropped a text without a word (a second one within two seconds) and it stayed
    "pending" for good, with nothing to press. After a while with no word it is marked not confirmed, which offers
    Resend; a word from the radio that comes later still stands; a radio kind that does not report on every text is
    left alone."""
    from meshfu.core import radios as R
    rid = add(client, "nw1", pki=False)
    radios = client.app.state.radios
    quiet = client.post("/api/radios/%s/messages" % rid, json={"text": "[no word] are you there", "channel": 0}, headers=H).json()
    heard = client.post("/api/radios/%s/messages" % rid, json={"text": "hello all", "channel": 0}, headers=H).json()
    wait(lambda: next(m for m in client.get("/api/radios/%s/messages?channel=0" % rid, headers=H).json() if m["id"] == heard["id"])["ack"] == "sent")
    assert quiet["ack"] == "pending"
    assert radios.give_up_unconfirmed() == []                                 # too soon: the radio may still say
    out = radios.give_up_unconfirmed(now=time.time() + R.WORD_WITHIN_S + 5)
    assert [m["id"] for m in out] == [quiet["id"]] and out[0]["ack"] == R.NO_WORD
    rows = {m["id"]: m["ack"] for m in client.get("/api/radios/%s/messages?channel=0" % rid, headers=H).json()}
    assert rows[quiet["id"]] == "failed: NO_WORD" and rows[heard["id"]] == "sent"
    assert radios.give_up_unconfirmed(now=time.time() + R.WORD_WITHIN_S + 5) == []          # once
    # the radio's own word, late, replaces the mark
    store = client.app.state.store
    radios.record(rid, {"dir": "rx", "via": "radio", "kind": "routing", "facts": [{"fact": "ack", "packet_id": quiet["packet_id"], "ack": "sent"}]})
    assert store.message(quiet["id"])["ack"] == "sent"
    # a kind that does not report on every text keeps its "pending"
    again = client.post("/api/radios/%s/messages" % rid, json={"text": "[no word] second", "channel": 0}, headers=H).json()
    p = radios.host.get(rid)
    p.about = dict(p.about, capabilities=[c for c in p.about["capabilities"] if c != "acks_always"])
    assert radios.give_up_unconfirmed(now=time.time() + R.WORD_WITHIN_S + 5) == [] and store.message(again["id"])["ack"] == "pending"


def test_a_node_is_asked_for_its_key_once_in_12_hours_and_that_is_remembered(client):
    """Firmware source (NodeInfoModule): a node answers one asker's request for its details once in 12 hours, and a
    request it ignores starts that time over. So asking again sooner only puts the answer off. MeshFu asks once by
    itself, remembers it across a restart, and a person's "Request again" asks once more after a quarter of an hour."""
    from meshfu.core import radios as R
    radios, store = client.app.state.radios, client.app.state.radios.store
    radios.key_wait = 0.5
    rid = add(client, "ka1", silent=["!demo0003"])
    count = lambda: client.post("/api/radios/%s/call" % rid, json={"method": "asks", "args": {}}, headers=H).json()["result"]
    m = client.post("/api/radios/%s/messages" % rid, json={"text": "one", "peer": "!demo0003"}, headers=H).json()
    assert m["ack"].startswith("waiting") and count() == 1
    client.post("/api/radios/%s/messages" % rid, json={"text": "two", "peer": "!demo0003"}, headers=H)
    for _ in range(3):
        client.post("/api/radios/%s/keys/ready" % rid, json={"peer": "!demo0003"}, headers=H)
    assert count() == 1                                                         # sending again and opening the conversation: not asked again
    when = radios.asked_at(rid, "!demo0003")
    assert store.pref("key_asked") == {"%s\t!demo0003" % rid: when}             # kept: a restart does not ask again
    radios._key_asked.clear(); radios._asked_read = False
    assert radios.asked_at(rid, "!demo0003") == when
    # "Request again" within a quarter of an hour waits again without asking; after it, it asks once more
    wait(lambda: msgs(client, rid, "!demo0003")[0]["ack"] == "failed: KEY_NOT_RECEIVED")
    again = client.post("/api/radios/%s/messages/%d/ask-again" % (rid, m["id"]), headers=H).json()
    assert again["ack"].startswith("waiting") and count() == 1
    radios._key_asked[(rid, "!demo0003")] = when - R.KEY_ASK_PRESSED_S - 1
    wait(lambda: msgs(client, rid, "!demo0003")[0]["ack"] == "failed: KEY_NOT_RECEIVED")
    client.post("/api/radios/%s/messages/%d/ask-again" % (rid, m["id"]), headers=H)
    assert count() == 2
    # by itself only when 12 hours have passed since the last time
    radios._key_asked[(rid, "!demo0003")] = time.time() - R.KEY_ASK_EVERY_S + 60
    client.post("/api/radios/%s/keys/ready" % rid, json={"peer": "!demo0003"}, headers=H)
    assert count() == 2
    radios._key_asked[(rid, "!demo0003")] = time.time() - R.KEY_ASK_EVERY_S - 60
    out = client.post("/api/radios/%s/keys/ready" % rid, json={"peer": "!demo0003"}, headers=H).json()
    assert count() == 3 and out["asked"] and abs(out["asked_at"] - time.time()) < 5
    # a person asking through the node's own menu counts too
    client.post("/api/radios/%s/nodes/!demo0004/tool" % rid, json={"name": "nodeinfo"}, headers=H)
    assert abs(radios.asked_at(rid, "!demo0004") - time.time()) < 5


def test_a_node_that_announces_another_key_is_said_and_a_person_decides(client):
    """Seen on a real radio: it keeps the first key it has for a node and drops details that carry another, so after a
    node's keys change, messages to it are written with the old key and cannot be read, and nothing said why. The key
    the radio uses stays the one kept; the other is noted, the conversation says so, and a person chooses: use the new
    key (it is put into the radio), or keep the old one."""
    import base64
    radios, store = client.app.state.radios, client.app.state.radios.store
    rid = add(client, "kc1")
    old, new, third = (base64.b64encode(bytes(32 * [n])).decode() for n in (7, 8, 9))
    hear = lambda node, key: client.post("/api/radios/%s/call" % rid, json={"method": "hear_node", "args": {"node_id": node, "key": key}}, headers=H)
    ready = lambda node: client.post("/api/radios/%s/keys/ready" % rid, json={"peer": node}, headers=H).json()
    hear("!demo0002", old)
    wait(lambda: (store.node(rid, "!demo0002") or {}).get("public_key") == old)
    assert "changed" not in ready("!demo0002")
    hear("!demo0002", old)                                                      # the same key again: nothing to say
    assert not store.node(rid, "!demo0002")["key_new"]
    hear("!demo0002", new)
    n = wait(lambda: (lambda r: r if r.get("key_new") else None)(store.node(rid, "!demo0002")))
    assert n["public_key"] == old and n["key_new"] == new and n["key_new_t"] > 0   # the key in use stays; the other is noted
    state = ready("!demo0002")
    assert state["changed"] and state["ready"] and abs(state["changed_at"] - time.time()) < 10
    # keep the old one: said no more for that key, said again for yet another
    assert client.post("/api/radios/%s/nodes/!demo0002/key" % rid, json={"use": "maybe"}, headers=H).status_code == 400
    kept = client.post("/api/radios/%s/nodes/!demo0002/key" % rid, json={"use": "old"}, headers=H).json()
    assert kept["public_key"] == old and "changed" not in ready("!demo0002")
    hear("!demo0002", new)
    time.sleep(0.3)
    assert "changed" not in ready("!demo0002")
    hear("!demo0002", third)
    wait(lambda: store.node(rid, "!demo0002")["key_new"] == third)
    assert ready("!demo0002")["changed"]
    # use the new one: it goes into the radio and is the key kept
    used = client.post("/api/radios/%s/nodes/!demo0002/key" % rid, json={"use": "new"}, headers=H).json()
    assert used["public_key"] == third and not used["key_new"] and "changed" not in ready("!demo0002")
    assert client.post("/api/radios/%s/call" % rid, json={"method": "key_of", "args": {"node_id": "!demo0002"}}, headers=H).json()["result"] == third
    assert client.post("/api/radios/%s/nodes/!demo0002/key" % rid, json={"use": "new"}, headers=H).status_code == 409     # nothing to decide now
    assert any(a["what"] == "node key" for a in store.audit_list())
    # a key from a contact code: another key over the air is said too, and the code's key stays until decided
    from meshfu.drivers.demo import DemoDriver
    assert client.post("/api/contact-code/add", json={"text": DemoDriver.code_for("!demo0004", "Delta", "D", key=old)}, headers=H).status_code == 200
    assert store.node(rid, "!demo0004")["key_from"] == "code"
    hear("!demo0004", new)
    n = wait(lambda: (lambda r: r if r.get("key_new") else None)(store.node(rid, "!demo0004")))
    assert n["public_key"] == old and n["key_from"] == "code" and n["key_new"] == new
    used = client.post("/api/radios/%s/nodes/!demo0004/key" % rid, json={"use": "new"}, headers=H).json()
    assert used["public_key"] == new and used["key_from"] is None and not used["key_new"]
    # the radio's own list is what the radio uses: when it reports another key, that one is kept and nothing is asked
    hear("!demo0003", old)
    wait(lambda: (store.node(rid, "!demo0003") or {}).get("public_key") == old)
    radios.record(rid, {"nolog": True, "facts": [{"fact": "node", "node_id": "!demo0003", "public_key": new, "heard": False}]})
    n = store.node(rid, "!demo0003")
    assert n["public_key"] == new and not n["key_new"]


def test_contacts_nodes_are_kept_in_the_radios_list_only_when_set(client):
    """A radio's own list of nodes is short (measured: 200 places, 395 nodes heard); when it is full the radio drops the
    node it has not heard for longest, with its key, and never a favorite. Off unless set. When set, the nodes of people
    in Contacts are marked as favorites, a few at a time, each once; a radio that gives favorites another meaning
    (Client Base) is left alone and its Radio tab says why."""
    radios = client.app.state.radios
    rid = add(client, "kf1", absent=["!demo0005"])
    wait(lambda: len(client.get("/api/radios/%s/nodes" % rid, headers=H).json()) >= 5)
    client.post("/api/people", json={"name": "Ann", "nodes": [{"radio": rid, "node_id": "!demo0002"}, {"radio": rid, "node_id": "!demo0005"}]}, headers=H)
    client.post("/api/people", json={"name": "Bo", "nodes": [{"radio": rid, "node_id": "!demo0003"}]}, headers=H)
    assert client.portal.call(radios.keep_contacts_step) == []                       # off: the radio is not written to
    assert client.put("/api/radios/%s/keys" % rid, json={"keep": True}, headers=H).json()["keep"] is True
    got = client.portal.call(radios.keep_contacts_step)
    assert sorted(n for _, n in got) == ["!demo0002", "!demo0003"]                   # the contacts' nodes the radio has; not the one it lacks
    assert client.portal.call(radios.keep_contacts_step) == []                       # each once
    client.post("/api/people", json={"name": "Cy", "nodes": [{"radio": rid, "node_id": "!demo0004"}]}, headers=H)
    assert client.portal.call(radios.keep_contacts_step) == [(rid, "!demo0004")]     # a contact added later
    assert client.put("/api/radios/%s/keys" % rid, json={"keep": False}, headers=H).json()["keep"] is False
    client.post("/api/people", json={"name": "Di", "nodes": [{"radio": rid, "node_id": "!demo0001"}]}, headers=H)
    assert client.portal.call(radios.keep_contacts_step) == []
    assert any(a["what"] == "contacts kept in the radio's list" for a in client.app.state.store.audit_list())
    # a Client Base radio: nothing is set, and the reason is shown
    base = add(client, "kf2", base=True)
    wait(lambda: len(client.get("/api/radios/%s/nodes" % base, headers=H).json()) >= 5)
    client.post("/api/people", json={"name": "Ed", "nodes": [{"radio": base, "node_id": "!demo0002"}]}, headers=H)
    client.put("/api/radios/%s/keys" % base, json={"keep": True}, headers=H)
    assert client.portal.call(radios.keep_contacts_step) == []
    assert "Client Base" in client.get("/api/radios/%s/keys" % base, headers=H).json()["keep_note"]


def _stand_in(dark=None):
    """A store, a Radios and a stand-in radio that has the key and counts what it is asked to send (nothing on the air)."""
    import asyncio
    from meshfu.core.store import Store
    from meshfu.core.radios import Radios, WAITING

    class Hub:
        def __init__(s):
            s.listeners = []

        def publish(s, *a):
            for f in list(s.listeners):
                f(*a)

    class P:
        about = {"extras": ["has_key"], "protocol": "demo"}
        status = {"state": "connected", "me": {"id": "!me"}}
        sends = 0

        async def call(s, m, timeout=30, **k):
            await asyncio.sleep(0.05)
            if m == "has_key":
                return True
            if m == "send_text":
                s.sends += 1
                if dark is not None:
                    dark[0] = True                     # Go dark is pressed while the first message is being sent
                return {"packet_id": s.sends, "from_id": "!me"}

    class Host:
        def __init__(s):
            s.p = P()

        def get(s, rid):
            return s.p

    st = Store(":memory:")
    st.add_radio("demo", "x")
    h = Host()
    r = Radios(st, h, Hub())
    if dark is not None:
        r.is_dark = lambda: dark[0]
    for text in ("hi", "second"):
        r.record("dm1", {"nolog": True, "dir": "tx", "facts": [{"fact": "message", "direction": "tx", "peer": "!a", "text": text, "ack": WAITING}]})
    r._waits()
    return st, h, r


def test_a_kept_back_message_is_sent_once_though_several_events_release_it():
    """One packet with a node fact and a position fact gives two node events (and a reconnect a status event): the
    messages that waited for that node's key are each handed to the radio once, not once per event."""
    import asyncio

    async def go():
        st, h, r = _stand_in()
        r.record("dm1", {"src": "!a", "dir": "rx", "facts": [{"fact": "node", "node_id": "!a", "public_key": "K"}, {"fact": "position", "node_id": "!a", "lat": 1, "lon": 2}]})
        r.hub.publish("dm1", "status", {"state": "connected"})
        await asyncio.sleep(0.6)
        assert h.p.sends == 2 and not st.waiting_messages("dm1", "!a")
        await r._send_kept("dm1", h.p, st.message(1))  # a late second try of a message already sent sends nothing
        assert h.p.sends == 2
    asyncio.run(go())


def test_kept_back_messages_stop_when_meshfu_goes_dark():
    import asyncio

    async def go():
        dark = [False]
        st, h, r = _stand_in(dark)
        await r._release("dm1", "!a")
        assert h.p.sends == 1 and len(st.waiting_messages("dm1", "!a")) == 1     # the second keeps waiting
    asyncio.run(go())
