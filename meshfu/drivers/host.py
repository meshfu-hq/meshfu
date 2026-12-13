"""Runs each radio's driver in its own process and watches it.

A driver that dies is started again after a growing pause. A driver that grows past its limits (threads, open
files, memory) is killed and started again, and the reason is kept as the radio's error: one bad library cannot
take the server or the other radios down."""
import asyncio, base64, itertools, json, logging, os, re, sys, time

from .base import RadioError

LIMITS = {"threads": 128, "files": 256, "rss_mb": 512}
LINE_MAX = 1 << 20              # the longest line a driver may send; a longer one is dropped (and fails the request it answers)
log = logging.getLogger("meshfu.drivers")
BACKOFF = (2, 5, 15, 30, 60)


def pause_for(fails):
    """Seconds before the next start: short after a driver that ran a while (fails 0) or failed once, longer after each
    quick failure in a row."""
    return BACKOFF[max(0, min(fails, len(BACKOFF)) - 1)]


def proc_use(pid):
    """{threads, files, rss_mb} of a process, from /proc; None when it is gone."""
    try:
        use = {"files": len(os.listdir("/proc/%d/fd" % pid))}
        for line in open("/proc/%d/status" % pid):
            if line.startswith("Threads:"):
                use["threads"] = int(line.split()[1])
            elif line.startswith("VmRSS:"):
                use["rss_mb"] = int(line.split()[1]) // 1024
        return use
    except OSError:
        return None


class RadioProc:
    def __init__(self, host, radio_id, protocol, conn, options):
        self.host, self.radio_id, self.protocol, self.conn, self.options = host, radio_id, protocol, conn, options or {}
        self.proc = None
        self.wanted = False
        self.status = {"state": "disconnected", "error": "", "connected_at": None, "me": {}}
        self.about = {}
        self.restarts = 0
        self.channels = []
        self._said = ""
        self._ids = itertools.count(1)
        self._waiting = {}
        self._task = None

    # ---- life
    def start(self):
        self.wanted = True
        if not self._task or self._task.done():
            self._task = asyncio.create_task(self._keep())

    async def stop(self):
        self.wanted = False
        if self.proc and self.proc.returncode is None:
            try:
                await asyncio.wait_for(self._request({"op": "stop"}), 3)
            except Exception:
                pass
            await self._kill()
        t = self._task
        if t:
            t.cancel()
            if t is not asyncio.current_task():          # so that a start right after this one begins afresh
                try:
                    await asyncio.wait_for(asyncio.shield(t), 5)
                except BaseException:
                    pass
        self._set_status("disconnected", "")

    async def _kill(self):
        p = self.proc
        if p and p.returncode is None:
            p.kill()
            await p.wait()

    def _set_status(self, state, error, me=None):
        s = dict(self.status, state=state, error=error)
        if me is not None:
            s["me"] = me
        if state == "connected" and self.status["state"] != "connected":
            s["connected_at"] = time.time()
        if s != self.status:
            self.status = s
            self.host.on_event(self.radio_id, "status", s)

    async def _keep(self):
        fails = 0
        while self.wanted:
            began = time.time()
            why = await self._run_once()
            if not self.wanted:
                break
            fails = 0 if time.time() - began > 120 else fails + 1
            self.restarts += 1
            pause = pause_for(fails) * self.host.backoff_scale
            self._set_status("error", "%s; trying again in %d s" % (why, pause) if pause >= 1 else why)
            await asyncio.sleep(pause)

    async def _run_once(self):
        """Start the driver and stay with it until it ends. Returns why it ended."""
        self._set_status("connecting", "")
        if self.host.before_start:
            try:
                await self.host.before_start(self)
            except Exception:
                pass
        spec = self.host.resolve(self.protocol) if getattr(self.host, "resolve", None) else None
        env = dict(os.environ, MESHFU_DRIVER=json.dumps(spec)) if spec else None
        self.proc = await asyncio.create_subprocess_exec(
            sys.executable, "-m", "meshfu.drivers.runner", self.protocol, env=env,
            stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL, limit=LINE_MAX)
        reader = asyncio.create_task(self._read())
        watcher = asyncio.create_task(self._watch())
        why, self._said, self.about = "The driver stopped.", "", {}
        try:
            started = self._request({"op": "start", "conn": self.conn, "options": self.options})
            await asyncio.wait({started, reader}, timeout=30, return_when=asyncio.FIRST_COMPLETED)
            if not started.done():
                raise RadioError("The driver exited during startup." if reader.done() else "The driver did not start within 30 s.")
            self.about = started.result()
            done, _ = await asyncio.wait({reader, watcher}, return_when=asyncio.FIRST_COMPLETED)
            if watcher in done and watcher.result():
                why = watcher.result()
            elif self._said:
                why = self._said
        except RadioError as e:
            why = self._said or str(e)
        finally:
            reader.cancel()
            watcher.cancel()
            await self._kill()
            for fut in self._waiting.values():
                if not fut.done():
                    fut.set_exception(RadioError("The radio's driver stopped."))
            self._waiting.clear()
        return why

    async def _line(self):
        """The driver's next line; b"" at its end; None for a line over the limit, which is read past and dropped (one
        too-large answer fails its own request, it does not end the driver)."""
        out = self.proc.stdout
        try:
            return await out.readuntil(b"\n")
        except asyncio.IncompleteReadError as e:      # the end, perhaps after a last line without its newline
            return e.partial
        except asyncio.LimitOverrunError as e:
            head, need = b"", e.consumed
        while True:                                   # take what is buffered up to the newline, keeping only the start
            head = (head + await out.read(need))[:64]
            try:
                await out.readuntil(b"\n")
                break
            except asyncio.IncompleteReadError:
                break
            except asyncio.LimitOverrunError as e:
                need = e.consumed
        m = re.match(rb'\{"re":(\d+)', head)          # the runner writes "re" first, without spaces
        log.warning("radio %s: a line from its driver over %d bytes was dropped", self.radio_id, LINE_MAX)
        if m:
            fut = self._waiting.pop(int(m.group(1)), None)
            if fut and not fut.done():
                fut.set_exception(RadioError("The answer from the radio was too large."))
        return None

    async def _read(self):
        while True:
            line = await self._line()
            if line is None:
                continue
            if not line:
                return
            try:
                msg = json.loads(line)
            except ValueError:
                continue
            if "re" in msg:
                fut = self._waiting.pop(msg["re"], None)
                if fut and not fut.done():
                    if msg.get("ok"):
                        fut.set_result(msg.get("result"))
                    else:
                        fut.set_exception(RadioError(msg.get("error") or "The driver failed."))
            elif msg.get("ev") == "status":
                d = msg.get("data") or {}
                if d.get("state") == "error":
                    self._said = d.get("error") or self._said
                self._set_status(d.get("state", "error"), d.get("error", ""), d.get("me"))
                if d.get("state") == "connected":
                    asyncio.create_task(self._learn())
            elif msg.get("ev") == "packet":
                d = msg.get("data") or {}
                if d.get("raw_b64"):
                    d["raw"] = base64.b64decode(d.pop("raw_b64"))
                self.host.on_packet(self.radio_id, d)
            elif msg.get("ev") == "channels":            # the driver's channels changed: read them again (with keys)
                asyncio.create_task(self._learn())
            elif "ev" in msg:
                self.host.on_event(self.radio_id, msg["ev"], msg.get("data"))

    async def _watch(self):
        """Ends with a reason when the driver is over a limit; never ends otherwise."""
        while True:
            await asyncio.sleep(self.host.watch_every)
            use = proc_use(self.proc.pid)
            if use is None:
                return ""
            for k, most in self.host.limits.items():
                if use.get(k, 0) > most:
                    return "The driver was stopped: it used %d %s (limit %d)." % (use[k], {"rss_mb": "MB of memory"}.get(k, k), most)

    async def _learn(self):
        """After connecting: read what the page needs to know about the radio (its channels, with keys)."""
        for _ in range(100):                     # "connected" can arrive a moment before the driver's own description
            if self.about:
                break
            await asyncio.sleep(0.05)
        if "channels" in self.about.get("capabilities", ()):
            try:
                self.channels = await self.call("channels", timeout=100)
                self.host.on_event(self.radio_id, "channels", None)
            except RadioError:
                pass

    def _request(self, msg):
        mid = next(self._ids)
        fut = asyncio.get_running_loop().create_future()
        self._waiting[mid] = fut
        self.proc.stdin.write((json.dumps(dict(msg, id=mid)) + "\n").encode())
        return fut

    # what a driver may be told while it is still starting ("connecting"): the server's position, which some sources
    # wait for before they can begin at all (an online aircraft source asks for the area around it). Everything else
    # needs a connected radio; a driver that cannot use the position yet says so itself.
    WHILE_STARTING = ("set_position",)

    async def call(self, method, timeout=30, **args):
        state = self.status["state"]
        if not self.proc or self.proc.returncode is not None or not (state == "connected" or (state == "connecting" and method in self.WHILE_STARTING)):
            raise RadioError("The radio is not connected" + ((": " + self.status["error"]) if self.status["error"] else "."))
        try:
            return await asyncio.wait_for(self._request({"op": "call", "method": method, "args": args}), timeout)
        except asyncio.TimeoutError:
            raise RadioError("The radio did not respond within %d s." % timeout)


class DriverHost:
    def __init__(self, on_packet, on_event, limits=None, watch_every=10, backoff_scale=1):
        self.on_packet, self.on_event = on_packet, on_event
        self.limits = dict(LIMITS, **(limits or {}))
        self.watch_every, self.backoff_scale = watch_every, backoff_scale
        self.radios = {}
        self.before_start = None        # async fn(radio process), run before each start of a driver

    def add(self, radio_id, protocol, conn, options=None):
        self.radios[radio_id] = RadioProc(self, radio_id, protocol, conn, options)
        return self.radios[radio_id]

    def get(self, radio_id):
        return self.radios.get(radio_id)

    async def remove(self, radio_id):
        r = self.radios.pop(radio_id, None)
        if r:
            await r.stop()

    async def close(self):
        await asyncio.gather(*(r.stop() for r in self.radios.values()), return_exceptions=True)
