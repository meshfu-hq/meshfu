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
        self.write({"hello": key})

    def write(self, obj):
        data = (json.dumps(obj, separators=(",", ":")) + "\n").encode()
        with self.wlock:
            self.sock.sendall(data)

    def call(self, name, **args):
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
                for fn in self.listeners.get(msg["ev"], []):
                    try:
                        fn(msg.get("radio"), msg.get("data"))
                    except Exception:
                        logging.exception("listener failed")
        os._exit(0)                     # MeshFu went away: so does the plugin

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
            raise RuntimeError("No such service.")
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
            if RANK.get(who.get("role"), 0) < RANK[role]:
                raise HTTPException(403, "This requires the %s role. You are signed in as %s." % (role, who.get("role")))
            return who
        return Depends(dep)

    def _call(self, name, **args):
        try:
            return self._link.call(name, **args)
        except RemoteError as e:
            if e.code == "permission_denied":
                from .scopes import PermissionDenied
                raise PermissionDenied(str(e).split(" has not been granted ")[-1].rstrip("."), str(e))
            if e.code == "rate_limited":
                from .scopes import RateLimited
                raise RateLimited(60)
            raise

    def granted(self, account=None):
        return self._call("granted", account=account)

    def radios(self):
        return self._call("radios")

    def nodes(self, radio=None):
        return self._call("nodes", radio=radio)

    def serial_ports(self):
        return self._call("serial_ports")

    def channels(self, radio):
        return self._call("channels", radio=radio)

    def channel_members(self, radio, slot):
        return self._call("channel_members", radio=radio, slot=slot)

    def tracks(self, radio, node_id=None, hours=24):
        return self._call("tracks", radio=radio, node_id=node_id, hours=hours)

    def location(self):
        return self._call("location")

    def messages(self, radio, channel=None, peer=None, limit=100):
        return self._call("messages", radio=radio, channel=channel, peer=peer, limit=limit)

    def metrics_latest(self, radio=None, since=0.0):
        return self._call("metrics_latest", radio=radio, since=since)

    def metrics_since(self, since, radio=None, limit=2000):
        return self._call("metrics_since", since=since, radio=radio, limit=limit)

    def stats(self):
        return self._call("stats")

    def server_stats(self):
        return self._call("server_stats")

    def offer(self, name, fn):
        _service_of(self._link)[name] = fn
        self._call("offer", name=name)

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

    def fetch(self, url, method="GET", data=None, headers=None, timeout=20, max_bytes=10 * 1024 * 1024):
        r = self._call("fetch", url=url, method=method, data=base64.b64encode(data).decode() if data else None, headers=headers or {}, timeout=timeout, max_bytes=max_bytes)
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

    def places(self, q="", limit=8):
        return self._call("places", q=q, limit=limit)

    def place_near(self, lat, lon):
        return self._call("place_near", lat=lat, lon=lon)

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
    return {"status": out["status"], "headers": out["headers"], "body": base64.b64encode(out["body"]).decode()}


def main():
    folder = sys.argv[1]
    with open(os.path.join(folder, "meshfu-plugin.json")) as fh:
        man = json.load(fh)
    pid = man["id"]
    logging.basicConfig(level=logging.INFO, format="%(levelname)s plugin " + pid + ": %(message)s", stream=sys.stderr)
    site = os.path.join(folder, "site")
    if os.path.isdir(site):
        sys.path.insert(0, site)
    link = Link(os.environ["MESHFU_PLUGIN_SOCKET"], os.environ.pop("MESHFU_PLUGIN_KEY"))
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

    loop = asyncio.new_event_loop()
    threading.Thread(target=loop.run_forever, daemon=True).start()
    link.http = lambda req: asgi_call(app, loop, req)
    link.write({"ready": True})
    if not ctx.dark():                                   # start hooks run in the plugin's own process
        for fn in ctx._starts:
            try:
                r = fn()
                if hasattr(r, "__await__"):
                    asyncio.run_coroutine_threadsafe(r, loop)
            except Exception:
                logging.exception("start failed")
    threading.Event().wait()


if __name__ == "__main__":
    main()
