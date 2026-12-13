"""Export an instance's settings and import them into a fresh server, which then continues as the first was."""
import base64, os, time

import pytest
import yaml
from fastapi.testclient import TestClient

from meshfu.api.app import create_app
from meshfu.config import Config

H = {"Authorization": "Bearer tok"}
KEY = base64.b64encode(bytes(range(32))).decode()
HOOK_SECRET, PHRASE = "hook-secret-xyz-123", "correct horse battery staple"
OLD_PLUGIN = "<!-- name: Hello -->\n<!-- needs: nodes -->\n<p>hello</p>\n"       # a single-file plugin of interface version 1


def server(tmp_path, name):
    d = tmp_path / name
    d.mkdir()
    c = TestClient(create_app(Config(data_dir=str(d), demo=True, token="tok")))
    c.__enter__()
    c.app.state.restart = lambda: None              # a test server does not restart itself
    return c


def wait(fn, seconds=10):
    end = time.time() + seconds
    while time.time() < end:
        if fn():
            return True
        time.sleep(0.1)
    return False


@pytest.fixture
def a(tmp_path):
    c = server(tmp_path, "a")
    c.post("/api/kinds/demo", json={}, headers=H)
    c.post("/api/radios", json={"protocol": "demo", "conn": "demo:", "label": "Ridge relay"}, headers=H)
    c.post("/api/accounts", json={"name": "vic", "role": "operator", "password": "vic password 1"}, headers=H)
    assert c.post("/api/hooks", json={"url": "http://127.0.0.1:9/x", "kinds": ["message"], "secret": HOOK_SECRET}, headers=H).status_code == 200
    c.post("/api/library", json={"name": "Family", "key_b64": KEY}, headers=H)
    c.put("/api/plugins/groups", json={"enabled": True}, headers=H)                # a built-in feature that starts off
    c.put("/api/plugins/trip/store/last", json={"value": {"km": 3.2}}, headers=H)  # what an account keeps in a plugin's page
    assert wait(lambda: c.get("/api/radios/dm1/nodes", headers=H).json())
    node = c.get("/api/radios/dm1/nodes", headers=H).json()[0]["node_id"]
    assert c.patch("/api/radios/dm1/nodes/%s" % node, json={"nickname": "Uncle Bob", "team": True}, headers=H).status_code == 200
    lists = os.path.join(c.app.state.store_dir, "plugin-data", "handhelds", "lists")       # the Handheld radios plugin's lists
    os.makedirs(lists, exist_ok=True)
    open(os.path.join(lists, "index.json"), "w").write('{"abc123def456": {"name": "Plan"}}')
    open(os.path.join(lists, "abc123def456.csv"), "w").write("Location,Frequency,Name\n0,146.52,CALL\n")
    c.node = node
    yield c
    c.__exit__(None, None, None)


def test_export_with_passphrase_and_import_into_a_fresh_server(a, tmp_path):
    # what a plugin was granted (an optional permission withheld) and an operator's own choice travel with it
    a.app.state.store.set_grants("someplug", [("nodes:read", True, True), ("map:draw", False, False), ("positions:read", False, True)])
    a.app.state.store.set_choice("someplug", "vic", "positions:read", False)
    r = a.post("/api/instance/export", json={"passphrase": PHRASE}, headers=H)
    assert r.status_code == 200 and "attachment" in r.headers["content-disposition"]
    text = r.text
    for secret in (HOOK_SECRET, KEY, "enc:"):
        assert secret not in text, secret                                           # nothing secret in the clear
    doc = yaml.safe_load(text)
    assert doc["format"] == "meshfu-instance" and doc["secrets"]["kdf"] == "scrypt"
    assert [r["id"] for r in doc["tables"]["radios"]] == ["dm1"] and not [f for f in doc["files"] if f.startswith("plugins/")]
    # a file exported by a version that still had single-file plugins: the plugin file in it is left out on import
    doc["files"]["plugins/hello.html"] = OLD_PLUGIN
    # only the settings files export writes are ever written by an import: not code on a plugin's import path, not
    # anything else in the data folder
    doc["files"].update({"plugin-data/radio-reticulum/components/sitecustomize.py": "import os\n", "./plugins/x/1.0/meshfu-plugin.json": "{}",
                         "plugin-data/handhelds/lists/../../../secret.key": "x", "sticks.json": "{}"})
    text = yaml.safe_dump(doc, sort_keys=False, allow_unicode=True, width=120)

    b = server(tmp_path, "b")
    try:
        assert b.post("/api/instance/preview", json={"yaml": text, "passphrase": "wrong passphrase!"}, headers=H).status_code == 400
        assert b.post("/api/instance/import", json={"yaml": text, "passphrase": PHRASE}, headers=H).status_code == 400   # not confirmed
        p = b.post("/api/instance/preview", json={"yaml": text, "passphrase": PHRASE}, headers=H).json()
        assert p["secrets"] and p["counts"]["radios"] == 1 and p["counts"]["accounts"] == 1 and p["node_notes"] == 1
        restarted = []
        b.app.state.restart = lambda: restarted.append(True)
        out = b.post("/api/instance/import", json={"yaml": text, "passphrase": PHRASE, "confirm": "IMPORT"}, headers=H).json()
        assert out["restarting"] and out["backup"].startswith("before-import-") and wait(lambda: restarted)
        assert os.path.exists(os.path.join(str(tmp_path / "b"), "instance-backups", out["backup"]))
        st = b.app.state
        # what a restart reads from the database and the data folder is all there
        row = st.store._one("SELECT * FROM radios WHERE id='dm1'")
        assert row["label"] == "Ridge relay" and row["protocol"] == "demo"
        assert st.store._one("SELECT pw FROM accounts WHERE name='vic'")["pw"]
        hook = st.store._one("SELECT secret FROM hooks")
        lib = st.store._one("SELECT key_b64 FROM channel_lib")
        from meshfu.core.secrets import Vault
        v = Vault(os.path.join(str(tmp_path / "b"), "secret.key"))
        assert v.open(hook["secret"]) == HOOK_SECRET and v.open(lib["key_b64"]) == KEY     # sealed again with B's own key
        assert st.store._one("SELECT enabled FROM plugins WHERE id='groups'")["enabled"]
        assert not os.path.exists(os.path.join(str(tmp_path / "b"), "plugins", "hello.html"))
        assert st.store._one("SELECT value FROM plugin_store WHERE plugin='trip' AND key='last'")["value"] == '{"km": 3.2}'
        note = st.store._one("SELECT nickname, team, tags FROM nodes WHERE node_id=?", (a.node,))
        assert note == a.app.state.store._one("SELECT nickname, team, tags FROM nodes WHERE node_id=?", (a.node,)) and note["nickname"] == "Uncle Bob"
        assert os.path.isfile(os.path.join(str(tmp_path / "b"), "plugin-data", "handhelds", "lists", "index.json"))
        assert os.path.isfile(os.path.join(str(tmp_path / "b"), "sticks.json"))
        assert not os.path.exists(os.path.join(str(tmp_path / "b"), "plugin-data", "radio-reticulum", "components", "sitecustomize.py"))
        assert not os.path.exists(os.path.join(str(tmp_path / "b"), "plugins", "x"))
        assert st.store.grants("someplug") == a.app.state.store.grants("someplug") and st.store.choices("someplug", "vic") == {"positions:read": False}
        # the imported account signs in with its old password on the new server
        assert b.post("/api/login", json={"name": "vic", "password": "vic password 1"}).status_code == 200
    finally:
        b.__exit__(None, None, None)


def test_export_without_passphrase_has_no_secrets(a, tmp_path):
    text = a.post("/api/instance/export", json={}, headers=H).text
    doc = yaml.safe_load(text)
    assert doc["secrets"] is None and HOOK_SECRET not in text and KEY not in text and "$secret" in text
    assert "NOT included" in text.splitlines()[1]
    assert a.post("/api/instance/export", json={"passphrase": "short"}, headers=H).status_code == 400
    b = server(tmp_path, "c")
    try:
        b.post("/api/accounts", json={"name": "vic", "role": "viewer", "password": "kept on c 123"}, headers=H)
        b.app.state.restart = lambda: None
        assert b.post("/api/instance/import", json={"yaml": text, "confirm": "IMPORT"}, headers=H).status_code == 200
        acc = b.app.state.store._one("SELECT role FROM accounts WHERE name='vic'")
        assert acc["role"] == "operator"                                             # the file's role
        assert b.post("/api/login", json={"name": "vic", "password": "kept on c 123"}).status_code == 200   # this server's password kept
        assert b.app.state.store._one("SELECT secret FROM hooks")["secret"] in ("", None)   # secrets left empty
    finally:
        b.__exit__(None, None, None)


def test_not_an_instance_file(a):
    for bad in ("just: some yaml\n", "{{{ not yaml", "format: meshfu-instance\nversion: 99\n"):
        assert a.post("/api/instance/preview", json={"yaml": bad}, headers=H).status_code == 400


def test_plugin_settings_travel_with_their_secrets(tmp_path):
    """A plugin's settings (its manifest's "instance" tables) are in the file, its secrets encrypted with the passphrase;
    imported into a server that has never run the plugin, they wait for it and are applied when it starts."""
    import time as T
    src, dst = tmp_path / "src", tmp_path / "dst"
    with TestClient(create_app(Config(data_dir=str(src), demo=True, token="tok"))) as c:
        if c.put("/api/plugins/v2/feed", json={"enabled": True, "optional": []}, headers=H).status_code != 200:
            pytest.skip("the Data feed plugin is not here (meshfu-plugins beside this repository)")
    with TestClient(create_app(Config(data_dir=str(src), demo=True, token="tok"))) as c:
        c.put("/api/feed", json={"mqtt": {"host": "broker.test", "user": "u", "password": "pw-in-the-file"}}, headers=H)
        text = c.post("/api/instance/export", json={"passphrase": PHRASE}, headers=H).text
        bare = c.post("/api/instance/export", json={}, headers=H).text
    assert "broker.test" in text and "pw-in-the-file" not in text and "pw-in-the-file" not in bare
    with TestClient(create_app(Config(data_dir=str(dst), demo=True, token="tok"))) as b:
        assert b.post("/api/instance/import", json={"yaml": text, "passphrase": PHRASE, "confirm": "IMPORT"}, headers=H).status_code == 200
    with TestClient(create_app(Config(data_dir=str(dst), demo=True, token="tok"))) as b:
        b.put("/api/plugins/v2/feed", json={"enabled": True, "optional": []}, headers=H)
    with TestClient(create_app(Config(data_dir=str(dst), demo=True, token="tok"))) as b:
        f = b.app.state.phost.ctxs["feed"].feed
        m = f.conf()["mqtt"]
        assert m["host"] == "broker.test" and f.ctx.unseal(m["password"]) == "pw-in-the-file"
