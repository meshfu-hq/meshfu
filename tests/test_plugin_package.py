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


def test_a_signature_list_in_the_wrong_form_is_a_package_error(tmp_path):
    root = folder(tmp_path)
    for text in ("[]", "{not json", '{"files": {}, "signatures": ["x"]}'):
        (root / "SIGNATURES").write_text(text)
        with pytest.raises(P.PackageError):
            P.verify_folder(str(root), keys={})


def test_unpack_official_only_never_replaces_an_installed_copy(tmp_path):
    root = folder(tmp_path)
    out = P.pack(str(root), str(tmp_path / "hello-1.0.0-any.mfp"))
    installed = tmp_path / "installed" / "hello" / "1.0.0"
    installed.mkdir(parents=True)
    (installed / "kept.txt").write_text("the copy that was here")
    with pytest.raises(P.PackageError, match="not signed"):
        P.unpack(open(out, "rb").read(), str(tmp_path / "installed"), keys={}, official_only=True)
    assert (installed / "kept.txt").is_file() and not (tmp_path / "installed" / "hello" / "1.0.0.new").exists()


def test_components_need_a_checksum_and_an_https_address():
    base = {"id": "part", "name": "Part", "site": "https://example.org", "version": "1", "license": "MIT", "install": "file", "url": "https://example.org/p"}
    with pytest.raises(M.ManifestError):
        M.check(man(components=[base]))                                     # no sha256
    with pytest.raises(M.ManifestError):
        M.check(man(components=[dict(base, sha256="a" * 64, url="file:///data/meshfu.db")]))
    M.check(man(components=[dict(base, sha256="a" * 64)]))
    from meshfu.plugin_host import components as C
    with pytest.raises(C.ComponentError):
        C.fetch(dict(base, sha256="a" * 64, url="file:///etc/passwd"))      # checked again where it is fetched
    with pytest.raises(C.ComponentError):
        C.install(str(tmp_path_factory_dir()), "x", dict(base), b"data")    # nothing installed without a checksum


def tmp_path_factory_dir():
    import tempfile
    return tempfile.mkdtemp()
