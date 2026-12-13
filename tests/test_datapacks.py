"""Data packs: signed data (translation models, server images) for installs without internet, made by
tools/datapack.py, installed from a file, from this machine's store or the project's list, and refused when unsigned
or changed."""
import json, os, subprocess, sys, tarfile

from cryptography.hazmat.primitives import serialization
from fastapi.testclient import TestClient
from meshfu.api.app import create_app
from meshfu.config import Config
from meshfu.plugin_host import package as P
from meshfu.services import datapacks as D

H = {"Authorization": "Bearer tok"}
TOOL = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools", "datapack.py")


def keys(tmp_path, monkeypatch):
    priv, pub = P.new_key()
    key = serialization.load_pem_public_key(pub)
    monkeypatch.setattr(P, "official_keys", lambda: {P.key_id(key): key})
    kf = tmp_path / "key.pem"
    kf.write_bytes(priv)
    return kf


IMAGE = "example_voice_1.tar"                    # what the tool names the saved image example/voice:1


def make(tmp_path, kf, pid="images-voice"):
    """An images pack made by the tool, with a stand-in for the container command that writes the saved image."""
    tool = tmp_path / "container_tool.py"
    tool.write_text("import sys\nassert sys.argv[1:3] == ['save', '-o'], sys.argv\nopen(sys.argv[3], 'wb').write(b'the saved image')\n")
    out = tmp_path / "dist"
    subprocess.run([sys.executable, TOOL, "--key", str(kf), "--out", str(out), "images", "--id", pid, "--name", "Voice server",
                    "--version", "1", "--image", "example/voice:1", "--docker", "%s %s" % (sys.executable, tool)], check=True, capture_output=True)
    return out, next(out.glob(pid + "-*.mfdata"))


def test_an_images_pack_needs_an_image(tmp_path, monkeypatch):
    """A pack holds images as their makers publish them and nothing else: no file can be slipped in beside them."""
    kf = keys(tmp_path, monkeypatch)
    (tmp_path / "other.tar.gz").write_bytes(b"something else")
    base = [sys.executable, TOOL, "--key", str(kf), "--out", str(tmp_path / "dist"), "images", "--id", "x", "--name", "X"]
    assert subprocess.run(base, capture_output=True).returncode != 0
    assert subprocess.run(base + ["--file", "other.tar.gz=%s" % (tmp_path / "other.tar.gz")], capture_output=True).returncode != 0


def test_made_and_installed_from_a_file(tmp_path, monkeypatch):
    kf = keys(tmp_path, monkeypatch)
    out, pack = make(tmp_path, kf)
    with TestClient(create_app(Config(data_dir=str(tmp_path / "data"), demo=True, token="tok"))) as c:
        dp = c.app.state.datapacks
        dp.is_dark = lambda: True
        loaded = []
        dp.containers = lambda *a, timeout=0: loaded.append(a) or ""
        r = c.put("/api/datapacks/file", content=pack.read_bytes(), headers=H)
        assert r.status_code == 200, r.text
        assert [p["id"] for p in r.json()["installed"]] == ["images-voice"]
        assert len(loaded) == 1 and loaded[0][:2] == ("load", "-i") and loaded[0][2].endswith(IMAGE)       # handed to the container tool
        assert not os.path.isdir(os.path.join(dp.dir, "data-packs", "images-voice"))                        # nothing of it is kept
        assert not hasattr(dp, "kept") and "TAK" not in r.json()["kinds"]["images"]
        assert c.put("/api/datapacks/file", content=b"rubbish", headers=H).status_code == 400
        assert c.put("/api/datapacks/file", content=pack.read_bytes()).status_code == 401


def test_changed_or_unsigned_packs_are_refused(tmp_path, monkeypatch):
    kf = keys(tmp_path, monkeypatch)
    out, pack = make(tmp_path, kf)
    root = tmp_path / "open"
    with tarfile.open(pack) as t:
        t.extractall(root, filter="data")
    assert D.verify(str(root))["id"] == "images-voice"
    (root / IMAGE).write_bytes(b"changed")
    try:
        D.verify(str(root)); assert False
    except D.PackError as e:
        assert "changed" in str(e)
    other_priv, other_pub = P.new_key()
    other = serialization.load_pem_public_key(other_pub)
    (root / IMAGE).write_bytes(b"the saved image")
    try:
        D.verify(str(root), keys={P.key_id(other): other}); assert False
    except D.PackError as e:
        assert "not signed" in str(e)


def test_from_the_store_added_by_the_command_line(tmp_path, monkeypatch):
    kf = keys(tmp_path, monkeypatch)
    out, pack = make(tmp_path, kf)
    data = tmp_path / "data"
    from meshfu.__main__ import main
    monkeypatch.setenv("MESHFU_DATA", str(data))
    try:
        main(["packs", "add", str(pack)])
    except SystemExit as e:
        assert e.code == 0
    with TestClient(create_app(Config(data_dir=str(data), demo=True, token="tok"))) as c:
        dp = c.app.state.datapacks
        dp.is_dark = lambda: True
        dp.containers = lambda *a, timeout=0: ""
        view = c.get("/api/datapacks", headers=H).json()
        assert [p["id"] for p in view["available"]] == ["images-voice"] and not view["available"][0]["installed"]
        assert c.post("/api/datapacks/get", json={"id": "images-voice"}, headers=H).status_code == 200
        import time
        for _ in range(50):
            if (dp.job or {}).get("state") in ("done", "failed"):
                break
            time.sleep(0.1)
        assert dp.job["state"] == "done", dp.job
        assert c.get("/api/datapacks", headers=H).json()["available"][0]["installed"]


def test_translation_pack_needs_the_translate_plugin(tmp_path, monkeypatch):
    kf = keys(tmp_path, monkeypatch)
    store = tmp_path / "store"
    store.mkdir()
    (store / "data-packs.json").write_text(json.dumps([{"id": "tr-es", "name": "Spanish", "kind": "translation", "version": "1", "file": "x.mfdata"}]))
    monkeypatch.setenv("MESHFU_PLUGIN_STORE", str(store))
    with TestClient(create_app(Config(data_dir=str(tmp_path / "data"), demo=True, token="tok"))) as c:
        c.app.state.datapacks.is_dark = lambda: True
        if c.app.state.phost.enabled("translate"):
            return
        r = c.post("/api/datapacks/get", json={"id": "tr-es"}, headers=H)
        assert r.status_code == 409 and r.json()["code"] == "plugin_needed" and r.json()["plugin"] == "translate"


def test_the_projects_list_is_kept_between_readings(tmp_path):
    """The page reads the catalog every few seconds while a pack is installed; each reading asked the internet for the
    project's list (measured on a real machine: a quarter of a second every time). It is kept for a quarter of an hour,
    and a failure is tried again after a minute with the last list still shown."""
    from meshfu.services import datapacks as D
    asked, fail = [], [False]

    def fetch(url, to=None):
        asked.append(url)
        if fail[0]:
            raise OSError("no internet")
        return json.dumps([{"id": "translate-en-fr", "name": "English and French", "kind": "translation", "version": "1", "file": "en-fr.mfdata", "sha256": "", "bytes": 10}])
    packs = D.DataPacks(None, str(tmp_path), fetch=fetch)
    assert list(packs.catalog()) == ["translate-en-fr"] and len(asked) == 1
    for _ in range(5):
        packs.catalog()
    assert len(asked) == 1                                  # read six times, asked once
    packs._listed = (0, packs._listed[1])                   # the quarter of an hour is over
    fail[0] = True
    assert list(packs.catalog()) == ["translate-en-fr"] and len(asked) == 2      # the project does not answer: the last list stays
    assert list(packs.catalog()) == ["translate-en-fr"] and len(asked) == 2      # and it is not asked again at once
    packs._listed = (0, packs._listed[1])
    fail[0] = False
    assert list(packs.catalog()) == ["translate-en-fr"] and len(asked) == 3


def test_a_file_install_waits_for_the_one_under_way(tmp_path):
    with TestClient(create_app(Config(data_dir=str(tmp_path / "data"), demo=True, token="tok"))) as c:
        dp = c.app.state.datapacks
        for state in ("downloading", "checking", "installing"):
            dp.job = {"id": "x", "state": state, "error": ""}
            r = c.put("/api/datapacks/file", content=b"rubbish", headers=H)
            assert r.status_code == 409 and dp.job["state"] == state        # the running install's progress is left alone
        assert not [f for f in os.listdir(dp._work()) if f.startswith("upload-")]
        dp.job = {"id": "x", "state": "failed", "error": "old"}
        assert c.put("/api/datapacks/file", content=b"rubbish", headers=H).status_code == 400
