"""The simplified mode's two levels, adult and kid: what each may reach on this server, in one place.

Both rank below viewer (core/auth.py), so every role check in MeshFu refuses them. A request from either first meets
`gate`: only the routes listed here for its level reach their handler, everything else answers 403, including any
route added later. A route opened here still checks who is asking (need("viewer") lets these two through only on an
opened route), and the /api/simple routes answer only with what the account may see:

  adult  the simple view. Its own conversations: direct messages with the radios of the people it may talk with, and the
         group channels of its Safety circles; an administrator may add people and channels for the account. Where
         those people are. Safety for itself (I'm OK, need help, pick me up, check-ins, the sweeps asking it). Find
         (those people, home). Base maps.
  kid    the kids' screen. I'm OK and come and get me (to its Safety circle), where am I (its own position, the nearest
         place name), base maps.

The help guides are part of the page (no route). Plugins' pages and routes are closed to both, except the Safety routes
listed for adults. Other ways to sign in (plugins' signin:check, such as IRC) refuse both levels. The live stream (/ws)
carries only the events each may see (`event_ok`).

Which people and channels an administrator added for an adult account is kept in the preference "simple_access":
{account name: {"people": [contact ids], "channels": [[radio id, channel index], ...]}}.
"""
import asyncio
import json
import re
import time

from fastapi import Body, HTTPException, Request, WebSocketDisconnect
from fastapi.responses import JSONResponse

from ..core.auth import SIMPLE_ROLES

KID, ADULT = SIMPLE_ROLES
REFUSED = "This account is for the %s, which cannot do this. Sign out so that someone with another account can sign in."
WHERE = {ADULT: "simple view", KID: "kids' screen"}

# what both levels need: who am I, sign out, the page's languages and set-up, the place name of where they are, base maps
_BOTH = [
    ("GET", r"/api/me"), ("POST", r"/api/logout"), ("POST", r"/api/login"), ("GET", r"/api/config"),
    ("GET", r"/api/lang"), ("GET", r"/api/lang/[A-Za-z0-9-]+"), ("GET", r"/api/view"),
    ("GET", r"/api/simple/state"), ("GET", r"/api/places/near"), ("GET", r"/api/places/at"),
    ("GET", r"/api/layers/(?P<layer>[^/.]+)/\d+/\d+/\d+", "base_layer"),
]
ALLOW = {
    ADULT: _BOTH + [
        ("GET", r"/api/simple/messages"), ("POST", r"/api/simple/messages"), ("POST", r"/api/simple/seen"),
        ("GET", r"/api/safety"), ("GET", r"/api/safety/bar"), ("POST", r"/api/safety/status"), ("POST", r"/api/safety/notices/seen"),
        ("POST", r"/api/safety/timers"), ("POST", r"/api/safety/timers/\d+/(checkin|extend)"), ("DELETE", r"/api/safety/timers/\d+"),
    ],
    KID: _BOTH + [("POST", r"/api/simple/status")],
}
_COMPILED = {role: [(m, re.compile(rx + r"\Z"), check[0] if check else None) for m, rx, *check in rules] for role, rules in ALLOW.items()}
PAGE = ("/assets/", "/sounds/", "/glyphs/")              # the page itself: the same for everyone, no data


def opened(role, method, path, checks=None):
    """Whether a route is open to this level (role adult or kid). checks: {name: fn(match) -> bool} for routes opened
    only for some of their values (a base map's tiles, not an overlay's)."""
    for m, rx, check in _COMPILED.get(role, ()):
        if m != method and not (m == "GET" and method == "HEAD"):
            continue
        hit = rx.match(path)
        if hit and (check is None or bool(checks and checks.get(check) and checks[check](hit))):
            return True
    return False


ROOT_FILE = re.compile(r"/[A-Za-z0-9_-]+(-[0-9]+)?\.(webmanifest|js|svg|png)\Z")    # the page's own files at the top: sw.js, icons


def page_file(path):
    return path == "/" or path.startswith(PAGE) or bool(ROOT_FILE.match(path))


def forced_view(role):
    """The view a level always has: adults the simple view, kids the kids' screen; None for the other levels."""
    if role == ADULT:
        return {"mode": "simple", "start": "simple", "may_leave": False, "pin": False, "chosen_by_admin": True, "level": ADULT}
    if role == KID:
        return {"mode": "kids", "start": "kids", "may_leave": False, "pin": False, "chosen_by_admin": True, "level": KID}
    return None


class SimpleAccess:
    """Each adult account's conversations and people: the ones an administrator added, and its Safety circles'."""
    TTL = 20

    def __init__(self, store, circles=lambda account: []):
        self.store, self.circles = store, circles
        self._cache = {}

    # ---- what an administrator added
    def _all(self):
        v = self.store.pref("simple_access")
        return v if isinstance(v, dict) else {}

    def added(self, name):
        v = self._all().get(str(name)) or {}
        people = sorted({int(p) for p in v.get("people") or [] if str(p).lstrip("-").isdigit()})
        chans = sorted({(str(c[0]), int(c[1])) for c in v.get("channels") or [] if isinstance(c, (list, tuple)) and len(c) == 2 and str(c[1]).isdigit()})
        return {"people": people, "channels": [list(c) for c in chans]}

    def set_added(self, name, people, channels):
        allv = self._all()
        allv[str(name)] = {"people": [int(p) for p in people or [] if str(p).lstrip("-").isdigit()],
                           "channels": [[str(c[0]), int(c[1])] for c in channels or [] if isinstance(c, (list, tuple)) and len(c) == 2 and str(c[1]).isdigit()]}
        self.store.set_pref("simple_access", allv)
        self._cache.pop(str(name), None)
        return self.added(name)

    # ---- everything this account may see
    def scope(self, name):
        hit = self._cache.get(str(name))
        if hit and time.time() - hit[0] < self.TTL:
            return hit[1]
        added = self.added(name)
        people, channels = set(added["people"]), {tuple(c) for c in added["channels"]}
        try:
            circles = self.circles(str(name)) or []
        except Exception:
            circles = []                                 # Safety off or not answering: only what an administrator added
        for c in circles:
            people |= {int(m) for m in c.get("members") or []}
            ch = c.get("channel")
            if isinstance(ch, dict) and ch.get("radio") and ch.get("index") is not None:
                channels.add((str(ch["radio"]), int(ch["index"])))
        nodes = set()
        if people:
            marks = ",".join("?" * len(people))
            nodes = {(r["radio_id"], r["node_id"]) for r in self.store._all("SELECT radio_id, node_id FROM nodes WHERE person_id IN (%s)" % marks, tuple(people))}
        out = {"people": people, "channels": channels, "nodes": nodes, "circles": [{"id": c.get("id"), "name": c.get("name")} for c in circles]}
        self._cache[str(name)] = (time.time(), out)
        return out

    def forget(self, name=None):
        if name is None:
            self._cache.clear()
        else:
            self._cache.pop(str(name), None)

    def may_talk(self, name, radio, channel=None, peer=None):
        s = self.scope(name)
        if peer:
            return (str(radio), str(peer)) in s["nodes"]
        return channel is not None and (str(radio), int(channel)) in s["channels"]

    def event_ok(self, who, ev):
        """Whether an event of the live stream may go to this account's open page."""
        kind, role = ev.get("kind"), who.get("role")
        if kind == "views":
            return True
        if role != ADULT:
            return False
        data, radio = ev.get("data") or {}, ev.get("radio")
        if kind == "message" and isinstance(data, dict):
            return self.may_talk(who["name"], radio or data.get("radio_id"), data.get("channel"), data.get("peer"))
        if kind in ("node", "node_gone") and isinstance(data, dict):
            return (str(radio or data.get("radio_id")), str(data.get("node_id"))) in self.scope(who["name"])["nodes"]
        return False


def install_gate(app, who_of, checks):
    """The middleware: a request from an adult or kid account reaches only what ALLOW opens for its level."""
    @app.middleware("http")
    async def simple_gate(request: Request, call_next):
        path = request.url.path
        if not page_file(path):
            who = who_of(request)
            if who and who.get("role") in SIMPLE_ROLES and not opened(who["role"], request.method, path, checks):
                return JSONResponse({"detail": REFUSED % WHERE[who["role"]], "code": "not_for_this_level"}, 403)
        return await call_next(request)


def attach(app, store, access, radios, location, layers_list, safety_status, need_simple, need_admin, accounts, audit, hub):
    """The /api/simple routes: the simple view's and the kids' screen's data, only what the account may see."""

    def adult_only(who):
        if who["role"] != ADULT:
            raise HTTPException(403, REFUSED % WHERE.get(who["role"], "simple view"))

    def base_layers():
        return [{k: l.get(k) for k in ("id", "name", "type", "role", "enabled", "minzoom", "maxzoom", "attribution", "url")}
                for l in layers_list() if l.get("role") == "base" and l.get("enabled") and l.get("type") in ("xyz", "wms", "mbtiles", "pmtiles", "geotiff", "gpkg-tiles")]

    @app.get("/api/simple/state")
    def simple_state(who=need_simple):
        """What the simple view (adult) or the kids' screen (kid) shows: base maps for both; for an adult also its
        conversations, the radios and channels they are on (names only), the people it may see with their radios'
        positions, and home."""
        out = {"level": who["role"], "layers": base_layers(), "safety": safety_status() is not None}
        if who["role"] != ADULT:
            return out
        s = access.scope(who["name"])
        threads = [t for t in store.threads() if access.may_talk(who["name"], t["radio_id"], t.get("channel"), t.get("peer"))]
        radio_ids = {t["radio_id"] for t in threads} | {r for r, _ in s["channels"]} | {r for r, _ in s["nodes"]}
        rads = []
        for rid in sorted(radio_ids):
            r = store.radio(rid)
            if not r:
                continue
            try:
                chans = radios.channels(rid) or []
            except Exception:
                chans = []
            rads.append({"id": rid, "protocol": r.get("protocol"), "label": r.get("label") or "",
                         "channels": [{"index": c.get("index"), "name": c.get("name") or ""} for c in chans if (rid, c.get("index")) in s["channels"]]})
        people = [{k: p.get(k) for k in ("id", "name", "color", "nodes", "locked")} for p in store.people() if p["id"] in s["people"]]
        nodes = []
        for rid, nid in sorted(s["nodes"]):
            n = store.node(rid, nid)
            if n:
                nodes.append({k: n.get(k) for k in ("radio_id", "node_id", "long_name", "short_name", "nickname", "lat", "lon", "pos_time", "last_heard", "person_id", "color")})
        home = None
        try:
            v = location.view() or {}
            fix = v.get("fix") or v
            if fix.get("lat") is not None and fix.get("lon") is not None:
                home = {"lat": fix["lat"], "lon": fix["lon"]}
        except Exception:
            home = None
        return dict(out, threads=threads, radios=rads, people=people, nodes=nodes, home=home, circles=s["circles"])

    def conv_or_403(who, radio, channel, peer):
        adult_only(who)
        if not access.may_talk(who["name"], radio, None if peer else channel, peer or None):
            raise HTTPException(403, "This conversation is not one this account may see.")

    @app.get("/api/simple/messages")
    def simple_messages(radio: str, channel: int = 0, peer: str | None = None, before: int | None = None, limit: int = 200, who=need_simple):
        """One of this account's conversations: ?radio=&channel= or ?radio=&peer=."""
        conv_or_403(who, radio, channel, peer)
        return store.messages(radio, channel, peer, before, min(int(limit), 500))

    @app.post("/api/simple/messages")
    async def simple_send(body: dict = Body(...), who=need_simple):
        """Send in one of this account's conversations: {radio, text, channel} or {radio, text, peer}."""
        radio, peer, channel = str(body.get("radio") or ""), body.get("peer") or None, int(body.get("channel") or 0)
        conv_or_403(who, radio, channel, peer)
        text = (body.get("text") or "").strip()
        if not text:
            raise HTTPException(400, "Nothing to send.")
        return await radios.send_text(radio, text, channel=channel, peer=peer, account=who["name"])

    @app.post("/api/simple/seen")
    def simple_seen(body: dict = Body(...), who=need_simple):
        """Mark one of this account's conversations as read: {radio, channel} or {radio, peer}."""
        radio, peer, channel = str(body.get("radio") or ""), body.get("peer") or None, body.get("channel")
        conv_or_403(who, radio, int(channel or 0), peer)
        store.mark_seen(radio, None if peer else int(channel or 0), peer)
        hub.publish(radio, "seen", {"channel": None if peer else int(channel or 0), "peer": peer})
        return {"ok": True}

    @app.post("/api/simple/status")
    async def simple_status(body: dict = Body(...), who=need_simple):
        """The kids' screen: {state: ok | pickup, lat, lon, where: true when it is "send where I am"}. Goes to the
        account's Safety circle, as Safety's own buttons do."""
        state = body.get("state")
        if state not in ("ok", "pickup"):
            raise HTTPException(400, 'Choose "I\'m OK" or "Come and get me".')
        lat, lon = body.get("lat"), body.get("lon")
        try:
            lat, lon = (float(lat), float(lon)) if lat is not None and lon is not None else (None, None)
        except (TypeError, ValueError):
            lat, lon = None, None
        note = "Sending where I am." if body.get("where") else ""
        fn = safety_status()
        if fn is None:
            raise HTTPException(409, "These buttons need the Safety plugin, which is not enabled. Ask an adult or an administrator.")
        try:
            return await asyncio.get_running_loop().run_in_executor(None, lambda: fn(account=who["name"], state=state, lat=lat, lon=lon, note=note))
        except Exception as e:
            raise HTTPException(400, str(e) or "That could not be sent.")

    # ---- administrators: what an adult account may see besides its Safety circles
    @app.get("/api/simple/access")
    def access_list(who=need_admin):
        """Every adult account with the people and channels an administrator added for it."""
        return {"accounts": [dict(name=a["name"], **access.added(a["name"])) for a in accounts() if a["role"] == ADULT]}

    @app.put("/api/simple/access/{name}")
    def access_set(name: str, body: dict = Body(...), who=need_admin):
        """{people: [contact ids], channels: [[radio id, channel index], ...]}: what this adult account may also see and
        talk in, besides its Safety circles."""
        acc = next((a for a in accounts() if a["name"] == name), None)
        if not acc:
            raise HTTPException(404, "Account not found.")
        if acc["role"] != ADULT:
            raise HTTPException(400, "Only an adult (simple) account has a list of people and channels.")
        out = access.set_added(name, body.get("people") or [], body.get("channels") or [])
        audit(who["name"], "simple account's people and channels set", "%s: %d people, %d channels" % (name, len(out["people"]), len(out["channels"])))
        hub.publish(None, "views", None)
        return dict(name=name, **out)


async def filtered_socket(sock, q, who, access, still=None, every=30):
    """The live stream for an adult or kid account: only the events it may see. Few events pass, so sending would not
    notice for days that the browser has gone: the socket is also listened to, and a closed one ends the stream.
    still(): whether the session still holds, asked about every `every` seconds; when it no longer does the socket is
    closed with 1008 and True is returned."""
    async def until_gone():
        try:
            while (await sock.receive())["type"] != "websocket.disconnect":
                pass
        except Exception:                        # a socket that cannot be read any more is gone too
            pass
    gone = asyncio.ensure_future(until_gone())
    checked = time.monotonic()
    try:
        while not q.dropped:
            getter = asyncio.ensure_future(q.get())
            await asyncio.wait({getter, gone}, timeout=every, return_when=asyncio.FIRST_COMPLETED)
            if gone.done():
                getter.cancel()
                raise WebSocketDisconnect()
            if still is not None and time.monotonic() - checked >= every:     # signed out, disabled, expired or a changed role
                if not still():
                    getter.cancel()
                    await sock.close(1008)
                    return True
                checked = time.monotonic()
            if not getter.done():
                getter.cancel()
                continue
            msg = getter.result()
            try:
                ok = access.event_ok(who, json.loads(msg))
            except Exception:
                ok = False
            if ok:
                await sock.send_text(msg)
    finally:
        gone.cancel()
