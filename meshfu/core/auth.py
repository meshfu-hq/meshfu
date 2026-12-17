"""Accounts, sessions and the break-glass code.

Three levels: viewer (read), operator (chat, ask nodes, map, print), admin (radio settings, keys, accounts). Below them,
two levels for the simplified mode (api/simple_access.py): adult (the simple view only: their own conversations and their
circle) and kid (the kids' screen only: I'm OK, come and get me, where am I). These two rank below viewer, so every check
of a role refuses them; only the routes simple_access opens for each answer them.
Break glass: when no administrator or operator can be reached, a person AT THE MACHINE runs `meshfu break-glass`,
which prints a one-time code. Typed at the sign-in page, the code opens a short session at the level it was made
for. Making a code and using one are both written to the audit list, and administrators are shown it afterwards."""
import sys, sqlite3, hashlib, hmac, os, secrets, threading, time
from concurrent.futures import ThreadPoolExecutor

ROLES = ("viewer", "operator", "admin")
SIMPLE_ROLES = ("kid", "adult")      # the simplified mode's levels, below viewer (api/simple_access.py opens what each may use)
ALL_ROLES = SIMPLE_ROLES + ROLES
ROLE_WORDS = "kid, adult, viewer, operator or admin"
SESSION_S = 90 * 86400
GLASS_CODE_S = 15 * 60          # how long an unused code can be redeemed
GLASS_WORDS = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"      # no 0/O, 1/I


class AuthError(Exception):
    pass


def rank(role):
    """viewer 0, operator 1, admin 2; adult -1 and kid -2, below every level a route asks for; anything else lower still."""
    return ALL_ROLES.index(role) - len(SIMPLE_ROLES) if role in ALL_ROLES else -99


# Each password hash takes 16 MB for a moment (scrypt, n=2**14, r=8). Hashed in the request's own thread, many sign-ins
# at once (one per worker thread) each take their 16 MB at the same time, and the C library keeps memory freed in each
# of those threads for that thread: the server's memory climbed with every burst of sign-ins. So passwords are hashed
# in a few threads of their own, one at a time each; the others wait their turn (a hash takes a fraction of a second).
HASHING_AT_ONCE = 2
_hashing = ThreadPoolExecutor(HASHING_AT_ONCE, thread_name_prefix="password-hash")


def _hash_pw(password, salt=None):
    salt = salt or os.urandom(16)
    d = _hashing.submit(hashlib.scrypt, password.encode(), salt=salt, n=2 ** 14, r=8, p=1, dklen=32).result()
    return "scrypt$%s$%s" % (salt.hex(), d.hex())


def _check_pw(password, stored):
    try:
        _, salt, d = stored.split("$")
        return hmac.compare_digest(_hash_pw(password, bytes.fromhex(salt)), stored)
    except ValueError:
        return False


def _h(token):
    return hashlib.sha256(token.encode()).hexdigest()


class Auth:
    def __init__(self, store, api_token=""):
        self.store = store
        self.api_token = api_token      # MULTIMESH_TOKEN: a program's bearer token, administrator level (as Multimesh)
        self._fails, self._fails_mu = {}, threading.Lock()      # name -> times of wrong (or still being checked) passwords

    # ---- accounts
    def accounts(self):
        return self.store._all("SELECT id, name, role, disabled, created FROM accounts ORDER BY name")

    def has_accounts(self):
        return bool(self.store._one("SELECT 1 AS x FROM accounts WHERE disabled=0 LIMIT 1"))

    def add_account(self, name, role, password, by="setup"):
        if not all(isinstance(v, str) or v is None for v in (name, role, password)):     # a plugin or JSON may pass any type
            raise AuthError("Enter a name and a password of at least 8 characters.")
        name = (name or "").strip()
        if role not in ALL_ROLES:
            raise AuthError("The role must be %s." % ROLE_WORDS)
        if not name or len(password or "") < 8:
            raise AuthError("Enter a name and a password of at least 8 characters.")
        if self.store._one("SELECT 1 AS x FROM accounts WHERE name=?", (name,)):
            raise AuthError("An account named %s already exists." % name)
        try:
            self.store._run("INSERT INTO accounts (name, role, pw, created) VALUES (?,?,?,?)", (name, role, _hash_pw(password), time.time()))
        except sqlite3.IntegrityError:                 # the same name made at the same moment by someone else (the check above raced)
            raise AuthError("An account named %s already exists." % name)
        self.store.audit(by, "account added", "%s (%s)" % (name, role))

    def edit_account(self, account_id, by, role=None, password=None, disabled=None):
        acc = self.store._one("SELECT * FROM accounts WHERE id=?", (account_id,))
        if not acc:
            raise AuthError("Account not found.")
        if role is not None and (not isinstance(role, str) or role not in ALL_ROLES):
            raise AuthError("The role must be %s." % ROLE_WORDS)
        if password is not None and (not isinstance(password, str) or len(password) < 8):
            raise AuthError("A password must be at least 8 characters.")
        with self.store.tx() as db:      # leaving no administrator raises, which undoes the lot
            if role is not None:
                db.execute("UPDATE accounts SET role=? WHERE id=?", (role, account_id))
            if password is not None:
                db.execute("UPDATE accounts SET pw=? WHERE id=?", (_hash_pw(password), account_id))
            if disabled is not None:
                db.execute("UPDATE accounts SET disabled=? WHERE id=?", (1 if disabled else 0, account_id))
            if not db.execute("SELECT 1 FROM accounts WHERE role='admin' AND disabled=0").fetchone():
                raise AuthError("At least one administrator must remain.")
            db.execute("DELETE FROM sessions WHERE account_id=?", (account_id,))
        self.store.audit(by, "account changed", acc["name"])

    # ---- sessions
    def _session(self, account_id, role, kind, who, seconds):
        token = secrets.token_urlsafe(32)
        now = time.time()
        self.store._run("INSERT INTO sessions (token, account_id, role, kind, who, created, expires) VALUES (?,?,?,?,?,?,?)",
                        (_h(token), account_id, role, kind, who, now, now + seconds))
        return token

    FAILS, FAIL_WINDOW_S = 5, 600         # wrong passwords for one name from one address within the window: refused for the window
    ADDRESS_FAILS = 20                    # wrong passwords from one address, any names, within the window: that address blocked

    def _counted(self, key, now):
        """Count a try under key; True when key is already over its limit (then the try is not counted)."""
        limit = self.ADDRESS_FAILS if key[0] == "address" else self.FAILS
        recent = [t for t in self._fails.get(key, ()) if now - t < self.FAIL_WINDOW_S]
        over = len(recent) >= limit
        if not over:
            recent.append(now)
        self._fails[key] = recent
        return over, len(recent)

    def check(self, name, password, how="sign-in", exact=True, address=None):
        """The account for a name and password, or AuthError.

        Wrong passwords are counted by where they come from, so a stranger cannot lock someone else out:
          - FAILS wrong passwords for one name from one address within ten minutes: that name refused from that address
            for ten minutes, right password or not;
          - ADDRESS_FAILS wrong passwords from one address for any names: every sign-in from that address refused for ten
            minutes (a ban, as fail2ban would make; logged as "meshfu: sign-in blocked for <address>" for anyone who
            wants their own firewall to act on it).
        A check that knows no address (a plugin's sign-in, such as IRC) is limited by name for that kind of sign-in only."""
        if not isinstance(name, (str, type(None))) or not isinstance(password, (str, type(None))):
            raise AuthError("Incorrect name or password.")
        key = (name or "").strip().lower()
        where = str(address) if address else "-" + how
        now = time.time()
        with self._fails_mu:            # the try is counted before the slow password check, so parallel guesses are all counted
            # the address is judged by wrong passwords only (counted below), so many people signing in at once from
            # one address (an office behind one router) are never blocked for being many
            banned = bool(address) and len([t for t in self._fails.get(("address", where), ()) if now - t < self.FAIL_WINDOW_S]) >= self.ADDRESS_FAILS
            over = banned or self._counted(("name", where, key), now)[0]
            if len(self._fails) > 10000:      # forget only keys whose last try is old: clearing all would free a blocked one
                for k in [k for k, ts in self._fails.items() if not ts or now - ts[-1] >= self.FAIL_WINDOW_S]:
                    del self._fails[k]
        if over:
            self.store.audit(name or "?", "%s refused (too many tries from %s)" % (how, where if address else "this kind of sign-in"))
            raise AuthError("Too many wrong passwords from here. Try again in ten minutes.")
        sql = "SELECT * FROM accounts WHERE name=? AND disabled=0" if exact else "SELECT * FROM accounts WHERE lower(name)=lower(?) AND disabled=0"
        acc = self.store._one(sql, ((name or "").strip(),))
        if not acc or not _check_pw(password or "", acc["pw"]):
            self.store.audit(name or "?", how + " refused" + (" from %s" % where if address else ""))
            if address:
                with self._fails_mu:
                    n = self._counted(("address", where), time.time())[1]
                if n == self.ADDRESS_FAILS:
                    print("WARNING meshfu: sign-in blocked for %s for %d minutes (%d wrong passwords)" % (where, self.FAIL_WINDOW_S // 60, n),
                          file=sys.stderr, flush=True)
                    self.store.audit("?", "%s blocked for %s (too many wrong passwords)" % (how, where))
            raise AuthError("Incorrect name or password.")
        with self._fails_mu:            # the right password: this name's tries from here are forgotten (wrong ones from this address still count)
            self._fails.pop(("name", where, key), None)
        return acc

    def login(self, name, password, address=None):
        acc = self.check(name, password, address=address)
        return self._session(acc["id"], acc["role"], "password", acc["name"], SESSION_S)

    def logout(self, token):
        self.store._run("DELETE FROM sessions WHERE token=?", (_h(token or ""),))

    def who(self, token):
        """{name, role, kind, expires} for a session token or the program token; None when it is not valid."""
        if not token or not isinstance(token, str):
            return None
        if self.api_token and hmac.compare_digest(token.encode("utf-8", "surrogateescape"), self.api_token.encode("utf-8", "surrogateescape")):    # bytes: a non-ASCII str raises
            return {"name": "api", "role": "admin", "kind": "token", "expires": None}
        s = self.store._one("SELECT * FROM sessions WHERE token=?", (_h(token),))
        if not s or s["expires"] < time.time():
            return None
        return {"name": s["who"], "role": s["role"], "kind": s["kind"], "expires": s["expires"]}

    # ---- break glass
    def glass_issue(self, role="operator", minutes=30, by="console"):
        """Make a one-time code. Run from the machine itself (the command line needs the data folder)."""
        if role not in ("operator", "admin"):
            raise AuthError("A break-glass code must be for the operator or admin role.")
        if not 1 <= int(minutes) <= 240:
            raise AuthError("A break-glass session must last 1 to 240 minutes.")
        code = "-".join("".join(secrets.choice(GLASS_WORDS) for _ in range(4)) for _ in range(3))
        now = time.time()
        self.store._run("INSERT INTO glass (code, role, created, expires, minutes) VALUES (?,?,?,?,?)", (_h(code), role, now, now + GLASS_CODE_S, int(minutes)))
        self.store.audit(by, "break-glass code issued", "%s, %d minutes" % (role, int(minutes)))
        return code

    def glass_redeem(self, code, where="?"):
        code = (code or "").strip().upper()
        g = self.store._one("SELECT * FROM glass WHERE code=?", (_h(code),))
        if not g or g["used"] or g["expires"] < time.time():
            self.store.audit(where, "break-glass code refused")
            raise AuthError("That code is not valid. Each code works once, within 15 minutes of being issued.")
        # taken in one step: of two redeems at the same moment only one changes the row, the other is refused
        if self.store._run("UPDATE glass SET used=? WHERE code=? AND used IS NULL AND expires>=?", (time.time(), g["code"], time.time())).rowcount != 1:
            self.store.audit(where, "break-glass code refused")
            raise AuthError("That code is not valid. Each code works once, within 15 minutes of being issued.")
        self.store.audit(where, "BREAK GLASS used", "%s for %d minutes" % (g["role"], g["minutes"]))
        self.store.set_pref("glass_unreviewed", (self.store.pref("glass_unreviewed") or 0) + 1)
        return self._session(None, g["role"], "breakglass", "break-glass", g["minutes"] * 60)

    def glass_reviewed(self, by):
        self.store.set_pref("glass_unreviewed", 0)
        self.store.audit(by, "break-glass use reviewed")
