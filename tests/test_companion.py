"""Companion plugins (manifest kind companion): a container beside MeshFu that the plugin talks to over HTTP. Its
address and token are set by an administrator, it answers the plugin through ctx.companion (also while dark), it is
told when MeshFu goes dark and live, and ctx.radio_add (radios:configure) adds a radio once."""
import base64, io, json, threading, time, zipfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from fastapi.testclient import TestClient

from meshfu.api.app import create_app
from meshfu.config import Config
from meshfu.plugin_host import manifest as M

H = {"Authorization": "Bearer tok"}
SERVER = '''
def setup(ctx):
    @ctx.router.get("/api/p/sidecar/sticks")
    def sticks(who=ctx.need("viewer")):
        st, ans = ctx.companion("GET", "/api/sticks")
        return {"status": st, "answer": ans, "host": ctx.companion_host()}

    @ctx.router.post("/api/p/sidecar/radio")
    def radio(who=ctx.need("admin")):
        return ctx.radio_add("demo", "demo:sidecar", "Stick one")
'''


class Fake(BaseHTTPRequestHandler):
    seen = []

    def log_message(self, *a):
        pass

    def _send(self, code, body):
        b = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_GET(self):
        if self.path == "/api/health":
            return self._send(200, {"ok": True, "version": "9.9"})
        if self.headers.get("Authorization") != "Bearer s3cret":
            return self._send(401, {"detail": "A token is needed."})
        Fake.seen.append(("GET", self.path))
        self._send(200, {"sticks": [{"serial": "A1", "role": "meshtastic", "port": 14403}]})

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        Fake.seen.append(("POST", self.path, json.loads(self.rfile.read(n) or b"{}"), self.headers.get("Authorization")))
        self._send(200, {"ok": True})


@pytest.fixture
def fake():
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Fake)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    Fake.seen = []
    yield srv.server_address[1]
    srv.shutdown()


def mfp(port, requires=("radios:configure",)):
    m = {"manifest": 2, "id": "sidecar", "name": "Sidecar", "version": "1.0.0", "api": 2, "author": "A third party", "license": "MIT",
         "kind": ["server", "companion"], "requires": list(requires),
         "companion": {"name": "sidecar", "image": "example/sidecar:1", "url": "http://127.0.0.1:%d" % port, "health": "/api/health",
                       "dark": "/api/dark", "compose": "  sidecar:\n    image: example/sidecar:1"}}
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("meshfu-plugin.json", json.dumps(m))
        z.writestr("server/__init__.py", SERVER)
    return base64.b64encode(buf.getvalue()).decode()


def wait(c, path, method="GET"):
    for _ in range(150):
        r = c.request(method, path, headers=H)
        if r.status_code != 404:
            return r
        time.sleep(0.1)
    return r


def test_manifest_rules():
    base = {"manifest": 2, "id": "x1", "name": "X", "version": "1.0.0", "api": 2, "author": "a", "license": "MIT"}
    ok = dict(base, kind=["companion"], companion={"name": "x1", "image": "i:1", "url": "http://x1:8790", "dark": "/api/dark"})
    assert M.check(json.loads(json.dumps(ok)))["companion"]["token"] is True
    for bad in (dict(base, kind=["companion"]), dict(base, kind=["server"], companion=ok["companion"]),
                dict(ok, companion=dict(ok["companion"], url="file:///etc/passwd")), dict(ok, companion=dict(ok["companion"], dark="../x"))):
        with pytest.raises(M.ManifestError):
            M.check(json.loads(json.dumps(bad)))


def test_companion_end_to_end(tmp_path, fake):
    with TestClient(create_app(Config(data_dir=str(tmp_path), demo=True, token="tok"))) as c:
        assert c.post("/api/plugins/v2/file", json={"name": "s.mfp", "data": mfp(fake)}, headers=H).status_code < 300
        assert c.put("/api/plugins/v2/sidecar", json={"enabled": True, "optional": []}, headers=H).json()["enabled"]
        row = next(p for p in c.get("/api/plugins/v2", headers=H).json()["plugins"] if p["id"] == "sidecar")
        assert row["companion"]["url"] == "http://127.0.0.1:%d" % fake and not row["companion"]["has_token"] and "sidecar:" in row["companion"]["compose"]
        assert c.get("/api/plugins/v2/sidecar/companion", headers=H).json() == {"ok": True, "version": "9.9"}
        r = wait(c, "/api/p/sidecar/sticks").json()
        assert r["status"] == 401                                         # no token yet: the companion refuses
        assert c.put("/api/plugins/v2/sidecar/companion", json={"url": "file:///x"}, headers=H).status_code == 400
        assert c.put("/api/plugins/v2/sidecar/companion", json={"token": "s3cret"}, headers=H).json()["companion"]["has_token"]
        r = c.get("/api/p/sidecar/sticks", headers=H).json()
        assert r["status"] == 200 and r["answer"]["sticks"][0]["serial"] == "A1" and r["host"] == "127.0.0.1"
        assert "s3cret" not in json.dumps(c.get("/api/plugins/v2", headers=H).json())        # the token never goes back out
        # a radio, once
        a = wait(c, "/api/p/sidecar/radio", "POST").json()
        b = c.post("/api/p/sidecar/radio", headers=H).json()
        assert a["id"] == b["id"] and sum(1 for x in c.get("/api/radios", headers=H).json() if x["conn"] == "demo:sidecar") == 1
        # dark and live reach the companion, with its token; and it still answers the plugin while dark
        dark = c.post("/api/dark", json={"on": True}, headers=H).json()
        assert any(line.startswith("Sidecar (companion container): transmitters stopped") for line in dark["report"]), dark
        assert c.get("/api/p/sidecar/sticks", headers=H).json()["status"] == 200
        c.post("/api/dark", json={"on": False}, headers=H)
        posts = [s for s in Fake.seen if s[0] == "POST"]
        assert [p[2] for p in posts] == [{"on": True}, {"on": False}] and all(p[1] == "/api/dark" and p[3] == "Bearer s3cret" for p in posts)


def test_token_from_the_environment(tmp_path, fake, monkeypatch):
    monkeypatch.setenv("SIDECAR_TOKEN", "s3cret")
    data = json.loads(zipfile.ZipFile(io.BytesIO(base64.b64decode(mfp(fake)))).read("meshfu-plugin.json"))
    data["companion"]["token_env"] = "SIDECAR_TOKEN"
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("meshfu-plugin.json", json.dumps(data))
        z.writestr("server/__init__.py", SERVER)
    with TestClient(create_app(Config(data_dir=str(tmp_path), demo=True, token="tok"))) as c:
        c.post("/api/plugins/v2/file", json={"name": "s.mfp", "data": base64.b64encode(buf.getvalue()).decode()}, headers=H)
        c.put("/api/plugins/v2/sidecar", json={"enabled": True, "optional": []}, headers=H)
        assert wait(c, "/api/p/sidecar/sticks").json()["status"] == 200          # no token typed: taken from the environment
        assert next(p for p in c.get("/api/plugins/v2", headers=H).json()["plugins"] if p["id"] == "sidecar")["companion"]["has_token"]


def test_radio_add_needs_the_grant(tmp_path, fake):
    with TestClient(create_app(Config(data_dir=str(tmp_path), demo=True, token="tok"))) as c:
        c.post("/api/plugins/v2/file", json={"name": "s.mfp", "data": mfp(fake, requires=())}, headers=H)
        c.put("/api/plugins/v2/sidecar", json={"enabled": True, "optional": []}, headers=H)
        r = wait(c, "/api/p/sidecar/radio", "POST")
        assert r.status_code == 403 and not any(x["conn"] == "demo:sidecar" for x in c.get("/api/radios", headers=H).json())


def test_a_plugin_added_radio_takes_its_nodes_name_until_a_person_renames_it(tmp_path, fake):
    with TestClient(create_app(Config(data_dir=str(tmp_path), demo=True, token="tok"))) as c:
        c.post("/api/plugins/v2/file", json={"name": "s.mfp", "data": mfp(fake)}, headers=H)
        c.put("/api/plugins/v2/sidecar", json={"enabled": True, "optional": []}, headers=H)
        rid = wait(c, "/api/p/sidecar/radio", "POST").json()["id"]
        label = lambda: next(r["label"] for r in c.get("/api/radios", headers=H).json() if r["id"] == rid)
        for _ in range(100):
            if label() == "Demo base":
                break
            time.sleep(0.1)
        assert label() == "Demo base"                                       # the node's own name, not "Stick one"
        c.put("/api/radios/%s/settings" % rid, json={"values": {"name": "Renamed node"}}, headers=H)
        for _ in range(100):
            if label() == "Renamed node":
                break
            time.sleep(0.1)
        assert label() == "Renamed node"                                    # follows the node
        c.patch("/api/radios/" + rid, json={"label": "My stick"}, headers=H)
        c.put("/api/radios/%s/settings" % rid, json={"values": {"name": "Third name"}}, headers=H)
        time.sleep(1.5)
        assert label() == "My stick"                                        # a person's name stays


def test_a_companion_that_does_not_answer_is_a_clear_error(tmp_path, fake):
    with TestClient(create_app(Config(data_dir=str(tmp_path), demo=True, token="tok"))) as c:
        c.post("/api/plugins/v2/file", json={"name": "s.mfp", "data": mfp(fake)}, headers=H)
        c.put("/api/plugins/v2/sidecar", json={"enabled": True, "optional": []}, headers=H)
        wait(c, "/api/p/sidecar/sticks")
        c.put("/api/plugins/v2/sidecar/companion", json={"url": "http://127.0.0.1:9"}, headers=H)     # nothing listens there
        r = c.get("/api/p/sidecar/sticks", headers=H)
        assert r.status_code == 502 and "did not answer" in r.json()["detail"]
