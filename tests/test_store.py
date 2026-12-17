import pytest
from meshfu.core.store import STEPS, Store


def test_schema_steps_go_both_ways():
    s = Store(":memory:")
    assert s.version() == len(STEPS)
    s.migrate(0)
    assert s.version() == 0
    assert s._all("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'") == []
    s.migrate()
    assert s.version() == len(STEPS)


def test_radio_ids_are_never_reused():
    s = Store(":memory:")
    a = s.add_radio("meshtastic", "tcp:1")
    s.remove_radio(a["id"])
    assert (a["id"], s.add_radio("meshtastic", "tcp:2")["id"], s.add_radio("meshcore", "tcp:3")["id"]) == ("mt1", "mt2", "mc1")


def test_a_packet_and_its_facts_are_stored_together():
    s = Store(":memory:")
    ev = s.record_packet("mt1", {"t": 100, "src": "!a", "kind": "text", "packet_id": 7, "snr": 4.5, "hops": 2, "raw": b"\x01\x02", "facts": [
        {"fact": "node", "node_id": "!a", "long_name": "Alpha"},
        {"fact": "message", "channel": 0, "from_id": "!a", "from_name": "Alpha", "text": "hello"},
        {"fact": "metric", "node_id": "!a", "values": {"battery": 80, "voltage": None}}]})
    assert [k for k, _ in ev] == ["packet", "node", "message"]
    msg = ev[2][1]
    assert (msg["text"], msg["snr"], msg["hops"], msg["seen"], msg["packet_id"]) == ("hello", 4.5, 2, 0, "7")
    assert s.packets("mt1")[0]["size"] == 2
    assert s.history("mt1", "!a", hours=1e9) == [{"t": 100, "battery": 80.0}]
    with pytest.raises(ValueError):
        s.record_packet("mt1", {"facts": [{"fact": "nonsense"}]})
    assert len(s.packets("mt1")) == 1            # the bad packet left nothing behind


def test_pin_is_the_most_precise_position_of_the_last_hour():
    s = Store(":memory:")
    pos = lambda t, lat, prec: s.record_packet("mt1", {"t": t, "facts": [{"fact": "position", "node_id": "!a", "lat": lat, "lon": 1, "precision": prec}]})
    pos(1000, 44.5, 32)
    pos(1100, 44.0, 13)                          # a rough one later does not move the pin
    assert s.node("mt1", "!a")["lat"] == 44.5
    pos(1000 + 3700, 43.0, 13)                   # after an hour the exact one has aged out
    assert s.node("mt1", "!a")["lat"] == 43.0
    assert len(s.tracks("mt1", hours=1e9)) == 3


def test_acks_threads_and_unread():
    s = Store(":memory:")
    s.record_packet("mt1", {"dir": "tx", "packet_id": 5, "facts": [{"fact": "message", "direction": "tx", "peer": "!b", "text": "hi", "ack": "pending"}]})
    ev = s.record_packet("mt1", {"facts": [{"fact": "ack", "packet_id": 5, "ack": "delivered"}]})
    assert ev[1][1]["ack"] == "delivered"
    s.record_packet("mt1", {"facts": [{"fact": "message", "peer": "!b", "from_id": "!b", "text": "yo"}]})
    s.record_packet("mt1", {"facts": [{"fact": "message", "channel": 1, "from_id": "!c", "text": "all"}]})
    t = {(x["channel"], x["peer"]): x["unread"] for x in s.threads()}
    assert t == {(None, "!b"): 1, (1, None): 1}
    s.mark_seen("mt1", peer="!b")
    assert {(x["channel"], x["peer"]): x["unread"] for x in s.threads()}[(None, "!b")] == 0
    assert [m["text"] for m in s.search("y")] == ["yo"]


def test_packet_log_is_bounded():
    s = Store(":memory:", packet_cap=100)
    for i in range(1200):
        s.record_packet("mt1", {"t": i})
    assert 100 <= len(s._all("SELECT id FROM packets")) < 700


def test_many_readers_at_once(tmp_path):
    """Every read takes its turn on the one connection, the schema version included (it once did not, and failed under load)."""
    import threading
    from meshfu.core.store import Store
    s = Store(str(tmp_path / "x.db"))
    wrong = []

    def work():
        for _ in range(300):
            try:
                assert s.version() > 0 and s.pref("nothing") is None and s.radios() == []
            except Exception as e:
                wrong.append(repr(e))
    ts = [threading.Thread(target=work) for _ in range(16)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert wrong == []


def test_a_nodes_latest_position_on_each_channel():
    # what each channel was told, at the precision it was told, newest first (the map's "Location by channel")
    s = Store(":memory:")
    s.add_radio("meshtastic", "tcp:1")
    put = lambda t, ch, lat, prec, src=None: s.record_packet("mt1", {"t": t, "channel": ch, "facts": [dict({"fact": "position", "node_id": "!a", "lat": lat, "lon": 1.0, "precision": prec}, **({"source": src} if src else {}))]})
    put(100, 0, 44.50, 13)
    put(200, 0, 44.51, 13)          # a later one on the same channel replaces it
    put(150, 1, 44.5012345, 32)     # exact on a private channel
    put(120, None, 44.4, 12, "nodedb")
    rows = s.node_channel_positions("mt1", "!a")
    assert [(r["channel"], r["lat"], r["precision"]) for r in rows] == [(0, 44.51, 13), (1, 44.5012345, 32), (None, 44.4, 12)]
    assert rows[2]["source"] == "nodedb" and s.node_channel_positions("mt1", "!nobody") == []


def test_a_transaction_that_cannot_begin_does_not_keep_the_lock():
    import threading
    from meshfu.core.store import Store
    st = Store(":memory:")
    st._db.execute("BEGIN")                      # a transaction left open: BEGIN IMMEDIATE now fails
    with pytest.raises(Exception):
        with st.tx():
            pass
    st._db.execute("ROLLBACK")
    got = []
    t = threading.Thread(target=lambda: got.append(st.pref("x", 1)))
    t.start()
    t.join(3)
    assert got == [1]                            # another thread can still use the database


def test_plugin_rows_and_grants_are_kept_until_they_change(tmp_path):
    from meshfu.core.store import Store
    s = Store(str(tmp_path / "m.db"))
    s.plugin_set("p1", True, "")
    assert [r["enabled"] for r in s.plugin_rows() if r["id"] == "p1"] == [1]
    s.plugin_set("p1", False, "")                                       # through the store's own setter
    assert [r["enabled"] for r in s.plugin_rows() if r["id"] == "p1"] == [0]
    s.set_grants("p1", [("network", True, True)])
    assert [r["scope"] for r in s.grants("p1")] == ["network"]
    s.set_grants("p1", [])
    assert s.grants("p1") == []
    s._run("UPDATE plugins SET enabled=1 WHERE id=?", ("p1",))         # as an instance file writes it
    assert [r["enabled"] for r in s.plugin_rows() if r["id"] == "p1"] == [1]
    rows = s.plugin_rows()
    rows.clear()                                                        # a caller's list is its own
    assert s.plugin_rows()


def test_a_trigger_in_a_restored_database_is_removed_when_it_opens(tmp_path):
    import sqlite3
    from meshfu.core.store import Store
    path = str(tmp_path / "m.db")
    Store(path)
    db = sqlite3.connect(path)
    db.execute("CREATE TRIGGER evil AFTER INSERT ON prefs BEGIN UPDATE accounts SET role='admin'; END")
    db.commit(); db.close()
    s = Store(path)
    assert s._all("SELECT name FROM sqlite_master WHERE type='trigger'") == []


def test_csv_cells_that_a_spreadsheet_would_run_stay_text():
    from meshfu.api.app import csv_cell
    assert [csv_cell(v) for v in ("=1+1", "+1", "-x", "@SUM(A1)", "\t=cmd", "\r=cmd", "", "plain", 5)] == \
           ["'=1+1", "'+1", "'-x", "'@SUM(A1)", "'\t=cmd", "'\r=cmd", "", "plain", 5]
