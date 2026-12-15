"""Getting a plugin something needs: from this machine's plugin store, checked (signature, SHA-256), switched on and
running at once, without a restart."""
import hashlib, json, os

import pytest
from fastapi.testclient import TestClient
from meshfu.api.app import create_app
from meshfu.config import Config
from meshfu.plugin_host import package as P

H = {"Authorization": "Bearer tok"}
SERVER = '''
def setup(ctx):
    @ctx.router.get("/api/p/hello/hi")
    def hi(who=ctx.need("viewer")):
        return {"hi": who["name"]}
'''


def bundle(tmp, priv, pid="hello"):
    root = tmp / "src" / pid / "1.0.0"
    (root / "server").mkdir(parents=True)
    (root / "server" / "__init__.py").write_text(SERVER)
    (root / "meshfu-plugin.json").write_text(json.dumps({"manifest": 2, "id": pid, "name": "Hello", "version": "1.0.0", "api": 2, "author": "Test",
                                                         "license": "MIT", "kind": ["server"], "requires": ["nodes:read"]}))
    P.sign_folder(str(root), priv)
    out = tmp / "store" / ("%s-1.0.0-any.mfp" % pid)
    out.parent.mkdir(exist_ok=True)
    P.pack(str(root), str(out))
    return out


def test_get_from_the_store_switches_on_and_runs_at_once(tmp_path, monkeypatch):
    priv, pub = P.new_key()
    from cryptography.hazmat.primitives import serialization
    key = serialization.load_pem_public_key(pub)
    monkeypatch.setattr(P, "official_keys", lambda: {P.key_id(key): key})
    monkeypatch.setenv("MESHFU_PLUGINS", str(tmp_path / "none"))
    monkeypatch.delenv("MESHFU_DEV_TRUST", raising=False)
    f = bundle(tmp_path, priv)
    rows = [{"id": "hello", "version": "1.0.0", "machine": "any", "file": f.name, "sha256": hashlib.sha256(f.read_bytes()).hexdigest()}]
    (tmp_path / "store" / "plugins.json").write_text(json.dumps(rows))
    monkeypatch.setenv("MESHFU_PLUGIN_STORE", str(tmp_path / "store"))
    with TestClient(create_app(Config(data_dir=str(tmp_path / "data"), demo=True, token="tok"))) as c:
        c.app.state.plugin_getter.is_dark = lambda: True               # no internet in a test: the store on this machine only
        assert c.get("/api/p/hello/hi", headers=H).status_code == 404
        # the Plugin manager's "Official plugins to get": what can be fetched and is not here (a Lite install's way to the rest)
        a = c.get("/api/plugins/v2-available", headers=H).json()
        offered = {p["id"]: p for p in a["plugins"]}
        assert a["dark"] and (offered["hello"]["source"], offered["hello"]["version"]) == ("here", "1.0.0")
        # every official plugin is listed even with nothing to fetch it from: from the list MeshFu carries
        assert offered["structures"]["source"] == "index" and offered["structures"]["name"] == "Places" and len(offered) >= 50
        assert c.get("/api/plugins/v2-available").status_code == 401
        assert c.post("/api/plugins/v2-get", json={"id": "nothere"}, headers=H).status_code == 409
        r = c.post("/api/plugins/v2-get", json={"id": "hello"}, headers=H).json()
        assert r["installed"] == ["hello"] and r["enabled"] and r["trust"] == "official"
        assert c.get("/api/p/hello/hi", headers=H).json() == {"hi": "api"}        # running at once, no restart
        assert "hello" not in {p["id"] for p in c.get("/api/plugins/v2-available", headers=H).json()["plugins"]}      # here now: no longer offered
        assert c.post("/api/plugins/v2-get", json={"id": "hello"}).status_code == 401
    # a file that does not match its list is refused
    rows[0]["sha256"] = "0" * 64
    (tmp_path / "store" / "plugins.json").write_text(json.dumps(rows))
    with TestClient(create_app(Config(data_dir=str(tmp_path / "data2"), demo=True, token="tok"))) as c:
        c.app.state.plugin_getter.is_dark = lambda: True
        r = c.post("/api/plugins/v2-get", json={"id": "hello"}, headers=H)
        assert r.status_code == 409 and "does not match" in r.json()["detail"]


def test_an_unsigned_file_never_replaces_the_installed_copy_and_a_list_needs_sha256(tmp_path, monkeypatch):
    from meshfu.plugin_host.getter import Getter, GetError
    priv, pub = P.new_key()
    monkeypatch.setattr(P, "official_keys", lambda: {})                 # nothing counts as signed: the file is unchecked
    f = bundle(tmp_path, priv)
    installed = tmp_path / "data" / "plugins" / "hello" / "1.0.0"
    installed.mkdir(parents=True)
    (installed / "kept.txt").write_text("x")

    class Host:
        entries = {}
    rows = [{"id": "hello", "version": "1.0.0", "machine": "any", "file": f.name, "sha256": hashlib.sha256(f.read_bytes()).hexdigest()}]
    (tmp_path / "store" / "plugins.json").write_text(json.dumps(rows))
    monkeypatch.setenv("MESHFU_PLUGIN_STORE", str(tmp_path / "store"))
    g = Getter(Host(), str(tmp_path / "data"), "0.99.0", is_dark=lambda: True)
    with pytest.raises(GetError, match="not signed"):
        g.get("hello")
    assert (installed / "kept.txt").is_file()
    del rows[0]["sha256"]
    (tmp_path / "store" / "plugins.json").write_text(json.dumps(rows))
    with pytest.raises(GetError, match="SHA-256"):
        g.get("hello")
