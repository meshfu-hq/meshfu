"""A full disk: writes are refused plainly (507, "The disk is full"), reads keep working, no request is left without an
answer, nothing stays locked or half written, and writing works again by itself once there is space."""
import errno, sqlite3, threading, time

import pytest
from fastapi.testclient import TestClient

from meshfu.api.app import create_app
from meshfu.config import Config
from meshfu.core.store import Store, disk_full

H = {"Authorization": "Bearer tok"}
WRITES = ("INSERT", "UPDATE", "DELETE", "REPLACE", "COMMIT")


class FullDisk:
    """The store's connection, with SQLite's own answer to a full disk for every write while `full` is set. A COMMIT
    is refused without being run, so the transaction is left open, as SQLite may leave it."""

    def __init__(self, db):
        self.db, self.full, self.refused = db, False, 0

    def execute(self, sql, args=()):
        if self.full and sql.lstrip().upper().startswith(WRITES):
            self.refused += 1
            raise sqlite3.OperationalError("database or disk is full")
        return self.db.execute(sql, args)

    def __getattr__(self, name):
        return getattr(self.db, name)


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(Config(data_dir=str(tmp_path), demo=True, token="tok")), raise_server_exceptions=False) as c:
        yield c


def free(store):
    """Whether another thread can take the database now (nothing left holding its lock)."""
    got = []
    t = threading.Thread(target=lambda: got.append(store._lock.acquire(timeout=2) and (store._lock.release() or True)))
    t.start()
    t.join(5)
    return got == [True]


def test_writes_are_refused_plainly_reads_answer_and_writing_comes_back(client):
    store = client.app.state.store
    assert client.post("/api/pins", json={"name": "Before", "lat": 44.2, "lon": -72.5}, headers=H).status_code == 200
    disk = store._db = FullDisk(store._db)
    disk.full = True
    for i in range(20):                        # the same connection all along: none of these may be left unanswered
        r = client.post("/api/pins", json={"name": "p%d" % i, "lat": 1, "lon": 1}, headers=H)
        assert r.status_code == 507, r.text
        assert r.json()["code"] == "disk_full" and "disk is full" in r.json()["detail"]
        assert client.get("/api/pins", headers=H).status_code == 200
        assert client.get("/api/config").status_code == 200
    assert disk.refused >= 20
    assert [p["name"] for p in client.get("/api/pins", headers=H).json()] == ["Before"]
    assert not disk.in_transaction and free(store)
    disk.full = False
    r = client.post("/api/pins", json={"name": "After", "lat": 1, "lon": 1}, headers=H)
    assert r.status_code == 200, r.text
    assert sorted(p["name"] for p in client.get("/api/pins", headers=H).json()) == ["After", "Before"]


def test_a_refused_commit_leaves_no_transaction_open(tmp_path):
    store = Store(str(tmp_path / "t.db"))
    disk = store._db = FullDisk(store._db)
    disk.full = True
    with pytest.raises(sqlite3.OperationalError) as e:     # the COMMIT is refused: the transaction must not stay open
        with store.tx() as db:
            db.execute("SELECT 1")
    assert disk_full(e.value)
    assert not disk.in_transaction and free(store)
    with pytest.raises(sqlite3.OperationalError) as e:     # a write inside refused: the error said is the full disk
        with store.tx() as db:
            db.execute("INSERT INTO prefs (key, value) VALUES ('a', '1')")
    assert disk_full(e.value)
    assert not disk.in_transaction and free(store)
    disk.full = False
    with store.tx() as db:
        db.execute("INSERT INTO prefs (key, value) VALUES ('a', '1')")
    assert store.pref("a") == 1
    store.close()


def test_a_real_sqlite_full_database(tmp_path):
    """SQLite's own refusal (a database held to its present size), not a stand-in."""
    store = Store(str(tmp_path / "t.db"))
    store._run("PRAGMA wal_checkpoint(TRUNCATE)")
    pages = store._one("PRAGMA page_count")["page_count"]
    store._run("PRAGMA max_page_count=%d" % pages)
    with pytest.raises(sqlite3.OperationalError) as e:
        for i in range(2000):
            store.audit("x", "y", "z" * 2000)
    assert disk_full(e.value)
    with pytest.raises(sqlite3.OperationalError) as e:
        with store.tx() as db:
            for i in range(2000):
                db.execute("INSERT INTO audit (t, who, what, detail) VALUES (?,?,?,?)", (time.time(), "x", "y", "z" * 2000))
    assert disk_full(e.value)
    assert not store._db.in_transaction and free(store)
    assert store.audit_list(5) is not None                 # reads still work
    store._run("PRAGMA max_page_count=1073741823")
    store.audit("x", "after", "")
    assert store.audit_list(1)[0]["what"] == "after"
    store.close()


def test_a_file_write_refused_for_space_is_the_same_plain_answer(client, monkeypatch):
    def no_space(*a, **k):
        raise OSError(errno.ENOSPC, "No space left on device")
    monkeypatch.setattr(client.app.state.pins, "add", no_space)
    r = client.post("/api/pins", json={"name": "x", "lat": 1, "lon": 1}, headers=H)
    assert r.status_code == 507 and r.json()["code"] == "disk_full"
    assert client.get("/api/pins", headers=H).status_code == 200


def test_other_database_errors_stay_server_errors(client, monkeypatch):
    def broken(*a, **k):
        raise sqlite3.OperationalError("no such table: nowhere")
    monkeypatch.setattr(client.app.state.pins, "add", broken)
    assert client.post("/api/pins", json={"name": "x", "lat": 1, "lon": 1}, headers=H).status_code == 500


def test_a_radio_stays_connected_while_what_it_hears_cannot_be_kept(client):
    store = client.app.state.store
    rid = client.post("/api/radios", json={"protocol": "demo", "conn": "full", "options": {"period": 0.05}}, headers=H).json()["id"]
    proc = client.app.state.host.get(rid)
    end = time.time() + 10
    while proc.status["state"] != "connected" and time.time() < end:
        time.sleep(0.05)
    assert proc.status["state"] == "connected"
    disk = store._db = FullDisk(store._db)
    disk.full = True
    time.sleep(1.5)
    assert disk.refused > 0                    # it did hear things it could not keep
    assert proc.status["state"] == "connected" and proc.restarts == 0
    disk.full = False
