"""A plugin in its own process:  python -m meshfu.plugin_host.runner <plugin folder>

The child connects to MeshFu over a Unix socket (MESHFU_PLUGIN_SOCKET) and says hello with its app key
(MESHFU_PLUGIN_KEY). It then runs the plugin's own setup(ctx) with a ctx whose calls go to MeshFu, where they are
checked against the plugin's grants, exactly as for a plugin inside MeshFu. MeshFu passes requests for the plugin's
routes to the child over the same socket; nothing listens on the network.

Messages are JSON, one per line:
  child -> MeshFu   {"hello": key}   {"id", "call", "args"}   {"re", "status", "headers", "body"}  (an answer to http)
  MeshFu -> child   {"re", "ok", "result" | "error", "code"}   {"id", "http": {...}}   {"ev", "radio", "data"}
"""
import asyncio, base64, importlib.util, json, logging, os, socket, sys, threading

from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request

RANK = {"viewer": 1, "operator": 2, "admin": 3}


class RemoteError(Exception):
    def __init__(self, message, code=""):
        super().__init__(message)
        self.code = code


class Link:
    def __init__(self, path, key):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.connect(path)
        self.rfile = self.sock.makefile("r", encoding="utf-8")
        self.wlock = threading.Lock()
        self.next = 0
        self.waiting = {}
        self.http = None                # fn(request dict) -> response dict
        self.listeners = {}
        self.loop = None                # the plugin's own event loop (set by main before anything is read)
        self.write({"hello": key})

    def write(self, obj):
        data = (json.dumps(obj, separators=(",", ":")) + "\n").encode()
        with self.wlock:
            self.sock.sendall(data)

    def call(self, name, /, **args):
        with self.wlock:
            self.next += 1
            mid = self.next
        ev = threading.Event()
        self.waiting[mid] = [ev, None]
        self.write({"id": mid, "call": name, "args": args})
        ev.wait()
        msg = self.waiting.pop(mid)[1]
        if not msg.get("ok"):
            raise RemoteError(msg.get("error", "failed"), msg.get("code", ""))
        return msg.get("result")

    def serve(self):
        for line in self.rfile:
            try:
                msg = json.loads(line)
            except ValueError:
                continue
            if "re" in msg and msg["re"] in self.waiting:
                self.waiting[msg["re"]][1] = msg
                self.waiting[msg["re"]][0].set()
            elif "http" in msg:
                threading.Thread(target=self._answer, args=(msg,), daemon=True).start()
            elif "svc" in msg:
                threading.Thread(target=self._service, args=(msg,), daemon=True).start()
            elif "ev" in msg:
                self._event(msg)
        os._exit(0)                     # MeshFu went away: so does the plugin

    def _event(self, msg):
        """An event goes to the plugin's listeners on the plugin's own event loop, as it does on MeshFu's loop for a
        plugin inside MeshFu, and never on the reader's thread: there a listener that asked MeshFu anything (ctx.nodes,
        ctx.send...) waited for an answer only that thread could read, and the plugin stopped answering for good."""
        def run():
            for fn in list(self.listeners.get(msg["ev"], [])):
                try:
                    fn(msg.get("radio"), msg.get("data"))
                except Exception:
                    logging.exception("listener failed")
        if self.loop is not None:
            self.loop.call_soon_threadsafe(run)
        else:
            threading.Thread(target=run, daemon=True).start()

    def _answer(self, msg):
        try:
            res = self.http(msg["http"])
        except Exception as e:
            res = {"status": 500, "headers": [["content-type", "application/json"]], "body": base64.b64encode(json.dumps({"detail": str(e)}).encode()).decode()}
        self.write(dict(res, re=msg["id"]))


def _service_of(link):
    return link.__dict__.setdefault("offered", {})


def _service(self, msg):
    fn = _service_of(self).get(msg.get("svc"))
    try:
        if fn is None:
            raise RuntimeError("Service not found.")
        self.write({"re": msg["id"], "ok": True, "result": fn(**(msg.get("args") or {}))})
    except Exception as e:
        self.write({"re": msg["id"], "ok": False, "error": str(e)})


Link._service = _service


class RemoteCtx:
    """The same ctx a plugin gets inside MeshFu, its calls carried to MeshFu."""

    def __init__(self, link, pid, data_dir):
        self._link, self.id, self.data_dir = link, pid, data_dir
        self.router = APIRouter()
        self.log = logging.getLogger("meshfu.plugin." + pid)
        self._starts, self._stops, self._db = [], [], None

    def need(self, role):
        def dep(request: Request):
            who = request.scope.get("meshfu_who")
            if not who:
                raise HTTPException(401, "Not signed in.")
            if who.get("opened") and role == "viewer":   # an adult or kid account on a route MeshFu opens for its level
                return who
            if RANK.get(who.get("role"), 0) < RANK[role]:
                raise HTTPException(403, "This requires the %s role. You are signed in as %s." % (role, who.get("role")))
            return who
        return Depends(dep)

    def _call(self, name, /, **args):
        try:
            return self._link.call(name, **args)
        except RemoteError as e:
            if e.code == "permission_denied":
                from .scopes import PermissionDenied
                raise PermissionDenied(str(e).split(" has not been granted ")[-1].rstrip("."), str(e))
            if e.code == "rate_limited":
                from .scopes import RateLimited
                raise RateLimited(60)
            if e.code == "companion":
                from .scopes import CompanionError
                raise CompanionError(str(e))
            raise

    def granted(self, account=None):
        return self._call("granted", account=account)

    def radios(self):
        return self._call("radios")

    def radio_add(self, protocol, conn, label=None, options=None):
        return self._call("radio_add", protocol=protocol, conn=conn, label=label, options=options)

    def nodes(self, radio=None, heard_since=None):
        return self._call("nodes", radio=radio, heard_since=heard_since)

    def serial_ports(self):
        return self._call("serial_ports")

    def channels(self, radio):
        return self._call("channels", radio=radio)

    def tak_devices(self):
        return self._call("tak_devices")

    def tak_put(self, id, **spec):
        return self._call("tak_put", id=id, spec=spec)

    def tak_drop(self, id):
        return self._call("tak_drop", id=id)

    def tak_say(self, text, sender=None, to=None):
        return self._call("tak_say", text=text, sender=sender, to=to)

    def tak_file(self, path, name=None, public=True):
        return self._call("tak_file", path=str(path), name=name, public=public)

    def tak_file_drop(self, hash):
        return self._call("tak_file_drop", hash=hash)

    def incidents(self, state=None):
        return self._call("incidents", state=state)

    def channel_members(self, radio, slot):
        return self._call("channel_members", radio=radio, slot=slot)

    def tracks(self, radio, node_id=None, hours=24):
        return self._call("tracks", radio=radio, node_id=node_id, hours=hours)

    def location(self):
        return self._call("location")

    def messages(self, radio, channel=None, peer=None, limit=100):
        return self._call("messages", radio=radio, channel=channel, peer=peer, limit=limit)

    def contacts(self):
        return self._call("contacts")

    def metrics_latest(self, radio=None, since=0.0):
        return self._call("metrics_latest", radio=radio, since=since)

    def metrics_since(self, since, radio=None, limit=2000):
        return self._call("metrics_since", since=since, radio=radio, limit=limit)

    def stats(self):
        return self._call("stats")

    def server_stats(self):
        return self._call("server_stats")

    def offer(self, name, fn, needs=None):
        _service_of(self._link)[name] = fn
        self._call("offer", name=name, needs=[needs] if isinstance(needs, str) else list(needs or []))

    def has(self, plugin):
        return self._call("has", plugin=plugin)

    def use(self, service, **args):
        return self._call("use", service=service, args=args)

    async def tile(self, z, x, y):
        r = await asyncio.get_running_loop().run_in_executor(None, lambda: self._call("tile", z=z, x=x, y=y))
        return base64.b64decode(r["data"]), r["type"]

    async def layer_tile(self, layer_id, z, x, y):
        r = await asyncio.get_running_loop().run_in_executor(None, lambda: self._call("layer_tile", layer_id=layer_id, z=z, x=x, y=y))
        return base64.b64decode(r["data"]), r["type"]

    def companion(self, method, path, body=None, timeout=15):
        """This plugin's companion container (manifest kind companion): (status, answer)."""
        r = self._call("companion", method=method, path=path, body=body, timeout=timeout)
        return r["status"], r["answer"]

    def companion_host(self):
        return self._call("companion_host")

    def seal(self, text):
        return self._call("seal", text=text)

    def unseal(self, token):
        return self._call("unseal", token=token)

    def metrics_series(self, key, since, step, radio=None, nodes=()):
        return self._call("metrics_series", key=key, since=since, step=step, radio=radio, nodes=list(nodes))

    async def send(self, radio, text, channel=0, peer=None, account=None):
        return await asyncio.get_running_loop().run_in_executor(None, lambda: self._call("send", radio=radio, text=text, channel=channel, peer=peer, account=account))

    def alert(self, kind, text, **data):
        return self._call("alert", kind=kind, text=text, data=data)

    def on(self, event, fn):
        self._link.listeners.setdefault(event, []).append(fn)
        self._call("subscribe", event=event)

    def on_start(self, fn):
        self._starts.append(fn)

    def on_stop(self, fn):
        self._stops.append(fn)

    def dark(self):
        return self._call("dark")

    def emit(self, kind, data=None):
        return self._call("emit", kind=kind, data=data)

    def db(self):
        if self._db is None:
            import sqlite3
            self._db = sqlite3.connect(os.path.join(self.data_dir, "plugin.db"), check_same_thread=False, isolation_level=None)
            self._db.row_factory = sqlite3.Row
        return self._db

    def fetch(self, url, method="GET", data=None, headers=None, timeout=20, max_bytes=10 * 1024 * 1024, https_only=False):
        r = self._call("fetch", url=url, method=method, data=base64.b64encode(data).decode() if data else None, headers=headers or {}, timeout=timeout, max_bytes=max_bytes, https_only=bool(https_only))
        return r["status"], r["headers"], base64.b64decode(r["body"])

    def download(self, url, name, max_bytes=4 * 1024 ** 3, progress=None, timeout=60):
        """MeshFu downloads it into this plugin's folder (no progress across the process boundary)."""
        return self._call("download", url=url, name=name, max_bytes=max_bytes)

    async def call(self, radio, method, **args):
        return await asyncio.get_running_loop().run_in_executor(None, lambda: self._call("call", radio=radio, method=method, args=args))

    def overlay(self, id, name, kind, tile=None, shapes=None, **meta):
        offered = _service_of(self._link)
        if tile is not None:
            def tile_b64(z, x, y):
                data, kind_ = tile(z, x, y)
                return {"data": base64.b64encode(data).decode(), "type": kind_}
            offered["ovt_" + id] = tile_b64
        if shapes is not None:
            offered["ovs_" + id] = lambda view=None: shapes(tuple(view) if view else None)
        self._call("overlay", id=id, name=name, kind=kind, meta=meta)

    def overlay_remove(self, id):
        gone = self._call("overlay_remove", id=id)
        offered = _service_of(self._link)
        offered.pop("ovt_" + id, None)
        offered.pop("ovs_" + id, None)
        return gone

    def places(self, q="", limit=8):
        return self._call("places", q=q, limit=limit)

    def place_near(self, lat, lon):
        return self._call("place_near", lat=lat, lon=lon)

    def fill(self, text, radio=None, node=None, message=None, given=None, units="metric", blank="?"):
        return self._call("fill", text=text, radio=radio, node=node, message=message, given=given, units=units, blank=blank)

    def layers(self):
        return self._call("layers")

    def deployment(self):
        return self._call("deployment")

    def printers(self):
        return self._call("printers")

    def print_file(self, path, printer, copies=1):
        return self._call("print_file", path=path, printer=printer, copies=copies)

    def containers(self, args, tool="docker", timeout=60, feed=None, check=True):
        r = self._call("containers", args=list(args), tool=tool, timeout=timeout, feed=base64.b64encode(feed).decode() if feed else None, check=check)
        return r["code"], base64.b64decode(r["out"]), base64.b64decode(r["err"])

    def folder(self, name, write=False):
        return self._call("folder", name=name, write=write)

    def routed(self):
        from .host import _Routed
        return _Routed(self)

    def listen(self, port):
        """The same as inside MeshFu: MeshFu checks the grant, listens, and hands the listening socket over."""
        return self._receive(self._call("listen", port=port)["token"])

    def sign_in(self, name, password, how="sign-in"):
        return self._call("sign_in", name=name, password=password, how=how)

    def connect(self, host, port, timeout=10):
        """The same as inside MeshFu: MeshFu checks the grant, connects, and hands the socket over."""
        return self._receive(self._call("connect", host=host, port=port, timeout=timeout)["token"])

    def _receive(self, token):
        side = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        try:
            side.connect(os.environ["MESHFU_PLUGIN_SOCKET"][:-len(".sock")] + ".fd.sock")
            side.sendall(token.encode())
            msg, fds, _, _ = socket.recv_fds(side, 1, 1)
        finally:
            side.close()
        if msg != b"1" or not fds:
            raise RuntimeError("MeshFu did not hand the connection over.")
        return socket.socket(fileno=fds[0])

    def audit(self, text, who=None):
        return self._call("audit", text=str(text), who=who)

    def options(self):
        return self._call("options")


def asgi_call(app, loop, req):
    """Run one request through the plugin's ASGI app and collect the answer."""
    body = base64.b64decode(req.get("body") or "")
    scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": req["method"], "scheme": "http",
             "path": req["path"], "raw_path": req["path"].encode(), "query_string": (req.get("query") or "").encode(),
             "headers": [(k.lower().encode(), v.encode()) for k, v in req.get("headers", [])], "client": ("127.0.0.1", 0),
             "server": ("plugin", 0), "meshfu_who": req.get("who")}
    out = {"status": 500, "headers": [], "body": b""}
    sent = {"done": False}

    async def receive():
        if sent["done"]:
            return {"type": "http.disconnect"}
        sent["done"] = True
        return {"type": "http.request", "body": body, "more_body": False}

    async def send(msg):
        if msg["type"] == "http.response.start":
            out["status"] = msg["status"]
            out["headers"] = [[k.decode(), v.decode()] for k, v in msg.get("headers", [])]
        elif msg["type"] == "http.response.body":
            out["body"] += msg.get("body", b"")

    asyncio.run_coroutine_threadsafe(app(scope, receive, send), loop).result(timeout=120)
    for h in out["headers"]:                             # a redirect made here names this process ("http://plugin/..."):
        if h[0].lower() == "location" and h[1].startswith("http://plugin"):     # sent on as a path on MeshFu's own address
            h[1] = h[1][len("http://plugin"):].lstrip(":0123456789") or "/"
    return {"status": out["status"], "headers": out["headers"], "body": base64.b64encode(out["body"]).decode()}


def main():
    try:                                 # kill -USR2: every thread's stack to the log, to see where a slow server waits
        import faulthandler, signal
        faulthandler.register(signal.SIGUSR2, all_threads=True)
    except (AttributeError, ValueError, RuntimeError):
        pass
    folder = sys.argv[1]
    with open(os.path.join(folder, "meshfu-plugin.json")) as fh:
        man = json.load(fh)
    pid = man["id"]
    logging.basicConfig(level=logging.INFO, format="%(levelname)s plugin " + pid + ": %(message)s", stream=sys.stderr)
    site = os.path.join(folder, "site")
    if os.path.isdir(site):
        sys.path.insert(0, site)
    loop = asyncio.new_event_loop()                      # the plugin's own event loop: its routes, start hooks and listeners
    threading.Thread(target=loop.run_forever, daemon=True).start()
    link = Link(os.environ["MESHFU_PLUGIN_SOCKET"], os.environ.pop("MESHFU_PLUGIN_KEY"))
    link.loop = loop
    data_dir = os.environ.get("MESHFU_PLUGIN_DATA") or os.getcwd()
    threading.Thread(target=link.serve, daemon=True).start()
    ctx = RemoteCtx(link, pid, data_dir)
    init = os.path.join(folder, "server", "__init__.py")
    name = "meshfu_plugin_%s" % pid.replace("-", "_")
    spec = importlib.util.spec_from_file_location(name, init, submodule_search_locations=[os.path.dirname(init)])
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    mod.setup(ctx)
    app = FastAPI()
    app.include_router(ctx.router)
    from .scopes import PermissionDenied, RateLimited
    from fastapi.responses import JSONResponse

    @app.exception_handler(PermissionDenied)
    async def denied(request, exc):
        return JSONResponse({"detail": str(exc), "code": "permission_denied", "scope": exc.scope}, 403)

    @app.exception_handler(RateLimited)
    async def limited(request, exc):
        return JSONResponse({"detail": str(exc), "code": "rate_limited"}, 429)

    from .scopes import CompanionError

    @app.exception_handler(CompanionError)
    async def companion_failed(request, exc):        # its companion container did not answer usably: said plainly
        return JSONResponse({"detail": str(exc), "code": "companion"}, 504 if "timed out" in str(exc) else 502)

    @app.exception_handler(OverflowError)
    async def out_of_range(request, exc):                # an id or number too large for SQLite or the clock
        return JSONResponse({"detail": "A number in the request is out of range."}, 400)

    link.http = lambda req: asgi_call(app, loop, req)
    link.write({"ready": True})
    async def starts():                                  # start hooks run in the plugin's own process, on its event loop:
        for fn in ctx._starts:                           # the same as inside MeshFu, where they find a running loop
            try:
                r = fn()
                if hasattr(r, "__await__"):
                    await r
            except Exception:
                logging.exception("start failed")
    if not ctx.dark():
        asyncio.run_coroutine_threadsafe(starts(), loop)
    threading.Event().wait()


if __name__ == "__main__":
    main()
