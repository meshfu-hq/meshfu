"""The plugin host's routes and its place in the app (interface version 2)."""
import asyncio, base64, json, logging, mimetypes, os, sys

from fastapi import Body, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse

from . import package as P, scopes as S
from ..services.plugins import BUNDLES
from .host import Ctx, Host
from .proc import Processes, sandbox_headers

log = logging.getLogger("meshfu.plugins")
MODES = ("standard", "high")
LORA = ("meshtastic", "meshcore", "lora-sdr", "meshcom", "demo")
HF = ("aprs",)
IP = ("meshtastic-mqtt",)



def _plugin_index():
    """Every official plugin as MeshFu carries the list (tools/plugin_index.py writes it at each release)."""
    try:
        with open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "plugin_index.json"), encoding="utf-8") as fh:
            rows = json.load(fh)
        return [r for r in rows if isinstance(r, dict) and r.get("id")]
    except (OSError, ValueError):
        return []

def link_kind_of(store):
    def kind(radio_id):
        r = store.radio(radio_id) or {}
        p = r.get("protocol", "")
        if p in LORA:
            return "lora"
        if p in HF:
            return "hf"
        if p in IP:
            return "ip"
        if p == "reticulum":
            return "lora"        # until Loom reports the path's slowest link, the careful answer
        return "other"
    return kind


def make_host(store, version, cfg):
    dirs = [(d, True) for d in (cfg.plugins or os.environ.get("MESHFU_PLUGINS", "")).split(":") if d] + [(os.path.join(cfg.data_dir, "plugins"), False)]
    host = Host(store, version, dirs, dev_trust=os.environ.get("MESHFU_DEV_TRUST") == "1")
    host.scan()
    return host


def mode(store):
    return store.pref("plugin_mode") or "standard"


def runs_in_process(host, pid):
    """Official plugins run inside MeshFu in standard mode; everything else needs its own process."""
    e = host.entries.get(pid)
    return bool(e) and e.trust == "official" and mode(host.store) == "standard"


def load_enabled(app, host):
    """Set up the server parts of the plugins that are enabled (at start): official plugins in standard mode
    inside MeshFu; the others get routes that lead to their own process, started with the app."""
    app.state.plugin_procs = procs = Processes(host, os.path.join(host.providers.get("data_dir", "."), "run", "plugins"))
    app.state.plugin_later = []
    # MeshFu's own routes (and its version 1 plugin manager, set up just after): a plugin may not take any of them over
    host.core_paths = tuple(sorted({getattr(r, "path", "") for r in app.router.routes if getattr(r, "path", "").startswith("/api/")} | {"/api/plugins"}))
    for pid, e in host.entries.items():
        bad = host.clashes(pid)
        if bad and not e.reason:
            e.reason = "Its routes would take over MeshFu's own (%s), so it is not loaded." % ", ".join(bad)
    for pid, e in sorted(host.entries.items()):
        if e.reason or not host.enabled(pid) or "server" not in e.manifest["kind"]:
            continue
        if not runs_in_process(host, pid):
            for prefix in e.manifest["routes"] + ["/api/p/%s" % pid]:
                procs.route(app, pid, prefix, host.providers["who_of"], host.providers["same_site"])
            app.state.plugin_later.append(pid)
            continue
        try:
            host.load_server(pid)
            app.include_router(host.routers[pid])
        except Exception:
            log.exception("plugin %s could not start", pid)


async def hot_load(app, host, pid):
    """Start a plugin's server part while MeshFu runs (just enabled, or just installed): inside MeshFu for official
    plugins in standard mode, else in its own process. Its routes go first, ahead of anything that might catch them."""
    e = host.entries.get(pid)
    bad = host.clashes(pid) if e else []
    if bad and not e.reason:
        e.reason = "Its routes would take over MeshFu's own (%s), so it is not loaded." % ", ".join(bad)
    if not e or e.reason or not host.enabled(pid) or "server" not in e.manifest["kind"] or pid in host.loaded:
        return False
    routes = app.router.routes
    before = len(routes)
    if runs_in_process(host, pid):
        host.load_server(pid)
        app.include_router(host.routers[pid])
    else:
        procs = app.state.plugin_procs
        for prefix in e.manifest["routes"] + ["/api/p/%s" % pid]:
            procs.route(app, pid, prefix, host.providers["who_of"], host.providers["same_site"])
        await procs.start(pid)
        host.loaded[pid] = None
    new = routes[before:]
    del routes[before:]
    routes[0:0] = new
    await host.run_starts()
    return True


async def stop_plugin(app, host, pid):
    """A plugin just disabled stops at once: its process ends (enabling it again starts a new one), and the stop hooks
    of a plugin inside MeshFu run (its routes answer 404 and its events stop, since it has no grants while off)."""
    procs = getattr(app.state, "plugin_procs", None)
    if procs is not None and pid in procs.procs:
        try:
            await procs.stop(pid)
        except Exception:
            log.exception("plugin %s: its process could not be stopped", pid)
        host.loaded.pop(pid, None)
    if pid in host.started:
        host.started.discard(pid)
        for fn in host.ctxs[pid]._stops if pid in host.ctxs else []:
            try:
                r = fn()
                if hasattr(r, "__await__"):
                    await r
            except Exception:
                log.exception("plugin %s: stop failed", pid)


async def start_processes(app):
    for pid in getattr(app.state, "plugin_later", []):
        try:
            await app.state.plugin_procs.start(pid)
        except Exception:
            log.exception("plugin %s could not start its process", pid)


async def stop_processes(app):
    procs = getattr(app.state, "plugin_procs", None)
    if procs:
        await procs.stop_all()


def view(host, pid, who):
    e = host.entries[pid]
    v = e.view()
    v.update(api=2, options=e.manifest["options"], values=host.options(pid), enabled=host.enabled(pid), status=host.status(pid), loaded=pid in host.loaded, missing=host.missing(pid),
             granted=[str(s) for s in host.granted(pid)], mine=[str(s) for s in host.granted(pid, who["name"])])
    v["grants"] = host.store.grants(pid) if who["role"] == "admin" else []
    comp = e.manifest.get("companion")
    if comp:                                     # a companion container: what to add to compose, and where it is
        v["companion"] = {k: comp.get(k) for k in ("name", "image", "about", "compose", "token", "dark")}
        if who["role"] == "admin":
            c = host.companion_conf(pid)
            v["companion"].update(url=c["url"], has_token=bool(c["token"]))
    if v["enabled"]:
        # with the list, so the page starts every plugin from one answer: the routes its screen may call, and the
        # fingerprint of its files (for a browser to keep its page part until the files change)
        v["routes"] = e.manifest["routes"] + ["/api/p/%s" % pid]
        v["stamp"] = "" if host.dev_trust else e.digest[:16]
    return v


def attach(app, host, viewer, operator, admin, hub, restart):
    store = host.store

    def entry(pid):
        if pid not in host.entries:
            raise HTTPException(404, "Plugin not found.")
        return host.entries[pid]

    @app.get("/api/plugins/v2")
    def v2_list(who=viewer):
        """The plugins on this server: everyone gets those enabled; an administrator gets every one, with what each was
        granted, its countdown if superseded, why one cannot run here, and any single-file (interface version 1)
        plugins still in the data folder (old_files)."""
        out = [view(host, pid, who) for pid in sorted(host.entries) if who["role"] == "admin" or host.enabled(pid)]
        return {"mode": mode(store), "first_start": store.pref("plugin_mode") is None, "break_glass": store.pref("break_glass"),
                "fenced": os.geteuid() == 0,     # only as root can each third-party plugin get a user of its own
                "plugins": out, "problems": [{"folder": os.path.basename(os.path.dirname(f)) + "/" + os.path.basename(f), "reason": r}
                                            for f, r in host.problems] if who["role"] == "admin" else [],
                "old_files": old_files(store_dir(app)) if who["role"] == "admin" else []}

    @app.get("/api/plugins/v2-routes/{pid}")
    def v2_routes(pid: str, who=viewer):
        """The API routes a plugin owns: its screen may call these and nothing else."""
        e = entry(pid)
        if not host.enabled(pid):
            raise HTTPException(404, "Plugin not found.")
        return {"routes": e.manifest["routes"] + ["/api/p/%s" % pid]}

    @app.put("/api/plugins/v2/mode")
    def v2_mode(body: dict = Body(...), who=admin):
        """Where plugins run: standard (official plugins inside MeshFu) or high (every plugin in its own process).
        Takes effect after a restart."""
        m = body.get("mode")
        if m not in MODES:
            raise HTTPException(400, "The mode must be standard or high.")
        store.set_pref("plugin_mode", m)
        store.audit(who["name"], "plugin mode", m)
        return {"mode": m, "restart": True}

    def optional_of(body):
        """The optional permissions a request allows: a list of scopes, or nothing (anything else is refused, so a
        mistaken body never withdraws every permission)."""
        opt = body.get("optional")
        if opt is None:
            return []
        if not isinstance(opt, list) or not all(isinstance(x, str) for x in opt):
            raise HTTPException(400, "The optional permissions must be a list.")
        return opt

    @app.put("/api/plugins/v2/{pid}")
    async def v2_switch(pid: str, body: dict = Body(...), who=admin):
        """Enable a plugin (with the optional permissions allowed) or disable it."""
        e = entry(pid)
        if body.get("enabled"):
            st = host.status(pid)["state"]
            if st in ("expired", "withdrawn"):
                raise HTTPException(409, "This version %s; update it first." % ("was withdrawn because it is unsafe" if st == "withdrawn" else "is past its grace period"))
            try:
                host.enable(pid, optional_of(body), who["name"])
            except ValueError as ex:
                raise HTTPException(409, str(ex))
        else:
            host.disable(pid, who["name"])
            await stop_plugin(app, host, pid)
        if body.get("enabled"):
            try:
                await hot_load(app, host, pid)
                await host.run_starts()          # its start hooks again, if it was disabled and enabled while MeshFu ran
            except Exception:
                log.exception("plugin %s could not start", pid)
        hub.publish(None, "plugins", None)
        needs_restart = bool(body.get("enabled")) and "server" in e.manifest["kind"] and pid not in host.loaded
        return dict(view(host, pid, who), restart=needs_restart)

    # ---- Get it: parts a plugin needs that MeshFu may not ship (plugin_host/components.py)
    from . import components as C

    def comp_answer(pid, c, why):
        """When a part can't be fetched: what to get, from where, and which file, so it can be installed from file."""
        return JSONResponse({"detail": why, "code": "get_failed", "site": c["site"], "version": c["version"], "name": c["name"],
                             "file_type": c.get("file_type") or "", "license": c["license"], "license_url": c.get("license_url") or ""}, 409)

    async def comp_done(pid):
        """The new part is on the plugin's import path from now on; its radios start again to take it up."""
        if pid not in host.entries:
            return
        for p in host.paths(pid):
            if p not in sys.path and runs_in_process(host, pid):
                sys.path.append(p)
        kinds = set(host.entries[pid].manifest.get("protocols", {}))
        restart = host.providers.get("restart_kinds")
        if kinds and restart:
            await restart(kinds)

    @app.get("/api/plugins/v2-components")
    def v2_components(who=admin):
        """Parts that plugins need but MeshFu may not ship, with their license, site, version and whether they are here."""
        return {"components": C.listing(host, store_dir(app)), "dark": host.providers.get("dark", lambda: False)()}

    @app.post("/api/plugins/v2-components/{pid}/{cid}/get")
    async def v2_component_get(pid: str, cid: str, body: dict = Body(default={}), who=admin):
        """Fetch a part from its own project and install it: {"accept_license": true} (its license was shown)."""
        try:
            c = C.find(host, pid, cid)
        except C.ComponentError as ex:
            raise HTTPException(404, str(ex))
        if not body.get("accept_license"):
            raise HTTPException(400, "Accept %s's license (%s) first." % (c["name"], c["license"]))
        if host.providers.get("dark", lambda: False)():
            return comp_answer(pid, c, "MeshFu is dark, so nothing is fetched from the internet. Get the file another way and use Install from file.")
        try:
            data = await asyncio.get_running_loop().run_in_executor(None, C.fetch, c)
            C.install(store_dir(app), pid, c, data)
        except Exception as ex:
            return comp_answer(pid, c, "%s couldn't be fetched (%s). Get it from its site and use Install from file." % (c["name"], str(ex)[:120] or ex.__class__.__name__))
        host.store.audit(who["name"], "component installed", "%s %s for %s (license %s accepted)" % (c["name"], c["version"], pid, c["license"]))
        await comp_done(pid)
        return {"components": C.listing(host, store_dir(app))}

    @app.post("/api/plugins/v2-components/{pid}/{cid}/file")
    async def v2_component_file(pid: str, cid: str, body: dict = Body(...), who=admin):
        """Install a part from a file fetched elsewhere: {"data": base64, "accept_license": true}; it must be the version the plugin names."""
        try:
            c = C.find(host, pid, cid)
        except C.ComponentError as ex:
            raise HTTPException(404, str(ex))
        if not body.get("accept_license"):
            raise HTTPException(400, "Accept %s's license (%s) first." % (c["name"], c["license"]))
        try:
            C.install(store_dir(app), pid, c, base64.b64decode(body.get("data") or "", validate=True))
        except (C.ComponentError, ValueError) as ex:
            raise HTTPException(400, str(ex))
        host.store.audit(who["name"], "component installed from file", "%s %s for %s (license %s accepted)" % (c["name"], c["version"], pid, c["license"]))
        await comp_done(pid)
        return {"components": C.listing(host, store_dir(app))}

    @app.get("/api/plugins/v2-available")
    async def v2_available(who=admin):
        """The official plugins that can be fetched and are not here: from this machine's plugin store or the
        project's release for this version (a Lite install gets the rest this way). {dark, reached, plugins: [{id,
        name, about, version, bytes, kind, requires, optional: [{scope, why}], source: "here"|"project"}]}."""
        getter = app.state.plugin_getter
        rows = await asyncio.get_running_loop().run_in_executor(None, getter.catalog)
        here = {pid for pid, e in host.entries.items() if not e.reason}
        out = []
        # every official plugin is listed, always: those that cannot be fetched now (no internet, no plugin store)
        # come from the list MeshFu carries, marked so (source "index"), and installing them waits for either
        index = {r["id"]: r for r in _plugin_index()}
        for pid in sorted(set(rows) | set(index)):
            if pid in here:
                continue
            r = rows.get(pid) or index[pid]
            opt = [o if isinstance(o, dict) else {"scope": str(o), "why": ""} for o in (r.get("optional") or [])]
            info = index.get(pid, {})
            out.append({"id": pid, "name": r.get("name") or pid, "about": r.get("about") or "", "version": r.get("version") or "",
                        "bytes": r.get("bytes"), "kind": r.get("kind") or [], "requires": r.get("requires") or [], "optional": opt,
                        "icon": info.get("icon") or "", "bundle": info.get("bundle") or "", "bundle_name": (BUNDLES.get(info.get("bundle") or "") or {}).get("name", ""),
                        "source": "index" if pid not in rows else "project" if str(r.get("where", "")).startswith("http") else "here"})
        dark = bool(getattr(getter, "is_dark", lambda: False)())
        return {"dark": dark, "reached": getattr(getter, "_remote", None) is not None, "plugins": out}

    @app.post("/api/plugins/v2-get")
    async def v2_get(body: dict = Body(...), who=admin):
        """Install an official plugin something needs, from this machine's plugin store or the project's release, and
        enable it (with what it requires; its optional abilities stay off). {"id"}. No restart is needed."""
        from .getter import GetError
        pid = str(body.get("id") or "")
        getter = app.state.plugin_getter
        try:
            got = await asyncio.get_running_loop().run_in_executor(None, getter.get, pid)
        except GetError as ex:
            raise HTTPException(409, str(ex))
        if got:
            host.scan()
        e = host.entries.get(pid)
        if not e or e.reason:
            raise HTTPException(409, "The %s plugin cannot run here%s." % (pid, (": " + e.reason) if e and e.reason else ""))
        switched = []
        for dep in list(e.manifest.get("depends", [])) + [pid]:
            if dep in host.entries and not host.enabled(dep):
                host.enable(dep, [], who["name"])
                switched.append(dep)
        for dep in switched:
            try:
                await hot_load(app, host, dep)
            except Exception:
                log.exception("plugin %s could not start", dep)
        host.store.audit(who["name"], "plugin fetched and enabled", ", ".join(got + [x for x in switched if x not in got]) or pid)
        hub.publish(None, "plugins", None)
        return dict(view(host, pid, who), installed=got, switched_on=switched)

    @app.put("/api/plugins/v2/{pid}/mine")
    def v2_choice(pid: str, body: dict = Body(...), who=operator):
        """An operator enables or disables an optional permission the administrator allowed, for themselves only."""
        entry(pid)
        try:
            host.choose(pid, who["name"], body.get("scope", ""), bool(body.get("used")))
        except ValueError as ex:
            raise HTTPException(400, str(ex))
        hub.publish(None, "plugins", None)
        return view(host, pid, who)

    @app.put("/api/plugins/v2/{pid}/permissions")
    def v2_permissions(pid: str, body: dict = Body(...), who=admin):
        """An administrator changes which optional permissions a plugin that is on may use: {optional: [scope, ...]},
        the whole list of those allowed. In force at once; the plugin's page is told."""
        entry(pid)
        try:
            host.set_optional(pid, optional_of(body), who["name"])
        except ValueError as ex:
            raise HTTPException(409, str(ex))
        hub.publish(None, "plugins", None)
        return view(host, pid, who)

    @app.post("/api/plugins/v2/file")
    def v2_install(body: dict = Body(...), who=admin):
        """Install a plugin from a .mfp file: {"name", "data": base64}. Only administrators add plugins."""
        try:
            data = base64.b64decode(body.get("data") or "", validate=True)
        except ValueError:
            raise HTTPException(400, "The file did not arrive whole.")
        try:
            def installed(pid, version):
                e = host.entries.get(pid)
                return e.trust if e is not None and str(e.manifest.get("version")) == version else None
            info = P.unpack(data, os.path.join(store_dir(app), "plugins"), host.keys, host.approvals, installed=installed)
        except P.PackageError as ex:
            raise HTTPException(400, str(ex))
        host.scan()
        pid = info["manifest"]["id"]
        store.audit(who["name"], "plugin installed", "%s %s (%s)" % (pid, info["manifest"]["version"], info["trust"]))
        hub.publish(None, "plugins", None)
        return dict(view(host, pid, who), restart="server" in info["manifest"]["kind"] and host.enabled(pid))

    @app.get("/api/plugins/v2/{pid}/companion")
    def v2_companion_check(pid: str, who=admin):
        """Whether this plugin's companion container answers: {ok, version or detail}."""
        e = entry(pid)
        comp = e.manifest.get("companion")
        if not comp:
            raise HTTPException(404, "This plugin has no companion container.")
        try:
            st, ans = host.companion_call(pid, "GET", comp.get("health") or "/", timeout=6)
        except Exception as ex:
            return {"ok": False, "detail": "No answer from %s: %s" % (host.companion_conf(pid)["url"] or "(no address)", str(ex)[:160])}
        if st >= 300:
            return {"ok": False, "detail": "It answered %d%s" % (st, (": " + str((ans or {}).get("detail", ""))) if isinstance(ans, dict) else "")}
        return {"ok": True, "version": (ans or {}).get("version", "") if isinstance(ans, dict) else ""}

    @app.put("/api/plugins/v2/{pid}/companion")
    def v2_companion_set(pid: str, body: dict = Body(...), who=admin):
        """Where this plugin's companion container is and its token: {url, token} (either; an empty token removes it)."""
        e = entry(pid)
        if not e.manifest.get("companion"):
            raise HTTPException(404, "This plugin has no companion container.")
        try:
            host.companion_set(pid, url=body.get("url"), token=body.get("token"))
        except ValueError as ex:
            raise HTTPException(400, str(ex))
        store.audit(who["name"], "companion set", "%s%s%s" % (pid, " address" if "url" in body else "", " token" if "token" in body else ""))
        return view(host, pid, who)

    @app.put("/api/plugins/v2/{pid}/options")
    def v2_options(pid: str, body: dict = Body(...), who=admin):
        """Change a plugin's options (only those its manifest declares, each brought to its type)."""
        e = entry(pid)
        from ..services.plugins import PluginError, clean_options
        try:
            vals = clean_options(e.manifest["options"], body, host.store.pref("plugin_options:" + pid) or {})
        except PluginError as ex:
            raise HTTPException(400, str(ex))
        store.set_pref("plugin_options:" + pid, vals)
        store.audit(who["name"], "plugin options changed", "%s: %s" % (pid, ", ".join(sorted(body))[:120]))
        hub.publish(None, "plugins", None)
        return view(host, pid, who)

    @app.post("/api/plugins/v2/{pid}/extend")
    def v2_extend(pid: str, body: dict = Body(...), who=admin):
        """Give a superseded plugin more days before it stops: {"days", "reason"} (a reason is required)."""
        entry(pid)
        try:
            host.extend(pid, int(body.get("days") or 30), str(body.get("reason") or ""), who["name"])
        except ValueError as ex:
            raise HTTPException(400, str(ex))
        return view(host, pid, who)

    @app.put("/api/plugins/v2-glass")
    def v2_glass(body: dict = Body(...), who=admin):
        """Break glass: superseded plugins keep running with no end date, for a widespread emergency."""
        try:
            host.set_break_glass(bool(body.get("on")), who["name"], str(body.get("confirm") or ""), str(body.get("reason") or ""), body.get("withdrawn") or [])
        except ValueError as ex:
            raise HTTPException(400, str(ex))
        hub.publish(None, "plugins", None)
        return {"break_glass": store.pref("break_glass")}

    @app.post("/api/plugins/v2/{pid}/reminded")
    def v2_reminded(pid: str, who=admin):
        """An administrator saw the reminder about an unchecked plugin: the next one comes in six months."""
        entry(pid)
        host.reminded(pid)
        return view(host, pid, who)

    @app.post("/api/plugins/v2-restart")
    def v2_restart(who=admin):
        """Restart MeshFu so plugins enabled or installed start (radios keep their own processes)."""
        store.audit(who["name"], "restart", "for plugins")
        restart()
        return {"ok": True}

    @app.get("/plugins/{pid}/{version}/{path:path}")
    def v2_page_file(pid: str, version: str, path: str, request: Request, who=viewer):
        """A plugin's page part (its own files), served only while it is enabled."""
        e = entry(pid)
        if not host.enabled(pid) or version != e.version:
            raise HTTPException(404, "Plugin not found.")
        base = os.path.realpath(os.path.join(e.folder, "page"))
        full = os.path.realpath(os.path.join(base, path))
        if not full.startswith(base + os.sep) or not os.path.isfile(full):
            raise HTTPException(404, "File not found.")
        kind = mimetypes.guess_type(full)[0] or "application/octet-stream"
        if full.endswith((".js", ".mjs")):
            kind = "text/javascript"
        # asked for by the fingerprint of the plugin's files (?d=, from the list): a browser may keep it for good, since
        # changed files have another fingerprint. Without it, or while plugins are being developed, it asks each time.
        named = request.query_params.get("d")
        keep = "private, max-age=31536000, immutable" if named and not host.dev_trust and named == e.digest[:16] else "no-cache"
        # served on MeshFu's own origin: a document (HTML, SVG, XML, anything not a script, style sheet, font, picture or
        # data) gets a sandbox, so a link straight to a plugin's page never runs its script with the person's session.
        # The page's own uses are not touched: a frame plugin's index.html is shown in a sandboxed frame anyway (or read
        # as text into srcdoc), and official plugins' index.js is a script module.
        return FileResponse(full, media_type=kind, headers=dict(sandbox_headers(kind), **{"Cache-Control": keep}))

    # ---- what a plugin's page part may read and do: through its own grants, for the person using it
    DATA = ("radios", "nodes", "tracks", "location", "messages", "granted", "channels", "members", "ports")

    @app.get("/api/plugins/v2/{pid}/data/{what}")
    def v2_data(pid: str, what: str, request: Request, who=viewer):
        """Data for a plugin's page part, exactly as its grants allow (positions blurred to its grant)."""
        entry(pid)
        if not host.enabled(pid) or what not in DATA:
            raise HTTPException(404, "Not found.")
        q = dict(request.query_params)
        ctx = Ctx(host, pid, who["name"])
        if what == "radios":
            return ctx.radios()
        if what == "nodes":
            return ctx.nodes(q.get("radio") or None)
        if what == "tracks":
            return ctx.tracks(q.get("radio", ""), q.get("node") or None, min(float(q.get("hours") or 24), 720))
        if what == "location":
            return ctx.location()
        if what == "messages":
            ch = q.get("channel")
            return ctx.messages(q.get("radio", ""), channel=int(ch) if ch not in (None, "") else None, peer=q.get("peer") or None, limit=int(q.get("limit") or 100))
        if what == "ports":
            return ctx.serial_ports()
        if what == "channels":
            return ctx.channels(q.get("radio", ""))
        if what == "members":
            return ctx.channel_members(q.get("radio", ""), int(q.get("channel") or 0))
        return ctx.granted()

    @app.post("/api/plugins/v2/{pid}/send")
    async def v2_send(pid: str, body: dict = Body(...), who=operator):
        """Send a message for a plugin's page part, within its grants and rates."""
        entry(pid)
        if not host.enabled(pid):
            raise HTTPException(404, "Not found.")
        ctx = Ctx(host, pid, who["name"])
        await ctx.send(str(body.get("radio", "")), str(body.get("text", ""))[:1000], channel=int(body.get("channel") or 0), peer=body.get("peer") or None, account=who["name"])
        return {"ok": True}

    @app.exception_handler(S.PermissionDenied)
    async def denied(request, exc):
        return JSONResponse({"detail": str(exc), "code": "permission_denied", "scope": exc.scope}, 403)

    @app.exception_handler(S.RateLimited)
    async def limited(request, exc):
        return JSONResponse({"detail": str(exc), "code": "rate_limited"}, 429, headers={"Retry-After": str(int(exc.retry_after) + 1)})


def store_dir(app):
    return app.state.store_dir


def old_files(data_dir):
    """Single HTML files left in the plugins folder by interface version 1, which MeshFu no longer loads."""
    folder = os.path.join(data_dir, "plugins")
    try:
        return sorted(n for n in os.listdir(folder) if n.lower().endswith((".html", ".htm")) and os.path.isfile(os.path.join(folder, n)))
    except OSError:
        return []


# what the `meshfu` object of a plugin's frame may do (docs/PLUGINS.md), each word from the scopes granted to the plugin
FRAME_MAY = {"nodes": {"nodes:read"}, "location": {"location:read"}, "messages": {"messages:read"}, "packets": {"packets:read"},
             "send": {"messages:send"}, "places": {"places:read"}, "map": {"map:draw"}}


def sidebar(host, who):
    """The plugins, in the shape the page's left bar and plugin panes read (beside the built-in features)."""
    out = []
    for pid, e in sorted(host.entries.items()):
        on = host.enabled(pid)
        if not (on or who["role"] == "admin"):
            continue
        m = e.manifest
        mine = host.granted(pid, who["name"])
        granted = {g.key for g in mine}
        needs = [n for n, keys in FRAME_MAY.items() if keys <= granted]
        # a bundle's label is the project's to give: only an official plugin carries one (anyone can write a manifest)
        bundle = m.get("bundle") if e.trust == "official" and m.get("bundle") in BUNDLES else ""
        out.append({"id": pid, "name": m["name"], "about": m["about"], "icon": m["icon"] or "\U0001f9e9", "enabled": on, "api": 2,
                    "bundle": bundle, "bundle_name": BUNDLES.get(bundle, {}).get("name", ""),
                    "version": e.version, "frame": "frame" in m["kind"], "source": "v2", "needs": needs, "options": m["options"],
                    "values": host.options(pid), "page": bool({"page", "frame"} & set(m["kind"])), "problem": e.reason,
                    "mine": [str(g) for g in mine]})     # the scopes themselves: a frame gets only the radios, channels and precision granted
    return out
