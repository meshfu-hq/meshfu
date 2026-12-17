"""Web hooks: every chosen kind of event is sent, as it happens, to a web address of your choosing, so another
program (a logger, a chat relay, a home-automation rule) can follow the meshes without holding a connection open.

Each event is one HTTP POST with a JSON body {"radio", "kind", "data", "t"}, the shape the page gets over the
WebSocket. With a secret set, the header X-Multimesh-Signature carries "sha256=" and the HMAC-SHA256 of the body
(the header keeps Multimesh's name so existing receivers go on working). Delivery is tried once, in order, and
never holds up the radios."""
import asyncio, hashlib, hmac, json, time, urllib.request
from urllib.parse import urlsplit

from ..core import netsafe
from ..drivers.base import RadioError

KINDS = ("message", "node", "status", "tool", "alert", "incident")


def post(url, body, secret="", timeout=6):
    headers = {"Content-Type": "application/json", "User-Agent": "meshfu"}
    if secret:
        headers["X-Multimesh-Signature"] = "sha256=" + hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()
    # the address an administrator set is used as given (a receiver on this machine is fine); a redirect may not lead
    # back into this server unless that address did (core/netsafe.py)
    with netsafe.urlopen(urllib.request.Request(url, data=body, headers=headers, method="POST"), timeout=timeout) as r:
        return r.status


class Hooks:
    def __init__(self, store, hub, vault, send=post):
        self.store, self._send, self.vault = store, send, vault
        for r in store._all("SELECT id, secret FROM hooks"):
            if r["secret"] and not r["secret"].startswith(vault.MARK):
                store._run("UPDATE hooks SET secret=? WHERE id=?", (vault.seal(r["secret"]), r["id"]))
        self._q, self._task = None, None
        hub.listeners.append(self._on_event)

    is_dark = staticmethod(lambda: False)

    def start(self):
        self._q = asyncio.Queue(maxsize=1000)
        self._task = asyncio.create_task(self._work())

    async def close(self):
        if self._task:
            self._task.cancel()

    def _check(self, body, new):
        out = {}
        if "url" in body or new:
            url = str(body.get("url") or "").strip()
            try:
                parts = urlsplit(url)
                parts.hostname                       # a malformed address (an IPv6 one without brackets) is refused, not a crash
            except ValueError:
                raise RadioError("That webhook URL is not a valid web address.")
            if parts.scheme not in ("http", "https") or not parts.netloc or len(url) > 500:
                raise RadioError("A webhook URL must start with http:// or https://.")
            out["url"] = url
        if "kinds" in body or new:
            kinds = [k for k in (body.get("kinds") or ["message"]) if k in KINDS]
            if not kinds:
                raise RadioError("Choose at least one event type: " + ", ".join(KINDS))
            out["kinds"] = ",".join(kinds)
        if "secret" in body:
            out["secret"] = str(body["secret"] or "")[:200]
        if "enabled" in body:
            out["enabled"] = 1 if body["enabled"] else 0
        return out

    def list(self):
        return [{"id": r["id"], "url": r["url"], "kinds": (r["kinds"] or "").split(","), "enabled": bool(r["enabled"]), "has_secret": bool(r["secret"]),
                 "last_t": r["last_t"], "last_result": r["last_result"]} for r in self.store._all("SELECT * FROM hooks ORDER BY id")]

    def add(self, body):
        f = self._check(body, True)
        self.store._run("INSERT INTO hooks (url, kinds, secret, enabled, created) VALUES (?,?,?,?,?)", (f["url"], f["kinds"], self.vault.seal(f.get("secret", "")), f.get("enabled", 1), time.time()))

    def update(self, hook_id, body):
        for k, v in self._check(body, False).items():
            self.store._run("UPDATE hooks SET %s=? WHERE id=?" % k, (self.vault.seal(v) if k == "secret" else v, hook_id))

    def remove(self, hook_id):
        self.store._run("DELETE FROM hooks WHERE id=?", (hook_id,))

    def _on_event(self, radio_id, kind, data):
        if kind in KINDS and self._q is not None:
            try:
                self._q.put_nowait((None, {"radio": radio_id, "kind": kind, "data": data, "t": time.time()}))
            except asyncio.QueueFull:
                pass

    async def test(self, hook_id):
        row = self.store._one("SELECT * FROM hooks WHERE id=?", (hook_id,))
        if not row:
            raise RadioError("That webhook no longer exists.")
        return await self._deliver(row, {"radio": None, "kind": "test", "data": {"text": "Test message from MeshFu"}, "t": time.time()})

    async def _deliver(self, row, event):
        if self.is_dark():
            return "not sent: MeshFu is dark"
        body = json.dumps(event, default=str).encode()
        try:
            result = "HTTP %s" % await asyncio.get_running_loop().run_in_executor(None, self._send, row["url"], body, self.vault.open(row["secret"]) or "")
        except Exception as e:
            result = "failed: %s" % (str(e)[:120] or e.__class__.__name__)
        self.store._run("UPDATE hooks SET last_t=?, last_result=? WHERE id=?", (time.time(), result, row["id"]))
        return result

    async def _work(self):
        while True:
            _, event = await self._q.get()
            for row in self.store._all("SELECT * FROM hooks WHERE enabled=1"):
                if event["kind"] in (row["kinds"] or "").split(","):
                    await self._deliver(row, event)
