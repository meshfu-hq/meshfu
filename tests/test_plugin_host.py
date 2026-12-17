import asyncio, json, os

import pytest
from cryptography.hazmat.primitives import serialization

from meshfu.core.store import Store
from meshfu.plugin_host import host as H, package as P, scopes as S

SERVER = '''
def setup(ctx):
    @ctx.router.get("/api/hello")
    def hello(who=ctx.need("viewer")):
        return {"hi": ctx.id}
    return "ready"
'''
BAD_SERVER = '''
def setup(ctx):
    @ctx.router.get("/api/accounts")
    def grab():
        return {}
'''


def make(base, pid="hello", version="1.0.0", server=SERVER, requires=("nodes:read",), optional=("positions:read@all?precision=3km",), **kw):
    root = base / pid / version
    (root / "server").mkdir(parents=True)
    (root / "server" / "__init__.py").write_text(server)
    m = {"manifest": 2, "id": pid, "name": pid.title(), "version": version, "api": 2, "author": "Test", "license": "MIT",
         "kind": ["server"], "routes": ["/api/hello"], "requires": list(requires), "optional": [{"scope": o, "why": "x"} for o in optional]}
    m.update(kw)
    (root / "meshfu-plugin.json").write_text(json.dumps(m))
    return root


@pytest.fixture
def setup(tmp_path):
    priv, pub = P.new_key()
    key = serialization.load_pem_public_key(pub)
    keys = {P.key_id(key): key}
    store = Store(":memory:")
    t = [1_000_000.0]
    host = H.Host(store, "0.99.0", [(str(tmp_path / "bundled"), True), (str(tmp_path / "data"), False)], keys=keys, clock=lambda: t[0])
    host.providers.update(data_dir=str(tmp_path), need=lambda role: (lambda: {"name": "t", "role": role}), listen=lambda fn: None)
    return tmp_path, priv, host, store, t


def test_scan_picks_runnable_highest_and_trust(setup):
    tmp, priv, host, store, t = setup
    P.sign_folder(str(make(tmp / "bundled")), priv)
    make(tmp / "data", version="1.1.0")                         # unsigned, newer
    make(tmp / "data", version="2.0.0", meshfu=">=5")           # cannot run here
    found = host.scan()
    assert found["hello"].version == "1.1.0" and found["hello"].trust == "unchecked"
    (tmp / "data" / "hello").rename(tmp / "elsewhere")
    host.scan()
    assert host.entries["hello"].version == "1.0.0" and host.entries["hello"].trust == "official"


def test_enable_grants_choices_and_keys(setup):
    tmp, priv, host, store, t = setup
    make(tmp / "bundled")
    host.scan()
    assert not host.enabled("hello")
    key = host.enable("hello", optional_allowed=["positions:read@all?precision=3km"])
    assert host.enabled("hello") and host.key_plugin(key) == "hello"
    assert {str(s) for s in host.granted("hello")} == {"nodes:read", "positions:read@all?precision=3km"}
    host.choose("hello", "ops", "positions:read@all?precision=3km", False)      # an operator, for themselves only
    assert {str(s) for s in host.granted("hello", "ops")} == {"nodes:read"}
    assert len(host.granted("hello", "other")) == 2
    with pytest.raises(ValueError):
        host.choose("hello", "ops", "nodes:read", False)                       # required ones cannot be switched off
    host.disable("hello")
    assert host.key_plugin(key) is None and host.granted("hello") == []


def test_new_copy_means_new_key(setup):
    tmp, priv, host, store, t = setup
    root = make(tmp / "bundled")
    host.scan()
    key = host.enable("hello")
    (root / "server" / "__init__.py").write_text(SERVER + "\n# changed\n")
    host.scan()
    assert host.key_plugin(key) is None                       # bound to the old copy's digest


def test_countdown_break_glass_and_withdrawn(setup):
    tmp, priv, host, store, t = setup
    P.sign_folder(str(make(tmp / "bundled")), priv)
    host.scan()
    host.enable("hello")
    assert host.status("hello")["state"] == "current"
    host.learn_newer("hello", "1.2.0")
    s = host.status("hello")
    assert s["state"] == "superseded" and s["days_left"] == 30
    t[0] += 10 * H.DAY
    host.learn_newer("hello", "1.3.0")                         # learning of another update does not restart the clock
    assert host.status("hello")["days_left"] == 20
    with pytest.raises(ValueError):
        host.extend("hello", 10, "", "admin")
    host.extend("hello", 10, "storm response", "admin")
    assert host.status("hello")["days_left"] == 30
    t[0] += 31 * H.DAY
    assert host.status("hello")["state"] == "expired" and not host.enabled("hello")
    with pytest.raises(ValueError):
        host.set_break_glass(True, "admin", confirm="yes")
    host.set_break_glass(True, "admin", confirm="BREAK GLASS", reason="regional outage")
    assert host.status("hello")["state"] == "superseded" and host.enabled("hello")
    host.set_break_glass(False, "admin")
    assert host.status("hello")["days_left"] == 30             # a fresh 30 days
    host.withdraw("hello", "1.0.0")
    assert host.status("hello")["state"] == "withdrawn" and not host.enabled("hello")


def test_unchecked_reminder_every_six_months(setup):
    tmp, priv, host, store, t = setup
    make(tmp / "data")
    host.scan()
    assert host.status("hello")["state"] == "remind-unchecked"
    host.reminded("hello")
    assert host.status("hello")["state"] == "current"
    t[0] += 183 * H.DAY
    assert host.status("hello")["state"] == "remind-unchecked"


def test_server_part_loads_and_routes_are_fenced(setup):
    tmp, priv, host, store, t = setup
    make(tmp / "bundled")
    make(tmp / "bundled", pid="grabby", server=BAD_SERVER, routes=["/api/grabby"])
    host.scan()
    ctx = host.load_server("hello")
    assert host.loaded["hello"] == "ready" and any(r.path == "/api/hello" for r in ctx.router.routes)
    with pytest.raises(ValueError):
        host.load_server("grabby")
    assert ("/api/hello", "hello") in host.gates()


def test_ctx_blurs_positions_and_limits_sending(setup):
    tmp, priv, host, store, t = setup
    make(tmp / "bundled", requires=("nodes:read", "messages:send@mt9?rate=lora:2/h"))
    host.scan()
    host.enable("hello", optional_allowed=["positions:read@all?precision=3km"])
    rid = store.add_radio("meshtastic", "tcp:127.0.0.1")["id"]
    sent = []

    async def send(radio, text, **kw):
        sent.append(text)
    host.providers.update(send=send, link_kind=lambda r: "lora")
    ctx = H.Ctx(host, "hello")
    with pytest.raises(S.PermissionDenied):
        ctx.radios()
    with pytest.raises(S.PermissionDenied):
        asyncio.run(ctx.send(rid, "hi"))                       # granted for mt9 only
    host.store.set_grants("hello", [("nodes:read", 1, 1), ("messages:send@mt9?rate=lora:2/h", 1, 1), ("messages:send@%s?rate=lora:2/h" % rid, 0, 1)])
    asyncio.run(ctx.send(rid, "one"))
    asyncio.run(ctx.send(rid, "two"))
    with pytest.raises(S.RateLimited):
        asyncio.run(ctx.send(rid, "three"))
    assert sent == ["one", "two"]


def test_ctx_lifecycle_events_db_fetch_and_driver_calls(setup):
    tmp, priv, host, store, t = setup
    make(tmp / "bundled", requires=("nodes:read", "radios:control@mt1"), on=True)
    P.sign_folder(str(tmp / "bundled" / "hello" / "1.0.0"), priv)
    host.scan()
    dark, published, called, started = [False], [], [], []

    async def call(radio, method, args):
        called.append((radio, method, args))
        return "ok"
    host.providers.update(dark=lambda: dark[0], publish=lambda r, k, d: published.append((k, d)), call=call)
    ctx = H.Ctx(host, "hello")
    host.ctxs["hello"] = ctx
    ctx.on_start(lambda: started.append(1))
    dark[0] = True
    asyncio.run(host.run_starts())
    assert started == []                                    # not while dark
    dark[0] = False
    asyncio.run(host.run_starts())
    asyncio.run(host.run_starts())
    assert started == [1]                                   # once
    ctx.emit("tick", {"n": 1})
    assert published == [("hello.tick", {"n": 1})]
    ctx.db().execute("CREATE TABLE IF NOT EXISTS x (a)")
    ctx.db().execute("INSERT INTO x VALUES (1)")
    assert ctx.db().execute("SELECT COUNT(*) FROM x").fetchone()[0] == 1
    with pytest.raises(S.PermissionDenied):
        ctx.fetch("https://example.org/")                   # internet:fetch not granted
    assert asyncio.run(ctx.call("mt1", "node_tool", name="traceroute")) == "ok" and called[0][1] == "node_tool"
    with pytest.raises(S.PermissionDenied):
        asyncio.run(ctx.call("mc2", "node_tool"))


def test_fetch_follows_redirects_only_to_granted_hosts(setup, monkeypatch):
    tmp, priv, host, store, t = setup
    import http.server, threading
    port = {}

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == "/hop":
                self.send_response(302); self.send_header("Location", "http://localhost:%d/end" % port["n"]); self.end_headers()
            else:
                self.send_response(200); self.end_headers(); self.wfile.write(b"ok")

        def log_message(self, *a):
            pass
    srv = http.server.HTTPServer(("127.0.0.1", 0), H)
    port["n"] = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    make(tmp / "bundled", requires=("internet:fetch@127.0.0.1",), on=True)
    P.sign_folder(str(tmp / "bundled" / "hello" / "1.0.0"), priv)
    host.scan()
    from meshfu.plugin_host.host import Ctx
    ctx = Ctx(host, "hello")
    with pytest.raises(S.PermissionDenied):
        ctx.fetch("http://127.0.0.1:%d/hop" % port["n"])          # redirected to "localhost", which was not granted
    host.store.set_grants("hello", [("internet:fetch@127.0.0.1", 1, 1), ("internet:fetch@localhost", 0, 1)])
    assert ctx.fetch("http://127.0.0.1:%d/hop" % port["n"])[2] == b"ok"
    srv.shutdown()


def test_connect_is_granted_by_kind_of_address_and_refused_while_dark(setup):
    import socket, threading
    tmp, priv, host, store, t = setup
    make(tmp / "bundled")
    host.scan()
    host.enable("hello")
    dark = [False]
    host.providers.update(dark=lambda: dark[0])
    srv = socket.socket(); srv.bind(("127.0.0.1", 0)); srv.listen(1)
    port = srv.getsockname()[1]
    threading.Thread(target=lambda: (lambda c: (c.sendall(c.recv(10)), c.close()))(srv.accept()[0]), daemon=True).start()
    ctx = H.Ctx(host, "hello")
    with pytest.raises(S.PermissionDenied):
        ctx.connect("127.0.0.1", port)                           # not granted
    host.store.set_grants("hello", [("nodes:read", 1, 1), ("network:connect@local", 0, 1)])
    with pytest.raises(S.PermissionDenied):
        ctx.connect("8.8.8.8", 53)                               # local does not cover the internet (checked before connecting)
    dark[0] = True
    with pytest.raises(RuntimeError):
        ctx.connect("127.0.0.1", port)
    dark[0] = False
    s = ctx.connect("127.0.0.1", port)
    s.sendall(b"ping"); assert s.recv(10) == b"ping"; s.close(); srv.close()
    with pytest.raises(RuntimeError):
        ctx.connect("127.0.0.1", 0)


def test_positions_in_live_events_follow_the_grant_and_secrets_stay_with_their_plugin(setup):
    tmp, priv, host, store, t = setup
    make(tmp / "bundled")
    make(tmp / "bundled", pid="other")
    host.scan()
    host.enable("hello")
    listeners = []
    sealed = {}
    host.providers.update(listen=listeners.append, seal=lambda v: sealed.setdefault("tok%d" % len(sealed), v) and "tok%d" % (len(sealed) - 1),
                          unseal=lambda tok: sealed.get(tok))
    ctx = H.Ctx(host, "hello")
    got = []
    ctx.on("node", lambda radio, data: got.append(data))
    ctx.on("packet", lambda radio, data: got.append(data))
    node = {"node_id": "!a", "lat": 44.123456, "lon": -72.654321, "alt": 300}
    packet = {"kind": "position", "facts": [{"fact": "position", "node_id": "!a", "lat": 44.1, "lon": -72.6}, {"fact": "node", "node_id": "!a"}]}
    host.store.set_grants("hello", [("nodes:read", 1, 1), ("packets:read", 1, 1)])
    for f in listeners:
        f("mt1", "node", node); f("mt1", "packet", packet)
    assert "lat" not in got[0] and "alt" not in got[0] and [f["fact"] for f in got[1]["facts"]] == ["node"]
    host.store.set_grants("hello", [("nodes:read", 1, 1), ("packets:read", 1, 1), ("positions:read@all?precision=3km", 1, 1)])
    got.clear()
    for f in listeners:
        f("mt1", "node", node)
    assert got[0]["lat"] != 44.123456 and abs(got[0]["lat"] - 44.12) < 0.1           # blurred to about 3 km, as ctx.nodes() does
    assert node["lat"] == 44.123456                                   # the event itself is untouched for everyone else
    tok = ctx.seal("hunter2")
    assert tok != "hunter2" and ctx.unseal(tok) == "hunter2" and H.Ctx(host, "other").unseal(tok) == ""
    store._run("INSERT INTO metrics (radio_id, node_id, t, key, value) VALUES ('mt1', '!a', 10, 'battery', 90), ('mt1', '!a', 20, 'battery', 80)")
    host.store.set_grants("hello", [("nodes:read", 1, 1), ("metrics:read", 1, 1)])
    assert [r["value"] for r in ctx.metrics_since(5)] == [90, 80] and [r["value"] for r in ctx.metrics_since(10)] == [80]


def test_services_between_plugins(setup):
    tmp, priv, host, store, t = setup
    make(tmp / "bundled", pid="board")
    make(tmp / "bundled", pid="public", depends=["board"])
    make(tmp / "bundled", pid="other")
    host.scan()
    for pid in ("board", "public", "other"):
        host.enable(pid)
    H.Ctx(host, "board").offer("boards", lambda limit=2: ["general", "roads"][:limit])
    assert H.Ctx(host, "public").use("board.boards", limit=1) == ["general"]
    with pytest.raises(S.PermissionDenied):
        H.Ctx(host, "other").use("board.boards")                 # does not depend on the board
    with pytest.raises(RuntimeError):
        H.Ctx(host, "public").use("board.nothing")
    host.disable("board")
    with pytest.raises(RuntimeError):
        H.Ctx(host, "public").use("board.boards")                 # the provider is off


def test_a_service_that_gives_out_what_a_permission_guards_needs_it_in_the_caller(setup):
    """Positions through another plugin's service: only for a caller that holds the permission itself."""
    tmp, priv, host, store, t = setup
    make(tmp / "bundled", pid="board")
    make(tmp / "bundled", pid="public", depends=["board"])
    host.scan()
    for pid in ("board", "public"):
        host.enable(pid)
    board = H.Ctx(host, "board")
    board.offer("where", lambda: [{"node": "!a", "lat": 44.5, "lon": -72.5}], needs="positions:read@all?precision=exact")
    board.offer("names", lambda: ["general"])
    with pytest.raises(S.PermissionDenied, match="positions:read"):
        H.Ctx(host, "public").use("board.where")                   # it depends on the board, but holds no positions itself
    assert H.Ctx(host, "public").use("board.names") == ["general"]
    store.set_grants("public", [("nodes:read", 1, 1), ("positions:read@all?precision=3km", 1, 1)])
    with pytest.raises(S.PermissionDenied):
        H.Ctx(host, "public").use("board.where")                   # blurred positions are not exact ones
    store.set_grants("public", [("nodes:read", 1, 1), ("positions:read@all?precision=exact", 1, 1)])
    assert H.Ctx(host, "public").use("board.where")[0]["lat"] == 44.5
    store.set_grants("public", [("nodes:read", 1, 1), ("positions:read@all?precision=exact", 1, 1), ("positions:read@r2?precision=3km", 1, 1)])
    with pytest.raises(S.PermissionDenied):
        H.Ctx(host, "public").use("board.where")                   # exact on every radio but one is not exact
    with pytest.raises(Exception):
        board.offer("bad", lambda: 1, needs="no such:scope")      # a scope MeshFu does not know is refused when offered


OPEN_SERVER = '''
def setup(ctx):
    @ctx.router.get("/api/hello/open")
    def anyone():
        return {"hello": "world"}

    @ctx.router.get("/api/hello/closed")
    def signed_in(who=ctx.need("viewer")):
        return {"hello": who["name"]}
'''


def test_routes_without_a_sign_in_need_web_public(setup):
    tmp, priv, host, store, t = setup
    make(tmp / "bundled", server=OPEN_SERVER, optional=("web:public",))
    P.sign_folder(str(tmp / "bundled" / "hello" / "1.0.0"), priv)
    host.scan()
    host.enable("hello")
    with pytest.raises(ValueError, match="web:public"):
        host.load_server("hello")
    host.store.set_grants("hello", [("nodes:read", 1, 1), ("web:public", 0, 1)])
    host.load_server("hello")
    assert {r.path for r in host.routers["hello"].routes} == {"/api/hello/open", "/api/hello/closed"}


def test_listen_and_sign_in_through_meshfu(setup):
    import socket
    from meshfu.core.auth import Auth, AuthError
    tmp, priv, host, store, t = setup
    make(tmp / "bundled")
    host.scan()
    host.enable("hello")
    auth = Auth(store)
    auth.add_account("amy", "operator", "a long password")
    host.providers.update(check_password=lambda n, p, how: auth.check(n, p, how, exact=False), listen_host=lambda: "127.0.0.1")
    ctx = H.Ctx(host, "hello")
    with pytest.raises(S.PermissionDenied):
        ctx.listen(18999)
    with pytest.raises(S.PermissionDenied):
        ctx.sign_in("amy", "a long password")
    host.store.set_grants("hello", [("nodes:read", 1, 1), ("network:listen", 0, 1), ("signin:check", 0, 1)])
    with pytest.raises(RuntimeError):
        ctx.listen(80)                                           # below 1024
    s = socket.socket(); s.bind(("127.0.0.1", 0)); free = s.getsockname()[1]; s.close()
    srv = ctx.listen(free)
    cl = socket.create_connection(("127.0.0.1", free)); conn, _ = srv.accept(); cl.close(); conn.close(); srv.close()
    assert ctx.sign_in("AMY", "a long password") == {"name": "amy", "role": "operator"}
    for _ in range(5):
        assert ctx.sign_in("amy", "wrong") is None
    assert ctx.sign_in("amy", "a long password") is None             # five wrong tries: refused for ten minutes through the plugin
    assert auth.login("amy", "a long password", address="10.0.0.7")     # but a guesser there cannot lock her out of the page


def test_routed_connections_follow_the_grant_on_this_thread_only(setup):
    import http.server, threading, urllib.request
    tmp, priv, host, store, t = setup
    make(tmp / "bundled")
    host.scan()
    host.enable("hello")
    host.providers.update(dark=lambda: False)

    class Ok(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200); self.end_headers(); self.wfile.write(b"fine")
        def log_message(self, *a): pass
    srv = http.server.HTTPServer(("127.0.0.1", 0), Ok)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = "http://127.0.0.1:%d/" % srv.server_address[1]
    ctx = H.Ctx(host, "hello")
    with ctx.routed():
        with pytest.raises(S.PermissionDenied):
            urllib.request.urlopen(url, timeout=5)                # this thread's connections now need network:connect
        other = []
        th = threading.Thread(target=lambda: other.append(urllib.request.urlopen(url, timeout=5).read()))
        th.start(); th.join()
        assert other == [b"fine"]                               # another thread is not routed
    assert urllib.request.urlopen(url, timeout=5).read() == b"fine"    # nor this one after the block
    host.store.set_grants("hello", [("nodes:read", 1, 1), ("network:connect@local", 0, 1)])
    with ctx.routed():
        assert urllib.request.urlopen(url, timeout=5).read() == b"fine"
    srv.shutdown()


def test_live_events_are_filtered_as_the_matching_ctx_calls(setup):
    tmp, priv, host, store, t = setup
    make(tmp / "bundled")
    host.scan()
    host.enable("hello")
    listeners, got = [], []
    host.providers.update(listen=listeners.append)
    ctx = H.Ctx(host, "hello")
    for ev in ("location", "node", "message"):
        ctx.on(ev, lambda radio, data, ev=ev: got.append((ev, data)))
    with pytest.raises(ValueError):
        ctx.on("plugins", lambda radio, data: None)              # only known events, each behind its scope
    where = {"fix": {"lat": 44.123456, "lon": -72.654321, "source": "gps"}, "sources": [{"kind": "gps", "addr": "10.0.0.5", "fix": {"lat": 44.123456, "lon": -72.654321}}], "fixed": {"lat": 44.1, "lon": -72.6}}
    node = {"node_id": "!a", "lat": 44.123456, "lon": -72.654321, "pin_lat": 44.2, "pin_lon": -72.7, "notes": "spare key under the mat", "public_key": "k"}

    def fire():
        got.clear()
        for f in listeners:
            f(None, "location", where); f("mt1", "node", node)
            f("mt1", "message", {"id": 1, "channel": 3, "text": "three"}); f("mt1", "message", {"id": 2, "channel": 4, "text": "four"})
            f("mt1", "message", {"id": 3, "peer": "!b", "text": "direct"})
        return got
    host.store.set_grants("hello", [("nodes:read", 1, 1), ("messages:read@mt1/channel/3", 1, 1)])
    out = fire()
    assert [e for e, _ in out] == ["node", "message"]                     # no location:read: no location event
    assert not {"pin_lat", "pin_lon", "notes", "public_key", "lat"} & set(out[0][1])   # never the notes, pin or key; no position without positions:read
    assert out[1][1]["text"] == "three"                                    # a channel grant: that channel's events, no other
    host.store.set_grants("hello", [("nodes:read", 1, 1), ("location:read?precision=3km", 1, 1)])
    out = [d for e, d in fire() if e == "location"]
    assert len(out) == 1 and set(out[0]) == {"fix"}                        # the fix only: no sources, addresses or settings
    assert out[0]["fix"]["lat"] != 44.123456 and abs(out[0]["fix"]["lat"] - 44.12) < 0.1


def test_fill_reads_only_a_message_ctx_messages_would_give(setup):
    tmp, priv, host, store, t = setup
    make(tmp / "bundled")
    host.scan()
    host.enable("hello")
    msgs = {1: {"id": 1, "radio_id": "mt1", "channel": 3, "text": "three"}, 2: {"id": 2, "radio_id": "mt2", "channel": 0, "text": "other radio"},
            3: {"id": 3, "radio_id": "mt1", "peer": "!b", "text": "direct"}}
    store.message = lambda mid: msgs.get(mid)
    asked = []
    host.providers["fill"] = lambda text, **kw: asked.append(kw) or {"text": text, "missing": []}
    host.store.set_grants("hello", [("nodes:read", 1, 1), ("messages:read@mt1/channel/3", 1, 1)])
    ctx = H.Ctx(host, "hello")
    for mid, readable in ((1, True), (2, False), (3, False)):
        ctx.fill("{text}", radio=None if mid == 2 else "mt1", message=mid)
        assert (asked[-1]["message_id"] == mid) is readable and ("text" in asked[-1]["only"]) is readable
    ctx.fill("{text}", radio="mt1", message=2)                            # a message of another radio than the one named
    assert asked[-1]["message_id"] is None

    class Locked:
        kr = None

        def need(self, what):
            raise RuntimeError("locked")
    store.lock = Locked()
    ctx.fill("{text}", radio="mt1", message=1)                            # nothing while the lock keeps the history closed
    assert asked[-1]["message_id"] is None and "text" not in asked[-1]["only"]


def test_a_less_trusted_copy_under_the_same_id_starts_with_nothing_granted(setup):
    tmp, priv, host, store, t = setup
    P.sign_folder(str(make(tmp / "bundled")), priv)
    host.scan()
    host.enable("hello", ["positions:read@all?precision=3km"])
    assert host.entries["hello"].trust == "official" and host.enabled("hello")
    make(tmp / "data", version="9.0.0")                                  # an unchecked file that takes the official one's id
    host.scan()
    assert host.entries["hello"].trust == "unchecked" and store.grants("hello") == [] and not host.enabled("hello") and host.granted("hello") == []


def test_routes_may_not_catch_meshfus_templated_routes_or_another_plugins(setup):
    tmp, priv, host, store, t = setup
    make(tmp / "bundled", pid="radio-grab", routes=["/api/radios/mt1"])
    make(tmp / "bundled", pid="files-grab", routes=["/api/files/x"])
    make(tmp / "bundled", pid="pgrab", routes=["/api/p/hello/x"])
    make(tmp / "bundled", pid="weather", routes=["/api/weather/radar"])  # below a route of MeshFu's own: allowed
    P.sign_folder(str(make(tmp / "bundled", pid="other")), priv)          # both declare /api/hello: the official one keeps it
    make(tmp / "bundled")
    host.scan()
    host.core_paths = ("/api/files/{path:path}", "/api/login", "/api/radios/{radio_id}/messages", "/api/weather")
    assert host.clashes("radio-grab") == ["/api/radios/mt1"] and host.clashes("files-grab") == ["/api/files/x"]
    assert host.clashes("pgrab") == ["/api/p/hello/x"] and host.clashes("weather") == []
    assert host.clashes("hello") == ["/api/hello"] and host.clashes("other") == []
    gated = {p for p, _ in host.gates()}
    assert "/api/radios/mt1" not in gated and "/api/files/x" not in gated and ("/api/hello", "other") in host.gates() and ("/api/hello", "hello") not in host.gates()


def test_a_late_answer_or_a_bad_message_never_ends_the_reader(setup):
    from meshfu.plugin_host import proc as PR
    tmp, priv, host, store, t = setup
    make(tmp / "bundled")
    host.scan()
    host.enable("hello")
    host.key_plugin = lambda k: "hello"

    async def go():
        p = PR.PluginProcess(host, "hello", str(tmp / "run"))
        loop = asyncio.get_running_loop()
        late, live = loop.create_future(), loop.create_future()
        late.cancel()                                          # MeshFu stopped waiting (timed out)
        p.waiting = {1: late, 2: live}
        r = asyncio.StreamReader()
        r.feed_data(b'{"hello":"k"}\n{"re":1,"ok":true}\n[1]\n{"re":{"x":1}}\n{"re":2,"ok":true,"result":5}\n')
        r.feed_eof()

        class W:
            def write(self, b): pass
            def close(self): pass
        await p._connected(r, W())
        return live.result(), p.waiting
    res, waiting = asyncio.run(go())
    assert res["result"] == 5 and waiting == {}


def test_a_restarted_process_subscribes_once_and_a_disabled_one_gets_nothing(setup):
    from meshfu.plugin_host import proc as PR
    tmp, priv, host, store, t = setup
    make(tmp / "bundled")
    host.scan()
    host.enable("hello")
    listeners, wrote = [], []
    host.providers.update(listen=listeners.append)

    async def go():
        p = PR.PluginProcess(host, "hello", str(tmp / "run"))
        p._write = wrote.append
        for i in range(3):                                     # setup() of each restart subscribes again
            await p._answer({"call": "subscribe", "args": {"event": "message"}, "id": i})
        host.disable("hello")
        await p._answer({"call": "options", "args": {}, "id": 9})
    asyncio.run(go())
    assert len(listeners) == 1 and wrote[-1]["ok"] is False and "disabled" in wrote[-1]["error"]


def test_the_data_folder_is_given_when_the_socket_folder_moves(setup):
    from meshfu.plugin_host import proc as PR
    tmp, priv, host, store, t = setup
    data = str(tmp / ("long" * 30))
    procs = PR.Processes(host, os.path.join(data, "run", "plugins"))
    assert procs.data_dir == data and not procs.run_dir.startswith(data)       # sockets in a temporary folder, hardening still on the data folder
    assert PR.PluginProcess(host, "hello", procs.run_dir, procs.data_dir).data_dir == data


def test_documents_a_plugin_serves_get_a_sandbox():
    from meshfu.plugin_host.proc import sandbox_headers
    for kind in ("text/html; charset=utf-8", "image/svg+xml", "application/xml", "text/xml", "application/xhtml+xml", "", "text/markdown"):
        assert sandbox_headers(kind)["Content-Security-Policy"].startswith("sandbox allow-scripts"), kind
    for kind in ("text/javascript", "application/json", "text/css", "image/png", "font/woff2"):
        assert "Content-Security-Policy" not in sandbox_headers(kind) and sandbox_headers(kind)["X-Content-Type-Options"] == "nosniff"


def test_fetch_under_a_broad_grant_never_reaches_this_machine_or_a_private_network(setup, monkeypatch):
    """Bare internet:fetch (or @all) refuses loopback/private addresses at the first request and at every redirect hop,
    and connects to the address it checked (one lookup); a grant naming the host still reaches it."""
    tmp, priv, host, store, t = setup
    import http.server, socket, threading
    port = {}

    class Srv(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path.startswith("/to/"):
                self.send_response(302); self.send_header("Location", "http://%s:%d/end" % (self.path[4:], port["n"])); self.end_headers()
            else:
                self.send_response(200); self.send_header("Content-Length", "2"); self.end_headers(); self.wfile.write(b"ok")

        def log_message(self, *a):
            pass
    srv = http.server.HTTPServer(("127.0.0.1", 0), Srv)
    port["n"] = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    real, lookups = socket.getaddrinfo, []

    def fake(name, *a, **kw):                    # intranet.test: a name that resolves to a private address
        lookups.append(name)
        return real("127.0.0.1" if name == "intranet.test" else name, *a, **kw)
    monkeypatch.setattr(socket, "getaddrinfo", fake)
    make(tmp / "bundled", requires=("internet:fetch",), on=True)
    P.sign_folder(str(tmp / "bundled" / "hello" / "1.0.0"), priv)
    host.scan()
    ctx = H.Ctx(host, "hello")
    base = "http://127.0.0.1:%d" % port["n"]
    for grants in (["internet:fetch"], ["internet:fetch@all"]):
        host.store.set_grants("hello", [(g, 1, 1) for g in grants])
        with pytest.raises(S.PermissionDenied):
            ctx.fetch(base + "/end")                                  # loopback at the first request
        with pytest.raises(S.PermissionDenied):
            ctx.fetch("http://intranet.test:%d/end" % port["n"])      # a name that resolves to a private address
        with pytest.raises(S.PermissionDenied):
            ctx.download(base + "/end", "x.bin")
    # the first host named (reached on purpose), the redirect hop only under the broad grant
    host.store.set_grants("hello", [("internet:fetch", 1, 1), ("internet:fetch@127.0.0.1", 0, 1)])
    assert ctx.fetch(base + "/end")[2] == b"ok"
    for to in ("127.0.0.2", "localhost", "intranet.test"):
        with pytest.raises(S.PermissionDenied):
            ctx.fetch(base + "/to/" + to)
        with pytest.raises(S.PermissionDenied):
            ctx.download(base + "/to/" + to, "x.bin")
    assert not (tmp / "plugin-data" / "hello" / "x.bin").exists()
    host.store.set_grants("hello", [("internet:fetch", 1, 1), ("internet:fetch@127.0.0.1", 0, 1), ("internet:fetch@intranet.test", 0, 1)])
    lookups.clear()
    assert ctx.fetch(base + "/to/intranet.test")[2] == b"ok"            # named: reached wherever it is
    assert lookups.count("intranet.test") == 1                         # resolved once, connected to that address
    assert H._inside("100.64.1.1") and H._inside("::ffff:10.0.0.1") and H._inside("169.254.1.1") and not H._inside("93.184.216.34")
    srv.shutdown()


def test_an_upload_to_a_plugin_process_is_bounded(setup, monkeypatch):
    """The body goes to the process in one base64 message: over BODY_MAX it is refused with 413, never held whole."""
    import base64
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from meshfu.plugin_host import proc as PR
    tmp, priv, host, store, t = setup
    monkeypatch.setattr(PR, "BODY_MAX", 1000)
    procs = PR.Processes(host, str(tmp / "run" / "plugins"))

    class Fake:
        async def http(self, req):
            return {"status": 200, "headers": [["content-type", "text/plain"]], "body": base64.b64encode(str(len(base64.b64decode(req["body"]))).encode()).decode()}
    procs.procs["hello"] = Fake()
    app = FastAPI()
    procs.route(app, "hello", "/api/p/hello/", lambda r: {"name": "t", "role": "admin"}, lambda r: True)
    c = TestClient(app)
    assert c.post("/api/p/hello/up", content=b"x" * 1000).text == "1000"
    assert c.post("/api/p/hello/up", content=b"x" * 1001).status_code == 413
    assert c.post("/api/p/hello/up", content=iter([b"x" * 600, b"x" * 600])).status_code == 413     # no length given: counted as it comes


def test_fetch_https_only_refuses_http_at_every_hop(setup):
    """A plugin that fetches an address a person typed can ask for https alone: plain http is refused, first hop or redirect."""
    tmp, priv, host, store, t = setup
    import http.server, threading
    asked = []

    class Hn(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            asked.append(self.path)
            self.send_response(200); self.end_headers(); self.wfile.write(b"ok")

        def log_message(self, *a):
            pass
    srv = http.server.HTTPServer(("127.0.0.1", 0), Hn)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    make(tmp / "bundled", requires=("internet:fetch@127.0.0.1",), on=True)
    P.sign_folder(str(tmp / "bundled" / "hello" / "1.0.0"), priv)
    host.scan()
    from meshfu.plugin_host.host import Ctx
    ctx = Ctx(host, "hello")
    url = "http://127.0.0.1:%d/x" % srv.server_address[1]
    with pytest.raises(S.PermissionDenied, match="https"):
        ctx.fetch(url, https_only=True)
    assert asked == [] and ctx.fetch(url)[2] == b"ok"            # nothing was asked of the server; without the option it is as before
    hop, _opener = ctx._opener(True)
    with pytest.raises(S.PermissionDenied, match="https"):
        hop("http://127.0.0.1/next")                             # the same check a redirect goes through
    srv.shutdown()


def test_nodes_heard_since_and_alerts_heard_with_the_read_permission(setup):
    tmp, priv, host, store, t = setup
    make(tmp / "bundled", requires=("nodes:read", "alerts:read"), optional=(), on=True)
    P.sign_folder(str(tmp / "bundled" / "hello" / "1.0.0"), priv)
    host.scan()
    from meshfu.plugin_host.host import Ctx
    store.record_packet("r1", {"t": 1000.0, "dir": "rx", "src": "!old", "facts": [{"fact": "node", "node_id": "!old", "long_name": "Old"}]})
    store.record_packet("r1", {"t": 5000.0, "dir": "rx", "src": "!new", "facts": [{"fact": "node", "node_id": "!new", "long_name": "New"}]})
    ctx = Ctx(host, "hello")
    assert {n["node_id"] for n in ctx.nodes("r1")} == {"!old", "!new"} and [n["node_id"] for n in ctx.nodes("r1", heard_since=2000)] == ["!new"]
    fns, heard = [], []
    host.providers["listen"] = fns.append
    ctx.on("alert", lambda radio, data: heard.append(data))
    fns[0](None, "alert", {"kind": "weather", "text": "Storm"})
    assert heard == [{"kind": "weather", "text": "Storm"}]                       # heard with alerts:read alone
    with pytest.raises(S.PermissionDenied):
        ctx.alert("weather", "made up")                                           # reading alerts does not allow raising one
    host.store.set_grants("hello", [("nodes:read", 1, 1)])
    fns[0](None, "alert", {"kind": "weather", "text": "Second"})
    assert len(heard) == 1                                                       # and without either permission nothing is heard


def test_a_place_inside_a_packets_reading_is_blurred_to_the_grant(setup):
    """A packet event carries what the driver read from it (info): a TAK packet's position is in there, deep down. It
    follows the plugin's positions:read grant like every other place it is given, or is taken out without one."""
    tmp, priv, host, store, t = setup
    make(tmp / "bundled", requires=("packets:read",), optional=("positions:read@all?precision=3km",), on=True)
    P.sign_folder(str(tmp / "bundled" / "hello" / "1.0.0"), priv)
    host.scan()
    ctx = H.Ctx(host, "hello")
    fns, heard = [], []
    host.providers["listen"] = fns.append
    ctx.on("packet", lambda radio, data: heard.append(data))
    pkt = {"id": 1, "kind": "tak", "info": {"tak": {"callsign": "Alpha", "uid": "ANDROID-a", "position": {"lat": 44.512345, "lon": -72.512345, "alt": 410, "speed": 1.2}}}}
    store.set_grants("hello", [("packets:read", 1, 1), ("positions:read@all?precision=3km", 1, 1)])
    fns[0]("r1", "packet", pkt)
    got = heard[-1]["info"]["tak"]["position"]
    assert (got["lat"], got["lon"]) != (44.512345, -72.512345) and abs(got["lat"] - 44.51) < 0.1 and got["speed"] == 1.2
    store.set_grants("hello", [("packets:read", 1, 1)])
    fns[0]("r1", "packet", pkt)
    assert "lat" not in heard[-1]["info"]["tak"]["position"] and heard[-1]["info"]["tak"]["callsign"] == "Alpha"
    assert pkt["info"]["tak"]["position"]["lat"] == 44.512345                    # the event itself is not changed for others


def test_starts_and_stops_at_once_leave_one_process_or_none(setup, monkeypatch):
    """Switched on and off by several administrators at the same moment, a plugin ends with exactly one process when it
    is on, none when it is off, and never two."""
    import random
    from meshfu.plugin_host import proc as PR
    tmp, priv, host, store, t = setup
    make(tmp / "bundled")
    host.scan()
    alive = set()

    class Fake:
        n = 0

        def __init__(self, host, pid, run_dir, data_dir=None):
            Fake.n += 1
            self.id = Fake.n

        async def start(self):
            await asyncio.sleep(random.random() / 200)
            alive.add(self.id)
            assert len(alive) == 1, "two processes for one plugin"

        async def stop(self):
            await asyncio.sleep(random.random() / 200)
            alive.discard(self.id)
    monkeypatch.setattr(PR, "PluginProcess", Fake)
    procs = PR.Processes(host, str(tmp / "run"))

    async def go():
        for final in (True, False, True):
            async def toggle(on):
                (host.enable if on else host.disable)("hello")
                await (procs.start("hello") if on else procs.stop("hello"))
            await asyncio.gather(*[toggle(random.random() < 0.5) for _ in range(40)])
            await toggle(final)
            assert len(alive) == (1 if final else 0) and (("hello" in procs.procs) == final)
    asyncio.run(go())


def test_an_old_process_leaves_the_new_ones_socket(setup):
    from meshfu.plugin_host import proc as PR
    tmp, priv, host, store, t = setup
    run = tmp / "run"
    run.mkdir()
    old = PR.PluginProcess(host, "hello", str(run))
    old.sock_ino, old.server, old.proc, old.fd_server = -1, None, None, None
    (run / "hello.sock").write_text("the new process's socket")
    asyncio.run(old.stop())
    assert (run / "hello.sock").exists()
