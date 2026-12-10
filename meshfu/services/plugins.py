"""Plugins: small apps for the page, each ONE HTML file.

A plugin never runs on the server. The page shows it in a locked frame that has no network, no cookies and no way
to reach the rest of the page; everything it gets, it asks for through the `meshfu` object (see docs/PLUGINS.md).
The server's part is only this: find the files, read their header lines, remember which are switched on, and keep
each plugin's small store.

Files come from two places. Those that ship with MeshFu are in meshfu/plugins/. Those added on this server are in
<data folder>/plugins/. A file of the same name in the data folder stands in for the one that ships.
"""
import json, os, re

MAX_CODE = 256 * 1024            # one plugin file
MAX_STORE = 64 * 1024            # everything one account keeps for one plugin
MAX_KEY = 64
ID = re.compile(r"^[A-Za-z0-9_-]{1,24}$")
# an option line in a plugin file: <!-- option: key | Label | type | default | quick -->   type: text, number, bool, or select:a=First,b=Second
OPTION = re.compile(r"<!--\s*option\s*:\s*(.*?)\s*-->", re.I)


def file_options(code):
    out = []
    for line in OPTION.findall(code[:8000])[:24]:
        f = [x.strip() for x in line.split("|")]
        if len(f) < 3 or not re.fullmatch(r"[a-z][a-z0-9_]{0,23}", f[0]):
            continue
        kind, choices = f[2], None
        if kind.startswith("select:"):
            choices = [[c.split("=", 1)[0].strip(), c.split("=", 1)[-1].strip()] for c in kind[7:].split(",") if c.strip()]
            kind = "select"
        if kind not in ("text", "number", "bool", "select"):
            continue
        default = f[3] if len(f) > 3 else ""
        default = (default.lower() in ("1", "true", "yes", "on")) if kind == "bool" else (float(default or 0) if kind == "number" else default)
        out.append({"key": f[0], "label": f[1][:80], "type": kind, "choices": choices, "default": default, "quick": len(f) > 4 and f[4].lower() == "quick"})
    return out


def clean_options(schema, given, current):
    """The values to store: only keys the plugin declares, each brought to its type."""
    out = dict(current)
    for o in schema:
        if o["key"] not in given:
            continue
        v = given[o["key"]]
        if o["type"] == "select":
            if v not in [c[0] for c in o["choices"]]:
                raise PluginError("\"%s\" is not a valid choice for %s." % (v, o["label"]))
        elif o["type"] == "bool":
            v = bool(v)
        elif o["type"] == "number":
            try:
                v = float(v)
            except (TypeError, ValueError):
                raise PluginError("%s must be a number." % o["label"])
        elif o["type"] == "list":
            v = [str(x).strip() for x in (v if isinstance(v, list) else str(v).replace(",", " ").split()) if str(x).strip()][:32]
        else:
            v = str(v)[:500]
        out[o["key"]] = v
    return out


HEAD = re.compile(r"<!--\s*(name|about|icon|needs|api)\s*:\s*(.*?)\s*-->", re.I)
NEEDS = {"nodes": "read the node list and positions", "location": "read this server's location", "messages": "read messages",
         "packets": "read the packet log", "send": "send messages", "places": "look up place names stored on this server",
         "map": "draw its own shapes on the map", "maps": "plan routes, print maps and export map areas",
         "internet": "fetch data from the internet through this server"}
# Plugins that are part of MeshFu itself: their pane is built into the page and they may have a part on the server.
# They are switched on and off like any other; "on" says how a fresh install starts.
BUILT = {
    "takserver": {"name": "TAK Server", "icon": "\U0001f396\ufe0f", "needs": ["nodes", "location", "internet"], "on": True,
                  "about": "Connect MeshFu to a standard TAK Server as one of its users: certificate enrollment, the CoT stream, groups, contacts, data packages and missions"},
    "takadmin": {"name": "TAK Server management", "icon": "\U0001f6e0\ufe0f", "needs": ["internet"], "on": False,
                 "about": "Run the official TAK Server on this machine (in containers): start and stop it, onboard devices with certificates or enrollment, manage users, read logs and take backups"},
    "otsadmin": {"name": "OpenTAKServer management", "icon": "\U0001f6e0\ufe0f", "needs": ["internet"], "on": False,
                 "about": "Run OpenTAKServer on this machine (in containers): see what is running and what it uses, start, stop and restart it, read its logs"},
    "ftsadmin": {"name": "FreeTAKServer management", "icon": "\U0001f6e0\ufe0f", "needs": ["internet"], "on": False,
                 "about": "Run FreeTAKServer on this machine (in a container): see what is running and what it uses, start, stop and restart it, read its logs"},
    "voice": {"name": "Voice (Mumble)", "icon": "\U0001f399\ufe0f", "needs": ["internet"], "on": False,
              "about": "A Mumble voice server beside MeshFu, in a container: install, start and stop it, and hand users the address, password and a QR code to join. Works alongside any TAK server"},
    "video": {"name": "Video relay (MediaMTX)", "icon": "\U0001f3a5", "needs": ["internet"], "on": False,
              "about": "A video relay beside MeshFu, in a container: cameras and phones publish to it, anyone on the network plays the streams, and a stream can be announced to TAK devices"},
    "takstress": {"name": "TAK stress test", "icon": "\U0001f3cb\ufe0f", "needs": ["internet"], "on": False,
                  "about": "See how a TAK server holds up: simulated devices connect and report positions, and MeshFu times what comes back. Works with the official TAK Server, OpenTAKServer and FreeTAKServer"},
    "groups": {"name": "Node groups", "icon": "\U0001f3f7\ufe0f", "needs": ["nodes"], "on": False,
               "about": "Sort nodes into groups: personal and team, each optional, with its own name and color, and any tag given a color. See which nodes are in each group"},
    "provision": {"name": "Provisioner", "icon": "\U0001f4e6", "needs": ["nodes", "send"], "on": True,
                  "about": "Get a device ready without typing into it: kits of channels, roles, a TAK server and maps, handed over as a printed sheet of QR codes or written straight into a connected radio. It does not flash firmware"},
}
API = 1
SHIPPED = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "plugins")


class PluginError(Exception):
    pass


def header(code):
    """The header lines of a plugin file: <!-- name: ... --> and so on, anywhere in its first 4000 characters."""
    out = {}
    for k, v in HEAD.findall(code[:4000]):
        out.setdefault(k.lower(), v)
    needs = [w for w in re.split(r"[\s,]+", out.get("needs", "")) if w]
    unknown = [w for w in needs if w not in NEEDS]
    try:
        api = int(out.get("api") or API)
    except ValueError:
        api = 0
    return {"name": out.get("name", "")[:40], "about": out.get("about", "")[:160], "icon": out.get("icon", "")[:4], "needs": [w for w in needs if w in NEEDS],
            "unknown": unknown, "api": api}


class Plugins:
    def __init__(self, store, data_dir):
        self.store, self.dir = store, os.path.join(data_dir, "plugins")

    def _files(self):
        out = {}
        for where, folder in (("shipped", SHIPPED), ("added", self.dir)):
            try:
                names = sorted(os.listdir(folder))
            except OSError:
                continue
            for n in names:
                pid, ext = os.path.splitext(n)
                if ext == ".html" and ID.match(pid) and pid not in BUILT:
                    out[pid] = (where, os.path.join(folder, n), pid in out)
        return out

    def code(self, pid):
        f = self._files().get(pid)
        if pid in BUILT:
            raise PluginError("This plugin is built into MeshFu and has no plugin file.")
        if not f:
            raise PluginError("Plugin not found.")
        with open(f[1], encoding="utf-8", errors="replace") as fh:
            return fh.read(MAX_CODE + 1)[:MAX_CODE]

    def on(self, pid):
        """Is this built-in plugin switched on? (Cheap: asked for every request to its part of the server.)"""
        row = next((r for r in self.store.plugin_rows() if r["id"] == pid), None)
        return bool(row["enabled"]) if row else bool(BUILT.get(pid, {}).get("on"))

    def list(self):
        rows = {r["id"]: r for r in self.store.plugin_rows()}
        out = []
        for pid, b in BUILT.items():
            row = rows.get(pid)
            out.append({"id": pid, "name": b["name"], "about": b["about"], "icon": b["icon"], "needs": b["needs"], "unknown": [], "api": API, "source": "built",
                        "options": b.get("options") or [], "values": self.values(pid, b.get("options") or []),
                        "stands_in": False, "enabled": bool(row["enabled"]) if row else b["on"], "problem": ""})
        for pid, (where, path, stands_in) in self._files().items():
            try:
                code = self.code(pid)
                h = header(code)
            except OSError:
                continue
            h["options"] = file_options(code)
            h["values"] = self.values(pid, h["options"])
            row = rows.get(pid)
            granted = json.loads(row["granted"]) if row and row["granted"] else None
            # one that ships is on until someone switches it off; one that was added is off until an administrator
            # has seen what it asks for and switched it on. Asking for more later switches it off again.
            on = bool(row["enabled"]) if row else where == "shipped"
            if where == "added" and on and not set(h["needs"]) <= set(granted or []):
                on = False
            problem = "Requires a newer version of MeshFu." if h["api"] > API else ("Requests unknown permissions: " + ", ".join(h["unknown"])) if h["unknown"] else ""
            out.append(dict(h, id=pid, name=h["name"] or pid, source=where, stands_in=stands_in, enabled=on and not problem, problem=problem))
        return sorted(out, key=lambda p: p["name"].lower())

    def _key(self, pid):
        return BUILT.get(pid, {}).get("store") or "plugopt:" + pid

    def values(self, pid, schema):
        saved = self.store.pref(self._key(pid)) or {}
        return {o["key"]: saved.get(o["key"], o["default"]) for o in schema}

    def set_options(self, pid, given):
        p = self.get(pid)
        if not p:
            raise PluginError("Plugin not found.")
        saved = self.store.pref(self._key(pid)) or {}
        self.store.set_pref(self._key(pid), clean_options(p["options"], given or {}, saved))
        return self.get(pid)

    def get(self, pid):
        return next((p for p in self.list() if p["id"] == pid), None)

    def switch(self, pid, on):
        p = self.get(pid)
        if not p:
            raise PluginError("Plugin not found.")
        if on and p["problem"]:
            raise PluginError("This plugin is incompatible: " + p["problem"])
        self.store.plugin_set(pid, bool(on), json.dumps(p["needs"]))
        return self.get(pid)

    def add(self, pid, code):
        if not ID.match(pid or ""):
            raise PluginError("A plugin ID can be up to 24 letters, digits, hyphens or underscores.")
        if pid in BUILT:
            raise PluginError("That ID is used by a built-in plugin.")
        if not isinstance(code, str) or not code.strip():
            raise PluginError("The file is empty.")
        if len(code.encode("utf-8")) > MAX_CODE:
            raise PluginError("A plugin file can be up to %d KB." % (MAX_CODE // 1024))
        os.makedirs(self.dir, exist_ok=True)
        path = os.path.join(self.dir, pid + ".html")
        with open(path + ".new", "w", encoding="utf-8") as fh:
            fh.write(code)
        os.replace(path + ".new", path)
        self.store.plugin_set(pid, False, None)          # a new or changed file is off until it is switched on again
        return self.get(pid)

    def remove(self, pid):
        if pid in BUILT:
            raise PluginError("Built-in plugins cannot be removed. Disable it instead.")
        f = self._files().get(pid)
        if not f or not ID.match(pid):
            raise PluginError("Plugin not found.")
        added = os.path.join(self.dir, pid + ".html")
        if not os.path.isfile(added):
            raise PluginError("Included plugins cannot be removed. Disable it instead.")
        os.remove(added)
        self.store.plugin_forget(pid)
        return True

    # ---- what a plugin keeps: small values by key, separate for every account
    def kept(self, pid, account):
        return {r["key"]: json.loads(r["value"]) for r in self.store.plugin_kept(pid, account)}

    def keep(self, pid, account, key, value):
        if not isinstance(key, str) or not 0 < len(key) <= MAX_KEY:
            raise PluginError("A key must be 1 to %d characters." % MAX_KEY)
        if value is None:
            self.store.plugin_keep(pid, account, key, None)
            return True
        text = json.dumps(value)
        used = sum(len(r["value"]) for r in self.store.plugin_kept(pid, account) if r["key"] != key)
        if used + len(text) > MAX_STORE:
            raise PluginError("A plugin can store up to %d KB." % (MAX_STORE // 1024))
        self.store.plugin_keep(pid, account, key, text)
        return True
