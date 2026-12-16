"""The plugin host for interface version 2 (docs/PLUGIN-HOST.md).

Finds plugins on disk, checks them, keeps what each was granted, issues app keys bound to each plugin's digest,
counts down superseded versions, and gives each plugin's server part its `ctx`: the only door into MeshFu.
"""
import hashlib, importlib.util, json, logging, os, secrets, sys, threading, time

from fastapi import APIRouter

from . import manifest as M, package as P, scopes as S

DAY = 86400
GRACE_DAYS = 30
# tables that features kept in MeshFu's own database before they became plugins; an official plugin that "adopts" one
# gets its schema and rows copied into its own database once (MeshFu's copy stays, untouched, until 1.0)
LEGACY_TABLES = {"games", "bulletins", "wardrive", "routes"}
# folders features kept in MeshFu's data folder before they became plugins ("dir:<name>" in adopts): moved once
LEGACY_PREFS = {"feed", "board", "irc", "weather", "automation", "public"}   # built-ins whose settings are a core preference
LEGACY_DIRS = {"translate", "elevation", "handhelds", "takserver", "planner", "tilecache"}
REMIND_DAYS = 182
TRUST_RANK = {"official": 2, "approved": 1, "unchecked": 0}
log = logging.getLogger("meshfu.plugins")


class Entry:
    """One plugin found on disk (the version that will run)."""

    def __init__(self, folder, info, reason=None, bundled=False):
        self.folder = folder
        self.manifest = info["manifest"]
        self.digest = info["digest"]
        self.trust = info["trust"]
        self.reason = reason                 # why it cannot run here, or None
        self.bundled = bundled
        self.id = self.manifest["id"]
        self.version = str(self.manifest["version"])

    def view(self):
        from ..services.plugins import BUNDLES
        m = self.manifest
        bundle = m.get("bundle") if self.trust == "official" and m.get("bundle") in BUNDLES else ""      # the project's label to give
        return {"id": self.id, "name": m["name"], "version": self.version, "about": m["about"], "icon": m["icon"],
                "bundle": bundle, "bundle_name": BUNDLES.get(bundle, {}).get("name", ""),
                "author": m["author"], "license": m["license"], "project": m["project"], "machine": m["machine"],
                "kind": m["kind"], "trust": self.trust, "bundled": self.bundled, "reason": self.reason,
                "requires": m["requires"], "optional": m["optional"], "lite": m["lite"], "protocols": m["protocols"]}


class Host:
    def __init__(self, store, meshfu_version, dirs, keys=None, approvals=None, clock=time.time, dev_trust=False):
        self.store = store
        self.version = meshfu_version
        self.dirs = dirs                     # [(path, bundled)]: images' plugins first, then the data folder's
        self.keys = keys
        self.approvals = approvals or set()
        self.clock = clock
        self.entries = {}
        self.problems = []                   # [(folder, reason)] for files that could not be read at all
        self.loaded = {}                     # pid -> the object setup() returned
        self.services = {}                   # (pid, name) -> fn: what a plugin offers others (ctx.offer)
        self.service_needs = {}              # (pid, name) -> [scope]: what a caller must hold itself to use it
        self.overlays = {}                   # (pid, id) -> {"meta", "tile", "shapes"}: map layers plugins offer (ctx.overlay)
        self.ctxs = {}                       # pid -> its Ctx (plugins inside MeshFu)
        self.started = set()
        self.routers = {}                    # pid -> APIRouter
        self.buckets = S.Buckets()
        self.providers = {}                  # what the app lends to ctx: store, hub, radios, location, ...
        self.dev_trust = dev_trust           # development only: unsigned plugins in the bundled folders count as official
        self._scans = 0                      # counts scans: what is worked out from the entries is kept until the next

    # ---- finding plugins
    def scan(self):
        found, self.problems = {}, []
        for base, bundled in self.dirs:
            if not os.path.isdir(base):
                continue
            for pid in sorted(os.listdir(base)):
                pdir = os.path.join(base, pid)
                if not os.path.isdir(pdir):
                    continue
                # installed: <base>/<id>/<version>/; a plugin repository's source: <base>/<id>/ itself
                versions = [pdir] if os.path.isfile(os.path.join(pdir, P.MANIFEST)) else [os.path.join(pdir, v) for v in os.listdir(pdir)]
                for folder in versions:
                    if folder.endswith(".new") or not os.path.isfile(os.path.join(folder, P.MANIFEST)):
                        continue
                    try:
                        info = P.verify_folder(folder, self.keys, self.approvals)
                    except P.PackageError as e:
                        self.problems.append((folder, str(e)))
                        continue
                    if self.dev_trust and bundled and info["trust"] == "unchecked":
                        info["trust"] = "official"
                    e = Entry(folder, info, M.runs_here(info["manifest"], self.version), bundled)
                    old = found.get(e.id)
                    # a version that can run beats one that cannot; then the higher version
                    if old is None or (old.reason and not e.reason) or (bool(old.reason) == bool(e.reason) and M.vtuple(e.version) > M.vtuple(old.version)):
                        found[e.id] = e
        for e in found.values():           # a plugin that needs another one that is missing cannot run
            missing = [d for d in e.manifest["depends"] if d not in found or found[d].reason]
            if missing and not e.reason:
                e.reason = "This plugin needs %s, which is not installed or cannot run here." % ", ".join(missing)
            # a radio driver runs in MeshFu's radio processes, with MeshFu's access: only plugins the project signed, or
            # an administrator approved, may provide one
            if "driver" in e.manifest["kind"] and e.trust not in ("official", "approved") and not e.reason:
                e.reason = "Radio drivers run with MeshFu's own access, so only a plugin signed or approved by the MeshFu project can provide one."
        self.entries = found
        self._scans += 1
        rows = {r["id"] for r in self.store.plugin_rows()}
        for e in found.values():
            self._note_version(e)
            # a plugin that was built in keeps the options set for it then
            if self.store.pref("plugin_options:" + e.id) is None and self.store.pref("plugopt:" + e.id) is not None:
                self.store.set_pref("plugin_options:" + e.id, self.store.pref("plugopt:" + e.id))
            # an official plugin taking over the built-in plugin of the same name that was on keeps what that one had:
            # built-in plugins were never asked for permissions, so its optional ones are allowed too
            legacy = next((r for r in self.store.plugin_rows() if r["id"] == e.id), None)
            if legacy and legacy["enabled"] and e.trust == "official" and not self.store.grants(e.id):
                self.store.set_grants(e.id, [(s, True, True) for s in e.manifest["requires"]] + [(o["scope"], False, True) for o in e.manifest["optional"]])
            # an official plugin that takes over built-in plugins starts on if any of them was on, told which ones
            was_on = [r["id"] for r in self.store.plugin_rows() if r["id"] in e.manifest.get("replaces", []) and r["enabled"]]
            if was_on and e.trust == "official" and e.id not in rows:
                self.store.plugin_set(e.id, True, "[]")
                self.store.set_grants(e.id, [(s, True, True) for s in e.manifest["requires"]] + [(o["scope"], False, False) for o in e.manifest["optional"]])
                self.store.set_pref("plugin_options:" + e.id, dict(self.store.pref("plugin_options:" + e.id) or {}, replaced=was_on))
                rows.add(e.id)
            # an official plugin that starts switched on gets what it needs to work, as if an administrator had switched it on
            if e.manifest.get("on") and e.trust == "official" and e.id not in rows and not self.store.grants(e.id):
                self.store.set_grants(e.id, [(s, True, True) for s in e.manifest["requires"]] +
                                      [(o["scope"], False, False) for o in e.manifest["optional"]])
        return found

    def options(self, pid):
        """The plugin's option values: its manifest's defaults, with what an administrator set."""
        e = self.entries.get(pid)
        if not e:
            return {}
        out = {o["key"]: o.get("default") for o in e.manifest["options"]}
        out.update(self.store.pref("plugin_options:" + pid) or {})
        return out

    def missing(self, pid):
        """Required permissions this copy asks for that were never granted (an update that asks for more)."""
        e = self.entries.get(pid)
        if not e:
            return []
        allowed = {r["scope"] for r in self.store.grants(pid) if r["allowed"]}
        return [s for s in e.manifest["requires"] if s not in allowed]

    def _note_version(self, e):
        row = self.store.plugin_version(e.id)
        if row is None or row.get("digest") != e.digest:
            newer = row.get("newer") if row else None
            if newer and M.vtuple(e.version) >= M.vtuple(newer):
                newer = None                 # the update arrived: no countdown any more
            self.store.set_plugin_version(e.id, version=e.version, digest=e.digest, trust=e.trust, newer=newer,
                                          learned=None if newer is None else (row or {}).get("learned"),
                                          grace_until=None if newer is None else (row or {}).get("grace_until"))
            if row and row.get("digest") != e.digest:
                self.store.revoke_app_keys(e.id, self.clock(), except_digest=e.digest)   # a new copy: old keys end
            # grants and the on state were given to a copy of this trust: a less trusted copy under the same id (an
            # unchecked file named like an official plugin) starts off with nothing granted, until an administrator agrees
            if row and TRUST_RANK.get(row.get("trust"), 0) > TRUST_RANK.get(e.trust, 0):
                self.store.set_grants(e.id, [])
                if any(r["id"] == e.id for r in self.store.plugin_rows()) or e.manifest.get("on"):
                    self.store.plugin_set(e.id, False, "[]")
                self.store.audit("meshfu", "plugin disabled", "%s %s is %s, the copy before was %s: its permissions were withdrawn" % (e.id, e.version, e.trust, row.get("trust")))

    # ---- companion containers (manifest kind companion): a program beside MeshFu that the plugin talks to over HTTP
    def companion_conf(self, pid):
        """{url, token} for a companion plugin: what an administrator set (the token sealed), else the manifest's url."""
        e = self.entries.get(pid)
        comp = (e.manifest.get("companion") if e else None) or {}
        saved = self.store.pref("companion:" + pid) or {}
        token = ""
        if saved.get("token"):
            opener = self.providers.get("unseal")
            try:
                token = json.loads(opener(saved["token"]) or "{}").get("v", "") if opener else ""
            except Exception:
                token = ""
        if not token and comp.get("token_env"):     # the same env file given to both containers in compose: nothing to type
            token = os.environ.get(comp["token_env"], "")
        return {"url": (saved.get("url") or comp.get("url") or "").rstrip("/"), "token": token}

    def companion_set(self, pid, url=None, token=None):
        e = self.entries.get(pid)
        if not e or not e.manifest.get("companion"):
            raise KeyError(pid)
        saved = dict(self.store.pref("companion:" + pid) or {})
        if url is not None:
            import re as _re
            url = str(url).strip().rstrip("/")
            if url and not _re.fullmatch(r"https?://[A-Za-z0-9.\-]+(:\d{1,5})?", url):
                raise ValueError("Write the address as http://name:port.")
            saved["url"] = url
        if token is not None:
            seal = self.providers.get("seal")
            saved["token"] = seal(json.dumps({"p": pid, "v": str(token)})) if token and seal else ""
        self.store.set_pref("companion:" + pid, saved)

    def companion_call(self, pid, method, path, body=None, timeout=15):
        """One HTTP call to a plugin's companion container (JSON in and out). Not refused while dark: going dark is
        itself one of the things a companion is told. Returns (status, answer)."""
        import urllib.error, urllib.request
        conf = self.companion_conf(pid)
        if not conf["url"]:
            raise RuntimeError("No address is set for this plugin's companion container.")
        if not str(path).startswith("/") or ".." in str(path):
            raise ValueError("A companion path starts with /.")
        data = None if body is None else json.dumps(body).encode()
        headers = {"Content-Type": "application/json", "User-Agent": "MeshFu plugin " + pid}
        if conf["token"]:
            headers["Authorization"] = "Bearer " + conf["token"]
        req = urllib.request.Request(conf["url"] + path, data=data, method=method.upper(), headers=headers)
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))      # straight to the container, never a proxy
        try:
            with opener.open(req, timeout=timeout) as r:
                raw = r.read(4 * 1024 * 1024 + 1)
                status = r.status
        except urllib.error.HTTPError as e:
            raw, status = e.read(65536), e.code
        except Exception as e:                       # no answer, too slow, cut off: one plain error for the plugin and its page
            raise S.CompanionError("The companion container at %s did not answer (%s)." % (conf["url"], str(e)[:120] or type(e).__name__))
        if len(raw) > 4 * 1024 * 1024:
            raise S.CompanionError("The companion container's answer is larger than 4 MB.")
        try:
            return status, json.loads(raw or b"null")
        except (ValueError, RecursionError):
            return status, {"detail": raw[:300].decode("utf-8", "replace")}

    def companions_dark(self, on):
        """Tell every enabled companion that offers it to go dark (stop every transmitter) or come back. Lines for the
        dark report."""
        out = []
        for pid, e in sorted(self.entries.items()):
            comp = e.manifest.get("companion") or {}
            if not comp.get("dark") or not self.enabled(pid):
                continue
            name = e.manifest.get("name", pid)
            try:
                status, ans = self.companion_call(pid, "POST", comp["dark"], {"on": bool(on)}, timeout=20)
                ok = status < 300
                out.append("%s (companion container): %s" % (name, ("transmitters stopped." if on else "transmitters allowed again.") if ok
                                                             else "answered %s; %s" % (status, (ans or {}).get("detail", "") if isinstance(ans, dict) else "")))
            except Exception as ex:
                out.append("%s (companion container): could not be told (%s). Stop it by hand if it transmits." % (name, str(ex)[:80] or "no answer"))
        return out

    # ---- switched on, and grants
    def enabled(self, pid):
        e = self.entries.get(pid)
        if not e or e.reason or self.status(pid)["state"] in ("expired", "withdrawn"):
            return False
        if self.missing(pid):
            return False                     # waits until an administrator agrees to what the new copy asks for
        for r in self.store.plugin_rows():
            if r["id"] == pid:
                return bool(r["enabled"])
        return bool(e.manifest.get("on"))

    def enable(self, pid, optional_allowed=(), who="admin"):
        """Switch a plugin on with its required scopes and the optional ones allowed. Returns the plugin's app key
        (shown to nothing but the plugin's own process)."""
        e = self.entries.get(pid)
        if e is None:
            raise KeyError(pid)
        if e.reason:
            raise ValueError(e.reason)
        opt = {o["scope"] for o in e.manifest["optional"]}
        allowed = set(optional_allowed) & opt
        rows = [(s, True, True) for s in e.manifest["requires"]] + [(s, False, s in allowed) for s in sorted(opt)]
        self.store.set_grants(pid, rows)
        self.store.plugin_set(pid, True, "[]")
        self.store.audit(who, "plugin enabled", "%s %s (%s; granted: %s)" % (pid, e.version, e.trust, ", ".join(e.manifest["requires"] + sorted(allowed)) or "nothing"))
        return self.new_key(pid)

    def set_optional(self, pid, optional_allowed=(), who="admin"):
        """Change which optional permissions a plugin that is switched on may use. Its required ones, its key and its
        on/off state stay as they are; the change is in force at once."""
        e = self.entries.get(pid)
        if e is None:
            raise KeyError(pid)
        if not self.enabled(pid):
            raise ValueError("Enable the plugin first.")
        opt = {o["scope"] for o in e.manifest["optional"]}
        allowed = set(optional_allowed) & opt
        before = {r["scope"] for r in self.store.grants(pid) if r["allowed"] and not r["required"]}
        rows = [(s, True, True) for s in e.manifest["requires"]] + [(s, False, s in allowed) for s in sorted(opt)]
        self.store.set_grants(pid, rows)
        added, removed = sorted(allowed - before), sorted((before & opt) - allowed)
        if added or removed:
            self.store.audit(who, "plugin permissions changed", "%s %s (allowed: %s; withdrawn: %s)" % (pid, e.version, ", ".join(added) or "nothing", ", ".join(removed) or "nothing"))
        return {"added": added, "removed": removed}

    def disable(self, pid, who="admin"):
        self.store.plugin_set(pid, False, "[]")
        self.store.revoke_app_keys(pid, self.clock())
        self.store.audit(who, "plugin disabled", pid)
        tak = self.providers.get("tak")              # what it showed to TAK devices is taken off their maps at once, not left to go stale
        if tak is not None:
            try:
                tak.plugin_gone(pid)
            except Exception:
                pass

    def granted(self, pid, account=None):
        """The scopes in force for this plugin, and for one account if given (its own choices narrow the optional
        ones, never widen them)."""
        if not self.enabled(pid):
            return []
        rows = self.store.grants(pid)
        mine = self.store.choices(pid, account) if account else {}
        out = []
        for r in rows:
            if not r["allowed"]:
                continue
            if not r["required"] and mine.get(r["scope"]) is False:
                continue
            out.append(S.Scope(r["scope"]))
        return out

    def choose(self, pid, account, scope, used):
        """An operator switching an allowed optional permission for themselves."""
        rows = {r["scope"]: r for r in self.store.grants(pid)}
        r = rows.get(scope)
        if not r or r["required"] or not r["allowed"]:
            raise ValueError("Only optional permissions an administrator allowed can be enabled or disabled.")
        self.store.set_choice(pid, account, scope, used)

    # ---- app keys: bound to the plugin's digest, so a new copy gets a new key
    def new_key(self, pid):
        e = self.entries[pid]
        key = "mfa_%s_%s" % (pid, secrets.token_urlsafe(24))
        self.store.revoke_app_keys(pid, self.clock())
        self.store.add_app_key(hashlib.sha256(key.encode()).hexdigest(), pid, e.digest, self.clock())
        return key

    def key_plugin(self, key):
        """The plugin an app key belongs to, or None if it is unknown, revoked or for an older copy."""
        if not key or not key.startswith("mfa_"):
            return None
        row = self.store.app_key(hashlib.sha256(key.encode()).hexdigest())
        if not row:
            return None
        e = self.entries.get(row["plugin"])
        if not e or e.digest != row["digest"] or not self.enabled(e.id):
            return None
        return e.id

    # ---- updates: superseded, countdown, withdrawn, break glass, reminders
    def learn_newer(self, pid, version, withdrawn=False):
        e = self.entries.get(pid)
        if not e or M.vtuple(version) <= M.vtuple(e.version):
            if withdrawn and e and version == e.version:
                self.store.set_plugin_version(pid, withdrawn=1)
            return
        row = self.store.plugin_version(pid) or {}
        now = self.clock()
        cols = {"newer": version}
        if not row.get("learned"):            # the countdown starts when this server first learns of an update
            cols.update(learned=now, grace_until=now + GRACE_DAYS * DAY)
        self.store.set_plugin_version(pid, **cols)

    def withdraw(self, pid, version):
        e = self.entries.get(pid)
        if e and e.version == version:
            self.store.set_plugin_version(pid, withdrawn=1)

    def extend(self, pid, days, reason, who):
        row = self.store.plugin_version(pid) or {}
        if not row.get("grace_until"):
            raise ValueError("This plugin has no countdown to extend.")
        if not reason:
            raise ValueError("Give a reason for extending the grace period.")
        days = max(1, min(int(days), GRACE_DAYS))
        self.store.set_plugin_version(pid, grace_until=max(row["grace_until"], self.clock()) + days * DAY, extended=reason[:300])
        self.store.audit(who, "plugin grace extended", "%s by %d days: %s" % (pid, days, reason[:300]))

    def break_glass(self):
        return self.store.pref("break_glass") is not None

    def set_break_glass(self, on, who, confirm="", reason="", include_withdrawn=()):
        if on:
            if confirm != "BREAK GLASS":
                raise ValueError('Type BREAK GLASS to confirm.')
            self.store.set_pref("break_glass", {"since": self.clock(), "who": who, "reason": reason[:300], "withdrawn": list(include_withdrawn)})
            self.store.audit(who, "break glass on", "%s; withdrawn versions kept: %s" % (reason[:300], ", ".join(include_withdrawn) or "none"))
        else:
            self.store.set_pref("break_glass", None)
            now = self.clock()
            for row in self.store.plugin_versions():
                if row.get("newer"):
                    self.store.set_plugin_version(row["plugin"], grace_until=now + GRACE_DAYS * DAY)
            self.store.audit(who, "break glass off", "superseded plugins get a fresh %d days" % GRACE_DAYS)

    def status(self, pid):
        """{"state": current|superseded|expired|withdrawn|unchecked-reminder, "days_left", "newer"}"""
        row = self.store.plugin_version(pid) or {}
        e = self.entries.get(pid)
        glass = self.store.pref("break_glass") or None
        if row.get("withdrawn"):
            if glass and pid in (glass.get("withdrawn") or []):
                return {"state": "withdrawn-kept", "newer": row.get("newer")}
            return {"state": "withdrawn", "newer": row.get("newer")}
        if row.get("newer"):
            if glass:
                return {"state": "superseded", "newer": row["newer"], "days_left": None, "break_glass": True}
            left = (row.get("grace_until") or 0) - self.clock()
            if left <= 0:
                return {"state": "expired", "newer": row["newer"], "days_left": 0}
            return {"state": "superseded", "newer": row["newer"], "days_left": int(left // DAY) + (1 if left % DAY else 0)}
        if e and e.trust == "unchecked":
            last = row.get("reminded")
            if last is None or self.clock() - last > REMIND_DAYS * DAY:
                return {"state": "remind-unchecked"}
        return {"state": "current"}

    def reminded(self, pid):
        self.store.set_plugin_version(pid, reminded=self.clock())

    # ---- the server parts
    def load_server(self, pid):
        """Import and set up a plugin's server part in this process (standard mode, official plugins)."""
        e = self.entries[pid]
        if "server" not in e.manifest["kind"]:
            return None
        site = os.path.join(e.folder, "site")
        if os.path.isdir(site) and site not in sys.path:
            sys.path.append(site)
        init = os.path.join(e.folder, "server", "__init__.py")
        name = "meshfu_plugin_%s" % pid.replace("-", "_")
        spec = importlib.util.spec_from_file_location(name, init, submodule_search_locations=[os.path.dirname(init)])
        mod = importlib.util.module_from_spec(spec)
        sys.modules[name] = mod
        spec.loader.exec_module(mod)
        ctx = Ctx(self, pid)
        self.adopt(pid, ctx)
        self.ctxs[pid] = ctx
        self.loaded[pid] = mod.setup(ctx)
        pending = os.path.join(ctx.data_dir, "import.json")
        if os.path.isfile(pending):                  # settings from an instance file, waiting for the plugin's tables
            try:
                from ..services.instance import write_rows
                with open(pending, encoding="utf-8") as fh:
                    waiting = json.load(fh)
                db = ctx.db()
                for t, rows in waiting.items():
                    if t in e.manifest.get("instance", []) and db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (t,)).fetchone():
                        write_rows(db, t, rows)
                os.remove(pending)
            except Exception:
                log.exception("plugin %s: settings from an instance file could not be applied", pid)
        self.check_routes(pid, ctx.router)
        self.routers[pid] = ctx.router
        return ctx

    def adopt(self, pid, ctx):
        e = self.entries[pid]
        if e.trust != "official":
            return
        db = None
        for t in e.manifest.get("adopts", []):
            if t.startswith("pref:") and t[5:] in LEGACY_PREFS:
                # a built-in's settings kept as a core preference: copied once into the plugin's own database (table
                # adopted, name -> JSON); values the core had sealed are sealed again for this plugin alone
                db = db or ctx.db()
                db.execute("CREATE TABLE IF NOT EXISTS adopted (name TEXT PRIMARY KEY, value TEXT)")
                if db.execute("SELECT 1 FROM adopted WHERE name=?", (t[5:],)).fetchone():
                    continue
                val = self.store.pref(t[5:])
                if val is None:
                    continue
                opener = self.providers.get("unseal")

                def reseal(v):
                    if isinstance(v, dict):
                        return {k: reseal(x) for k, x in v.items()}
                    if isinstance(v, list):
                        return [reseal(x) for x in v]
                    if isinstance(v, str) and v and opener:
                        try:
                            plain = opener(v)
                        except Exception:
                            return ""                          # a secret that no longer opens is dropped, never passed on sealed
                        if plain != v:
                            return ctx.seal(plain)
                    return v
                db.execute("INSERT INTO adopted (name, value) VALUES (?, ?)", (t[5:], json.dumps(reseal(val))))
                log.info("plugin %s adopted the settings %s", pid, t[5:])
                continue
            if t.startswith("dir:") and t[4:] in LEGACY_DIRS:
                src = os.path.join(self.providers.get("data_dir", "."), t[4:])
                if os.path.isdir(src) and not os.listdir(ctx.data_dir):
                    import shutil
                    for name in os.listdir(src):
                        shutil.move(os.path.join(src, name), os.path.join(ctx.data_dir, name))
                    os.rmdir(src)
                    log.info("plugin %s took over the folder %s", pid, t[4:])
                continue
            if t not in LEGACY_TABLES:
                continue
            db = db or ctx.db()
            if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (t,)).fetchone():
                continue
            ddl = self.store._all("SELECT sql FROM sqlite_master WHERE tbl_name=? AND sql IS NOT NULL ORDER BY type='index'", (t,))
            if not ddl:
                continue
            for d in ddl:
                db.execute(d["sql"])
            rows = self.store._all("SELECT * FROM %s" % t)
            if rows:
                cols = list(rows[0].keys())
                db.executemany("INSERT INTO %s (%s) VALUES (%s)" % (t, ",".join(cols), ",".join("?" * len(cols))), [tuple(r[c] for c in cols) for r in rows])
            log.info("plugin %s adopted %d rows of %s", pid, len(rows), t)

    async def run_starts(self):
        """Start hooks of plugins inside MeshFu: at start (unless dark) and again when MeshFu goes light."""
        dark = self.providers.get("dark", lambda: False)()
        for pid, ctx in list(self.ctxs.items()):
            if pid in self.started or dark or not self.enabled(pid):
                continue
            self.started.add(pid)
            for fn in ctx._starts:
                try:
                    r = fn()
                    if hasattr(r, "__await__"):
                        await r
                except Exception:
                    log.exception("plugin %s: start failed", pid)

    async def run_stops(self):
        for pid in list(self.started):
            for fn in self.ctxs[pid]._stops if pid in self.ctxs else []:
                try:
                    r = fn()
                    if hasattr(r, "__await__"):
                        await r
                except Exception:
                    log.exception("plugin %s: stop failed", pid)
        self.started.clear()

    def check_routes(self, pid, router):
        e = self.entries[pid]
        allowed = list(e.manifest["routes"]) + ["/api/p/%s" % pid]
        for r in router.routes:
            path = getattr(r, "path", "")
            if not any(path == a or path.startswith(a.rstrip("/") + "/") or path.startswith(a + "?") for a in allowed):
                raise ValueError("Plugin %s adds route %s outside its declared routes." % (pid, path))
            if not _checks_who(getattr(r, "dependant", None)) and not S.find(self.granted(pid), "web:public"):
                raise ValueError("Plugin %s: route %s answers people who are not signed in, which needs web:public." % (pid, path))

    # ---- map layers plugins offer: listed with MeshFu's own layers, drawn through its layer routes
    def overlay_rows(self):
        out = []
        for (pid, oid), o in sorted(self.overlays.items()):
            if not self.enabled(pid) or pid not in self.entries:
                continue
            m = o["meta"]
            out.append({"id": "%s.%s" % (pid, oid), "name": m["name"], "type": {"tiles": "xyz", "shapes": "geojson", "live": "live"}[m["kind"]], "role": "overlay",
                        "attribution": m.get("attribution", ""), "minzoom": m.get("minzoom", 0), "maxzoom": m.get("maxzoom", 19), "opacity": m.get("opacity", 1),
                        "refresh_s": m.get("refresh_s", 0), "color": m.get("color"), "enabled": True, "fixed": True, "online": True, "ahead": False,
                        "group": self.entries[pid].manifest["name"], "plugin": pid,
                        **({"vector_layers": m["vector_layers"], "format": "pbf"} if m.get("vector_layers") else {}),
                        **({"contour_step": m["contour_step"]} if m.get("contour_step") else {})})
        return out

    def overlay(self, lid):
        pid, _, oid = str(lid).partition(".")
        o = self.overlays.get((pid, oid))
        if not o or not self.enabled(pid):
            raise KeyError(lid)
        return o

    core_paths = ()                                  # MeshFu's own routes, noted when plugins are first loaded (web.load_enabled)

    @staticmethod
    def _covers(prefix, path):
        prefix = prefix.rstrip("/")
        return path == prefix or path.startswith(prefix + "/")

    @staticmethod
    def _shadows(route, core):
        """Whether a plugin route (a plain path: it takes the path and everything below it) would catch a request meant
        for a route of MeshFu's own, written with {parameters}: /api/radios/mt1 catches /api/radios/{radio_id}/messages."""
        rs, cs = route.rstrip("/").split("/"), core.rstrip("/").split("/")
        for i, r in enumerate(rs):
            if i >= len(cs):
                return False                         # deeper than MeshFu's route: below it, never over it
            c = cs[i]
            if c.startswith("{") and c.endswith(":path}"):
                return True                          # MeshFu's route takes everything below here too
            if not (c.startswith("{") and c.endswith("}")) and c != r:
                return False
        return True

    def _route_clashes(self):
        """{pid: [declared routes that would catch MeshFu's routes or another plugin's]}, worked out once per scan."""
        key = (self._scans, self.core_paths)
        if getattr(self, "_clash_key", None) == key:
            return self._clash_cache
        rank = {"official": 0, "approved": 1}
        out = {}
        for pid, e in self.entries.items():
            bad = []
            for r in e.manifest["routes"]:
                if any(self._covers(r, c) or self._shadows(r, c) for c in self.core_paths):
                    bad.append(r)
                elif r.rstrip("/") == "/api/p" or (r.startswith("/api/p/") and not self._covers("/api/p/" + pid, r)):
                    bad.append(r)                    # /api/p/<id> belongs to that plugin alone
                else:
                    # overlapping another plugin's routes: the more trusted one keeps them (then the first id)
                    for o in self.entries.values():
                        if o.id != pid and any(self._covers(r, x) or self._covers(x, r) for x in o.manifest["routes"]) \
                                and (rank.get(o.trust, 2), o.id) < (rank.get(e.trust, 2), pid):
                            bad.append(r)
                            break
            if bad:
                out[pid] = bad
        self._clash_key, self._clash_cache = key, out
        return out

    def clashes(self, pid):
        """The routes a plugin declares that would catch MeshFu's own, templated ones included, or another plugin's (it
        is then held back, and those routes are never gated)."""
        return list(self._route_clashes().get(pid, []))

    def gates(self):
        """(prefix, plugin) pairs: these routes answer 404 while their plugin is off. Never a route of MeshFu's own."""
        key = (self._scans, self.core_paths)
        if getattr(self, "_gate_key", None) == key:
            return self._gate_cache
        clash = self._route_clashes()
        out = []
        for e in self.entries.values():
            for r in e.manifest["routes"] + ["/api/p/%s" % e.id]:
                if r not in clash.get(e.id, ()) and not any(self._covers(r, c) or self._shadows(r, c) for c in self.core_paths):
                    out.append((r.rstrip("/"), e.id))
        self._gate_key, self._gate_cache = key, sorted(out, key=lambda x: -len(x[0]))
        return self._gate_cache

    def paths(self, pid, seen=None):
        """Where a plugin's Python code and dependencies are, its dependencies' first."""
        seen = set() if seen is None else seen
        if pid in seen or pid not in self.entries:
            return []
        seen.add(pid)
        e = self.entries[pid]
        out = []
        for d in e.manifest["depends"]:
            out += self.paths(d, seen)
        for sub in ("site", "driver"):
            p = os.path.join(e.folder, sub)
            if os.path.isdir(p):
                out.append(p)
        comp = os.path.join(self.providers.get("data_dir", "."), "plugin-data", pid, "components")   # parts fetched with Get it
        if os.path.isdir(comp):
            out.append(comp)
        return out

    def driver_spec(self, protocol):
        """{"module", "class", "paths"} for a radio kind an enabled plugin provides, or None."""
        for e in self.entries.values():
            d = e.manifest["protocols"].get(protocol)
            if d and not e.reason and self.enabled(e.id):
                return {"module": d["module"], "class": d["class"], "paths": self.paths(e.id), "plugin": e.id}
        return None

    def activate_paths(self):
        """Put the code of enabled official plugins where MeshFu itself can import it (standard mode), so that core
        parts using a radio library (the channel library's QR codes, for example) find it."""
        for pid, e in self.entries.items():
            if e.trust == "official" and not e.reason and self.enabled(pid):
                for p in self.paths(pid):
                    if p not in sys.path:
                        sys.path.append(p)

    def protocols(self):
        """Radio kinds the installed radio plugins provide: {kind: (plugin id, name)}"""
        out = {}
        for e in self.entries.values():
            if e.reason or "driver" not in e.manifest["kind"]:
                continue
            for kind, d in e.manifest["protocols"].items():
                out[kind] = (e.id, d["name"], d["prefix"])
        return out


def _inside(addr):
    """An address on this machine or a private, link-local, shared (CGNAT) or otherwise not public network."""
    import ipaddress
    ip = ipaddress.ip_address(addr.split("%")[0])
    if ip.version == 6 and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return (ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_unspecified or ip.is_reserved or ip.is_multicast
            or (ip.version == 4 and ip in ipaddress.ip_network("100.64.0.0/10")))


def _checks_who(dependant):
    """Whether a route (or one of the dependencies it uses) checks who is asking with ctx.need()."""
    if dependant is None:
        return False
    return any(getattr(d.call, "_meshfu_need", False) or _checks_who(d) for d in dependant.dependencies)


# ---- routed connections: inside `with ctx.routed():` the TCP connections a thread's libraries open (HTTP clients,
# smtplib, Apprise) are opened by MeshFu through ctx.connect, checked against network:connect. Only that thread, only
# inside the block: MeshFu's own connections, and every other thread's, go their usual way.
_ROUTE = threading.local()
_ORIGINAL = {}


def _route_create(original):
    def create_connection(address, timeout=None, source_address=None, *args, **kw):
        ctx = getattr(_ROUTE, "ctx", None)
        if ctx is None:
            return original(address, timeout, source_address, *args, **kw) if timeout is not None else original(address, source_address=source_address, *args, **kw)
        t = timeout if isinstance(timeout, (int, float)) else 20
        sock = ctx.connect(address[0], address[1], timeout=t)
        if isinstance(timeout, (int, float)):
            sock.settimeout(timeout)
        return sock
    return create_connection


def install_routing():
    """Patch the places libraries open TCP connections from (once per process)."""
    import socket as _socket
    if "socket" not in _ORIGINAL:
        _ORIGINAL["socket"] = _socket.create_connection
        _socket.create_connection = _route_create(_ORIGINAL["socket"])
    try:
        from urllib3.util import connection as _u3
        if "urllib3" not in _ORIGINAL:
            _ORIGINAL["urllib3"] = _u3.create_connection
            _u3.create_connection = _route_create(_ORIGINAL["urllib3"])
    except ImportError:
        pass


class _Routed:
    def __init__(self, ctx):
        self.ctx = ctx

    def __enter__(self):
        install_routing()
        self.before = getattr(_ROUTE, "ctx", None)
        _ROUTE.ctx = self.ctx
        return self.ctx

    def __exit__(self, *exc):
        _ROUTE.ctx = self.before
        return False


class Ctx:
    """What a plugin's server part may use: everything goes through here and is checked against its grants."""

    def __init__(self, host, pid, account=None):
        self._host, self.id, self._account = host, pid, account
        self.router = APIRouter()
        self.log = logging.getLogger("meshfu.plugin." + pid)
        self._starts, self._stops, self._db = [], [], None
        self.data_dir = os.path.join(host.providers.get("data_dir", "."), "plugin-data", pid)
        os.makedirs(self.data_dir, exist_ok=True)

    # ---- lifecycle and plumbing
    def on_start(self, fn):
        """Run fn when the plugin starts: at MeshFu's start unless dark, and when MeshFu goes light again."""
        self._starts.append(fn)

    def on_stop(self, fn):
        self._stops.append(fn)

    def dark(self):
        """True while MeshFu is dark: nothing is sent and nothing is fetched."""
        return bool(self._host.providers.get("dark", lambda: False)())

    def emit(self, kind, data=None):
        """An event of the plugin's own, to its page part (as "<plugin id>.<kind>")."""
        pub = self._host.providers.get("publish")
        if pub:
            pub(None, "%s.%s" % (self.id, kind), data)

    def companion(self, method, path, body=None, timeout=15):
        """Call this plugin's companion container (manifest kind companion): (status, answer). Its address and token
        are set by an administrator in the Plugin manager; works while dark."""
        e = self._host.entries.get(self.id)
        if not e or not e.manifest.get("companion"):
            raise S.PermissionDenied("companion", "%s has no companion container." % self.id)
        return self._host.companion_call(self.id, method, path, body, timeout)

    def companion_host(self):
        """The host name of this plugin's companion container, as MeshFu reaches it (for the radios it offers)."""
        import urllib.parse
        e = self._host.entries.get(self.id)
        if not e or not e.manifest.get("companion"):
            raise S.PermissionDenied("companion", "%s has no companion container." % self.id)
        return urllib.parse.urlsplit(self._host.companion_conf(self.id)["url"]).hostname or ""

    def seal(self, text):
        """Encrypt a secret (a password, a key) with MeshFu's own key, to keep in the plugin's storage. Only this plugin
        can open it again."""
        seal = self._host.providers.get("seal")
        if not seal:
            raise RuntimeError("Secrets cannot be stored here.")
        return seal(json.dumps({"p": self.id, "v": str(text)}))

    def unseal(self, token):
        opener = self._host.providers.get("unseal")
        if not opener or not token:
            return ""
        try:
            d = json.loads(opener(token) or "{}")
        except Exception:
            return ""
        return d.get("v", "") if d.get("p") == self.id else ""

    def db(self):
        """The plugin's own SQLite database, in its own folder."""
        if self._db is None:
            import sqlite3
            self._db = sqlite3.connect(os.path.join(self.data_dir, "plugin.db"), check_same_thread=False, isolation_level=None)
            self._db.row_factory = sqlite3.Row
            self._db.execute("PRAGMA journal_mode=WAL")
        return self._db

    def _opener(self, https_only=False):
        """The urllib opener ctx.fetch and ctx.download use. Every hop (the first request and each redirect) must be
        http(s) (https alone when the plugin asks for that) and a granted host. Under a grant that does not name the host (bare internet:fetch or @all) the name is
        resolved once, refused if any address is on this machine or a private, link-local or shared (CGNAT) network,
        and the connection goes to the address checked, the Host header and TLS name kept, so a name cannot answer
        differently between the check and the connection. A grant that names a host reaches it wherever it is (that is
        how a plugin reaches a service on the local network on purpose). Where this machine reaches the internet
        through a proxy named in the environment (HTTPS_PROXY and the like), requests go through it as every other
        fetch of MeshFu does: the connection is then the proxy's, so the address cannot be pinned, and the name is
        checked the same way before each hop instead."""
        import http.client, socket, urllib.parse, urllib.request
        ctx, broad = self, {}
        proxied = bool(urllib.request.getproxies())

        def hop(url):
            u = urllib.parse.urlsplit(str(url))
            if u.scheme.lower() not in ("http", "https"):          # never file:, ftp: or the like
                raise S.PermissionDenied("internet:fetch", "Only http and https addresses are fetched.")
            if https_only and u.scheme.lower() != "https":         # the plugin asked for this: a redirect to http is refused too
                raise S.PermissionDenied("internet:fetch", "Only https addresses are fetched here.")
            name = (u.hostname or "").lower()
            broad[name] = ctx._check("internet:fetch@" + name).target in (None, "all")
            if proxied and broad[name]:                            # through a proxy the address is not ours to pin: checked here
                try:
                    infos = socket.getaddrinfo(name, u.port or (443 if u.scheme.lower() == "https" else 80), type=socket.SOCK_STREAM)
                except OSError:
                    infos = []                                     # a name only the proxy can resolve: the proxy decides
                if any(_inside(i[4][0]) for i in infos):
                    raise S.PermissionDenied("internet:fetch@" + name, "%s is on this machine or a private network: only a grant that names it reaches it." % name)

        def opener_for(name):
            def create(address, timeout=socket._GLOBAL_DEFAULT_TIMEOUT, source_address=None):
                infos = socket.getaddrinfo(address[0], address[1], type=socket.SOCK_STREAM)
                if broad.get(name, True) and (not infos or any(_inside(i[4][0]) for i in infos)):
                    raise S.PermissionDenied("internet:fetch@" + name, "%s is on this machine or a private network: only a grant that names it reaches it." % name)
                err = None
                for fam, typ, proto, _, sa in infos:               # the addresses checked, never a second lookup
                    sock = socket.socket(fam, typ, proto)
                    try:
                        if timeout is not socket._GLOBAL_DEFAULT_TIMEOUT:
                            sock.settimeout(timeout)
                        if source_address:
                            sock.bind(source_address)
                        sock.connect(sa)
                        return sock
                    except OSError as e:
                        err = e
                        sock.close()
                raise err or OSError("%s could not be reached." % name)
            return create

        class Conn(http.client.HTTPConnection):
            def __init__(self, *a, **kw):
                super().__init__(*a, **kw)
                self._create_connection = opener_for(self.host.lower())

        class SConn(http.client.HTTPSConnection):          # connect() wraps with server_hostname=self.host: TLS name kept
            def __init__(self, *a, **kw):
                super().__init__(*a, **kw)
                self._create_connection = opener_for(self.host.lower())

        class Plain(urllib.request.HTTPHandler):
            def http_open(self, req):
                return self.do_open(Conn, req)

        class Secure(urllib.request.HTTPSHandler):
            def https_open(self, req):
                return self.do_open(SConn, req, context=self._context)

        class Checked(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, req, fp, code, msg, hdrs, newurl):
                hop(newurl)                                        # every hop: a granted host (a release download hops to another host)
                return super().redirect_request(req, fp, code, msg, hdrs, newurl)
        if proxied:
            return hop, urllib.request.build_opener(Checked)       # the environment's proxy, with every hop checked above
        return hop, urllib.request.build_opener(urllib.request.ProxyHandler({}), Plain, Secure, Checked)

    def fetch(self, url, method="GET", data=None, headers=None, timeout=20, max_bytes=10 * 1024 * 1024, https_only=False):
        """An HTTP request to a granted host (internet:fetch@host), refused while dark. Returns (status, headers, bytes).
        Reads at most max_bytes (up to 64 MB); a longer answer is an error, never quietly cut short. Under a grant that
        does not name the host, addresses on this machine and private networks are refused (see _opener). With
        https_only, an address that is not https is refused at every hop (an address a person typed, say)."""
        import urllib.parse, urllib.request
        hop, opener = self._opener(https_only)
        hop(url)
        host = (urllib.parse.urlsplit(url).hostname or "").lower()
        if self.dark():
            raise RuntimeError("MeshFu is dark: nothing is fetched from the internet.")
        req = urllib.request.Request(url, data=data, method=method, headers=dict(headers or {}, **{"User-Agent": "MeshFu plugin " + self.id}))
        limit = max(1, min(int(max_bytes), 64 * 1024 * 1024))
        with opener.open(req, timeout=timeout) as r:
            body = r.read(limit + 1)
            if len(body) > limit:
                raise RuntimeError("The answer from %s is larger than %d bytes." % (host, limit))
            return r.status, dict(r.headers), body

    def download(self, url, name, max_bytes=4 * 1024 ** 3, progress=None, timeout=60):
        """A large file from a granted host (internet:fetch@host), streamed into this plugin's own folder as `name` (a
        plain file name). Refused while dark; every redirect hop must be a granted host too, and the same address rule
        as ctx.fetch applies. progress(done, total) is called as it comes. Returns the number of bytes. A partial file
        is removed when anything goes wrong."""
        import re as _re, urllib.request
        if not _re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,120}", str(name)):
            raise ValueError("A download is saved under a plain file name.")
        hop, opener = self._opener()
        hop(url)
        if self.dark():
            raise RuntimeError("MeshFu is dark: nothing is fetched from the internet.")
        path = os.path.join(self.data_dir, name)
        part = path + ".part"
        done = 0
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "MeshFu plugin " + self.id})
            with opener.open(req, timeout=timeout) as r, open(part, "wb") as fh:
                total = int(r.headers.get("Content-Length") or 0)
                if total > max_bytes:
                    raise RuntimeError("The file is larger than %d bytes." % max_bytes)
                while True:
                    block = r.read(1 << 20)
                    if not block:
                        break
                    done += len(block)
                    if done > max_bytes:
                        raise RuntimeError("The file is larger than %d bytes." % max_bytes)
                    fh.write(block)
                    if progress:
                        progress(done, total)
                if total and done != total:
                    raise RuntimeError("The download stopped early (%d of %d bytes)." % (done, total))
            os.replace(part, path)
            return done
        finally:
            if os.path.exists(part):
                os.remove(part)

    def connect(self, host, port, timeout=10):
        """A TCP connection opened by MeshFu for the plugin: network:connect@local covers this machine and private
        networks (every address the name resolves to must be one), network:connect@any covers the rest. Refused while
        dark. MeshFu connects to the address it checked (a name cannot resolve differently between check and connect).
        Returns a connected socket; a plugin in its own process receives the same socket handed over."""
        import ipaddress, socket
        try:
            port = int(port)
        except (TypeError, ValueError):
            raise RuntimeError("The port must be a number.")
        if not 0 < port < 65536 or not str(host or "").strip():
            raise RuntimeError("Give a host and a port from 1 to 65535.")
        try:
            infos = socket.getaddrinfo(str(host).strip(), port, type=socket.SOCK_STREAM)
        except OSError as e:
            raise RuntimeError("%s could not be found: %s" % (host, e))
        addrs = [i[4][0] for i in infos]
        cgnat = ipaddress.ip_network("100.64.0.0/10")
        def private(a):
            ip = ipaddress.ip_address(a.split("%")[0])
            return ip.is_private or ip.is_loopback or ip.is_link_local or (ip.version == 4 and ip in cgnat)
        if addrs and all(private(a) for a in addrs):
            try:
                self._check("network:connect@local")
            except S.PermissionDenied:
                self._check("network:connect@any")
        else:
            self._check("network:connect@any")
        if self.dark():
            raise RuntimeError("MeshFu is dark: no connections are made.")
        err = None
        for fam, typ, proto, _, addr in infos:
            sock = socket.socket(fam, typ, proto)
            sock.settimeout(min(60, float(timeout or 10)))
            try:
                sock.connect(addr)
                sock.settimeout(None)
                return sock
            except OSError as e:
                err = e
                sock.close()
        raise RuntimeError("Could not connect to %s port %d: %s" % (host, port, err))

    def overlay(self, id, name, kind, tile=None, shapes=None, **meta):
        """A map layer listed with MeshFu's own, under this plugin's name (map:draw). kind "tiles": tile(z, x, y) gives
        (bytes, media type); "shapes": shapes(None) gives GeoJSON; "live": shapes((west, south, east, north)) gives the
        GeoJSON for the view shown, asked again as it moves. meta: attribution, minzoom, maxzoom, opacity, refresh_s,
        color; for vector tiles (Mapbox Vector Tiles, unpacked), vector_layers: the names of the layers in them; for
        contour lines (a layer "contours" with ele in feet, ele_m and idx), contour_step: {"ft", "m"}, the height
        between two numbers written on them. Offering a layer again replaces it, and pages list it again at once.
        The functions run on a worker thread; what they fetch goes through ctx.fetch."""
        import re as _re
        self._check("map:draw")
        if not _re.fullmatch(r"[a-z][a-z0-9_]{0,23}", str(id)) or kind not in ("tiles", "shapes", "live"):
            raise ValueError("An overlay has an id of lower-case letters, digits and underscores, and a kind: tiles, shapes or live.")
        if (kind == "tiles") != (tile is not None) or (kind != "tiles" and shapes is None):
            raise ValueError("A tiles overlay gives tile(); a shapes or live overlay gives shapes().")
        keep = {k: meta[k] for k in ("attribution", "minzoom", "maxzoom", "opacity", "refresh_s", "color") if k in meta}
        if kind == "tiles" and meta.get("vector_layers"):     # vector tiles (Mapbox Vector Tiles): the layers in them, by name
            keep["vector_layers"] = [str(v)[:40] for v in list(meta["vector_layers"])[:20]]
        step = meta.get("contour_step")                      # contour lines: the height between two numbers on them
        if isinstance(step, dict):
            keep["contour_step"] = {u: max(1, int(step[u])) for u in ("ft", "m") if isinstance(step.get(u), (int, float))}
        self._host.overlays[(self.id, id)] = {"meta": dict(keep, name=str(name)[:80], kind=kind), "tile": tile, "shapes": shapes}
        self._layers_changed()

    def overlay_remove(self, id):
        """Take one of this plugin's map layers out of Layers at once (a map an administrator removed). True if it was
        there. Pages drop it from their list and from the map."""
        self._check("map:draw")
        gone = self._host.overlays.pop((self.id, str(id)), None) is not None
        if gone:
            self._layers_changed()
        return gone

    def _layers_changed(self):
        pub = self._host.providers.get("publish")            # pages list the layers again at once
        if pub:
            try:
                pub(None, "layers", None)
            except Exception:
                pass

    # ---- places, maps, printers
    def places(self, q="", limit=8):
        """Place names matching words (this server's own gazetteer): [{name, lat, lon, ...}] (places:read)."""
        self._check("places:read")
        return self._host.providers["places"](str(q or ""), max(1, min(int(limit), 50)))

    def fill(self, text, radio=None, node=None, message=None, given=None, units="metric", blank="?"):
        """Fill the variables in a text, from the one list every message uses (services/variables.py; Help,
        Variables in messages): {"text", "missing"}. radio: the radio the message goes out on; node, message: the
        node or the stored message it is about. given: values the plugin knows itself (a rule's area, a reading); they
        go first. A plugin gets the variables its grants cover: a node's with nodes:read, where a node is with exact
        positions:read, where this server is with location:read, a message's with messages:read. The others count as
        having no value: they become `blank` and are named in missing."""
        from ..services import variables as V
        grants = self._host.granted(self.id, self._account)
        readable = False
        if message is not None:
            # only a message ctx.messages would give it: one of the radio named, on a channel or with a peer it was
            # granted, and not while the lock keeps the history closed; any other counts as no message
            m = self._host.store.message(message) or {}
            target = "%s%s" % (m.get("radio_id") or "", "/direct/%s" % m["peer"] if m.get("peer") else "/channel/%s" % m.get("channel") if m.get("channel") is not None else "")
            readable = bool(m) and (not radio or m.get("radio_id") == radio) and bool(S.find(grants, "messages:read@" + target))
            if readable and getattr(self._host.store, "lock", None) is not None:
                try:
                    self._host.store.lock.need("messages")
                except Exception:
                    readable = False
            if readable:
                radio = radio or m.get("radio_id")
            else:
                message = None
        at = ("@" + radio) if radio else ""
        only = {n for n in V.NAMES if V.GROUP[n] in ("now", "event")} | {"me", "me_short", "me_id", "radio"}
        if S.find(grants, "nodes:read" + at):
            only |= {"node", "short", "id", "hops", "snr", "rssi", "battery", "last_heard"}
        if readable:
            only |= {"text", "channel", "node", "id", "hops", "snr", "rssi"}
        pos = S.find(grants, "positions:read" + at)
        exact = bool(pos) and S.precision_bits(pos.params.get("precision", "exact")) >= 32
        here = bool(S.find(grants, "location:read"))
        if exact:
            only |= {"node_coords", "node_municipality"}
        if here:
            only |= {"municipality", "admin", "country", "coords", "grid", "altitude"}
        if exact and here:
            only |= {"distance", "bearing"}
        got = self._host.providers["fill"](str(text or "")[:2000], radio_id=radio, node_id=node, message_id=message, given=dict(given or {}), units=units, blank=str(blank), only=only)
        return {"text": got["text"], "missing": list(got["missing"])}

    def place_near(self, lat, lon):
        """The place a point is named for, or None (places:read): the municipality it is inside where this server
        keeps boundaries ("by": "boundary", km 0), else the nearest named place ("by": "nearest")."""
        self._check("places:read")
        return self._host.providers["place_near"](float(lat), float(lon))

    def layers(self):
        """The map layers this server has, as its own map lists them (maps:use). Tiles: /api/layers/<id>/{z}/{x}/{y}."""
        self._check("maps:use")
        return self._host.providers["layers"]()

    def deployment(self):
        """How this server was set up for maps (maps:use): {router, printer, tiles, tiles_attribution, planner_site,
        planner_profiles}: a route engine (BRouter) and a map print worker on the network, if any."""
        self._check("maps:use")
        return self._host.providers["deployment"]()

    def printers(self):
        """The printers this machine can print to (devices:print): [name, ...]."""
        self._check("devices:print")
        return self._host.providers["printers"]()

    def print_file(self, path, printer, copies=1):
        """Print a PDF from the plugin's own folder on one of this machine's printers (devices:print)."""
        self._check("devices:print")
        real = os.path.realpath(path)
        if not real.startswith(os.path.realpath(self.data_dir) + os.sep) or not os.path.isfile(real):
            raise RuntimeError("Only a file in the plugin's own folder can be printed.")
        out = self._host.providers["print_file"](real, str(printer), max(1, min(int(copies), 20)))
        self.audit("printed %s on %s" % (os.path.basename(real), printer))
        return out

    def containers(self, args, tool="docker", timeout=60, feed=None, check=True):
        """Run the container tool with these arguments (containers:manage; official plugins only, since the container
        tool can do anything on this machine). tool: docker, sudo docker or podman. Returns (exit code, stdout bytes,
        stderr bytes); with check, a failure raises with the tool's last line of complaint."""
        e = self._host.entries.get(self.id)
        if not e or e.trust != "official":
            raise S.PermissionDenied("containers:manage", "Only official plugins may run the container tool.")
        self._check("containers:manage")
        return self._host.providers["containers"]([str(a) for a in args], tool, timeout, feed, check)

    NEVER_FOLDERS = ("plugin-data", "plugins", "backups", "instance-backups", "web-tls", "reticulum", "run", "bugs", "lang")

    def folder(self, name, write=False):
        """One of MeshFu's own data folders, by name (files:read@<name>, or files:write@<name> to change it): the map
        layers folder for the Map files plugin, for example. Folders with keys, backups or other plugins' data are never
        handed out."""
        import re as _re
        if not _re.fullmatch(r"[a-z][a-z0-9_-]{0,31}", str(name)) or name in self.NEVER_FOLDERS:
            raise S.PermissionDenied("files@" + str(name), "That folder is not handed to plugins.")
        try:
            self._check("files:%s@%s" % ("write" if write else "read", name))
        except S.PermissionDenied:
            if write:
                raise
            self._check("files:write@" + name)
        return os.path.join(self._host.providers.get("data_dir", "."), name)

    def routed(self):
        """`with ctx.routed():` the connections this thread's libraries open go through ctx.connect (and its grants)."""
        return _Routed(self)

    def listen(self, port):
        """A listening TCP socket on the address MeshFu itself listens on, port 1024 or above (network:listen), opened
        by MeshFu and handed over (a plugin in its own process has no network of its own)."""
        import socket
        try:
            port = int(port)
        except (TypeError, ValueError):
            raise RuntimeError("The port must be a number.")
        if not 1024 <= port <= 65535:
            raise RuntimeError("The port must be from 1024 to 65535.")
        self._check("network:listen")
        host = self._host.providers.get("listen_host", lambda: "127.0.0.1")()
        fam = socket.AF_INET6 if ":" in host else socket.AF_INET
        sock = socket.socket(fam, socket.SOCK_STREAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind((host, port))
            sock.listen(64)
        except OSError as e:
            sock.close()
            raise RuntimeError("Could not listen on port %d: %s" % (port, e))
        self.audit("listening on port %d" % port)
        return sock

    def sign_in(self, name, password, how="sign-in"):
        """Check a MeshFu name and password (signin:check): {"name", "role"} or None. Wrong passwords count towards
        the same limit as on the page; every try is in the audit log. Adult and kid accounts (the simplified levels) are
        refused here: they sign in only on MeshFu's own page."""
        self._check("signin:check")
        check = self._host.providers.get("check_password")
        if not check:
            return None
        try:
            acc = check(str(name or ""), str(password or ""), "%s through %s" % (how, self.id))
        except Exception:
            return None
        if acc["role"] in ("adult", "kid"):         # the simplified levels sign in only on MeshFu's own page (api/simple_access.py)
            audit = getattr(self._host.store, "audit", None)
            if audit:
                audit(acc["name"], "%s through %s refused (%s account)" % (how, self.id, acc["role"]))
            return None
        return {"name": acc["name"], "role": acc["role"]}

    async def call(self, radio, method, **args):
        """Call one of a radio driver's own methods (node tools, waypoints, settings): radios:control@<radio>."""
        self._check("radios:control@" + radio)
        return await self._host.providers["call"](radio, method, args)

    # ---- grants
    def granted(self, account=None):
        return [str(s) for s in self._host.granted(self.id, account or self._account)]

    def _check(self, want, account=None):
        try:
            try:
                return S.check(self._host.granted(self.id, account or self._account), want)
            except S.ScopeError:                     # a radio or node id from a request that cannot be one: not granted
                raise S.PermissionDenied(str(want)[:120], "Not something this plugin can be granted: %s" % str(want)[:120])
        except S.PermissionDenied:
            self._host.store.audit(self.id, "permission denied", want)
            pub = self._host.providers.get("publish")
            if pub:
                pub(None, "permission.denied", {"plugin": self.id, "scope": want})
            raise

    # ---- services between plugins
    def offer(self, name, fn, needs=None):
        """Offer a service to other plugins as "<this plugin>.<name>". A plugin may use it only if it lists this plugin
        in its manifest's depends, and only while this plugin is on. fn takes and returns what JSON can carry.
        needs: permissions (a scope, or a list of them) the CALLING plugin must hold itself, checked by MeshFu at every
        call: a service that gives out what a permission guards (node positions, messages) names it here, so that no
        plugin gets through another what it was not granted. The offering plugin cannot see who calls."""
        import re as _re
        if not _re.fullmatch(r"[a-z][a-z0-9_]{0,31}", str(name)):
            raise ValueError("A service name is lower-case letters, digits and underscores.")
        needs = [needs] if isinstance(needs, str) else list(needs or [])
        for n in needs:
            S.Scope(n)                               # a scope MeshFu knows, or an error at once
        self._host.services[(self.id, name)] = fn
        self._host.service_needs[(self.id, name)] = needs

    def has(self, plugin):
        """Whether a plugin this one depends on or uses is installed and switched on."""
        e = self._host.entries.get(self.id)
        return bool(e) and plugin in e.manifest["depends"] + e.manifest.get("uses", []) and plugin in self._host.entries and self._host.enabled(plugin)

    def use(self, service, **args):
        """Call another plugin's service, "<plugin>.<name>" (that plugin must be in this one's depends, and on)."""
        pid, _, name = str(service).partition(".")
        e = self._host.entries.get(self.id)
        if not e or (pid not in e.manifest["depends"] and pid not in e.manifest.get("uses", [])):
            raise S.PermissionDenied("service " + service, "%s does not list %s among the plugins it depends on or uses." % (self.id, pid))
        if not self._host.enabled(pid):
            raise RuntimeError("%s is disabled." % pid)
        fn = self._host.services.get((pid, name))
        if fn is None:
            raise RuntimeError("%s offers no service %s." % (pid, name))
        mine = self._host.granted(self.id)
        for n in self._host.service_needs.get((pid, name), []):
            g, want = S.find(mine, n), S.Scope(n)
            fine = g is not None
            if fine and "precision" in want.params:  # as exact as the service gives out, on every radio: a narrower grant
                least = S.precision_bits(want.params["precision"])      # that blurs one radio more counts against it too
                fine = all(S.precision_bits(h.params.get("precision", "exact")) >= least for h in mine if h.key == want.key)
            if not fine:                             # not held, or held less exactly than the service gives out
                raise S.PermissionDenied(n, "%s needs %s itself to use %s." % (self.id, n, service))
        return fn(**args)

    def need(self, role):
        """A route dependency for the role the caller must have (as MeshFu's own routes)."""
        from fastapi import Depends
        fn = self._host.providers["need"](role)
        try:
            fn._meshfu_need = True               # how MeshFu tells routes that check who is asking from those that do not
        except AttributeError:
            pass
        return Depends(fn)

    async def tile(self, z, x, y):
        """A map tile from the tile server MeshFu is set up with (maps:use): (bytes, media type)."""
        self._check("maps:use")
        return await self._host.providers["tile"](int(z), int(x), int(y))

    async def layer_tile(self, layer_id, z, x, y):
        """A tile of one of MeshFu's map layers, as ctx.layers() lists them (maps:use): (bytes, media type). It comes
        through MeshFu's store of tiles, so a tile viewed or downloaded before works offline."""
        self._check("maps:use")
        return await self._host.providers["layer_tile"](str(layer_id), int(z), int(x), int(y))

    # ---- reading
    def radio_add(self, protocol, conn, label=None, options=None):
        """Add a radio to MeshFu (radios:configure): {protocol, conn, label, options} as an administrator would. One with
        the same kind and connection is not added again: its row is returned. Returns the radio's row."""
        self._check("radios:configure")
        fn, loop = self._host.providers.get("radio_add"), self._host.providers.get("loop")
        if not fn or not loop:
            raise RuntimeError("Radios cannot be added from here.")
        import asyncio as _a
        body = {"protocol": str(protocol), "conn": str(conn), "label": (str(label)[:60] if label else None),
                "options": options if isinstance(options, dict) else None}
        r = _a.run_coroutine_threadsafe(fn(body, "plugin " + self.id), loop).result(60)
        self._host.store.audit(self.id, "radio added by plugin", "%s %s" % (r.get("id"), conn))
        return r

    def radios(self):
        self._check("radios:read")
        live = self._host.providers.get("radio_state", lambda rid: {})
        return [dict({k: r.get(k) for k in ("id", "protocol", "label", "color", "enabled")}, **live(r["id"])) for r in self._host.store.radios()]

    def nodes(self, radio=None, heard_since=None):
        """The nodes (of one radio, or all granted). heard_since: only those heard at or after that time (seconds), for a
        plugin that reads a busy radio often."""
        g = self._check("nodes:read" + ("@" + radio if radio else ""))
        pg = S.find(self._host.granted(self.id, self._account), "positions:read" + ("@" + radio if radio else ""))
        bits = S.precision_bits(pg.params.get("precision", "exact")) if pg else 0
        out = []
        for n in self._host.store.nodes(radio, since=heard_since):
            n = dict(n)
            n["lat"], n["lon"] = S.blur(n.get("lat"), n.get("lon"), bits)
            if bits == 0:
                n.pop("alt", None)
            for k in ("public_key", "pin_lat", "pin_lon", "notes"):
                n.pop(k, None)
            out.append(n)
        return out

    def incidents(self, state=None):
        """The incident list (incidents:read): every emergency report heard or sent, newest first; state "open" for the
        open ones only."""
        self._check("incidents:read")
        fn = self._host.providers.get("incidents")
        return [dict(r) for r in fn(state if state in ("open", "resolved") else None)] if fn else []

    # ---- the TAK devices connected to this server (SifuTAK; services/tak.py and tak_things.py)
    def tak_devices(self):
        """The TAK devices connected now: uid, callsign, team, role, app, battery, lat, lon, alt, course, speed, since, last."""
        self._check("tak:read")
        return self._host.providers["tak"].devices()

    def tak_put(self, id, **spec):
        """Show a thing on every TAK device's map, or show it anew: name, lat, lon and optionally alt, type (a CoT type),
        how, course, speed, battery, team, role, remarks, color, icon, stale (seconds), contact (devices may write to it),
        geometry (a GeoJSON line or area), detail (extra XML). It lasts until its stale time: put it again to keep it."""
        self._check("tak:write")
        return self._host.providers["tak"].thing_put(self.id, id, spec)

    def tak_drop(self, id):
        """Take a thing this plugin showed off the devices' maps."""
        self._check("tak:write")
        return self._host.providers["tak"].thing_drop(self.id, id)

    def tak_say(self, text, sender=None, to=None):
        """A chat line to the TAK devices: from a contact this plugin made (sender: its id) or from this server; for
        everyone, or for one device (to: its uid or name). Returns the number of devices it went to."""
        self._check("tak:write")
        return self._host.providers["tak"].plugin_say(self.id, str(text or ""), sender, to)

    def tak_file(self, path, name=None, public=True):
        """Keep a file from this plugin's own folder for the TAK devices (they find it in their app's list of the server's
        data packages when public). Returns {hash, name, size}. The file is copied: the plugin's own stays."""
        self._check("tak:write")
        import shutil as _sh, tempfile as _tf
        root = os.path.realpath(self.data_dir)
        real = os.path.realpath(str(path))
        if not (real == root or real.startswith(root + os.sep)) or not os.path.isfile(real):
            raise ValueError("A plugin hands over files from its own folder.")
        files = self._host.providers["tak"].files
        os.makedirs(os.path.join(files.dir, ".incoming"), mode=0o700, exist_ok=True)
        fd, tmp = _tf.mkstemp(prefix="up-plugin-", dir=os.path.join(files.dir, ".incoming"))
        os.close(fd)
        try:
            _sh.copyfile(real, tmp)
            row = files.take(tmp, name or os.path.basename(real), creator=self.id, keywords=["missionpackage"])
            files.set_tool(row["hash"], "public" if public else "private")
        finally:
            if os.path.exists(tmp):
                os.remove(tmp)
        self._host.providers["publish"](None, "tak", {"files": True})
        return {"hash": row["hash"], "name": row["name"], "size": row["size"]}

    def tak_file_drop(self, hash):
        """Remove a file this plugin kept for the TAK devices."""
        self._check("tak:write")
        files = self._host.providers["tak"].files
        got = files.get(hash)
        if not got or got[1].get("creator") != self.id:
            return False
        files.remove(hash)
        self._host.providers["publish"](None, "tak", {"files": True})
        return True

    def channels(self, radio):
        """A radio's channels as last read, without their keys: [{index, name, private, ...}]."""
        self._check("radios:read@" + radio)
        return self._host.providers.get("channels", lambda r: [])(radio)

    def channel_members(self, radio, slot):
        """The nodes heard on one of a radio's channels."""
        self._check("nodes:read@" + radio)
        return self._host.store.channel_members(radio, int(slot))

    def serial_ports(self):
        """Serial devices on the server (programming cables and the like): devices:serial."""
        self._check("devices:serial")
        return self._host.providers.get("ports", lambda: [])()

    def tracks(self, radio, node_id=None, hours=24):
        g = self._check("tracks:read@" + radio)
        if "since" in g.params:
            hours = min(hours, S.seconds(g.params["since"]) / 3600)
        bits = S.precision_bits(g.params.get("precision", "exact"))
        out = []
        for p in self._host.store.tracks(radio, hours=hours, node_id=node_id):
            p = dict(p)
            p["lat"], p["lon"] = S.blur(p.get("lat"), p.get("lon"), bits)
            out.append(p)
        return out

    def location(self):
        g = self._check("location:read")
        loc = self._host.providers.get("location")
        fix = loc() if loc else None
        if not fix:
            return None
        fix = dict(fix)
        fix["lat"], fix["lon"] = S.blur(fix.get("lat"), fix.get("lon"), S.precision_bits(g.params.get("precision", "exact")))
        return fix

    def messages(self, radio, channel=None, peer=None, limit=100):
        target = radio + ("/channel/%s" % channel if channel is not None else "/direct/%s" % peer if peer else "")
        self._check("messages:read@" + target)
        if getattr(self._host.store, "lock", None) is not None:      # kept history while locked: refused, with the reason
            self._host.store.lock.need("messages")
        return self._host.store.messages(radio, channel=channel, peer=peer, limit=min(int(limit), 500))

    def contacts(self):
        """The contacts (people, not radios): [{id, name, calls, nodes: [{radio, node_id, protocol}], phones: [{number,
        label}], locked}] (contacts:read). Phone numbers are there for an SMS radio to reach them; e-mail addresses and
        notes are not passed on. While the lock on contacts is closed (docs/LOCK.md) a contact comes with locked: true,
        its name, call signs and phones empty and its nodes kept, so alerts over the mesh still reach its radios."""
        self._check("contacts:read")
        return [{"id": p["id"], "name": p["name"], "calls": list(p.get("calls") or []), "nodes": list(p.get("nodes") or []),
                 "phones": list(p.get("phones") or []), "locked": bool(p.get("locked"))} for p in self._host.store.people()]

    def metrics_latest(self, radio=None, since=0.0):
        """The newest reading of each kind from each node since a time: [{radio_id, node_id, key, value, t}]."""
        self._check("metrics:read" + ("@" + radio if radio else ""))
        sql, args = "SELECT radio_id, node_id, key, value, MAX(t) AS t FROM metrics WHERE t>=?", [float(since)]
        if radio:
            sql, args = sql + " AND radio_id=?", args + [radio]
        return self._host.store._all(sql + " GROUP BY radio_id, node_id, key", tuple(args))

    def stats(self):
        """This machine and the processes MeshFu runs (the server, each radio's driver), as raw figures:
        {"tick_hz", "machine": {cores, ticks, idle_ticks, load, memory_total_mb, memory_used_mb, disk_free_gb,
        disk_total_gb}, "processes": [{id, name, kind, running, memory_mb, ticks, pid_key}]}."""
        self._check("stats:read")
        return self._host.providers["stats"]()

    def server_stats(self):
        """The servers MeshFu manages (TAK, voice, video) and their containers' processor and memory use:
        {"servers": [...], "note": ""}. Takes a second or two: ask only while someone is looking."""
        self._check("stats:read")
        servers, note = self._host.providers["server_stats"]()
        return {"servers": servers, "note": note}

    def metrics_since(self, since, radio=None, limit=2000):
        """Every reading after a time, oldest first, at most `limit`: [{radio_id, node_id, key, value, t}] (to pass on)."""
        self._check("metrics:read" + ("@" + radio if radio else ""))
        sql, args = "SELECT radio_id, node_id, key, value, t FROM metrics WHERE t>?", [float(since)]
        if radio:
            sql, args = sql + " AND radio_id=?", args + [radio]
        return self._host.store._all(sql + " ORDER BY t LIMIT ?", tuple(args + [max(1, min(int(limit), 10000))]))

    def metrics_series(self, key, since, step, radio=None, nodes=()):
        """One kind of reading averaged into steps: [{radio_id, node_id, b, v}] (b = start of the step)."""
        self._check("metrics:read" + ("@" + radio if radio else ""))
        step = max(1, int(step))
        sql, args = "SELECT radio_id, node_id, CAST(t / ? AS INTEGER) * ? AS b, AVG(value) AS v FROM metrics WHERE key=? AND t>=?", [step, step, str(key), float(since)]
        if radio:
            sql, args = sql + " AND radio_id=?", args + [radio]
        nodes = [str(n) for n in (nodes or [])][:40]
        if nodes:
            sql, args = sql + " AND node_id IN (%s)" % ",".join("?" * len(nodes)), args + nodes
        return self._host.store._all(sql + " GROUP BY radio_id, node_id, b ORDER BY b", tuple(args))

    # ---- acting
    async def send(self, radio, text, channel=0, peer=None, account=None):
        target = radio + ("/direct/%s" % peer if peer else "/channel/%s" % channel)
        g = self._check("messages:send@" + target, account)
        kind = self._host.providers.get("link_kind", lambda r: "other")(radio)
        per = (g.params.get("per") or "app")
        key = (self.id, g.key, g.target, kind, account if per == "account" else None)
        self._host.buckets.take(key, S.limits_for(g, kind))
        return await self._host.providers["send"](radio, text, channel=channel, peer=peer, automatic=True)

    def alert(self, kind, text, title=None, level="attention", radio=None, node=None, **data):
        """An alert on the page, in MeshFu's list of alerts (alerts:raise@<kind>)."""
        self._check("alerts:raise@" + kind)
        raise_alert = self._host.providers.get("raise_alert")
        if raise_alert:
            e = self._host.entries.get(self.id)
            raise_alert("plugin|%s|%s|%f" % (self.id, kind, time.time()), kind, level if level in ("info", "attention", "urgent") else "attention",
                        str(title or (e.manifest["name"] if e else self.id))[:80], str(text)[:300], radio, node, False)
            return
        pub = self._host.providers.get("publish")
        if pub:
            pub(None, "alert", dict(data, kind=kind, text=text, plugin=self.id))

    # live events a plugin may listen to, each with the scope that the matching ctx call checks
    EVENTS = {"node": "nodes:read", "message": "messages:read", "packet": "packets:read", "position": "positions:read", "tool": "radios:control",
              "alert": "alerts:raise", "incident": "incidents:read", "incidents": "incidents:read", "location": "location:read"}

    def on(self, event, fn):
        """Live events, delivered only where the grants allow, as the matching ctx call would give them: node events
        without private notes, pins or keys, positions blurred to positions:read, this server's location to
        location:read, messages only of the channels and peers granted."""
        if event == "tak":                           # what the TAK devices report, say to everyone and put on the map; and what
            self._check("tak:read")                  # is addressed to a contact this plugin made (to this plugin alone)
            def told(data, fn=fn):
                if not S.find(self._host.granted(self.id), "tak:read"):
                    return
                loop = self._host.providers.get("loop")
                if loop is not None and loop.is_running():
                    loop.call_soon_threadsafe(fn, None, data)
                else:
                    fn(None, data)
            self._host.providers["tak"].tap(self.id, told)
            return
        scope = self.EVENTS.get(event)
        if scope is None:
            raise ValueError("Unknown event %r: a plugin listens to %s." % (event, ", ".join(sorted(list(self.EVENTS) + ["tak"]))))

        def listener(radio_id, kind, data):
            if kind != event:
                return
            target = radio_id or ""
            if event == "message" and radio_id and isinstance(data, dict):     # the channel or peer, as ctx.messages checks
                target = radio_id + ("/direct/%s" % data["peer"] if data.get("peer") else "/channel/%s" % data.get("channel") if data.get("channel") is not None else "")
            if event == "location":
                g = S.find(self._host.granted(self.id), scope)
                if not g:
                    return
                fix = data.get("fix") if isinstance(data, dict) else None
                if isinstance(fix, dict):            # only the fix, blurred as ctx.location() gives it: no sources, addresses or settings
                    fix = dict(fix)
                    fix["lat"], fix["lon"] = S.blur(fix.get("lat"), fix.get("lon"), S.precision_bits(g.params.get("precision", "exact")))
                data = {"fix": fix or None}
            else:
                mine = self._host.granted(self.id)
                if not S.find(mine, scope + ("@" + target if target else "")) and not (event == "alert" and S.find(mine, "alerts:read")):
                    return                           # alerts: heard with the permission to read them, or (as before) to raise them
                if event != "position":
                    data = self._blur_event(radio_id, data)            # positions inside node and packet events follow positions:read
            loop = self._host.providers.get("loop")
            if loop is not None and loop.is_running():
                loop.call_soon_threadsafe(fn, radio_id, data)     # listeners run on MeshFu's own loop, never a driver's thread
            else:
                fn(radio_id, data)

        self._host.providers["listen"](listener)

    def _blur_event(self, radio_id, data):
        """A copy of an event with every position in it blurred to the plugin's positions:read grant, or taken out; a
        node's private notes, pin and key never go along (as ctx.nodes())."""
        if not isinstance(data, dict):
            return data
        pg = S.find(self._host.granted(self.id), "positions:read" + ("@" + radio_id if radio_id else ""))
        bits = S.precision_bits(pg.params.get("precision", "exact")) if pg else None

        def fix(d):
            d = dict(d)
            for k in ("public_key", "pin_lat", "pin_lon", "notes"):
                d.pop(k, None)
            if "lat" in d or "lon" in d:
                if bits is None:
                    for k in ("lat", "lon", "alt"):
                        d.pop(k, None)
                else:
                    d["lat"], d["lon"] = S.blur(d.get("lat"), d.get("lon"), bits)
                    if bits == 0:
                        d.pop("alt", None)
            return d
        def deep(v, depth=0):                        # what a driver read from a packet (its info): any place in it, at any depth
            if depth > 6:
                return None
            if isinstance(v, dict):
                v = fix(v)
                return {k: deep(x, depth + 1) for k, x in v.items()}
            if isinstance(v, list):
                return [deep(x, depth + 1) for x in v[:500]]
            return v
        out = fix(data)
        if isinstance(out.get("facts"), list):
            out["facts"] = [fix(f) for f in out["facts"] if isinstance(f, dict) and not (f.get("fact") == "position" and bits is None)]
        if isinstance(out.get("info"), dict):        # a packet's own reading, such as the place in a TAK packet (info.tak.position)
            out["info"] = deep(out["info"])
        return out

    def audit(self, text, who=None):
        """A line in MeshFu's audit log: by the person acting (who), through this plugin."""
        self._host.store.audit("%s (%s)" % (who, self.id) if who else self.id, "plugin", str(text)[:500])

    def options(self):
        get = self._host.providers.get("options")
        return get(self.id) if get else {}
