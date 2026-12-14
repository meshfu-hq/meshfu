"""Interface version 2 through the API: installing from a file, switching on with grants, and a third-party plugin
running in its own process, answering through MeshFu with its grants checked."""
import base64, io, json, os, time, zipfile

import pytest
from fastapi.testclient import TestClient

from meshfu.api.app import create_app
from meshfu.config import Config

H = {"Authorization": "Bearer tok"}
SERVER = '''
from fastapi import Depends

def setup(ctx):
    @ctx.router.get("/api/p/echo/nodes")
    def nodes(who=ctx.need("viewer")):
        return {"n": len(ctx.nodes()), "who": who["name"]}

    @ctx.router.get("/api/p/echo/radios")
    def radios(who=ctx.need("viewer")):
        return ctx.radios()            # not granted

    @ctx.router.get("/api/p/echo/admin")
    def admin_only(who=ctx.need("admin")):
        return {"ok": True}
'''


def mfp(server=SERVER, requires=("nodes:read",)):
    m = {"manifest": 2, "id": "echo", "name": "Echo", "version": "1.0.0", "api": 2, "author": "A third party", "license": "MIT",
         "kind": ["server"], "requires": list(requires), "optional": [{"scope": "positions:read@all?precision=3km", "why": "map"}]}
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("meshfu-plugin.json", json.dumps(m))
        z.writestr("server/__init__.py", server)
    return base64.b64encode(buf.getvalue()).decode()


def app(tmp_path):
    return create_app(Config(data_dir=str(tmp_path), demo=True, token="tok"))


def test_install_switch_and_run_in_own_process(tmp_path):
    with TestClient(app(tmp_path)) as c:
        p = c.post("/api/plugins/v2/file", json={"name": "echo.mfp", "data": mfp()}, headers=H).json()
        assert p["id"] == "echo" and p["trust"] == "unchecked" and not p["enabled"]
        assert c.get("/api/p/echo/nodes", headers=H).status_code == 404          # off: its routes do not answer
        p = c.put("/api/plugins/v2/echo", json={"enabled": True, "optional": []}, headers=H).json()
        assert p["enabled"] and p["granted"] == ["nodes:read"] and not p["restart"]      # started at once, no restart
        for _ in range(100):
            r = c.get("/api/p/echo/nodes", headers=H)
            if r.status_code == 200:
                break
            time.sleep(0.1)
        assert r.status_code == 200
        lst = c.get("/api/plugins/v2", headers=H).json()
        assert lst["mode"] == "standard" and lst["first_start"]
        assert any(x["id"] == "echo" and x["status"]["state"] == "remind-unchecked" for x in lst["plugins"])
    with TestClient(app(tmp_path)) as c:                                        # after the restart it runs, in a process of its own
        for _ in range(100):
            r = c.get("/api/p/echo/nodes", headers=H)
            if r.status_code == 200:
                break
            time.sleep(0.1)
        assert r.status_code == 200 and r.json()["who"] == "api"
        r = c.get("/api/p/echo/radios", headers=H)
        assert r.status_code == 403 and r.json()["code"] == "permission_denied"
        assert c.get("/api/p/echo/nodes").status_code == 401                    # not signed in
        assert c.get("/api/p/echo/admin", headers=H).json() == {"ok": True}
        c.put("/api/plugins/v2/echo", json={"enabled": False}, headers=H)
        assert c.get("/api/p/echo/nodes", headers=H).status_code == 404


def test_bad_files_and_admin_only(tmp_path):
    with TestClient(app(tmp_path)) as c:
        assert c.post("/api/plugins/v2/file", json={"data": "!!"}, headers=H).status_code == 400
        assert c.post("/api/plugins/v2/file", json={"data": base64.b64encode(b"nope").decode()}, headers=H).status_code == 400
        assert c.put("/api/plugins/v2/mode", json={"mode": "paranoid"}, headers=H).status_code == 400
        assert c.put("/api/plugins/v2/mode", json={"mode": "high"}, headers=H).json()["restart"]
        assert c.put("/api/plugins/v2-glass", json={"on": True, "confirm": "ok"}, headers=H).status_code == 400
        assert c.put("/api/plugins/v2-glass", json={"on": True, "confirm": "BREAK GLASS", "reason": "drill"}, headers=H).json()["break_glass"]["reason"] == "drill"


def test_routes_of_plugins_inside_meshfu_need_a_sign_in(tmp_path):
    """Official plugins run inside MeshFu in standard mode; their routes must check who is asking like any other."""
    with TestClient(app(tmp_path)) as c:
        listed = {p["id"]: p for p in c.get("/api/plugins/v2", headers=H).json()["plugins"]}
        if "telemetry" not in listed or not listed["telemetry"]["loaded"]:
            pytest.skip("the telemetry plugin is not here (meshfu-plugins beside this repository)")
        assert c.get("/api/telemetry").status_code == 401
        assert c.get("/api/telemetry", headers=H).status_code == 200


CONNECT = '''
def setup(ctx):
    @ctx.router.get("/api/p/echo/talk")
    def talk(port: int, who=ctx.need("admin")):
        s = ctx.connect("127.0.0.1", port)
        s.sendall(b"hello")
        got = s.recv(20)
        s.close()
        return {"got": got.decode()}
'''


def test_a_plugin_in_its_own_process_gets_only_granted_connections(tmp_path):
    import socket, threading
    srv = socket.socket(); srv.bind(("127.0.0.1", 0)); srv.listen(2)
    port = srv.getsockname()[1]

    def echo():
        while True:
            try:
                c = srv.accept()[0]
            except OSError:
                return
            c.sendall(b"echo " + c.recv(20)); c.close()
    threading.Thread(target=echo, daemon=True).start()
    with TestClient(app(tmp_path)) as c:
        c.post("/api/plugins/v2/file", json={"name": "echo.mfp", "data": mfp(CONNECT, requires=("nodes:read",))}, headers=H)
        c.put("/api/plugins/v2/echo", json={"enabled": True, "optional": []}, headers=H)
    with TestClient(app(tmp_path)) as c:
        for _ in range(100):
            r = c.get("/api/p/echo/talk?port=%d" % port, headers=H)
            if r.status_code != 404:
                break
            time.sleep(0.1)
        assert r.status_code == 403 and r.json()["code"] == "permission_denied"
    with TestClient(app(tmp_path)) as c:                                        # an operator grants it (as an optional ability would be)
        c.app.state.phost.store.set_grants("echo", [("nodes:read", 1, 1), ("network:connect@local", 0, 1)])
    with TestClient(app(tmp_path)) as c:
        for _ in range(100):
            r = c.get("/api/p/echo/talk?port=%d" % port, headers=H)
            if r.status_code not in (404, 403):
                break
            time.sleep(0.1)
        assert r.status_code == 200 and r.json() == {"got": "echo hello"}, r.text
    srv.close()


def test_first_start_of_099_switches_on_the_radio_plugins_in_use(tmp_path):
    """An install from before 0.99 with MeshCore radios keeps them working: their plugin is switched on, once."""
    from meshfu.core.store import Store
    st = Store(str(tmp_path / "meshfu.db"))
    st.add_radio("meshcore", "tcp:127.0.0.1:9", "Old MeshCore")
    with TestClient(app(tmp_path)) as c:
        listed = {p["id"]: p for p in c.get("/api/plugins/v2", headers=H).json()["plugins"]}
        if "radio-meshcore" not in listed:
            pytest.skip("the MeshCore radio plugin is not here")
        assert listed["radio-meshcore"]["enabled"] and not listed.get("radio-reticulum", {}).get("enabled")
        c.put("/api/plugins/v2/radio-meshcore", json={"enabled": False}, headers=H)      # an administrator's own choice afterwards
    with TestClient(app(tmp_path)) as c:
        assert not {p["id"]: p for p in c.get("/api/plugins/v2", headers=H).json()["plugins"]}["radio-meshcore"]["enabled"]


def test_optional_permissions_changed_while_on(tmp_path):
    """An administrator allows or withdraws a plugin's optional permissions without switching it off and on again."""
    opt = "positions:read@all?precision=3km"
    with TestClient(app(tmp_path)) as c:
        c.post("/api/plugins/v2/file", json={"name": "echo.mfp", "data": mfp()}, headers=H)
        r = c.put("/api/plugins/v2/echo/permissions", json={"optional": [opt]}, headers=H)
        assert r.status_code == 409 and "Enable the plugin first" in r.json()["detail"]                  # off: nothing to change yet
        c.put("/api/plugins/v2/echo", json={"enabled": True, "optional": []}, headers=H)
        p = c.put("/api/plugins/v2/echo/permissions", json={"optional": [opt, "radios:control"]}, headers=H).json()
        assert p["enabled"] and p["granted"] == ["nodes:read", opt]                        # one it never asked for is ignored
        assert [g for g in p["grants"] if not g["required"]] == [{"scope": opt, "required": 0, "allowed": 1}]
        p = c.put("/api/plugins/v2/echo/permissions", json={"optional": []}, headers=H).json()
        assert p["enabled"] and p["granted"] == ["nodes:read"]
        log = [a["detail"] for a in c.get("/api/audit", headers=H).json() if a["what"] == "plugin permissions changed"]
        assert len(log) == 2 and any("allowed: " + opt in d for d in log) and any("withdrawn: " + opt in d for d in log)
        assert c.put("/api/plugins/v2/nope/permissions", json={"optional": []}, headers=H).status_code == 404
        r = c.put("/api/plugins/v2/echo/permissions", json={"optional": opt}, headers=H)          # a string, not a list
        assert r.status_code == 400 and "list" in r.json()["detail"]


def test_a_plugin_reads_a_tile_of_meshfus_own_layers(tmp_path):
    """ctx.layer_tile (maps:use): a tile of a layer as Map layers has it, through MeshFu's store, here from an MBTiles
    file, for a plugin in its own process (the call crosses to MeshFu and back)."""
    import sqlite3
    png = b"\x89PNG\r\n\x1a\n" + b"x" * 20
    mb = tmp_path / "one.mbtiles"
    db = sqlite3.connect(mb)
    db.executescript("CREATE TABLE metadata (name TEXT, value TEXT); CREATE TABLE tiles (zoom_level INTEGER, tile_column INTEGER, tile_row INTEGER, tile_data BLOB);")
    db.executemany("INSERT INTO metadata VALUES (?,?)", [("name", "One"), ("format", "png"), ("minzoom", "0"), ("maxzoom", "0")])
    db.execute("INSERT INTO tiles VALUES (0,0,0,?)", (png,))
    db.commit(); db.close()
    server = '''
import base64
def setup(ctx):
    @ctx.router.get("/api/p/echo/tile/{lid}")
    async def tile(lid: str, who=ctx.need("viewer")):
        data, kind = await ctx.layer_tile(lid, 0, 0, 0)
        return {"kind": kind, "head": base64.b64encode(data[:8]).decode(), "n": len(data)}
'''
    with TestClient(app(tmp_path / "srv")) as c:
        lid = c.post("/api/layers/file?name=one.mbtiles&role=base", content=mb.read_bytes(), headers=H).json()["id"]
        c.post("/api/plugins/v2/file", json={"name": "echo.mfp", "data": mfp(server, requires=("maps:use",))}, headers=H)
        c.put("/api/plugins/v2/echo", json={"enabled": True, "optional": []}, headers=H)
        for _ in range(100):
            r = c.get("/api/p/echo/tile/" + lid, headers=H)
            if r.status_code == 200:
                break
            time.sleep(0.1)
        assert r.status_code == 200, r.text
        assert r.json()["n"] == len(png) and base64.b64decode(r.json()["head"]) == png[:8] and "png" in r.json()["kind"]


def test_a_plugin_takes_its_map_layer_back_out_of_layers(tmp_path):
    """ctx.overlay_remove (map:draw): a layer a plugin offered leaves Layers at once, for a plugin in its own process."""
    server = '''
def setup(ctx):
    ctx.overlay("radar", "Radar", "shapes", shapes=lambda view: {"type": "FeatureCollection", "features": []})

    @ctx.router.post("/api/p/echo/drop")
    async def drop(who=ctx.need("admin")):
        return {"gone": ctx.overlay_remove("radar"), "again": ctx.overlay_remove("radar")}
'''
    with TestClient(app(tmp_path / "srv")) as c:
        c.post("/api/plugins/v2/file", json={"name": "echo.mfp", "data": mfp(server, requires=("map:draw",))}, headers=H)
        c.put("/api/plugins/v2/echo", json={"enabled": True, "optional": []}, headers=H)
        listed = lambda: [l["id"] for l in c.get("/api/layers", headers=H).json()["layers"]]
        for _ in range(100):
            if "echo.radar" in listed():
                break
            time.sleep(0.1)
        assert "echo.radar" in listed()
        r = c.post("/api/p/echo/drop", headers=H)
        assert r.status_code == 200, r.text
        assert r.json() == {"gone": True, "again": False}
        assert "echo.radar" not in listed()


def test_a_plugin_sets_a_channel_through_meshfus_own_path(tmp_path):
    """ctx.call(radio, "set_channel" | "clear_channel") (radios:control): the channel list MeshFu shows is current at once,
    for a plugin in its own process."""
    server = '''
import base64
def setup(ctx):
    @ctx.router.post("/api/p/echo/chan/{rid}/{index}")
    async def chan(rid: str, index: int, who=ctx.need("admin")):
        return await ctx.call(rid, "set_channel", index=index, name="Echo", key_b64=base64.b64encode(bytes(range(16))).decode())

    @ctx.router.delete("/api/p/echo/chan/{rid}/{index}")
    async def unchan(rid: str, index: int, who=ctx.need("admin")):
        return await ctx.call(rid, "clear_channel", index=index)
'''
    with TestClient(app(tmp_path / "srv")) as c:
        rid = c.post("/api/radios", json={"protocol": "demo", "conn": "x", "options": {"period": 3600}}, headers=H).json()["id"]
        for _ in range(100):
            if (c.app.state.host.get(rid).status or {}).get("state") == "connected":
                break
            time.sleep(0.1)
        c.post("/api/plugins/v2/file", json={"name": "echo.mfp", "data": mfp(server, requires=("radios:control",))}, headers=H)
        c.put("/api/plugins/v2/echo", json={"enabled": True, "optional": []}, headers=H)
        for _ in range(100):
            r = c.post("/api/p/echo/chan/%s/3" % rid, headers=H)
            if r.status_code == 200:
                break
            time.sleep(0.1)
        assert r.status_code == 200, r.text
        assert any(x["name"] == "Echo" for x in r.json()) and not any("key" in x or "key_b64" in x for x in r.json())     # no keys handed back
        assert any(x["name"] == "Echo" and x["index"] == 3 for x in c.app.state.radios.channels(rid))
        assert c.delete("/api/p/echo/chan/%s/3" % rid, headers=H).status_code == 200
        assert not any(x["name"] == "Echo" for x in c.app.state.radios.channels(rid))


EVENTS = '''
import asyncio
def setup(ctx):
    seen, started = [], {}

    def heard(radio, m):                       # a listener that asks MeshFu something, as Safety, Teams and Games do
        seen.append([len(ctx.nodes(radio)), asyncio.get_running_loop() is not None])
    ctx.on("message", heard)

    def start():                               # a start hook that takes the running loop, as Automation and Feed do
        started["loop"] = asyncio.get_running_loop() is not None
    ctx.on_start(start)

    @ctx.router.get("/api/p/echo/seen")
    def seen_so_far(who=ctx.need("viewer")):
        return {"seen": seen, "started": started}

    @ctx.router.get("/api/p/echo/folder/")
    def folder(who=ctx.need("viewer")):
        return {"ok": True}

    @ctx.router.get("/api/p/echo/big")
    def big(n: int, who=ctx.need("viewer")):
        return {"data": "x" * n}
'''


def test_a_plugin_in_its_own_process_hears_events_and_starts_on_its_own_loop(tmp_path):
    """In its own process a plugin's start hooks and event listeners run on the plugin's event loop, as they do on
    MeshFu's loop for a plugin inside MeshFu. A listener that asks MeshFu something must not stop the plugin (it ran
    on the thread that reads MeshFu's answers, and waited for itself); a start hook must find a running loop."""
    with TestClient(app(tmp_path)) as c:
        c.post("/api/plugins/v2/file", json={"name": "echo.mfp", "data": mfp(EVENTS, requires=("nodes:read", "messages:read"))}, headers=H)
        c.put("/api/plugins/v2/echo", json={"enabled": True, "optional": []}, headers=H)
        rid = c.post("/api/radios", json={"protocol": "demo", "conn": "x", "options": {"period": 3600}}, headers=H).json()["id"]
        for _ in range(100):
            if len(c.get("/api/radios/%s/nodes" % rid, headers=H).json()) >= 5 and c.get("/api/p/echo/seen", headers=H).status_code == 200:
                break
            time.sleep(0.1)
        assert c.get("/api/p/echo/seen", headers=H).json()["started"] == {"loop": True}
        host = c.app.state.host
        for text in ("one", "two"):
            c.portal.call(lambda t=text: host.get(rid).call("hear", text=t, channel=0, name="Alpha"))
        for _ in range(100):
            r = c.get("/api/p/echo/seen", headers=H)
            if r.status_code == 200 and len(r.json()["seen"]) >= 2:
                break
            time.sleep(0.1)
        assert r.status_code == 200 and r.json()["seen"] == [[5, True], [5, True]], r.text
        r = c.get("/api/p/echo/folder", headers=H, follow_redirects=False)       # a redirect from the plugin's process stays on MeshFu's address
        assert r.status_code == 307 and r.headers["location"] == "/api/p/echo/folder/"
        for n in (300_000, 3_000_000):                                           # a long answer (a map picture) arrives whole,
            r = c.get("/api/p/echo/big?n=%d" % n, headers=H)                     # and the plugin goes on answering after it
            assert r.status_code == 200 and len(r.json()["data"]) == n, r.text[:200]
        assert c.get("/api/p/echo/seen", headers=H).status_code == 200


PAGE_SERVER = '''
from fastapi.responses import HTMLResponse, JSONResponse

def setup(ctx):
    @ctx.router.get("/api/p/echo/page")
    def page(who=ctx.need("viewer")):
        return HTMLResponse("<script>fetch('/api/accounts')</script>", headers={"Content-Security-Policy": "default-src *"})

    @ctx.router.get("/api/p/echo/data")
    def data(who=ctx.need("viewer")):
        return JSONResponse({"ok": True})
'''


def test_plugin_documents_never_run_with_meshfus_origin_and_disabling_stops_the_process(tmp_path):
    m = {"manifest": 2, "id": "echo", "name": "Echo", "version": "1.0.0", "api": 2, "author": "A third party", "license": "MIT",
         "kind": ["server", "frame"], "requires": ["nodes:read"]}
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("meshfu-plugin.json", json.dumps(m))
        z.writestr("server/__init__.py", PAGE_SERVER)
        z.writestr("page/index.html", "<script>fetch('/api/accounts')</script>")
        z.writestr("page/pic.svg", "<svg xmlns='http://www.w3.org/2000/svg'><script>alert(1)</script></svg>")
        z.writestr("page/index.js", "export function mount() {}")
    with TestClient(app(tmp_path)) as c:
        assert c.post("/api/plugins/v2/file", json={"name": "echo.mfp", "data": base64.b64encode(buf.getvalue()).decode()}, headers=H).status_code == 200
        assert c.put("/api/plugins/v2/echo", json={"enabled": True, "optional": []}, headers=H).json()["enabled"]
        for name in ("index.html", "pic.svg"):                  # a link straight to a plugin's document: an origin of its own
            r = c.get("/plugins/echo/1.0.0/" + name, headers=H)
            assert r.status_code == 200 and r.headers["content-security-policy"].startswith("sandbox allow-scripts") and r.headers["x-content-type-options"] == "nosniff"
        r = c.get("/plugins/echo/1.0.0/index.js", headers=H)      # a script module the page imports: unchanged
        assert r.status_code == 200 and "content-security-policy" not in r.headers
        for _ in range(100):
            r = c.get("/api/p/echo/page", headers=H)
            if r.status_code == 200:
                break
            time.sleep(0.1)
        assert r.status_code == 200 and r.headers["content-security-policy"] == "sandbox allow-scripts allow-forms"     # the plugin's own header is replaced
        assert "content-security-policy" not in c.get("/api/p/echo/data", headers=H).headers
        assert "echo" in c.app.state.plugin_procs.procs
        c.put("/api/plugins/v2/echo", json={"enabled": False}, headers=H)
        assert "echo" not in c.app.state.plugin_procs.procs     # disabled: its process stops at once
        p = c.put("/api/plugins/v2/echo", json={"enabled": True, "optional": []}, headers=H).json()
        assert p["enabled"] and "echo" in c.app.state.plugin_procs.procs      # enabled again: a new process
