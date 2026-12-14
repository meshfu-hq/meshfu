"""The lock on contacts and message history (core/lock.py): off at first; when on, the words of messages and contacts'
details are not readable in the database file; messages arriving while locked are kept sealed and read after an
unlock; wrong passphrases, the recovery key, a changed passphrase, switching it off; search, export and plugins
while locked; an upgrade from a database without it."""
import os, sqlite3, types

import pytest

from meshfu.core.lock import Lock, Locked, recovery_bytes
from meshfu.core.store import Store
from meshfu.services.history import History

from test_history import rx, tx
from test_services import H, client  # noqa: F401  (the fixture)

PW = "correct horse battery"


@pytest.fixture
def s(tmp_path):
    st = Store(str(tmp_path / "meshfu.db"))
    st.path = str(tmp_path / "meshfu.db")
    st.add_radio("meshtastic", "tcp:1", "Base")
    return st


def rid(s):
    return s.radios()[0]["id"]


def on_disk(s):
    """Everything in the database file and its write-ahead log, as bytes."""
    s._run("PRAGMA wal_checkpoint(PASSIVE)")
    out = b""
    for p in (s.path, s.path + "-wal"):
        if os.path.exists(p):
            out += open(p, "rb").read()
    return out


def raw(s, sql, args=()):
    """A value as stored, read past MeshFu's store."""
    db = sqlite3.connect(s.path)
    try:
        return db.execute(sql, args).fetchone()[0]
    finally:
        db.close()


def locked_with(s, *words):
    r = rid(s)
    for i, w in enumerate(words):
        rx(s, r, w, 1_800_000_000 + i, packet_id=str(100 + i))
    pid = s.add_person("Zebra Quartermaine", phones=[{"number": "+18025550123", "label": "cell"}], notes="spare key under the blue pot")
    lk = Lock(s)
    s.lock = lk
    key = lk.setup(PW, idle_min=60)
    return lk, key, pid


def test_off_at_first_nothing_changes(s):
    lk = Lock(s)
    s.lock = lk
    assert not lk.on and not lk.locked and lk.state()["on"] is False
    assert lk.seal("text", "hello") == "hello"
    rx(s, rid(s), "plain words", 1_800_000_000)
    assert raw(s, "SELECT text FROM messages") == "plain words"


def test_switching_on_locks_what_is_kept_and_the_file_holds_no_words(s):
    lk, key, pid = locked_with(s, "PINEAPPLE-SECRET at the bridge", "second MANGO-SECRET")
    assert len(recovery_bytes(key)) == 32
    assert raw(s, "SELECT text FROM messages ORDER BY id LIMIT 1").startswith("mfl1:k:")
    assert raw(s, "SELECT name FROM people").startswith("mfl1:k:") and raw(s, "SELECT notes FROM people").startswith("mfl1:k:")
    assert raw(s, "SELECT COUNT(*) FROM packets WHERE raw IS NOT NULL") == 0       # the packets' bytes held the words
    disk = on_disk(s)
    for w in (b"PINEAPPLE", b"MANGO", b"Quartermaine", b"blue pot", b"5550123"):
        assert w not in disk, w
    # read through MeshFu: as before
    assert [m["text"] for m in s.messages(rid(s))] == ["PINEAPPLE-SECRET at the bridge", "second MANGO-SECRET"]
    p = s.people()[0]
    assert p["name"] == "Zebra Quartermaine" and p["phones"][0]["number"] == "+18025550123" and p["notes"] == "spare key under the blue pot"
    # new ones are locked as they are kept
    tx(s, rid(s), "sent BANANA-SECRET", 1_800_000_100, packet_id="900")
    s.edit_person(pid, notes="moved to the shed")
    assert b"BANANA" not in on_disk(s) and b"shed" not in on_disk(s)
    assert s.person(pid)["notes"] == "moved to the shed"


def test_a_message_arriving_while_locked_is_kept_sealed_and_read_after_unlock(s):
    lk, key, pid = locked_with(s, "before")
    lk.lock()
    assert lk.locked
    ev = s.record_packet(rid(s), {"t": 1_800_000_200, "dir": "rx", "src": "!0000aa01", "dst": "^all", "channel": 0, "kind": "text", "raw": b"x",
                                  "facts": [{"fact": "message", "direction": "rx", "channel": 0, "from_id": "!0000aa01", "text": "ARRIVED-WHILE-LOCKED"}]})
    m = next(d for k, d in ev if k == "message")
    assert m["text"] == "ARRIVED-WHILE-LOCKED"                      # MeshFu's own listeners (bridges, alerts) get it as it came
    assert lk.redact("message", m) == dict(m, text="", locked=True)  # the open pages do not
    assert raw(s, "SELECT text FROM messages ORDER BY id DESC LIMIT 1").startswith("mfl1:s:")
    assert b"ARRIVED-WHILE" not in on_disk(s)
    shown = s.messages(rid(s))
    assert [(x["text"], x.get("locked")) for x in shown] == [("", True), ("", True)]
    assert s.people()[0]["name"] == "" and s.people()[0]["locked"] and s.people()[0]["phones"] == []
    assert lk.state()["waiting"] == 1
    lk.unlock(PW)
    assert [x["text"] for x in s.messages(rid(s))] == ["before", "ARRIVED-WHILE-LOCKED"]
    assert raw(s, "SELECT text FROM messages ORDER BY id DESC LIMIT 1").startswith("mfl1:k:") and lk.state()["waiting"] == 0


def test_wrong_passphrase_and_too_many_tries(s):
    lk, key, pid = locked_with(s, "words")
    lk.lock()
    with pytest.raises(ValueError, match="does not open"):
        lk.unlock("not the passphrase")
    assert lk.locked
    for _ in range(4):
        with pytest.raises(ValueError):
            lk.unlock("still wrong")
    with pytest.raises(ValueError, match="Too many"):
        lk.unlock(PW)                                               # even the right one waits a minute
    lk._fails = []
    lk.unlock(PW)
    assert not lk.locked


def test_the_recovery_key_opens_it_and_can_be_made_again(s):
    lk, key, pid = locked_with(s, "words")
    lk.lock()
    lk.unlock(recovery=key.lower().replace("-", " "))               # however it was copied
    assert s.messages(rid(s))[0]["text"] == "words"
    lk.lock()
    with pytest.raises(ValueError, match="recovery key does not open"):
        lk.unlock(recovery="AAAA-" * 13)
    lk._fails = []
    new = lk.new_recovery(PW)
    with pytest.raises(ValueError):
        lk.unlock(recovery=key)                                      # the old one stops working
    lk.unlock(recovery=new)
    assert not lk.locked


def test_changing_the_passphrase(s):
    lk, key, pid = locked_with(s, "words")
    with pytest.raises(ValueError, match="at least"):
        lk.change_passphrase("short", passphrase=PW)
    lk.change_passphrase("a new long passphrase", passphrase=PW)
    lk.lock()
    with pytest.raises(ValueError):
        lk.unlock(PW)
    lk.unlock("a new long passphrase")
    lk.change_passphrase("set from the recovery key", recovery=key)  # a lost passphrase, the recovery key kept
    lk.lock()
    lk.unlock("set from the recovery key")
    assert s.messages(rid(s))[0]["text"] == "words"


def test_switching_off_writes_everything_back_plain(s):
    lk, key, pid = locked_with(s, "first words")
    lk.lock()
    rx(s, rid(s), "sealed then plain", 1_800_000_300)
    with pytest.raises(ValueError):
        lk.off("wrong passphrase")
    lk.off(PW)
    assert not lk.on and s.pref("lock") is None
    assert [r[0] for r in sqlite3.connect(s.path).execute("SELECT text FROM messages ORDER BY id")] == ["first words", "sealed then plain"]
    assert raw(s, "SELECT name FROM people") == "Zebra Quartermaine"
    rx(s, rid(s), "after", 1_800_000_400)
    assert raw(s, "SELECT text FROM messages ORDER BY id DESC LIMIT 1") == "after"


def test_search_export_and_contacts_while_locked(s):
    lk, key, pid = locked_with(s, "Meet at the North Bridge", "nothing here")
    h = History(s)
    assert [m["text"] for m in h.search(q="north BRIDGE")] == ["Meet at the North Bridge"]    # looked for once opened
    assert [m["text"] for m in s.search("bridge")] == ["Meet at the North Bridge"]
    assert h.export_zip() and h.export_json()["conversations"]
    lk.lock()
    with pytest.raises(Locked, match="cannot be searched"):
        h.search(q="bridge")
    assert len(h.search(radio=rid(s))) == 2                         # by person, channel, date or route: still
    with pytest.raises(Locked, match="to export them"):
        h.export_zip()
    with pytest.raises(Locked, match="Contacts are locked"):
        s.add_person("Someone")
    with pytest.raises(Locked):
        s.edit_person(pid, notes="x")
    s.edit_person(pid, color="#123456")                              # what is not locked can still change
    assert s.person(pid)["color"] == "#123456"


def test_plugins_are_refused_kept_history_while_locked(s):
    from meshfu.plugin_host.host import Ctx
    lk, key, pid = locked_with(s, "words")
    host = types.SimpleNamespace(store=s, providers={"data_dir": os.path.dirname(s.path)})
    ctx = Ctx(host, "reader")
    ctx._check = lambda scope: None
    assert ctx.messages(rid(s), channel=0)[0]["text"] == "words"
    lk.lock()
    with pytest.raises(Locked, match="Message history is locked"):
        ctx.messages(rid(s), channel=0)


def test_plugins_still_reach_contacts_radios_while_locked(s):
    """Safety's alerts go out over the mesh while locked: a contact's nodes stay, its name and phones do not."""
    from meshfu.plugin_host.host import Ctx
    lk, key, pid = locked_with(s, "words")
    s._run("UPDATE nodes SET person_id=? WHERE radio_id=?", (pid, rid(s)))
    host = types.SimpleNamespace(store=s, providers={"data_dir": os.path.dirname(s.path)})
    ctx = Ctx(host, "safety")
    ctx._check = lambda scope: None
    open_ = ctx.contacts()[0]
    assert open_["nodes"] and open_["name"] == "Zebra Quartermaine" and open_["phones"][0]["number"] == "+18025550123" and not open_["locked"]
    lk.lock()
    shut = ctx.contacts()[0]
    assert shut["locked"] and shut["name"] == "" and shut["phones"] == [] and shut["nodes"] == open_["nodes"]


def test_it_locks_again_when_unused(s):
    lk, key, pid = locked_with(s, "words")
    now = lk.last_used
    assert not lk.tick(now + 59 * 60) and not lk.locked
    assert lk.tick(now + 60 * 60) and lk.locked
    lk.unlock(PW)
    lk.set_idle(0)                                                   # only by hand
    assert not lk.tick(now + 10 ** 6)


def test_a_database_from_before_the_lock(tmp_path):
    """An install that never had it: nothing to migrate, off, read as before; the lock state survives a restart."""
    p = str(tmp_path / "old.db")
    s = Store(p)
    s.add_radio("meshtastic", "tcp:1", "Base")
    r = rid(s)
    rx(s, r, "kept from before", 1_800_000_000)
    s.close()
    s = Store(p)
    s.path = p
    s.lock = Lock(s)
    assert not s.lock.on and s.messages(r)[0]["text"] == "kept from before"
    s.lock.setup(PW)
    s.close()
    s = Store(p)
    s.lock = Lock(s)
    assert s.lock.on and s.lock.locked                               # a restart: locked until unlocked
    assert s.messages(r)[0]["text"] == "" and s.messages(r)[0]["locked"]
    s.lock.unlock(PW)
    assert s.messages(r)[0]["text"] == "kept from before"


def test_routes(client):
    c = client
    assert c.get("/api/lock", headers=H).json()["on"] is False
    assert c.post("/api/lock/setup", json={"passphrase": PW}, headers=H).status_code == 400            # not confirmed
    assert "at least" in c.post("/api/lock/setup", json={"passphrase": "short", "understood": True}, headers=H).json()["detail"]
    r = c.post("/api/lock/setup", json={"passphrase": PW, "understood": True, "idle_min": 30}, headers=H)
    assert r.status_code == 200 and r.json()["on"] and not r.json()["locked"] and r.json()["idle_min"] == 30
    key = r.json()["recovery_key"]
    f = c.post("/api/lock/recovery-file", json={"recovery_key": key}, headers=H)
    assert key in f.text and "attachment" in f.headers["content-disposition"]
    assert c.get("/api/lock", headers=H).json().get("recovery_key") is None                        # shown once only
    assert c.post("/api/lock/lock", headers=H).json()["locked"] is True
    r = c.get("/api/history/export?format=zip", headers=H)
    assert r.status_code == 423 and r.json()["code"] == "locked" and "Unlock" in r.json()["detail"]
    assert c.get("/api/people/export", headers=H).status_code == 423
    assert c.get("/api/export?format=csv", headers=H).status_code == 423
    assert c.post("/api/people", json={"name": "New"}, headers=H).status_code == 423
    assert c.post("/api/lock/unlock", json={"passphrase": "wrong one here"}, headers=H).status_code == 400
    assert c.post("/api/lock/unlock", json={"recovery_key": key}, headers=H).json()["locked"] is False
    assert c.put("/api/lock", json={"idle_min": 0}, headers=H).json()["idle_min"] == 0
    assert c.post("/api/lock/off", json={"passphrase": PW}, headers=H).json()["on"] is False
    assert any("lock: enabled" in a["what"] for a in c.get("/api/audit", headers=H).json())


# ---- words that begin like a locked value ("mfl1:"): anyone on the mesh can send them
LOOKALIKES = ("mfl1:hello", "mfl1:s:" + __import__("base64").b64encode(bytes(range(64))).decode(), "mfl1:k:" + __import__("base64").b64encode(bytes(40)).decode(), "mfl1:")


def texts(s):
    return [m["text"] for m in s.messages(rid(s))]


def test_switching_on_with_lookalike_words_kept(s):
    lk, key, pid = locked_with(s, "plain one", *LOOKALIKES)
    assert lk.on and not lk.locked and lk.busy == ""
    stored = [r[0] for r in sqlite3.connect(s.path).execute("SELECT text FROM messages ORDER BY id")]
    assert all(v.startswith("mfl1:k:") for v in stored) and len(set(stored)) == len(stored)
    assert not set(stored) & set(LOOKALIKES)                         # every one really locked, none left as it was
    assert b"hello" not in on_disk(s)
    assert texts(s) == ["plain one", *LOOKALIKES]
    lk.lock()
    assert all(m["locked"] and m["text"] == "" for m in s.messages(rid(s)))
    lk.unlock(PW)
    assert texts(s) == ["plain one", *LOOKALIKES]
    lk.off(PW)
    assert [r[0] for r in sqlite3.connect(s.path).execute("SELECT text FROM messages ORDER BY id")] == ["plain one", *LOOKALIKES]


def test_lookalike_words_arriving_while_locked_or_unlocked(s):
    lk, key, pid = locked_with(s, "before")
    for i, w in enumerate(LOOKALIKES):
        rx(s, rid(s), w, 1_800_000_100 + i)                          # unlocked: locked with the data key, like any words
    lk.lock()
    for i, w in enumerate(LOOKALIKES):
        rx(s, rid(s), w, 1_800_000_200 + i)                          # locked: sealed, like any words
    assert raw(s, "SELECT COUNT(*) FROM messages WHERE text LIKE 'mfl1:s:%'") == len(LOOKALIKES) == lk.state()["waiting"]
    assert all(m["locked"] and m["text"] == "" for m in s.messages(rid(s)))      # read while locked: hidden, like any words
    lk.unlock(PW)
    assert texts(s) == ["before", *LOOKALIKES, *LOOKALIKES]
    assert raw(s, "SELECT COUNT(*) FROM messages WHERE text NOT LIKE 'mfl1:k:%'") == 0
    lk.off(PW)
    assert not lk.on and [r[0] for r in sqlite3.connect(s.path).execute("SELECT text FROM messages ORDER BY id")] == ["before", *LOOKALIKES, *LOOKALIKES]


def test_a_database_with_lookalikes_kept_by_older_versions(s):
    """Older versions kept words that began "mfl1:" as they were while the lock was on: unlock, reading and switching off
    still work, and the next unlock locks them."""
    lk, key, pid = locked_with(s, "before")
    lk.lock()
    for i, w in enumerate(LOOKALIKES):
        s._run("INSERT INTO messages (radio_id, t, direction, channel, text) VALUES (?,?,?,?,?)", (rid(s), 1_800_000_300 + i, "rx", 0, w))
    lk.unlock(PW)                                                    # used to end in an error after the keys were loaded
    assert not lk.locked and texts(s) == ["before", *LOOKALIKES]
    assert raw(s, "SELECT COUNT(*) FROM messages WHERE text NOT LIKE 'mfl1:k:%'") == 0
    for i, w in enumerate(LOOKALIKES):                               # and kept as is again, then read while unlocked: shown as they are
        s._run("UPDATE messages SET text=? WHERE t=?", (w, 1_800_000_300 + i))
    assert texts(s) == ["before", *LOOKALIKES]
    lk.off(PW)                                                       # used to fail every time
    assert not lk.on and [r[0] for r in sqlite3.connect(s.path).execute("SELECT text FROM messages ORDER BY id")] == ["before", *LOOKALIKES]


def test_a_lock_left_half_switched_on(s):
    """Switching on stopped half-way in an older version (the lock on, some rows still plain, no scrub): the next unlock
    locks the rest and clears the file's free space."""
    lk, key, pid = locked_with(s, "first", "second SECRET-PAPAYA")
    s._run("UPDATE messages SET text='second SECRET-PAPAYA' WHERE id=(SELECT MAX(id) FROM messages)")
    s._run("INSERT INTO messages (radio_id, t, direction, channel, text) VALUES (?,?,?,?,?)", (rid(s), 1_800_000_500, "rx", 0, LOOKALIKES[1]))
    s.lock = lk = Lock(s)                                            # a restart: locked
    assert lk.on and lk.locked
    lk.unlock(PW)
    assert texts(s) == ["first", "second SECRET-PAPAYA", LOOKALIKES[1]]
    assert raw(s, "SELECT COUNT(*) FROM messages WHERE text NOT LIKE 'mfl1:k:%'") == 0 and b"PAPAYA" not in on_disk(s)


def test_a_message_arriving_while_switching_off_is_kept_plain(s):
    lk, key, pid = locked_with(s, "before")
    rewrite, done = lk._rewrite, []

    def slow(table, col, fn, where, batch=500):
        rewrite(table, col, fn, where, batch)
        if table == "messages" and not done:                        # the messages pass is over: one more arrives
            done.append(1)
            rx(s, rid(s), "DURING-OFF", 1_800_000_600)
    lk._rewrite = slow
    lk.off(PW)
    assert [r[0] for r in sqlite3.connect(s.path).execute("SELECT text FROM messages ORDER BY id")] == ["before", "DURING-OFF"]


def test_parallel_wrong_passphrases_are_all_counted(s, monkeypatch):
    import threading, time as _t
    import meshfu.core.lock as L
    lk, key, pid = locked_with(s, "words")
    lk.lock()
    monkeypatch.setattr(L, "_unwrap", lambda w, secret: _t.sleep(0.05))   # slow and wrong, as scrypt is slow
    out, go = [], threading.Barrier(20)

    def try_():
        go.wait()
        try:
            lk.unlock("wrong guess here")
        except ValueError as e:
            out.append(str(e))
    ts = [threading.Thread(target=try_) for _ in range(20)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert sum("does not open" in m for m in out) == 5 and sum("Too many" in m for m in out) == 15
    assert len(lk._fails) == 5


def test_only_a_signed_in_persons_own_requests_keep_the_lock_open(client):
    c = client
    c.post("/api/lock/setup", json={"passphrase": PW, "understood": True, "idle_min": 30}, headers=H)
    lk = c.app.state.store.lock
    lk.last_used = 0
    assert c.post("/api/people", json={"name": "Stranger"}).status_code == 401              # no sign-in
    assert c.post("/api/nothing-here", json={}).status_code in (401, 404, 405)
    c.post("/api/location/offer", json={"lat": 44.2, "lon": -72.5}, headers=H)              # sent by an open page by itself
    assert lk.last_used == 0
    r = c.post("/api/people", json={"name": "New"}, headers=H)
    assert r.status_code == 200 and lk.last_used > 0
    pid = c.get("/api/people", headers=H).json()[0]["id"]
    c.post("/api/lock/lock", headers=H)
    assert c.post("/api/people/%d/card" % pid, json={"fields": ["phones"]}, headers=H).status_code == 423     # no blank card goes out
    assert c.get("/api/history/export?format=json", headers=H).status_code == 423
    assert not any(a["what"] == "history exported" for a in c.get("/api/audit", headers=H).json())         # refused, so not logged


def test_wrong_passphrases_through_the_routes_are_logged_and_other_refusals_are_not(client):
    c = client

    def wrong_tries():
        return sum(a["what"] == "lock: wrong passphrase or recovery key" for a in c.get("/api/audit", headers=H).json())
    assert c.post("/api/lock/unlock", json={"passphrase": PW}, headers=H).status_code == 400           # the lock is off: not a wrong passphrase
    assert wrong_tries() == 0
    assert c.post("/api/lock/setup", json={"passphrase": PW, "understood": True}, headers=H).status_code == 200
    c.post("/api/lock/lock", headers=H)
    assert c.post("/api/lock/unlock", json={"passphrase": "wrong one here"}, headers=H).status_code == 400
    assert c.post("/api/lock/off", json={"passphrase": "wrong one here"}, headers=H).status_code == 400
    assert c.post("/api/lock/recovery", json={"passphrase": "wrong one here"}, headers=H).status_code == 400
    assert c.post("/api/lock/passphrase", json={"new": "another long one", "passphrase": "wrong one here"}, headers=H).status_code == 400
    assert wrong_tries() == 4
