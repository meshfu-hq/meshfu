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
CALLS = ("granted", "radios", "nodes", "tracks", "location", "messages", "metrics_latest", "metrics_series", "send", "alert", "audit", "options", "subscribe", "emit", "dark", "fetch", "call", "channels", "channel_members", "serial_ports", "connect", "metrics_since", "seal", "unseal", "stats", "server_stats", "offer", "use", "tile", "layer_tile", "listen", "sign_in", "overlay", "overlay_remove", "places", "place_near", "fill", "layers", "deployment", "printers", "print_file", "containers", "has", "folder", "download", "contacts", "incidents",
         "tak_devices", "tak_put", "tak_drop", "tak_say", "tak_file", "tak_file_drop", "companion", "companion_host", "radio_add")
MEMORY = 2 << 30
LINE_MAX = 64 << 20                 # the longest message a plugin's process may send: an answer with a map picture or a file in it
BODY_MAX = 48 << 20                 # the largest request body passed to a plugin's process: it goes in one message, as base64 (64 MB)
DROP_HEADERS = ("cookie", "authorization", "host", "content-length")
CLONE_NEWUSER, CLONE_NEWNET, PR_SET_NO_NEW_PRIVS = 0x10000000, 0x40000000, 38


# what a plugin may answer on MeshFu's origin without a sandbox: data and code the page loads, never a document
PLAIN_TYPES = ("text/javascript", "application/javascript", "text/css", "application/json", "application/geo+json", "application/x-protobuf",
               "application/vnd.mapbox-vector-tile", "application/octet-stream", "application/wasm", "application/pdf", "text/plain", "text/csv",
               "application/zip", "application/gzip")


def sandbox_headers(kind):
    """Headers for something a plugin serves: nosniff always, and a sandbox (an origin of its own, scripts allowed)
    for anything that could be a document: HTML, SVG, XML and every type not known to be plain data."""
    k = (kind or "").split(";")[0].strip().lower()
    plain = k in PLAIN_TYPES or (k.startswith(("image/", "font/", "audio/", "video/")) and "svg" not in k and "xml" not in k)
    return {"X-Content-Type-Options": "nosniff"} if plain else {"X-Content-Type-Options": "nosniff", "Content-Security-Policy": "sandbox allow-scripts allow-forms"}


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
    MeshFu's own files and folders keep nothing for other users. tak/ is left as it is: a TAK server installed there by an
    earlier version has its own owners for its containers."""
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


PROCESSES = 64                      # a plugin with its own user starts at most this many processes and threads
# seccomp: the system calls numbers and audit architectures this filter knows (other machines: no filter, said so)
_SECCOMP_ARCH = {"x86_64": (0xC000003E, 41, 425), "aarch64": (0xC00000B7, 198, 425)}      # (arch, socket, io_uring_setup)


def no_network_filter():
    """A seccomp filter for a plugin without a network grant: socket() only for local (Unix) sockets, no io_uring (it
    can open sockets around the filter), no system calls of another architecture. Everything a plugin may reach goes
    through MeshFu (ctx.fetch, ctx.connect), which checks its grants; this keeps it from opening its own. Installed
    without any privilege (after no_new_privs), unlike a network namespace, which Docker's defaults refuse.
    Returns the filter program (bytes) or None on a machine it does not know."""
    import platform, struct
    known = _SECCOMP_ARCH.get(platform.machine())
    if not known:
        return None
    arch, nr_socket, nr_uring = known
    LD, JEQ, RET = 0x20, 0x15, 0x06
    ALLOW, DENY = 0x7FFF0000, 0x00050000 | 13                     # SECCOMP_RET_ERRNO(EACCES)
    prog = [
        (LD, 0, 0, 4),                    # arch
        (JEQ, 1, 0, arch),
        (RET, 0, 0, DENY),                # another architecture's system calls: refused
        (LD, 0, 0, 0),                    # the system call number
        (JEQ, 0, 1, nr_uring),
        (RET, 0, 0, DENY),
        (JEQ, 0, 3, nr_socket),
        (LD, 0, 0, 16),                   # socket(): its first argument, the address family
        (JEQ, 1, 0, 1),                   # AF_UNIX: allowed
        (RET, 0, 0, DENY),
        (RET, 0, 0, ALLOW),
    ]
    return b"".join(struct.pack("<HBBI", *ins) for ins in prog)


def _install_filter(libc, program):
    import struct
    class Prog(ctypes.Structure):
        _fields_ = [("len", ctypes.c_ushort), ("filter", ctypes.c_char_p)]
    buf = ctypes.create_string_buffer(program, len(program))
    p = Prog(len(program) // 8, ctypes.cast(buf, ctypes.c_char_p))
    return libc.prctl(22, 2, ctypes.byref(p), 0, 0) == 0           # PR_SET_SECCOMP, SECCOMP_MODE_FILTER


def _sandbox(note_path, own_user=False, network=False):
    """Runs in the child just before the plugin starts, already as its own user when MeshFu is root (subprocess
    switched it): its own user and network namespaces where the kernel allows them, else (no network grant) a filter
    that refuses it network sockets; then limits, a process cap included when it has a user of its own (the cap counts
    every process of that user, so not when it shares MeshFu's)."""
    def apply():
        libc = ctypes.CDLL(None, use_errno=True)
        parts = ["own user"] if own_user else []
        if not network and libc.unshare(CLONE_NEWUSER | CLONE_NEWNET) == 0:      # a granted network is left as it is
            parts.append("no network")
        libc.prctl(PR_SET_NO_NEW_PRIVS, 1, 0, 0, 0)
        if "no network" not in parts and not network:
            prog = no_network_filter()
            if prog and _install_filter(libc, prog):
                parts.append("no network")
        if network:
            parts.append("network (granted)")
        resource.setrlimit(resource.RLIMIT_AS, (MEMORY, MEMORY))
        resource.setrlimit(resource.RLIMIT_NOFILE, (256, 256))
        resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
        if own_user:
            resource.setrlimit(resource.RLIMIT_NPROC, (PROCESSES, PROCESSES))
            parts.append("at most %d processes" % PROCESSES)
        isolated = ", ".join(parts) or "none"
        try:
            with open(note_path, "w") as fh:
                fh.write(isolated)
        except OSError:
            pass
    return apply


class PluginProcess:
    def __init__(self, host, pid, run_dir, data_dir=None):
        self.host, self.pid = host, pid
        self.run_dir = run_dir
        # MeshFu's data folder, given: run_dir is in a temporary folder when the data folder's path is long
        self.data_dir = data_dir or os.path.dirname(os.path.dirname(run_dir))
        self.subscribed = set()                         # events it listens to: listened to once, however often it restarts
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
        harden(self.data_dir, self.run_dir)
        if os.path.exists(self.sock_path):
            os.unlink(self.sock_path)
        self.server = await asyncio.start_unix_server(self._connected, path=self.sock_path, limit=LINE_MAX)   # the default, 64 KB, lost any longer answer
        os.chmod(self.sock_path, 0o600)
        self.sock_ino = os.stat(self.sock_path).st_ino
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
            plugins_root = os.path.join(self.data_dir, "plugins")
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
                                            preexec_fn=_sandbox(note, uid is not None, self.wants_network()), stdout=subprocess.DEVNULL, stderr=None, **ids)
        asyncio.get_running_loop().create_task(self._watch(note))

    def wants_network(self):
        """Whether the plugin was granted any network or internet scope: only then may it open sockets of its own."""
        try:
            return any(str(s).split(":")[0] in ("network", "internet") for s in self.host.granted(self.pid))
        except Exception:
            return False

    async def _watch(self, note):
        began = time.time()
        code = await asyncio.to_thread(self.proc.wait)
        self.ready.clear()
        if self.stopping:
            self.state = "stopped"
            return
        if time.time() - began > 600:            # ran well for ten minutes: a crash now starts the count again
            self.restarts = 0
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
                if not isinstance(msg, dict):
                    continue
                if msg.get("ready"):
                    self.state = "running"
                    self.ready.set()
                elif "call" in msg:
                    asyncio.get_running_loop().create_task(self._answer(msg))
                elif "re" in msg:
                    # an answer MeshFu stopped waiting for (timed out) is dropped: it must never end this loop
                    fut = self.waiting.pop(msg["re"], None) if isinstance(msg["re"], (int, str)) else None
                    if fut is not None and not fut.done():
                        fut.set_result(msg)
            except Exception:                            # one bad message from a plugin never stops MeshFu hearing it
                log.warning("plugin %s sent a message that could not be handled", self.pid, exc_info=True)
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
            if not self.host.enabled(self.pid):          # disabled while its process still runs: nothing more for it
                raise S.PermissionDenied(name, "This plugin is disabled.")
            if name == "subscribe":
                ev = str(args.get("event"))
                if ev not in self.subscribed:            # a restarted process subscribes again: still one listener
                    loop = asyncio.get_running_loop()
                    self.ctx.on(ev, lambda radio, data, ev=ev: loop.call_soon_threadsafe(self._write, {"ev": ev, "radio": radio, "data": data}))
                    self.subscribed.add(ev)
                result = True
            elif name == "send":                       # the plugin can't name an account: per-account limits would be dodged
                result = await self.ctx.send(**{k: v for k, v in args.items() if k in ("radio", "text", "channel", "peer")})
            elif name == "call":
                result = await self.ctx.call(args.get("radio", ""), args.get("method", ""), **(args.get("args") or {}))
            elif name == "fetch":
                st, hd, body = await asyncio.get_running_loop().run_in_executor(None, lambda: self.ctx.fetch(args.get("url", ""), args.get("method", "GET"),
                    base64.b64decode(args["data"]) if args.get("data") else None, args.get("headers") or {}, min(180, float(args.get("timeout") or 20)),
                    int(args.get("max_bytes") or 10 * 1024 * 1024), bool(args.get("https_only"))))
                result = {"status": st, "headers": hd, "body": base64.b64encode(body).decode()}
            elif name == "companion":                  # this plugin's own companion container only (see Host.companion_call)
                st, ans = await asyncio.get_running_loop().run_in_executor(None, lambda: self.ctx.companion(str(args.get("method", "GET")), str(args.get("path", "")),
                    args.get("body"), min(120, float(args.get("timeout") or 15))))
                result = {"status": st, "answer": ans}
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
                self.ctx.offer(svc, lambda **a: asyncio.run_coroutine_threadsafe(self.service(svc, a), loop).result(30), needs=args.get("needs") or None)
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
            elif name == "tak_put":
                result = self.ctx.tak_put(args.get("id", ""), **(args.get("spec") or {}))
            else:
                fn = getattr(self.ctx, name)
                result = await asyncio.get_running_loop().run_in_executor(None, lambda: fn(**args))
            self._write({"re": mid, "ok": True, "result": result})
        except S.PermissionDenied as e:
            self._write({"re": mid, "ok": False, "error": str(e), "code": "permission_denied"})
        except S.RateLimited as e:
            self._write({"re": mid, "ok": False, "error": str(e), "code": "rate_limited"})
        except S.CompanionError as e:
            self._write({"re": mid, "ok": False, "error": str(e), "code": "companion"})
        except Exception as e:
            self._write({"re": mid, "ok": False, "error": str(e)})

    async def http(self, req, timeout=60):
        await asyncio.wait_for(self.ready.wait(), 20)
        self.next += 1
        mid, fut = self.next, asyncio.get_running_loop().create_future()
        self.waiting[mid] = fut
        try:
            self._write({"id": mid, "http": req})
            return await asyncio.wait_for(fut, timeout)
        finally:
            self.waiting.pop(mid, None)

    async def service(self, name, args, timeout=30):
        """Call a service this plugin offers, in its process."""
        await asyncio.wait_for(self.ready.wait(), 20)
        self.next += 1
        mid, fut = self.next, asyncio.get_running_loop().create_future()
        self.waiting[mid] = fut
        try:
            self._write({"id": mid, "svc": name, "args": args})
            msg = await asyncio.wait_for(fut, timeout)
        finally:
            self.waiting.pop(mid, None)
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
            try:
                self.proc.terminate()
                try:
                    await asyncio.wait_for(asyncio.to_thread(self.proc.wait), 5)
                except asyncio.TimeoutError:
                    self.proc.kill()
            except PermissionError:          # root without CAP_KILL cannot signal a plugin's own user: say so, plainly
                log.error("plugin %s could not be stopped: MeshFu may not signal its process (add KILL to the container's "
                          "cap_add, as compose.yaml has it); it keeps running until MeshFu restarts", self.pid)
        if self.server:
            self.server.close()
        try:
            if os.stat(self.sock_path).st_ino == getattr(self, "sock_ino", None):
                os.unlink(self.sock_path)
        except OSError:
            pass


class Processes:
    def __init__(self, host, run_dir):
        self.data_dir = os.path.dirname(os.path.dirname(run_dir))          # <data>/run/plugins: noted before it may move
        if len(os.path.join(run_dir, "x" * 32 + ".sock")) > 100:          # Unix socket paths are short
            run_dir = tempfile.mkdtemp(prefix="meshfu-plugins-")
        self.host, self.run_dir, self.procs = host, run_dir, {}
        self.locks = {}

    def _lock(self, pid):
        """Starts and stops of one plugin one at a time: switched on and off at once, it ends with one process, or none."""
        return self.locks.setdefault(pid, asyncio.Lock())

    async def stop(self, pid):
        """Stop one plugin's process (it was disabled)."""
        async with self._lock(pid):
            p = self.procs.pop(pid, None)
            if p is not None:
                await p.stop()

    async def start(self, pid):
        async with self._lock(pid):
            old = self.procs.pop(pid, None)
            if old is not None:              # never two processes for one plugin
                await old.stop()
            if not self.host.enabled(pid):   # switched off while this start waited its turn
                return None
            p = PluginProcess(self.host, pid, self.run_dir, self.data_dir)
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
                return Response('{"detail": "This account level cannot use this plugin.", "code": "not_for_this_level"}', 403, media_type="application/json")
            if who is None and not S.find(self.host.granted(pid), "web:public"):
                return Response('{"detail": "Not signed in."}', 401, media_type="application/json")
            # the body goes to the process in one message (base64), so it is held in memory: bounded, read no further
            too_big = Response('{"detail": "The upload is larger than %d MB."}' % (BODY_MAX >> 20), 413, media_type="application/json")
            if (request.headers.get("content-length") or "0").isdigit() and int(request.headers.get("content-length") or 0) > BODY_MAX:
                return too_big
            body = bytearray()
            async for chunk in request.stream():
                body += chunk
                if len(body) > BODY_MAX:
                    return too_big
            req = {"method": request.method, "path": request.url.path, "query": request.url.query,
                   "headers": [[k, v] for k, v in request.headers.items() if k.lower() not in DROP_HEADERS],
                   "body": base64.b64encode(bytes(body)).decode(),
                   "who": dict({"name": who["name"], "role": who["role"], "kind": who.get("kind") or ""}, **({"opened": True} if who and who["role"] in ("adult", "kid") and opened(who["role"], request.method, request.url.path) else {}))
                          if who else None}
            try:
                res = await p.http(req)
            except asyncio.TimeoutError:
                return Response('{"detail": "The plugin did not answer in time."}', 504, media_type="application/json")
            headers = {k: v for k, v in res.get("headers", []) if k.lower() not in ("content-length", "set-cookie", "content-security-policy", "x-content-type-options")}
            kind = next((v for k, v in headers.items() if k.lower() == "content-type"), "")
            # answered on MeshFu's own origin: a page (HTML, SVG, anything that is not plain data) runs in a sandbox of its
            # own, never with the signed-in person's session, and no browser guesses another type
            headers.update(sandbox_headers(kind))
            return Response(base64.b64decode(res.get("body") or ""), res.get("status", 500), headers=headers)

        methods = ["GET", "POST", "PUT", "PATCH", "DELETE"]
        app.add_api_route(prefix, forward, methods=methods, include_in_schema=False)
        app.add_api_route(prefix.rstrip("/") + "/{rest:path}", forward, methods=methods, include_in_schema=False)
