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
    assert p.status() == {"places": 0, "sources": [], "job": None, "bounds": []} and p.near(39.1, -98.1) == [] and p.search("alpha") == []
    assert p.add_text(CENSUS, "gaz.txt", "census") == 3                       # the CCD is census bookkeeping, not a place
    assert p.add_text(CENSUS, "gaz.txt", "census") == 0                       # reading a file twice adds nothing
    assert [x["rows"] for x in p.status()["sources"]] == [3]                   # and the list still counts its places
    assert p.add_text(GEONAMES, "cities.txt", "geonames", skip=("US",)) == 1
    near = p.near(39.1, -98.1, 5, max_km=200)
    assert [x["name"] for x in near] == ["Alpha", "Beta Falls", "Gamma"] and near[0]["kind"] == "city" and near[0]["km"] == 0 and near[1]["bearing"] == 0
    assert 10 < near[1]["km"] < 12.5
    assert [x["name"] for x in p.near(39.1, -98.1, 5, max_km=20)] == ["Alpha", "Beta Falls"]
    assert [x["name"] for x in p.search("epsilon")] == ["Épsilon"] and key_of("Épsilon") == "epsilon"
    assert [x["name"] for x in p.search("falls")] == ["Beta Falls"]             # found inside a name too
    assert p.search("a") == [] and p.status()["places"] == 4


def test_the_list_of_place_names_is_fetched_from_the_page(tmp_path):
    """The list could be fetched only with a command on the server, which a MeshFu in a container rarely gets; a quick
    response then left the municipality and administrative division open and nothing said why (seen on a real
    install). An administrator fetches it from the Admin pane, in the background; not while dark, not twice at once."""
    import threading, time
    with TestClient(create_app(Config(data_dir=str(tmp_path), demo=True, token="tok"))) as c:
        places = c.app.state.places
        assert c.get("/api/places", headers=H).json() == {"places": 0, "sources": [], "job": None, "bounds": []}
        assert c.get("/api/places/near?lat=39.1&lon=-98.1&limit=1&km=50", headers=H).json() == []      # what a quick response got
        hold, asked = threading.Event(), []

        def stand_in(which, say=print):
            asked.append(which)
            hold.wait(10)
            return places.add_text(CENSUS, "gaz.txt", "census")
        places.fetch = stand_in
        assert c.post("/api/places/fetch", json={"which": "mars"}, headers=H).status_code == 400
        got = c.post("/api/places/fetch", json={"which": "us"}, headers=H).json()
        assert got["job"]["step"] == "fetching" and got["job"]["which"] == "us"
        assert c.post("/api/places/fetch", json={"which": "world"}, headers=H).status_code == 409        # one at a time
        hold.set()
        for _ in range(100):
            job = c.get("/api/places", headers=H).json()["job"]
            if job["step"] != "fetching":
                break
            time.sleep(0.05)
        assert job["step"] == "done" and job["added"] == 3 and asked == ["us"]
        near = c.get("/api/places/near?lat=39.1&lon=-98.1&limit=1&km=50", headers=H).json()
        assert near[0]["name"] == "Alpha" and near[0]["admin"] == "KS"                                   # the quick response's municipality and division

        def failing(which, say=print):
            raise OSError("no route to the internet")
        places.fetch = failing
        c.post("/api/places/fetch", json={"which": "world"}, headers=H)
        for _ in range(100):
            job = c.get("/api/places", headers=H).json()["job"]
            if job["step"] != "fetching":
                break
            time.sleep(0.05)
        assert job["step"] == "failed" and "no route" in job["error"]
        assert c.post("/api/dark", json={"on": True}, headers=H).status_code == 200                     # dark: nothing is fetched from outside
        assert c.post("/api/places/fetch", json={"which": "us"}, headers=H).status_code == 409
        c.post("/api/dark", json={"on": False}, headers=H)
        assert any(a["what"] == "place names" for a in c.app.state.store.audit_list())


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
        c.put("/api/plugins/groups", json={"enabled": True}, headers=H)             # a setting kept in the database
        os.makedirs(a / "plugins" / "mine" / "1.0.0")                               # a plugin installed on this server
        (a / "plugins" / "mine" / "1.0.0" / "meshfu-plugin.json").write_text("{}")
        got = c.get("/api/backup", headers=H)
        assert got.status_code == 200 and got.headers["content-type"] == "application/gzip" and c.get("/api/backup").status_code == 401
        assert any("backup" in x["what"] for x in c.get("/api/audit", headers=H).json())
    out = str(tmp_path / "copy.tar.gz")
    backup.make(cfg, out)
    assert oct(os.stat(out).st_mode & 0o777) == "0o600"
    cfg2 = Config(data_dir=str(b), demo=True, token="tok")
    done = backup.restore(cfg2, out)
    assert "meshfu.db" in done and "plugins/mine/1.0.0/meshfu-plugin.json" in done
    assert sqlite3.connect(cfg2.db_path).execute("SELECT COUNT(*) FROM plugins WHERE id='groups' AND enabled=1").fetchone()[0] == 1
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


def _shapefile(shapes):
    """A small shapefile (.shp and .dbf) of polygons, as the Census Bureau's boundary files are laid out."""
    import struct
    recs = b""
    for i, (attrs, ring) in enumerate(shapes):
        pts = b"".join(struct.pack("<2d", x, y) for x, y in ring)
        xs, ys = [p[0] for p in ring], [p[1] for p in ring]
        body = struct.pack("<i4d2ii", 5, min(xs), min(ys), max(xs), max(ys), 1, len(ring), 0) + pts
        recs += struct.pack(">2I", i + 1, len(body) // 2) + body
    shp = b"\0" * 100 + recs
    fields = [("NAME", 40), ("NAMELSAD", 50), ("STUSPS", 2)]
    head = bytearray(32)
    struct.pack_into("<IHH", head, 4, len(shapes), 32 + 32 * len(fields) + 1, 1 + sum(n for _, n in fields))
    desc = b"".join(name.encode().ljust(11, b"\0") + b"C" + b"\0" * 4 + bytes([size]) + b"\0" * 15 for name, size in fields)
    rows = b"".join(b" " + b"".join(str(attrs.get(name, "")).encode().ljust(size) for name, size in fields) for attrs, _ in shapes)
    return bytes(shp), bytes(head) + desc + b"\r" + rows


def test_a_municipality_is_named_by_its_boundary_not_the_nearest_centre(tmp_path):
    """Seen on a real install: a server in one town, near its line, was named for the next town, whose centre is
    nearer. With a division's boundaries (the Census Bureau's files), the municipality is the one whose line the point
    is inside: a city or village when inside one, else the town; without boundaries the nearest place is given and
    said to be only that."""
    import io, zipfile
    from meshfu.services import places as P
    sq = lambda w, s, e, n: [(w, s), (w, n), (e, n), (e, s), (w, s)]
    towns = [({"NAME": "Westfield", "NAMELSAD": "Westfield town", "STUSPS": "VT"}, sq(-73.0, 44.0, -72.5, 44.4)),
             ({"NAME": "Eastfield", "NAMELSAD": "Eastfield town", "STUSPS": "VT"}, sq(-72.5, 44.0, -72.4, 44.4)),
             ({"NAME": "Lake", "NAMELSAD": "Lake CCD", "STUSPS": "VT"}, sq(-74.0, 44.0, -73.0, 44.4))]            # census bookkeeping: not a municipality
    cities = [({"NAME": "Midway", "NAMELSAD": "Midway city", "STUSPS": "VT"}, sq(-72.8, 44.1, -72.7, 44.2)),
              ({"NAME": "Corners", "NAMELSAD": "Corners CDP", "STUSPS": "VT"}, sq(-72.95, 44.3, -72.9, 44.35))]     # a named place with no government of its own
    assert len(P.read_shapes(*_shapefile(towns))) == 3 and P.read_shapes(*_shapefile(towns))[0][0]["NAMELSAD"] == "Westfield town"
    p = Places(str(tmp_path))
    # place names only: Westfield's centre is far to the west, Eastfield's is close by
    p.add_text("USPS\tGEOID\tANSICODE\tNAME\tLSAD\tFUNCSTAT\tALAND\tAWATER\tALAND_SQMI\tAWATER_SQMI\tINTPTLAT\tINTPTLONG\n"
               "VT\t1\t1\tWestfield town\t43\tA\t1\t1\t1\t1\t44.200000\t-72.750000\nVT\t2\t2\tEastfield town\t43\tA\t1\t1\t1\t1\t44.200000\t-72.450000\n", "gaz.txt", "census")
    spot = (44.2, -72.52)                          # in Westfield, a mile from the line, nearer to Eastfield's centre
    assert p.within(*spot) is None
    guess = p.at(*spot)
    assert guess["name"] == "Eastfield" and guess["by"] == "nearest" and guess["km"] < 6          # the wrong town, and said to be only the nearest

    def get(url):
        shp, dbf = _shapefile(towns if "cousub" in url else cities)
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr("cb.shp", shp); z.writestr("cb.dbf", dbf)
        return buf.getvalue()
    assert p.fetch_bounds("VT", say=lambda s: None, get=get) == 3                 # two towns and a city; the CCD and the CDP are left out
    assert p.status()["bounds"] == [{"admin": "VT", "areas": 3}]
    assert p.at(*spot) == {"name": "Westfield", "kind": "town", "admin": "VT", "country": "US", "by": "boundary"}
    assert p.at(44.15, -72.75)["name"] == "Midway" and p.at(44.15, -72.75)["kind"] == "city"      # inside a city: the city, not the town around it
    assert p.at(44.32, -72.92)["name"] == "Westfield"                                               # in the CDP: the town
    assert p.within(44.2, -73.2) is None and p.at(44.2, -73.2)["by"] == "nearest"                   # outside every line kept: the nearest, said so
    assert p.at(44.2, -75.0) is None                                                                # nothing known there
    # what names a point for plugins (a route's stop, where the server is): the boundary's answer in a nearest row's shape
    n = p.named(*spot)
    assert (n["name"], n["kind"], n["admin"], n["by"], n["km"]) == ("Westfield", "town", "VT", "boundary", 0.0) and (n["lat"], n["lon"]) == spot
    assert p.named(44.2, -73.2)["by"] == "nearest" and p.named(44.2, -73.2)["km"] > 1 and p.named(44.2, -75.0) is None
    assert p.fetch_bounds("VT", say=lambda s: None, get=get) == 3 and p.status()["bounds"] == [{"admin": "VT", "areas": 3}]   # fetched again: replaced, not doubled
    with pytest.raises(ValueError):
        p.fetch_bounds("ZZ")
    with TestClient(create_app(Config(data_dir=str(tmp_path / "srv"), demo=True, token="tok"))) as c:
        assert c.get("/api/places/at?lat=44.2&lon=-72.52", headers=H).json() == {}
        d = c.get("/api/places/divisions", headers=H).json()
        assert len(d) == 52 and next(x for x in d if x["code"] == "VT") == {"code": "VT", "name": "Vermont", "here": 0}
        c.app.state.places.fetch_bounds = lambda admin, say=print: c.app.state.places.add_bounds(admin, "cousub", P.read_shapes(*_shapefile(towns)), "t")
        assert c.post("/api/places/fetch", json={"which": "bounds:ZZ"}, headers=H).status_code == 400
        assert c.post("/api/places/fetch", json={"which": "bounds:VT"}, headers=H).json()["job"]["which"] == "bounds:VT"
        import time as T
        for _ in range(100):
            if c.get("/api/places", headers=H).json()["job"]["step"] != "fetching":
                break
            T.sleep(0.05)
        assert c.get("/api/places/at?lat=44.2&lon=-72.52", headers=H).json()["name"] == "Westfield"


def test_restore_reads_each_file_in_pieces(tmp_path, monkeypatch):
    import tarfile
    a = tmp_path / "a"; a.mkdir()
    data = os.urandom(3 << 20)
    db = tmp_path / "x.db"; db.write_bytes(data)
    out = tmp_path / "copy.tar.gz"
    with tarfile.open(out, "w:gz") as t:
        t.add(str(db), "meshfu.db")
    real = tarfile.ExFileObject.read

    def read(self, size=-1):
        assert size is not None and 0 < size <= 1 << 20, "a whole file read into memory at once"
        return real(self, size)
    monkeypatch.setattr(tarfile.ExFileObject, "read", read)
    backup.restore(Config(data_dir=str(a)), str(out))
    assert (a / "meshfu.db").read_bytes() == data


def test_restore_refuses_while_a_server_holds_the_data_folder(tmp_path, monkeypatch):
    import fcntl, tarfile
    from meshfu.__main__ import main
    a = tmp_path / "a"; a.mkdir()
    (a / "meshfu.db").write_bytes(b"the running server's database")
    db = tmp_path / "x.db"; db.write_bytes(b"from the backup")
    out = tmp_path / "copy.tar.gz"
    with tarfile.open(out, "w:gz") as t:
        t.add(str(db), "meshfu.db")
    monkeypatch.setenv("MESHFU_DATA", str(a))
    held = open(a / "server.lock", "a")
    fcntl.flock(held, fcntl.LOCK_EX | fcntl.LOCK_NB)                 # a server is running on it
    with pytest.raises(SystemExit, match="Stop it first"):
        main(["restore", str(out), "--replace"])
    assert (a / "meshfu.db").read_bytes() == b"the running server's database"
    held.close()
    main(["restore", str(out), "--replace"])
    assert (a / "meshfu.db").read_bytes() == b"from the backup"
