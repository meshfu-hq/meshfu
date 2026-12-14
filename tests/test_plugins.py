import os

import pytest
from fastapi.testclient import TestClient
from meshfu.api.app import create_app
from meshfu.config import Config

H = {"Authorization": "Bearer tok"}


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(Config(data_dir=str(tmp_path), demo=True, token="tok"))) as c:
        yield c


def test_the_list_holds_the_built_in_features_and_the_plugins(client):
    """GET /api/plugins is what the left bar and the Plugin manager read: the built-in features and the plugins."""
    rows = client.get("/api/plugins", headers=H).json()
    assert {p["source"] for p in rows} <= {"built", "v2"}
    ids = {p["id"] for p in rows}
    if not {"nearby", "radar", "trip", "signal-log", "timer", "towns"} <= ids:
        pytest.skip("the plugins are not here (meshfu-plugins beside this repository)")
    timer = next(p for p in rows if p["id"] == "timer")
    assert timer["source"] == "v2" and timer["enabled"] and timer["frame"] and timer["page"]
    assert client.get("/api/plugins").status_code == 401


def test_single_file_plugins_are_no_longer_loaded(client, tmp_path):
    """Interface version 1 (one HTML file with header lines) is gone: no route installs, serves or removes such a file,
    one left in the data folder is not run, and an administrator is told that it is there."""
    assert client.post("/api/plugins", json={"id": "mine", "code": "<!-- name: Mine -->\n<p>x</p>"}, headers=H).status_code == 405
    folder = tmp_path / "plugins"
    folder.mkdir(exist_ok=True)
    (folder / "mine.html").write_text("<!-- name: Mine -->\n<!-- needs: nodes -->\n<p>x</p>")
    assert "mine" not in {p["id"] for p in client.get("/api/plugins", headers=H).json()}
    assert client.get("/api/plugins/mine/code", headers=H).status_code == 404
    assert client.delete("/api/plugins/mine", headers=H).status_code == 405
    assert client.put("/api/plugins/mine", json={"enabled": True}, headers=H).status_code == 400
    assert client.get("/api/plugins/mine/store", headers=H).status_code == 404
    assert client.get("/api/plugins/v2", headers=H).json()["old_files"] == ["mine.html"]
    assert os.path.isfile(folder / "mine.html")                                          # left for the administrator to remove


def test_store(client):
    assert client.get("/api/plugins/trip/store", headers=H).json() == {}
    assert client.put("/api/plugins/trip/store/a", json={"value": {"m": 1.5}}, headers=H).status_code == 200
    assert client.get("/api/plugins/trip/store", headers=H).json() == {"a": {"m": 1.5}}
    assert client.put("/api/plugins/trip/store/b", json={"value": "x" * 70000}, headers=H).status_code == 400
    client.put("/api/plugins/trip/store/a", json={"value": None}, headers=H)
    assert client.get("/api/plugins/trip/store", headers=H).json() == {}
    assert client.get("/api/plugins/nosuch/store", headers=H).status_code == 404


def test_built_in_plugins_and_their_server_parts(client):
    rows = {p["id"]: p for p in client.get("/api/plugins", headers=H).json()}
    assert rows["provision"]["source"] == "built" and rows["provision"]["enabled"]
    assert client.get("/api/provision", headers=H).status_code == 200
    client.put("/api/plugins/provision", json={"enabled": False}, headers=H)
    assert client.get("/api/provision", headers=H).status_code == 404
    client.put("/api/plugins/provision", json={"enabled": True}, headers=H)
    assert client.get("/api/provision", headers=H).status_code == 200
    assert any(a["what"] == "plugin disabled" for a in client.get("/api/audit", headers=H).json())


def test_language_packs_are_whole_and_keep_their_placeholders():
    """Every shipped language file: readable, named, and each sentence keeps the {places} of its English."""
    import collections, json, os, re
    folder = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "meshfu", "lang")
    names = sorted(n for n in os.listdir(folder) if n.endswith(".json"))
    assert {"es.json", "fr.json", "en-GB.json"} <= set(names)
    for n in names:
        words = json.load(open(os.path.join(folder, n), encoding="utf-8"))
        assert words.get("_name")
        for en, to in words.items():
            if not en.startswith("_"):
                assert isinstance(to, str) and to.strip(), (n, en)
                assert collections.Counter(re.findall(r"\{\w+\}", en)) == collections.Counter(re.findall(r"\{\w+\}", to)), (n, en)
    for n in ("es.json", "fr.json"):
        assert len(json.load(open(os.path.join(folder, n), encoding="utf-8"))) > 2000


def test_every_built_in_plugin_has_a_screen():
    """A plugin that is part of MeshFu must have a screen in the page, or its tab shows a message that reloading cannot cure."""
    import os, re
    from meshfu.services.plugins import BUILT
    page = open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "web", "src", "App.svelte")).read()
    have = set(re.findall(r"t === 'plugin:([a-z-]+)'", page))
    assert set(BUILT) - have == set()


def test_the_guides_example_plugin_loads(tmp_path):
    """docs/examples/checkin, the example of docs/PLUGINS.md: copied into the data folder it is found as a third-party
    plugin that starts disabled; enabled, it is in the left bar's list with a frame, what its frame may do, its
    options and its screen; and zipped as the guide says, it installs from the Plugin manager."""
    import base64, io, shutil, zipfile
    src = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "docs", "examples", "checkin")
    shutil.copytree(src, tmp_path / "a" / "plugins" / "checkin")
    with TestClient(create_app(Config(data_dir=str(tmp_path / "a"), demo=True, token="tok", plugins=""))) as c:
        p = next(p for p in c.get("/api/plugins/v2", headers=H).json()["plugins"] if p["id"] == "checkin")
        assert p["trust"] == "unchecked" and not p["enabled"] and not p.get("reason"), p
        assert c.put("/api/plugins/v2/checkin", json={"enabled": True, "optional": [], "understood": True}, headers=H).status_code == 200
        row = next(p for p in c.get("/api/plugins", headers=H).json() if p["id"] == "checkin")
        assert row["enabled"] and row["frame"] and row["page"] and sorted(row["needs"]) == ["nodes", "send"], row
        assert row["values"] == {"hours": 2, "text": "Checking in, all well"} and [o["key"] for o in row["options"] if o.get("quick")] == ["hours"]
        page = c.get("/plugins/checkin/%s/index.html" % row["version"], headers=H)
        assert page.status_code == 200 and "meshfu.nodes()" in page.text and "<!-- needs" not in page.text
        assert c.put("/api/plugins/checkin/store/last", json={"value": 1797000000}, headers=H).status_code == 200
    mfp = io.BytesIO()
    with zipfile.ZipFile(mfp, "w") as z:
        for folder, _, files in os.walk(src):
            for f in files:
                z.write(os.path.join(folder, f), os.path.relpath(os.path.join(folder, f), src))
    with TestClient(create_app(Config(data_dir=str(tmp_path / "b"), demo=True, token="tok", plugins=""))) as c:
        r = c.post("/api/plugins/v2/file", json={"name": "checkin-1.0.0-any.mfp", "data": base64.b64encode(mfp.getvalue()).decode()}, headers=H)
        assert r.status_code == 200 and r.json()["id"] == "checkin" and r.json()["trust"] == "unchecked" and not r.json()["enabled"], r.text
