"""The parts of MeshFu that are enabled and disabled like plugins, and the small store of a plugin's page.

Plugins themselves are folders with a manifest, loaded by plugin_host/ (docs/PLUGIN-HOST.md). What is here is the
rest of what the Plugin manager shows and the page keeps:

- the built-in features (BUILT): parts of MeshFu's own source that an administrator enables and disables like a
  plugin; each one's routes answer 404 while it is off (PARTS in api/app.py);
- the page store: small values a plugin's page keeps by key, separate for every account;
- clean_options: bringing the values of a plugin's declared options to their types.

Plugins that were single HTML files with header lines (interface version 1) are no longer loaded: that interface
was removed for MeshFu 1.0. The Plugin manager names any such file a server still holds (plugin_host/web.py).
"""
import json

MAX_STORE = 64 * 1024            # everything one account keeps for one plugin
MAX_KEY = 64


class PluginError(Exception):
    pass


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


# Features that are part of MeshFu itself: their pane is built into the page and they may have a part on the server.
# They are enabled and disabled like a plugin; "on" says how a fresh install starts. "needs" are the words the
# Plugin manager shows for what the feature does (MAY in web/src/lib/plugins.ts).
# A bundle is a named set of features and plugins that belong together. A member carries the bundle's id ("bundle");
# the page shows the bundle's name as a label on each member and gives the enabled ones a box of their own in the left
# bar. The id is plain so that the name can change without touching anything else.
#   tak   SifuTAK: a measure of what a TAK server does, inside MeshFu, and the tools around a TAK server. "TAK devices"
#         is the server itself (TAK apps connect straight to MeshFu); the others work with it or with a TAK server a
#         person has. Connecting MeshFu to such an outside server pauses "TAK devices" (services/tak.py).
BUNDLES = {"tak": {"name": "SifuTAK"}}

BUILT = {
    "takdevices": {"name": "TAK devices", "icon": "\U0001f4f2", "needs": ["nodes", "location", "send"], "on": False, "bundle": "tak",
                   "about": "SifuTAK's own small TAK server: ATAK, iTAK and WinTAK connect straight to MeshFu and see each other, the mesh nodes, one chat channel and the drawings on the map, in groups, with files and missions. It keeps running while MeshFu is also connected to an outside TAK server"},
    "takserver": {"name": "TAK Server", "icon": "\U0001f396\ufe0f", "needs": ["nodes", "location", "internet"], "on": False, "bundle": "tak",
                  "about": "Connect MeshFu to a standard TAK Server as one of its users: certificate enrollment, the CoT stream, groups, contacts, data packages and missions"},
    "takadmin": {"name": "TAK Server management", "icon": "\U0001f6e0\ufe0f", "needs": ["internet"], "on": False, "bundle": "tak",
                 "about": "Manage an official TAK Server you installed on this machine in containers: start and stop it, onboard devices with certificates or enrollment, manage users, read logs and take backups"},
    "otsadmin": {"name": "OpenTAKServer management", "icon": "\U0001f6e0\ufe0f", "needs": ["internet"], "on": False, "bundle": "tak",
                 "about": "Manage an OpenTAKServer you installed on this machine in containers: see what is running and what it uses, start, stop and restart it, read its logs"},
    "ftsadmin": {"name": "FreeTAKServer management", "icon": "\U0001f6e0\ufe0f", "needs": ["internet"], "on": False, "bundle": "tak",
                 "about": "Manage a FreeTAKServer you installed on this machine in a container: see what is running and what it uses, start, stop and restart it, read its logs"},
    "voice": {"name": "Voice (Mumble)", "icon": "\U0001f399\ufe0f", "needs": ["internet"], "on": False, "bundle": "tak",
              "about": "A Mumble voice server beside MeshFu, in a container: install, start and stop it, and hand users the address, password and a QR code to join. Works alongside any TAK server"},
    "video": {"name": "Video relay (MediaMTX)", "icon": "\U0001f3a5", "needs": ["internet"], "on": False, "bundle": "tak",
              "about": "A video relay beside MeshFu, in a container: cameras and phones publish to it, anyone on the network plays the streams, and a stream can be announced to TAK devices"},
    "takstress": {"name": "TAK stress test", "icon": "\U0001f3cb\ufe0f", "needs": ["internet"], "on": False, "bundle": "tak",
                  "about": "See how a TAK server holds up: simulated devices connect and report positions, and MeshFu times what comes back. Works with the official TAK Server, OpenTAKServer and FreeTAKServer"},
    "groups": {"name": "Node groups", "icon": "\U0001f3f7\ufe0f", "needs": ["nodes"], "on": False,
               "about": "Sort nodes into groups: personal and team, each optional, with its own name and color, and any tag given a color. See which nodes are in each group"},
    "provision": {"name": "Provisioner", "icon": "\U0001f4e6", "needs": ["nodes", "send"], "on": True,
                  "about": "Get a device ready without typing into it: kits of channels, roles, a TAK server and maps, handed over as a printed sheet of QR codes or written straight into a connected radio. It does not flash firmware"},
}


class Plugins:
    def __init__(self, store):
        self.store = store

    def on(self, pid):
        """Is this built-in feature enabled? (Cheap: asked for every request to its part of the server.)"""
        row = next((r for r in self.store.plugin_rows() if r["id"] == pid), None)
        return bool(row["enabled"]) if row else bool(BUILT.get(pid, {}).get("on"))

    def list(self):
        rows = {r["id"]: r for r in self.store.plugin_rows()}
        out = []
        for pid, b in BUILT.items():
            row = rows.get(pid)
            out.append({"id": pid, "name": b["name"], "about": b["about"], "icon": b["icon"], "needs": b["needs"], "source": "built",
                        "bundle": b.get("bundle", ""), "bundle_name": BUNDLES.get(b.get("bundle"), {}).get("name", ""),
                        "options": [], "values": {}, "enabled": bool(row["enabled"]) if row else b["on"], "problem": ""})
        return sorted(out, key=lambda p: p["name"].lower())

    def get(self, pid):
        return next((p for p in self.list() if p["id"] == pid), None)

    def chosen(self, pid):
        """Has an administrator ever enabled or disabled this feature? (False: it is as a fresh install has it.)"""
        return any(r["id"] == pid for r in self.store.plugin_rows())

    def switch(self, pid, on):
        p = self.get(pid)
        if not p:
            raise PluginError("Plugin not found.")
        self.store.plugin_set(pid, bool(on), json.dumps(p["needs"]))
        return self.get(pid)

    # ---- what a plugin's page keeps: small values by key, separate for every account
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
