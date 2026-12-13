"""The lock on contacts and kept message history: optional, off at first (docs/LOCK.md).

One passphrase locks the words of messages and contacts' details (name, notes, phones, emails, call signs, Reticulum
addresses) in MeshFu's database. Who sent a message, when, on which radio and channel, and how it traveled stay
readable, so MeshFu keeps working while it is locked.

Underneath, with well-known parts only (the cryptography package):
- a master secret of 32 random bytes, kept only wrapped: once under a key made from the passphrase and once under the
  recovery key (scrypt, n=2^15, r=8, p=1, then AES-256-GCM);
- from it (HKDF-SHA256, a different label each): an X25519 key pair and a data key;
- a value written while unlocked: AES-256-GCM with the data key, "mfl1:k:" + base64(nonce | ciphertext);
- a value written while locked (a message that arrives): sealed to the public key with HPKE (RFC 9180, base mode,
  DHKEM(X25519, HKDF-SHA256), HKDF-SHA256, AES-256-GCM), "mfl1:s:" + base64(enc | ciphertext). Only the private
  key, made from the master secret, opens it; on the next unlock it is written again with the data key.
Each value is bound to its column (the label "meshfu-lock|<column>"). The prefix alone never makes a value locked:
anyone on the mesh can send a message whose words begin "mfl1:", so while the lock is on every value is locked
whatever it begins with, and a stored value counts as locked only when it opens with the keys (AES-GCM and HPKE refuse
anything not made with them). A value that begins with the prefix but does not open is plain text. The master secret,
the private key and the data key are held only in memory, from an unlock to the next lock (by hand, after the idle
time, or when MeshFu stops).
"""
import base64, os, threading, time, unicodedata

PFX = "mfl1:"
COLS = ("text", "name", "notes", "phones", "emails", "calls", "lxmf")
TABLES = {"messages": ("text",), "people": ("name", "notes", "phones", "emails", "calls", "lxmf")}
SCRYPT = {"n": 2 ** 15, "r": 8, "p": 1}
ALGORITHMS = {"wrap": "scrypt (n=2^15, r=8, p=1) + AES-256-GCM", "derive": "HKDF-SHA256",
              "data": "AES-256-GCM", "seal": "HPKE base mode: DHKEM(X25519, HKDF-SHA256), HKDF-SHA256, AES-256-GCM (RFC 9180)"}
MIN_PASSPHRASE = 10
IDLE_DEFAULT = 60                    # minutes without anyone using MeshFu's page before it locks again (0: only by hand)
TRIES, TRY_WINDOW = 5, 60            # wrong passphrases in a minute before it waits

WHY = {
    "messages": "Message history is locked. An administrator can unlock it under Settings, History.",
    "contacts": "Contacts are locked. An administrator can unlock them under Settings, History.",
    "search": "The words of messages are locked, so they cannot be searched. Unlock them under Settings, History, "
              "or search by person, channel, date or route.",
    "export": "Message history and contacts are locked. Unlock them under Settings, History, to export them.",
}


class Locked(Exception):
    """Something that needs the words of messages or contacts' details while they are locked."""
    def __init__(self, what):
        super().__init__(WHY.get(what, WHY["messages"]))
        self.what = what


class WrongSecret(ValueError):
    """A passphrase or recovery key that does not open the lock (each one is in the activity log)."""


def _b64(b):
    return base64.b64encode(b).decode()


def _unb64(s):
    return base64.b64decode(s.encode())


def _aad(col):
    return b"meshfu-lock|" + col.encode()


def _suite():
    try:
        from cryptography.hazmat.primitives import hpke
    except ImportError:
        raise ValueError("The lock needs version 47 or newer of the cryptography package, which this MeshFu does not have.")
    return hpke.Suite(hpke.KEM.X25519, hpke.KDF.HKDF_SHA256, hpke.AEAD.AES_256_GCM)


def _scrypt(secret, salt, n, r, p):
    from cryptography.hazmat.primitives.kdf.scrypt import Scrypt
    return Scrypt(salt=salt, length=32, n=n, r=r, p=p).derive(secret)


def _wrap(secret, master):
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    salt, nonce = os.urandom(16), os.urandom(12)
    kek = _scrypt(secret, salt, **SCRYPT)
    return dict(SCRYPT, kdf="scrypt", salt=_b64(salt), nonce=_b64(nonce), ct=_b64(AESGCM(kek).encrypt(nonce, master, b"meshfu-lock|master")))


def _unwrap(w, secret):
    from cryptography.exceptions import InvalidTag
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    kek = _scrypt(secret, _unb64(w["salt"]), int(w["n"]), int(w["r"]), int(w["p"]))
    try:
        return AESGCM(kek).decrypt(_unb64(w["nonce"]), _unb64(w["ct"]), b"meshfu-lock|master")
    except InvalidTag:
        return None


def _derive(master, what):
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.kdf.hkdf import HKDF
    return HKDF(algorithm=hashes.SHA256(), length=32, salt=None, info=b"meshfu-lock|" + what).derive(master)


def _keys(master):
    from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey
    from cryptography.hazmat.primitives import serialization
    priv = X25519PrivateKey.from_private_bytes(_derive(master, b"x25519"))
    pub = priv.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
    return priv, pub, _derive(master, b"data")


def passphrase_bytes(p):
    return unicodedata.normalize("NFC", str(p or "")).encode("utf-8")


def recovery_text(key):
    s = base64.b32encode(key).decode().rstrip("=")
    return "-".join(s[i:i + 4] for i in range(0, len(s), 4))


def recovery_bytes(text):
    s = "".join(c for c in str(text or "").upper() if c.isalnum())
    try:
        b = base64.b32decode(s + "=" * (-len(s) % 8))
    except (ValueError, base64.binascii.Error):
        return None
    return b if len(b) == 32 else None


class Lock:
    def __init__(self, store, publish=lambda radio_id, kind, data: None, clock=time.time):
        self.store, self.publish, self.clock = store, publish, clock
        self._mu = threading.RLock()
        self._priv = self._dek = None
        self._pub_key = None
        self.kr = store.pref("lock") or None
        self.last_used = clock()
        self._fails = []
        self._fails_mu = threading.Lock()              # wrong tries are counted under it: parallel tries cannot all slip past
        self._plain = False                            # True while it is being switched off: new values are kept plain
        self.busy = ""                                 # what it is doing now that takes a while (writing everything again)
        if self.kr:
            store._run("PRAGMA secure_delete=ON")      # what is deleted from now on is overwritten, not left in free space

    # ---- state
    @property
    def on(self):
        return bool(self.kr)

    @property
    def locked(self):
        return bool(self.kr) and self._dek is None

    def state(self):
        st = {"on": self.on, "locked": self.locked, "idle_min": (self.kr or {}).get("idle_min", IDLE_DEFAULT), "busy": self.busy,
              "min_passphrase": MIN_PASSPHRASE}
        if self.kr:
            st.update(since=self.kr.get("since"), algorithms=self.kr.get("algorithms"), waiting=self.waiting(),
                      recovery_made=self.kr.get("recovery_made"), unlocked_at=getattr(self, "unlocked_at", None) if not self.locked else None)
        return st

    def waiting(self):
        """Messages that arrived while locked and are still sealed to the public key."""
        r = self.store._one("SELECT COUNT(*) AS n FROM messages WHERE text LIKE 'mfl1:s:%'")
        return r["n"] if r else 0

    def _changed(self):
        try:
            self.publish(None, "lock", {"on": self.on, "locked": self.locked})
        except Exception:
            pass

    # ---- values
    def _pub(self):
        if self._pub_key is None:
            from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PublicKey
            self._pub_key = X25519PublicKey.from_public_bytes(_unb64(self.kr["pub"]))
        return self._pub_key

    def seal(self, col, value):
        """A value for the database: locked when the lock is on (with the data key while unlocked, else sealed)."""
        # even a value that begins "mfl1:" is locked: words from the mesh can begin that way, and a value passed over here
        # as already locked would stay plain on disk and break switching the lock on and off
        if not self.kr or self._plain or col not in COLS or not isinstance(value, str) or not value:
            return value
        dek = self._dek
        if dek is not None:
            from cryptography.hazmat.primitives.ciphers.aead import AESGCM
            nonce = os.urandom(12)
            return PFX + "k:" + _b64(nonce + AESGCM(dek).encrypt(nonce, value.encode("utf-8"), _aad(col)))
        return PFX + "s:" + _b64(_suite().encrypt(value.encode("utf-8"), self._pub(), info=_aad(col)))

    def _open(self, col, value, dek, priv):
        """The plain value, or an exception when it does not open (then it is plain text that only looks locked)."""
        if not value.startswith(PFX) or len(value) < 8 or value[6] != ":":
            raise ValueError("not a locked value")
        data = _unb64(value[7:])
        if value[5] == "k":
            from cryptography.hazmat.primitives.ciphers.aead import AESGCM
            return AESGCM(dek).decrypt(data[:12], data[12:], _aad(col)).decode("utf-8")
        if value[5] == "s":
            return _suite().decrypt(data, priv, info=_aad(col)).decode("utf-8")
        raise ValueError("unknown kind")

    def open_row(self, row):
        """A row read from the database with its locked values opened, or (while locked) emptied and marked."""
        dek, priv = self._dek, self._priv
        for c in COLS:
            v = row.get(c)
            if isinstance(v, str) and v.startswith(PFX):
                if dek is None:
                    row[c], row["locked"] = "", True
                    continue
                try:
                    row[c] = self._open(c, v, dek, priv)
                except Exception:
                    pass                               # unlocked and it does not open: plain words that begin like a locked value
        return row

    def redact(self, kind, data):
        """An event for the open pages: while locked, a message's words are not sent."""
        if self.locked and kind == "message" and isinstance(data, dict) and data.get("text"):
            return dict(data, text="", locked=True)
        return data

    def need(self, what):
        """Raise Locked if the words or details are locked right now."""
        if self.locked:
            raise Locked(what)

    # ---- turning it on and off, unlocking and locking
    def setup(self, passphrase, idle_min=IDLE_DEFAULT):
        """Enable the lock: everything kept is locked at once. Returns the recovery key (shown once)."""
        pw = passphrase_bytes(passphrase)
        if len(str(passphrase or "")) < MIN_PASSPHRASE:
            raise ValueError("The passphrase needs at least %d characters." % MIN_PASSPHRASE)
        _suite()
        with self._mu:
            if self.kr:
                raise ValueError("The lock is already on.")
            master, rk = os.urandom(32), os.urandom(32)
            priv, pub, dek = _keys(master)
            kr = {"v": 1, "algorithms": ALGORITHMS, "pub": _b64(pub), "since": self.clock(), "idle_min": self._idle(idle_min),
                  "wraps": {"passphrase": _wrap(pw, master), "recovery": _wrap(rk, master)}, "recovery_made": self.clock()}
            self.store._run("PRAGMA secure_delete=ON")
            self.store.set_pref("lock", kr)
            self.kr, self._pub_key = kr, None
            self._load(priv, dek)
            self._lock_everything()
            self._scrub()
        self._changed()
        return recovery_text(rk)

    @staticmethod
    def _idle(v):
        try:
            return max(0, min(24 * 60, int(v)))
        except (TypeError, ValueError):
            return IDLE_DEFAULT

    def _load(self, priv, dek):
        self._priv, self._dek = priv, dek
        self.unlocked_at = self.last_used = self.clock()

    def _master(self, passphrase=None, recovery=None):
        """The master secret from the passphrase or the recovery key, or ValueError (counted, a wait after a few)."""
        if not self.kr:
            raise ValueError("The lock is off.")
        now = self.clock()
        with self._fails_mu:                          # counted before the slow scrypt, so parallel tries are counted too
            self._fails = [t for t in self._fails if now - t < TRY_WINDOW]
            if len(self._fails) >= TRIES:
                raise ValueError("Too many wrong tries. Wait a minute, then try again.")
            self._fails.append(now)
        if recovery:
            key = recovery_bytes(recovery)
            master = _unwrap(self.kr["wraps"]["recovery"], key) if key else None
            wrong = "That recovery key does not open the lock."
        else:
            master = _unwrap(self.kr["wraps"]["passphrase"], passphrase_bytes(passphrase))
            wrong = "That passphrase does not open the lock."
        if master is None:
            raise WrongSecret(wrong)
        with self._fails_mu:
            self._fails = []
        return master

    def unlock(self, passphrase=None, recovery=None):
        master = self._master(passphrase, recovery)
        priv, pub, dek = _keys(master)
        if _b64(pub) != self.kr["pub"]:
            raise ValueError("The lock's keys do not match. Nothing was changed.")
        with self._mu:
            self._load(priv, dek)
            if self._lock_everything():                 # what arrived sealed is written again with the data key
                self._scrub()                           # plain words were still kept (switching on stopped half-way in an older version)
        self._changed()
        return self.state()

    def lock(self):
        with self._mu:
            self._priv = self._dek = None
        self._changed()
        return self.state()

    def change_passphrase(self, new, passphrase=None, recovery=None):
        if len(str(new or "")) < MIN_PASSPHRASE:
            raise ValueError("The passphrase needs at least %d characters." % MIN_PASSPHRASE)
        master = self._master(passphrase, recovery)
        with self._mu:
            kr = dict(self.kr, wraps=dict(self.kr["wraps"], passphrase=_wrap(passphrase_bytes(new), master)))
            self.store.set_pref("lock", kr)
            self.kr = kr
        return self.state()

    def new_recovery(self, passphrase):
        """A new recovery key (the old one stops working). Returns it (shown once)."""
        master = self._master(passphrase)
        rk = os.urandom(32)
        with self._mu:
            kr = dict(self.kr, wraps=dict(self.kr["wraps"], recovery=_wrap(rk, master)), recovery_made=self.clock())
            self.store.set_pref("lock", kr)
            self.kr = kr
        return recovery_text(rk)

    def set_idle(self, minutes):
        with self._mu:
            kr = dict(self.kr, idle_min=self._idle(minutes))
            self.store.set_pref("lock", kr)
            self.kr = kr
        return self.state()

    def off(self, passphrase=None, recovery=None):
        """Disable the lock: everything is written back as plain text."""
        master = self._master(passphrase, recovery)
        priv, _pub, dek = _keys(master)
        def plain(c, v):
            try:
                return self._open(c, v, dek, priv)
            except Exception:
                return v                               # does not open: it is plain already (words that begin "mfl1:")
        with self._mu:
            self._load(priv, dek)
            self.busy = "unlocking everything"
            self._plain = True                         # what arrives from now on is kept plain, so nothing is left locked behind the pass
            try:
                for _ in range(2):                     # twice: a message sealed just before _plain was set may land behind the first pass
                    for table, cols in TABLES.items():
                        for col in cols:
                            self._rewrite(table, col, lambda v, c=col: plain(c, v), "%s LIKE 'mfl1:%%'" % col)
                self.store._run("DELETE FROM prefs WHERE key='lock'")
            finally:
                self.busy, self._plain = "", False
            self.kr, self._pub_key, self._priv, self._dek = None, None, None, None
        self._changed()
        return self.state()

    # ---- idle
    def used(self):
        self.last_used = self.clock()

    def tick(self, now=None):
        """Lock again after the idle time with nobody using MeshFu's page. True if it locked now."""
        now = now or self.clock()
        idle = (self.kr or {}).get("idle_min", IDLE_DEFAULT)
        if self.kr and not self.locked and idle and now - self.last_used >= idle * 60:
            self.lock()
            self.store.audit("MeshFu", "lock: locked again after %d minutes unused" % idle)
            return True
        return False

    # ---- writing everything again
    def _rewrite(self, table, col, fn, where, batch=500):
        last = 0
        while True:
            rows = self.store._all("SELECT rowid AS k, %s AS v FROM %s WHERE rowid>? AND %s ORDER BY rowid LIMIT ?" % (col, table, where), (last, batch))
            if not rows:
                return
            new = [(fn(r["v"]), r) for r in rows]
            with self.store.tx() as db:
                for v, r in new:
                    if v != r["v"]:                    # values already right (locked with the data key) are not written again
                        db.execute("UPDATE %s SET %s=? WHERE rowid=?" % (table, col), (v, r["k"]))
            last = rows[-1]["k"]

    def _lock_everything(self):
        """Lock what is still plain, and write again with the data key what was sealed while locked. A value that begins
        "mfl1:" but does not open is plain words (from the mesh, or kept as is by older versions while the lock was on, or
        left when switching on stopped half-way): it is locked like any other."""
        dek, priv = self._dek, self._priv
        plain = [0]                                    # plain values found and locked: returned, so a scrub can follow

        def first(c, v):
            plain[0] += 1
            return self.seal(c, v)

        def again(c, v):
            try:
                p = self._open(c, v, dek, priv)
            except Exception:
                return first(c, v)
            return v if v[5] == "k" else self.seal(c, p)
        self.busy = "locking"
        try:
            for table, cols in TABLES.items():
                for col in cols:
                    self._rewrite(table, col, lambda v, c=col: first(c, v), "%s IS NOT NULL AND %s<>'' AND %s NOT LIKE 'mfl1:%%'" % (col, col, col))
                    self._rewrite(table, col, lambda v, c=col: again(c, v), "%s LIKE 'mfl1:%%'" % col)
            # the packets that carried messages hold their words too: their raw bytes are not kept while the lock is on
            self.store._run("UPDATE packets SET raw=NULL WHERE raw IS NOT NULL AND id IN (SELECT packet FROM messages WHERE packet IS NOT NULL)")
        finally:
            self.busy = ""
        return plain[0]

    def _scrub(self):
        """Plain text left in the database file's free space or its write-ahead log is overwritten."""
        self.store._run("VACUUM")
        self.store._run("PRAGMA wal_checkpoint(TRUNCATE)")
