"""Get it: parts a plugin needs that MeshFu may not ship (LXST for Loom Voice, for example), fetched from their own
project onto this server after the license is shown and accepted (docs/RELEASE-PLAN.md, "Parts that cannot be
bundled").

A plugin lists them in its manifest:
  "components": [{"id", "name", "why", "version", "license", "license_url", "site", "file_type", "url", "sha256",
                  "install": "wheel" | "file", "module", "needed_by"}]
"module" is the Python module it provides: if it can already be imported, the part counts as here. "needed_by" lists
the radio calls (by prefix) that need it; calling one without it answers component_needed, which the page turns into
the Get it dialog.
"url" is the tested version's file at its project (absent where the site needs signing in). Whatever way the file
arrives (Get it, or Install from file when the download fails), it must match "sha256". A wheel is unpacked into
<data>/plugin-data/<plugin>/components, which is on the plugin's import path; a file is kept there as it is.
"""
import hashlib, io, json, os, shutil, urllib.parse, urllib.request, zipfile

MAX_BYTES = 128 * 1024 * 1024


class ComponentError(Exception):
    pass


def folder(data_dir, pid):
    return os.path.join(data_dir, "plugin-data", pid, "components")


def state(data_dir, pid, c):
    """{"installed": bool, "version"}: what is here for one component (fetched with Get it, or already importable,
    for example installed with pip beside MeshFu)."""
    try:
        got = json.load(open(os.path.join(folder(data_dir, pid), ".%s.json" % c["id"])))
    except (OSError, ValueError):
        if c.get("module"):
            import importlib.util
            try:
                if importlib.util.find_spec(c["module"]) is not None:
                    return {"installed": True, "version": "", "elsewhere": True}
            except (ImportError, ValueError):
                pass
        return {"installed": False}
    return {"installed": got.get("sha256") == c.get("sha256") or not c.get("sha256"), "version": got.get("version")}


def listing(host, data_dir):
    out = []
    for pid, e in sorted(host.entries.items()):
        for c in e.manifest.get("components", []):
            out.append(dict({k: c.get(k) for k in ("id", "name", "why", "version", "license", "license_url", "site", "file_type", "install")},
                            plugin=pid, plugin_name=e.manifest["name"], downloadable=bool(c.get("url")), **state(data_dir, pid, c)))
    return out


def find(host, pid, cid):
    e = host.entries.get(pid)
    c = next((c for c in (e.manifest.get("components", []) if e else []) if c["id"] == cid), None)
    if not c:
        raise ComponentError("Component not found.")
    return c


def install(data_dir, pid, c, data):
    """Check the file against the tested version's checksum and put it in place."""
    if not c.get("sha256"):                              # nothing is installed that was not checked (the manifest requires one)
        raise ComponentError("%s has no checksum (SHA-256) in its plugin, so it cannot be installed." % c["name"])
    if len(data) > MAX_BYTES:
        raise ComponentError("The file is too large.")
    if hashlib.sha256(data).hexdigest() != c["sha256"]:
        raise ComponentError("That file is not %s %s (its checksum doesn't match). Get exactly that version from %s." % (c["name"], c["version"], c["site"]))
    dest = folder(data_dir, pid)
    os.makedirs(dest, exist_ok=True)
    if c["install"] == "wheel":
        try:
            z = zipfile.ZipFile(io.BytesIO(data))
        except zipfile.BadZipFile:
            raise ComponentError("That file is not a Python wheel (.whl).")
        for n in z.namelist():
            if n.startswith("/") or ".." in n.split("/"):
                raise ComponentError("The file contains an unsafe path.")
        top = {n.split("/")[0] for n in z.namelist()}
        for t in top:                                    # an earlier copy of the same parts goes first
            p = os.path.join(dest, t)
            if os.path.isdir(p):
                shutil.rmtree(p)
        z.extractall(dest)
    else:
        with open(os.path.join(dest, c["id"]), "wb") as fh:
            fh.write(data)
    with open(os.path.join(dest, ".%s.json" % c["id"]), "w") as fh:
        json.dump({"version": c["version"], "sha256": hashlib.sha256(data).hexdigest()}, fh)


class _HttpsOnly(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, hdrs, newurl):
        if urllib.parse.urlsplit(newurl).scheme.lower() != "https":
            raise ComponentError("A redirect to %s is not followed: only https addresses are fetched." % newurl)
        return super().redirect_request(req, fp, code, msg, hdrs, newurl)


def fetch(c):
    if not c.get("url"):
        raise ComponentError("%s can't be fetched automatically: its site requires signing in." % c["name"])
    # only https (never file: or the like, which would copy a file of this machine into the plugin's folder), and every
    # redirect hop https too; the file must then match its SHA-256 in install()
    if urllib.parse.urlsplit(str(c["url"])).scheme.lower() != "https":
        raise ComponentError("%s is fetched only from an https address." % c["name"])
    req = urllib.request.Request(c["url"], headers={"User-Agent": "MeshFu (Get it)"})
    with urllib.request.build_opener(_HttpsOnly).open(req, timeout=120) as r:
        data = r.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise ComponentError("The file is too large.")
    return data
