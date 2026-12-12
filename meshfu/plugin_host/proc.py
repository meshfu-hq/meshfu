"""MeshFu's side of plugins that run in their own process (plugin_host/runner.py is the child's side).

Each such plugin gets a private Unix socket, a child process started with limits (memory, open files, no new
privileges, and its own network namespace where the kernel allows it, so it has no network at all), and its app key.
Calls from the child are answered by the same checked Ctx a plugin inside MeshFu uses. Requests to the plugin's
routes are passed to the child without the caller's cookies or tokens; only who is asking (name and role) goes along.
"""
import asyncio, base64, ctypes, json, logging, os, resource, secrets, shutil, socket, sys, tempfile, threading, time

from fastapi import Request, Response

from .host import Ctx
from . import scopes as S

log = logging.getLogger("meshfu.plugins")
CALLS = ("granted", "radios", "nodes", "tracks", "location", "messages", "metrics_latest", "metrics_series", "send", "alert", "audit", "options", "subscribe", "emit", "dark", "fetch", "call", "channels", "channel_members", "serial_ports", "connect", "metrics_since", "seal", "unseal", "stats", "server_stats", "offer", "use", "tile", "layer_tile", "listen", "sign_in", "overlay", "overlay_remove", "places", "place_near", "layers", "deployment", "printers", "print_file", "containers", "has", "folder", "download", "contacts", "incidents")
MEMORY = 2 << 30
LINE_MAX = 64 << 20                 # the longest message a plugin's process may send: an answer with a map picture or a file in it
DROP_HEADERS = ("cookie", "authorization", "host", "content-length")
CLONE_NEWUSER, CLONE_NEWNET, PR_SET_NO_NEW_PRIVS = 0x10000000, 0x40000000, 38


PLUGIN_GID = 60999                 # every plugin user's group: it may pass through the data folder, not list it
FIRST_UID = 61000


def plugin_uid(store, pid):
    """The user a plugin in its own process runs as (when MeshFu runs as root, as in its container): one per plugin,
    kept in the settings so it stays the same."""
    uids = dict(store.pref("plugin_uids") or {})
    if pid not in uids:
        uids[pid] = max([FIRST_UID - 1] + list(uids.values())) + 1
        store.set_pref("plugin_uids", uids)
    return uids[pid]


def harden(data_dir, run_dir):
    """With MeshFu as root, plugins run as users of their own. The data folder is closed to them except for the
    plugin code, their own data folders and the sockets: group PLUGIN_GID may pass through it (not list it), and
    MeshFu's own files and folders keep nothing for other users. tak/ is left to the TAK installer, which sets its own
    owners for the TAK servers' containers."""
    if os.geteuid() != 0:
        return
    keep = {"plugins", "plugin-data", "run", "tak"}
    try:
        os.chown(data_dir, -1, PLUGIN_GID)
        os.chmod(data_dir, 0o710)
        for name in os.listdir(data_dir):
            path = os.path.join(data_dir, name)
            if name in keep or os.path.islink(path):
                continue
            mode = os.stat(path).st_mode & 0o7777
            if mode & 0o007:
                os.chmod(path, mode & ~0o007)
        for d, m in ((os.path.join(data_dir, "plugin-data"), 0o711), (os.path.join(data_dir, "run"), 0o711), (run_dir, 0o711), (os.path.join(data_dir, "plugins"), 0o755)):
            os.makedirs(d, exist_ok=True)
            os.chmod(d, m)
    except OSError:
        log.exception("the data folder could not be closed to plugins")


def _sandbox(note_path, own_user=False):
    """Runs in the child just before the plugin starts, already as its own user when MeshFu is root (subprocess
    switched it): its own user and network namespaces where the kernel allows them, then limits."""
    def apply():
        libc = ctypes.CDLL(None, use_errno=True)
        parts = ["own user"] if own_user else []
        if libc.unshare(CLONE_NEWUSER | CLONE_NEWNET) == 0:
            parts.append("no network")
        isolated = ", ".join(parts) or "none"
        libc.prctl(PR_SET_NO_NEW_PRIVS, 1, 0, 0, 0)
        resource.setrlimit(resource.RLIMIT_AS, (MEMORY, MEMORY))
        resource.setrlimit(resource.RLIMIT_NOFILE, (256, 256))
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
        try:
            with open(note_path, "w") as fh:
                fh.write(isolated)
        except OSError:
            pass
    return apply


class PluginProcess:
    def __init__(self, host, pid, run_dir):
        self.host, self.pid = host, pid
        self.run_dir = run_dir
        self.sock_path = os.path.join(run_dir, pid + ".sock")
        self.fd_path = os.path.join(run_dir, pid + ".fd.sock")     # sockets MeshFu opened for the plugin are handed over here
        self.handover, self.fd_server = {}, None
        self.proc = self.server = self.writer = None
        self.waiting, self.next = {}, 0
        self.ready = asyncio.Event()
        self.ctx = Ctx(host, pid)
        self.restarts, self.state, self.isolation = 0, "starting", "unknown"
        self.stopping = False

    async def start(self):
        os.makedirs(self.run_dir, mode=0o700, exist_ok=True)
        harden(os.path.dirname(os.path.dirname(self.run_dir)), self.run_dir)
        if os.path.exists(self.sock_path):
            os.unlink(self.sock_path)
        self.server = await asyncio.start_unix_server(self._connected, path=self.sock_path, limit=LINE_MAX)   # the default, 64 KB, lost any longer answer
        os.chmod(self.sock_path, 0o600)
        self._fd_start()
        await self._spawn()

    async def _spawn(self):
        e = self.host.entries[self.pid]
        self.key = self.host.new_key(self.pid)          # a fresh key every start: turning a plugin on again cancels older ones
        data = self.ctx.data_dir
        pkg_parent = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        env = {"PATH": "/usr/bin:/bin", "HOME": data, "LANG": "C.UTF-8", "PYTHONPATH": pkg_parent, "PYTHONDONTWRITEBYTECODE": "1",
               "MESHFU_PLUGIN_SOCKET": self.sock_path, "MESHFU_PLUGIN_KEY": self.key, "MESHFU_PLUGIN_DATA": data}
        note = os.path.join(self.run_dir, self.pid + ".isolation")
        uid = None
        if os.geteuid() == 0:                           # its own user: only its data folder, its sockets and its code
            uid = plugin_uid(self.host.store, self.pid)
            for root, dirs, files in os.walk(data):
                for n in [root] + [os.path.join(root, f) for f in files + dirs]:
                    os.lchown(n, uid, uid)
            os.chmod(data, 0o700)
            open(note, "w").close()
            for path in (self.sock_path, self.fd_path, note):
                os.chown(path, uid, uid)
            plugins_root = os.path.join(os.path.dirname(os.path.dirname(self.run_dir)), "plugins")
            for folder in [e.folder] + self.host.paths(self.pid):
                up = os.path.dirname(folder)                 # the folders above it, inside the plugins folder: passable
                while up.startswith(plugins_root + os.sep):
                    os.chmod(up, os.stat(up).st_mode | 0o001)
                    up = os.path.dirname(up)
                for root, dirs, files in os.walk(folder):   # its code readable by it (files unpacked with a tight umask too)
                    os.chmod(root, os.stat(root).st_mode | 0o005)
                    for f in files:
                        p = os.path.join(root, f)
                        if not os.path.islink(p):
                            os.chmod(p, os.stat(p).st_mode | 0o004)
        self.ready.clear()
        # subprocess (not the event loop's own) switches the user itself, before the hook; MeshFu's event loop refuses
        # a child that changes user in the hook
        import subprocess
        ids = dict(user=uid, group=uid, extra_groups=[PLUGIN_GID]) if uid is not None else {}
        self.proc = await asyncio.to_thread(subprocess.Popen, [sys.executable, "-m", "meshfu.plugin_host.runner", e.folder], env=env, cwd=data,
                                            preexec_fn=_sandbox(note, uid is not None), stdout=subprocess.DEVNULL, stderr=None, **ids)
        asyncio.get_running_loop().create_task(self._watch(note))

    async def _watch(self, note):
        code = await asyncio.to_thread(self.proc.wait)
        self.ready.clear()
        if self.stopping:
            self.state = "stopped"
            return
        self.restarts += 1
        self.state = "crashed (exit %s)" % code
        log.warning("plugin %s stopped with %s; restart %d", self.pid, code, self.restarts)
        if self.restarts <= 5:
            await asyncio.sleep(min(60, 2 ** self.restarts))
            await self._spawn()

    async def _connected(self, reader, writer):
        try:
            hello = json.loads(await reader.readline())
        except ValueError:
            writer.close()
            return
        if self.host.key_plugin(hello.get("hello")) != self.pid:
            log.warning("plugin %s: a connection with the wrong key was refused", self.pid)
            writer.close()
            return
        self.writer = writer
        try:
            with open(os.path.join(self.run_dir, self.pid + ".isolation")) as fh:
                self.isolation = fh.read().strip()
        except OSError:
            pass
        while True:
            try:
                line = await reader.readline()
            except ValueError:                           # longer than LINE_MAX: dropped, and the plugin is still heard after it
                log.warning("plugin %s sent a message of more than %d MB; it was dropped", self.pid, LINE_MAX >> 20)
                continue
            if not line:
                break
            try:
                msg = json.loads(line)
            except ValueError:
                continue
            if msg.get("ready"):
                self.state = "running"
                self.ready.set()
            elif "call" in msg:
                asyncio.get_running_loop().create_task(self._answer(msg))
            elif "re" in msg and msg["re"] in self.waiting:
                self.waiting.pop(msg["re"]).set_result(msg)
        self.writer = None

    def _fd_start(self):
        """A second private socket: the child names a waiting connection by its one-time token and receives it
        (SCM_RIGHTS). Its own network namespace has no network, so this is its only way out, and only as granted."""
        if os.path.exists(self.fd_path):
            os.unlink(self.fd_path)
        srv = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        srv.bind(self.fd_path)
        os.chmod(self.fd_path, 0o600)
        srv.listen(8)
        self.fd_server = srv

        def serve():
            while True:
                try:
                    conn, _ = srv.accept()
                except OSError:
                    return
                try:
                    conn.settimeout(10)
                    token = conn.recv(100).decode(errors="replace").strip()
                    tcp = self.handover.pop(token, (None, 0))[0]
                    if tcp is None:
                        conn.sendall(b"0")
                    else:
                        socket.send_fds(conn, [b"1"], [tcp.fileno()])
                        tcp.close()
                except OSError:
                    pass
                finally:
                    conn.close()
        threading.Thread(target=serve, daemon=True, name="plugin-fd-" + self.pid).start()

    def _write(self, obj):
        if self.writer is not None:
            self.writer.write((json.dumps(obj, separators=(",", ":"), default=str) + "\n").encode())

    async def _answer(self, msg):
        name, args, mid = msg.get("call"), msg.get("args") or {}, msg.get("id")
        try:
            if name not in CALLS:
                raise ValueError("Unknown call %s." % name)
            if name == "subscribe":
                loop = asyncio.get_running_loop()
                self.ctx.on(str(args.get("event")), lambda radio, data, ev=args.get("event"): loop.call_soon_threadsafe(self._write, {"ev": ev, "radio": radio, "data": data}))
                result = True
            elif name == "send":                       # the plugin can't name an account: per-account limits would be dodged
                result = await self.ctx.send(**{k: v for k, v in args.items() if k in ("radio", "text", "channel", "peer")})
            elif name == "call":
                result = await self.ctx.call(args.get("radio", ""), args.get("method", ""), **(args.get("args") or {}))
            elif name == "fetch":
                st, hd, body = await asyncio.get_running_loop().run_in_executor(None, lambda: self.ctx.fetch(args.get("url", ""), args.get("method", "GET"),
                    base64.b64decode(args["data"]) if args.get("data") else None, args.get("headers") or {}, min(180, float(args.get("timeout") or 20)),
                    int(args.get("max_bytes") or 10 * 1024 * 1024)))
                result = {"status": st, "headers": hd, "body": base64.b64encode(body).decode()}
            elif name == "download":                   # into the plugin's own folder, under a plain name
                result = await asyncio.get_running_loop().run_in_executor(None, lambda: self.ctx.download(args.get("url", ""), args.get("name", ""),
                    min(int(args.get("max_bytes") or 4 * 1024 ** 3), 16 * 1024 ** 3)))
                if os.geteuid() == 0:
                    uid = plugin_uid(self.host.store, self.pid)
                    os.chown(os.path.join(self.ctx.data_dir, args.get("name", "")), uid, uid)
            elif name in ("connect", "listen"):
                tcp = await asyncio.get_running_loop().run_in_executor(None, lambda: self.ctx.connect(args.get("host", ""), args.get("port", 0), args.get("timeout", 10))
                                                                       if name == "connect" else self.ctx.listen(args.get("port", 0)))
                now = time.time()
                for t, (old, at) in list(self.handover.items()):        # never collected: closed after a minute
                    if now - at > 60:
                        self.handover.pop(t, None)
                        old.close()
                token = secrets.token_urlsafe(18)
                self.handover[token] = (tcp, now)
                result = {"token": token}
            elif name == "offer":                      # the child offers a service: calls are carried to it
                svc = str(args.get("name", ""))
                loop = asyncio.get_running_loop()
                self.ctx.offer(svc, lambda **a: asyncio.run_coroutine_threadsafe(self.service(svc, a), loop).result(30))
                result = True
            elif name == "use":
                result = await asyncio.get_running_loop().run_in_executor(None, lambda: self.ctx.use(args.get("service", ""), **(args.get("args") or {})))
            elif name == "tile":
                data, kind = await self.ctx.tile(args.get("z"), args.get("x"), args.get("y"))
                result = {"data": base64.b64encode(data).decode(), "type": kind}
            elif name == "layer_tile":
                data, kind = await self.ctx.layer_tile(args.get("layer_id"), args.get("z"), args.get("x"), args.get("y"))
                result = {"data": base64.b64encode(data).decode(), "type": kind}
            elif name == "overlay":                    # its drawing functions are called in its process
                oid, loop = str(args.get("id", "")), asyncio.get_running_loop()
                meta = dict(args.get("meta") or {})
                kind = args.get("kind")

                def tile(z, x, y, oid=oid):
                    r = asyncio.run_coroutine_threadsafe(self.service("ovt_" + oid, {"z": z, "x": x, "y": y}), loop).result(60)
                    return base64.b64decode(r["data"]), r["type"]

                def shapes(view, oid=oid):
                    return asyncio.run_coroutine_threadsafe(self.service("ovs_" + oid, {"view": view}), loop).result(60)
                self.ctx.overlay(oid, args.get("name", oid), kind, tile=tile if kind == "tiles" else None, shapes=None if kind == "tiles" else shapes, **meta)
                result = True
            elif name == "containers":
                code, out, err = await asyncio.get_running_loop().run_in_executor(None, lambda: self.ctx.containers(args.get("args") or [], args.get("tool", "docker"),
                    min(3600, float(args.get("timeout") or 60)), base64.b64decode(args["feed"]) if args.get("feed") else None, bool(args.get("check", True))))
                result = {"code": code, "out": base64.b64encode(out).decode(), "err": base64.b64encode(err).decode()}
            elif name == "alert":
                result = self.ctx.alert(args.get("kind", ""), args.get("text", ""), **(args.get("data") or {}))
            else:
                fn = getattr(self.ctx, name)
                result = await asyncio.get_running_loop().run_in_executor(None, lambda: fn(**args))
            self._write({"re": mid, "ok": True, "result": result})
        except S.PermissionDenied as e:
            self._write({"re": mid, "ok": False, "error": str(e), "code": "permission_denied"})
        except S.RateLimited as e:
            self._write({"re": mid, "ok": False, "error": str(e), "code": "rate_limited"})
        except Exception as e:
            self._write({"re": mid, "ok": False, "error": str(e)})

    async def http(self, req, timeout=60):
        await asyncio.wait_for(self.ready.wait(), 20)
        self.next += 1
        fut = asyncio.get_running_loop().create_future()
        self.waiting[self.next] = fut
        self._write({"id": self.next, "http": req})
        return await asyncio.wait_for(fut, timeout)

    async def service(self, name, args, timeout=30):
        """Call a service this plugin offers, in its process."""
        await asyncio.wait_for(self.ready.wait(), 20)
        self.next += 1
        fut = asyncio.get_running_loop().create_future()
        self.waiting[self.next] = fut
        self._write({"id": self.next, "svc": name, "args": args})
        msg = await asyncio.wait_for(fut, timeout)
        if not msg.get("ok"):
            raise RuntimeError(msg.get("error", "The service failed."))
        return msg.get("result")

    async def stop(self):
        if self.fd_server is not None:
            try:
                self.fd_server.close()
            except OSError:
                pass
            self.fd_server = None
        self.stopping = True
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:
                await asyncio.wait_for(asyncio.to_thread(self.proc.wait), 5)
            except asyncio.TimeoutError:
                self.proc.kill()
        if self.server:
            self.server.close()
        if os.path.exists(self.sock_path):
            os.unlink(self.sock_path)


class Processes:
    def __init__(self, host, run_dir):
        if len(os.path.join(run_dir, "x" * 32 + ".sock")) > 100:          # Unix socket paths are short
            run_dir = tempfile.mkdtemp(prefix="meshfu-plugins-")
        self.host, self.run_dir, self.procs = host, run_dir, {}

    async def start(self, pid):
        p = PluginProcess(self.host, pid, self.run_dir)
        self.procs[pid] = p
        await p.start()
        return p

    async def stop_all(self):
        for p in list(self.procs.values()):
            await p.stop()

    def view(self, pid):
        p = self.procs.get(pid)
        return None if p is None else {"state": p.state, "restarts": p.restarts, "isolation": p.isolation}

    def route(self, app, pid, prefix, who_of, same_site):
        """Pass requests under `prefix` to the plugin's process."""
        async def forward(request: Request):
            if not same_site(request):
                return Response('{"detail": "This request came from another website."}', 403, media_type="application/json")
            p = self.procs.get(pid)
            if p is None:
                return Response('{"detail": "The plugin is not running."}', 503, media_type="application/json")
            who = who_of(request)
            from ..api.simple_access import opened          # adult and kid accounts: only on a route it opens for them
            if who is not None and who["role"] in ("adult", "kid") and not opened(who["role"], request.method, request.url.path):
                return Response('{"detail": "This account cannot use this.", "code": "not_for_this_level"}', 403, media_type="application/json")
            if who is None and not S.find(self.host.granted(pid), "web:public"):
                return Response('{"detail": "Not signed in."}', 401, media_type="application/json")
            req = {"method": request.method, "path": request.url.path, "query": request.url.query,
                   "headers": [[k, v] for k, v in request.headers.items() if k.lower() not in DROP_HEADERS],
                   "body": base64.b64encode(await request.body()).decode(),
                   "who": dict({"name": who["name"], "role": who["role"]}, **({"opened": True} if who and who["role"] in ("adult", "kid") and opened(who["role"], request.method, request.url.path) else {}))
                          if who else None}
            try:
                res = await p.http(req)
            except asyncio.TimeoutError:
                return Response('{"detail": "The plugin did not answer in time."}', 504, media_type="application/json")
            headers = {k: v for k, v in res.get("headers", []) if k.lower() not in ("content-length", "set-cookie")}
            return Response(base64.b64decode(res.get("body") or ""), res.get("status", 500), headers=headers)

        methods = ["GET", "POST", "PUT", "PATCH", "DELETE"]
        app.add_api_route(prefix, forward, methods=methods, include_in_schema=False)
        app.add_api_route(prefix.rstrip("/") + "/{rest:path}", forward, methods=methods, include_in_schema=False)
