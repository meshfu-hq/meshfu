"""Get it: a part a plugin needs but MeshFu may not ship, shown with its license and fetched, or installed from file,
only as the tested version."""
import base64, hashlib, io, json, os, zipfile

from fastapi.testclient import TestClient
from meshfu.api.app import create_app
from meshfu.config import Config
from meshfu.plugin_host import components as C

H = {"Authorization": "Bearer tok"}


def wheel():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("partlib/__init__.py", "VERSION = '1.0'\n")
        z.writestr("partlib-1.0.dist-info/METADATA", "Name: partlib\nVersion: 1.0\n")
    return buf.getvalue()


def mfp(sha):
    m = {"manifest": 2, "id": "needy", "name": "Needy", "version": "1.0.0", "api": 2, "author": "T", "license": "MIT", "kind": ["server"], "requires": ["nodes:read"],
         "components": [{"id": "partlib", "name": "PartLib", "why": "do the thing", "version": "1.0", "license": "No commercial use", "site": "https://example.org/partlib",
                         "file_type": "the .whl file", "url": "https://example.org/partlib-1.0-py3-none-any.whl", "sha256": sha, "install": "wheel"}]}
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("meshfu-plugin.json", json.dumps(m))
        z.writestr("server/__init__.py", "def setup(ctx):\n    pass\n")
    return base64.b64encode(buf.getvalue()).decode()


def test_get_it_and_install_from_file(tmp_path, monkeypatch):
    w = wheel()
    with TestClient(create_app(Config(data_dir=str(tmp_path), demo=True, token="tok"))) as c:
        assert c.post("/api/plugins/v2/file", json={"name": "needy.mfp", "data": mfp(hashlib.sha256(w).hexdigest())}, headers=H).status_code == 200
        part = next(x for x in c.get("/api/plugins/v2-components", headers=H).json()["components"] if x["id"] == "partlib")
        assert not part["installed"] and part["license"] == "No commercial use" and part["downloadable"]
        url = "/api/plugins/v2-components/needy/partlib"
        assert c.post(url + "/get", json={}, headers=H).status_code == 400                       # the license must be accepted
        monkeypatch.setattr(C, "fetch", lambda comp: (_ for _ in ()).throw(OSError("no route")))
        failed = c.post(url + "/get", json={"accept_license": True}, headers=H)
        assert failed.status_code == 409 and failed.json()["code"] == "get_failed" and failed.json()["site"] == "https://example.org/partlib"
        bad = c.post(url + "/file", json={"data": base64.b64encode(b"not it").decode(), "accept_license": True}, headers=H)
        assert bad.status_code == 400 and "checksum" in bad.json()["detail"]
        monkeypatch.setattr(C, "fetch", lambda comp: w)
        out = c.post(url + "/get", json={"accept_license": True}, headers=H).json()
        assert next(x for x in out["components"] if x["id"] == "partlib")["installed"]
        comp = os.path.join(str(tmp_path), "plugin-data", "needy", "components")
        assert os.path.isfile(os.path.join(comp, "partlib", "__init__.py")) and comp in c.app.state.phost.paths("needy")
        assert c.post(url + "/get", json={"accept_license": True}).status_code == 401


def test_a_radio_stopped_and_started_at_once_runs_again(tmp_path):
    with TestClient(create_app(Config(data_dir=str(tmp_path), demo=True, token="tok"))) as c:
        rid = c.post("/api/radios", json={"protocol": "demo", "conn": "demo:", "label": "Demo"}, headers=H).json()["id"]
        import time
        for _ in range(50):
            if state(c, rid) == "connected":
                break
            time.sleep(0.1)
        p = c.app.state.host.get(rid)
        c.portal.call(_restart, p)
        for _ in range(80):
            if state(c, rid) == "connected":
                break
            time.sleep(0.1)
        assert state(c, rid) == "connected"


async def _restart(p):
    await p.stop()
    p.start()


def state(c, rid):
    return next(r for r in c.get("/api/radios", headers=H).json() if r["id"] == rid)["status"]["state"]
