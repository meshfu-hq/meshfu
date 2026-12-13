"""Certificate enrollment for TAK devices: the device makes its own key and asks this server for a certificate, by name
and a one-time password an administrator handed out. The key never leaves the device, and no file with a private key
in it has to be carried around (the other way, a ready package, stays for those who want it).

The door is the one TAK apps knock at (port 8446 by default; TLS with this server's certificate, the device has none
yet), and the questions and answers are the app's own, taken from the published source of the official TAK Server and
of ATAK (the project's research notes give file and line):
  GET  /Marti/api/tls/config                 what goes on the certificate beside the name: must hold a nameEntries element
  POST /Marti/api/tls/signClient/v2          the signing request (base64 without its BEGIN and END lines); the current
                                             app asks for XML, others get JSON
  POST /Marti/api/tls/signClient             the older app: answered with a PKCS#12 store
  GET  /Marti/api/tls/profile/enrollment     must answer 204 (or a package): anything else and the app reports failure
Each but the last needs the name and password (HTTP Basic). A password works until it has got a certificate, and for ten
minutes after, so that an answer lost on the way can be asked for again; then never. Wrong passwords are counted per
address and name, and after a few nothing more is checked for a while.
"""
import base64, hashlib, hmac, json, os, re, secrets, time

from .tak_http import Reply

NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,39}$")
PASSWORD_DAYS, GRACE_S = 7, 600
TRIES, TRIES_WINDOW_S = 8, 600
ALPHABET = "abcdefghjkmnpqrstuvwxyz23456789"          # no letters and digits that are taken for each other when typed from paper


def _hash(password, salt):
    return hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 200_000).hex()


class EnrollError(Exception):
    pass


class Enrollment:
    def __init__(self, certs, load, save, audit=lambda text, detail: None, issued=lambda name, cert, how: None):
        """load() -> the list of people, save(list) keeps it. issued(name, certificate, how): told of every certificate made."""
        self.certs, self._load, self._save, self.audit, self.issued = certs, load, save, audit, issued
        self._fails = {}                                  # (address, name) -> [times]

    # ---- the people an administrator let enroll
    def people(self):
        now = time.time()
        return [{"name": p["name"], "until": p["until"], "made": p["made"], "used": p.get("used"), "uid": p.get("uid") or "",
                 "state": "enrolled" if p.get("used") else "expired" if p["until"] < now else "waiting"} for p in self._load()]

    def add(self, name, days=PASSWORD_DAYS):
        """A name and a new one-time password for it (given back once, never kept in the clear). A name that is there
        already gets a new password: that is how a device enrolls again."""
        name = str(name or "").strip()
        if not NAME.match(name):
            raise EnrollError("A name for enrollment is 1 to 40 letters, digits, dots, dashes or underscores.")
        try:
            days = max(1, min(90, int(days)))
        except (TypeError, ValueError):
            days = PASSWORD_DAYS
        rows = [p for p in self._load() if p["name"] != name]
        if len(rows) >= 500:
            raise EnrollError("That is more people than this server enrolls (500). Remove some first.")
        password = "-".join("".join(secrets.choice(ALPHABET) for _ in range(4)) for _ in range(3))
        salt = secrets.token_bytes(16)
        now = time.time()
        rows.append({"name": name, "salt": salt.hex(), "hash": _hash(password, salt), "made": now, "until": now + days * 86400, "used": None, "uid": ""})
        self._save(rows)
        return {"name": name, "password": password, "until": now + days * 86400}

    def remove(self, name):
        rows = self._load()
        kept = [p for p in rows if p["name"] != name]
        if len(kept) == len(rows):
            raise EnrollError("Nobody of that name is listed for enrollment.")
        self._save(kept)

    def check(self, name, password, address="", now=None):
        """The row of a name and password that may enroll now, or None. Counted and slowed when wrong."""
        now = now or time.time()
        key = (address, str(name)[:60])
        tries = [t for t in self._fails.get(key, []) if t > now - TRIES_WINDOW_S]
        if len(tries) >= TRIES:
            self._fails[key] = tries
            return None
        row = next((p for p in self._load() if p["name"] == name), None)
        good = False
        if row and isinstance(password, str) and password:
            good = hmac.compare_digest(_hash(password, bytes.fromhex(row["salt"])), row["hash"])
            good = good and row["until"] > now and (not row.get("used") or row["used"] > now - GRACE_S)
        if not good:
            self._fails[key] = tries + [now]
            if len(self._fails) > 5000:
                self._fails.clear()
            return None
        self._fails.pop(key, None)
        return row

    def _used(self, name, uid):
        rows = self._load()
        for p in rows:
            if p["name"] == name and not p.get("used"):
                p["used"], p["uid"] = time.time(), str(uid or "")[:200]
        self._save(rows)

    # ---- the door
    def most_body(self, req):
        return 64 * 1024

    def _who(self, req):
        head = req.header("authorization")
        if not head.lower().startswith("basic "):
            return None
        try:
            name, _, password = base64.b64decode(head[6:].strip()).decode("utf-8").partition(":")
        except (ValueError, UnicodeDecodeError):
            return None
        return self.check(name, password, req.peer.rsplit(":", 1)[0])

    def handle(self, req):
        path = req.path.rstrip("/")
        if req.method == "GET" and path == "/Marti/api/tls/profile/enrollment":
            return Reply(204, "")                         # nothing more to hand out; said so, or the app reports the enrollment as failed
        if path not in ("/Marti/api/tls/config", "/Marti/api/tls/signClient", "/Marti/api/tls/signClient/v2"):
            return Reply(404, "This server has nothing at that address.")
        row = self._who(req)
        if row is None:
            return Reply(401, "The name or the password is not right, or the password has been used or has run out.", headers={"WWW-Authenticate": 'Basic realm="MeshFu"'})
        if path == "/Marti/api/tls/config":
            if req.method != "GET":
                return Reply(405, "")
            return Reply(200, '<?xml version="1.0" encoding="UTF-8" standalone="yes"?><certificateConfig><nameEntries><nameEntry name="O" value="MeshFu"/></nameEntries></certificateConfig>',
                         kind="application/xml")
        if req.method != "POST":
            return Reply(405, "")
        try:
            cert, ca = self.certs.sign_request((req.body or b"").decode("ascii", "replace"), row["name"])
        except ValueError as e:
            return Reply(400, str(e))
        uid = req.query.get("clientUid") or req.query.get("clientUID") or ""
        self._used(row["name"], uid)
        self.issued(row["name"], cert, "enrollment")
        self.audit("TAK device certificate issued", "%s (by enrollment%s)" % (row["name"], ", device " + uid[:60] if uid else ""))
        if path.endswith("/v2"):
            accept = req.header("accept").lower()
            if "xml" in accept:
                return Reply(200, self.certs.enrollment_xml(cert, ca), kind="application/xml")
            return Reply(200, self.certs.enrollment_json(cert, ca), kind="text/plain" if "itak" in req.header("user-agent").lower() else "application/json")
        return Reply(200, self.certs.enrollment_p12(cert, ca), kind="application/x-pkcs12")
