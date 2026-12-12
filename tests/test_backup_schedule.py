"""Scheduled backups with a restore test (services/backup_schedule.py): to a folder or another MeshFu server, the
newest few kept, a backup that cannot be restored never kept, and receiving only with the receiving key."""
import datetime, io, json, os, tarfile, time

import pytest
from fastapi.testclient import TestClient

from meshfu.api.app import create_app
from meshfu.config import Config
from meshfu.services import backup_schedule as BS

H = {"Authorization": "Bearer tok"}


def app(folder):
    return create_app(Config(data_dir=str(folder), demo=True, token="tok"))


def test_when_the_next_backup_is_due():
    now = datetime.datetime(2026, 12, 11, 22, 0).timestamp()
    daily = {"every_h": 24, "at": "03:00"}
    assert datetime.datetime.fromtimestamp(BS.next_time(daily, 0, now)).strftime("%d %H:%M") == "12 03:00"
    last = datetime.datetime(2026, 12, 11, 3, 0).timestamp()
    assert datetime.datetime.fromtimestamp(BS.next_time(daily, last, now)).strftime("%d %H:%M") == "12 03:00"
    weekly = {"every_h": 168, "at": "03:00"}
    assert datetime.datetime.fromtimestamp(BS.next_time(weekly, last, now)).strftime("%d %H:%M") == "18 03:00"
    assert BS.next_time({"every_h": 6}, last, now) == last + 6 * 3600
    assert BS.norm_pin("ab" * 32) == ":".join(["AB"] * 32) and BS.norm_pin("abc") == ""


def test_backups_to_a_folder_tested_and_the_newest_kept(tmp_path):
    usb = tmp_path / "usb"
    usb.mkdir()
    with TestClient(app(tmp_path / "srv")) as c:
        bad = c.put("/api/backup-schedule", json={"folder": str(tmp_path / "srv" / "x")}, headers=H)
        assert bad.status_code == 400
        assert c.put("/api/backup-schedule", json={"folder": str(tmp_path / "nowhere")}, headers=H).status_code == 400
        assert c.put("/api/backup-schedule", json={"on": True}, headers=H).status_code == 400          # no folder yet
        v = c.put("/api/backup-schedule", json={"on": True, "folder": str(usb), "keep": 2, "every_h": 24, "at": "03:00"}, headers=H).json()
        assert v["conf"]["on"] and v["status"]["next"] > time.time()
        for i in range(3):
            s = c.post("/api/backup-schedule/run", headers=H).json()
            assert s["ok"], s
            time.sleep(1.05)                                            # backups are named to the second
        assert s["test"]["ok"] and "accounts" in s["test"]["said"] and s["where"] == str(usb)
        kept = sorted(os.listdir(usb))
        assert len(kept) == 2 and all(BS.NAME.fullmatch(f) for f in kept)
        assert oct(os.stat(usb / kept[-1]).st_mode & 0o777) == "0o600"
        with tarfile.open(usb / kept[-1]) as tar:
            assert "meshfu.db" in tar.getnames()
        assert s["note"] == "same_disk"                                 # the test folder is on the same disk as the data
        assert c.get("/api/backup-schedule", headers=H).json()["conf"]["server_token"] == ""


def test_a_backup_that_cannot_be_restored_is_not_kept(tmp_path, monkeypatch):
    usb = tmp_path / "usb"
    usb.mkdir()

    def broken(cfg, out_path):
        with tarfile.open(out_path, "w:gz") as tar:
            data = b"not a database at all" * 100
            info = tarfile.TarInfo("meshfu.db"); info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
        return out_path
    monkeypatch.setattr(BS.install_backup, "make", broken)
    with TestClient(app(tmp_path / "srv")) as c:
        c.put("/api/backup-schedule", json={"folder": str(usb)}, headers=H)
        s = c.post("/api/backup-schedule/run", headers=H).json()
        assert not s["ok"] and not s["test"]["ok"] and "restore test failed" in s["error"]
        assert os.listdir(usb) == []
        assert not [f for f in os.listdir(tmp_path / "srv") if f.startswith(".backup-") or f.startswith("restore-test-")]


class Answer:
    def __init__(self, r):
        self.r = r

    def read(self):
        return self.r.content

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def test_backups_sent_to_another_server_with_its_receiving_key(tmp_path, monkeypatch):
    with TestClient(app(tmp_path / "other")) as other, TestClient(app(tmp_path / "srv")) as c:
        # the other server takes none until an administrator there switches it on and makes a key
        assert other.post("/api/backups/receive?name=meshfu-backup-20261211-030000.tar.gz", content=b"x").status_code == 401
        key = other.post("/api/backup-schedule/receive-key", headers=H).json()["key"]
        assert other.post("/api/backups/receive?name=meshfu-backup-20261211-030000.tar.gz", content=b"x",
                          headers={"Authorization": "Bearer " + key}).status_code == 400                   # receiving still off
        other.put("/api/backup-schedule", json={"receive": True, "receive_keep": 2}, headers=H)
        assert other.get("/api/backup-schedule", headers={"Authorization": "Bearer " + key}).status_code in (401, 403)   # the key does nothing else
        junk = other.post("/api/backups/receive?name=meshfu-backup-20261211-030000.tar.gz", content=b"not a backup", headers={"Authorization": "Bearer " + key})
        assert junk.status_code == 400 and "not a MeshFu backup" in junk.text

        def urlopen(req, timeout=None, context=None):
            path = req.full_url.split("://", 1)[1].split("/", 1)[1]
            r = other.post("/" + path, content=req.data.read(), headers=dict(req.header_items()))
            if r.status_code >= 400:
                import urllib.error
                raise urllib.error.HTTPError(req.full_url, r.status_code, r.text, {}, io.BytesIO(r.content))
            return Answer(r)
        monkeypatch.setattr(BS.urllib.request, "urlopen", urlopen)
        v = c.put("/api/backup-schedule", json={"on": True, "target": "server", "server_url": "http://other.example:8080", "server_token": key, "from": "camp server"}, headers=H).json()
        assert v["conf"]["has_token"] and v["conf"]["server_token"] == ""
        for i in range(3):
            s = c.post("/api/backup-schedule/run", headers=H).json()
            assert s["ok"], s
            time.sleep(1.05)
        assert s["sent"]["kept"] == 2
        got = other.get("/api/backup-schedule", headers=H).json()["received"]
        assert got[0]["from"] == "camp-server" and got[0]["count"] == 2
        stored = json.dumps(c.get("/api/backup-schedule", headers=H).json())
        assert key not in stored

        # nothing goes to another server while MeshFu is dark
        c.post("/api/dark", json={"on": True}, headers=H)
        s = c.post("/api/backup-schedule/run", headers=H).json()
        assert not s["ok"] and "dark" in s["error"]
