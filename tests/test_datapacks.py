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


def make(tmp_path, kf, pid="images-ots"):
    (tmp_path / "project.tar.gz").write_bytes(b"the project archive")
    out = tmp_path / "dist"
    subprocess.run([sys.executable, TOOL, "--key", str(kf), "--out", str(out), "images", "--id", pid, "--name", "OpenTAKServer",
                    "--version", "1", "--file", "opentakserver-project.tar.gz=%s" % (tmp_path / "project.tar.gz")], check=True, capture_output=True)
    return out, next(out.glob(pid + "-*.mfdata"))


def test_made_installed_from_file_and_used_by_the_installer(tmp_path, monkeypatch):
    kf = keys(tmp_path, monkeypatch)
    out, pack = make(tmp_path, kf)
    with TestClient(create_app(Config(data_dir=str(tmp_path / "data"), demo=True, token="tok"))) as c:
        dp = c.app.state.datapacks
        dp.is_dark = lambda: True
        dp.containers = lambda *a, timeout=0: ""
        r = c.put("/api/datapacks/file", content=pack.read_bytes(), headers=H)
        assert r.status_code == 200, r.text
        assert [p["id"] for p in r.json()["installed"]] == ["images-ots"]
        assert open(dp.kept("opentakserver-project.tar.gz"), "rb").read() == b"the project archive"
        assert c.put("/api/datapacks/file", content=b"rubbish", headers=H).status_code == 400
        assert c.put("/api/datapacks/file", content=pack.read_bytes()).status_code == 401


def test_changed_or_unsigned_packs_are_refused(tmp_path, monkeypatch):
    kf = keys(tmp_path, monkeypatch)
    out, pack = make(tmp_path, kf)
    root = tmp_path / "open"
    with tarfile.open(pack) as t:
        t.extractall(root, filter="data")
    assert D.verify(str(root))["id"] == "images-ots"
    (root / "opentakserver-project.tar.gz").write_bytes(b"changed")
    try:
        D.verify(str(root)); assert False
    except D.PackError as e:
        assert "changed" in str(e)
    other_priv, other_pub = P.new_key()
    other = serialization.load_pem_public_key(other_pub)
    (root / "opentakserver-project.tar.gz").write_bytes(b"the project archive")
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
        assert [p["id"] for p in view["available"]] == ["images-ots"] and not view["available"][0]["installed"]
        assert c.post("/api/datapacks/get", json={"id": "images-ots"}, headers=H).status_code == 200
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
