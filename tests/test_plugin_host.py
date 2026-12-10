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
    assert ctx.sign_in("amy", "a long password") is None             # five wrong tries: refused for ten minutes, here as on the page
    with pytest.raises(AuthError, match="Too many"):
        auth.login("amy", "a long password")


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
