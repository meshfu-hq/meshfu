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
    assert first == {"needed": True, "ready": False, "asked": True}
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
    assert client.get("/api/radios/%s/keys" % rid, headers=H).json() == {"mode": "off", "mqtt": False, "mqtt_sources": 0, "applies": True, "code": True}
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
