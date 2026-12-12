import os, sqlite3
import pytest
from fastapi.testclient import TestClient
from meshfu.api.app import create_app
from meshfu.config import Config, from_env
from meshfu.core import backup
from meshfu.services.places import Places, key_of

H = {"Authorization": "Bearer tok"}
CENSUS = ("USPS\tGEOID\tANSICODE\tNAME\tLSAD\tFUNCSTAT\tALAND\tAWATER\tALAND_SQMI\tAWATER_SQMI\tINTPTLAT\tINTPTLONG                 \n"
          "KS\t1\t1\tAlpha city\t25\tA\t1\t1\t1\t1\t39.100000\t-98.100000\n"
          "KS\t2\t2\tBeta Falls village\t47\tA\t1\t1\t1\t1\t39.200000\t-98.100000\n"
          "KS\t3\t3\tGamma CDP\t57\tS\t1\t1\t1\t1\t39.900000\t-98.900000\n"
          "KS\t4\t4\tNorth Alpha CCD\t22\tS\t1\t1\t1\t1\t39.100000\t-98.200000\n")
GEONAMES = ("1\tDelta\tDelta\t\t39.15000\t-98.10000\tP\tPPL\tUS\t\tKS\t\t\t\t1200\t\t500\tAmerica/Chicago\t2020-01-01\n"
            "2\tÉpsilon\tEpsilon\t\t48.00000\t2.00000\tP\tPPL\tFR\t\t11\t\t\t\t9000\t\t50\tEurope/Paris\t2020-01-01\n")


def test_places(tmp_path):
    p = Places(str(tmp_path))
    assert p.status() == {"places": 0, "sources": []} and p.near(39.1, -98.1) == [] and p.search("alpha") == []
    assert p.add_text(CENSUS, "gaz.txt", "census") == 3                       # the CCD is census bookkeeping, not a place
    assert p.add_text(CENSUS, "gaz.txt", "census") == 0                       # reading a file twice adds nothing
    assert p.add_text(GEONAMES, "cities.txt", "geonames", skip=("US",)) == 1
    near = p.near(39.1, -98.1, 5, max_km=200)
    assert [x["name"] for x in near] == ["Alpha", "Beta Falls", "Gamma"] and near[0]["kind"] == "city" and near[0]["km"] == 0 and near[1]["bearing"] == 0
    assert 10 < near[1]["km"] < 12.5
    assert [x["name"] for x in p.near(39.1, -98.1, 5, max_km=20)] == ["Alpha", "Beta Falls"]
    assert [x["name"] for x in p.search("epsilon")] == ["Épsilon"] and key_of("Épsilon") == "epsilon"
    assert [x["name"] for x in p.search("falls")] == ["Beta Falls"]             # found inside a name too
    assert p.search("a") == [] and p.status()["places"] == 4


def test_places_api_and_new_setting_names(tmp_path):
    Places(str(tmp_path)).add_text(CENSUS, "gaz.txt", "census")
    with TestClient(create_app(Config(data_dir=str(tmp_path), demo=True, token="tok"))) as c:
        assert c.get("/api/places", headers=H).json()["places"] == 3
        assert c.get("/api/places/near?lat=39.1&lon=-98.1&limit=1", headers=H).json()[0]["name"] == "Alpha"
        assert c.get("/api/places/search?q=gam", headers=H).json()[0]["name"] == "Gamma"
        assert c.get("/api/places").status_code == 401
    assert from_env({"MESHFU_PORT": "9000", "MULTIMESH_PORT": "1", "MULTIMESH_TOKEN": "old"}).port == 9000
    assert from_env({"MULTIMESH_TOKEN": "old"}).token == "old"


def test_backup_round_trip(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    cfg = Config(data_dir=str(a), demo=True, token="tok")
    with TestClient(create_app(cfg)) as c:
        c.post("/api/plugins", json={"id": "mine", "code": "<!-- name: Mine -->"}, headers=H)
        got = c.get("/api/backup", headers=H)
        assert got.status_code == 200 and got.headers["content-type"] == "application/gzip" and c.get("/api/backup").status_code == 401
        assert any("backup" in x["what"] for x in c.get("/api/audit", headers=H).json())
    out = str(tmp_path / "copy.tar.gz")
    backup.make(cfg, out)
    assert oct(os.stat(out).st_mode & 0o777) == "0o600"
    cfg2 = Config(data_dir=str(b), demo=True, token="tok")
    done = backup.restore(cfg2, out)
    assert "meshfu.db" in done and "plugins/mine.html" in done
    assert sqlite3.connect(cfg2.db_path).execute("SELECT COUNT(*) FROM plugins WHERE id='mine'").fetchone()[0] == 1
    with pytest.raises(ValueError):
        backup.restore(cfg2, out)                                           # never over an install unless told to
    backup.restore(cfg2, out, replace=True)
    bad = tmp_path / "bad.tar.gz"
    import tarfile
    with tarfile.open(bad, "w:gz") as t:
        t.add(out, "something-else")
    with pytest.raises(ValueError):
        backup.restore(Config(data_dir=str(tmp_path / "c")), str(bad))


def test_languages(tmp_path):
    (tmp_path / "lang").mkdir()
    (tmp_path / "lang" / "en-ZZ.json").write_text('{"_name": "Test English", "Map": "Chart", "_note": "x", "bad": 3}')
    (tmp_path / "lang" / "nope.txt").write_text("x")
    with TestClient(create_app(Config(data_dir=str(tmp_path), demo=True, token="tok"))) as c:
        langs = {x["code"]: x["name"] for x in c.get("/api/lang").json()}                 # no sign-in needed
        assert list(langs)[0] == "en-US" and langs["en-ZZ"] == "Test English" and "nope" not in langs
        assert langs["en-US"] == "English (US)" and langs["en-GB"] == "English (UK)" and langs["en-CA"] == "English (Canada)"
        assert langs["es"] == "Español" and langs["fr"] == "Français" and c.get("/api/lang/fr").json()["Save"] == "Enregistrer"
        assert c.get("/api/lang/en-ZZ").json() == {"Map": "Chart"}
        gb, ca = c.get("/api/lang/en-GB").json(), c.get("/api/lang/en-CA").json()
        assert gb["Colors"] == ca["Colors"] == "Colours" and gb["Customize"] == "Customise" and "Customize" not in ca
        assert "Save" not in gb                                                    # what is spelled the same stays US English
        assert c.get("/api/lang/xx").status_code == 404 and c.get("/api/lang/..%2Fx").status_code == 404


def test_own_certificate(tmp_path):
    from cryptography import x509
    from meshfu.core import webcert
    cert, key, ca = webcert.ensure(str(tmp_path), "192.0.2.7", "mesh.example")
    first = open(cert, "rb").read()
    c = x509.load_pem_x509_certificate(first)
    san = c.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
    assert "192.0.2.7" in [str(i) for i in san.get_values_for_type(x509.IPAddress)] and "mesh.example" in san.get_values_for_type(x509.DNSName)
    assert (c.not_valid_after_utc - c.not_valid_before_utc).days <= 825 and oct(os.stat(key).st_mode & 0o777) == "0o600"
    assert c.issuer == x509.load_pem_x509_certificate(open(ca, "rb").read()).subject
    webcert.ensure(str(tmp_path), "192.0.2.7", "mesh.example")
    assert open(cert, "rb").read() == first                                    # nothing changes while it is good, so a browser's approval lasts
    webcert.ensure(str(tmp_path), "192.0.2.7", "mesh.example other.example")
    assert open(cert, "rb").read() != first                                    # a new name means a new certificate, under the same authority
