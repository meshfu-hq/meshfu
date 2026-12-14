"""Getting an official plugin when something needs it: "You need the Map files plugin to read GeoTIFF pictures.
[Install it]" (docs/PLUGIN-HOST.md).

Where plugin files are looked for, in this order:
  1. folders on this machine: MESHFU_PLUGIN_STORE (one or more, separated by ":"), <data folder>/plugin-store and
     /app/plugin-store, each holding the release tool's plugins.json (or plugins-<machine>.json) and the .mfp files;
     an offline install fills one of these, from a USB stick for example;
  2. the release of meshfu-plugins for this MeshFu version on GitHub (plugins-<machine>.json and the .mfp files),
     when MeshFu is not dark.
Only files signed with the project's key are installed this way, each after its size and SHA-256 match the list and
its signatures check. Plugins it depends on come first. Nothing is switched on beyond what the plugin requires: its
optional abilities stay off until an administrator allows them.
"""
import hashlib, json, os, platform, re, time, urllib.request

from . import package as P

RELEASES = "https://github.com/meshfu-hq/meshfu-plugins/releases/download/v%s/"
MAX_BYTES = 256 * 1024 * 1024


class GetError(Exception):
    pass


class PluginNeeded(Exception):
    """Raised where something needs a plugin that is not here or not on; answered as 409, code plugin_needed."""

    def __init__(self, plugin, why):
        self.plugin, self.why = plugin, why
        super().__init__("This needs the %s plugin (to %s)." % (plugin, why))


class ComponentNeeded(Exception):
    """Something needs a part a plugin declares (Get it) that is not here: 409, code component_needed."""

    def __init__(self, plugin, component):
        self.plugin, self.component = plugin, component
        super().__init__("This needs %s." % component.get("name"))


def machine():
    m = platform.machine().lower()
    return "arm64" if m in ("aarch64", "arm64") else "x86_64" if m in ("x86_64", "amd64") else m


class Getter:
    def __init__(self, host, data_dir, version, is_dark=lambda: False, fetch=None):
        self.host, self.data_dir, self.version, self.is_dark = host, data_dir, version, is_dark
        self._fetch = fetch or self._http
        self._remote, self._retry = None, 0.0

    # ---- where plugin files are
    def folders(self):
        given = [f for f in os.environ.get("MESHFU_PLUGIN_STORE", "").split(os.pathsep) if f]
        return [f for f in given + [os.path.join(self.data_dir, "plugin-store"), "/app/plugin-store"] if os.path.isdir(f)]

    @staticmethod
    def _http(url):
        import urllib.parse
        if urllib.parse.urlsplit(url).scheme.lower() != "https":
            raise GetError("Plugin files are fetched only from https addresses.")

        class HttpsOnly(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, req, fp, code, msg, hdrs, newurl):
                if urllib.parse.urlsplit(newurl).scheme.lower() != "https":
                    raise GetError("A redirect to %s is not followed: only https addresses are fetched." % newurl)
                return super().redirect_request(req, fp, code, msg, hdrs, newurl)
        req = urllib.request.Request(url, headers={"User-Agent": "MeshFu plugin getter"})
        with urllib.request.build_opener(HttpsOnly).open(req, timeout=120) as r:
            data = r.read(MAX_BYTES + 1)
        if len(data) > MAX_BYTES:
            raise GetError("The file at %s is too large." % url)
        return data

    def _list_in(self, folder):
        for name in ("plugins-%s.json" % machine(), "plugins.json", os.path.join(machine(), "plugins.json")):
            path = os.path.join(folder, name)
            if os.path.isfile(path):
                try:
                    rows = json.load(open(path))
                except ValueError:
                    continue
                return {r["id"]: dict(r, where=os.path.join(os.path.dirname(path), r["file"])) for r in rows if isinstance(r, dict) and r.get("id")}
        return {}

    def catalog(self, remote=True):
        """{id: {id, version, machine, file, sha256, bytes, where}}: what can be installed, nearest source first."""
        out = {}
        if remote and not self.is_dark():
            if self._remote is None and time.time() >= self._retry:
                base = RELEASES % self.version
                try:
                    rows = json.loads(self._fetch(base + "plugins-%s.json" % machine()))
                    self._remote = {r["id"]: dict(r, where=base + r["file"]) for r in rows if isinstance(r, dict) and r.get("id")}
                except Exception:                        # no internet yet: asked again a minute later, not kept as empty
                    self._retry = time.time() + 60
            out.update(self._remote or {})
        for folder in reversed(self.folders()):
            out.update(self._list_in(folder))
        return {k: v for k, v in out.items() if v.get("machine") in ("any", machine())}

    # ---- getting one
    def get(self, pid, seen=None):
        """Install pid (and what it depends on) from the nearest source. Returns the ids installed."""
        seen = set() if seen is None else seen
        if pid in seen:
            return []
        seen.add(pid)
        if pid in self.host.entries and not self.host.entries[pid].reason:
            return []                                    # already here
        row = self.catalog(remote=True).get(pid) or self.catalog(remote=False).get(pid)
        if not row:
            raise GetError("The %s plugin is not on this machine%s. Get its file from the MeshFu project and add it in the Plugin manager under Install a plugin file."
                           % (pid, "" if not self.is_dark() else ", and MeshFu is dark, so it is not fetched from the internet"))
        where = str(row["where"])
        if not re.fullmatch(r"[0-9a-f]{64}", str(row.get("sha256") or "")):
            raise GetError("The %s plugin has no SHA-256 in its list: it was not installed." % pid)
        try:
            if where.startswith("http"):
                data = self._fetch(where)
            else:
                if os.path.getsize(where) > MAX_BYTES:
                    raise GetError("The file is too large.")
                with open(where, "rb") as fh:
                    data = fh.read()
        except Exception as e:
            raise GetError("The %s plugin could not be fetched: %s" % (pid, str(e)[:160] or e.__class__.__name__))
        if len(data) > MAX_BYTES or hashlib.sha256(data).hexdigest() != row["sha256"]:
            raise GetError("The %s plugin file does not match its list (SHA-256): it was not installed." % pid)
        dest = os.path.join(self.data_dir, "plugins")
        os.makedirs(dest, exist_ok=True)
        try:
            # checked before anything installed is replaced: an unsigned file never takes an installed copy's place
            info = P.unpack(data, dest, official_only=True)
        except P.PackageError as e:
            if "not signed by the MeshFu project" in str(e):
                raise GetError("The %s plugin file is not signed by the MeshFu project: it was not installed." % pid)
            raise GetError("The %s plugin file was refused: %s" % (pid, e))
        done = []
        for dep in info["manifest"].get("depends", []):
            done += self.get(dep, seen)
        return done + [pid]
