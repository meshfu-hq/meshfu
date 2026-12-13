"""Export an instance's settings to one YAML file, and import them into another MeshFu so it continues as it was.

In the file: everything that is configured, not what was heard. Radios (with their options), the radio kinds that
are on, accounts and roles, plugins (on or off, options, granted permissions, what each
account keeps in them), web hooks, bridges, scheduled messages, people, the channel library, drawings, saved routes,
the notes kept about nodes (nickname, color, team, tags and the like), the Handheld radios lists and library blocks,
the transceiver settings file, and every setting under Settings (server, map layers, TAK, weather, automation,
public page, feeds and the rest).

Not in it: messages, packets, positions, telemetry, incidents, games, bulletin posts, the audit log, sessions, map
files, pictures, certificates, backups and other binary files.

Secrets (account passwords, channel keys, hook secrets, broker and service passwords: everything this server keeps
sealed) are never written in the clear. With a passphrase they go into the file's `secrets` section, encrypted with
a key made from the passphrase (scrypt, then Fernet); in the rest of the file each one is a placeholder
`{$secret: N}`. Without a passphrase the file has no secrets: an import then keeps the passwords of accounts that
exist on the new server under the same name, and leaves other secrets empty, to be entered again.

Import replaces the settings of this server with those in the file. Before it writes anything it takes a full
backup of this install (core/backup.py) into data/instance-backups/; MeshFu then restarts so that every part starts
from the imported settings.
"""
import base64, json, os, re, secrets as rnd, time

import yaml

FORMAT, VERSION = "meshfu-instance", 1
VOLATILE_PREFS = {"advert_last", "glass_unreviewed", "home_picture", "dark"}   # moments, pictures and states, not settings
# plugin_grants and plugin_choices: what each plugin was granted and each operator's own choices travel with the
# plugins' on/off state, so an import neither withdraws permissions nor allows optional ones that were withheld
TABLES = ("radios", "accounts", "plugins", "plugin_grants", "plugin_choices", "plugin_store", "hooks", "bridges", "scheduled", "people", "channel_lib", "drawings")
# the only files an import writes (relative to the data folder): the ones export writes, nothing else
FILES = (re.compile(r"plugin-data/handhelds/lists/[^/\\.][^/\\]*\.csv"), re.compile(r"plugin-data/handhelds/lists/index\.json"),
         re.compile(r"plugin-data/handhelds/library\.json"), re.compile(r"sticks\.json"))
# tables that moved into a plugin's own database: a file from before keeps them under "tables", they go to the plugin
MOVED = {"routes": "plan"}
JSON_COLUMNS = {("radios", "options"), ("hooks", "kinds"), ("drawings", "geometry"), ("plugins", "granted")}
NODE_NOTES = ("nickname", "color", "owned", "notes", "pin_lat", "pin_lon", "person_id", "icon", "team", "tags")
SKIP_COLUMNS = {("hooks", "last_t"), ("hooks", "last_result"), ("scheduled", "last_t"), ("scheduled", "last_result")}


class InstanceError(Exception):
    pass


def _key(passphrase, salt, n=2 ** 15, r=8, p=1):
    from cryptography.hazmat.primitives.kdf.scrypt import Scrypt
    return base64.urlsafe_b64encode(Scrypt(salt=salt, length=32, n=n, r=r, p=p).derive(passphrase.encode("utf-8")))


def _rows(store, table):
    cols = [c["name"] for c in store._all("PRAGMA table_info(%s)" % table)]
    out = []
    for r in store._all("SELECT * FROM %s" % table):
        row = {}
        for c in cols:
            if (table, c) in SKIP_COLUMNS:
                continue
            v = r[c]
            if (table, c) in JSON_COLUMNS and isinstance(v, str):
                try:
                    v = json.loads(v)
                except ValueError:
                    pass
            row[c] = v
        out.append(row)
    return out


class Instance:
    def __init__(self, store, vault, data_dir, version, plugin_tables=lambda: []):
        # plugin_tables(): [(plugin id, its database file, [tables that are settings])] (manifest "instance")
        self.store, self.vault, self.dir, self.version, self.plugin_tables = store, vault, data_dir, version, plugin_tables

    def _plugin_rows(self, path, table):
        import sqlite3
        if not os.path.isfile(path):
            return None
        db = sqlite3.connect(path)
        db.row_factory = sqlite3.Row
        try:
            if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone():
                return None
            out = []
            for r in db.execute("SELECT * FROM %s" % table).fetchall():
                row = dict(r)
                for k, v in row.items():               # JSON kept as text (a plugin's settings) travels as JSON, so its secrets are found
                    if isinstance(v, str) and v[:1] in "{[":
                        try:
                            row[k] = {"$json": json.loads(v)}
                        except ValueError:
                            pass
                out.append(row)
            return out
        finally:
            db.close()

    # ---- export ---------------------------------------------------------------------------------
    def export(self, passphrase=None):
        found = []                                       # the secrets, in the order their placeholders number them

        def hide(v):
            if isinstance(v, str) and v.startswith(self.vault.MARK):
                found.append(self.vault.open(v))
                return {"$secret": len(found) - 1}
            if isinstance(v, dict):
                return {k: hide(x) for k, x in v.items()}
            if isinstance(v, list):
                return [hide(x) for x in v]
            return v

        doc = {"format": FORMAT, "version": VERSION, "meshfu": self.version, "exported": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
        prefs = {}
        for r in self.store._all("SELECT key, value FROM prefs"):
            if r["key"] in VOLATILE_PREFS:
                continue
            try:
                prefs[r["key"]] = json.loads(r["value"])
            except (TypeError, ValueError):
                prefs[r["key"]] = r["value"]
        doc["settings"] = hide(prefs)
        tables = {}
        for t in TABLES:
            rows = _rows(self.store, t)
            if t == "accounts":
                for row in rows:
                    found.append(row.pop("pw") or "")
                    row["pw"] = {"$secret": len(found) - 1}
            tables[t] = hide(rows)
        doc["tables"] = tables
        cols = ", ".join(("radio_id", "node_id", "long_name", "short_name") + NODE_NOTES)
        notes = [dict(r) for r in self.store._all("SELECT %s FROM nodes" % cols)]
        doc["node_notes"] = [n for n in notes if any(n.get(k) not in (None, "", 0) for k in NODE_NOTES)]
        doc["files"] = self._files()
        plug = {}
        for pid, path, tables in self.plugin_tables():
            for t in tables:
                rows = self._plugin_rows(path, t)
                if rows is not None:
                    plug.setdefault(pid, {})[t] = hide(rows)
        doc["plugin_settings"] = plug
        if passphrase:
            salt = rnd.token_bytes(16)
            from cryptography.fernet import Fernet
            doc["secrets"] = {"kdf": "scrypt", "n": 2 ** 15, "r": 8, "p": 1, "salt": base64.b64encode(salt).decode(),
                              "data": Fernet(_key(passphrase, salt)).encrypt(json.dumps(found).encode()).decode()}
        else:
            doc["secrets"] = None
        head = ("# MeshFu instance settings. Import it under Settings \u203a Server \u203a Import instance settings.\n"
                "# Secrets are %s.\n" % ("encrypted with the passphrase chosen at export" if passphrase else "NOT included (no passphrase entered)"))
        return head + yaml.safe_dump(doc, sort_keys=False, allow_unicode=True, width=120)

    def _files(self):
        """Text files that are settings: the transceiver file, the Handheld radios lists and library."""
        out = {}
        wanted = [("plugin-data/handhelds/lists", lambda n: n.endswith(".csv") or n == "index.json"),
                  ("plugin-data/handhelds", lambda n: n == "library.json"), ("", lambda n: n == "sticks.json")]
        for folder, ok in wanted:
            base = os.path.join(self.dir, folder) if folder else self.dir
            if not os.path.isdir(base):
                continue
            for n in sorted(os.listdir(base)):
                p = os.path.join(base, n)
                if os.path.isfile(p) and ok(n) and os.path.getsize(p) < 2_000_000:
                    try:
                        out[(folder + "/" if folder else "") + n] = open(p, encoding="utf-8").read()
                    except UnicodeDecodeError:
                        pass
        return out

    def _plugins_back(self, plug):
        """Plugins' settings from the file: into the plugin's own database where its tables exist, otherwise kept in
        plugin-data/<id>/import.json until the plugin first starts (the host applies it then)."""
        import sqlite3
        known = {pid: (path, tables) for pid, path, tables in self.plugin_tables()}
        for pid, tables in plug.items():
            if not isinstance(tables, dict):
                continue
            if pid not in known:                         # not installed here: kept until it is (its first start applies them)
                if re.fullmatch(r"[a-z][a-z0-9-]{0,40}", str(pid)):
                    keep = {t: rows for t, rows in tables.items() if isinstance(t, str) and isinstance(rows, list)}
                    if keep:
                        folder = os.path.join(self.dir, "plugin-data", pid)
                        os.makedirs(folder, exist_ok=True)
                        with open(os.path.join(folder, "import.json"), "w", encoding="utf-8") as fh:
                            json.dump(keep, fh)
                continue
            path, allowed = known[pid]
            tables = {t: rows for t, rows in tables.items() if t in allowed and isinstance(rows, list)}
            waiting = {}
            os.makedirs(os.path.dirname(path), exist_ok=True)
            db = sqlite3.connect(path)
            try:
                for t, rows in tables.items():
                    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (t,)).fetchone():
                        waiting[t] = rows
                        continue
                    write_rows(db, t, rows)
                db.commit()
            finally:
                db.close()
            if waiting:
                with open(os.path.join(os.path.dirname(path), "import.json"), "w", encoding="utf-8") as fh:
                    json.dump(waiting, fh)

    # ---- import ---------------------------------------------------------------------------------
    def read(self, text, passphrase=None):
        """Parse and check a file; returns (doc, secrets list or None)."""
        try:
            doc = yaml.safe_load(text)
        except yaml.YAMLError as e:
            raise InstanceError("This is not a YAML file MeshFu can read: %s" % str(e).split("\n")[0])
        if not isinstance(doc, dict) or doc.get("format") != FORMAT:
            raise InstanceError("This is not a MeshFu instance file.")
        if int(doc.get("version") or 0) > VERSION:
            raise InstanceError("This file was made by a newer MeshFu (format %s); update this server first." % doc.get("version"))
        found = None
        sec = doc.get("secrets")
        if sec:
            if not passphrase:
                raise InstanceError("This file's secrets are encrypted: enter the passphrase used when it was exported.")
            from cryptography.fernet import Fernet, InvalidToken
            try:
                key = _key(passphrase, base64.b64decode(sec["salt"]), int(sec["n"]), int(sec["r"]), int(sec["p"]))
                found = json.loads(Fernet(key).decrypt(sec["data"].encode()))
            except (InvalidToken, KeyError, ValueError, TypeError):
                raise InstanceError("The passphrase does not open this file's secrets.")
        return doc, found

    def preview(self, text, passphrase=None):
        doc, found = self.read(text, passphrase)
        t = doc.get("tables") or {}
        return {"meshfu": doc.get("meshfu"), "exported": doc.get("exported"), "secrets": found is not None,
                "radios": [{"id": r.get("id"), "label": r.get("label"), "protocol": r.get("protocol")} for r in t.get("radios") or []],
                "counts": {k: len(t.get(k) or []) for k in TABLES}, "settings": sorted((doc.get("settings") or {}).keys()),
                "node_notes": len(doc.get("node_notes") or []), "files": sorted((doc.get("files") or {}).keys())}

    def apply(self, text, passphrase=None):
        """Replace this server's settings with the file's. The caller stops the radios before and restarts after."""
        doc, found = self.read(text, passphrase)
        keep_pw = {r["name"]: r["pw"] for r in self.store._all("SELECT name, pw FROM accounts")}

        def fill(v, sealed=True):
            if isinstance(v, dict) and set(v) == {"$secret"}:
                plain = found[int(v["$secret"])] if found is not None else ""
                return self.vault.seal(plain) if sealed else plain
            if isinstance(v, dict):
                return {k: fill(x, sealed) for k, x in v.items()}
            if isinstance(v, list):
                return [fill(x, sealed) for x in v]
            return v

        s = self.store
        s._run("DELETE FROM prefs WHERE key NOT IN (%s)" % ",".join("?" * len(VOLATILE_PREFS)), tuple(VOLATILE_PREFS))
        for k, v in fill(doc.get("settings") or {}).items():
            s.set_pref(k, v)
        tables = doc.get("tables") or {}
        for t in TABLES:
            if t not in tables:
                continue
            have = {c["name"] for c in s._all("PRAGMA table_info(%s)" % t)}
            s._run("DELETE FROM %s" % t)
            if t == "accounts":
                s._run("DELETE FROM sessions")
            for row in tables[t] or []:
                row = dict(row)
                if t == "accounts":
                    pw = fill(row.get("pw"), sealed=False)
                    row["pw"] = pw or keep_pw.get(row.get("name")) or ""
                row = {k: fill(v) for k, v in row.items() if k in have}
                for (tt, c) in JSON_COLUMNS:
                    if tt == t and c in row and not isinstance(row[c], str) and row[c] is not None:
                        row[c] = json.dumps(row[c])
                cols = list(row)
                s._run("INSERT INTO %s (%s) VALUES (%s)" % (t, ",".join(cols), ",".join("?" * len(cols))), tuple(row[c] for c in cols))
        for n in doc.get("node_notes") or []:
            s._run("INSERT OR IGNORE INTO nodes (radio_id, node_id, long_name, short_name) VALUES (?,?,?,?)",
                   (n["radio_id"], n["node_id"], n.get("long_name"), n.get("short_name")))
            sets = [k for k in NODE_NOTES if k in n]
            s._run("UPDATE nodes SET %s WHERE radio_id=? AND node_id=?" % ",".join("%s=?" % k for k in sets),
                   tuple(n[k] for k in sets) + (n["radio_id"], n["node_id"]))
        moved = dict(doc.get("plugin_settings") or {})
        for t, pid in MOVED.items():                    # an older file: its routes go to the Plan and print plugin
            if (doc.get("tables") or {}).get(t) and t not in (moved.get(pid) or {}):
                moved.setdefault(pid, {})[t] = [{k: ({"$json": v} if isinstance(v, (list, dict)) else v) for k, v in r.items()} for r in doc["tables"][t]]
        self._plugins_back(fill(moved))
        for rel, body in (doc.get("files") or {}).items():
            if rel.startswith("handhelds/"):                 # an export from before Handheld radios became a plugin
                rel = "plugin-data/" + rel
            # only the settings files export writes (a file from elsewhere could otherwise put code on a plugin's import
            # path or replace any other file); single-file plugins of interface version 1 are no longer loaded either
            if not isinstance(rel, str) or not isinstance(body, str) or any(p in ("", ".", "..") for p in rel.split("/")) \
                    or not any(f.fullmatch(rel) for f in FILES):
                continue
            path = os.path.normpath(os.path.join(self.dir, rel))
            if not path.startswith(os.path.normpath(self.dir) + os.sep):
                continue
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path + ".new", "w", encoding="utf-8") as f:
                f.write(body)
            os.replace(path + ".new", path)
        return {"radios": len(tables.get("radios") or []), "accounts": len(tables.get("accounts") or []),
                "settings": len(doc.get("settings") or {}), "secrets": found is not None}


def write_rows(db, table, rows):
    """Replace a plugin table's rows with those from an instance file (JSON values back to text)."""
    have = {r[1] for r in db.execute("PRAGMA table_info(%s)" % table).fetchall()}
    db.execute("DELETE FROM %s" % table)
    for row in rows:
        row = {k: (json.dumps(v["$json"]) if isinstance(v, dict) and set(v) == {"$json"} else v) for k, v in row.items() if k in have}
        if row:
            cols = list(row)
            db.execute("INSERT INTO %s (%s) VALUES (%s)" % (table, ",".join(cols), ",".join("?" * len(cols))), tuple(row[c] for c in cols))
