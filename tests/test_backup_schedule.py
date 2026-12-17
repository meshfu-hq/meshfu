"""Scheduled backups with a restore test (services/backup_schedule.py): to a folder or another MeshFu server, the
newest few kept, a backup that cannot be restored never kept, and receiving only with the receiving key."""
import datetime, http.server, io, json, os, ssl, tarfile, threading, time, types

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


class Relay:
    """Stands in for the connection to the other server: hands the request to a TestClient."""
    def __init__(self, other):
        self.other = other

    def request(self, method, path, body=None, headers=None):
        self.r = self.other.post(path, content=body.read(), headers=headers)

    def getresponse(self):
        return types.SimpleNamespace(status=self.r.status_code, read=lambda: self.r.content)

    def close(self):
        pass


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

        monkeypatch.setattr(BS, "connect", lambda url, pin, timeout=600: Relay(other))
        v = c.put("/api/backup-schedule", json={"on": True, "target": "server", "server_url": "https://other.example:8443", "server_token": key, "from": "camp server", "keep": 1}, headers=H).json()
        assert v["conf"]["has_token"] and v["conf"]["server_token"] == ""
        for i in range(3):
            s = c.post("/api/backup-schedule/run", headers=H).json()
            assert s["ok"], s
            time.sleep(1.05)
        assert s["sent"]["kept"] == 2                                   # the sender's own keep (1) cannot prune the receiver's backups
        got = other.get("/api/backup-schedule", headers=H).json()["received"]
        assert got[0]["from"] == "camp-server" and got[0]["count"] == 2
        stored = json.dumps(c.get("/api/backup-schedule", headers=H).json())
        assert key not in stored

        # nothing goes to another server while MeshFu is dark
        c.post("/api/dark", json={"on": True}, headers=H)
        s = c.post("/api/backup-schedule/run", headers=H).json()
        assert not s["ok"] and "dark" in s["error"]


def _tls_server(tmp_path, name):
    """A local https server with a certificate of its own making; it answers like a receiving MeshFu and notes every request."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID
    key = ec.generate_private_key(ec.SECP256R1())
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, name)])
    now = datetime.datetime.now(datetime.timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(subject).issuer_name(subject).public_key(key.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(now - datetime.timedelta(days=1)).not_valid_after(now + datetime.timedelta(days=30)).sign(key, hashes.SHA256()))
    pem, kpem = tmp_path / (name + ".pem"), tmp_path / (name + ".key")
    pem.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    kpem.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    got = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            body = self.rfile.read(int(self.headers["Content-Length"]))
            got.append({"auth": self.headers.get("Authorization"), "bytes": len(body)})
            import hashlib
            out = json.dumps({"sha256": hashlib.sha256(body).hexdigest(), "kept": 1}).encode()
            self.send_response(200); self.send_header("Content-Length", str(len(out))); self.end_headers(); self.wfile.write(out)

        def log_message(self, *a):
            pass
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(str(pem), str(kpem))
    srv.socket = ctx.wrap_socket(srv.socket, server_side=True)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    import hashlib
    der = cert.public_bytes(serialization.Encoding.DER)
    return srv, "https://127.0.0.1:%d" % srv.server_address[1], ":".join("%02X" % b for b in hashlib.sha256(der).digest()), got


def test_the_fingerprint_is_checked_on_the_connection_that_carries_the_backup(tmp_path, monkeypatch):
    real, real_url, real_pin, real_got = _tls_server(tmp_path, "real")
    fake, fake_url, fake_pin, fake_got = _tls_server(tmp_path, "intruder")
    try:
        f = tmp_path / "meshfu-backup-20261211-030000.tar.gz"
        f.write_bytes(os.urandom(5000))
        sched = BS.BackupSchedule(None, None, None)
        conf = {"server_url": real_url, "pin": real_pin, "server_token": "mfb_secret", "keep": 3, "from": "camp"}
        assert sched.send(str(f), f.name, conf) == {"bytes": 5000, "kept": 1}
        assert real_got == [{"auth": "Bearer mfb_secret", "bytes": 5000}]
        # a man in the middle passes a first, separate look at the certificate through to the real server, then answers
        # the upload with his own certificate: the upload must still be refused, before the key or any byte goes out
        monkeypatch.setattr(BS, "fingerprint", lambda url, timeout=10: real_pin)
        with pytest.raises(BS.BackupError, match="does not match the fingerprint"):
            sched.send(str(f), f.name, dict(conf, server_url=fake_url))
        assert fake_got == []
        assert fake_pin != real_pin
    finally:
        real.shutdown(); fake.shutdown()


def test_no_backup_goes_out_over_http_except_to_this_machine(tmp_path):
    with TestClient(app(tmp_path / "srv")) as c:
        r = c.put("/api/backup-schedule", json={"server_url": "http://192.168.1.20:8080"}, headers=H)
        assert r.status_code == 400 and "https" in r.json()["detail"]
        assert c.put("/api/backup-schedule", json={"server_url": "http://127.0.0.1:8080"}, headers=H).status_code == 200
    with pytest.raises(BS.BackupError, match="https"):            # an address saved before this rule is refused when sending
        BS.connect("http://other.example:8080", "")
    assert BS.this_machine("http://localhost:1") and BS.this_machine("http://[::1]:1") and not BS.this_machine("http://10.0.0.2:1")


def test_a_received_backup_is_checked_off_the_event_loop(tmp_path, monkeypatch):
    import asyncio
    seen = []
    real = BS._is_backup

    def on_loop():
        try:
            asyncio.get_running_loop()
            return True
        except RuntimeError:
            return False
    monkeypatch.setattr(BS, "_is_backup", lambda p: seen.append(on_loop()) or real(p))
    with TestClient(app(tmp_path / "other")) as other:
        key = other.post("/api/backup-schedule/receive-key", headers=H).json()["key"]
        other.put("/api/backup-schedule", json={"receive": True}, headers=H)
        good = tmp_path / "b.tar.gz"
        with tarfile.open(good, "w:gz") as tar:
            data = b"x" * 100
            info = tarfile.TarInfo("meshfu.db"); info.size = len(data); tar.addfile(info, io.BytesIO(data))
        assert other.post("/api/backups/receive?name=meshfu-backup-20261211-030000.tar.gz", content=good.read_bytes(), headers={"Authorization": "Bearer " + key}).status_code == 200
    assert seen == [False]                                          # read in a worker thread, with no event loop in it


def test_a_copy_that_fails_leaves_no_part_file(tmp_path, monkeypatch):
    usb = tmp_path / "usb"; usb.mkdir()
    with TestClient(app(tmp_path / "srv")) as c:
        c.put("/api/backup-schedule", json={"folder": str(usb)}, headers=H)

        def full(src, dst, n=0):
            dst.write(b"half")
            raise OSError(28, "No space left on device")
        monkeypatch.setattr(BS.shutil, "copyfileobj", full)
        s = c.post("/api/backup-schedule/run", headers=H).json()
        assert not s["ok"] and "No space" in s["error"]
        assert os.listdir(usb) == []


def test_a_due_time_set_while_the_clock_ran_ahead_is_worked_out_again():
    prefs = {}
    store = types.SimpleNamespace(pref=prefs.get, set_pref=prefs.__setitem__)
    sched = BS.BackupSchedule(store, None, None)
    now = time.time()
    c = {"on": True, "every_h": 6}
    assert sched._sane(c, now + 3600, now) == now + 3600                        # an ordinary due time stays
    assert sched._sane(c, now + 366 * 86400, now) == now + 300                   # a year off: due again shortly
    assert prefs["backup_due"] == now + 300
    daily = sched._sane({"on": True, "every_h": 24, "at": "03:00"}, now + 40 * 86400, now)
    assert now < daily <= now + 86400
