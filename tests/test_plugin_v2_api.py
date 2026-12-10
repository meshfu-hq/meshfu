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
