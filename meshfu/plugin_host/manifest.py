"""The plugin manifest, meshfu-plugin.json (manifest 2; docs/PLUGIN-HOST.md)."""
import json, platform, re

from .scopes import Scope, ScopeError

ID = re.compile(r"^[a-z0-9][a-z0-9_-]{0,31}$")
VERSION = re.compile(r"^\d+(\.\d+){0,3}([-+][0-9A-Za-z.]+)?$")
MACHINES = ("any", "x86_64", "arm64")
KINDS = ("server", "page", "driver", "frame", "companion")
RESERVED = ("api", "assets", "plugins", "ws", "p", "public-key", "sw.js", "index.html")    # top-level paths MeshFu itself uses
SETTING_KINDS = ("text", "secret", "number", "bool", "list", "channels", "choice")
OPTION_TYPES = ("text", "number", "bool", "select", "list")


class ManifestError(ValueError):
    pass


def this_machine():
    m = platform.machine().lower()
    return {"amd64": "x86_64", "x86_64": "x86_64", "aarch64": "arm64", "arm64": "arm64"}.get(m, m)


def vtuple(v):
    """'0.99.1-rc1' -> (0, 99, 1); pre-release tags sort before the release."""
    core, _, pre = str(v).partition("-")
    nums = tuple(int(x) for x in re.findall(r"\d+", core.split("+")[0])[:4])
    nums = nums + (0,) * (4 - len(nums))
    return nums + ((0,) if pre else (1,))


def in_range(version, spec):
    """spec: comma-separated conditions such as '>=0.99,<2'."""
    for cond in (spec or "").split(","):
        cond = cond.strip()
        if not cond:
            continue
        m = re.fullmatch(r"(>=|<=|==|>|<)\s*([\w.+-]+)", cond)
        if not m:
            raise ManifestError("Version range %r is not understood." % spec)
        op, want = m.groups()
        a, b = vtuple(version)[:4], vtuple(want)[:4]
        if not {">=": a >= b, "<=": a <= b, "==": a == b, ">": a > b, "<": a < b}[op]:
            return False
    return True


def load(text):
    try:
        data = json.loads(text)
    except ValueError as e:
        raise ManifestError("The manifest is not valid JSON: %s" % e)
    return check(data)


def check(m):
    if not isinstance(m, dict):
        raise ManifestError("The manifest must be an object.")
    if m.get("manifest") != 2:
        raise ManifestError("Only manifest 2 is read here.")
    for k in ("id", "name", "version", "api", "author", "license"):
        if not m.get(k):
            raise ManifestError("The manifest has no %s." % k)
    if not ID.match(m["id"]):
        raise ManifestError("A plugin id is lowercase letters, digits, - or _, up to 32.")
    if not VERSION.match(str(m["version"])):
        raise ManifestError("Version %r is not a version." % m["version"])
    if m["api"] not in (2,):
        raise ManifestError("This MeshFu runs plugins written for interface version 2.")
    machine = m.setdefault("machine", "any")
    if machine not in MACHINES:
        raise ManifestError("machine is one of %s." % ", ".join(MACHINES))
    kind = m.setdefault("kind", [])
    if not isinstance(kind, list) or any(k not in KINDS for k in kind):
        raise ManifestError("kind lists some of %s." % ", ".join(KINDS))
    routes = m.setdefault("routes", [])
    top = [r for r in routes if isinstance(r, str) and not r.startswith("/api/")]
    for r in routes:
        if not isinstance(r, str) or r.rstrip("/") in ("/api", "/api/p") or (not r.startswith("/api/") and r != top[0]):
            raise ManifestError("Route %r must be a path under /api/." % r)
    try:
        m["requires"] = [str(Scope(s)) for s in m.setdefault("requires", [])]
        opt = []
        for o in m.setdefault("optional", []):
            o = {"scope": o} if isinstance(o, str) else dict(o)
            o["scope"] = str(Scope(o.get("scope")))
            o["why"] = str(o.get("why", ""))[:160]
            opt.append(o)
        m["optional"] = opt
    except ScopeError as e:
        raise ManifestError(str(e))
    for o in m.setdefault("options", []):
        if not isinstance(o, dict) or not re.fullmatch(r"[a-z][a-z0-9_]{0,23}", str(o.get("key", ""))) or o.get("type") not in OPTION_TYPES:
            raise ManifestError("Option %r is not valid." % (o,))
    comp = m.get("companion")
    if "companion" in m["kind"] or comp is not None:
        # a companion container: a program of its own (for devices MeshFu cannot reach from its own container, such as
        # raw USB radios) that runs beside MeshFu and that this plugin talks to over HTTP (ctx.companion)
        if "companion" not in m["kind"] or not isinstance(comp, dict):
            raise ManifestError("A companion plugin has kind companion and a companion block.")
        if not re.fullmatch(r"[a-z][a-z0-9-]{1,31}", str(comp.get("name", ""))) or not str(comp.get("image", "")).strip():
            raise ManifestError("companion names its container (name: lower-case letters, digits, dashes) and image.")
        if not re.fullmatch(r"https?://[A-Za-z0-9.\-]+(:\d{1,5})?", str(comp.get("url", ""))):
            raise ManifestError("companion.url is the container's address, http://name:port.")
        for k in ("health", "dark"):
            if comp.get(k) is not None and not re.fullmatch(r"/[A-Za-z0-9/_\-]{0,63}", str(comp[k])):
                raise ManifestError("companion.%s is a path such as /api/%s." % (k, k))
        comp["compose"] = str(comp.get("compose") or "")[:6000]
        comp["about"] = str(comp.get("about") or "")[:600]
        comp["token"] = bool(comp.get("token", True))
        if comp.get("token_env") is not None and not re.fullmatch(r"[A-Z][A-Z0-9_]{2,63}", str(comp["token_env"])):
            raise ManifestError("companion.token_env is the name of an environment variable (capitals, digits, _).")
    protos = m.setdefault("protocols", {})
    if not isinstance(protos, dict):
        raise ManifestError("protocols maps a radio kind to its description.")
    for kind, d in list(protos.items()):
        if not re.fullmatch(r"[a-z][a-z0-9-]{1,23}", kind):
            raise ManifestError("Radio kind %r is not a valid name." % kind)
        d = {"name": d} if isinstance(d, str) else dict(d)
        if not d.get("name") or not re.fullmatch(r"[a-z]{2}", str(d.get("prefix", ""))) or not re.fullmatch(r"[A-Za-z_][\w.]*", str(d.get("module", ""))) or not re.fullmatch(r"[A-Za-z_]\w*", str(d.get("class", ""))):
            raise ManifestError("Radio kind %s needs a name, a two-letter prefix, a module and a class." % kind)
        sets = d.setdefault("settings", [])            # its connection options, shown and changed in the radio's settings
        if not isinstance(sets, list) or any(not isinstance(f, dict) or not re.fullmatch(r"[a-z][a-z0-9_]{0,31}", str(f.get("key", "")))
                                             or not f.get("label") or f.get("kind", "text") not in SETTING_KINDS for f in sets):
            raise ManifestError("Radio kind %s: settings lists {key, label, kind} with kind one of %s." % (kind, ", ".join(SETTING_KINDS)))
        for f in sets:
            if f.get("kind") == "choice" and (not isinstance(f.get("choices"), list) or not f["choices"]
                                              or any(not isinstance(c, list) or len(c) != 2 for c in f["choices"])):
                raise ManifestError("Radio kind %s: the choice %s lists its choices as [value, label]." % (kind, f["key"]))
            if "conn" in f and not isinstance(f["conn"], str):
                raise ManifestError("Radio kind %s: a setting's conn is the start of the addresses it is shown for." % kind)
        # online services a kind can read from instead of a device (aircraft and ships): who they are, whether they take a
        # key, their limits and the credit their data needs. The page offers them; the driver keeps to their limits.
        svcs = d.setdefault("services", [])
        if not isinstance(svcs, list) or any(not isinstance(s, dict) or not re.fullmatch(r"[a-z0-9][a-z0-9.-]{0,31}", str(s.get("id", "")))
                                             or not s.get("name") or s.get("key", "none") not in ("none", "optional", "required")
                                             or not isinstance(s.get("tiers", []), list) for s in svcs):
            raise ManifestError("Radio kind %s: services lists {id, name, key: none|optional|required, tiers, ...}." % kind)
        protos[kind] = d
    rep = m.setdefault("replaces", [])
    if not isinstance(rep, list) or any(not isinstance(t, str) or not ID.match(t) for t in rep):
        raise ManifestError("replaces lists the ids of built-in plugins this one takes over.")
    inst = m.setdefault("instance", [])              # tables of its own database that are settings: carried by instance exports
    if not isinstance(inst, list) or any(not isinstance(t, str) or not re.fullmatch(r"[a-z_][a-z0-9_]{0,31}", t) for t in inst):
        raise ManifestError("instance lists table names of the plugin's own database.")
    adopts = m.setdefault("adopts", [])
    if not isinstance(adopts, list) or any(not isinstance(t, str) or not re.fullmatch(r"(dir:|pref:)?[a-z_]{1,32}", t) for t in adopts):
        raise ManifestError("adopts lists table names, dir:<folder> or pref:<setting>.")
    comps = m.setdefault("components", [])          # parts we may not ship: fetched from their own project with Get it
    for c in comps:
        if not isinstance(c, dict) or not re.fullmatch(r"[a-z][a-z0-9_-]{0,31}", str(c.get("id", ""))) or not c.get("name") or not c.get("site") \
                or not c.get("version") or not c.get("license") or c.get("install") not in ("wheel", "file") \
                or not re.fullmatch(r"[0-9a-f]{64}", str(c.get("sha256") or "")) \
                or (c.get("url") and not str(c["url"]).startswith("https://")) \
                or not isinstance(c.get("needed_by", []), list):
            raise ManifestError("Each component needs an id, a name, a site, a version, a license, install (wheel or file), a valid sha256 and, if it has a url, an https one.")
    uses = m.setdefault("uses", [])                  # plugins whose services it uses when they are there (not needed to run)
    if not isinstance(uses, list) or any(not isinstance(t, str) or not ID.match(t) for t in uses):
        raise ManifestError("uses lists plugin ids.")
    deps = m.setdefault("depends", [])
    if not isinstance(deps, list) or any(not isinstance(d, str) or not ID.match(d) for d in deps):
        raise ManifestError("depends lists plugin ids.")
    m.setdefault("meshfu", "")
    m.setdefault("about", "")
    m.setdefault("icon", "")
    if not isinstance(m.setdefault("bundle", ""), str) or (m["bundle"] and not ID.match(m["bundle"])):
        raise ManifestError("bundle is the id of a bundle (services/plugins.py BUNDLES), for example \"tak\".")
    m.setdefault("project", "")
    m.setdefault("on", False)
    m.setdefault("lite", False)
    m.setdefault("services", [])
    # one top-level path is allowed besides /api/: /<the plugin's own id> (a page of its own, a public page); a route
    # there that answers people who are not signed in still needs web:public (checked when the server part loads)
    for r in [r for r in m["routes"] if not r.startswith("/api/")]:
        if r.rstrip("/") != "/" + m["id"] or m["id"] in RESERVED:
            raise ManifestError("Route %r must be a path under /api/ (only /%s is allowed besides)." % (r, m["id"]))
    return m


def runs_here(m, meshfu_version, machine=None):
    """None if the plugin can run on this server, else the reason it cannot."""
    machine = machine or this_machine()
    if m["machine"] not in ("any", machine):
        return "This plugin is built for %s; this server is %s." % (m["machine"], machine)
    if m.get("meshfu") and not in_range(meshfu_version, m["meshfu"]):
        return "This plugin needs MeshFu %s; this is %s." % (m["meshfu"], meshfu_version)
    return None
