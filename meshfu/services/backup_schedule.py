"""Scheduled backups with a restore test (core/backup.py makes the file).

On a schedule (off at first), a copy of the whole install is made, put back into a scratch folder to prove it can be
restored (the database opens, passes SQLite's own integrity check and holds the same accounts and radios), and then:
- written to a folder, such as a USB disk mounted on this computer, keeping the newest few; or
- sent to another MeshFu server, which keeps the newest few under received-backups/ (receiving is off there until an
  administrator switches it on). Its certificate is checked as usual, or against a fingerprint given here for a
  server with a certificate of its own making. The other server gives a receiving key, which lets its holder leave
  backups there and do nothing else.

Nothing is sent to another server while MeshFu is dark; a folder on this computer is still written.
The file holds keys and password hashes: the folder or the other server must be kept like a key.
"""
import asyncio, datetime, hashlib, os, re, shutil, sqlite3, ssl, tarfile, tempfile, time, types, urllib.parse, urllib.request

from ..core import backup as install_backup

EVERY = (6, 12, 24, 168)                       # hours between two backups
NAME = re.compile(r"meshfu-backup-\d{8}-\d{6}\.tar\.gz")
DEFAULTS = {"on": False, "every_h": 24, "at": "03:00", "target": "folder", "folder": "", "server_url": "", "server_token": "", "pin": "",
            "keep": 7, "from": "", "receive": False, "receive_keep": 7}
MAX_RECEIVED = 8 * 1024 ** 3                   # one received backup at most


class BackupError(Exception):
    pass


def stamp(t=None):
    return time.strftime("%Y%m%d-%H%M%S", time.localtime(t or time.time()))


def next_time(conf, last, now=None):
    """When the next backup is due: every 6 or 12 hours from the last, or each day (or week) at the time chosen."""
    now = now or time.time()
    every = int(conf.get("every_h") or 24)
    if every < 24:
        return (last + every * 3600) if last else now + 300
    h, m = (int(v) for v in (conf.get("at") or "03:00").split(":"))
    day = datetime.datetime.fromtimestamp(now).replace(hour=h, minute=m, second=0, microsecond=0)
    t = day.timestamp() if day.timestamp() > now else (day + datetime.timedelta(days=1)).timestamp()
    if last:
        while t - last < every * 3600 - 3600:                         # not sooner than the interval after the last one
            t += 86400
    return t


def restore_test(path, live_db):
    """Put the backup back into a scratch folder and check it. Returns (ok, sentence)."""
    scratch = tempfile.mkdtemp(prefix="restore-test-", dir=os.path.dirname(live_db))
    try:
        cfg = types.SimpleNamespace(data_dir=scratch, db_path=os.path.join(scratch, "meshfu.db"))
        done = install_backup.restore(cfg, path)
        db = sqlite3.connect("file:%s?mode=ro" % cfg.db_path, uri=True)
        try:
            check = db.execute("PRAGMA integrity_check").fetchone()[0]
            tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            counts = {t: db.execute("SELECT COUNT(*) FROM %s" % t).fetchone()[0] for t in ("accounts", "radios") if t in tables}
        finally:
            db.close()
        if check != "ok":
            return False, "The restored database is damaged: %s." % check[:120]
        live = sqlite3.connect("file:%s?mode=ro" % live_db, uri=True)
        try:
            want = {t: live.execute("SELECT COUNT(*) FROM %s" % t).fetchone()[0] for t in counts}
        finally:
            live.close()
        if counts != want:
            return False, "The restored database does not hold the same accounts and radios as this server."
        return True, "Restored into a scratch folder: %d files, the database checked and the same %d accounts and %d radios." % (
            len(done), counts.get("accounts", 0), counts.get("radios", 0))
    except Exception as e:
        return False, "The backup could not be restored: %s" % (str(e)[:160] or e.__class__.__name__)
    finally:
        shutil.rmtree(scratch, ignore_errors=True)


def prune(folder, keep):
    """Remove the oldest backups in folder beyond the newest `keep` (only files named like MeshFu's backups)."""
    files = sorted(f for f in os.listdir(folder) if NAME.fullmatch(f))
    gone = files[:-keep] if keep > 0 else []
    for f in gone:
        try:
            os.remove(os.path.join(folder, f))
        except OSError:
            pass
    return len(gone)


def _context(url, pin):
    if not url.startswith("https://"):
        return None
    if pin:                                    # a certificate of the server's own making: checked against its fingerprint
        c = ssl.create_default_context()
        c.check_hostname, c.verify_mode = False, ssl.CERT_NONE
        return c
    return ssl.create_default_context()


def fingerprint(url, timeout=10):
    """The SHA-256 fingerprint of the certificate a server shows, as hex pairs."""
    u = urllib.parse.urlsplit(url)
    pem = ssl.get_server_certificate((u.hostname, u.port or 443), timeout=timeout)
    der = ssl.PEM_cert_to_DER_cert(pem)
    return ":".join("%02X" % b for b in hashlib.sha256(der).digest())


def norm_pin(pin):
    p = re.sub(r"[^0-9A-Fa-f]", "", pin or "").upper()
    return ":".join(p[i:i + 2] for i in range(0, len(p), 2)) if len(p) == 64 else ""


class BackupSchedule:
    def __init__(self, store, cfg, vault, is_dark=lambda: False, audit=None):
        self.store, self.cfg, self.vault, self.is_dark = store, cfg, vault, is_dark
        self.audit = audit or (lambda *a: None)
        self.task, self.running = None, False

    # ---- settings
    def conf(self, secret=False):
        c = dict(DEFAULTS, **(self.store.pref("backup_schedule") or {}))
        tok = c.get("server_token") or ""
        if secret:
            c["server_token"] = self.vault.open(tok) if tok else ""
        else:
            c["server_token"] = ""
            c["has_token"] = bool(tok)
        return c

    def status(self):
        s = dict(self.store.pref("backup_status") or {})
        c = self.conf()
        s["next"] = self.store.pref("backup_due") if c["on"] else None
        s["running"] = self.running
        return s

    def own_fingerprint(self):
        """The fingerprint of this server's own web certificate, for another server to check it by."""
        path = getattr(self.cfg, "tls_cert", "") or os.path.join(self.cfg.data_dir, "web-tls", "server.pem")
        try:
            der = ssl.PEM_cert_to_DER_cert(open(path, encoding="ascii").read().split("-----END CERTIFICATE-----")[0] + "-----END CERTIFICATE-----\n")
        except (OSError, ValueError):
            return ""
        return ":".join("%02X" % b for b in hashlib.sha256(der).digest())

    def view(self):
        return {"fingerprint": self.own_fingerprint(), "conf": self.conf(), "status": self.status(), "every": list(EVERY), "received": self.received(), "has_receive_key": bool(self.store.pref("backup_receive_key"))}

    def check_folder(self, folder):
        folder = os.path.realpath(os.path.expanduser(str(folder or "").strip()))
        if not folder or folder == "/" or not os.path.isabs(folder):
            raise BackupError("Give the folder as a full path, such as /media/usb/meshfu-backups.")
        data = os.path.realpath(self.cfg.data_dir)
        if folder == data or folder.startswith(data + os.sep):
            raise BackupError("Choose a folder outside MeshFu's own data folder, ideally on another disk.")
        if not os.path.isdir(folder):
            raise BackupError("That folder does not exist on this server (is the disk plugged in and mounted?).")
        if not os.access(folder, os.W_OK):
            raise BackupError("MeshFu cannot write to that folder.")
        return folder

    def same_disk(self, folder):
        try:
            return os.stat(folder).st_dev == os.stat(self.cfg.data_dir).st_dev
        except OSError:
            return False

    def save(self, body):
        c = dict(DEFAULTS, **(self.store.pref("backup_schedule") or {}))
        for k in ("on", "receive"):
            if k in body:
                c[k] = bool(body[k])
        if "every_h" in body:
            if int(body["every_h"]) not in EVERY:
                raise BackupError("Choose every 6 or 12 hours, each day or each week.")
            c["every_h"] = int(body["every_h"])
        if "at" in body:
            if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", str(body["at"])):
                raise BackupError("Give the time as hours and minutes, such as 03:00.")
            c["at"] = str(body["at"])
        if "target" in body:
            if body["target"] not in ("folder", "server"):
                raise BackupError("Choose a folder or another MeshFu server.")
            c["target"] = body["target"]
        if "folder" in body:
            c["folder"] = self.check_folder(body["folder"]) if str(body["folder"] or "").strip() else ""
        if "server_url" in body:
            url = str(body["server_url"] or "").strip().rstrip("/")
            if url and not re.fullmatch(r"https?://[A-Za-z0-9.\-\[\]:]+(:\d+)?", url):
                raise BackupError("Give the other server's address, such as https://192.168.1.20:8443.")
            c["server_url"] = url
        if body.get("server_token"):
            c["server_token"] = self.vault.seal(str(body["server_token"]).strip())
        if "pin" in body:
            pin = norm_pin(body["pin"])
            if body["pin"] and not pin:
                raise BackupError("A certificate fingerprint is 64 hexadecimal digits (SHA-256).")
            c["pin"] = pin
        for k, top in (("keep", 100), ("receive_keep", 30)):
            if k in body:
                c[k] = max(1, min(top, int(body[k])))
        if "from" in body:
            c["from"] = re.sub(r"[^A-Za-z0-9._-]", "-", str(body["from"] or ""))[:40]
        if c["on"]:
            if c["target"] == "folder" and not c["folder"]:
                raise BackupError("Choose the folder backups go to first.")
            if c["target"] == "server" and not (c["server_url"] and c["server_token"]):
                raise BackupError("Give the other server's address and the receiving key made there first.")
        self.store.set_pref("backup_schedule", c)
        self.store.set_pref("backup_due", next_time(c, (self.store.pref("backup_status") or {}).get("last") or 0) if c["on"] else None)
        return self.view()

    # ---- making one
    async def run_now(self, who="schedule"):
        if self.running:
            raise BackupError("A backup is being made now.")
        self.running = True
        try:
            return await asyncio.get_running_loop().run_in_executor(None, self._run, who)
        finally:
            self.running = False

    def _run(self, who):
        c = self.conf(secret=True)
        t0 = time.time()
        name = "meshfu-backup-%s.tar.gz" % stamp(t0)
        tmp = os.path.join(self.cfg.data_dir, ".backup-%s.tmp" % stamp(t0))
        st = {"last": t0, "ok": False, "file": name, "target": c["target"], "error": "", "test": None, "note": ""}
        try:
            install_backup.make(self.cfg, tmp)
            st["bytes"] = os.path.getsize(tmp)
            ok, said = restore_test(tmp, self.cfg.db_path)
            st["test"] = {"ok": ok, "said": said}
            if not ok:
                raise BackupError("The restore test failed, so this backup was not kept: " + said)
            if c["target"] == "folder":
                folder = self.check_folder(c["folder"])
                dest = os.path.join(folder, name)
                shutil.copyfile(tmp, dest + ".part")
                os.chmod(dest + ".part", 0o600)
                os.replace(dest + ".part", dest)
                st["where"] = folder
                st["pruned"] = prune(folder, int(c["keep"]))
                if self.same_disk(folder):
                    st["note"] = "same_disk"
            else:
                if self.is_dark():
                    raise BackupError("MeshFu is dark: nothing is sent to another server. The backup was made and tested, not sent.")
                st["where"] = c["server_url"]
                st["sent"] = self.send(tmp, name, c)
            st["ok"] = True
        except BackupError as e:
            st["error"] = str(e)
        except Exception as e:
            st["error"] = "The backup failed: %s" % (str(e)[:200] or e.__class__.__name__)
        finally:
            try:
                os.remove(tmp)
            except OSError:
                pass
        st["seconds"] = round(time.time() - t0, 1)
        self.store.set_pref("backup_status", st)
        if c["on"]:
            self.store.set_pref("backup_due", next_time(c, t0))
        self.audit(who, "scheduled backup" if who == "schedule" else "backup made now", (st.get("where") or "") + (" ok" if st["ok"] else ": " + st["error"][:120]))
        return self.status()

    def send(self, path, name, c):
        url = c["server_url"] + "/api/backups/receive?" + urllib.parse.urlencode({"name": name, "from": c.get("from") or "server", "keep": c["keep"]})
        size = os.path.getsize(path)
        digest = hashlib.sha256()
        with open(path, "rb") as fh:
            for chunk in iter(lambda: fh.read(1 << 20), b""):
                digest.update(chunk)
        if c.get("pin") and c["server_url"].startswith("https://") and fingerprint(c["server_url"]) != c["pin"]:
            raise BackupError("The other server's certificate does not match the fingerprint given here. Nothing was sent.")
        with open(path, "rb") as fh:
            req = urllib.request.Request(url, data=fh, method="POST", headers={"Authorization": "Bearer " + c["server_token"], "Content-Type": "application/gzip",
                                                                              "Content-Length": str(size), "X-Backup-SHA256": digest.hexdigest()})
            try:
                with urllib.request.urlopen(req, timeout=600, context=_context(c["server_url"], c.get("pin"))) as r:
                    import json
                    out = json.loads(r.read() or b"{}")
            except urllib.error.HTTPError as e:
                detail = e.read()[:300].decode("utf-8", "replace")
                raise BackupError("The other server refused the backup (%d): %s" % (e.code, detail))
            except (urllib.error.URLError, OSError) as e:
                raise BackupError("The other server could not be reached: %s" % (str(getattr(e, "reason", e))[:160]))
        if out.get("sha256") != digest.hexdigest():
            raise BackupError("The other server did not receive the backup whole.")
        return {"bytes": size, "kept": out.get("kept")}

    # ---- receiving one from another server
    def new_key(self):
        """A new receiving key (the old one stops working). Only its hash is kept; it is shown once."""
        import secrets
        key = "mfb_" + secrets.token_urlsafe(32)
        self.store.set_pref("backup_receive_key", hashlib.sha256(key.encode()).hexdigest())
        return key

    def key_ok(self, token):
        import hmac
        want = self.store.pref("backup_receive_key") or ""
        return bool(want and token) and hmac.compare_digest(hashlib.sha256(str(token).encode()).hexdigest(), want)

    def received_dir(self, sender=None):
        base = os.path.join(self.cfg.data_dir, "received-backups")
        return os.path.join(base, sender) if sender else base

    def received(self):
        base, out = self.received_dir(), []
        if not os.path.isdir(base):
            return out
        for sender in sorted(os.listdir(base)):
            folder = os.path.join(base, sender)
            files = sorted(f for f in os.listdir(folder) if NAME.fullmatch(f)) if os.path.isdir(folder) else []
            if files:
                newest = os.path.join(folder, files[-1])
                out.append({"from": sender, "count": len(files), "newest": files[-1], "t": int(os.path.getmtime(newest)), "bytes": os.path.getsize(newest)})
        return out

    async def receive(self, stream, name, sender, keep, sha):
        c = self.conf()
        if not c["receive"]:
            raise BackupError("This server does not take backups from other servers. An administrator can switch that on under Settings, Server.")
        if not NAME.fullmatch(name or ""):
            raise BackupError("That is not a MeshFu backup's name.")
        sender = re.sub(r"[^A-Za-z0-9._-]", "-", sender or "server")[:40].strip(".") or "server"
        folder = self.received_dir(sender)
        os.makedirs(folder, mode=0o700, exist_ok=True)
        part, digest, n = os.path.join(folder, name + ".part"), hashlib.sha256(), 0
        fd = os.open(part, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        try:
            with os.fdopen(fd, "wb") as fh:
                async for chunk in stream:
                    n += len(chunk)
                    if n > MAX_RECEIVED:
                        raise BackupError("That backup is too big.")
                    digest.update(chunk)
                    fh.write(chunk)
            if sha and sha != digest.hexdigest():
                raise BackupError("The backup did not arrive whole.")
            try:
                with tarfile.open(part, "r:gz") as tar:
                    if "meshfu.db" not in tar.getnames():
                        raise BackupError("That is not a MeshFu backup.")
            except tarfile.TarError:
                raise BackupError("That is not a MeshFu backup.")
            os.replace(part, os.path.join(folder, name))
        except BaseException:
            try:
                os.remove(part)
            except OSError:
                pass
            raise
        prune(folder, max(1, min(int(c["receive_keep"]), int(keep or c["receive_keep"]))))
        return {"sha256": digest.hexdigest(), "bytes": n, "kept": len([f for f in os.listdir(folder) if NAME.fullmatch(f)])}

    # ---- the schedule
    def start(self):
        if self.task is None or self.task.done():
            self.task = asyncio.get_running_loop().create_task(self._loop())

    def close(self):
        if self.task is not None and not self.task.done():
            self.task.cancel()

    async def _loop(self):
        while True:
            await asyncio.sleep(60)
            try:
                c, due = self.conf(), self.store.pref("backup_due")
                if c["on"] and due and not self.running and time.time() >= due:
                    await self.run_now()
            except asyncio.CancelledError:
                raise
            except Exception:
                pass
