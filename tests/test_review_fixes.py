"""Fixes from the 0.99 code review: compiled files in plugin files, fetch schemes, routes that would take over
MeshFu's own, radio drivers from unchecked plugins, failed pack downloads, the plugin list after a failed fetch,
and plugin settings imported before the plugin is installed."""
import io, json, os, zipfile

import pytest
from fastapi.testclient import TestClient
from meshfu.api.app import create_app
from meshfu.config import Config
from meshfu.plugin_host import package as P
from meshfu.plugin_host.getter import Getter
from meshfu.services import datapacks as D

H = {"Authorization": "Bearer tok"}


def mfp(man, extra=None):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("meshfu-plugin.json", json.dumps(man))
        z.writestr("server/__init__.py", "def setup(ctx):\n    pass\n")
        for k, v in (extra or {}).items():
            z.writestr(k, v)
    return buf.getvalue()


MAN = {"manifest": 2, "id": "rv", "name": "Rv", "version": "1.0.0", "api": 2, "author": "T", "license": "MIT", "kind": ["server"], "requires": ["nodes:read"]}


def test_compiled_python_in_a_plugin_file_is_refused(tmp_path):
    with pytest.raises(P.PackageError, match="compiled"):
        P.unpack(mfp(MAN, {"server/__pycache__/__init__.cpython-313.pyc": b"x"}), str(tmp_path))


def test_routes_over_meshfus_own_are_held_back_and_never_gated(tmp_path):
    import base64
    with TestClient(create_app(Config(data_dir=str(tmp_path), demo=True, token="tok"))) as c:
        man = dict(MAN, id="grab", routes=["/api/login"])
        r = c.post("/api/plugins/v2/file", json={"name": "grab.mfp", "data": base64.b64encode(mfp(man)).decode()}, headers=H)
        assert r.status_code == 200, r.text
        host = c.app.state.phost
        assert host.clashes("grab") == ["/api/login"]
        assert all(p != "/api/login" for p, _ in host.gates())
        assert c.post("/api/login", json={"name": "x", "password": "y"}).status_code != 404


def test_fetch_refuses_other_schemes(tmp_path):
    with TestClient(create_app(Config(data_dir=str(tmp_path), demo=True, token="tok"))) as c:
        from meshfu.plugin_host.host import Ctx
        from meshfu.plugin_host import scopes as S
        ctx = Ctx(c.app.state.phost, "anything")
        with pytest.raises(S.PermissionDenied):
            ctx.fetch("file://localhost/etc/passwd")


def test_a_failed_pack_download_is_marked_failed(tmp_path, monkeypatch):
    store = tmp_path / "store"
    store.mkdir()
    (store / "data-packs.json").write_text(json.dumps([{"id": "p", "name": "P", "kind": "images", "version": "1", "file": "p.mfdata"}]))
    monkeypatch.setenv("MESHFU_PLUGIN_STORE", str(store))

    class S:
        def pref(self, k): return None
    dp = D.DataPacks(S(), str(tmp_path / "data"), is_dark=lambda: True)
    with pytest.raises(Exception):
        dp.get("p")                                      # the file isn't there
    assert dp.job["state"] == "failed" and dp.job["error"]


def test_plugin_list_is_fetched_again_after_a_failure(tmp_path, monkeypatch):
    calls = []

    def fetch(url):
        calls.append(url)
        raise OSError("offline")

    class H_:
        entries = {}
    g = Getter(H_(), str(tmp_path), "0.99.0", fetch=fetch)
    g.catalog()
    g.catalog()
    assert len(calls) == 1
    g._retry = 0
    g.catalog()
    assert len(calls) == 2


def test_settings_for_a_plugin_not_installed_wait_for_it(tmp_path):
    from meshfu.services.instance import Instance
    inst = Instance(None, None, str(tmp_path), "0.99.0", lambda: [])
    inst._plugins_back({"board": {"boards": [{"name": "Town"}]}, "../x": {"t": []}})
    assert json.load(open(tmp_path / "plugin-data" / "board" / "import.json")) == {"boards": [{"name": "Town"}]}
    assert not os.path.exists(tmp_path / "x")
