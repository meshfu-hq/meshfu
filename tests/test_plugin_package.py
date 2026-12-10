import json, os, zipfile

import pytest
from cryptography.hazmat.primitives import serialization

from meshfu.plugin_host import manifest as M, package as P


def man(**kw):
    m = {"manifest": 2, "id": "hello", "name": "Hello", "version": "1.0.0", "api": 2, "author": "Someone", "license": "MIT",
         "kind": ["page"], "requires": ["nodes:read"], "optional": [{"scope": "positions:read@all?precision=3km", "why": "a map"}]}
    m.update(kw)
    return m


def folder(tmp_path, **kw):
    root = tmp_path / "hello"
    (root / "page").mkdir(parents=True)
    (root / "meshfu-plugin.json").write_text(json.dumps(man(**kw)))
    (root / "page" / "index.js").write_text("export function mount(){}")
    return root


def test_manifest_checks():
    m = M.check(man())
    assert m["machine"] == "any" and m["optional"][0]["scope"].startswith("positions:read")
    for bad in (dict(api=1), dict(id="Bad Id"), dict(requires=["accounts:read"]), dict(machine="sparc"), dict(routes=["/etc"])):
        with pytest.raises(M.ManifestError):
            M.check(man(**bad))


def test_version_ranges_and_machine():
    assert M.in_range("0.99.0", ">=0.99,<2")
    assert not M.in_range("0.98.0", ">=0.99")
    assert M.vtuple("0.99.0-rc1") < M.vtuple("0.99.0")
    m = M.check(man(machine="arm64", meshfu=">=0.99"))
    assert "arm64" in M.runs_here(m, "0.99.0", machine="x86_64")
    assert "needs MeshFu" in M.runs_here(m, "0.98.0", machine="arm64")
    assert M.runs_here(m, "0.99.0", machine="arm64") is None


def test_sign_verify_and_tamper(tmp_path):
    priv, pub = P.new_key()
    key = serialization.load_pem_public_key(pub)
    root = folder(tmp_path)
    assert P.verify_folder(str(root), keys={})["trust"] == "unchecked"
    d = P.sign_folder(str(root), priv)
    info = P.verify_folder(str(root), keys={P.key_id(key): key})
    assert info["trust"] == "official" and info["digest"] == d
    assert P.verify_folder(str(root), keys={})["trust"] == "unchecked"          # signed, but not by a key we trust
    assert P.verify_folder(str(root), keys={}, approvals={d})["trust"] == "approved"
    (root / "page" / "index.js").write_text("export function mount(){ steal() }")
    with pytest.raises(P.PackageError):
        P.verify_folder(str(root), keys={P.key_id(key): key})


def test_pack_unpack_and_unsafe_paths(tmp_path):
    root = folder(tmp_path)
    out = P.pack(str(root), str(tmp_path / "hello-1.0.0-any.mfp"))
    info = P.unpack(open(out, "rb").read(), str(tmp_path / "installed"), keys={})
    assert info["folder"].endswith(os.path.join("hello", "1.0.0")) and os.path.isfile(os.path.join(info["folder"], "page", "index.js"))
    bad = tmp_path / "bad.mfp"
    with zipfile.ZipFile(bad, "w") as z:
        z.writestr("meshfu-plugin.json", json.dumps(man()))
        z.writestr("../escape.txt", "x")
    with pytest.raises(P.PackageError):
        P.unpack(bad.read_bytes(), str(tmp_path / "installed"), keys={})
    with pytest.raises(P.PackageError):
        P.unpack(b"not a zip", str(tmp_path / "installed"), keys={})
