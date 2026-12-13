"""Station identification: off for every radio to begin with; switched on with a call sign, MeshFu adds it to each
message or sends a short identification of its own, and keeps a log of what it sent on that radio."""
import time

from test_services import H, client, wait  # noqa: F401  (the fixture)
from meshfu.services import station_id as SID


def add(client, conn):
    rid = client.post("/api/radios", json={"protocol": "demo", "conn": conn, "options": {"period": 3600}}, headers=H).json()["id"]
    wait(lambda: next(r for r in client.get("/api/radios", headers=H).json() if r["id"] == rid)["status"]["state"] == "connected")
    return rid


def test_call_signs():
    for ok in ("W1AW", "ve3abc", "2E0ABC", "M0XYZ", "VK2ABC-7", "W1AW/P", "KH6/W1AW", "9A1AA", "JA1XYZ"):
        assert SID.clean_call(ok) == ok.upper()
    for bad in ("", "WRXX123", "hello", "W1", "123", "W1AW 2", "W1AW/LONGER"):
        try:
            SID.clean_call(bad)
            raise AssertionError(bad)
        except SID.StationIdError:
            pass


def test_off_until_switched_on_then_each_message_ends_with_the_call(client):
    rid = add(client, "sid1")
    assert client.get("/api/radios/%s/station-id" % rid, headers=H).json()["on"] is False
    m = client.post("/api/radios/%s/messages" % rid, json={"text": "plain", "channel": 0}, headers=H).json()
    assert m["text"] == "plain"
    assert client.put("/api/radios/%s/station-id" % rid, json={"on": True}, headers=H).status_code == 400        # no call sign yet
    assert client.put("/api/radios/%s/station-id" % rid, json={"call": "WRXX123", "on": True}, headers=H).status_code == 400
    got = client.put("/api/radios/%s/station-id" % rid, json={"call": "w1aw", "on": True, "how": "each"}, headers=H).json()
    assert got["on"] and got["call"] == "W1AW" and got["how"] == "each"
    m = client.post("/api/radios/%s/messages" % rid, json={"text": "net starts at 7", "channel": 0}, headers=H).json()
    assert m["text"] == "net starts at 7 de W1AW"
    m = client.post("/api/radios/%s/messages" % rid, json={"text": "73 de W1AW", "channel": 0}, headers=H).json()
    assert m["text"] == "73 de W1AW"                                         # not twice
    log = client.get("/api/radios/%s/station-log" % rid, headers=H).json()
    assert [r["text"] for r in log] == ["73 de W1AW", "net starts at 7 de W1AW"] and all(r["call"] == "W1AW" for r in log)
    assert client.app.state.station_id.due(time.time() + 3600) == []         # every message identified itself
    csv = client.get("/api/radios/%s/station-log.csv" % rid, headers=H).text
    assert csv.splitlines()[0].startswith("time_utc,call_sign") and "net starts at 7 de W1AW" in csv
    # switched off: nothing added, nothing logged
    client.put("/api/radios/%s/station-id" % rid, json={"on": False}, headers=H)
    m = client.post("/api/radios/%s/messages" % rid, json={"text": "plain again", "channel": 0}, headers=H).json()
    assert m["text"] == "plain again" and len(client.get("/api/radios/%s/station-log" % rid, headers=H).json()) == 2


def test_timer_identifies_after_sending_stops(client):
    rid = add(client, "sid2")
    sid = client.app.state.station_id
    client.put("/api/radios/%s/station-id" % rid, json={"call": "VE3ABC", "on": True, "how": "timer"}, headers=H)
    m = client.post("/api/radios/%s/messages" % rid, json={"text": "first", "channel": 2}, headers=H).json()
    assert m["text"] == "first"
    now = time.time()
    assert sid.due(now + 10) == []                                           # still talking
    assert sid.due(now + SID.END_S + 1) == [(rid, 2, None)]                  # quiet for a while: identify on that channel
    assert client.portal.call(lambda: sid.tick(now + SID.END_S + 1)) == [rid]
    rows = client.get("/api/radios/%s/station-log" % rid, headers=H).json()
    assert rows[0]["kind"] == "identification" and rows[0]["text"] == "de VE3ABC" and rows[0]["channel"] == 2
    assert sid.due(now + 3600) == []
    msgs = client.get("/api/radios/%s/messages?channel=2" % rid, headers=H).json()
    assert any(x["text"] == "de VE3ABC" and x["relay"] == "station identification" for x in msgs)


def test_ten_minutes_while_still_sending(client):
    rid = add(client, "sid3")
    sid = client.app.state.station_id
    client.put("/api/radios/%s/station-id" % rid, json={"call": "M0XYZ", "on": True, "how": "timer"}, headers=H)
    client.post("/api/radios/%s/messages" % rid, json={"text": "one", "channel": 0}, headers=H)
    first = time.time()
    sid._pending[rid]["last"] = first + SID.EVERY_S                         # still sending nine and a half minutes on
    assert sid.due(first + SID.EVERY_S + 1) == [(rid, 0, None)]


def test_plugins_read_contacts_and_incidents_only_when_granted(client):
    from meshfu.plugin_host.host import Ctx
    from meshfu.plugin_host import scopes as S
    phost = client.app.state.phost
    pid = next(iter(phost.entries))
    ctx = Ctx(phost, pid)
    for call in (ctx.contacts, ctx.incidents):
        try:
            call()
            raise AssertionError("not granted")
        except S.PermissionDenied:
            pass


def test_a_late_word_on_a_message_already_identified_does_not_start_the_timer_again():
    """The radio's later word on a sent message (delivered, or given up) is not a new transmission: after the
    identification, it must not make MeshFu send another one."""
    from meshfu.core.store import Store

    class Hub:
        listeners = []

    class R:
        hub = Hub()
    st = Store(":memory:")
    st.add_radio("demo", "x")
    s = SID.StationId(st, R())
    s.set("dm1", {"on": True, "call": "W1AW", "how": "timer"})
    t = time.time() + 1
    s._on_event("dm1", "message", {"id": 1, "direction": "tx", "text": "hello", "ack": "pending", "packet_id": "5", "t": t, "channel": 0})
    assert "dm1" in s._pending
    s._on_event("dm1", "message", {"id": 2, "direction": "tx", "text": "de W1AW", "ack": "pending", "packet_id": "6", "t": t, "relay": SID.LABEL, "channel": 0})
    assert "dm1" not in s._pending
    s._on_event("dm1", "message", {"id": 1, "direction": "tx", "text": "hello", "ack": "delivered", "packet_id": "5", "t": t, "channel": 0})
    assert "dm1" not in s._pending
