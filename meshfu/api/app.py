"""The web API. Paths, row shapes and event names follow Multimesh's docs/API.md (version 1) wherever they can;
what is new here is marked NEW in docs/API.md of this repository."""
import asyncio, base64, json, logging, os, re, sqlite3, sys, threading, time
from collections import deque
from contextlib import asynccontextmanager
from urllib.parse import urlsplit

from fastapi import Body, Depends, FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from .. import __version__
from ..core.auth import SIMPLE_ROLES, Auth, AuthError, rank
from ..core.hub import Hub
from ..core.radios import Radios
from ..core.secrets import Vault
from ..core.store import DISK_FULL, Store, PREFIX, disk_full
from ..drivers.base import RadioError
from ..drivers.host import DriverHost
from ..services.bridges import Bridges
from ..services.hooks import Hooks
from ..services import netcheck, devices
from ..services.library import Library, key_of
from ..services.location import Location
from ..services.station_id import StationId, StationIdError
from ..services.voice_bridges import VoiceBridges
from ..services.tak import Tak
from ..services.pins import Pins
from ..services.sensors import Sensors
from ..services.regions import MAXZOOM as REGION_MAXZOOM, RegionError, Regions
from ..services.layers import AGENT as LAYERS_AGENT
from ..services.scheduler import Scheduler
from ..services.incidents import Incidents
from ..services.upkeep import Upkeep, CLEARS
from ..services.history import History
from ..services.contact_codes import ContactCodes
from ..services.gateway import Gateway, allowance as gateway_allowance
from . import history_routes, sharing_routes, hearme_routes, simple_access
from .compress import Compress, PageFiles
from .body_limit import BodyLimit
from . import lock_routes
from ..services.plugins import Plugins, PluginError, BUILT
from ..services.dark import Dark
from ..services.takserver import TakServer, TakServerError
from ..services.places import COUNTRY_BOUNDS, DISTRICT_BOUNDS, DIVISIONS, Places
from ..services.variables import Variables
from ..services.layers import Layers, LayerError, CATALOG, TYPES as LAYER_TYPES
from ..services.offline_maps import OfflineMaps
from ..services.backup_schedule import BackupSchedule
from . import offline_routes, backup_routes, voice_bridge_routes
from . import view_routes
from ..services.views import Views
from ..core import backup as install_backup, pictures
from .. import mecp
from ..services import bluetooth, diagnostics
from ..services.sticks import Sticks, load_profile
from ..services.routefiles import gpx, kml, tak_package
from ..plugin_host import web as plugin_web

COOKIE = "mm_session"
SESSION_CHECK_S = 30            # how often an open live socket checks that its session still holds
def csv_cell(v):
    """A cell for a spreadsheet: text a spreadsheet would read as a formula (=, +, -, @, or a tab or return before
    one) gets a leading apostrophe, so it stays text."""
    return "'" + v if isinstance(v, str) and v[:1] in ("=", "+", "-", "@", "\t", "\r") else v


WS_BATCH_MOST = 200
WS_SEND_S = 30           # a page that takes longer than this to take one frame has stopped reading: it is let go            # events sent together to one page at most (it reads them as lines when it asked for batches)
API_LEVEL = 3
PROTOCOLS = {"demo": "Demo"}      # the only radio kind built in; every other comes from a radio plugin


async def body_at_most(request, most, too_big, status=413):
    """A request's body, refused past `most` bytes (by its Content-Length, or as soon as the stream passes it) without
    holding more than that in memory."""
    length = request.headers.get("content-length") or ""
    if length.isdigit() and int(length) > most:
        raise HTTPException(status, too_big)
    buf = bytearray()
    async for chunk in request.stream():
        buf += chunk
        if len(buf) > most:
            raise HTTPException(status, too_big)
    return bytes(buf)


class TempFileResponse(FileResponse):
    """A file sent from disk and removed afterwards, also when the download is abandoned part-way."""

    async def __call__(self, scope, receive, send):
        try:
            await super().__call__(scope, receive, send)
        finally:
            try:
                os.remove(self.path)
            except OSError:
                pass


def create_app(cfg, host_options=None):
    store = Store(cfg.db_path)
    services = netcheck.Services(cfg, store)    # map tiles, route engine, print service: start-up values, or set in the page
    auth = Auth(store, cfg.token)
    views = Views(store)                         # the simple view and the kids' screen (services/views.py)
    hub = Hub()

    def on_packet(radio_id, pkt):
        radios.record(radio_id, pkt)

    answers = deque(maxlen=200)                 # what nodes answered when asked, kept until the server restarts

    def on_event(radio_id, kind, data):
        if kind == "tool" and isinstance(data, dict):
            answers.appendleft(dict(data, radio_id=radio_id))
        if kind == "channels":                  # the host just read a radio's list (with keys); the pages get none of it
            radios.learned(radio_id, host.get(radio_id).channels)
            data = None
        if kind == "alert":                     # a radio's own alert (a weather radio's warning): into MeshFu's list of alerts
            if isinstance(data, dict) and data.get("title"):
                upkeep.alert("radio|%s|%s" % (radio_id, str(data.get("key") or data["title"])[:200]), str(data.get("kind") or "radio")[:24],
                             data.get("level") if data.get("level") in ("info", "attention", "urgent") else "attention",
                             str(data["title"])[:80], str(data.get("text") or "")[:300], radio_id, data.get("node_id"))
            return
        hub.publish(radio_id, kind, data)

    dark = {"on": bool((store.pref("dark") or {}).get("on"))}        # go dark: no radio, no outside request (services/dark.py)
    host = DriverHost(on_packet, on_event, **(host_options or {}))
    radios = Radios(store, host, hub)
    radios.is_dark = lambda: dark["on"]
    vault = Vault(cfg.key_path if cfg.db_path != ":memory:" else ":memory:")
    library = Library(store, vault)
    radios.on_channels.append(library.remember)
    bridges = Bridges(store, radios)
    gateway = Gateway(store, radios)                  # the email and SMS gateway (off until switched on)
    hooks = Hooks(store, hub, vault)
    location = Location(store, radios)
    class PlanService:
        """Saved routes and offline map exports, from the Plan and print plugin's services (empty while it is off)."""
        @staticmethod
        def _call(service, default, **args):
            fn = phost.services.get(("plan", service))
            return fn(**args) if fn and phost.enabled("plan") else default

        def route(self, route_id):
            return self._call("route", None, route_id=route_id)

        def exports(self):
            return self._call("exports", [])

        def export_path(self, name):
            path = self._call("export_path", None, name=name)
            if not path:
                raise ValueError("File not found.")
            return path
    maps = PlanService()
    tak = Tak(cfg, store, radios, location)
    pins = Pins(store, hub, tak)                     # pinned sites (the Pins pane), shown to TAK devices when chosen
    scheduler = Scheduler(store, radios)
    incidents = Incidents(store, radios)
    tak.alerts = incidents                           # an alert raised in a TAK app by a connected device is an incident here
    incidents.tak_stop = tak.stop_alerts
    codes = ContactCodes(store, host, radios, hub)       # contact codes: a link or QR code with a node's key (services/contact_codes.py)
    station_id = StationId(store, radios)
    radios.identify = station_id.text
    radios.licensed = lambda rid: bool(station_id._conf(rid))     # a radio under a license sends only with identification on

    async def loom_endpoint(rid):
        return await radios.proc(rid).call("loom_endpoint", timeout=15)
    voice_bridges = VoiceBridges(store, radios, licensed=radios.licensed, loom=loom_endpoint)   # services/voice_bridges.py
    upkeep = Upkeep(store, radios, cfg.data_dir if cfg.db_path != ":memory:" else "", lambda: dark["on"])
    sensors = Sensors(store, upkeep, lambda rid: (store.radio(rid) or {}).get("protocol") or "")   # the Sensor manager's readings and limits
    history = History(store, hub.publish, me_of=lambda rid: ((host.get(rid).status or {}).get("me") if host.get(rid) else None),
                      here=lambda: location.best, about_of=lambda rid: (host.get(rid).about if host.get(rid) else {}) or {},
                      channel_title=lambda rid, ch: next((c.get("name") or c.get("title") or "" for c in radios.channels(rid) if c.get("index") == ch), ""))
    incidents.options, incidents.blocked = (lambda: upkeep.conf["mecp"]), upkeep.mecp_blocked
    from ..core.lock import Lock, Locked
    lock = store.lock = Lock(store, hub.publish)       # the optional lock on contacts and history (docs/LOCK.md)
    hub.redact = lock.redact
    location.follow_s = lambda: upkeep.conf["follow_min"] * 60
    plugins = Plugins(store)
    # "TAK devices" (the server part of SifuTAK) became a feature with a switch of its own on 2026-12-12. An install
    # that already let TAK devices connect keeps doing so: it starts enabled there, and disabled everywhere else.
    if tak.conf["serve"]["on"] and not plugins.chosen("takdevices"):
        plugins.switch("takdevices", True)
    tak.allowed = lambda: plugins.on("takdevices")
    from ..services import sysstats
    CONTAINER_TOOLS = {"docker": ["docker"], "sudo docker": ["sudo", "-n", "docker"], "podman": ["podman"]}

    def plugin_containers(args, tool, timeout, feed, check):
        """Run the container tool for an official plugin (containers:manage)."""
        import subprocess
        if tool not in CONTAINER_TOOLS:
            raise RuntimeError("Unknown container tool.")
        cmd = CONTAINER_TOOLS[tool] + list(args)
        try:
            p = subprocess.run(cmd, capture_output=True, timeout=timeout, input=feed)
        except FileNotFoundError:
            raise RuntimeError("The container tool (%s) is not installed on this machine." % cmd[0])
        except subprocess.TimeoutExpired:
            raise RuntimeError("The container tool did not answer in %d seconds." % timeout)
        if check and p.returncode != 0:
            err = (p.stderr or p.stdout).decode("utf-8", "replace").strip().splitlines()
            why = err[-1][:200] if err else "error %d" % p.returncode
            if "permission denied" in why.lower() or "a password is required" in why.lower():
                why = "MeshFu is not allowed to use the container tool. Choose another tool, or give the account MeshFu runs as the right to use it."
            raise RuntimeError(why)
        return p.returncode, p.stdout, p.stderr

    async def restart_kinds(kinds):
        """Radios of these kinds start again (a part their plugin needs was just installed)."""
        for r in store.radios():
            p = host.get(r["id"])
            if r["protocol"] in kinds and p is not None and r["enabled"] and not dark["on"]:
                try:
                    await p.stop()
                except Exception:
                    pass
                p.start()

    def plugin_printers():
        """This machine's printers (lpstat), for a plugin (devices:print)."""
        import shutil, subprocess
        if not shutil.which("lpstat"):
            return []
        out = subprocess.run(["lpstat", "-e"], capture_output=True, text=True, timeout=20).stdout
        return [line.strip() for line in out.splitlines() if line.strip()]

    def plugin_print(path, printer, copies):
        """Print a file on one of this machine's printers, for a plugin (devices:print)."""
        import shutil, subprocess
        if not shutil.which("lp"):
            raise RuntimeError("This machine has no printing system (CUPS).")
        if printer not in plugin_printers():
            raise RuntimeError("There is no printer called %s." % printer)
        r = subprocess.run(["lp", "-d", printer, "-n", str(copies), "-o", "fit-to-page", "--", path], capture_output=True, text=True, timeout=60)
        if r.returncode != 0:
            raise RuntimeError((r.stderr or r.stdout or "The printer refused the job.").strip()[:200])
        return (r.stdout or "").strip()

    async def plugin_tile(z, x, y):
        """A tile from the tile server MeshFu is set up with, for a plugin (maps:use)."""
        if not cfg.tiles or not 0 <= z <= 19:
            raise RuntimeError("No map tiles are set up on this server.")
        return await layers.tile("server", z, x, y)

    async def plugin_layer_tile(layer_id, z, x, y):
        """A tile of one of MeshFu's own map layers (Map layers), through its store of tiles so what was viewed or
        downloaded before also works offline, for a plugin (maps:use). A layer a plugin offers is drawn by that plugin."""
        if not 0 <= int(z) <= 20:
            raise RuntimeError("The zoom level must be from 0 to 20.")
        lid = str(layer_id)
        if "." in lid:
            o = phost.overlay(lid)
            if o["tile"] is None:
                raise RuntimeError("That layer has no tiles.")
            return await asyncio.get_running_loop().run_in_executor(None, o["tile"], int(z), int(x), int(y))
        return await layers.tile(lid, int(z), int(x), int(y))

    phost = plugin_web.make_host(store, __version__, cfg)          # interface version 2 (plugin_host/)
    phost.activate_paths()
    host.resolve = phost.driver_spec                            # radio kinds provided by plugins

    def kinds():
        """The radio kinds this server offers: the demo, and those the installed radio plugins provide (switching a kind
        on switches its plugin on too)."""
        out = dict(PROTOCOLS)
        for kind, (pid, name, prefix) in phost.protocols().items():
            out[kind] = name
            PREFIX.setdefault(kind, prefix)
        return out
    places = Places(cfg.data_dir)
    # the one list of variables for every message filled in before it is sent (services/variables.py)
    variables = Variables(node=store.node, message=store.message, radio=store.radio, channels=radios.channels, at=places.at, fix=lambda: location.best,
                          me=lambda rid: ((host.get(rid).status or {}).get("me") if host.get(rid) else None))
    layers = Layers(store, cfg, lambda: dark["on"], lambda: phost.overlay_rows(), seal=vault.seal, unseal=vault.open)
    regions = Regions(layers, LAYERS_AGENT, lambda: dark["on"])     # base maps for an area, cut from the Protomaps planet (services/regions.py)
    offline_maps = OfflineMaps(layers, cfg.data_dir, lambda: dark["on"])        # offline maps in one press (services/offline_maps.py)
    backup_schedule = BackupSchedule(store, cfg, vault, lambda: dark["on"], store.audit)
    sticks = Sticks(store, host, hub, load_profile(cfg.sticks_path), cfg.usb_root)
    pairing = None

    async def before_start(proc):
        if proc.conn.startswith("ble:"):         # BlueZ may still hold the link from the driver that just ended
            await asyncio.get_running_loop().run_in_executor(None, bluetooth.release, proc.conn[4:].split("/")[0])

    host.before_start = before_start

    def radio_options(r):
        try:
            options = json.loads(vault.open(r.get("options")) or "null")
        except Exception:
            return None
        if r.get("protocol") == "reticulum" and isinstance(options, dict):
            # the identity folder is always the one inside the data folder as it is now: the stored path is the one from when the
            # radio was added, and is wrong once the data folder has moved (another machine, or into a container)
            options = dict(options, dir=os.path.join(cfg.data_dir, "reticulum", r["id"]))
        return options

    @asynccontextmanager
    async def lifespan(app):
        nonlocal pairing
        loop = asyncio.get_running_loop()
        hub.loop = loop
        from ..core.watchdog import Watchdog
        app.state.watchdog = Watchdog(loop).start()
        pairing = bluetooth.Pairing(lambda state: loop.call_soon_threadsafe(hub.publish, None, "bluetooth", state))
        try:
            pairing.watch()
        except Exception:
            pass                                 # no Bluetooth on this server
        if not store.pref("kinds_to_plugins"):       # the first start of 0.99: every kind in use (or switched on in 0.98) keeps working
            wanted = {r["protocol"] for r in store.radios()} | set(upkeep.conf.get("protocols_on") or [])
            for kind, (pid, _name, _prefix) in phost.protocols().items():
                if kind in wanted and not phost.enabled(pid):
                    try:
                        phost.enable(pid, who="upgrade")
                    except Exception:
                        logging.getLogger("meshfu").exception("radio plugin %s could not be switched on for the radios that use it", pid)
            store.set_pref("kinds_to_plugins", True)
        if not store.pref("mapfiles_for_layers"):    # map layers read by the Map files plugin since 0.99 keep showing
            if any(r.get("type") in ("geotiff", "gpkg-tiles") for r in (store.pref("layers") or [])) and "mapfiles" in phost.entries and not phost.enabled("mapfiles"):
                try:
                    phost.enable("mapfiles", who="upgrade")
                    await plugin_web.hot_load(app, phost, "mapfiles")
                except Exception:
                    logging.getLogger("meshfu").exception("the Map files plugin could not be switched on for the layers that need it")
            store.set_pref("mapfiles_for_layers", True)
        for r in store.radios():
            p = host.add(r["id"], r["protocol"], r["conn"], radio_options(r))
            if r["enabled"] and not dark["on"] and not upkeep.off(r["protocol"]):        # a server that was dark when it stopped starts dark
                p.start()
        hooks.is_dark = lambda: dark["on"]
        hooks.start()
        offline_maps.kick()                          # an offline map cut off by a restart goes on where it got to
        backup_schedule.start()
        location.start()
        if not dark["on"]:
            await tak.start()
        scheduler.start()
        incidents.start()
        station_id.start()
        voice_bridges.start()
        phost.providers["loop"] = loop
        await plugin_web.start_processes(app)          # plugins that run in their own process
        await phost.run_starts()                       # start hooks of plugins inside MeshFu (not while dark)
        upkeep.start()
        history.start()

        async def tidy_feeds():
            while True:
                try:
                    old = time.time() - 86400
                    for r in store.radios():
                        if r["protocol"] in ("adsb", "ais"):
                            store._run("DELETE FROM positions WHERE radio_id=? AND t<?", (r["id"], old))
                            store._run("DELETE FROM metrics WHERE radio_id=? AND t<?", (r["id"], old))
                            store._run("DELETE FROM nodes WHERE radio_id=? AND last_heard<? AND owned=0 AND nickname IS NULL", (r["id"], old))
                except Exception:
                    pass
                await asyncio.sleep(1800)
        tidy = asyncio.get_running_loop().create_task(tidy_feeds())

        async def lock_idle():
            while True:
                await asyncio.sleep(30)
                try:
                    lock.tick()
                except Exception:
                    logging.getLogger("meshfu").exception("the lock's idle check failed")
        relock = asyncio.get_running_loop().create_task(lock_idle())
        async def keep_pins():
            while True:
                try:
                    pins.keep_on_tak()
                except Exception:
                    logging.getLogger("meshfu").exception("putting the pinned sites to TAK again failed")
                await asyncio.sleep(600)
        pins_task = asyncio.get_running_loop().create_task(keep_pins())

        async def watch_sensors():
            while True:
                await asyncio.sleep(120)
                try:
                    await asyncio.to_thread(sensors.check)
                except Exception:
                    logging.getLogger("meshfu").exception("checking the sensor limits failed")
        sensors_task = asyncio.get_running_loop().create_task(watch_sensors())
        keys_ahead = asyncio.get_running_loop().create_task(radios.collect_keys_forever())     # keys for direct messages, ahead of time (off unless a radio is set to it)
        yield
        relock.cancel()
        keys_ahead.cancel()
        pins_task.cancel()
        sensors_task.cancel()
        tidy.cancel()
        offline_maps.close()
        backup_schedule.close()
        await upkeep.close()
        await history.close()
        await incidents.close()
        await station_id.close()
        await voice_bridges.close()
        await scheduler.close()
        await tak.close()
        try:
            pairing.close()
        except Exception:
            pass
        await location.close()
        await hooks.close()
        await host.close()
        await phost.run_stops()
        await plugin_web.stop_processes(app)
        store.close()

    app = FastAPI(title="meshfu", version=__version__, lifespan=lifespan, docs_url=None, redoc_url=None)
    app.state.scheduler, app.state.incidents = scheduler, incidents
    darkness = Dark(store, host, radios, tak, hub, dark)
    darkness.skip = upkeep.off
    darkness.companions = phost.companions_dark
    takserver = TakServer(store, cfg.data_dir)
    tak.account = takserver
    # "TAK Server" (the connection to an external TAK server) is disabled on a fresh install since 2026-12-12, as every
    # other feature is. An install that has such a server set up, or is connected to one, keeps it enabled.
    if not plugins.chosen("takserver") and (takserver.conf().get("host") or takserver.has_cert() or tak.outside()):
        plugins.switch("takserver", True)
    app.state.store_dir, app.state.location, app.state.maps, app.state.tak, app.state.vault = cfg.data_dir, location, maps, tak, vault
    app.state.places = places
    app.state.pins = pins
    app.state.sensors = sensors
    app.state.regions = regions
    app.state.store, app.state.auth, app.state.host, app.state.hub, app.state.radios, app.state.bridges, app.state.hooks = store, auth, host, hub, radios, bridges, hooks

    @app.exception_handler(RadioError)
    async def radio_error(request, exc):
        # what a radio refused, kept in the log too: a request to a node over the air can fail a minute after it was
        # made, when the page's notice is easy to miss (the text is the radio's own: no keys or message contents)
        logging.getLogger("meshfu").warning("radio refused %s %s: %s", request.method, request.url.path, str(exc)[:300])
        return JSONResponse({"detail": str(exc)}, 409)

    from ..plugin_host.getter import Getter, PluginNeeded, ComponentNeeded
    from ..plugin_host import components as plugin_components
    app.state.plugin_getter = Getter(phost, cfg.data_dir, __version__, lambda: dark["on"])

    def mapfiles_plugin(service, **args):
        """The Map files plugin's readers (GeoTIFF, files of shapes), or a plugin_needed answer."""
        fn = phost.services.get(("mapfiles", service))
        if fn is None or not phost.enabled("mapfiles"):
            raise PluginNeeded("mapfiles", "read GeoTIFF images, GeoPackages, shapefiles and other map files")
        return fn(**args)
    from ..services import mapfiles as _mapfiles
    _mapfiles.PLUGIN = mapfiles_plugin

    @app.exception_handler(ComponentNeeded)
    async def component_needed(request, exc):
        """A part a plugin needs but MeshFu may not ship: the page shows its license and offers Get it."""
        c, e = exc.component, phost.entries.get(exc.plugin)
        return JSONResponse({"detail": "To %s, MeshFu needs %s." % (c.get("why") or "do this", c["name"]), "code": "component_needed", "plugin": exc.plugin,
                             "plugin_name": e.manifest["name"] if e else exc.plugin, "id": c["id"], "name": c["name"], "why": c.get("why") or "",
                             "version": c["version"], "license": c["license"], "license_url": c.get("license_url") or "", "site": c["site"],
                             "file_type": c.get("file_type") or "", "downloadable": bool(c.get("url"))}, 409)

    @app.exception_handler(PluginNeeded)
    async def plugin_needed(request, exc):
        """Something needs a plugin that is missing or turned off. The page shows what the plugin may do and offers to
        install or turn it on in one step (administrators)."""
        e = phost.entries.get(exc.plugin)
        if e and not e.reason:
            m, source = e.manifest, "this server"
            info = {"name": m["name"], "about": m.get("about", ""), "kind": m["kind"], "requires": m["requires"],
                    "optional": [o["scope"] for o in m.get("optional", [])], "trust": e.trust}
        else:
            getter = app.state.plugin_getter
            row = await asyncio.get_running_loop().run_in_executor(None, lambda: getter.catalog(remote=False).get(exc.plugin) or getter.catalog().get(exc.plugin) or {})
            source = "this machine's plugin store" if row and not str(row.get("where", "")).startswith("http") else "the MeshFu project on GitHub" if row else ""
            info = {"name": row.get("name") or exc.plugin.replace("-", " ").capitalize(), "about": row.get("about", ""), "kind": row.get("kind", []),
                    "requires": row.get("requires", []), "optional": row.get("optional", []), "trust": "official" if row else "", "bytes": row.get("bytes")}
        return JSONResponse(dict(info, detail="To %s, MeshFu needs the %s plugin." % (exc.why, info["name"]), code="plugin_needed", plugin=exc.plugin, why=exc.why,
                                 installed=bool(e and not e.reason), available=bool(e and not e.reason) or bool(source), source=source,
                                 mode=plugin_web.mode(store)), 409)

    from ..plugin_host.scopes import CompanionError

    @app.exception_handler(CompanionError)
    async def companion_failed(request, exc):
        """A plugin's companion container did not answer usably: said plainly, not as a server error."""
        return JSONResponse({"detail": str(exc), "code": "companion"}, 504 if "timed out" in str(exc) else 502)

    @app.exception_handler(OverflowError)
    async def out_of_range(request, exc):
        """A number too large for the database or the clock (an id or a count of days typed or sent by anyone): the
        request is wrong, not the server."""
        return JSONResponse({"detail": "A number in the request is out of range."}, 400)

    full_said = {"t": 0.0}

    async def no_room(request, exc):
        """A write refused because the disk is full: said plainly (507), once a minute in the log, and the connection
        kept (a server error would close it, and the next request on it would go unanswered). Reading goes on working,
        and writing works again by itself once there is space. Any other database or file error stays a server error."""
        if not disk_full(exc):
            raise exc
        if time.time() - full_said["t"] > 60:
            full_said["t"] = time.time()
            logging.getLogger("meshfu").error("the disk is full: %s %s refused (%s)", request.method, request.url.path, exc)
        return JSONResponse({"detail": DISK_FULL, "code": "disk_full"}, 507)
    app.add_exception_handler(sqlite3.OperationalError, no_room)
    app.add_exception_handler(OSError, no_room)

    @app.exception_handler(AuthError)
    async def auth_error(request, exc):
        return JSONResponse({"detail": str(exc)}, 400)

    @app.exception_handler(Locked)
    async def locked(request, exc):
        return JSONResponse({"detail": str(exc), "code": "locked", "what": exc.what}, 423)

    USES = re.compile(r"^/api/(people|history|search|inbox|radios/[^/]+/(messages|conversations))")
    # what a page or another server sends by itself (a shared position, a read mark, a backup push, signing in): not use
    AUTOMATIC = re.compile(r"^/api/(location/offer|simple/seen|backups/receive|login|logout|setup)$")

    @app.middleware("http")
    async def safe_headers(request: Request, call_next):
        """Two headers on every answer that cannot get in anyone's way: no guessing of a file's type from its contents,
        and no address of a MeshFu page sent to another site. (Framing is left allowed: dashboards show MeshFu in a frame.)"""
        resp = await call_next(request)
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("Referrer-Policy", "same-origin")
        return resp

    @app.middleware("http")
    async def lock_use(request: Request, call_next):
        """Someone using MeshFu's page keeps the lock open until the idle time (reading or changing, not a page left open).
        Counted only for an answered request from a signed-in account, so a stranger's refused requests do not count."""
        resp = await call_next(request)
        path = request.url.path
        if (lock.on and not lock.locked and resp.status_code < 400 and path.startswith("/api/") and (request.method != "GET" or USES.match(path))
                and not AUTOMATIC.match(path)):
            try:
                signed_in = bool(auth.who(token_of(request)))
            except Exception:                    # a token the sign-in check cannot read is no sign-in
                signed_in = False
            if signed_in:
                lock.used()
        return resp

    # ---- who is asking
    def token_of(conn):
        a = conn.headers.get("authorization", "")
        t = a[7:] if a.startswith("Bearer ") else conn.cookies.get(COOKIE)
        return t if t and t.isascii() else None      # MeshFu's tokens are ASCII; another one would make the comparison raise (500)

    def same_site(conn):
        origin = conn.headers.get("origin")
        return not origin or urlsplit(origin).netloc == conn.headers.get("host")

    def need(role):
        def dep(request: Request):
            if not same_site(request):
                raise HTTPException(403, "This request came from another website.")
            who = auth.who(token_of(request))
            if not who:
                raise HTTPException(401, "Not signed in.")
            if who["role"] in SIMPLE_ROLES:            # adult and kid: only on a route api/simple_access.py opens for them
                if role in ("viewer", "simple") and simple_access.opened(who["role"], request.method, request.url.path, simple_checks):
                    return who
                raise HTTPException(403, simple_access.REFUSED % simple_access.WHERE[who["role"]])
            if role == "simple":
                raise HTTPException(403, "Only simple view and kids' screen accounts can use this.")
            if rank(who["role"]) < rank(role):
                raise HTTPException(403, "This requires the %s role. You are signed in as %s." % (role, who["role"]))
            return who
        return dep

    viewer, operator, admin = Depends(need("viewer")), Depends(need("operator")), Depends(need("admin"))
    need_simple = Depends(need("simple"))
    # a base map's tiles are open to the simplified levels; an overlay's are not
    simple_checks = {"base_layer": lambda hit: any(l["id"] == hit.group("layer") and l.get("role") == "base" for l in layers.list(False))}

    def radio_or_404(radio_id):
        r = store.radio(radio_id)
        if not r:
            raise HTTPException(404, "Radio not found.")
        return r

    def radio_view(r):
        p = host.get(r["id"])
        r = {k: v for k, v in r.items() if k != "options"}       # a driver's options can hold a password
        heard = store._one("SELECT MAX(t) AS t FROM packets WHERE radio_id=? AND dir='rx'", (r["id"],))["t"]
        return dict(r, status=p.status if p else None, about=p.about if p else {}, restarts=p.restarts if p else 0, channels=radios.channels(r["id"]),
                    link=radio_link(r["protocol"], r["conn"]), last_heard=heard)

    def radio_link(protocol, conn):
        """How a radio is reached, in words, so that "connected" is not taken for more than it means: {how, note}."""
        c = str(conn or "")
        if protocol == "reticulum":
            if c.startswith("loom:http"):
                return {"how": "MeshFu Loom running elsewhere", "note": "Connected means that Loom answers. Which of its interfaces are up is on its page."}
            return {"how": "MeshFu Loom run by this server", "note": "Connected means this server's Reticulum node is running. Which of its interfaces "
                    "(local network, public hubs, a RadioHead, LoRa) are up is on the radio's node page."}
        if protocol == "meshtastic-mqtt":
            return {"how": "MQTT broker", "note": "Connected means the broker answers. No radio is involved on this side."}
        if protocol == "aprs":
            return {"how": "APRS internet service" if c.startswith("aprs:is:") else "radio modem over the network", "note": "" if not c.startswith("aprs:is:") else "Connected means the internet service answers. No radio is involved on this side."}
        if protocol in ("adsb", "ais") and ":online:" in c:
            svc = next((s for s in kind_spec(protocol).get("services") or [] if s["id"] == c.split(":online:", 1)[1]), None)
            if svc:
                return {"how": "online service: " + svc["name"], "note": (svc.get("credit", "") + " Connected means the service answers. Nothing is "
                        "received over the air here; the service is told the home base's area (rounded), not its exact position.").strip()}
        if protocol in ("rtl433", "same") and c.split(":")[1:2] == ["sdr"]:
            return {"how": "SDR receiver on this server", "note": "Connected means MeshFu runs %s and it has opened the receiver. It does not mean anything is being heard." % (
                "rtl_433" if protocol == "rtl433" else "rtl_fm and multimon-ng")}
        if protocol in ("meshcom", "lora-sdr", "adsb", "ais", "rtl433", "same"):
            return {"how": "feed from a receiver or decoder", "note": "Connected means MeshFu is listening for the feed. It does not mean anything is arriving."}
        if protocol == "sms":
            return {"how": "cellular modem", "note": ""}
        if protocol == "iridium":
            return {"how": "satellite modem on a serial port", "note": ""}
        if protocol == "demo":
            return {"how": "simulated radio", "note": ""}
        how = "Bluetooth" if c.startswith("ble:") else "network" if c.startswith("tcp:") else "USB"
        return {"how": how, "note": "Connected over the network to the program that holds the radio. If that program has lost its radio, this can still say connected." if how == "network" else ""}

    # ---- signing in (NEW: accounts, levels, break glass)
    def text_of(body, key):
        """A value that must be words: another JSON type counts as empty, so the sign-in checks answer in words, not 500."""
        v = body.get(key)
        return v if v is None or isinstance(v, str) else ""

    @app.get("/api/config")
    def config():
        """The server's version, API level, page build and the radio kinds on offer. No sign-in."""
        return {"version": __version__, "build": page_build(), "api": API_LEVEL, "protocols": {k: v for k, v in kinds().items() if k != "demo" or cfg.demo},
                "setup": not auth.has_accounts(), "password": True, "tiles": "/api/layers/server/{z}/{x}/{y}" if cfg.tiles else "", "tiles_attribution": cfg.tiles_attribution}

    @app.post("/api/setup")
    def setup(request: Request, body: dict = Body(...)):
        """Make the first administrator. Works once, while there is no account."""
        if auth.has_accounts():
            raise HTTPException(403, "This server is already set up.")
        if not same_site(request):
            raise HTTPException(403, "This request came from another website.")
        auth.add_account(text_of(body, "name"), "admin", text_of(body, "password"))
        return {"ok": True}

    @app.post("/api/login")
    def login(request: Request, body: dict = Body(...)):
        """Sign in with {name, password} (or a one-time emergency code as {code}); sets the session cookie."""
        if not same_site(request):
            raise HTTPException(403, "This request came from another website.")
        try:
            where = request.client.host if request.client else "?"
            token = auth.glass_redeem(str(body["code"]), where) if body.get("code") else auth.login(text_of(body, "name"), text_of(body, "password"), address=where)
        except AuthError as e:
            raise HTTPException(401, str(e))
        who = auth.who(token)
        resp = JSONResponse(who)
        resp.set_cookie(COOKIE, token, httponly=True, samesite="strict", secure=request.url.scheme == "https",
                        max_age=int(who["expires"] - time.time()))
        return resp

    @app.post("/api/logout")
    def logout(request: Request):
        """End this session."""
        auth.logout(token_of(request))
        resp = JSONResponse({"ok": True})
        resp.delete_cookie(COOKIE)
        return resp

    @app.get("/api/me")
    def me(who=viewer):
        """The signed-in account: name, role, how the session ends, and its view (full, simple or the kids' screen)."""
        return dict(who, glass_unreviewed=(store.pref("glass_unreviewed") or 0) if who["role"] == "admin" else None,
                    view=simple_access.forced_view(who["role"]) or views.of(who["name"]))

    @app.get("/api/accounts")
    def accounts(who=admin):
        """Every account and its role."""
        return auth.accounts()

    @app.post("/api/accounts")
    def account_add(body: dict = Body(...), who=admin):
        """Make an account: {name, role, password}."""
        auth.add_account(text_of(body, "name"), text_of(body, "role"), text_of(body, "password"), by=who["name"])
        return auth.accounts()

    @app.patch("/api/accounts/{account_id}")
    def account_edit(account_id: int, body: dict = Body(...), who=admin):
        """Change an account's role or password, or disable it."""
        auth.edit_account(account_id, who["name"], role=text_of(body, "role"), password=text_of(body, "password"), disabled=body.get("disabled"))
        return auth.accounts()

    @app.get("/api/audit")
    def audit(who=admin):
        """The activity log: who did what, newest first."""
        return store.audit_list()

    @app.post("/api/audit/glass-reviewed")
    def glass_reviewed(who=admin):
        """Mark the break-glass sign-ins as reviewed."""
        auth.glass_reviewed(who["name"])
        return {"ok": True}

    # ---- radios
    @app.get("/api/radios")
    def radios_list(who=viewer):
        """Every radio: its kind, connection, state, how it is linked, when it last heard anything, and what it can do."""
        return [radio_view(r) for r in store.radios()]

    @app.post("/api/radios")
    async def radio_add(body: dict = Body(...), who=admin):
        """Add a radio: {protocol, conn, label, options}."""
        return add_radio_checked(body, who["name"])

    async def plugin_radio_add(body, by):
        """A plugin with radios:configure adds a radio (a companion container's stick, say): the same checks as an
        administrator's; a radio with the same kind and connection is not added twice."""
        for r in store.radios():
            if r["protocol"] == body.get("protocol") and (r.get("conn") or "").strip() == (body.get("conn") or "").strip():
                return radio_view(r)
        try:
            r = add_radio_checked(body, by)
        except HTTPException as e:
            raise ValueError(e.detail)
        # the label a plugin gives is a placeholder: it follows the node's own name until a person renames the radio
        store.set_pref("radio_label_auto", sorted(set(store.pref("radio_label_auto") or []) | {r["id"]}))
        return r
    phost.providers["radio_add"] = plugin_radio_add

    radio_add_mu = threading.Lock()

    def add_radio_checked(body, by):
        protocol, conn = body.get("protocol"), (body.get("conn") or "").strip()
        if protocol not in kinds() or (protocol == "demo" and not cfg.demo):
            raise HTTPException(400, "Unknown radio type.")
        if upkeep.off(protocol):
            raise HTTPException(409, "This kind of radio is not enabled yet. Enable it first under Settings, Server, Radio types.")
        if not conn:
            raise HTTPException(400, "Enter the radio's connection.")
        options = body.get("options") if isinstance(body.get("options"), dict) else None
        if protocol in ("meshtastic-mqtt", "lora-sdr") and options:        # channels may name library entries in place of keys
            if not isinstance(options.get("channels") or [], list) or not all(isinstance(c, dict) for c in options.get("channels") or []):
                raise HTTPException(400, "The channels must be a list of channels.")
            for c in options.get("channels") or []:   # checked before the radio is stored, so a refusal leaves no radio behind
                if c.get("lib_id") is not None:
                    row = library.get(c.pop("lib_id"))
                    if not row:
                        raise HTTPException(404, "That key library entry no longer exists.")
                    c["name"], c["key_b64"] = c.get("name") or row["name"], row["key_b64"]
        with radio_add_mu:                       # the check and the adding as one: a radio added twice at once is added once
            for had in store.radios():
                # the same kind, connection and settings is the same radio: a second one would start a second driver
                # on it (two programs on one serial port or one account fight; a double click would add two)
                if had["protocol"] == protocol and (had.get("conn") or "").strip() == conn and (radio_options(had) or None) == (options or None):
                    raise HTTPException(409, "This radio is already here: %s (%s)." % (had.get("label") or had["id"], had["id"]))
            r = store.add_radio(protocol, conn, body.get("label"))
        store.audit(by, "radio added", "%s %s" % (r["id"], conn))
        if protocol == "reticulum":              # each Reticulum radio keeps its identity in its own private folder
            options = dict(options or {}, dir=os.path.join(cfg.data_dir, "reticulum", r["id"]), name=(options or {}).get("name") or body.get("label") or "MeshFu")
        if options:
            store._run("UPDATE radios SET options=? WHERE id=?", (vault.seal(json.dumps(options)), r["id"]))
        p = host.add(r["id"], protocol, conn, options)
        if not dark["on"]:                       # added while dark: it connects when MeshFu goes live, like the others
            p.start()
        hub.publish(None, "radios", None)
        return radio_view(r)

    @app.patch("/api/radios/{radio_id}")
    def radio_edit(radio_id: str, body: dict = Body(...), who=admin):
        """Change how a radio shows: its name (label), its color, and the second words beside the name on the top bar
        (bar: "kind" for the kind of network, "channel" for its first channel's name, "none", or words of your own)."""
        radio_or_404(radio_id)
        if "label" in body and not str(body["label"] or "").strip():
            raise HTTPException(400, "A radio needs a name.")
        if body.get("color") and not re.fullmatch(r"#[0-9a-fA-F]{6}", str(body["color"])):
            raise HTTPException(400, "Enter the color as #rrggbb.")
        fields = {k: (str(body[k]).strip()[:60] if k == "label" else body[k]) for k in ("label", "color") if k in body}
        if "label" in fields and radio_id in (store.pref("radio_label_auto") or []):        # a person named it: keep that
            store.set_pref("radio_label_auto", [x for x in store.pref("radio_label_auto") if x != radio_id])
        if "bar" in body:
            fields["bar"] = (str(body["bar"] or "").strip()[:40] or None) if body["bar"] is not None else None
        r = store.update_radio(radio_id, **fields)
        hub.publish(None, "radios", None)
        return radio_view(r)

    @app.delete("/api/radios/{radio_id}")
    async def radio_remove(radio_id: str, who=admin):
        """Remove a radio and everything stored for it (nodes, messages, positions). The radio itself is not changed."""
        radio_or_404(radio_id)
        r = store.radio(radio_id)
        await host.remove(radio_id)
        store.remove_radio(radio_id)
        if radio_id in (store.pref("radio_label_auto") or []):
            store.set_pref("radio_label_auto", [x for x in store.pref("radio_label_auto") if x != radio_id])
        if r["conn"].startswith("ble:"):         # so it can be added again from scratch
            try:
                await asyncio.get_running_loop().run_in_executor(None, bluetooth.forget, r["conn"][4:].split("/")[0])
            except Exception:
                pass
        store.audit(who["name"], "radio removed", radio_id)
        hub.publish(None, "radios", None)
        return {"ok": True}

    @app.post("/api/radios/{radio_id}/connect")
    async def radio_connect(radio_id: str, who=operator):
        """Connect a radio that was disconnected."""
        r = radio_or_404(radio_id)
        if dark["on"]:
            raise HTTPException(409, "MeshFu is dark. Go live to connect radios.")
        if upkeep.off(r["protocol"]):
            raise HTTPException(409, "This kind of radio is not enabled. An administrator enables it under Settings, Server, Radio types.")
        if r.get("stick") and sticks.enabled:    # a transceiver is first put on this radio's protocol
            await sticks.assign(r["stick"], r["protocol"])
            return {"ok": True}
        store.update_radio(radio_id, enabled=1)
        (host.get(radio_id) or host.add(radio_id, r["protocol"], r["conn"], radio_options(r))).start()    # a radio with no driver process yet gets one
        return {"ok": True}

    @app.post("/api/radios/{radio_id}/disconnect")
    async def radio_disconnect(radio_id: str, who=operator):
        """Disconnect a radio for everyone until it is connected again."""
        radio_or_404(radio_id)
        store.update_radio(radio_id, enabled=0)
        if host.get(radio_id):
            await host.get(radio_id).stop()
        return {"ok": True}

    @app.get("/api/radios/{radio_id}/channels")
    async def channels(radio_id: str, who=admin):
        """Every slot, WITH keys."""
        radio_or_404(radio_id)
        return await radios.channels_fresh(radio_id, keys=True)

    def wanted_key(body, lengths):
        """The key a request asks for: one from the library, a new random one, or one given as base64."""
        if body.get("lib_id") is not None:
            row = library.get(body["lib_id"])
            if not row:
                raise HTTPException(404, "That key library entry no longer exists.")
            return row["key_b64"], row["name"]
        if body.get("generate"):
            import base64, os
            if int(body["generate"]) not in lengths:
                raise HTTPException(400, "A new key for this radio must be %s bytes." % " or ".join(str(n) for n in lengths if n > 1))
            return base64.b64encode(os.urandom(int(body["generate"]))).decode(), None
        if "key_b64" in body:
            key_of(body["key_b64"])
            return body["key_b64"], None
        raise HTTPException(400, "Provide a key, generate a new one, or choose one from the key library.")

    @app.put("/api/radios/{radio_id}/channels/{slot}")
    async def channel_write(radio_id: str, slot: int, body: dict = Body(...), who=admin):
        """Write a channel into a radio: name, key, role."""
        radio_or_404(radio_id)
        key_b64, lib_name = wanted_key(body, radios.proc(radio_id).about.get("key_lengths") or (16,))
        name = body["name"] if "name" in body else (lib_name or "")
        rows = await radios.set_channel(radio_id, slot, name, key_b64, body.get("precision"))
        store.audit(who["name"], "channel saved", "%s slot %d" % (radio_id, slot))
        return rows

    @app.put("/api/radios/{radio_id}/channels/{slot}/precision")
    async def channel_precision(radio_id: str, slot: int, body: dict = Body(...), who=admin):
        """How exactly this radio shares its position on one channel (0 = not at all, 32 = exact). The channel's name and key stay as they are."""
        radio_or_404(radio_id)
        try:
            precision = int(body.get("precision"))
        except (TypeError, ValueError):
            raise HTTPException(400, "Give the precision as a number from 0 to 32.")
        rows = await radios.channels_fresh(radio_id, keys=True)
        row = next((c for c in rows if c["index"] == slot and c.get("used")), None)
        if not row:
            raise HTTPException(404, "That channel slot is empty.")
        if row.get("precision") is None:
            raise HTTPException(400, "This type of radio has no per-channel position setting.")
        out = await radios.set_channel(radio_id, slot, row["name"], row["key_b64"], precision)
        store.audit(who["name"], "position sharing changed", "%s slot %d: precision %d" % (radio_id, slot, precision))
        return [{k: c.get(k) for k in ("index", "name", "title", "private", "precision")} for c in out if c.get("used")]

    @app.delete("/api/radios/{radio_id}/channels/{slot}")
    async def channel_remove(radio_id: str, slot: int, messages: int = 0, who=admin):
        """Remove a channel from a radio."""
        radio_or_404(radio_id)
        rows = await radios.clear_channel(radio_id, slot, bool(messages))
        store.audit(who["name"], "channel removed", "%s slot %d" % (radio_id, slot))
        return rows

    @app.get("/api/radios/{radio_id}/channels/{slot}/members")
    def channel_members(radio_id: str, slot: int, who=viewer):
        """The nodes heard on one of a radio's channels."""
        return store.channel_members(radio_id, slot)

    @app.get("/api/radios/{radio_id}/channels/{slot}/positions")
    def channel_positions(radio_id: str, slot: int, who=viewer):
        """The last known positions of the nodes on one of a radio's channels."""
        return store.channel_positions(radio_id, slot)

    @app.get("/api/radios/{radio_id}/nodes/{node_id}/positions/by-channel")
    def node_channel_positions(radio_id: str, node_id: str, who=viewer):
        """A node's latest position on each channel it gave one, newest first, each with the precision it was given
        at (bits: 32 exact, fewer is rounded to a grid cell; none when not said), so the map can say where each came from."""
        return store.node_channel_positions(radio_id, node_id)

    # ---- the MeshFu channel (services/meshfu_channel.py): its published key and the phone apps' links
    @app.get("/api/meshfu-channel")
    def meshfu_channel(who=viewer):
        """The public MeshFu channel: its key (hex and base64), and for Meshtastic ("MeshFu", slots 1 to 7) and MeshCore
        ("#meshfu") the name, the app's add-channel link and its QR code."""
        from ..services import meshfu_channel as MC
        return MC.info()

    # ---- the key library
    @app.get("/api/library")
    def library_list(who=admin):
        """The channel keys kept in the key library."""
        return library.list()

    @app.post("/api/library")
    def library_add(body: dict = Body(...), who=admin):
        """Keep a channel key in the library: {name, key_b64, notes}."""
        library.add(body.get("name"), body.get("key_b64"), body.get("notes") or "")
        return library.list()

    @app.get("/api/library/{lib_id}/share")
    def library_share(lib_id: int, who=admin):
        """One kept key as a link and QR code to share."""
        out = library.share(lib_id)
        if out is None:
            raise HTTPException(404, "Key library entry not found.")
        store.audit(who["name"], "channel key shown as QR code", out["name"])
        return out

    @app.delete("/api/library/{lib_id}")
    def library_remove(lib_id: int, who=admin):
        """Remove a key from the library."""
        library.remove(lib_id)
        return {"ok": True}

    # ---- across networks
    @app.get("/api/bridges")
    def bridges_list(who=viewer):
        """The message bridges between radios and channels."""
        return bridges.list()

    @app.post("/api/bridges")
    async def bridge_add(body: dict = Body(...), who=admin):
        """Bridge two channels: {a, b, name, per_minute}."""
        b = await bridges.add(body.get("a"), body.get("b"), body.get("name") or "", body.get("per_minute") or 6)
        store.audit(who["name"], "bridge added", "%s <-> %s" % (b["ends"][0]["radio"], b["ends"][1]["radio"]))
        return b

    @app.patch("/api/bridges/{bridge_id}")
    def bridge_edit(bridge_id: int, body: dict = Body(...), who=admin):
        """Change a bridge's settings."""
        return bridges.update(bridge_id, body)

    @app.delete("/api/bridges/{bridge_id}")
    def bridge_remove(bridge_id: int, who=admin):
        """Remove a bridge."""
        bridges.remove(bridge_id)
        return {"ok": True}

    from ..services import contacts as C

    def people_view():
        """Contacts with the networks each is on (from linked nodes and the details kept)."""
        titles = kinds()
        out = store.people()
        for p in out:
            p["networks"] = C.networks(p, titles)
            p["gateway"] = gateway_allowance(p)
        return out

    def details_of(body):
        try:
            d = C.details(body)
            if "prefer" in body:
                pr = C.prefer_of(body["prefer"])
                d["prefer"] = json.dumps(pr) if pr else None
            if "pending" in body:                          # nodes not heard yet: only ones already kept may stay (removing one)
                d["pending"] = [r for r in body["pending"] or [] if isinstance(r, dict) and C.NODE.match("%s:%s" % (r.get("protocol"), r.get("node_id")))]
            return d
        except C.ContactError as e:
            raise HTTPException(400, str(e))

    @app.get("/api/people")
    def people(who=viewer):
        """The people, with their nodes and ways to reach them."""
        return people_view()

    @app.post("/api/people")
    def person_add(body: dict = Body(...), who=operator):
        """Add a person: {name, nodes, notes and the other details}."""
        if not (body.get("name") or "").strip():
            raise HTTPException(400, "Enter a name for the person.")
        extra = details_of(body)
        notes = (body.get("notes") or "").strip()[:2000]
        store.add_person(body["name"].strip()[:60], body.get("nodes") or (), **extra, **({"notes": notes} if notes else {}))
        hub.publish(None, "people", None)
        return people_view()

    def ways_to(person_id):
        """A person's ways on every radio, best first: the one they prefer if it can be used now, then the ones on
        connected radios heard most recently, then the rest. Besides linked nodes, a phone number is a way through an SMS
        modem, a call sign through an APRS radio that may send, and a Reticulum address through a Reticulum radio."""
        person = store.person(person_id)
        if not person:
            raise HTTPException(404, "Person not found.")
        prefer = json.loads(person.get("prefer") or "null") or {}
        out = []

        def add(radio_id, node_id, name, kind, last_heard=None, hops=None):
            p = host.get(radio_id)
            r = store.radio(radio_id)
            connected = bool(p and p.status.get("state") == "connected")
            direct = bool(p and "direct" in (p.about.get("capabilities") or ()))
            out.append({"radio": radio_id, "radio_label": (r or {}).get("label") or radio_id, "protocol": (r or {}).get("protocol") or (p.about.get("protocol") if p else ""),
                        "node_id": node_id, "name": name, "kind": kind, "last_heard": last_heard, "hops": hops, "connected": connected, "can_send": connected and direct,
                        "preferred": (prefer.get("radio") == radio_id and prefer.get("node_id") == node_id)
                        or any(prefer.get(k) == node_id and kind == w for k, w in (("phone", "phone"), ("call", "callsign"), ("lxmf", "reticulum")))})
        for w in store.ways(person_id):
            add(w["radio_id"], w["node_id"], w["nickname"] or w["long_name"], "node", w["last_heard"], w["hops"])
        by_kind = {}
        for r in store.radios():
            by_kind.setdefault(r["protocol"], []).append(r["id"])
        for ph in person["phones"]:
            for rid in by_kind.get("sms", []):
                add(rid, ph["number"], "%s (%s)" % (ph["number"], ph["label"]), "phone")
        for call in person["calls"]:
            for rid in by_kind.get("aprs", []):
                add(rid, call, call, "callsign")
        for a in person["lxmf"]:
            for rid in by_kind.get("reticulum", []):
                add(rid, a, a[:8] + "…", "reticulum")
        out.sort(key=lambda w: (not w["can_send"], not w["preferred"], -(w["last_heard"] or 0)))
        return person, out

    @app.get("/api/people/{person_id}/ways")
    def person_ways(person_id: int, who=viewer):
        """How a person can be reached, best first (see "reach a person"), and the ways this server cannot use itself
        (email, a phone number with no SMS modem here) to show."""
        person, ways = ways_to(person_id)
        return {"ways": ways, "emails": person["emails"], "phones": person["phones"], "prefer": json.loads(person.get("prefer") or "null")}

    @app.post("/api/people/{person_id}/send")
    async def person_send(person_id: int, body: dict = Body(...), who=operator):
        """Send to a person by the best way, or by the one given ({"radio", "node_id"}); says which way it used."""
        text = (body.get("text") or "").strip()
        if not text:
            raise HTTPException(400, "Nothing to send.")
        person, ways = ways_to(person_id)
        if body.get("radio"):
            ways = [w for w in ways if w["radio"] == body["radio"] and w["node_id"] == body.get("node_id")]
            if not ways:
                raise HTTPException(400, "That is not a way to reach %s." % person["name"])
        way = next((w for w in ways if w["can_send"]), None)
        if not way:
            raise HTTPException(409, "%s cannot be reached now: none of their ways goes through a radio connected here." % person["name"])
        try:
            msg = await radios.send_text(way["radio"], text, peer=way["node_id"])
        except RadioError as e:
            raise HTTPException(400, str(e))
        return {"way": way, "message": msg, "others": [w for w in ways if w is not way and w["can_send"]]}

    @app.patch("/api/people/{person_id}")
    def person_edit(person_id: int, body: dict = Body(...), who=operator):
        """Change a person's details or nodes."""
        if not store.person(person_id):
            raise HTTPException(404, "Person not found.")
        fields = {k: body[k] for k in ("name", "color", "notes") if k in body}
        if "name" in fields and not str(fields["name"] or "").strip():
            raise HTTPException(400, "Enter a name for the person.")
        fields.update(details_of(body))
        store.edit_person(person_id, **fields)
        store.link_person(person_id, body.get("add"), body.get("remove"))
        hub.publish(None, "people", None)
        return people_view()

    @app.delete("/api/people/{person_id}")
    def person_remove(person_id: int, who=operator):
        """Remove a person; their nodes stay."""
        store.remove_person(person_id)
        hub.publish(None, "people", None)
        return {"ok": True}

    # ---- contacts in and out (services/contacts.py): vCard and CSV, the CSV template, an import previewed first
    @app.post("/api/people/import")
    def people_import(body: dict = Body(...), who=operator):
        """{format: "vcf" | "csv", text, apply, skip: [row, ...]}. Without apply: what would happen, row by row (new,
        update with what it adds, skip with the reason). With apply: done, except the rows in skip; only adds."""
        try:
            rows = C.parse(str(body.get("format") or ""), str(body.get("text") or ""))
        except C.ContactError as e:
            raise HTTPException(400, str(e))
        planned = C.plan(rows, store.people())
        if not body.get("apply"):
            return {"rows": [C.view(x) for x in planned]}
        skip = {int(x) for x in body.get("skip") or [] if str(x).lstrip("-").isdigit()}
        done = {"new": 0, "update": 0, "skip": 0}
        for item in planned:
            if item["action"] == "skip" or item["row"] in skip:
                done["skip"] += 1
                continue
            d = item["data"]
            if item["action"] == "new":
                pid = store.add_person(d["name"])
                cur = {"phones": [], "emails": [], "calls": [], "lxmf": [], "pending": [], "notes": ""}
            else:
                pid = item["id"]
                cur = store.person(pid)
            add = item["adds"]
            fields = {k: (cur.get(k) or []) + add[k] for k in ("phones", "emails", "calls", "lxmf") if add.get(k)}
            if add.get("notes"):
                fields["notes"] = ((cur.get("notes") or "") + "\n" + add["notes"]).strip()
            pending = list(cur.get("pending") or [])
            for ref in add.get("nodes") or []:
                if ref not in pending:
                    pending.append(ref)
            if pending != (cur.get("pending") or []):
                fields["pending"] = pending[:C.LIMITS["pending"]]
            pr = (d.get("preferred") or "").strip()
            if pr and item["action"] == "new":           # a new contact's preferred email or phone; a node is chosen once it is linked
                if C.clean_email(pr):
                    fields["prefer"] = json.dumps({"email": C.clean_email(pr)})
                elif C.clean_lxmf(pr):
                    fields["prefer"] = json.dumps({"lxmf": C.clean_lxmf(pr)})
                elif C.clean_call(pr):
                    fields["prefer"] = json.dumps({"call": C.clean_call(pr)})
                elif ":" not in pr and C.clean_phone(pr):
                    fields["prefer"] = json.dumps({"phone": C.clean_phone(pr)})
            store.edit_person(pid, **fields)
            done[item["action"]] += 1
        store.link_pending()
        store.audit(who["name"], "contacts imported", "%d new, %d updated, %d skipped" % (done["new"], done["update"], done["skip"]))
        hub.publish(None, "people", None)
        return {"done": done, "people": people_view()}

    @app.get("/api/people/export")
    def people_export(format: str = "vcf", ids: str = "", who=operator):
        """All contacts, or those in ids (1,2,3), as vCards (.vcf) or CSV in MeshFu's columns."""
        lock.need("export")
        want = {int(x) for x in ids.split(",") if x.strip().isascii() and x.strip().isdigit()}
        rows = [p for p in store.people() if not want or p["id"] in want]
        if format == "csv":
            return Response(C.to_csv(rows), media_type="text/csv; charset=utf-8", headers={"Content-Disposition": 'attachment; filename="meshfu-contacts.csv"'})
        return Response(C.to_vcards(rows), media_type="text/vcard; charset=utf-8", headers={"Content-Disposition": 'attachment; filename="meshfu-contacts.vcf"'})

    @app.get("/api/people/template")
    def people_template(who=viewer):
        """The CSV columns MeshFu reads, with one example row: a starting point for a list made in a spreadsheet."""
        return Response(C.template_csv(), media_type="text/csv; charset=utf-8", headers={"Content-Disposition": 'attachment; filename="meshfu-contacts-template.csv"'})

    # ---- where the server is
    @app.get("/api/location")
    def location_get(who=viewer):
        """This server's position and where it comes from (GPS, a radio, or set by hand)."""
        return location.view()

    tz_cache = {}

    @app.get("/api/timezone")
    def timezone_here(who=viewer):
        """The time zone at the server's position, looked up in a table kept on this machine (nothing is asked online)."""
        fix = location.best
        if not fix:
            return {"zone": None, "why": "The server has no position."}
        key = (round(fix["lat"], 1), round(fix["lon"], 1))
        if key not in tz_cache:
            try:
                from timezonefinder import TimezoneFinder
                tz_cache.setdefault("_finder", TimezoneFinder())
                tz_cache[key] = tz_cache["_finder"].timezone_at(lat=fix["lat"], lng=fix["lon"])
            except ImportError:
                return {"zone": None, "why": "The time zone table (timezonefinder) is not installed on this server."}
        return {"zone": tz_cache[key], "why": ""}

    @app.put("/api/location")
    async def location_put(body: dict = Body(...), who=admin):
        """Set a fixed place ({lat, lon, alt, name}, or {fixed: null} to clear it), the order of the sources, or a source's settings."""
        try:
            location.configure(body)
        except ValueError as e:
            raise HTTPException(400, str(e))
        store.audit(who["name"], "location settings changed")
        return location.view()

    @app.post("/api/location/offer")
    async def location_offer(body: dict = Body(...), who=operator):
        """A signed-in device offers its own position (used while fresh, if the browser source is on)."""
        if not location.offer("browser", body.get("lat"), body.get("lon"), body.get("alt"), body.get("accuracy"), who=who["name"]):
            raise HTTPException(400, "Invalid position.")
        return {"ok": True, "in_use": bool(location.best and location.best["source"] == "browser")}

    @app.post("/api/radios/{radio_id}/position")
    async def radio_position(radio_id: str, body: dict = Body(...), who=admin):
        """Mode "once" writes the server's position to the radio now; "follow" keeps it set (a radio that cannot take it
        now, not connected or still starting, is given it as soon as it can); "off" stops following."""
        radio_or_404(radio_id)
        mode = body.get("mode")
        if mode not in ("once", "follow", "off"):
            raise HTTPException(400, "Mode must be once, follow or off.")
        if "blur_m" in body:
            location.set_blur(radio_id, body.get("blur_m"))
        location.set_follow(radio_id, mode == "follow")
        if mode != "off":
            try:
                await location.write(radio_id)
            except ValueError as e:
                raise HTTPException(409, str(e))
            except RadioError:
                if mode == "once":
                    raise
                location._written.pop(radio_id, None)    # following: it is given the position as soon as it can take it
        hub.publish(None, "location", location.view())
        return location.view()

    # ---- TAK gateway (NEW)
    @app.get("/api/tak")
    def tak_get(who=viewer):
        """The TAK gateway's settings and the devices connected to it."""
        return tak.view()

    @app.put("/api/tak")
    async def tak_put(body: dict = Body(...), who=admin):
        """Change the TAK gateway's settings: the call sign, serving devices and the relay to a server."""
        if isinstance(body.get("serve"), dict) and body["serve"].get("on") and not plugins.on("takdevices"):
            raise HTTPException(400, "The plugin \"%s\" is disabled." % BUILT["takdevices"]["name"])
        try:
            await tak.configure(body)
        except (TypeError, ValueError) as e:
            raise HTTPException(400, str(e))
        store.audit(who["name"], "TAK gateway settings changed", ", ".join(sorted(body)))
        hub.publish(None, "tak", {"settings": True})        # every open page shows the new settings, not only the one that made them
        return tak.view()

    # ---- messages sent later or again and again (NEW)
    @app.get("/api/scheduled")
    def scheduled_list(who=viewer):
        """The scheduled messages."""
        return scheduler.list()

    @app.post("/api/scheduled")
    def scheduled_add(body: dict = Body(...), who=operator):
        """Schedule a message: when, how often, which radio and channel, the text."""
        return scheduler.add(body, who["name"])

    @app.patch("/api/scheduled/{sid}")
    def scheduled_edit(sid: int, body: dict = Body(...), who=operator):
        """Change a scheduled message."""
        return scheduler.update(sid, body)

    @app.delete("/api/scheduled/{sid}")
    def scheduled_remove(sid: int, who=operator):
        """Remove a scheduled message."""
        return scheduler.remove(sid)

    # the shared quick responses a server starts with, until someone saves its own list (an emptied list stays empty);
    # fields in braces are filled in when one is inserted (see Chat.svelte)
    DEFAULT_MACROS = ["Copy, thanks.", "On my way.", "I'm OK.", "Need help. I'm at {coords}", "Where are you?", "Stand by.",
                      "Arrived safely at {time}.", "Checking in from {municipality} at {time}.", "Heard you: {snr}, {hops}.",
                      "Can't talk now, will reply later.", "Returning to base.", "Message received."]

    @app.get("/api/macros")
    def macros_get(who=viewer):
        """The shared quick responses for the chat box, the same for everyone. A server that never saved its own has the default set."""
        saved = store.pref("macros")
        return list(DEFAULT_MACROS) if saved is None else saved

    @app.get("/api/variables")
    def variables_list(who=viewer):
        """The variables that can be written in braces in a message MeshFu fills in before it is sent (quick responses,
        the rules of Automation): [{name, group, about, also}]. group is them (the node a message is from), message,
        here (this server and the radio the message goes out on), now or event (what set off a rule); also lists
        earlier names that still work."""
        return variables.list()

    @app.post("/api/variables/fill")
    def variables_fill(body: dict = Body(...), who=viewer):
        """Fill the variables in a text: {text, radio_id, message_id (the message being answered), node_id, units
        ("metric" or "imperial"), given ({time, date, day} as the page writes them)} -> {text, missing}. A name that
        is not a variable is left as written; a variable with no value here becomes "?" and is named in missing."""
        given = body.get("given") if isinstance(body.get("given"), dict) else {}
        mid = body.get("message_id")
        return variables.fill(str(body.get("text") or "")[:1000], radio_id=str(body.get("radio_id") or "") or None, node_id=str(body.get("node_id") or "") or None,
                              message_id=int(mid) if isinstance(mid, int) or (isinstance(mid, str) and mid.isdigit()) else None,
                              given={k: given[k] for k in ("time", "date", "day") if given.get(k)}, units=str(body.get("units") or "metric"))

    @app.put("/api/macros")
    def macros_put(body: dict = Body(...), who=operator):
        """Save the shared quick responses: {macros: [up to 12 lines]}."""
        macros = [str(m).strip()[:200] for m in body.get("macros") or [] if str(m).strip()][:12]
        store.set_pref("macros", macros)
        hub.publish(None, "macros", macros)
        return macros

    @app.get("/api/macros/mine")
    def macros_mine(who=viewer):
        """This account's own quick responses."""
        return store.pref("macros:" + who["name"]) or []

    @app.put("/api/macros/mine")
    def macros_mine_put(body: dict = Body(...), who=viewer):
        """Save this account's own quick responses: {macros: [up to 30 lines]}."""
        mine = [str(m).strip()[:200] for m in body.get("macros") or [] if str(m).strip()][:30]
        store.set_pref("macros:" + who["name"], mine)
        return mine

    @app.get("/api/tak/package")
    def tak_package_get(request: Request, name: str, who=admin):
        """The data package one TAK device imports to connect over TLS: its own certificate and the settings."""
        if not plugins.on("takdevices"):
            raise HTTPException(404, "The plugin \"%s\" is disabled." % BUILT["takdevices"]["name"])
        try:
            data = tak.package(name, request.url.hostname)      # the address the person reached MeshFu at, for a server on 0.0.0.0
        except ValueError as e:
            raise HTTPException(400, str(e))
        store.audit(who["name"], "TAK device certificate issued", name)
        return Response(data, media_type="application/zip", headers={"Content-Disposition": 'attachment; filename="meshfu-%s.zip"' % name.replace(" ", "_")})

    @app.post("/api/tak/package-link")
    def tak_package_link(request: Request, body: dict = Body(...), who=admin):
        """A link, with its QR code, that hands one TAK device its connection package: {name}. It works for 15 minutes."""
        if not plugins.on("takdevices"):
            raise HTTPException(404, "The plugin \"%s\" is disabled." % BUILT["takdevices"]["name"])
        from ..services.library import qr_svg
        name = " ".join(str(body.get("name") or "").split())
        try:
            link = tak.package_link(name, request.url.hostname)
        except ValueError as e:
            raise HTTPException(400, str(e))
        url = "%s://%s/tak/get/%s" % (request.url.scheme, request.headers.get("host") or "", link["token"])
        store.audit(who["name"], "TAK device certificate issued", "%s (by a link that works for 15 minutes)" % name)
        return {"name": name, "url": url, "qr": qr_svg(url), "until": link["until"]}

    @app.get("/tak/get/{token}")
    def tak_package_by_link(token: str):
        """A TAK device's connection package behind a link. No sign-in: the link is the secret, and it ends after 15 minutes."""
        got = tak.package_by_link(token) if plugins.on("takdevices") else None
        if not got:
            raise HTTPException(404, "This link is not valid or has expired. Ask for a new one.")
        return Response(got[1], media_type="application/zip", headers={"Content-Disposition": 'attachment; filename="meshfu-%s.zip"' % got[0].replace(" ", "_"), "Cache-Control": "no-store"})

    # ---- enrollment: a TAK device asks for its own certificate with a name and a one-time password; and the
    #      certificates made here, which can be revoked (services/tak_enroll.py, tak_certs.py)
    @app.get("/api/tak/enroll")
    def tak_enroll_view(who=admin):
        """The people who may enroll a TAK device, and every device certificate made here."""
        tak_files_on()
        return {"people": tak.enroll.people(), "issued": tak.certs.issued(), "note": tak.note.get("enroll", "")}

    @app.post("/api/tak/enroll/people")
    def tak_enroll_add(body: dict = Body(...), who=admin):
        """Let a person enroll: {name, days}. Answers the one-time password, which is shown once and not kept."""
        tak_files_on()
        from ..services.tak_enroll import EnrollError
        try:
            out = tak.enroll.add(body.get("name"), body.get("days") or 7)
        except EnrollError as e:
            raise HTTPException(400, str(e))
        store.audit(who["name"], "TAK enrollment password made", out["name"])
        return out

    @app.delete("/api/tak/enroll/people/{name}")
    def tak_enroll_remove(name: str, who=admin):
        """Take a person off the enrollment list (a certificate they already have stays until it is revoked)."""
        tak_files_on()
        from ..services.tak_enroll import EnrollError
        try:
            tak.enroll.remove(name)
        except EnrollError as e:
            raise HTTPException(404, str(e))
        store.audit(who["name"], "TAK enrollment removed", name)
        return {"ok": True}

    @app.get("/api/tak/enroll/package")
    def tak_enroll_package(request: Request, who=admin):
        """The package every device can have: the authority to trust and the connection, with enrollment asked for. It holds no secret."""
        tak_files_on()
        try:
            data = tak.trust_package(request.url.hostname)
        except ValueError as e:
            raise HTTPException(400, str(e))
        return Response(data, media_type="application/zip", headers={"Content-Disposition": 'attachment; filename="meshfu-enroll.zip"'})

    @app.post("/api/tak/enroll/package-link")
    def tak_enroll_package_link(request: Request, who=admin):
        """A link, with its QR code, to that package. It works for 15 minutes."""
        tak_files_on()
        from ..services.library import qr_svg
        try:
            link = tak.package_link("enroll", data=tak.trust_package(request.url.hostname))
        except ValueError as e:
            raise HTTPException(400, str(e))
        url = "%s://%s/tak/get/%s" % (request.url.scheme, request.headers.get("host") or "", link["token"])
        return {"name": "enroll", "url": url, "qr": qr_svg(url), "until": link["until"]}

    @app.post("/api/tak/certificates/{serial}/revoke")
    def tak_certificate_revoke(serial: str, who=admin):
        """Revoke a device certificate made here: it is no longer let in, and a device connected with it is let go."""
        tak_files_on()
        try:
            row = tak.revoke(serial)
        except ValueError as e:
            raise HTTPException(404, str(e))
        store.audit(who["name"], "TAK device certificate revoked", "%s (%s)" % (row["name"], row["serial"][:16]))
        hub.publish(None, "tak", {"clients": len(tak.clients)})
        return row

    # ---- the files TAK devices hand each other through this server, and the ones kept here for all of them
    def tak_files_on():
        if not plugins.on("takdevices"):
            raise HTTPException(404, "The plugin \"%s\" is disabled." % BUILT["takdevices"]["name"])

    @app.get("/api/tak/files")
    def tak_files_list(who=operator):
        """The files TAK devices sent through this server or that are kept here for them, and how full the shelf is."""
        tak_files_on()
        return {"files": tak.files.list(), "usage": tak.files.usage(), "note": tak.note.get("files", "")}

    @app.get("/api/tak/files/{digest}")
    def tak_file_get(digest: str, who=operator):
        """Download one of those files."""
        tak_files_on()
        got = tak.files.get(digest)
        if not got:
            raise HTTPException(404, "There is no such file here.")
        return FileResponse(got[0], media_type=got[1].get("mime") or "application/octet-stream", filename=got[1]["name"])

    @app.post("/api/tak/files")
    async def tak_file_add(request: Request, name: str = "", who=operator):
        """Put a file on the shelf for every TAK device (the body is the file; ?name= its name). Devices find it under
        their app's list of the server's data packages."""
        tak_files_on()
        from ..services.tak_files import FILE_MOST as TAK_FILE_MOST, FileError
        import tempfile as _tf
        os.makedirs(os.path.join(cfg.data_dir, "tak", "files", ".incoming"), mode=0o700, exist_ok=True)
        fd, path = _tf.mkstemp(prefix="up-page-", dir=os.path.join(cfg.data_dir, "tak", "files", ".incoming"))
        try:
            size = 0
            with os.fdopen(fd, "wb") as fh:
                async for chunk in request.stream():
                    size += len(chunk)
                    if size > TAK_FILE_MOST:
                        raise HTTPException(413, "That file is larger than this server keeps (%d MB at most)." % (TAK_FILE_MOST // 1048576))
                    fh.write(chunk)
            try:
                row = await asyncio.get_running_loop().run_in_executor(None, lambda: tak.files.take(path, name, creator=who["name"], keywords=["missionpackage"]))
                tak.files.set_tool(row["hash"], "public")
            except FileError as e:
                raise HTTPException(e.status, str(e))
        finally:
            if os.path.exists(path):
                os.remove(path)
        store.audit(who["name"], "file put on the shelf for TAK devices", "%s (%d KB)" % (row["name"], row["size"] // 1024))
        hub.publish(None, "tak", {"files": True})
        return tak.files.get(row["hash"])[1]

    @app.delete("/api/tak/files/{digest}")
    def tak_file_remove(digest: str, who=admin):
        """Remove one of those files from this server."""
        tak_files_on()
        from ..services.tak_files import FileError
        got = tak.files.get(digest)
        try:
            tak.files.remove(digest)
        except FileError as e:
            raise HTTPException(e.status, str(e))
        store.audit(who["name"], "file removed from the shelf for TAK devices", got[1]["name"] if got else digest[:12])
        hub.publish(None, "tak", {"files": True})
        return {"ok": True}

    # ---- missions (Data Sync): shared folders of map items and files that TAK devices subscribe to (services/tak_missions.py)
    def tak_mission(fn, *a, **kw):
        tak_files_on()
        from ..services.tak_missions import MissionError
        try:
            return fn(*a, **kw)
        except MissionError as e:
            raise HTTPException(getattr(e, "status", 400), str(e))

    # ---- groups and roles: who sees whom among the TAK devices, and what each member may do (services/tak_groups.py)
    def tak_groups(fn, *a, **kw):
        tak_files_on()
        from ..services.tak_groups import GroupError
        try:
            return fn(*a, **kw)
        except GroupError as e:
            raise HTTPException(getattr(e, "status", 400), str(e))

    def tak_groups_view():
        from ..services.tak_groups import identity_of, IDENTITY_NOTE
        v = tak.groups.view()
        v["devices"] = [{"peer": c["peer"], "uid": c.get("uid") or "", "callsign": c.get("callsign") or "", "cert": c.get("cert") or "",
                         "keys": identity_of(c), "listed": bool(tak._view(c).get("listed")), "groups": sorted(tak._view(c)["groups"])}
                        for c in list(tak.clients.values()) if c.get("uid")]
        v["identity_note"], v["tls"] = IDENTITY_NOTE, bool(tak.conf["serve"].get("tls"))
        v["custom_note"], v["people"] = tak.groups.custom_note(), [p["name"] for p in tak.enroll.people()]
        v["certs"] = sorted({c["name"] for c in tak.certs.issued() if not c.get("revoked")})
        return v

    @app.get("/api/tak/groups")
    def tak_groups_list(who=admin):
        """The groups, roles and memberships, the devices connected now (with what they are in), and the names that
        can be given a membership (enrollment people, certificates made here)."""
        return tak_groups(tak_groups_view)

    @app.post("/api/tak/groups")
    def tak_group_add(body: dict, who=admin):
        row = tak_groups(tak.groups.add_group, str(body.get("name") or ""), str(body.get("description") or ""), str(body.get("color") or ""))
        store.audit(who["name"], "TAK group added", row["name"])
        return tak_groups_view()

    @app.patch("/api/tak/groups/{gid}")
    def tak_group_edit(gid: str, body: dict, who=admin):
        tak_groups(tak.groups.edit_group, gid, body.get("name"), body.get("description"), body.get("color"))
        store.audit(who["name"], "TAK group changed", gid)
        return tak_groups_view()

    @app.delete("/api/tak/groups/{gid}")
    def tak_group_remove(gid: str, who=admin):
        tak_groups(tak.groups.remove_group, gid)
        tak.gates.conf = tak.gates.drop_group(gid)  # the uplink no longer names it (delivery never widens by itself)
        tak.conf["uplink"] = tak.gates.conf
        store.set_pref("tak", tak.conf)
        store.audit(who["name"], "TAK group removed", gid)
        return tak_groups_view()

    @app.put("/api/tak/groups/{gid}/members")
    def tak_group_member(gid: str, body: dict, who=admin):
        """Put an identity (cert:NAME, uid:UID or callsign:NAME) in a group, with a direction and a role. A role of
        MeshFu's own (not one of the TAK apps' eight) is given only with confirm true: the answer otherwise asks."""
        out = tak_groups(tak.groups.set_member, gid, str(body.get("identity") or ""), str(body.get("direction") or "both"),
                         str(body.get("role") or "team-member"), bool(body.get("confirm")))
        if out.get("ok"):
            store.audit(who["name"], "TAK group member set", "%s: %s" % (gid, str(body.get("identity") or "")[:80]))
        return dict(tak_groups_view(), answer=out)

    @app.delete("/api/tak/groups/{gid}/members")
    def tak_group_member_remove(gid: str, identity: str, who=admin):
        tak_groups(tak.groups.remove_member, gid, identity)
        store.audit(who["name"], "TAK group member removed", "%s: %s" % (gid, identity[:80]))
        return tak_groups_view()

    @app.put("/api/tak/groups-settings")
    def tak_groups_settings(body: dict, who=admin):
        """unlisted: devices no membership names are in Everyone (true) or in no group (false); own: the groups
        MeshFu's own events (mesh nodes, drawings, this server) go to."""
        if "unlisted" in body:
            tak_groups(tak.groups.set_unlisted, bool(body["unlisted"]))
        if "own" in body:
            tak_groups(tak.groups.set_own, body["own"])
        store.audit(who["name"], "TAK group settings changed", ", ".join(sorted(k for k in body if k in ("unlisted", "own"))))
        return tak_groups_view()

    @app.post("/api/tak/roles")
    def tak_role_add(body: dict, who=admin):
        row = tak_groups(tak.groups.add_role, str(body.get("name") or ""), body.get("permissions") or body.get("may"))
        store.audit(who["name"], "TAK role added", row["name"])
        return tak_groups_view()

    @app.patch("/api/tak/roles/{rid}")
    def tak_role_edit(rid: str, body: dict, who=admin):
        tak_groups(tak.groups.edit_role, rid, body.get("name"), body.get("permissions") if "permissions" in body else body.get("may"))
        store.audit(who["name"], "TAK role changed", rid)
        return tak_groups_view()

    @app.delete("/api/tak/roles/{rid}")
    def tak_role_remove(rid: str, who=admin):
        tak_groups(tak.groups.remove_role, rid)
        store.audit(who["name"], "TAK role removed", rid)
        return tak_groups_view()

    @app.get("/api/tak/missions")
    def tak_missions_list(who=operator):
        """Every mission with its counts, subscribers and last change."""
        return tak_mission(tak.missions.view)

    @app.get("/api/tak/missions/{name}")
    def tak_mission_contents(name: str, who=operator):
        """What one mission holds: its map items and its files."""
        return tak_mission(tak.missions.contents, name)

    @app.post("/api/tak/missions")
    def tak_mission_make(body: dict, who=operator):
        """Make a mission, with a password to subscribe if one is given."""
        made = tak_mission(tak.missions.make, str(body.get("name") or ""), str(body.get("description") or ""), str(body.get("password") or "") or None, by=who["name"])
        store.audit(who["name"], "TAK mission made", made)
        return {"name": made}

    @app.delete("/api/tak/missions/{name}")
    def tak_mission_remove(name: str, who=admin):
        """Delete a mission: its items and the list of its files (the files stay on the shelf). Subscribers are told."""
        tak_mission(tak.missions.remove, name, by=who["name"])
        store.audit(who["name"], "TAK mission deleted", name)
        return {"ok": True}

    @app.post("/api/tak/missions/{name}/files")
    def tak_mission_add_file(name: str, body: dict, who=operator):
        """Put a file from the shelf into a mission (by its SHA-256)."""
        added = tak_mission(tak.missions.add_file, name, str(body.get("hash") or ""), by=who["name"])
        store.audit(who["name"], "file put into a TAK mission", "%s: %s" % (name, str(body.get("hash") or "")[:12]))
        return {"added": bool(added)}

    @app.delete("/api/tak/missions/{name}/content/{what}")
    def tak_mission_drop(name: str, what: str, who=operator):
        """Take a map item (its uid) or a file (its SHA-256) out of a mission."""
        tak_mission(tak.missions.drop, name, what, by=who["name"])
        store.audit(who["name"], "taken out of a TAK mission", "%s: %s" % (name, what[:60]))
        return {"ok": True}

    @app.delete("/api/tak/missions/{name}/subscribers/{uid}")
    def tak_mission_kick(name: str, uid: str, who=operator):
        """End a device's subscription to a mission; the device is told."""
        tak_mission(tak.missions.kick, name, uid, by=who["name"])
        store.audit(who["name"], "subscription to a TAK mission ended", "%s: %s" % (name, uid[:60]))
        return {"ok": True}

    # ---- emergencies (NEW): MECP reports and the incident list
    @app.get("/api/mecp")
    def mecp_words(who=viewer):
        """The words of an emergency report (MECP): severities, categories, codes and the length limit."""
        return {"severities": mecp.WORDS["severities"], "categories": mecp.WORDS["categories"], "codes": mecp.WORDS["codes"], "limit": mecp.LIMIT, "source": mecp.WORDS["_source"]}

    @app.get("/api/incidents")
    def incidents_list(who=viewer):
        """The emergency reports received and sent (incidents), newest first."""
        return incidents.list()

    @app.post("/api/radios/{radio_id}/mecp")
    async def mecp_send(radio_id: str, body: dict = Body(...), who=operator):
        """Send an emergency report (MECP) on a radio: severity, codes, words, and the position if asked."""
        radio_or_404(radio_id)
        if body.get("position") and location.best:
            body = dict(body, lat=location.best["lat"], lon=location.best["lon"])
        try:
            m = await incidents.report(radio_id, body)
        except ValueError as e:
            raise HTTPException(400, str(e))
        store.audit(who["name"], "emergency report sent", m["text"][:120])
        return m

    # ---- station identification for radios used under an amateur licence (services/station_id.py)
    @app.get("/api/radios/{radio_id}/station-id")
    def station_id_get(radio_id: str, who=viewer):
        """Station identification for a radio used under an amateur license: on, call sign, how (each message or a
        short identification of its own), and the time of the last identification."""
        radio_or_404(radio_id)
        return station_id.get(radio_id)

    @app.put("/api/radios/{radio_id}/station-id")
    def station_id_set(radio_id: str, body: dict = Body(...), who=admin):
        """Enable or disable station identification for a radio: {on, call, how: "each" | "timer"}."""
        radio_or_404(radio_id)
        try:
            out = station_id.set(radio_id, body)
        except StationIdError as e:
            raise HTTPException(400, str(e))
        store.audit(who["name"], "station identification", "%s: %s%s" % (radio_id, "on, " + out["call"] if out["on"] else "off", ", " + out["how"] if out["on"] else ""))
        return out

    @app.get("/api/radios/{radio_id}/station-log")
    def station_log(radio_id: str, days: int = 30, who=operator):
        """What MeshFu sent on a radio with identification on, newest first (kept 400 days)."""
        radio_or_404(radio_id)
        return station_id.log(radio_id, days)

    @app.get("/api/radios/{radio_id}/station-log.csv")
    def station_log_csv(radio_id: str, who=operator):
        """The same log as CSV, times in UTC."""
        radio_or_404(radio_id)
        return Response(station_id.csv(radio_id), media_type="text/csv",
                        headers={"Content-Disposition": 'attachment; filename="transmissions-%s.csv"' % re.sub(r"[^A-Za-z0-9_-]", "", radio_id)})

    @app.post("/api/incidents/{incident_id}/{action}")
    async def incident_act(incident_id: int, action: str, who=operator):
        """Act on an incident: seen, resolve, stop_retrying or reopen."""
        try:
            return await incidents.act(incident_id, action, who["name"])
        except ValueError as e:
            raise HTTPException(400, str(e))

    # ---- web hooks
    @app.get("/api/hooks")
    def hooks_list(who=admin):
        """The web hooks: URLs this server calls on events."""
        return hooks.list()

    @app.post("/api/hooks")
    def hook_add(body: dict = Body(...), who=admin):
        """Add a web hook: {url, kinds, secret}; with a secret each call carries an HMAC signature."""
        hooks.add(body)
        return hooks.list()

    @app.patch("/api/hooks/{hook_id}")
    def hook_edit(hook_id: int, body: dict = Body(...), who=admin):
        """Change a web hook."""
        hooks.update(hook_id, body)
        return hooks.list()

    @app.delete("/api/hooks/{hook_id}")
    def hook_remove(hook_id: int, who=admin):
        """Remove a web hook."""
        hooks.remove(hook_id)
        return {"ok": True}

    @app.post("/api/hooks/{hook_id}/test")
    async def hook_test(hook_id: int, who=admin):
        """Call a web hook once with a test event."""
        return {"result": await hooks.test(hook_id)}

    # ---- choices for the whole program
    MINE = "#2e7d32"

    THEME_COLORS = ("bg", "panel", "ink", "soft", "line", "accent", "bad", "ok", "head", "head-ink")

    def clean_themes(rows):
        """A list of themes: {id, name, base: light or dark, colors: {name: #rrggbb}}; anything else is refused."""
        import re
        if not isinstance(rows, list) or len(rows) > 40:
            raise HTTPException(400, "Give a list of at most 40 themes.")
        out, seen = [], set()
        for t in rows:
            if not isinstance(t, dict) or not re.fullmatch(r"[a-z0-9-]{1,40}", str(t.get("id", ""))) or t["id"] in seen:
                raise HTTPException(400, "Each theme needs its own id (lower-case letters, digits and dashes).")
            cols = t.get("colors") if isinstance(t.get("colors"), dict) else {}
            if set(cols) - set(THEME_COLORS) or not all(re.fullmatch(r"#[0-9a-fA-F]{6}", str(v)) for v in cols.values()) or len(cols) != len(THEME_COLORS):
                raise HTTPException(400, 'Theme "%s": set every color, as #rrggbb.' % str(t.get("name") or t["id"])[:40])
            seen.add(t["id"])
            out.append({"id": t["id"], "name": str(t.get("name") or t["id"]).strip()[:40] or t["id"], "base": "dark" if t.get("base") == "dark" else "light",
                        "colors": {k: str(cols[k]).lower() for k in THEME_COLORS}})
        return out

    def node_groups():
        """Node groups (Settings, Node colors): personal and team, each optional with a name and color, and tags given a
        color. The personal color is the one long kept as mine_color."""
        g = store.pref("node_groups") or {}
        per, team = dict(g.get("personal") or {}), dict(g.get("team") or {})
        return {"personal": {"on": per.get("on", True), "name": per.get("name") or "Personal", "color": store.pref("mine_color") or MINE},
                "team": {"on": team.get("on", True), "name": team.get("name") or "Team", "color": team.get("color") or ""},
                "labels": list(g.get("labels") or [])}

    def prefs_view():
        return {"node_groups": node_groups(), "mine_color": store.pref("mine_color") or MINE, "mine_color_default": MINE, "home_icon": store.pref("home_icon") or "", "home_picture": store.pref("home_picture") or "",
                "rnx_role": store.pref("rnx_role") or "admin", "themes": store.pref("themes") or [], "default_theme": store.pref("default_theme") or ""}

    @app.get("/api/prefs")
    def prefs(who=viewer):
        """The server's shared preferences, such as the home base and the color of its own nodes."""
        return prefs_view()

    @app.put("/api/prefs")
    def prefs_set(body: dict = Body(...), who=admin):
        """Change the server's shared preferences."""
        import re
        if "mine_color" in body:
            if body["mine_color"] is not None and not re.fullmatch(r"#[0-9a-fA-F]{6}", str(body["mine_color"])):
                raise HTTPException(400, "Enter the color as #rrggbb.")
            store.set_pref("mine_color", body["mine_color"])
        if "home_icon" in body:
            store.set_pref("home_icon", str(body["home_icon"] or "")[:16])
        if body.get("home_picture") is None and "home_picture" in body:
            store.set_pref("home_picture", "")
        if "rnx_role" in body:                  # who may run commands on other Reticulum nodes (rnx); admins unless chosen otherwise
            if body["rnx_role"] not in ("admin", "operator"):
                raise HTTPException(400, "The role must be operator or admin.")
            store.set_pref("rnx_role", body["rnx_role"])
        if "node_groups" in body:               # personal and team (optional, named, colored) and tags given a color
            g, cur = body["node_groups"] if isinstance(body["node_groups"], dict) else {}, node_groups()
            hexc = lambda v: v is None or v == "" or re.fullmatch(r"#[0-9a-fA-F]{6}", str(v))
            out = {}
            for k in ("personal", "team"):
                part = g.get(k) if isinstance(g.get(k), dict) else {}
                if not hexc(part.get("color")):
                    raise HTTPException(400, "Enter the color as #rrggbb.")
                out[k] = {"on": bool(part.get("on", cur[k]["on"])), "name": (str(part.get("name") or cur[k]["name"]).strip()[:24] or cur[k]["name"])}
                if k == "team":
                    out[k]["color"] = str(part.get("color", cur[k]["color"]) or "").lower()
                elif part.get("color"):
                    store.set_pref("mine_color", str(part["color"]).lower())
            labels = []
            for x in (g.get("labels") if isinstance(g.get("labels"), list) else cur["labels"])[:20]:
                tag = str((x or {}).get("tag") or "").strip()[:24]
                if not tag or not hexc((x or {}).get("color")) or not x.get("color"):
                    raise HTTPException(400, "Each label needs a tag and a color (#rrggbb).")
                if tag.lower() not in [l["tag"].lower() for l in labels]:
                    labels.append({"tag": tag, "color": str(x["color"]).lower()})
            out["labels"] = labels
            store.set_pref("node_groups", out)
        if "themes" in body:                    # themes offered to everyone on this server (the theme manager)
            store.set_pref("themes", clean_themes(body["themes"]))
        if "default_theme" in body:             # the theme a device starts with until its person picks one
            d = str(body["default_theme"] or "")
            if d and not re.fullmatch(r"(light|dark|night|contrast|system|dark:[a-z]{1,20}|srv:[a-z0-9-]{1,40})", d):
                raise HTTPException(400, "Theme not found.")
            store.set_pref("default_theme", d)
        if body.get("reset_mine"):
            store._run("UPDATE nodes SET color=NULL WHERE owned=1")
        hub.publish(None, "prefs", prefs_view())
        return prefs_view()

    @app.get("/api/export")
    def export(format: str = "csv", radio: str | None = None, days: float | None = None, who=viewer):
        """The kept messages as a file (?format=csv or json), for one radio (?radio=) and the last days (?days=)."""
        lock.need("export")                      # while locked every text would come out empty
        rows = store.export(radio, days)
        if format == "json":
            return rows
        import csv, io
        cols = ["id", "radio_id", "t", "direction", "channel", "peer", "from_id", "from_name", "text", "ack", "snr", "hops", "relay", "via"]
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(cols)
        for r in rows:
            w.writerow([csv_cell(r[c]) for c in cols])     # no formulas in a spreadsheet
        return Response(buf.getvalue(), media_type="text/csv", headers={"Content-Disposition": 'attachment; filename="messages.csv"'})

    @app.get("/api/radios/{radio_id}/packets")
    def packets(radio_id: str, before: int | None = None, limit: int = 200, who=viewer):
        """The packet log, newest first."""
        radio_or_404(radio_id)
        return store.packets(radio_id, before, limit)

    # ---- USB transceivers and Bluetooth
    @app.get("/api/sticks")
    def sticks_view(who=viewer):
        """The USB transceivers on this machine and what each is used as."""
        return sticks.view()

    @app.post("/api/sticks/{serial}")
    async def stick_assign(serial: str, body: dict = Body(...), who=admin):
        """Use a USB transceiver as another kind of radio: {protocol, label}."""
        rid = await sticks.assign(serial, str(body.get("protocol") or ""), str(body.get("label") or ""))
        store.audit(who["name"], "transceiver switched", "%s to %s" % (serial, body.get("protocol")))
        return radio_view(store.radio(rid))

    @app.get("/api/ports")
    def ports(who=admin):
        """Serial devices on the server, by their stable names where there are any."""
        out = []
        by_id = "/dev/serial/by-id"
        for name in sorted(os.listdir(by_id)) if os.path.isdir(by_id) else []:
            out.append({"device": os.path.join(by_id, name), "real": os.path.realpath(os.path.join(by_id, name)), "name": name})
        seen = {p["real"] for p in out}
        for name in sorted(os.listdir("/dev")):
            if name.startswith(("ttyUSB", "ttyACM")) and "/dev/" + name not in seen:
                out.append({"device": "/dev/" + name, "real": "/dev/" + name, "name": name})
        return out

    def ble_used():
        return {r["conn"].split("/")[0].lower(): r["label"] for r in store.radios()}

    @app.get("/api/bluetooth")
    def bluetooth_scan(seconds: float = 6, who=admin):
        """Scan for mesh radios in Bluetooth range of the server. Takes as long as `seconds`."""
        used = ble_used()
        found = bluetooth.scan(max(2.0, min(seconds, 20.0)))
        paired = {d["address"].upper() for d in bluetooth.status()["devices"] if d["paired"]}
        for dev in found:
            dev["used_by"] = used.get("ble:" + dev["address"].lower(), "")
            dev["paired"] = dev["address"].upper() in paired
        return {"devices": found}

    @app.get("/api/bluetooth/status")
    def bluetooth_status(who=viewer):
        """The Bluetooth adapter, the devices near and the paired ones."""
        used = ble_used()
        out = bluetooth.status()
        for dev in out["devices"]:
            dev["used_by"] = used.get("ble:" + dev["address"].lower(), "")
        out["pairing"] = pairing.view()
        return out

    @app.post("/api/bluetooth/power")
    def bluetooth_power(body: dict = Body(...), who=admin):
        """Switch the Bluetooth adapter on or off: {on}."""
        bluetooth.power(bool(body.get("on", True)))
        return {"ok": True}

    @app.post("/api/bluetooth/pair")
    def bluetooth_pair(body: dict = Body(...), who=admin):
        """Pair a Bluetooth device: {address, number (its PIN, when it has one)}."""
        return {"pairing": pairing.start(body.get("address"), body.get("number"))}

    @app.post("/api/bluetooth/pair/answer")
    def bluetooth_answer(body: dict = Body(...), who=admin):
        """Answer the pairing's question: {number} or {confirm}."""
        return {"pairing": pairing.answer(number=body.get("number"), confirm=body.get("confirm"))}

    @app.delete("/api/bluetooth/pair")
    def bluetooth_pair_stop(who=admin):
        """Stop the pairing under way."""
        return {"pairing": pairing.cancel()}

    @app.delete("/api/bluetooth/devices/{address}")
    def bluetooth_forget(address: str, who=admin):
        """Forget a paired Bluetooth device (not one a radio here uses)."""
        if "ble:" + address.lower() in ble_used():
            raise RadioError("That radio is in use here. Remove it first.")
        bluetooth.forget(address)
        return {"ok": True}

    # ---- the radio's own settings and buttons
    # A radio's settings come from two places: the radio itself (its driver reads and writes them; only while
    # connected) and MeshFu's own record of how it is reached: its address, and the connection options its plugin
    # describes in its manifest (protocols.<kind>.settings), such as a broker, a call sign or a filter. Those can be
    # changed while the radio is disconnected (a wrong address is fixed there); saving them restarts the radio.
    def connection_fields(r):
        spec = next((e.manifest["protocols"].get(r["protocol"]) for e in phost.entries.values() if r["protocol"] in e.manifest["protocols"]), None) or {}
        have = radio_options(r) or {}
        out = [{"key": "conn", "section": "Connection", "label": "Address", "kind": "text", "value": r["conn"], "max": 300,
                "hint": "Where MeshFu connects to this radio, for example tcp:192.168.1.50:4403. Saving restarts the radio."}]
        for f in spec.get("settings") or []:
            if f.get("conn") and not str(r["conn"]).startswith(f["conn"]):
                continue                                 # a setting of another source of this kind (one online service, not another)
            k, kind = f["key"], f.get("kind", "text")
            row = {"key": "opt." + k, "section": f.get("section") or "Connection", "label": f["label"], "hint": f.get("hint", "")}
            v = have.get(k, f.get("default"))
            if kind == "secret":
                row.update(kind="text", secret=True, value="", kept=bool(have.get(k)), max=200)
            elif kind == "bool":
                row.update(kind="bool", value=bool(v))
            elif kind == "choice":
                ch = [list(c) for c in f["choices"]]
                row.update(kind="choice", value=v if v is not None else ch[0][0], choices=ch, strings=any(isinstance(c[0], str) for c in ch))
            elif kind == "number":
                row.update(kind="number", value=v, min=f.get("min", 0), max=f.get("max", 10 ** 9), step=f.get("step", 1))
            elif kind == "list":
                row.update(kind="text", value=", ".join(map(str, v or [])), max=1000, hint=(row["hint"] + " Separate with commas.").strip())
            elif kind == "channels":
                row.update(kind="text", secret=True, value="", kept=bool(v), max=2000,
                           hint=(row["hint"] + " Enter channels as name=key (key in base64), separated by semicolons, for example LongFast=AQ==. Leave blank to keep the current ones.").strip())
            else:
                row.update(kind="text", value="" if v is None else str(v), max=f.get("max", 200))
            row["_spec"] = kind
            out.append(row)
        return out

    def connection_value(f, v):
        kind = f.get("_spec", f["kind"])
        if kind == "bool":
            return bool(v)
        if kind == "choice":
            for c in f["choices"]:
                if str(c[0]) == str(v):
                    return c[0]
            raise HTTPException(400, "Choose one of the offered values for %s." % f["label"])
        if kind == "number":
            try:
                v = float(v)
            except (TypeError, ValueError):
                raise HTTPException(400, "%s must be a number." % f["label"])
            if not f["min"] <= v <= f["max"]:
                raise HTTPException(400, "%s must be %s to %s." % (f["label"], f["min"], f["max"]))
            return int(v) if v == int(v) else v
        v = str(v or "").strip()
        if len(v) > f["max"]:
            raise HTTPException(400, "%s is too long." % f["label"])
        if kind == "list":
            return [x.strip() for x in v.split(",") if x.strip()]
        if kind == "channels":
            out = []
            for part in [x.strip() for x in v.split(";") if x.strip()]:
                name, _, key = part.partition("=")
                try:
                    raw = base64.b64decode(key.strip(), validate=True)
                except Exception:
                    raw = None
                if not name.strip() or raw is None or len(raw) not in (1, 16, 32):
                    raise HTTPException(400, "%s is not a valid channel. Enter each channel as name=key, with a base64 key of 1, 16 or 32 bytes." % (name.strip() or part))
                out.append({"name": name.strip()[:11], "key_b64": key.strip()})
            return out
        return v

    @app.get("/api/radios/{radio_id}/settings")
    async def settings(radio_id: str, who=admin):
        """A radio's settings: its own (while connected), then its address and connection options."""
        r = radio_or_404(radio_id)
        own = []
        p = host.get(radio_id)
        if p and (p.status or {}).get("state") == "connected":
            own = await radios.proc(radio_id).call("settings", timeout=60)
        return list(own) + [{k: v for k, v in f.items() if k != "_spec"} for f in connection_fields(r)]

    @app.get("/api/radios/{radio_id}/regions")
    async def radio_regions(radio_id: str, who=admin):
        """The regional defaults the radio's kind offers (from its plugin): [{id, name, values, note, source}]. Choosing
        one in the page fills the settings form; nothing is sent to the radio until the settings are saved."""
        radio_or_404(radio_id)
        p = host.get(radio_id)
        if not p or (p.status or {}).get("state") != "connected":
            return []
        try:
            out = await radios.proc(radio_id).call("regions", timeout=30)
        except Exception:
            return []                                # a plugin from before this call: no regional defaults
        return out if isinstance(out, list) else []

    @app.put("/api/radios/{radio_id}/settings")
    async def settings_write(radio_id: str, body: dict = Body(...), who=admin):
        """Change a radio's settings (administrators). Its own go to the radio; its address and connection options are
        kept by MeshFu, and changing them restarts the radio."""
        r = radio_or_404(radio_id)
        values = body.get("values") or {}
        mine = {f["key"]: f for f in connection_fields(r)}
        conn_part = {k: v for k, v in values.items() if k in mine}
        own_part = {k: v for k, v in values.items() if k not in mine}
        done = []
        if own_part:
            done += await radios.proc(radio_id).call("set_settings", timeout=120, values=own_part)
        if conn_part:
            new_conn, opts, changed = r["conn"], dict(radio_options(r) or {}), []
            for k, v in conn_part.items():
                f = mine[k]
                if f.get("secret") and not str(v or "").strip():
                    continue                                     # left empty: keep what is set
                v = connection_value(f, v)
                if k == "conn":
                    if not v:
                        raise HTTPException(400, "Enter the radio's address.")
                    if v != new_conn:
                        new_conn = v
                        changed.append("address")
                elif opts.get(k[4:]) != v:
                    opts[k[4:]] = v
                    changed.append(f["label"].lower())
            if changed:
                if new_conn != r["conn"]:
                    store.update_radio(radio_id, conn=new_conn)
                store._run("UPDATE radios SET options=? WHERE id=?", (vault.seal(json.dumps(opts)), radio_id))
                r = store.radio(radio_id)
                await host.remove(radio_id)
                p = host.add(radio_id, r["protocol"], r["conn"], radio_options(r))
                if r["enabled"] and not dark["on"] and not upkeep.off(r["protocol"]):
                    p.start()
                done += changed + ["restart of the radio"]
                hub.publish(None, "radios", None)
        store.audit(who["name"], "radio settings saved", "%s: %s" % (radio_id, ", ".join(done)))
        if any("channel" in d for d in done) and not conn_part:
            await radios.channels_fresh(radio_id)
        return {"done": done}

    @app.post("/api/radios/{radio_id}/action")
    async def action(radio_id: str, body: dict = Body(...), who=admin):
        """Run one of the radio's own actions (reboot and the like): {name}."""
        radio_or_404(radio_id)
        text = await radios.proc(radio_id).call("action", name=body.get("name"))
        store.audit(who["name"], "radio action", "%s: %s" % (radio_id, body.get("name")))
        return {"text": text}

    @app.post("/api/radios/{radio_id}/nodes/{node_id}/tool")
    async def node_tool(radio_id: str, node_id: str, body: dict = Body(...), who=operator):
        """Ask a node something with one of the radio's node tools: {name}."""
        radio_or_404(radio_id)
        radios.gate.ok(radio_id, False)          # counted against the radio's airtime, never refused for a person
        more = {}
        if body.get("name") == "position":
            # a node answers a position request only on a channel where it shares its position, and as precisely as that
            # channel allows: ask on the channel its own position came in on most precisely (the latest when equal), for
            # drivers that take channel= (capability node_tool_channel)
            best = store._one("SELECT channel, MAX(COALESCE(json_extract(info, '$.decoded.precisionBits'), 0)) AS bits, MAX(t) AS t FROM packets "
                              "WHERE radio_id=? AND src=? AND kind='position' AND dir='rx' AND channel IS NOT NULL GROUP BY channel ORDER BY bits DESC, t DESC LIMIT 1",
                              (radio_id, node_id))
            if best and "node_tool_channel" in ((radios.proc(radio_id).about or {}).get("capabilities") or ()):
                more["channel"] = int(best["channel"])
        text = await radios.proc(radio_id).call("node_tool", name=body.get("name"), node_id=node_id, **more)
        if body.get("name") == "nodeinfo":       # a person asked the node for its details: MeshFu then does not ask again by itself for 12 hours
            radios._note_asked(radio_id, node_id)
        return {"text": text}

    @app.get("/api/answers")
    def answers_list(who=viewer):
        """What nodes answered when asked, newest first (kept until the server restarts)."""
        return list(answers)

    @app.delete("/api/answers")
    def answers_clear(who=operator):
        """Clear the list of answers."""
        answers.clear()
        hub.publish(None, "answers", None)
        return {"ok": True}

    @app.post("/api/radios/{radio_id}/contacts")
    async def contact_add(radio_id: str, body: dict = Body(...), who=operator):
        """Add a contact to the radio from a contact card: {card}."""
        radio_or_404(radio_id)
        return {"text": await radios.proc(radio_id).call("import_contact", text=body.get("card"))}

    @app.get("/api/radios/{radio_id}/card")
    async def card(radio_id: str, who=viewer):
        """This radio's own contact card, for others to add."""
        radio_or_404(radio_id)
        return {"card": await radios.proc(radio_id).call("export_card")}

    # ---- backup and restore
    FILE_OK = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,120}\.json$")

    def backup_path(fname):
        p = os.path.join(cfg.backup_dir, fname or "")
        if not FILE_OK.match(fname or "") or not os.path.isfile(p):
            raise HTTPException(404, "Backup not found.")
        return p

    @app.post("/api/radios/{radio_id}/backups")
    async def backup_make(radio_id: str, body: dict = Body(default={}), who=admin):
        """Take a backup of the radio's settings (with its private key if asked: {private_key: true})."""
        r = radio_or_404(radio_id)
        snap = await radios.proc(radio_id).call("snapshot", timeout=150, with_private_key=bool(body.get("private_key")))
        snap.update(protocol=r["protocol"], radio_id=radio_id, label=r["label"], t=time.time())
        os.makedirs(cfg.backup_dir, mode=0o700, exist_ok=True)
        stamp, key = time.strftime("%Y%m%d-%H%M%S"), "-with-key" if snap.get("has_private_key") else ""
        for n in range(1, 100):                  # two backups in the same second: -2, -3 ...
            fname = "%s-%s%s%s.json" % (radio_id, stamp, "-%d" % n if n > 1 else "", key)
            try:
                fd = os.open(os.path.join(cfg.backup_dir, fname), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)      # it holds channel keys
                break
            except FileExistsError:
                continue
        else:
            raise HTTPException(409, "Too many backups were made just now. Try again in a second.")
        with os.fdopen(fd, "w") as f:
            json.dump(snap, f)
        store.audit(who["name"], "backup created", fname)
        return {"file": fname}

    @app.get("/api/backups")
    def backups(who=admin):
        """The radio backups kept on this server."""
        out = []
        for fname in sorted(os.listdir(cfg.backup_dir), reverse=True) if os.path.isdir(cfg.backup_dir) else []:
            if FILE_OK.match(fname):
                try:
                    snap = json.load(open(os.path.join(cfg.backup_dir, fname)))
                except (OSError, ValueError):
                    continue
                out.append({"file": fname, "protocol": snap.get("protocol"), "radio_id": snap.get("radio_id"), "label": snap.get("label"), "name": snap.get("name"),
                            "t": snap.get("t"), "has_private_key": bool(snap.get("has_private_key")), "channels": len(snap.get("channels") or [])})
        return out

    @app.get("/api/backups/{fname}")
    def backup_get(fname: str, who=admin):
        """Download a radio backup."""
        path = backup_path(fname)                # a missing or made-up name is refused before anything is logged
        store.audit(who["name"], "backup downloaded", fname)
        return Response(open(path, "rb").read(), media_type="application/json", headers={"Content-Disposition": 'attachment; filename="%s"' % fname})

    @app.delete("/api/backups/{fname}")
    def backup_delete(fname: str, who=admin):
        """Remove a radio backup."""
        os.remove(backup_path(fname))
        return {"ok": True}

    @app.post("/api/radios/{radio_id}/restore")
    async def restore(radio_id: str, body: dict = Body(...), who=admin):
        """Write a kept backup back into the radio: {file}."""
        r = radio_or_404(radio_id)
        snap = json.load(open(backup_path(body.get("file"))))
        if snap.get("protocol") != r["protocol"]:
            raise HTTPException(400, "That backup is for a %s radio." % snap.get("protocol"))
        offered = {b[0] for b in radios.proc(radio_id).about.get("backup_parts") or ()}
        parts = [p for p in body.get("parts") or [] if p in offered]
        if not parts:
            raise HTTPException(400, "Choose what to restore: " + ", ".join(sorted(offered)))
        done = await radios.proc(radio_id).call("restore", timeout=330, snap=snap, parts=parts)
        store.audit(who["name"], "restore", "%s from %s: %s" % (radio_id, body.get("file"), ", ".join(done)))
        try:
            await radios.channels_fresh(radio_id)
        except RadioError:
            pass                                 # the radio may be restarting
        hub.publish(radio_id, "channels", None)
        return {"done": done}

    # ---- pinned sites: the Pins pane's own places, kept on this server (services/pins.py)
    @app.get("/api/pins")
    def pins_list(who=viewer):
        """The pinned sites: id, name, lat, lon, icon, color, note, tak (shown to TAK devices), by, t, changed."""
        return pins.list()

    @app.post("/api/pins")
    def pins_add(body: dict = Body(...), who=operator):
        """Pin a site: {name, lat, lon, icon, color, note, tak}."""
        try:
            p = pins.add(body, who["name"])
        except ValueError as e:
            raise HTTPException(400, str(e))
        store.audit(who["name"], "pinned site added: %s" % p["name"])
        return p

    @app.put("/api/pins/{pid}")
    def pins_edit(pid: str, body: dict = Body(...), who=operator):
        """Change a pinned site (any of name, lat, lon, icon, color, note, tak)."""
        try:
            return pins.edit(pid, body)
        except KeyError:
            raise HTTPException(404, "There is no such pinned site.")
        except ValueError as e:
            raise HTTPException(400, str(e))

    @app.delete("/api/pins/{pid}")
    def pins_remove(pid: str, who=operator):
        """Remove a pinned site (from TAK devices too)."""
        try:
            pins.remove(pid)
        except KeyError:
            raise HTTPException(404, "There is no such pinned site.")
        store.audit(who["name"], "pinned site removed")
        return {"ok": True}

    # ---- the Sensor manager: readings from nodes' sensors, and limits that raise an alert (services/sensors.py)
    @app.get("/api/sensors")
    def sensors_list(hours: float = 24, who=viewer):
        """Every sensor reading heard in the last hours (?hours=, up to 720): radio_id, node_id, key, value, t, lo, hi, n."""
        return sensors.readings(hours)

    @app.get("/api/sensors/history")
    def sensors_history(radio: str, node: str, key: str, hours: float = 24, who=viewer):
        """One reading's values over the last hours: [[t, value], ...]."""
        return sensors.history(radio, node, key, hours)

    @app.get("/api/sensors/rules")
    def sensors_rules(who=viewer):
        """The limits: id, key, op (below or above), value, radio and node (empty: every node), name."""
        return sensors.rules()

    @app.post("/api/sensors/rules")
    def sensors_rule_add(body: dict = Body(...), who=operator):
        """Add a limit: {key, op: below|above, value, radio, node (both empty: every node), name}."""
        try:
            r = sensors.add_rule(body, who["name"])
        except ValueError as e:
            raise HTTPException(400, str(e))
        store.audit(who["name"], "sensor limit added: %s %s %g" % (r["key"], r["op"], r["value"]))
        return r

    @app.delete("/api/sensors/rules/{rid}")
    def sensors_rule_remove(rid: str, who=operator):
        """Remove a limit."""
        try:
            sensors.remove_rule(rid)
        except KeyError:
            raise HTTPException(404, "There is no such limit.")
        store.audit(who["name"], "sensor limit removed")
        return {"ok": True}

    # ---- waypoints, and a driver's further abilities (NEW)
    @app.get("/api/waypoints")
    def waypoints(who=viewer):
        """The waypoints sent and received."""
        return store.waypoints()

    @app.post("/api/radios/{radio_id}/waypoints")
    async def waypoint_send(radio_id: str, body: dict = Body(...), who=operator):
        """Send a waypoint to the mesh."""
        radio_or_404(radio_id)
        radios.gate.ok(radio_id, False)
        return await radios.proc(radio_id).call("send_waypoint", **{k: body[k] for k in ("name", "lat", "lon", "description", "icon", "expire_hours", "channel", "wp_id") if k in body})

    @app.delete("/api/radios/{radio_id}/waypoints/{wp_id}")
    async def waypoint_delete(radio_id: str, wp_id: str, channel: int = 0, who=operator):
        """Delete a waypoint on the mesh (?channel= where it was sent)."""
        radio_or_404(radio_id)
        await radios.proc(radio_id).call("delete_waypoint", wp_id=wp_id, channel=channel)
        return {"ok": True}

    # ---- files, on radios that carry them (Reticulum)
    def files_radio(radio_id):
        radio_or_404(radio_id)
        p = radios.proc(radio_id)
        if "files" not in (p.about.get("extras") or ()):
            raise HTTPException(400, "This type of radio does not support file transfer.")
        return p

    @app.get("/api/radios/{radio_id}/files")
    async def files_list(radio_id: str, who=viewer):
        """The files received on this radio."""
        return await files_radio(radio_id).call("files")

    @app.post("/api/radios/{radio_id}/files")
    async def files_send(radio_id: str, body: dict = Body(...), who=operator):
        """Send a file to a node: {peer, name, data_b64, text}."""
        files_radio(radio_id)
        return await radios.send_file(radio_id, str(body.get("peer") or ""), str(body.get("name") or "file"), str(body.get("data_b64") or ""), str(body.get("text") or ""))

    def attachment(name):
        """A download's header for a name from elsewhere: a plain ASCII name for old browsers, the real one (any script) as
        filename*. A header can carry only Latin-1 and no line breaks, so the name is never put in as it came."""
        from urllib.parse import quote
        name = re.sub(r"[\x00-\x1f\x7f]", "", str(name or "")).strip() or "file"
        return "attachment; filename=\"%s\"; filename*=UTF-8''%s" % (re.sub(r"[^A-Za-z0-9._ -]", "_", name)[:100], quote(name[:200], safe=""))

    def handed_over(radio_id, answer, media_type, headers):
        """A driver's bytes for the page: inline (data_b64, or a base64 string), or, when large, a file the driver wrote
        into its radio's own handover folder ({"path", "size"}), sent from disk and removed afterwards. A path anywhere
        else is refused and left alone: the driver must not make the server send (or delete) another file."""
        if isinstance(answer, str):
            return Response(base64.b64decode(answer), media_type=media_type, headers=headers)
        if not isinstance(answer, dict):
            raise HTTPException(502, "The radio gave an answer MeshFu does not understand.")
        if "data_b64" in answer:
            return Response(base64.b64decode(answer["data_b64"]), media_type=media_type, headers=headers)
        folder = os.path.realpath(os.path.join(cfg.data_dir, "reticulum", radio_id, "handover")) + os.sep
        path = os.path.realpath(str(answer.get("path") or ""))
        if not path.startswith(folder) or not os.path.isfile(path):
            raise HTTPException(502, "The radio gave an answer MeshFu does not understand.")
        return TempFileResponse(path, media_type=media_type, headers=headers)

    @app.get("/api/radios/{radio_id}/files/{file_id}")
    async def files_get(radio_id: str, file_id: str, who=viewer):
        """A received file, as a download."""
        f = await files_radio(radio_id).call("file", file_id=file_id)
        # always handed over as a download, never shown by the browser: a received file is not to be trusted
        return handed_over(radio_id, f, "application/octet-stream", {"Content-Disposition": attachment(f.get("name") if isinstance(f, dict) else ""),
                                                                      "X-Content-Type-Options": "nosniff"})

    @app.get("/api/radios/{radio_id}/voice-note")
    async def voice_note(radio_id: str, file: str | None = None, packet: str | None = None, i: int = 0, who=viewer):
        """A voice note received on a Reticulum radio, as sound for the page: WAV (Codec2, turned into sound on this
        server) or Ogg (Opus, as received). Named by its file id, or by the message it came with (packet) and its place
        among that message's files (i). X-Voice-Note-Guessed: 1 when the note's Codec2 mode was not kept with it."""
        import base64
        p = files_radio(radio_id)
        if "file_audio" not in (p.about.get("extras") or ()):
            raise HTTPException(404, "This radio does not play voice notes.")
        if not file and not packet:
            raise HTTPException(400, "Name a file or a message.")
        a = await p.call("file_audio", timeout=60, file_id=file, packet_id=packet, index=i)
        if not isinstance(a, dict):
            raise HTTPException(502, "The radio gave an answer MeshFu does not understand.")
        kind = a.get("type") if a.get("type") in ("audio/wav", "audio/ogg") else "application/octet-stream"
        return handed_over(radio_id, a, kind, {"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff", "Content-Security-Policy": "sandbox",
                                 "X-Voice-Note-Guessed": "1" if a.get("guessed") else "0"})

    @app.delete("/api/radios/{radio_id}/files/{file_id}")
    async def files_forget(radio_id: str, file_id: str, who=operator):
        """Forget a received file."""
        await files_radio(radio_id).call("forget_file", file_id=file_id)
        return {"ok": True}

    @app.post("/api/radios/{radio_id}/call")
    async def radio_call(radio_id: str, body: dict = Body(...), who=operator):
        """One of the driver's further abilities, as listed in the radio's `about.extras` (a repeater's sign-in, state and command line, a store-and-forward catch-up...)."""
        r = radio_or_404(radio_id)
        p = radios.proc(radio_id)
        method = str(body.get("method") or "")
        if method not in (p.about.get("extras") or ()):
            raise HTTPException(400, "This radio does not support that.")
        if method in ("loom_endpoint", "voicemail_audio", "file_audio"):   # server-side only: the Loom token, and sound served by /voicemail and /voice-note
            raise HTTPException(403, "Not available from the page.")
        if method == "ptt_begin" and "licensed" in (p.about.get("capabilities") or ()) and not radios.licensed(radio_id):
            raise HTTPException(403, "This radio transmits under a license. First enable station identification with your call sign on its Radio tab.")
        if (method.startswith("voice_") or method.startswith("rooms_")) and method not in ("voice_status", "rooms_status", "rooms_servers") and rank(who["role"]) < rank("operator"):
            raise HTTPException(403, "Calls require the operator role.")
        if method in ("remote_command", "remote_login", "flood_scope", "sync_time", "remote_settings", "remote_set", "remote_action") and rank(who["role"]) < rank("admin"):
            raise HTTPException(403, "This requires the admin role.")
        if method == "rnx_command" and rank(who["role"]) < rank(store.pref("rnx_role") or "admin"):
            raise HTTPException(403, "Running commands on other nodes requires the %s role." % (store.pref("rnx_role") or "admin"))
        args = body.get("args") if isinstance(body.get("args"), dict) else {}
        # changes to the node's own settings: who may see its location, propagation, a transmitter switched off (the
        # drivers cannot see the caller's role, so the check is here)
        if ((method == "contact_location" and args.get("bits", "read") != "read") or method in ("set_propagation", "silence")) and rank(who["role"]) < rank("admin"):
            raise HTTPException(403, "This requires the admin role.")
        owner = (phost.protocols().get(r["protocol"]) or (None,))[0]          # parts this radio's plugin needs for this (Get it)
        for c in (phost.entries[owner].manifest.get("components", []) if owner in phost.entries else []):
            if any(method.startswith(x) for x in c.get("needed_by", [])) and not plugin_components.state(cfg.data_dir, owner, c)["installed"]:
                raise ComponentNeeded(owner, c)
        out = await p.call(method, timeout=450 if method == "rnx_command" else 90, **args)
        if method in ("remote_set", "remote_action"):
            store.audit(who["name"], "remote node changed via a radio", "%s %s: %s" % (radio_id, str(args.get("node_id"))[:12], method + " " + str(args.get("section") or args.get("name") or "")))
        if method == "remote_command":
            store.audit(who["name"], "command sent to a repeater", "%s %s: %s" % (radio_id, str(args.get("node_id"))[:12], str(args.get("command"))[:80]))
        return {"result": out}

    # ---- a Reticulum radio's own page: MeshFu Loom's page and API, for administrators, through MeshFu's sign-in
    LOOM_PATH = re.compile(r"^(api/[A-Za-z0-9_./%-]{0,200})?$")

    async def loom_of(radio_id):
        r = radio_or_404(radio_id)
        if r["protocol"] != "reticulum":
            raise HTTPException(404, "Not a Reticulum radio.")
        p = radios.proc(radio_id)
        if p is None or "loom_endpoint" not in (p.about.get("extras") or ()):
            raise HTTPException(503, "This Reticulum radio is not running.")
        try:
            return await p.call("loom_endpoint", timeout=15)
        except RadioError as e:
            raise HTTPException(503, str(e))

    @app.get("/loom/{radio_id}", include_in_schema=False)
    def loom_slash(radio_id: str, who=admin):
        from fastapi.responses import RedirectResponse
        return RedirectResponse("/loom/%s/" % radio_id)

    @app.api_route("/loom/{radio_id}/{path:path}", methods=["GET", "POST", "PUT", "DELETE"], include_in_schema=False)
    async def loom_page(radio_id: str, path: str, request: Request, who=admin):
        """MeshFu Loom's own page and API for a Reticulum radio (interfaces, RNodes, identities, plugins), for administrators."""
        import urllib.error, urllib.parse, urllib.request
        from starlette.concurrency import run_in_threadpool
        path = urllib.parse.quote(path, safe="/")     # the route hands it over decoded: names with spaces must pass
        if not LOOM_PATH.match(path):
            raise HTTPException(404, "Not found.")
        ep = await loom_of(radio_id)
        body = await request.body()
        if len(body) > 16 * 1024 * 1024:
            raise HTTPException(413, "The request is too large (16 MB at most).")
        url = ep["url"] + "/" + path + (("?" + request.url.query) if request.url.query else "")

        def go():
            req = urllib.request.Request(url, data=body or None, method=request.method,
                                         headers={"Authorization": "Bearer " + ep["token"], "Content-Type": request.headers.get("content-type") or "application/json"})
            try:
                with urllib.request.urlopen(req, timeout=120) as r:
                    return r.status, dict(r.headers), r.read()
            except urllib.error.HTTPError as e:
                return e.code, dict(e.headers), e.read()
            except (urllib.error.URLError, OSError) as e:
                return 502, {"Content-Type": "application/json"}, json.dumps({"detail": "MeshFu Loom does not answer: %s" % getattr(e, "reason", e)}).encode()
        status, headers, data = await run_in_threadpool(go)
        if request.method != "GET" and status < 400:
            store.audit(who["name"], "Reticulum node changed", "%s %s %s" % (radio_id, request.method, path[:80]))
        keep = {k: v for k, v in headers.items() if k.lower() in ("content-type", "content-disposition", "cache-control")}
        return Response(data, status_code=status, headers=keep)

    @app.websocket("/loom/{radio_id}/api/events")
    async def loom_events(sock: WebSocket, radio_id: str):
        who = auth.who(token_of(sock))
        if not same_site(sock) or not who or rank(who["role"]) < rank("admin"):
            await sock.close(1008)
            return
        try:
            ep = await loom_of(radio_id)
        except HTTPException:
            await sock.close(1011)
            return
        await sock.accept()
        from websockets.asyncio.client import connect
        try:
            async with connect(ep["url"].replace("http", "ws", 1) + "/api/events", max_size=4 * 1024 * 1024) as up:
                await up.send(json.dumps({"token": ep["token"]}))

                async def pump():
                    async for m in up:
                        await sock.send_text(m if isinstance(m, str) else m.decode())
                task = asyncio.create_task(pump())
                try:
                    while True:
                        await sock.receive_text()            # what the page sends (its own sign-in) is not passed on
                except (WebSocketDisconnect, RuntimeError):
                    pass
                finally:
                    task.cancel()
        except Exception:
            try:
                await sock.close(1011)
            except Exception:
                pass

    @app.get("/api/radios/{radio_id}/voicemail/{mid}")
    async def voicemail_audio(radio_id: str, mid: str, who=operator):
        """A voicemail message's sound (WAV), from the Reticulum radio's Voice plugin."""
        import base64
        radio_or_404(radio_id)
        p = radios.proc(radio_id)
        if "voicemail_list" not in (p.about.get("extras") or ()):
            raise HTTPException(404, "This radio takes no voicemail.")
        data = await p.call("voicemail_audio", timeout=60, mid=mid)
        return handed_over(radio_id, data, "audio/wav", {"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})

    @app.websocket("/api/radios/{radio_id}/voice/audio")
    async def voice_audio(sock: WebSocket, radio_id: str):
        """A call's sound between this page and the Reticulum radio's Voice plugin: 16-bit mono PCM at 48 kHz both
        ways. For operators; Loom's token stays on this server."""
        tok = token_of(sock)
        who = auth.who(tok)
        if not same_site(sock) or not who or rank(who["role"]) < rank("operator"):
            await sock.close(1008)
            return
        try:
            ep = await loom_of(radio_id)
        except HTTPException:
            await sock.close(1011)
            return
        await sock.accept()
        from websockets.asyncio.client import connect
        import urllib.parse
        try:
            url = ep["url"].replace("http", "ws", 1) + "/api/plugins/voice/audio?" + urllib.parse.urlencode({"token": ep["token"]})
            async with connect(url, max_size=1024 * 1024) as up:
                async def pump():
                    async for m in up:
                        if isinstance(m, bytes):
                            await sock.send_bytes(m)
                task = asyncio.create_task(pump())
                checked, ended = time.monotonic(), False
                try:
                    while True:
                        try:
                            msg = await asyncio.wait_for(sock.receive(), SESSION_CHECK_S)
                        except asyncio.TimeoutError:      # a page that only listens sends nothing: the session is checked anyway
                            msg = {}
                        if time.monotonic() - checked >= SESSION_CHECK_S:
                            w = auth.who(tok)
                            if not w or rank(w["role"]) < rank("operator"):     # signed out, disabled, expired or no longer an operator
                                ended = True
                                break
                            checked = time.monotonic()
                        if msg.get("type") == "websocket.disconnect":
                            break
                        if msg.get("bytes"):
                            await up.send(msg["bytes"])
                except (WebSocketDisconnect, RuntimeError):
                    pass
                finally:
                    task.cancel()
                if ended:
                    await sock.close(1008)
        except Exception:
            try:
                await sock.close(1011)
            except Exception:
                pass

    # ---- what the packet log says (NEW)
    def my_id(radio_id):
        p = host.get(radio_id)
        return (p.status.get("me") or {}).get("id") if p else None

    @app.get("/api/radios/{radio_id}/driver-log")
    def radio_driver_log(radio_id: str, who=admin):
        """The last 200 lines the radio's driver wrote to its error output (a crash's traceback, its libraries' own
        messages), oldest first: [{t, line}]. Kept since MeshFu started, across the driver's restarts. Tracebacks and
        error lines also go into MeshFu's own log, a limited number a minute."""
        radio_or_404(radio_id)
        p = host.get(radio_id)
        return p.driver_log() if p else []

    @app.get("/api/radios/{radio_id}/stats")
    def radio_stats(radio_id: str, hours: int = 24, who=viewer):
        """A radio's traffic statistics."""
        radio_or_404(radio_id)
        return diagnostics.stats(store, radio_id, max(1, min(hours, 168)))

    @app.get("/api/radios/{radio_id}/findings")
    def radio_findings(radio_id: str, hours: int = 24, who=viewer):
        """What the packet log says about this radio's mesh: problems found over the last hours (?hours=, up to 168)."""
        radio_or_404(radio_id)
        return diagnostics.findings(store, radio_id, max(1, min(hours, 168)), my_id(radio_id))

    @app.get("/api/radios/{radio_id}/graph")
    def radio_graph(radio_id: str, hours: int = 24, who=viewer):
        """Who hears whom on this radio's mesh over the last hours (?hours=, up to 168)."""
        radio_or_404(radio_id)
        return diagnostics.graph(store, radio_id, max(1, min(hours, 168)), my_id(radio_id))

    # ---- nodes
    @app.get("/api/nodes")
    def nodes_all(who=viewer):
        """The nodes of every radio together."""
        return {"nodes": store.nodes(), "me": {rid: p.status["me"] for rid, p in host.radios.items()}}

    @app.get("/api/radios/{radio_id}/nodes")
    def nodes(radio_id: str, who=viewer):
        """The nodes a radio knows, with position, signal, battery and when each was last heard."""
        radio_or_404(radio_id)
        return store.nodes(radio_id)

    @app.patch("/api/radios/{radio_id}/nodes/{node_id}")
    def node_edit(radio_id: str, node_id: str, body: dict = Body(...), who=operator):
        """Change what this server keeps about a node: nickname, notes, color, team, tags, the person it belongs to, and whether it is one of ours."""
        if not store.node(radio_id, node_id):
            raise HTTPException(404, "Node not found.")
        fields = {k: body[k] for k in ("nickname", "color", "notes", "owned", "person_id") if k in body}
        if "team" in body:
            fields["team"] = 1 if body["team"] else 0
        if "tags" in body:                       # any number of short labels, standard or the person's own
            tags = []
            for t in body["tags"] if isinstance(body["tags"], list) else []:
                t = " ".join(str(t).split())[:24]
                if t and t.lower() not in [x.lower() for x in tags]:
                    tags.append(t)
            fields["tags"] = json.dumps(tags[:12]) if tags else None
        if "icon" in body:
            fields["icon"] = (str(body["icon"])[:16] or None) if body["icon"] else None
        if "pin" in body:
            pin = body["pin"] or {}
            fields["pin_lat"], fields["pin_lon"] = pin.get("lat"), pin.get("lon")
        n = store.edit_node(radio_id, node_id, **fields)
        hub.publish(radio_id, "node", n)
        return n

    # ---- pictures for nodes and the home base (core/pictures.py)
    @app.post("/api/radios/{radio_id}/nodes/{node_id}/picture")
    async def node_picture(radio_id: str, node_id: str, request: Request, who=operator):
        """Set a node's picture: the image as the body of the request (20 MB at most)."""
        if not store.node(radio_id, node_id):
            raise HTTPException(404, "Node not found.")
        try:
            name = pictures.save(cfg.data_dir, await body_at_most(request, pictures.MAX_UPLOAD, "A picture can be at most 20 MB."))
        except pictures.PictureError as e:
            raise HTTPException(400, str(e))
        n = store.edit_node(radio_id, node_id, picture=name)
        hub.publish(radio_id, "node", n)
        return n

    @app.delete("/api/radios/{radio_id}/nodes/{node_id}/picture")
    def node_picture_remove(radio_id: str, node_id: str, who=operator):
        """Remove a node's picture."""
        n = store.edit_node(radio_id, node_id, picture=None)
        hub.publish(radio_id, "node", n)
        return n

    @app.post("/api/home/picture")
    async def home_picture(request: Request, who=admin):
        """Set the home base's picture: the image as the body of the request (20 MB at most)."""
        try:
            store.set_pref("home_picture", pictures.save(cfg.data_dir, await body_at_most(request, pictures.MAX_UPLOAD, "A picture can be at most 20 MB.")))
        except pictures.PictureError as e:
            raise HTTPException(400, str(e))
        hub.publish(None, "prefs", prefs_view())
        return prefs_view()

    @app.get("/api/pictures/{name}")
    def picture_get(name: str, who=viewer):
        """A picture kept on this server."""
        p = pictures.path(cfg.data_dir, name)
        if not p:
            raise HTTPException(404, "Picture not found.")
        return FileResponse(p, media_type="image/jpeg", headers={"Cache-Control": "private, max-age=86400", "X-Content-Type-Options": "nosniff"})

    @app.delete("/api/radios/{radio_id}/nodes/{node_id}")
    async def node_forget(radio_id: str, node_id: str, radio: int = 0, who=operator):
        """Forget a node; with radio=1 also drop it from the radio's own list."""
        if radio:
            await radios.proc(radio_id).call("forget_node", node_id=node_id)
        store.forget_node(radio_id, node_id)
        hub.publish(radio_id, "node_gone", {"node_id": node_id})
        return {"ok": True}

    @app.post("/api/radios/{radio_id}/nodes/cleanup")
    def nodes_cleanup(radio_id: str, body: dict = Body(...), who=operator):
        """Forget nodes not heard for that many days, except any the user marked (a name, a note, a color, a pin, one of mine, a person)."""
        days = float(body.get("days") or 0)
        if days < 1:
            raise HTTPException(400, "Enter a number of days, 1 or more.")
        old = [n["node_id"] for n in store.nodes(radio_id) if (n["last_heard"] or 0) < time.time() - days * 86400
               and not (n["nickname"] or n["notes"] or n["color"] or n["owned"] or n["pin_lat"] is not None or n["person_id"])]
        if not body.get("dry_run"):
            for nid in old:
                store.forget_node(radio_id, nid)
                hub.publish(radio_id, "node_gone", {"node_id": nid})
        return {"count": len(old), "dry_run": bool(body.get("dry_run"))}

    @app.get("/api/radios/{radio_id}/nodes/{node_id}/history")
    def node_history(radio_id: str, node_id: str, hours: float = 168, who=viewer):
        """A node's readings and positions over time."""
        return store.history(radio_id, node_id, hours)

    @app.get("/api/radios/{radio_id}/tracks")
    def tracks(radio_id: str, hours: float = 24, node_id: str | None = None, who=viewer):
        """Positions over time, oldest first (?node_id= one node, ?hours= up to 720)."""
        return store.tracks(radio_id, max(1, min(hours, 720)), node_id)

    # ---- messages
    @app.get("/api/threads")
    def threads(radio: str | None = None, who=viewer):
        """Every conversation with its last message and unread count (?radio= one radio)."""
        return store.threads(radio)

    @app.get("/api/radios/{radio_id}/messages")
    def messages(radio_id: str, channel: int = 0, peer: str | None = None, before: int | None = None, limit: int = 200, who=viewer):
        """The messages of one conversation: ?channel=N for a channel, ?peer=ID for a direct conversation."""
        radio_or_404(radio_id)
        return store.messages(radio_id, channel, peer, before, limit)

    @app.post("/api/radios/{radio_id}/messages")
    async def send(radio_id: str, body: dict = Body(...), who=operator):
        """Send a text: {text, channel} to a channel or {text, peer} to one node; optional reply_to."""
        radio_or_404(radio_id)
        text = (body.get("text") or "").strip()
        if not text:
            raise HTTPException(400, "Nothing to send.")
        peer, channel = body.get("peer"), int(body.get("channel") or 0)
        return await radios.send_text(radio_id, text, channel=channel, peer=peer, reply_to=body.get("reply_to"), emoji=bool(body.get("emoji")), account=who["name"])

    @app.post("/api/radios/{radio_id}/keys/ready")
    async def keys_ready(radio_id: str, body: dict = Body(...), who=operator):
        """A conversation with one node ({"peer"}) was opened: MeshFu sees that the radio has that node's key before
        the first message is written, putting in a key it already holds or asking the node for it (once in 12 hours:
        a node on current firmware answers one asker once in that time, and asking again starts it over).
        {needed, ready, asked, asked_at, ask_again_at, from, changed, changed_at}; needed is false on radios that use
        no keys for direct messages; from says where a key not heard over the air came from ("code" or "mqtt");
        changed says the node has been heard announcing another key than the one the radio uses for it."""
        radio_or_404(radio_id)
        return await radios.prepare_key(radio_id, str(body.get("peer") or ""))

    @app.post("/api/radios/{radio_id}/nodes/{node_id}/key")
    async def node_key_decide(radio_id: str, node_id: str, body: dict = Body(...), who=operator):
        """A node was heard announcing another key than the one this radio uses for it (the radio keeps the first key
        it has for a node). {"use": "new"} puts the new key into the radio in place of the old one; {"use": "old"}
        keeps the old one and ends the notice for that other key. Returns the node."""
        radio_or_404(radio_id)
        use = body.get("use")
        if use not in ("new", "old"):
            raise HTTPException(400, "Choose which key to use: new or old.")
        try:
            out = await radios.decide_key(radio_id, node_id, use == "new")
        except RadioError as e:
            raise HTTPException(409, str(e))
        store.audit(who["name"], "node key", "%s on %s: %s" % (node_id, radio_id, "the new key is used" if use == "new" else "the old key is kept"))
        return out

    @app.get("/api/radios/{radio_id}/keys")
    def keys_mode(radio_id: str, who=viewer):
        """How this radio gets other nodes' keys: {"mode": "off" | "contacts" | "direct" (fetched ahead of time),
        "mqtt": keys that came over MQTT are used too, "mqtt_sources": how many MQTT connections here hear keys for it,
        "applies": the radio uses keys for direct messages, "code": it has a contact code of its own,
        "keep": contacts' nodes are marked as favorites in the radio so it does not drop them when its list is full,
        "keep_applies": the radio can be told so, "keep_note": why it cannot be done on this radio, if so}."""
        radio_or_404(radio_id)
        p = host.get(radio_id)
        extras = (p.about.get("extras") or ()) if p else ()
        return {"mode": radios.key_mode(radio_id), "mqtt": radios.key_mqtt(radio_id), "mqtt_sources": radios.mqtt_sources(radio_id),
                "applies": "has_key" in extras, "code": "contact_code" in extras,
                "keep": radios.keep_contacts(radio_id), "keep_applies": "favorite" in extras, "keep_note": radios.keep_note(radio_id)}

    @app.put("/api/radios/{radio_id}/keys")
    def keys_mode_set(radio_id: str, body: dict = Body(...), who=admin):
        """{"mode"}: fetch keys ahead of time for "off" (only when a conversation is opened), "contacts" (the nodes of
        people in Contacts) or "direct" (every node heard directly); one node at most every 5 minutes, each once a day.
        {"mqtt": true}: also use keys that came over MQTT (less sure: anyone who can send to the broker can send a
        false key; a key heard over the air takes its place). {"keep": true}: mark the nodes of people in Contacts as
        favorites in the radio, which it then does not drop when its list is full (within a minute, a few at a time;
        switching it off sets no more marks and takes none away). Any of them."""
        radio_or_404(radio_id)
        out = {}
        try:
            if "mode" in body:
                out["mode"] = radios.set_key_mode(radio_id, body.get("mode"))
                store.audit(who["name"], "keys ahead of time", "%s: %s" % (radio_id, out["mode"]))
        except RadioError as e:
            raise HTTPException(400, str(e))
        if "mqtt" in body:
            out["mqtt"] = radios.set_key_mqtt(radio_id, bool(body.get("mqtt")))
            store.audit(who["name"], "keys over MQTT", "%s: %s" % (radio_id, "on" if out["mqtt"] else "off"))
        if "keep" in body:
            out["keep"] = radios.set_keep_contacts(radio_id, bool(body.get("keep")))
            store.audit(who["name"], "contacts kept in the radio's list", "%s: %s" % (radio_id, "on" if out["keep"] else "off"))
        return dict(keys_mode(radio_id, who), **out)

    # ---- contact codes (services/contact_codes.py): a link or QR code that carries a node's key
    @app.get("/api/radios/{radio_id}/contact-code")
    async def contact_code_own(radio_id: str, who=viewer):
        """This radio's own contact code: {link, qr (an SVG picture), node_id, name}. Someone who reads it has this
        radio's key without any radio traffic."""
        radio_or_404(radio_id)
        try:
            return await codes.own(radio_id)
        except RadioError as e:
            raise HTTPException(409, str(e))

    @app.post("/api/contact-code/read")
    async def contact_code_read(body: dict = Body(...), who=operator):
        """What a contact code says ({"text": the link, or the text of a QR code}): {kind, title, node_id, long_name,
        short_name, public_key, radios: [{id, label, connected, own, has: none | same | other}], person}. Nothing is
        changed."""
        try:
            return await codes.read(body.get("text"))
        except RadioError as e:
            raise HTTPException(400, str(e))

    @app.post("/api/contact-code/add")
    async def contact_code_add(body: dict = Body(...), who=operator):
        """Add the contact a code names ({"text", "radios": [ids] (all of its kind when left out), "name"}): its key
        goes into those radios, so a private message to it can go at once, and the node goes into Contacts."""
        try:
            out = await codes.add(body.get("text"), [str(x) for x in body.get("radios") or []], body.get("name"))
        except RadioError as e:
            raise HTTPException(400, str(e))
        store.audit(who["name"], "contact code added", "%s on %s" % (out["node_id"], ", ".join(r["id"] for r in out["radios"])))
        return out

    @app.post("/api/radios/{radio_id}/messages/{message_id}/ask-again")
    async def ask_again(radio_id: str, message_id: int, who=operator):
        """A direct message that waited in vain for the other node's key (or was refused for want of it): sent now if
        the key is there, otherwise the node is asked again and the message waits another while."""
        radio_or_404(radio_id)
        return await radios.ask_again(radio_id, message_id)

    @app.post("/api/radios/{radio_id}/seen")
    def seen(radio_id: str, body: dict = Body(...), who=viewer):
        """Mark a conversation as read: {channel} or {peer}."""
        store.mark_seen(radio_id, body.get("channel"), body.get("peer"))
        hub.publish(radio_id, "seen", {"channel": body.get("channel"), "peer": body.get("peer")})
        return {"ok": True}

    @app.delete("/api/radios/{radio_id}/messages")
    def messages_delete(radio_id: str, channel: int | None = None, peer: str | None = None, who=operator):
        """Delete the stored messages of one conversation (?channel= or ?peer=) on this server."""
        radio_or_404(radio_id)
        if channel is None and peer is None:         # the store would take that as channel 0 and delete its history
            raise HTTPException(400, "Give a channel or a peer.")
        n = store.delete_messages(radio_id, channel, peer)
        hub.publish(radio_id, "cleared", {"channel": channel, "peer": peer})
        return {"deleted": n}

    @app.get("/api/search")
    def search(q: str = "", radio: str | None = None, channel: int | None = None, peer: str | None = None, person: int | None = None,
               network: str | None = None, since: float | None = None, until: float | None = None, route: str | None = None,
               relay: str | None = None, direction: str | None = None, limit: int = 200, who=viewer):
        """Kept messages, newest first: every word of q in the text, narrowed by radio, channel or peer, person, network
        (the kind of radio), since and until (seconds), route (direct, relayed, mqtt, bridged), relay (a node id) and direction."""
        if not (q.strip() or peer or channel is not None or person is not None or network or since or until or route or relay or direction):
            return []
        return history.search(q, radio, channel, peer, person, network, since, until, route, relay, direction, limit)

    history_routes.attach(app, store, hub, history, viewer, admin)
    view_routes.attach(app, views, auth.accounts, viewer, admin, store.audit, lambda: hub.publish(None, "views", None),
                       view_of=lambda who: simple_access.forced_view(who["role"]) or views.of(who["name"]))

    # the simplified levels, adult and kid (api/simple_access.py): an adult's circles come from the Safety plugin
    def safety_service(name):
        fn = phost.services.get(("safety", name))
        return fn if fn is not None and phost.enabled("safety") else None
    simple = simple_access.SimpleAccess(store, circles=lambda account: (safety_service("circles") or (lambda a: []))(account))
    app.state.simple_access = simple
    simple_access.attach(app, store, simple, radios, location, lambda: layers.list(False), lambda: safety_service("status"),
                         need_simple, admin, auth.accounts, store.audit, hub)
    lock_routes.attach(app, store, lock, viewer, admin)
    sharing_routes.attach(app, store, hub, radios, gateway, kinds, people_view, ways_to, viewer, operator, admin)
    from ..services.hearme import HearMe
    hearme = HearMe(store, radios, history, me_of=history.me_of, channels=radios.channels)
    app.state.hearme = hearme
    hearme_routes.attach(app, store, hearme, viewer, operator, RadioError)

    # ---- live events
    @app.websocket("/ws")
    async def ws(sock: WebSocket):
        if not same_site(sock) or not auth.who(token_of(sock)):
            await sock.close(1008)
            return
        await sock.accept()
        send = sock.send_text

        async def send_in_time(text):                # a page that stops reading is let go, not waited on for ever
            try:
                await asyncio.wait_for(send(text), WS_SEND_S)
            except asyncio.TimeoutError:
                raise RuntimeError("the page stopped reading") from None
        sock.send_text = send_in_time
        q = asyncio.Queue(maxsize=500)
        q.dropped = False
        hub.clients.add(q)
        tok = token_of(sock)
        who = auth.who(tok)

        def still():                                 # signed out, disabled, expired or a changed role: no more events
            now = auth.who(tok)
            return bool(now) and now["role"] == who["role"]
        try:
            if who["role"] in SIMPLE_ROLES:              # adult and kid: only the events they may see (api/simple_access.py)
                if not await simple_access.filtered_socket(sock, q, who, simple, still, SESSION_CHECK_S):
                    await sock.close(1013)
                return
            for rid, p in host.radios.items():
                await sock.send_text(json.dumps({"radio": rid, "kind": "status", "data": p.status, "t": time.time()}))
            checked = time.monotonic()
            # ?batch=1 (the page): everything waiting goes in one frame, one event per line, so a busy server sends
            # fewer and larger frames instead of falling behind; without it, one event per frame as always
            batch = sock.query_params.get("batch") == "1"
            while not q.dropped:
                try:
                    msg = await asyncio.wait_for(q.get(), SESSION_CHECK_S)
                except asyncio.TimeoutError:
                    msg = None
                if time.monotonic() - checked >= SESSION_CHECK_S:      # also when no event comes
                    if not still():
                        await sock.close(1008)
                        return
                    checked = time.monotonic()
                if msg is None:
                    continue
                msgs = [msg]
                while len(msgs) < WS_BATCH_MOST:             # what else is already waiting: no timer, no wait
                    try:
                        msgs.append(q.get_nowait())
                    except asyncio.QueueEmpty:
                        break
                if batch:
                    await sock.send_text("\n".join(msgs))   # JSON never holds a bare newline: the lines split cleanly
                else:
                    for m in msgs:
                        await sock.send_text(m)
            await asyncio.wait_for(sock.close(1013), 5)
        except (WebSocketDisconnect, RuntimeError, asyncio.TimeoutError):
            pass
        finally:
            hub.clients.discard(q)

    # ---- the server parts of the built-in plugins answer only while their plugin is enabled
    PARTS = (("/api/provision", "provision"), ("/api/takadmin", "takadmin"), ("/api/otsadmin", "otsadmin"), ("/api/ftsadmin", "ftsadmin"), ("/api/voice", "voice"), ("/api/video", "video"), ("/api/takstress", "takstress"), ("/api/takserver", "takserver"))

    @app.middleware("http")
    async def plugin_parts(request: Request, call_next):
        path = request.url.path
        for prefix, pid in PARTS:
            if path.startswith(prefix) and (len(path) == len(prefix) or path[len(prefix)] in "/s") and not plugins.on(pid):
                return JSONResponse({"detail": "The plugin \"%s\" is disabled." % BUILT.get(pid, {}).get("name", pid)}, status_code=404)
        for prefix, pid in phost.gates():
            if path.startswith(prefix) and (len(path) == len(prefix) or path[len(prefix)] in "/?") and not phost.enabled(pid):
                e = phost.entries.get(pid)                # its name as people see it, not its id
                return JSONResponse({"detail": "The plugin \"%s\" is disabled." % ((e.manifest.get("name") if e else None) or pid)}, status_code=404)
        return await call_next(request)

    # ---- languages: files of sentences, shipped in meshfu/lang/ or added in <data folder>/lang/ (the page is written in US English)
    LANG_DIRS = (os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "lang"), os.path.join(cfg.data_dir, "lang"))

    def lang_file(code):
        if not re.fullmatch(r"[A-Za-z]{2,3}(-[A-Za-z0-9]{2,8})?", code or ""):
            return None
        for folder in reversed(LANG_DIRS):               # one added on this server stands in for the one that ships
            path = os.path.join(folder, code + ".json")
            if os.path.isfile(path) and os.path.getsize(path) < 2 * 1024 * 1024:
                return path
        return None

    @app.get("/api/lang")
    def lang_list():
        """The languages on offer. No sign-in: the sign-in page is in a language too."""
        out = {"en-US": "English (US)"}
        for folder in LANG_DIRS:
            for n in sorted(os.listdir(folder)) if os.path.isdir(folder) else []:
                code = n[:-5]
                if n.endswith(".json") and lang_file(code):
                    try:
                        with open(lang_file(code), encoding="utf-8") as fh:
                            out[code] = str(json.load(fh).get("_name") or code)[:60]
                    except (OSError, ValueError):
                        pass
        return [{"code": k, "name": v} for k, v in out.items()]

    @app.get("/api/lang/{code}")
    def lang_words(code: str):
        """The sentences of one language for the page."""
        path = lang_file(code)
        if not path:
            raise HTTPException(404, "That language is not available on this server.")
        try:
            with open(path, encoding="utf-8") as fh:
                return {k: v for k, v in json.load(fh).items() if isinstance(k, str) and isinstance(v, str) and not k.startswith("_")}
        except (OSError, ValueError):
            raise HTTPException(404, "That language file cannot be read.")

    # ---- diagnostics of the server itself, for the Monitor page
    started_at = time.time()

    @app.get("/api/diagnostics")
    def diagnostics_system(who=viewer):
        """This server's state: version, machine, memory, radios, database and disk."""
        import platform, shutil, sys
        from ..drivers.host import proc_use
        now = time.time()
        rad = []
        for r in store.radios():
            p = host.get(r["id"])
            last = store._one("SELECT MAX(t) AS t FROM packets WHERE radio_id=?", (r["id"],))["t"]
            recent = store._one("SELECT COUNT(*) AS n, SUM(dir='tx') AS tx FROM packets WHERE radio_id=? AND t>=?", (r["id"], now - 300))
            use = proc_use(p.proc.pid) if p is not None and getattr(p, "proc", None) is not None and p.proc.returncode is None else None
            rad.append({"id": r["id"], "label": r.get("label") or r["id"], "protocol": r["protocol"], "state": (p.status if p else {}).get("state"), "error": (p.status if p else {}).get("error"),
                        "restarts": p.restarts if p else 0, "connected_for_s": int(now - p.status["connected_at"]) if p and p.status.get("connected_at") and p.status.get("state") == "connected" else None,
                        "last_packet_s": None if last is None else int(now - last), "packets_5min": recent["n"] or 0, "sent_5min": recent["tx"] or 0, "process": use,
                        "nodes": store._one("SELECT COUNT(*) AS n FROM nodes WHERE radio_id=?", (r["id"],))["n"]})
        tables = {t: store._one("SELECT COUNT(*) AS n FROM %s" % t)["n"] for t in ("packets", "messages", "nodes", "positions", "metrics", "audit")}
        disk = shutil.disk_usage(cfg.data_dir)
        db_bytes = sum(os.path.getsize(cfg.db_path + ext) for ext in ("", "-wal") if os.path.exists(cfg.db_path + ext))
        fix = location.best
        checks = []
        if dark["on"]:
            checks.append({"level": "info", "text": "MeshFu is dark: no radio is connected and nothing is fetched from outside."})
        for x in rad:
            if x["state"] == "error":
                checks.append({"level": "bad", "text": "%s: %s" % (x["label"], x["error"] or "connection error")})
            elif x["state"] == "connected" and x["last_packet_s"] is not None and x["last_packet_s"] > 1800:
                checks.append({"level": "warn", "text": "%s is connected but has heard nothing for %d minutes." % (x["label"], x["last_packet_s"] // 60)})
            if x["restarts"] > 3:
                checks.append({"level": "warn", "text": "%s: its driver has restarted %d times since the server started." % (x["label"], x["restarts"])})
        if disk.free < 1024 ** 3:
            checks.append({"level": "bad", "text": "Less than 1 GB of disk space is free in the data folder."})
        if not fix:
            checks.append({"level": "info", "text": "The server has no position. Distance-based features and wardriving need one."})
        return {"version": __version__, "python": platform.python_version(), "system": platform.system() + " " + platform.machine(), "uptime_s": int(now - started_at), "https": bool(cfg.tls_cert),
                "pages_open": len(hub.clients), "radios": rad, "tables": tables, "database_bytes": db_bytes, "disk_free_bytes": disk.free, "disk_total_bytes": disk.total,
                "tile_cache": layers.cache_size(), "dark": dark["on"], "position": {"source": fix.get("source"), "age_s": int(now - (fix.get("t") or now))} if fix else None,
                "plugins_enabled": sum(1 for p in plugins.list() if p["enabled"]), "schema": store.version(), "checks": checks}

    # ---- the other services MeshFu uses, and a check of this server's network (services/netcheck.py)
    def services_view():
        """The services as set, each with what MeshFu uses by itself when no address was set (its built-in default): a
        sentence, and the address where there is one of its own (Plan and print's route planner, on this machine)."""
        v = services.view()
        plan = bool(phost.enabled("plan")) if "plan" in phost.entries else False
        own = {"tiles": {"text": "The base maps under Map layers: online maps, and offline maps added there.", "value": ""},
               "router": {"text": "The route planner of Plan and print, on this machine, while it runs." if plan else "The route planner of Plan and print, once that plugin is installed and its planner is set up.",
                          "value": "http://127.0.0.1:17777" if plan else ""},
               "printer": {"text": "Plan and print makes the map sheets itself.", "value": ""}}
        for n, b in own.items():
            if n in v:
                v[n]["builtin"] = b
        return v

    def services_changed(who_name, what, before):
        after = services_view()
        if before.get("tiles", {}).get("value") != after["tiles"]["value"]:
            layers.clear_cache("server")                    # tiles kept from the tile server used before
            hub.publish(None, "layers", None)
        hub.publish(None, "services", None)
        store.audit(who_name, "service settings", what)
        return after

    @app.get("/api/services")
    def services_get(who=admin):
        """The map tiles, route engine and map print service in use: each with its start-up value and where the one in
        force comes from (startup, here, none)."""
        return services_view()

    @app.put("/api/services/{name}")
    def services_put(name: str, body: dict = Body(...), who=admin):
        """Set a service's address here, in force at once: {value, attribution?}. An empty value means none."""
        before = services.view()
        try:
            services.set(name, body.get("value"), body.get("attribution"))
        except netcheck.ServiceError as e:
            raise HTTPException(400 if name in netcheck.NAMES else 404, str(e))
        return services_changed(who["name"], "%s set to %s" % (name, services.view()[name]["value"] or "none"), before)

    @app.delete("/api/services/{name}")
    def services_reset(name: str, who=admin):
        """Back to the start-up value (or none) for one service."""
        before = services.view()
        try:
            services.reset(name)
        except netcheck.ServiceError as e:
            raise HTTPException(404, str(e))
        return services_changed(who["name"], "%s back to the default" % name, before)

    @app.delete("/api/services")
    def services_reset_all(who=admin):
        """Every service back to its start-up value (or none)."""
        before = services.view()
        services.reset()
        return services_changed(who["name"], "all back to the defaults", before)

    @app.post("/api/services/{name}/test")
    async def services_test(name: str, body: dict = Body(default={}), who=admin):
        """Whether a service answers, at the address given ({value}) or the one in force: {ok, ms, status, why}."""
        try:
            return await asyncio.to_thread(services.test, name, body.get("value"), 5.0, dark["on"])
        except netcheck.ServiceError as e:
            raise HTTPException(400 if name in netcheck.NAMES else 404, str(e))

    @app.get("/api/network-check")
    async def network_check(who=admin):
        """This server's addresses and default route, and whether each radio with a network address and each service
        answers, from which address, and why not. While dark nothing outside is probed."""
        return await asyncio.to_thread(netcheck.network_check, store.radios(), services.view(), 3.0, dark["on"])

    # ---- which devices the container may use, through the device helper on the machine (services/hostdevices.py)
    from ..services.hostdevices import HostDevices
    host_devices = HostDevices(cfg.data_dir, store)

    @app.get("/api/host-devices")
    def host_devices_get(who=admin):
        """Whether the device helper is installed and enabled here, the kinds of devices, which the container has now,
        and the last change asked for."""
        return host_devices.view()

    @app.put("/api/host-devices")
    def host_devices_put(body: dict = Body(...), who=admin):
        """{enabled: bool} switches asking the helper on or off (off at first); {devices: [kinds]} asks for those kinds
        (MeshFu then restarts with them)."""
        if "enabled" in body:
            host_devices.set_enabled(bool(body["enabled"]))
            store.audit(who["name"], "device helper", "enabled" if body["enabled"] else "disabled")
        if "devices" in body:
            try:
                v = host_devices.ask(body["devices"])
            except ValueError as e:
                raise HTTPException(409, str(e))
            store.audit(who["name"], "devices asked of the device helper", ", ".join(map(str, body["devices"])) or "USB serial only")
            return v
        return host_devices.view()

    @app.get("/api/devices-check")
    async def devices_check(who=admin):
        """What MeshFu can reach of the computer it runs on: serial ports, Bluetooth, the cellular modem, GPS, printers,
        Docker and SDR receivers, each with what to do where it is out of reach (services/devices.py). Opens no port."""
        rs = [{"label": r["label"], "conn": r["conn"], "state": ((host.get(r["id"]).status or {}).get("state") if host.get(r["id"]) else None)}
              for r in store.radios()]
        return await devices.check(rs, location.conf)

    # ---- the server's own settings and upkeep (services/upkeep.py)
    app.state.upkeep = upkeep
    app.state.station_id = station_id

    def about_view():
        return upkeep.about(__version__, page_build(), API_LEVEL, started_at)

    @app.get("/api/upkeep")
    def upkeep_get(who=viewer):
        """Upkeep settings, what is kept and the radio kinds (counts and settings for administrators)."""
        return dict(upkeep.view(), protocols={k: v for k, v in kinds().items() if k != "demo" or cfg.demo}, counts=upkeep.counts()) if who["role"] == "admin" else upkeep.public()

    @app.put("/api/upkeep")
    async def upkeep_set(body: dict = Body(...), who=admin):
        """Change the server's settings: what is kept and for how long, and which radio kinds are enabled."""
        try:
            on, off = upkeep.configure(body, [k for k in kinds() if k != "demo" or cfg.demo])
        except ValueError as e:
            raise HTTPException(400, str(e))
        await kinds_apply(on, off)
        store.audit(who["name"], "server settings saved", ", ".join(sorted(k for k in body if k in upkeep.conf))[:200])
        return upkeep_get(who)

    def kind_spec(kind):
        return next((e.manifest["protocols"].get(kind) for e in phost.entries.values() if kind in e.manifest["protocols"]), None) or {}

    def kinds_view():
        rows = upkeep.kinds({k: v for k, v in kinds().items() if k != "demo" or cfg.demo})
        for row in rows:
            row["services"] = kind_spec(row["id"]).get("services") or []
        return rows

    async def kinds_apply(on, off):
        for r in store.radios():
            p = host.get(r["id"])
            if p is None:
                continue
            if r["protocol"] in off:
                await p.stop()
            elif r["protocol"] in on and r["enabled"] and not dark["on"]:
                p.start()
        if on or off:
            hub.publish(None, "radios", None)

    @app.get("/api/kinds")
    def kinds_get(who=viewer):
        """The kinds of radio and feed, and which are switched on."""
        return kinds_view()

    @app.post("/api/kinds/{kind}")
    async def kinds_on(kind: str, body: dict = Body(default={}), who=admin):
        """Enable a kind of radio. A kind with conditions of use needs {"accept": true}."""
        if kind not in kinds() or (kind == "demo" and not cfg.demo):
            raise HTTPException(404, "Unknown radio type.")
        try:
            on, off = upkeep.configure({"protocols_on": sorted(set(upkeep.conf["protocols_on"]) | {kind}), "accept": [kind] if body.get("accept") else []}, list(kinds()))
        except ValueError as e:
            raise HTTPException(400, str(e))
        provider = phost.protocols().get(kind)
        if provider and not phost.enabled(provider[0]):
            phost.enable(provider[0], [], who["name"])
            hub.publish(None, "plugins", None)
        await kinds_apply(on, off)
        store.audit(who["name"], "kind of radio switched on", kind + (" (its conditions of use accepted)" if body.get("accept") else ""))
        return kinds_view()

    @app.delete("/api/kinds/{kind}")
    async def kinds_off(kind: str, who=admin):
        """Disable a kind of radio."""
        if kind not in kinds():
            raise HTTPException(404, "Unknown radio type.")
        on, off = upkeep.configure({"protocols_on": sorted(set(upkeep.conf["protocols_on"]) - {kind})}, list(kinds()))
        await kinds_apply(on, off)
        store.audit(who["name"], "kind of radio switched off", kind)
        return kinds_view()

    @app.get("/api/upkeep/log")
    def upkeep_log(after: int = 0, level: str = "debug", who=admin):
        """The server log (?after= the last line read, ?level=)."""
        return upkeep.log(after, level)

    @app.get("/api/upkeep/log.txt")
    def upkeep_log_text(who=admin):
        """Download the server log as a text file."""
        return Response(upkeep.log_text(), media_type="text/plain", headers={"Content-Disposition": 'attachment; filename="meshfu-log-%s.txt"' % time.strftime("%Y%m%d-%H%M")})

    @app.get("/api/upkeep/alerts")
    def upkeep_alerts(who=viewer):
        """The current alerts."""
        return list(upkeep.alerts)

    @app.post("/api/upkeep/tidy")
    def upkeep_tidy(body: dict = Body(...), who=admin):
        """Remove what is past its keeping time now ({dry_run: true}: only count it)."""
        out = upkeep.tidy(dry_run=bool(body.get("dry_run")))
        if not out["dry_run"]:
            store.audit(who["name"], "retention applied", json.dumps({k: v for k, v in out.items() if k != "dry_run"}))
        return out

    @app.get("/api/upkeep/about")
    def upkeep_about(who=viewer):
        """About this server: version, plugins and the parts it is built from."""
        return about_view()

    @app.get("/api/upkeep/licenses")
    def upkeep_licenses(who=viewer):
        """The licenses of the parts MeshFu is built from."""
        from .. import licenses
        return licenses.summary()

    @app.get("/api/upkeep/licenses.txt")
    def upkeep_licenses_text(who=viewer):
        """Download the licenses and notices as a text file."""
        from .. import licenses
        return Response(licenses.notices(), media_type="text/plain; charset=utf-8", headers={"Content-Disposition": 'attachment; filename="meshfu-licenses-and-notices.txt"'})

    @app.get("/api/upkeep/export")
    def upkeep_export(days: float | None = None, who=admin):
        """Download the nodes, people and messages as one JSON file (?days= the last days only)."""
        store.audit(who["name"], "data exported", "nodes, people and messages")
        return Response(json.dumps(upkeep.export(days), default=str), media_type="application/json",
                        headers={"Content-Disposition": 'attachment; filename="meshfu-export-%s.json"' % time.strftime("%Y%m%d-%H%M")})

    @app.post("/api/upkeep/merge")
    async def upkeep_merge(request: Request, who=admin):
        """Merge a data file exported from another MeshFu server into this one."""
        raw = await request.body()
        if len(raw) > 512 * 1024 ** 2:
            raise HTTPException(413, "That file is larger than 512 MB.")
        try:
            out = await asyncio.get_running_loop().run_in_executor(None, lambda: upkeep.merge(json.loads(raw)))
        except ValueError as e:
            raise HTTPException(400, str(e) if "MeshFu" in str(e) else "That is not a MeshFu export file.")
        store.audit(who["name"], "data merged", json.dumps({k: v for k, v in out.items() if k != "radios"}))
        hub.publish(None, "people", None)
        return out

    @app.get("/api/upkeep/snapshot")
    def upkeep_snapshot(who=admin):
        """Download a snapshot of the settings and state, for a support request."""
        return Response(json.dumps(upkeep.snapshot(about_view()), indent=1, default=str), media_type="application/json",
                        headers={"Content-Disposition": 'attachment; filename="meshfu-snapshot-%s.json"' % time.strftime("%Y%m%d-%H%M")})

    @app.get("/api/upkeep/bundle")
    def upkeep_bundle(who=admin):
        """Download a support bundle: the log, the snapshot and the diagnostics in one file."""
        store.audit(who["name"], "support bundle downloaded", "")
        return Response(upkeep.bundle(about_view()), media_type="application/zip", headers={"Content-Disposition": 'attachment; filename="meshfu-support-%s.zip"' % time.strftime("%Y%m%d-%H%M")})

    # ---- report a bug (services/bugs.py): for anyone signed in; kept here for the administrator, sent nowhere
    from ..services.bugs import Bugs, BugError, ISSUES
    bugs = Bugs(cfg.data_dir if cfg.db_path != ":memory:" else "", upkeep)
    app.state.bugs = bugs

    @app.post("/api/bugs")
    def bug_report(body: dict = Body(...), who=viewer):
        """Report a problem; the server's state is added to the report."""
        try:
            row = bugs.report(who, body, about_view())
        except BugError as e:
            raise HTTPException(400, str(e))
        store.audit(who["name"], "bug report filed", row["id"])
        if who["role"] != "admin":
            upkeep.alert("bug:" + row["id"], "bug", "info", "Bug report filed", "%s filed a bug report. It is under Settings, About." % who["name"], once=False)
        return dict(row, issues=ISSUES)

    @app.get("/api/bugs")
    def bug_list(who=viewer):
        """The problem reports (an administrator sees all; others their own)."""
        return {"reports": bugs.list(None if who["role"] == "admin" else who["name"]), "issues": ISSUES}

    @app.get("/api/bugs/{rid}.zip")
    def bug_get(rid: str, who=viewer):
        """Download a problem report."""
        path = bugs.path(rid, None if who["role"] == "admin" else who["name"])
        if not path:
            raise HTTPException(404, "Report not found.")
        return FileResponse(path, media_type="application/zip", filename="meshfu-bug-%s.zip" % rid)

    @app.get("/api/bugs/{rid}/issue")
    def bug_issue(rid: str, who=viewer):
        """A problem report written up as an issue, to copy."""
        doc = bugs.issue(rid, None if who["role"] == "admin" else who["name"])
        if not doc:
            raise HTTPException(404, "No such report, or it was made before reports had a GitHub document.")
        return doc

    @app.get("/api/bugs/{rid}.md")
    def bug_issue_file(rid: str, who=viewer):
        """Download a problem report written up as an issue (Markdown)."""
        doc = bugs.issue(rid, None if who["role"] == "admin" else who["name"])
        if not doc:
            raise HTTPException(404, "Report not found.")
        return Response(doc["markdown"], media_type="text/markdown; charset=utf-8", headers={"Content-Disposition": 'attachment; filename="meshfu-bug-%s.md"' % rid})

    @app.delete("/api/bugs/{rid}")
    def bug_remove(rid: str, who=admin):
        """Remove a problem report."""
        bugs.remove(rid)
        return {"reports": bugs.list()}

    @app.post("/api/upkeep/clear")
    def upkeep_clear(body: dict = Body(...), who=admin):
        """Clear stored data: {what, radio (optional), confirm: "DELETE"}."""
        what, radio_id = str(body.get("what") or ""), body.get("radio") or None
        if what not in CLEARS:
            raise HTTPException(400, "Unknown data type.")
        if body.get("confirm") != "DELETE":
            raise HTTPException(400, "Type DELETE to confirm.")
        if radio_id:
            radio_or_404(radio_id)
        n = upkeep.clear(what, radio_id)
        store.audit(who["name"], "data cleared", "%s%s: %d rows" % (what, (" of " + radio_id) if radio_id else "", n))
        for kind in ("people", "incidents", "waypoints", "cleared"):
            hub.publish(radio_id if kind == "cleared" else None, kind, None)
        return {"rows": n, "counts": upkeep.counts()}

    @app.get("/api/incidents.csv")
    def incidents_csv(who=viewer):
        """Download the incidents as a CSV file."""
        import csv, io
        cols = ["id", "t", "radio_id", "channel", "peer", "from_id", "from_name", "mine", "severity", "codes", "words", "text", "pax", "lat", "lon", "drill", "state", "acks", "last_t", "note"]
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(cols)
        for r in store._all("SELECT * FROM incidents ORDER BY t"):
            r = dict(r, t=time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(r["t"] or 0)), last_t=time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(r["last_t"] or 0)))
            w.writerow([csv_cell(r[c]) for c in cols])
        return Response(buf.getvalue(), media_type="text/csv", headers={"Content-Disposition": 'attachment; filename="incidents.csv"'})

    @app.get("/api/radios/{radio_id}/rf")
    def radio_rf(radio_id: str, hours: float = 24, who=viewer):
        """Signal and noise over the last hours on this radio (?hours=, up to 168)."""
        radio_or_404(radio_id)
        return diagnostics.rf(store, radio_id, max(1, min(hours, 168)), my_id(radio_id))

    # ---- the TAK Server plugin (services/takserver.py): MeshFu as a user of a standard TAK Server
    async def ts(fn, *a, **k):
        if dark["on"]:
            raise HTTPException(503, "MeshFu is dark: nothing is sent to the TAK Server.")
        try:
            return await takserver.run(fn, *a, **k)
        except TakServerError as e:
            raise HTTPException(400, str(e))

    @app.get("/api/takserver")
    def takserver_view(who=viewer):
        """The connection to a TAK Server: settings, certificate and the CoT stream."""
        return dict(takserver.view(), stream=tak.view()["relay"], stream_note=tak.note.get("relay", ""))

    @app.put("/api/takserver")
    async def takserver_set(body: dict = Body(...), who=admin):
        """Set the TAK Server to connect to: {host, ports}."""
        try:
            c = takserver.set_server(body)
        except (TakServerError, ValueError) as e:
            raise HTTPException(400, str(e))
        store.audit(who["name"], "TAK Server settings changed", c["host"])
        return takserver.view()

    @app.post("/api/takserver/probe")
    async def takserver_probe(body: dict = Body(...), who=admin):
        """Check that the TAK Server answers and read its certificate: {port}."""
        c = takserver.conf()
        return await ts(takserver.probe, c["host"], int(body.get("port") or c["enroll_port"]))

    @app.post("/api/takserver/accept")
    def takserver_accept(body: dict = Body(...), who=admin):
        """Trust the TAK Server's certificate: {fingerprint}."""
        try:
            takserver.accept(body.get("fingerprint"))
        except TakServerError as e:
            raise HTTPException(400, str(e))
        store.audit(who["name"], "TAK Server certificate accepted", str(body.get("fingerprint"))[:95])
        return takserver.view()

    @app.post("/api/takserver/enroll")
    async def takserver_enroll(body: dict = Body(...), who=admin):
        """Get a certificate from the TAK Server with a user name and password: {user, password}."""
        out = await ts(takserver.enroll, body.get("user"), body.get("password"))
        store.audit(who["name"], "enrolled with the TAK Server", "user %s" % out["user"])
        return out

    @app.post("/api/takserver/files")
    async def takserver_files(request: Request, kind: str, who=admin):
        """Upload a client certificate (kind=client, .p12) or a trust store (kind=trust); its password in the X-Password
        header, percent-encoded (never in the address, which access logs keep)."""
        from urllib.parse import unquote
        password = unquote(request.headers.get("x-password", ""))
        data = await body_at_most(request, 1024 * 1024, "Upload a client certificate (.p12) or a trust store (.p12 or .pem).", 400)
        if kind not in ("client", "trust") or not data or len(data) > 1024 * 1024:
            raise HTTPException(400, "Upload a client certificate (.p12) or a trust store (.p12 or .pem).")
        out = await ts(takserver.import_files, **({"client_p12": data, "client_password": password} if kind == "client" else {"trust": data, "trust_password": password}))
        store.audit(who["name"], "TAK Server %s uploaded" % ("client certificate" if kind == "client" else "trust store"), "")
        return out

    @app.delete("/api/takserver")
    async def takserver_forget(who=admin):
        """Remove MeshFu's certificate for the TAK Server and stop the stream."""
        store.audit(who["name"], "TAK Server certificate removed", "")
        await tak.configure({"relay": {"on": False}})
        return takserver.forget()

    @app.post("/api/takserver/stream")
    async def takserver_stream(body: dict = Body(...), who=admin):
        """Start or stop the CoT stream to the server (it is the gateway's relay, pointed at the server with our certificate)."""
        c = takserver.conf()
        if body.get("on") and not takserver.has_cert():
            raise HTTPException(400, "MeshFu has no certificate for this server yet.")
        await tak.configure({"relay": {"on": bool(body.get("on")), "host": c["host"], "port": c["stream_port"], "tls": True}})
        store.audit(who["name"], "TAK Server stream " + ("started" if body.get("on") else "stopped"), c["host"])
        return dict(takserver.view(), stream=tak.view()["relay"], stream_note=tak.note.get("relay", ""))

    @app.get("/api/takserver/info")
    async def takserver_info(who=viewer):
        """What the TAK Server says about itself: version, groups and contacts."""
        out = {}
        for key, fn in (("version", takserver.version), ("groups", takserver.groups), ("contacts", takserver.contacts)):
            try:
                out[key] = await takserver.run(fn) if not dark["on"] else None
            except TakServerError as e:
                out[key], out["problem"] = None, str(e)
        return out

    @app.put("/api/takserver/groups")
    async def takserver_groups(body: dict = Body(...), who=admin):
        """Choose MeshFu's groups on the TAK Server: {groups}."""
        return await ts(takserver.set_groups, body.get("groups") or [])

    @app.get("/api/takserver/packages")
    async def takserver_packages(who=viewer):
        """The data packages on the TAK Server."""
        return await ts(takserver.packages)

    @app.get("/api/takserver/packages/{digest}")
    async def takserver_package(digest: str, name: str = "package.zip", who=viewer):
        """Download a data package from the TAK Server (?name= the file name)."""
        data, kind = await ts(takserver.package_get, digest)
        safe = re.sub(r"[^A-Za-z0-9._ -]", "_", name)[:100] or "package.zip"
        return Response(data, media_type="application/octet-stream", headers={"Content-Disposition": 'attachment; filename="%s"' % safe, "X-Content-Type-Options": "nosniff"})

    @app.post("/api/takserver/packages")
    async def takserver_upload(request: Request, name: str = "", route: int | None = None, who=operator):
        """Upload a data package: a .zip sent in the request, or (with route=ID) a saved route packed for TAK."""
        if route is not None:
            r = maps.route(route)
            if not r:
                raise HTTPException(404, "Route not found.")
            name, data = "%s.zip" % re.sub(r"[^A-Za-z0-9_-]+", "_", r["name"]), tak_package(r["name"], {"%s.kml" % re.sub(r"[^A-Za-z0-9_-]+", "_", r["name"]): kml(r).encode(), "%s.gpx" % re.sub(r"[^A-Za-z0-9_-]+", "_", r["name"]): gpx(r).encode()})
        else:
            from ..services.takserver import MAX_PACKAGE
            data = await body_at_most(request, MAX_PACKAGE, "A data package can be at most 64 MB.")
        digest = await ts(takserver.package_put, name, data)
        store.audit(who["name"], "data package uploaded to the TAK Server", name)
        return {"hash": digest, "name": name}

    @app.get("/api/takserver/missions")
    async def takserver_missions(who=viewer):
        """The missions on the TAK Server."""
        return await ts(takserver.missions)

    @app.get("/api/takserver/missions/{name}")
    async def takserver_mission(name: str, who=viewer):
        """One mission on the TAK Server, with its contents."""
        return await ts(takserver.mission, name)

    @app.post("/api/takserver/missions")
    async def takserver_mission_create(body: dict = Body(...), who=operator):
        """Create a mission on the TAK Server: {name, description}."""
        out = await ts(takserver.mission_create, body.get("name"), body.get("description") or "")
        store.audit(who["name"], "mission created on the TAK Server", out["name"])
        return out

    @app.put("/api/takserver/missions/{name}/subscription")
    async def takserver_subscribe(name: str, body: dict = Body(...), who=operator):
        """Subscribe to a mission or stop: {on}."""
        await ts(takserver.mission_subscribe, name, bool(body.get("on", True)))
        return {"ok": True}

    @app.put("/api/takserver/missions/{name}/contents")
    async def takserver_mission_add(name: str, body: dict = Body(...), who=operator):
        """Add a data package to a mission: {hash}."""
        return await ts(takserver.mission_add, name, str(body.get("hash") or ""))

    # ---- boundaries and marks people draw on the map (a flood, a fire line, a damage path, a closed area)
    DRAW_KINDS = {"flood": ("Flood", "#2563eb"), "wildfire": ("Wildfire", "#dc2626"), "storm": ("Storm or tornado damage", "#7c3aed"), "hazard": ("Hazard", "#d97706"),
                  "closed": ("Closed area or road", "#111827"), "search": ("Search area", "#0d9488"), "safe": ("Safe area or shelter", "#16a34a"), "other": ("Other", "#d0245a")}

    def drawing_geometry(g):
        ok = lambda p: isinstance(p, (list, tuple)) and len(p) >= 2 and all(isinstance(v, (int, float)) for v in p[:2]) and abs(p[0]) <= 180 and abs(p[1]) <= 90
        if not isinstance(g, dict):
            raise HTTPException(400, "Draw a shape first.")
        t, c = g.get("type"), g.get("coordinates")
        if t == "Point" and ok(c):
            return {"type": "Point", "coordinates": [float(c[0]), float(c[1])]}
        if t == "LineString" and isinstance(c, list) and 2 <= len(c) <= 2000 and all(ok(p) for p in c):
            return {"type": "LineString", "coordinates": [[float(p[0]), float(p[1])] for p in c]}
        if t == "Polygon" and isinstance(c, list) and len(c) == 1 and isinstance(c[0], list) and 4 <= len(c[0]) <= 2000 and all(ok(p) for p in c[0]):
            ring = [[float(p[0]), float(p[1])] for p in c[0]]
            if ring[0] != ring[-1]:
                ring.append(ring[0])
            return {"type": "Polygon", "coordinates": [ring]}
        raise HTTPException(400, "That shape is not valid. An area needs at least three points and a line at least two.")

    def drawings_all():
        feats = []
        for r in store._all("SELECT * FROM drawings ORDER BY id"):
            feats.append({"type": "Feature", "id": r["id"], "geometry": json.loads(r["geometry"]),
                          "properties": {"id": r["id"], "name": r["name"], "kind": r["kind"], "kind_name": DRAW_KINDS.get(r["kind"], DRAW_KINDS["other"])[0],
                                         "color": r["color"] or DRAW_KINDS.get(r["kind"], DRAW_KINDS["other"])[1], "note": r["note"] or "", "who": r["who"], "t": r["t"], "updated": r["updated"]}})
        return {"type": "FeatureCollection", "features": feats, "kinds": {k: {"name": v[0], "color": v[1]} for k, v in DRAW_KINDS.items()}}

    @app.get("/api/drawings")
    def drawings_list(who=viewer):
        """The shapes drawn on the map."""
        return drawings_all()

    @app.post("/api/drawings")
    def drawings_add(body: dict = Body(...), who=operator):
        """Draw a shape on the map: {kind, name, color, geometry, note}."""
        kind = body.get("kind") if body.get("kind") in DRAW_KINDS else "other"
        name = " ".join(str(body.get("name") or "").split())[:60] or DRAW_KINDS[kind][0]
        color = body.get("color") if re.fullmatch(r"#[0-9a-fA-F]{6}", str(body.get("color") or "")) else None
        now = time.time()
        store._run("INSERT INTO drawings (name, kind, color, geometry, note, who, t, updated) VALUES (?,?,?,?,?,?,?,?)",
                   (name, kind, color, json.dumps(drawing_geometry(body.get("geometry"))), str(body.get("note") or "")[:500], who["name"], now, now))
        store.audit(who["name"], "boundary drawn on the map", "%s (%s)" % (name, DRAW_KINDS[kind][0]))
        hub.publish(None, "drawings", {"changed": store._one("SELECT max(id) AS id FROM drawings")["id"]})
        return drawings_all()

    @app.patch("/api/drawings/{drawing_id}")
    def drawings_edit(drawing_id: int, body: dict = Body(...), who=operator):
        """Change a drawn shape."""
        r = store._one("SELECT * FROM drawings WHERE id=?", (drawing_id,))
        if not r:
            raise HTTPException(404, "Drawing not found.")
        name = (" ".join(str(body["name"]).split())[:60] or r["name"]) if "name" in body else r["name"]
        kind = body["kind"] if body.get("kind") in DRAW_KINDS else r["kind"]
        note = str(body["note"])[:500] if "note" in body else r["note"]
        geometry = json.dumps(drawing_geometry(body["geometry"])) if "geometry" in body else r["geometry"]
        store._run("UPDATE drawings SET name=?, kind=?, note=?, geometry=?, updated=? WHERE id=?", (name, kind, note, geometry, time.time(), drawing_id))
        hub.publish(None, "drawings", {"changed": drawing_id})
        return drawings_all()

    @app.delete("/api/drawings/{drawing_id}")
    def drawings_remove(drawing_id: int, who=operator):
        """Remove a drawn shape."""
        r = store._one("SELECT name FROM drawings WHERE id=?", (drawing_id,))
        if r:
            store._run("DELETE FROM drawings WHERE id=?", (drawing_id,))
            store.audit(who["name"], "boundary removed from the map", r["name"])
            hub.publish(None, "drawings", {"removed": drawing_id})
        return drawings_all()

    tak.drawings = drawings_all

    # ---- the TAK stress test plugin (services/takstress.py). Administrators only.
    from ..services.takstress import TakStress, TakStressError
    takstress = TakStress(takserver, lambda: dark["on"])

    @app.get("/api/takstress")
    def takstress_view(who=admin):
        """The TAK load test: its settings and how it goes."""
        return takstress.view()

    @app.post("/api/takstress")
    async def takstress_start(body: dict = Body(...), who=admin):
        """Start the TAK load test: {host, port, clients, seconds}."""
        fix = location.best or {}
        try:
            out = takstress.start(body, fix.get("lat") or 0.0, fix.get("lon") or 0.0)
        except TakStressError as e:
            raise HTTPException(400, str(e))
        store.audit(who["name"], "TAK stress test started", "%s port %s, %s devices, %s s" % (body.get("host"), body.get("port"), body.get("clients"), body.get("seconds")))
        return out

    @app.delete("/api/takstress")
    def takstress_stop(who=admin):
        """Stop the TAK load test."""
        return takstress.stop()

    # ---- the TAK management plugin (services/takadmin.py): the TAK servers that run on this machine. Administrators only.
    from ..services.takadmin import TakAdmin, TakAdminError
    takadmin = TakAdmin(store, cfg.data_dir, vault)
    app.state.takadmin = takadmin

    # ---- export and import of the whole instance's settings (services/instance.py)
    from ..services.instance import Instance, InstanceError
    instance = Instance(store, vault, cfg.data_dir if cfg.db_path != ":memory:" else "", __version__,
                        lambda: [(pid, os.path.join(cfg.data_dir, "plugin-data", pid, "plugin.db"), e.manifest.get("instance", [])) for pid, e in phost.entries.items()])
    app.state.restart = lambda: os.execv(sys.executable, [sys.executable] + sys.argv)      # tests replace it

    @app.post("/api/instance/export")
    def instance_export(body: dict = Body(...), who=admin):
        """This server's settings as one YAML file (no messages, history or binary files). With a passphrase the
        secrets are in it, encrypted with that passphrase; without one there are none."""
        phrase = str(body.get("passphrase") or "")
        if phrase and len(phrase) < 10:
            raise HTTPException(400, "Choose a passphrase of at least 10 characters.")
        text = instance.export(phrase or None)
        store.audit(who["name"], "instance exported", "with secrets" if phrase else "without secrets")
        name = "meshfu-instance-%s.yaml" % time.strftime("%Y-%m-%d")
        return Response(text, media_type="application/yaml; charset=utf-8", headers={"Content-Disposition": 'attachment; filename="%s"' % name})

    @app.post("/api/instance/preview")
    def instance_preview(body: dict = Body(...), who=admin):
        """What an instance file holds, without changing anything: {yaml, passphrase}."""
        try:
            return instance.preview(str(body.get("yaml") or ""), str(body.get("passphrase") or "") or None)
        except InstanceError as e:
            raise HTTPException(400, str(e))

    @app.post("/api/instance/import")
    async def instance_import(body: dict = Body(...), who=admin):
        """Replace this server's settings with an instance file's, then restart: {yaml, passphrase, confirm: "IMPORT"}.
        A full backup of this install is taken first (data/instance-backups/)."""
        if body.get("confirm") != "IMPORT":
            raise HTTPException(400, "Type IMPORT to confirm. This server's settings will be replaced.")
        text, phrase = str(body.get("yaml") or ""), str(body.get("passphrase") or "") or None
        try:
            instance.read(text, phrase)
        except InstanceError as e:
            raise HTTPException(400, str(e))
        if not instance.dir:
            raise HTTPException(400, "This server keeps nothing on disk.")
        folder = os.path.join(cfg.data_dir, "instance-backups")
        os.makedirs(folder, mode=0o700, exist_ok=True)
        backup_path = os.path.join(folder, "before-import-%s.tar.gz" % time.strftime("%Y%m%d-%H%M%S"))
        await asyncio.get_running_loop().run_in_executor(None, install_backup.make, cfg, backup_path)
        store.audit(who["name"], "instance imported", os.path.basename(backup_path))
        await host.close()                                   # no radio keeps running with the old settings
        host.radios.clear()
        try:
            out = instance.apply(text, phrase)
        except Exception as e:                       # applied in part or not at all: the radios are stopped, so restart in any case
            asyncio.get_running_loop().call_later(1.5, app.state.restart)
            if not isinstance(e, InstanceError):
                logging.getLogger("meshfu").exception("instance import failed")
            raise HTTPException(400 if isinstance(e, InstanceError) else 500, "%s The settings from before are in %s." % (
                str(e) if isinstance(e, InstanceError) else "The import failed part-way.", os.path.basename(backup_path)))
        asyncio.get_running_loop().call_later(1.5, app.state.restart)   # after this answer has gone out
        return dict(out, backup=os.path.basename(backup_path), restarting=True)

    # ---- the Provisioner plugin (services/provision.py): kits, sheets with QR codes, and writing a kit into a radio
    from ..services.provision import Provision, ProvisionError
    provision = Provision(store, library, takadmin, maps, radios)
    provision.tak = tak                              # "this server" as the TAK server of a kit: SifuTAK's own
    app.state.provision = provision

    async def provision_job(job):
        try:
            out = job()
            return await out if asyncio.iscoroutine(out) else out
        except (ProvisionError, TakAdminError, RadioError, ValueError) as e:
            raise HTTPException(400, str(e))

    @app.get("/api/provision")
    def provision_view(who=admin):
        """The Provisioner's kits and what they can set up."""
        return provision.view()

    @app.post("/api/provision/kits")
    async def provision_kit(body: dict = Body(...), who=admin):
        """Save a provisioning kit."""
        kit = await provision_job(lambda: provision.save_kit(body))
        store.audit(who["name"], "provisioning kit saved", kit["name"])
        return provision.view()

    @app.delete("/api/provision/kits/{kit_id}")
    def provision_kit_remove(kit_id: str, who=admin):
        """Remove a provisioning kit."""
        provision.remove_kit(kit_id)
        return provision.view()

    @app.post("/api/provision/sheet")
    async def provision_sheet(request: Request, body: dict = Body(...), who=admin):
        """Make a printable sheet with a kit's QR codes and links: {kit, who, tak}."""
        base = str(body.get("base") or "%s://%s" % (request.url.scheme, request.headers.get("host") or ""))
        try:                                         # making a TAK user can take seconds: off the event loop
            sheet = await asyncio.get_running_loop().run_in_executor(None, lambda: provision.sheet(str(body.get("kit") or ""), body.get("who"), base, bool(body.get("tak", True))))
        except (ProvisionError, TakAdminError, RadioError, ValueError) as e:
            raise HTTPException(400, str(e))
        store.audit(who["name"], "provisioning sheet made", "%s for %s (it holds channel keys%s)" % (sheet["kit"], sheet["who"], " and a TAK sign-in" if sheet.get("tak") else ""))
        return sheet

    @app.post("/api/provision/write")
    async def provision_write(body: dict = Body(...), who=admin):
        """Write a kit into a radio: {kit, radio, who}."""
        radio_or_404(str(body.get("radio") or ""))
        out = await provision_job(lambda: provision.write(str(body.get("kit") or ""), body["radio"], body.get("who")))
        store.audit(who["name"], "provisioning kit written to a radio", "%s: %s" % (body["radio"], ", ".join(out["done"])))
        return out

    @app.get("/provision/get/{token}/{index}")
    def provision_get(token: str, index: int):
        """A map file or TAK package behind a sheet's link. No sign-in: the link is the secret, and it ends after a day."""
        if not plugins.on("provision"):
            raise HTTPException(404, "Not found.")
        f = provision.fetch(token, index)
        if not f or not os.path.isfile(f[1]):
            raise HTTPException(404, "This link is not valid or has expired. Ask for a new sheet.")
        return FileResponse(f[1], media_type=f[2], filename=f[0])

    # ---- data packs (services/datapacks.py): translation models and server images for offline installs
    from ..services.datapacks import DataPacks, PackError

    def translate_model(path):
        fn = phost.services.get(("translate", "add_model"))
        if fn is None or not phost.enabled("translate"):
            raise PluginNeeded("translate", "install translation models")
        return fn(path=path)
    datapacks = DataPacks(store, cfg.data_dir, lambda: dark["on"], containers=lambda *a, timeout=600: takadmin._d(*a, timeout=timeout), translate=translate_model)
    app.state.datapacks = datapacks

    @app.get("/api/datapacks")
    def datapacks_view(who=admin):
        """Data packs installed here and those that can be had (this machine's store, or the project's release)."""
        return datapacks.view()

    @app.post("/api/datapacks/get")
    async def datapacks_get(body: dict = Body(...), who=admin):
        """Fetch a data pack and install it, in the background: {"id"}. Its progress is in GET /api/datapacks."""
        pid = str(body.get("id") or "")
        if datapacks.job and datapacks.job.get("state") in ("downloading", "checking", "installing"):
            raise HTTPException(409, "Another data pack is being installed.")
        if pid not in datapacks.catalog():
            raise HTTPException(404, "That data pack isn't available here.")
        if datapacks.catalog()[pid].get("kind") == "translation" and not phost.enabled("translate"):
            raise PluginNeeded("translate", "install translation models")
        datapacks.job = {"id": pid, "state": "downloading", "error": ""}

        def run():
            try:
                meta = datapacks.get(pid)
                store.audit(who["name"], "data pack installed", "%s %s" % (meta["id"], meta.get("version", "")))
            except Exception:
                pass
        asyncio.get_running_loop().run_in_executor(None, run)
        return datapacks.view()

    @app.put("/api/datapacks/file")
    async def datapacks_file(request: Request, who=admin):
        """Install a data pack from a file sent as the body of the request (it may be gigabytes: it is written to disk as it comes)."""
        import tempfile as _tf

        def busy():                                  # two installs at once would write over each other's files and progress
            if datapacks.job and datapacks.job.get("state") in ("downloading", "checking", "installing"):
                raise HTTPException(409, "Another data pack is being installed.")
        busy()
        fd, path = _tf.mkstemp(prefix="upload-", suffix=".mfdata", dir=datapacks._work())
        try:
            with os.fdopen(fd, "wb") as fh:
                async for chunk in request.stream():
                    fh.write(chunk)
            busy()                                   # another may have started while this file came in
            datapacks.job = {"id": "", "state": "checking", "error": ""}
            try:
                meta = await asyncio.get_running_loop().run_in_executor(None, datapacks.install_file, path)
            except PackError as e:
                raise HTTPException(400, str(e))
            store.audit(who["name"], "data pack installed from file", "%s %s" % (meta["id"], meta.get("version", "")))
            return datapacks.view()
        finally:
            if os.path.exists(path):
                os.remove(path)

    async def ta(fn, *a, **k):
        try:
            return await asyncio.to_thread(fn, *a, **k)
        except TakAdminError as e:
            raise HTTPException(400, str(e))

    def manage_routes(base, kind):
        """One management plugin: the same screens and routes, for the servers of one kind."""
        @app.get(base)
        def manage_view(who=admin):
            """The servers of this kind that MeshFu manages, and the container tool it uses."""
            return takadmin.view(kind)

        @app.put(base)
        async def manage_put(body: dict = Body(...), who=admin):
            """Change the management settings: {tool} (the container tool) or {server} (add or change a server)."""
            if "tool" in body:
                await ta(takadmin.set_tool, body["tool"])
            if isinstance(body.get("server"), dict):
                row = await ta(takadmin.save_server, dict(body["server"], kind=kind))
                store.audit(who["name"], "TAK management: server saved", "%s (%s)" % (row["name"], row["kind"]))
            return takadmin.view(kind)

        @app.delete(base + "/{sid}")
        def manage_remove(sid: str, who=admin):
            """Stop managing a server (it keeps running)."""
            try:
                takadmin.of_kind(sid, kind)
            except TakAdminError as e:
                raise HTTPException(400, str(e))
            takadmin.remove_server(sid)
            return takadmin.view(kind)

        @app.get(base + "/{sid}/status")
        async def manage_status(sid: str, who=admin):
            """A managed server's state: its containers and whether they run."""
            await ta(takadmin.of_kind, sid, kind)
            return await ta(takadmin.status, sid)

        @app.post(base + "/{sid}/control")
        async def manage_control(sid: str, body: dict = Body(...), who=admin):
            """Start, stop or restart a managed server or one of its containers: {action, container}."""
            await ta(takadmin.of_kind, sid, kind)
            out = await ta(takadmin.control, sid, body.get("action"), body.get("container"))
            store.audit(who["name"], "TAK management: %s" % body.get("action"), "%s%s" % (sid, " / " + str(body.get("container")) if body.get("container") else ""))
            return out

        @app.get(base + "/{sid}/logs")
        async def manage_logs(sid: str, container: str, lines: int = 200, who=admin):
            """The last lines of a container's log (?container=, ?lines=)."""
            await ta(takadmin.of_kind, sid, kind)
            return await ta(takadmin.logs, sid, container, lines)

        @app.get(base + "/{sid}/health")
        async def manage_health(sid: str, who=admin):
            """Whether a managed server answers."""
            await ta(takadmin.of_kind, sid, kind)
            return await ta(takadmin.health, sid)

        @app.get(base + "/{sid}/people")
        async def manage_people(sid: str, who=admin):
            """The users of a managed server."""
            await ta(takadmin.of_kind, sid, kind)
            if kind == "opentakserver":
                return {"users": await ta(takadmin.ots_users, sid), "certs": []}
            if kind == "freetakserver":
                return {"users": [], "certs": await ta(takadmin.fts_users, sid)}
            return {"users": await ta(takadmin.users, sid), "certs": await ta(takadmin.certs, sid)}

        @app.post(base + "/{sid}/install")
        async def manage_install(sid: str, who=admin):
            """Create a managed server's containers."""
            await ta(takadmin.of_kind, sid, kind)
            out = await ta(takadmin.install, sid)
            store.audit(who["name"], "TAK management: container created", sid)
            return out

        @app.delete(base + "/{sid}/install")
        async def manage_uninstall(sid: str, who=admin):
            """Remove a managed server's containers."""
            await ta(takadmin.of_kind, sid, kind)
            out = await ta(takadmin.uninstall, sid)
            store.audit(who["name"], "TAK management: container removed", sid)
            return out

        @app.get(base + "/{sid}/joining")
        async def manage_joining(sid: str, who=admin):
            """The details people need to join a managed server."""
            await ta(takadmin.of_kind, sid, kind)
            store.audit(who["name"], "Server joining details shown", sid)
            return await ta(takadmin.joining, sid)

        @app.get(base + "/{sid}/streams")
        async def manage_streams(sid: str, who=admin):
            """The streams a managed video server carries."""
            await ta(takadmin.of_kind, sid, kind)
            return await ta(takadmin.streams, sid)

        @app.post(base + "/{sid}/streams/announce")
        async def manage_announce(sid: str, body: dict = Body(...), who=admin):
            """Announce a video stream to the TAK devices and server MeshFu is connected to: {name}."""
            await ta(takadmin.of_kind, sid, kind)
            fix = location.best or {}
            ev = await ta(takadmin.video_event, sid, body.get("name"), fix.get("lat") or 0.0, fix.get("lon") or 0.0)
            if not (tak.clients or tak._relay_writer):
                raise HTTPException(400, "MeshFu is not connected to a TAK server or to TAK devices, so there is no one to tell.")
            await tak._say([ev])
            store.audit(who["name"], "Video stream announced to TAK", str(body.get("name")))
            return {"ok": True}

        @app.post(base + "/{sid}/sign-in")
        async def manage_sign_in(sid: str, body: dict = Body(...), who=admin):
            """Sign in to a managed OpenTAKServer's administration: {user, password, api}."""
            await ta(takadmin.of_kind, sid, kind)
            await ta(takadmin.ots_sign_in, sid, body.get("user"), body.get("password"), body.get("api"))
            store.audit(who["name"], "TAK management: administrator sign-in saved", sid)
            return takadmin.view(kind)

        @app.post(base + "/{sid}/users")
        async def manage_user(sid: str, body: dict = Body(...), who=admin):
            """Add or change a user on a managed server: {name, password, admin, group}. Without a password MeshFu
            makes one up and returns it once; "" leaves the password as it is."""
            await ta(takadmin.of_kind, sid, kind)
            if kind == "opentakserver":
                out = await ta(takadmin.ots_user_set, sid, body.get("name"), body.get("password"), bool(body.get("admin")))
            else:
                out = await ta(takadmin.user_set, sid, body.get("name"), body.get("password"), bool(body.get("admin")), body.get("group"))
            store.audit(who["name"], "TAK management: user saved", "%s on %s" % (out["name"], sid))
            if out.get("password") or body.get("password"):
                out["enroll"] = await ta(takadmin.enroll_code, sid, out["name"], out.get("password") or body.get("password"))
            return out

        @app.delete(base + "/{sid}/users/{name}")
        async def manage_user_delete(sid: str, name: str, who=admin):
            """Remove a user from a managed server."""
            await ta(takadmin.of_kind, sid, kind)
            await ta(takadmin.ots_user_delete if kind == "opentakserver" else takadmin.user_delete, sid, name)
            store.audit(who["name"], "TAK management: user deleted", "%s on %s" % (name, sid))
            return {"ok": True}

        @app.post(base + "/{sid}/certs")
        async def manage_cert(sid: str, body: dict = Body(...), who=admin):
            """Make a client certificate on a managed server (on FreeTAKServer, a user): {name, admin}."""
            await ta(takadmin.of_kind, sid, kind)
            if kind == "freetakserver":
                out = await ta(takadmin.fts_user_add, sid, body.get("name"), body.get("team") or "Cyan", body.get("device") or "mobile")
                store.audit(who["name"], "TAK management: user created", "%s on %s" % (out["name"], sid))
                return out
            out = await ta(takadmin.cert_make, sid, body.get("name"))
            if body.get("admin"):
                await ta(takadmin.cert_admin, sid, out["name"], True)
            store.audit(who["name"], "TAK management: certificate created", "%s on %s" % (out["name"], sid))
            return out

        @app.post(base + "/{sid}/certs/{name}/{action}")
        async def manage_cert_action(sid: str, name: str, action: str, who=admin):
            """Act on a client certificate (official TAK Server: admin, user or revoke; FreeTAKServer: delete)."""
            await ta(takadmin.of_kind, sid, kind)
            if kind == "freetakserver" and action == "delete":
                await ta(takadmin.fts_user_delete, sid, name)
                store.audit(who["name"], "TAK management: user deleted", "%s on %s" % (name, sid))
                return {"ok": True}
            if action not in ("admin", "user", "revoke") or kind != "official":
                raise HTTPException(404, "Action not found.")
            await ta(takadmin.cert_revoke, sid, name) if action == "revoke" else await ta(takadmin.cert_admin, sid, name, action == "admin")
            store.audit(who["name"], "TAK management: certificate %s" % {"admin": "made administrator", "user": "made user", "revoke": "revoked"}[action], "%s on %s" % (name, sid))
            return {"ok": True}

        @app.get(base + "/{sid}/certs/{name}/package")
        async def manage_package(sid: str, name: str, who=admin):
            """Download the data package one TAK device imports to connect to a managed server."""
            await ta(takadmin.of_kind, sid, kind)
            if kind == "freetakserver":
                name, data = await ta(takadmin.fts_package, sid, name)
            else:
                data = await ta(takadmin.package, sid, name)
            store.audit(who["name"], "TAK management: data package downloaded", "%s on %s" % (name, sid))
            return Response(data, media_type="application/zip", headers={"Content-Disposition": 'attachment; filename="%s-%s.zip"' % (sid, name)})

        @app.post(base + "/{sid}/backup")
        async def manage_backup(sid: str, who=admin):
            """Take a backup of a managed server."""
            await ta(takadmin.of_kind, sid, kind)
            out = await ta(takadmin.backup, sid)
            store.audit(who["name"], "TAK management: backup taken", "%s, %s" % (sid, out["file"]))
            return out


    for _base, _kind in (("/api/takadmin", "official"), ("/api/otsadmin", "opentakserver"), ("/api/ftsadmin", "freetakserver"), ("/api/voice", "mumble"), ("/api/video", "mediamtx")):
        manage_routes(_base, _kind)

    # ---- go dark (services/dark.py)
    @app.get("/api/dark")
    def dark_view(who=viewer):
        """Whether the server has gone dark (everything that transmits stopped)."""
        return darkness.view()

    @app.post("/api/dark")
    async def dark_set(body: dict = Body(...), who=operator):
        """Go dark, or come back: {on: true|false}."""
        return await darkness.go(bool(body.get("on")), who["name"])

    def page_build():
        """A short stamp of the page this server serves: it changes whenever the page is rebuilt."""
        try:
            import hashlib
            with open(os.path.join(cfg.static or os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "static"), "index.html"), "rb") as fh:
                return hashlib.sha256(fh.read()).hexdigest()[:12]
        except OSError:
            return ""

    @app.get("/api/tls/authority")
    def tls_authority():
        """The certificate of this server's own authority, for a device to install once so that it trusts the page. No sign-in: it is public by nature."""
        path = os.path.join(cfg.data_dir, "web-tls", "ca.pem")
        if not os.path.isfile(path):
            raise HTTPException(404, "This server does not use its own certificate authority.")
        return FileResponse(path, media_type="application/x-x509-ca-cert", filename="meshfu-authority.crt")

    # ---- place names kept on this machine (services/places.py)
    @app.get("/api/places")
    def places_status(who=viewer):
        """The place lists installed and what they hold."""
        return places.status()

    @app.post("/api/places/fetch")
    def places_fetch(body: dict = Body(...), who=admin):
        """Fetch a list of place names to keep on this server, in the background: {"which": "us"} (the United States,
        from the US Census Bureau) or {"which": "world"} (cities worldwide, from GeoNames); or the municipal
        boundaries of one division, {"which": "bounds:VT"} (from the US Census Bureau), by which a position's
        municipality is named exactly. Its progress is in GET /api/places ("job"). Not while dark."""
        if dark["on"]:
            raise HTTPException(409, "MeshFu is dark, so nothing is fetched.")
        try:
            job = places.fetch_later(str(body.get("which") or ""))
        except ValueError as e:
            raise HTTPException(409 if places.fetching() else 400, str(e))
        store.audit(who["name"], "place names", "fetching: %s" % job["which"])
        return places.status()

    @app.get("/api/places/near")
    def places_near(lat: float, lon: float, limit: int = 10, km: float = 100, who=viewer):
        """The places nearest a point (?lat=, ?lon=, ?limit=, ?km= up to 2000)."""
        return places.near(lat, lon, limit, min(km, 2000))

    @app.get("/api/places/at")
    def places_at(lat: float, lon: float, who=viewer):
        """Where a point is, as well as this server can say: {name, kind, admin, country, by}. by is "boundary" when
        the municipality was found by its line (boundaries for that division are here), "nearest" when it is the
        nearest place by the distance to its center (then km says how far), which can be the wrong one near a boundary.
        {} when nothing is known there."""
        return places.at(lat, lon) or {}

    @app.get("/api/places/divisions")
    def places_divisions(who=viewer):
        """The administrative divisions whose municipal boundaries can be fetched: [{code, name, here: areas kept}]."""
        from ..services.places import DIVISIONS
        have = {b["admin"]: b["areas"] for b in places.status().get("bounds") or []}
        return [{"code": c, "name": n, "here": have.get(c, 0)} for c, (_f, n) in sorted(DIVISIONS.items(), key=lambda kv: kv[1][1])]

    @app.get("/api/places/search")
    def places_search(q: str, lat: float | None = None, lon: float | None = None, limit: int = 20, who=viewer):
        """Find places by name (?q=, near ?lat= and ?lon= when given)."""
        return places.search(q, lat, lon, limit)

    # ---- map layers (services/layers.py): every map the page shows comes through these
    def layer_job(job):
        try:
            return job()
        except LayerError as e:
            raise HTTPException(400, str(e))

    # ---- regions: a base map for an area, downloaded once (services/regions.py)
    @app.get("/api/regions")
    def regions_list(who=viewer):
        """The regions downloaded (name, bounds, detail, build, size, their styles) and the download under way."""
        return {"regions": regions.list(), "job": regions.job(), "maxzoom": REGION_MAXZOOM}

    @app.post("/api/regions/plan")
    async def regions_plan(body: dict = Body(...), who=admin):
        """How large an area would be: {bounds: [w, s, e, n], maxzoom} -> {build, tiles, bytes}. Reads only the planet's directories."""
        try:
            return await asyncio.to_thread(regions.plan, body.get("bounds"), body.get("maxzoom", 14))
        except RegionError as e:
            raise HTTPException(400, str(e))
        except Exception as e:
            raise HTTPException(502, "The Protomaps planet could not be read just now: %s" % (str(e)[:120] or e.__class__.__name__))

    @app.post("/api/regions")
    def regions_start(body: dict = Body(...), who=admin):
        """Download an area's base map: {name, bounds, maxzoom, label}; progress in GET /api/regions."""
        try:
            out = regions.start(body.get("name"), body.get("bounds"), body.get("maxzoom", 14), str(body.get("label") or "")[:80])
        except RegionError as e:
            raise HTTPException(400, str(e))
        store.audit(who["name"], "region download started", str(body.get("name") or "")[:50])
        return out

    @app.delete("/api/regions/{rid}")
    def regions_remove(rid: str, who=admin):
        """Remove a region: its map file and its light and dark styles."""
        try:
            regions.remove(rid)
        except RegionError as e:
            raise HTTPException(404, str(e))
        store.audit(who["name"], "region removed", rid)
        return {"ok": True}

    @app.get("/api/layers")
    def layers_list(who=viewer):
        """The map layers (with the catalog and the cache for administrators)."""
        is_admin = who["role"] == "admin"
        return {"layers": layers.list(is_admin), "types": LAYER_TYPES, "cache": layers.cache_size() if is_admin else None,
                "catalog": [{k: c.get(k) for k in ("key", "name", "type", "role", "attribution", "about", "ahead", "refresh_s", "ahead_tiles", "ahead_mb", "max_age_d")} for c in CATALOG] if is_admin else []}

    @app.post("/api/layers")
    def layers_add(body: dict = Body(...), who=admin):
        """Add a map layer from a tile server or map service. "auth" (optional) signs in to a secured one: {kind: none, basic
        (user, password), bearer (token), header (name, value) or query (name, value: a key added to the address)}. Its
        secret is kept sealed on this server and never returned; the answer says only which kind is set."""
        row = layer_job(lambda: layers.add(body))
        store.audit(who["name"], "map layer added", row["name"] + (" (with sign-in: %s)" % row["auth"]["kind"] if row.get("auth") else ""))
        hub.publish(None, "layers", None)
        return layers.public(row["id"])

    @app.post("/api/layers/file")
    async def layers_add_file(request: Request, name: str, role: str = "", label: str = "", who=admin):
        """Add a map layer from a file sent as the body of the request (?name= the file's name, with its extension)."""
        from uuid import uuid4
        from ..services.layers import FILE_TYPES, MAX_FILE
        ext = os.path.splitext(name or "")[1].lower()
        kind = next((k for k, exts in FILE_TYPES.items() if ext in exts), None)
        if not kind:                                 # the same refusal add_file gives, before anything is read
            row = layer_job(lambda: layers.add_file(name, b"", {}))
        most = MAX_FILE[kind]
        length = request.headers.get("content-length") or ""
        if length.isdigit() and int(length) > most:
            raise HTTPException(413, "That file is too large.")
        # written to a file in the layers folder as it comes (a map file can be gigabytes), never held in memory
        os.makedirs(layers.files, exist_ok=True)
        tmp = os.path.join(layers.files, ".upload-" + uuid4().hex)
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        try:
            n = 0
            with os.fdopen(fd, "wb") as fh:
                async for chunk in request.stream():
                    n += len(chunk)
                    if n > most:
                        raise HTTPException(413, "That file is too large.")
                    await asyncio.to_thread(fh.write, chunk)
        except BaseException:
            os.remove(tmp)
            raise
        row = await asyncio.to_thread(layer_job, lambda: layers.add_file(name, None, {"role": role, "name": label}, src=tmp))   # moves or removes tmp itself
        store.audit(who["name"], "map layer added", "%s (%s file)" % (row["name"], row["type"]))
        hub.publish(None, "layers", None)
        return row

    @app.patch("/api/layers/{layer_id}")
    def layers_edit(layer_id: str, body: dict = Body(...), who=admin):
        """Change a map layer's settings. "auth" sets, changes or removes its sign-in (as when adding; {"kind": "none"}
        removes it). A secret left out or empty keeps the one stored, when the kind stays the same."""
        row = layer_job(lambda: layers.edit(layer_id, body))
        if "auth" in body:
            kind = (body["auth"] or {}).get("kind") if isinstance(body["auth"], dict) else None
            store.audit(who["name"], "map layer sign-in removed" if kind in (None, "", "none") else "map layer sign-in changed", "%s (%s)" % (row.get("name", layer_id), kind or "none"))
        hub.publish(None, "layers", None)
        return layers.public(row["id"]) if any(l["id"] == row.get("id") for l in layers.list(True)) else row

    @app.delete("/api/layers/{layer_id}")
    def layers_remove(layer_id: str, who=admin):
        """Remove a map layer."""
        layer_job(lambda: layers.remove(layer_id))
        store.audit(who["name"], "map layer removed", layer_id)
        hub.publish(None, "layers", None)
        return {"ok": True}

    @app.get("/api/layers/{layer_id}/shapes")
    async def layers_shapes(layer_id: str, w: float = None, s: float = None, e: float = None, n: float = None, who=viewer):
        """A layer's shapes as GeoJSON. For a live layer a plugin offers, give the view: w, s, e, n."""
        if "." in layer_id:                       # a layer a plugin offers
            try:
                o = phost.overlay(layer_id)
                if o["shapes"] is None:
                    raise KeyError(layer_id)
                view = (w, s, e, n) if None not in (w, s, e, n) else None
                return await asyncio.get_running_loop().run_in_executor(None, o["shapes"], view)
            except KeyError:
                raise HTTPException(404, "Layer not found.")
            except Exception as ex:
                raise HTTPException(502, str(ex)[:200] or "The layer could not be drawn.")
        return layer_job(lambda: layers.shapes(layer_id))

    @app.delete("/api/layers/{layer_id}/cache")
    def layers_clear(layer_id: str, who=admin):
        """Empty a map layer's tile cache."""
        layers.clear_cache(layer_id)
        return layers.cache_size()

    @app.post("/api/layers/{layer_id}/ahead")
    async def layers_ahead(layer_id: str, body: dict = Body(...), who=admin):
        """Fetch a layer's tiles for an area ahead of time: {bounds, minzoom, maxzoom, label}. {refetch: true} fetches again what is kept
        already, however fresh. With {dry: true} nothing is fetched: the
        answer counts what the download would be, and says the source's limits."""
        dry = bool(body.get("dry"))
        job = layer_job(lambda: layers.ahead(layer_id, body.get("bounds"), body.get("minzoom", 0), body.get("maxzoom", 12), dry=dry,
                                            refetch=bool(body.get("refetch")), label=str(body.get("label") or "")))
        if not dry:
            store.audit(who["name"], "map area fetched ahead", "%s, %d tiles" % (layer_id, job["total"]))
        return job

    @app.get("/api/districts")
    def districts_list(admin: str = "", who=viewer):
        """Areas a map can be downloaded for. No division given: every administrative district MeshFu knows (US states,
        DC, Puerto Rico), each with its bounds (from its boundary files when they are here, else from the outline box
        MeshFu carries, district_bounds.json), and every country with its box (country_bounds.json). A division (VT, NH...): its towns and places from the boundary files kept here
        (Settings, Place names), each with its bounds."""
        if admin and (admin not in DIVISIONS):
            raise HTTPException(404, "No boundaries for that division.")
        if admin:
            return {"admin": admin, "districts": places.districts(admin)}
        here = {d["admin"]: d for d in places.districts(None)}
        out = [dict(here.get(code) or {"admin": code, "name": name, "areas": 0}, bounds=(here.get(code) or {}).get("bounds") or box)
               for code, (_fips, name) in DIVISIONS.items() for box in [DISTRICT_BOUNDS.get(code)] if box or code in here]
        countries = sorted(({"code": c, "name": n, "bounds": b} for c, (n, b) in COUNTRY_BOUNDS.items()), key=lambda d: d["name"])
        return {"admin": "", "divisions": sorted(out, key=lambda d: d["name"]), "countries": countries}

    offline_routes.attach(app, offline_maps, viewer, admin, store.audit)
    voice_bridge_routes.attach(app, voice_bridges, viewer, admin, store.audit)

    @app.get("/api/layers/jobs/{job_id}")
    def layers_job(job_id: str, who=viewer):
        """How far fetching tiles ahead has got."""
        return layer_job(lambda: layers.job(job_id))

    @app.delete("/api/layers/jobs/{job_id}")
    def layers_job_stop(job_id: str, who=admin):
        """Stop fetching tiles ahead."""
        return layer_job(lambda: layers.stop(job_id))

    @app.get("/api/layers/{layer_id}/style")
    def layers_style(layer_id: str, who=viewer):
        """A vector layer's map style."""
        return layer_job(lambda: layers.style(layer_id))

    async def style_part(layer_id, what, *args):
        try:
            data, kind = await layers.style_part(layer_id, what, *args)
        except LayerError as e:
            raise HTTPException(404, str(e))
        return Response(data, media_type=kind, headers={"Cache-Control": "private, max-age=3600"})

    @app.get("/api/layers/{layer_id}/vt/{n}/{z}/{x}/{y}")
    async def layers_style_tile(layer_id: str, n: int, z: int, x: int, y: int, who=viewer):
        """A tile of a vector layer's style."""
        return await style_part(layer_id, "tile", n, z, x, y)

    @app.get("/api/layers/{layer_id}/glyphs/{stack}/{span}.pbf")
    async def layers_style_glyphs(layer_id: str, stack: str, span: str, who=viewer):
        """Letters for a vector layer's labels."""
        # MeshFu's own letters, whichever base map is drawn: the heights on contour lines use them
        own = os.path.join(cfg.static or os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "static"), "glyphs", stack, span + ".pbf")
        if stack == "Noto Sans Regular" and re.fullmatch(r"\d+-\d+", span) and os.path.isfile(own):
            return FileResponse(own, media_type="application/x-protobuf", headers={"Cache-Control": "private, max-age=86400"})
        return await style_part(layer_id, "glyphs", stack, span)

    @app.get("/api/layers/{layer_id}/sprite{suffix}")
    async def layers_style_sprite(layer_id: str, suffix: str, who=viewer):
        """The symbols of a vector layer's style."""
        return await style_part(layer_id, "sprite", suffix)

    @app.get("/api/layers/{layer_id}/{z}/{x}/{y}")
    async def layers_tile(layer_id: str, z: int, x: int, y: int, who=viewer):
        """A map tile of a layer."""
        if "." in layer_id:                       # a layer a plugin offers: drawn by the plugin
            try:
                o = phost.overlay(layer_id)
                if o["tile"] is None:
                    raise KeyError(layer_id)
                data, kind = await asyncio.get_running_loop().run_in_executor(None, o["tile"], z, x, y)
            except KeyError:
                raise HTTPException(404, "Layer not found.")
            except Exception as e:
                raise HTTPException(404, str(e)[:200] or "Tile not found.")
            return Response(data, media_type=kind, headers={"Cache-Control": "private, max-age=%d" % max(60, min(3600, int(o["meta"].get("refresh_s") or 300)))})
        try:
            data, kind = await layers.tile(layer_id, z, x, y)
        except LayerError as e:
            raise HTTPException(404, str(e))
        return Response(data, media_type=kind, headers={"Cache-Control": "private, max-age=300"})

    # ---- a copy of the whole install (core/backup.py), and scheduled ones with a restore test (services/backup_schedule.py)
    backup_routes.attach(app, backup_schedule, admin, lambda: dark["on"], store.audit)

    @app.get("/api/backup")
    def backup_download(who=admin):
        """Everything that makes this install, in one file. It holds keys and password hashes."""
        import tempfile
        fd, path = tempfile.mkstemp(prefix="install-backup-", suffix=".tmp", dir=cfg.data_dir)   # one per download: two at once do not mix
        os.close(fd)
        try:
            install_backup.make(cfg, path)
            size = os.path.getsize(path)
        except BaseException:
            os.remove(path)
            raise
        store.audit(who["name"], "server backup downloaded", "%d KB" % (size // 1024))
        # sent from the file, not held in memory; removed once sent (or once the download is abandoned)
        return TempFileResponse(path, media_type="application/gzip", filename="meshfu-backup-%s.tar.gz" % time.strftime("%Y%m%d-%H%M"))

    # ---- plugins (plugin_host/, docs/PLUGIN-HOST.md); registered before the routes of the built-in features below
    def radio_state(rid):
        p = host.get(rid)
        if p is None:
            return {"state": "off", "me": None, "capabilities": []}
        about = p.about or {}
        return {"state": p.status.get("state"), "me": (p.status.get("me") or {}).get("id"), "capabilities": list(about.get("capabilities") or []),
                "tools": [list(t) for t in about.get("node_tools") or []], "extras": list(about.get("extras") or []),
                "max_text": about.get("max_text")}   # the longest text this kind of radio carries, in bytes, when its driver says

    async def plugin_call(radio, method, args):
        if method == "node_tool":
            radios.gate.ok(radio, False)                 # a node tool goes out over the air: it counts like a message sent
        if method == "send_tak":                         # a TAK packet a plugin sends is an automatic message: the same two rules as for a text
            if dark["on"]:
                raise RadioError("MeshFu is dark. Go live to send.")
            if not radios.gate.ok(radio, True):
                raise RadioError("Rate limit reached: more than %d automatic messages per minute on this radio." % radios.gate.per_minute)
        if method == "set_channel":                      # channels through MeshFu's own path: the list everyone sees is kept current
            return radios._public(await radios.set_channel(radio, int(args.get("index")), str(args.get("name") or ""), str(args.get("key_b64") or ""), args.get("precision")))
        if method == "clear_channel":
            return radios._public(await radios.clear_channel(radio, int(args.get("index"))))
        return await host.get(radio).call(method, **args)

    phost.providers.update(
        data_dir=cfg.data_dir, need=need, publish=hub.publish, listen=hub.listeners.append,
        who_of=lambda request: auth.who(token_of(request)), same_site=same_site,
        send=lambda radio, text, **kw: radios.send_text(radio, text, **kw), location=lambda: location.best,
        link_kind=plugin_web.link_kind_of(store), options=phost.options,
        dark=lambda: dark["on"], call=plugin_call, radio_state=radio_state, channels=radios.channels, ports=lambda: ports(),
        seal=vault.seal, unseal=vault.open, tile=plugin_tile, layer_tile=plugin_layer_tile,
        check_password=lambda name, pw, how: auth.check(name, pw, how, exact=False), listen_host=lambda: cfg.host,
        raise_alert=lambda *a: upkeep.alert(*a),
        incidents=lambda state=None: incidents.list(state), tak=tak,
        places=lambda q, limit: places.search(q, limit=limit), place_near=lambda lat, lon: places.named(lat, lon), fill=variables.fill,
        layers=lambda: layers.list(False), deployment=lambda: {"router": cfg.router, "printer": cfg.printer, "tiles": bool(cfg.tiles), "tiles_attribution": cfg.tiles_attribution,
                                                               "planner_site": cfg.planner_site, "planner_profiles": getattr(cfg, "planner_profiles", "")},
        printers=plugin_printers, print_file=plugin_print, containers=plugin_containers, restart_kinds=restart_kinds,
        stats=lambda: sysstats.snapshot(store, host, cfg.data_dir, {k: v if isinstance(v, str) else str(v) for k, v in kinds().items()},
                                                plugins=lambda: sysstats.plugin_parts(phost, getattr(app.state, "plugin_procs", None))), server_stats=lambda: sysstats.servers(takadmin))

    def plugins_after_dark(radio_id, kind, data):              # going light again starts what waited for it
        loop = phost.providers.get("loop")
        if kind == "dark" and data and not data.get("on") and not data.get("busy") and loop is not None:
            loop.call_soon_threadsafe(lambda: asyncio.ensure_future(phost.run_starts()))
    hub.listeners.append(plugins_after_dark)

    def label_follows_node(radio_id, kind, data):
        """A radio whose label no person chose (one a plugin added, such as a USB stick) takes the name its own node
        reports, and follows it when the node is renamed. Renaming the radio in MeshFu ends that (see radio_edit)."""
        if kind != "status" or not radio_id:
            return
        name = str(((data or {}).get("me") or {}).get("name") or "").strip()[:60]
        if not name or name.startswith("!") or radio_id not in (store.pref("radio_label_auto") or []):
            return
        r = store.radio(radio_id)
        if r and r.get("label") != name:
            store.update_radio(radio_id, label=name)
            hub.publish(None, "radios", None)
    hub.listeners.append(label_follows_node)
    tak.plugin_on = phost.enabled                    # what a disabled plugin showed to TAK devices goes with it
    plugin_web.attach(app, phost, viewer, operator, admin, hub, lambda: app.state.restart())
    plugin_web.load_enabled(app, phost)
    app.state.phost = phost

    # ---- the built-in features that are enabled and disabled like plugins, and the store of a plugin's page
    #      (services/plugins.py). The single-file plugins of interface version 1 are no longer loaded.
    def plugin_job(job):
        try:
            return job()
        except PluginError as e:
            raise HTTPException(400, str(e))

    def plugin_on(pid, who):
        if phost.enabled(pid):
            return {"id": pid, "enabled": True}
        p = plugins.get(pid)
        if not p or not (p["enabled"] or who["role"] == "admin"):
            raise HTTPException(404, "Plugin not found.")
        return p

    @app.get("/api/plugins")
    def plugin_list(who=viewer):
        """What the page's left bar and Plugin manager list: the built-in features and the plugins that have a
        screen. Everyone gets those that are enabled; an administrator gets every one."""
        return [p for p in plugins.list() if p["enabled"] or who["role"] == "admin"] + plugin_web.sidebar(phost, who)

    # ---- SifuTAK in one go: its parts, and installing and enabling the ones ticked (services/sifutak.py)
    def sifutak_view():
        from ..services import sifutak as ST
        catalog = app.state.plugin_getter.catalog(remote=False)
        return {"parts": ST.survey(plugins.list(), phost, catalog), "recommended": list(ST.RECOMMENDED), "dark": bool(dark["on"]),
                "tak": {"callsign": tak.conf["callsign"], "serve": dict(tak.conf["serve"]), "enroll": dict(tak.conf["enroll"])}}

    @app.get("/api/sifutak")
    def sifutak_parts(who=admin):
        """The parts that make SifuTAK (built-in features and official plugins) and the plugins they work with: what
        each is, and whether it is here and enabled."""
        return sifutak_view()

    @app.post("/api/sifutak/install")
    async def sifutak_install(body: dict = Body(...), who=admin):
        """Install (from this machine's plugin store or the project's release) and enable the parts ticked: {parts:
        [ids], permissions: "required" (each part's own requirements only) | "all" (also the optional permissions each
        asks for), setup: {callsign, serve: {on, tls, port}, enroll: {on}} from the guided setup}. Each part's own
        settings stay as they start (off). Answers what happened to each part, and the parts as they are now."""
        from ..services import sifutak as ST
        from ..plugin_host.getter import GetError
        known = set(ST.all_ids()) | set(ST.KNOWN)
        want = list(dict.fromkeys(x for x in (body.get("parts") or []) if isinstance(x, str) and x in known))
        if not want:
            raise HTTPException(400, "Tick at least one component.")
        allow_all = body.get("permissions") == "all"
        feats = {f["id"] for f in plugins.list()}
        order = [x for x in want if x not in feats and x not in ST.PLUGINS] + [x for x in want if x in feats] + [x for x in want if x in ST.PLUGINS]
        results, loop = [], asyncio.get_running_loop()
        for pid in order:
            if pid in feats:                         # a built-in feature: enabled
                was = plugins.get(pid)["enabled"]
                if not was:
                    plugins.switch(pid, True)
                results.append({"id": pid, "ok": True, "did": [] if was else ["enabled"]})
                continue
            did = []
            try:
                if pid not in phost.entries or phost.entries[pid].reason:
                    await loop.run_in_executor(None, app.state.plugin_getter.get, pid)
                    phost.scan()
                    did.append("installed")
                e = phost.entries.get(pid)
                if not e or e.reason:
                    raise GetError("The %s plugin cannot run here%s." % (pid, (": " + e.reason) if e and e.reason else ""))
                if not phost.enabled(pid):
                    opt = [o["scope"] for o in e.manifest.get("optional", []) if isinstance(o, dict) and o.get("scope")] if allow_all else []
                    phost.enable(pid, opt, who["name"])
                    try:
                        await plugin_web.hot_load(app, phost, pid)
                    except Exception:
                        logging.getLogger("meshfu").exception("plugin %s could not start", pid)
                    did.append("enabled")
                results.append({"id": pid, "ok": True, "did": did})
            except (GetError, ValueError) as ex:
                results.append({"id": pid, "ok": False, "did": did, "error": str(ex)[:300]})
        try:
            await phost.run_starts()
        except Exception:
            logging.getLogger("meshfu").exception("plugin start hooks")
        setup = body.get("setup") if isinstance(body.get("setup"), dict) else None
        if plugins.get("takdevices")["enabled"] and not dark["on"]:
            conf = {}
            if setup:
                if "callsign" in setup:
                    conf["callsign"] = str(setup["callsign"] or "")
                if isinstance(setup.get("serve"), dict):
                    conf["serve"] = {k: setup["serve"][k] for k in ("on", "tls", "port") if k in setup["serve"]}
                if isinstance(setup.get("enroll"), dict) and "on" in setup["enroll"]:
                    conf["enroll"] = {"on": bool(setup["enroll"]["on"])}
            try:
                if conf:
                    await tak.configure(conf)        # (it lets devices in, or not, at once)
                elif "takdevices" in want:
                    await tak.restart()
            except (ValueError, TypeError) as ex:
                results.append({"id": "settings", "ok": False, "did": [], "error": str(ex)[:300]})
        store.audit(who["name"], "SifuTAK set up", ", ".join("%s%s" % (r["id"], "" if r["ok"] else " (failed)") for r in results)[:500])
        hub.publish(None, "plugins", None)
        hub.publish(None, "tak", {"settings": True})
        return dict(sifutak_view(), results=results)

    @app.put("/api/plugins/{pid}")
    async def plugin_switch(pid: str, body: dict = Body(...), who=admin):
        """Enable or disable a built-in feature. (A plugin: PUT /api/plugins/v2/{id}.)"""
        p = plugin_job(lambda: plugins.switch(pid, bool(body.get("enabled"))))
        if pid == "takdevices" and not dark["on"]:
            await tak.restart()                       # TAK devices are let in, or let go, at once
        store.audit(who["name"], "plugin enabled" if p["enabled"] else "plugin disabled", "%s%s" % (pid, (" (permissions: %s)" % ", ".join(p["needs"])) if p["enabled"] and p["needs"] else ""))
        hub.publish(None, "plugins", None)
        return p

    @app.get("/api/plugins/{pid}/store")
    def plugin_kept(pid: str, who=viewer):
        """What the page of a plugin keeps for this account: small values by key."""
        plugin_on(pid, who)
        return plugins.kept(pid, who["name"])

    @app.put("/api/plugins/{pid}/store/{key}")
    def plugin_keep(pid: str, key: str, body: dict = Body(...), who=viewer):
        """Keep a small value for this account in a plugin's page: {value}."""
        plugin_on(pid, who)
        plugin_job(lambda: plugins.keep(pid, who["name"], key, body.get("value")))
        return {"ok": True}

    # ---- the page (built from web/ into meshfu/static; see web/vite.config.ts)
    static = cfg.static or os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "static")
    if os.path.isfile(os.path.join(static, "index.html")):
        # the build names each of these after its content, so a browser keeps them for good; scripts and styles go out compressed
        app.mount("/assets", PageFiles(directory=os.path.join(static, "assets")), name="assets")
        if os.path.isdir(os.path.join(static, "sounds")):       # the ringtones and notification sounds that come with MeshFu (see sounds/NOTICE.txt)
            app.mount("/sounds", PageFiles(directory=os.path.join(static, "sounds"), keep="public, max-age=86400"), name="sounds")
        if os.path.isdir(os.path.join(static, "glyphs")):       # the map's own letters (Noto Sans, glyphs/OFL.txt), for heights on contour lines
            app.mount("/glyphs", PageFiles(directory=os.path.join(static, "glyphs"), keep="public, max-age=86400"), name="glyphs")

        @app.get("/")
        def page():
            return FileResponse(os.path.join(static, "index.html"), headers={"Cache-Control": "no-cache"})

        # what a phone needs to put MeshFu on its home screen: the description, the icons, and the worker that keeps the page's own files
        ROOT = {"manifest.webmanifest": "application/manifest+json", "sw.js": "text/javascript", "icon.svg": "image/svg+xml", "logo.svg": "image/svg+xml", "icon-192.png": "image/png",
                "icon-512.png": "image/png", "icon-maskable-512.png": "image/png", "apple-touch-icon.png": "image/png"}

        @app.get("/{name}")
        def root_file(name: str):
            if name not in ROOT or not os.path.isfile(os.path.join(static, name)):
                raise HTTPException(404, "Not found.")
            return FileResponse(os.path.join(static, name), media_type=ROOT[name], headers={"Cache-Control": "no-cache"})

    # added last, so it is the first to meet a request: adult and kid accounts reach only what api/simple_access.py opens
    simple_access.install_gate(app, lambda request: auth.who(token_of(request)), simple_checks)
    # a cap on what a client sends, met before any body is read (FastAPI parses a body before the sign-in check); the
    # routes that take files get their own caps, each route still checks its exact limit
    from ..services import datapacks as _dp, takserver as _ts
    from ..services.backup_schedule import MAX_RECEIVED
    from ..services.layers import MAX_FILE as LAYER_MOST
    from ..plugin_host import package as _pkg, components as _comp
    B64 = 4 / 3                                  # a file sent inside JSON as base64
    uploads = [(r"/api/history/import(/preview)?", history_routes.FILE_MOST), (r"/api/backups/receive", MAX_RECEIVED), (r"/api/datapacks/file", _dp.MAX_BYTES),
               (r"/api/layers/file", max(LAYER_MOST.values())), (r"/api/tak/files", 100 * 1024 ** 2 + 1024 ** 2),
               (r"/api/upkeep/merge", 512 * 1024 ** 2), (r"/api/takserver/packages", _ts.MAX_PACKAGE), (r"/api/home/picture|/api/radios/[^/]+/nodes/[^/]+/picture", pictures.MAX_UPLOAD),
               (r"/api/plugins/v2/file", int(_pkg.MAX_FILE * B64) + 1024 ** 2), (r"/api/plugins/v2-components/[^/]+/[^/]+/file", int(_comp.MAX_BYTES * B64) + 1024 ** 2),
               (r"/loom/.*", 16 * 1024 ** 2)]

    def plugin_upload(scope):
        """A plugin's routes check their own uploads (place and contour files): a signed-in account may send up to 8 GB there."""
        path = scope["path"]
        if not any(phost._covers(prefix, path) for prefix, _ in phost.gates()):
            return None
        try:
            return 8 * 1024 ** 3 if auth.who(token_of(Request(scope))) else None
        except Exception:                        # a token the sign-in check cannot read is no sign-in
            return None
    app.add_middleware(BodyLimit, limits=uploads, more=plugin_upload)
    app.add_middleware(Compress)                # outermost: whatever text goes out is sent compressed to a browser that takes it
    return app
