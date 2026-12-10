import pytest
from fastapi.testclient import TestClient
from meshfu.api.app import create_app
from meshfu.config import Config
from meshfu.services.plugins import header, MAX_CODE

H = {"Authorization": "Bearer tok"}


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(Config(data_dir=str(tmp_path), demo=True, token="tok"))) as c:
        yield c


def test_header():
    h = header("<!-- name: Hello -->\n<!-- about: says hello -->\n<!-- needs: nodes, send bogus -->\n<p>hi</p>")
    assert h["name"] == "Hello" and h["about"] == "says hello" and h["needs"] == ["nodes", "send"] and h["unknown"] == ["bogus"] and h["api"] == 1
    assert header("<p>nothing</p>") == {"name": "", "about": "", "icon": "", "needs": [], "unknown": [], "api": 1}


def test_shipped_plugins_are_on_and_well_formed(client):
    rows = client.get("/api/plugins", headers=H).json()
    ids = {p["id"] for p in rows}
    assert {"nearby", "radar", "trip", "signal-log", "timer", "towns"} <= ids
    for p in rows:
        if p["source"] in ("built", "v2"):         # interface version 2 plugins are tested in test_plugin_v2_api.py
            continue
        assert p["enabled"] and p["source"] == "shipped" and not p["problem"] and p["name"] != p["id"] and p["about"]
        code = client.get("/api/plugins/%s/code" % p["id"], headers=H).json()["code"]
        assert "http://" not in code and "https://" not in code           # a plugin has no network; nothing in one should try


def test_added_plugin_is_off_until_switched_on(client):
    code = "<!-- name: Mine -->\n<!-- needs: nodes -->\n<p>x</p>"
    p = client.post("/api/plugins", json={"id": "mine", "code": code}, headers=H).json()
    assert p["source"] == "added" and not p["enabled"] and p["needs"] == ["nodes"]
    p = client.put("/api/plugins/mine", json={"enabled": True}, headers=H).json()
    assert p["enabled"]
    # the same file asking for more is off again until an administrator has seen it
    p = client.post("/api/plugins", json={"id": "mine", "code": code.replace("nodes", "nodes send")}, headers=H).json()
    assert not p["enabled"] and p["needs"] == ["nodes", "send"]
    client.put("/api/plugins/mine", json={"enabled": True}, headers=H)
    assert client.get("/api/plugins/mine/code", headers=H).json()["code"].startswith("<!-- name: Mine")
    assert client.delete("/api/plugins/mine", headers=H).json() == {"ok": True}
    assert client.get("/api/plugins/mine/code", headers=H).status_code == 404
    assert any("plugin" in a["what"] for a in client.get("/api/audit", headers=H).json())


def test_refusals(client):
    assert client.post("/api/plugins", json={"id": "../x", "code": "<p>"}, headers=H).status_code == 400
    assert client.post("/api/plugins", json={"id": "big", "code": "x" * (MAX_CODE + 1)}, headers=H).status_code == 400
    assert client.post("/api/plugins", json={"id": "empty", "code": " "}, headers=H).status_code == 400
    assert client.delete("/api/plugins/timer", headers=H).status_code == 400                 # one that ships is switched off, not removed
    bad = client.post("/api/plugins", json={"id": "newer", "code": "<!-- api: 99 -->"}, headers=H).json()
    assert bad["problem"] and client.put("/api/plugins/newer", json={"enabled": True}, headers=H).status_code == 400
    assert client.get("/api/plugins").status_code == 401


def test_a_version_1_file_cannot_take_a_version_2_plugins_name(client):
    r = client.post("/api/plugins", json={"id": "timer", "code": "<!-- name: My timer -->"}, headers=H)
    assert r.status_code == 400 and "version 2" in r.json()["detail"]
    p = next(p for p in client.get("/api/plugins", headers=H).json() if p["id"] == "timer")
    assert p["api"] == 2 and p["enabled"] and p["frame"]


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
    assert client.delete("/api/plugins/provision", headers=H).status_code == 400
    assert client.post("/api/plugins", json={"id": "provision", "code": "<p>"}, headers=H).status_code == 400
    assert client.get("/api/plugins/provision/code", headers=H).status_code == 400


def test_plugin_options(client):
    code = "<!-- name: Opt -->\n<!-- option: unit | Units | select:km=Kilometers,mi=Miles | mi | quick -->\n<!-- option: rings | Rings | number | 4 -->\n<!-- option: bad key | x | text -->"
    p = client.post("/api/plugins", json={"id": "opt", "code": code}, headers=H).json()
    assert [o["key"] for o in p["options"]] == ["unit", "rings"] and p["values"] == {"unit": "mi", "rings": 4.0} and p["options"][0]["quick"]
    assert client.put("/api/plugins/opt/options", json={"unit": "furlongs"}, headers=H).status_code == 400
    assert client.put("/api/plugins/opt/options", json={"rings": "many"}, headers=H).status_code == 400
    p = client.put("/api/plugins/opt/options", json={"unit": "km", "rings": "6", "other": 1}, headers=H).json()
    assert p["values"] == {"unit": "km", "rings": 6.0}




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
