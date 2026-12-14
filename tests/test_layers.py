import json, sqlite3
import pytest
from fastapi.testclient import TestClient
from meshfu.api.app import create_app
from meshfu.config import Config
from meshfu.services import layers as L

H = {"Authorization": "Bearer tok"}
PNG = b"\x89PNG\r\n\x1a\n" + b"0" * 40


@pytest.fixture
def client(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(L, "_get", lambda url, timeout=20: (calls.append(url), (PNG, "image/png"))[1])
    with TestClient(create_app(Config(data_dir=str(tmp_path), demo=True, token="tok", tiles="http://tiles.test/{z}/{x}/{y}.png"))) as c:
        c.calls, c.tmp = calls, tmp_path
        yield c


def test_sums():
    assert L.tile_bbox(1, 0, 0) == "-20037508.342789,0.000000,0.000000,20037508.342789"
    assert len(L.tiles_in([-1, -1, 1, 1], 0, 2)) == 1 + 4 + 4
    with pytest.raises(L.LayerError):
        L.tiles_in([-179, -80, 179, 80], 0, 12)


def test_server_map_goes_through_the_server_and_is_kept(client):
    assert client.get("/api/config").json()["tiles"] == "/api/layers/server/{z}/{x}/{y}"
    rows = client.get("/api/layers", headers=H).json()
    assert rows["layers"][0]["id"] == "server" and rows["layers"][0]["role"] == "base" and {c["key"] for c in rows["catalog"]} >= {"usgs-topo", "osm", "opentopomap"}
    assert client.get("/api/layers/server/3/1/2", headers=H).content == PNG and client.calls == ["http://tiles.test/3/1/2.png"]
    client.get("/api/layers/server/3/1/2", headers=H)
    assert len(client.calls) == 1                                   # the second time it comes from the stored copy
    assert client.get("/api/layers/server/3/1/2").status_code == 401 and client.get("/api/layers/server/3/9/9", headers=H).status_code == 404


def test_online_layers_and_downloading_ahead(client):
    assert client.post("/api/layers", json={"type": "xyz", "name": "Bad", "url": "https://t.test/tiles"}, headers=H).status_code == 400
    assert client.post("/api/layers", json={"type": "xyz", "name": "Bad", "url": "file:///etc/{z}/{x}/{y}"}, headers=H).status_code == 400
    osm = client.post("/api/layers", json={"catalog": "osm"}, headers=H).json()
    assert osm["role"] == "base" and not osm["ahead"] and client.post("/api/layers", json={"catalog": "osm"}, headers=H).status_code == 400
    wms = client.post("/api/layers", json={"type": "wms", "name": "Rain", "url": "https://w.test/wms?LAYERS=rain", "role": "overlay", "refresh_s": 300, "ahead": True}, headers=H).json()
    client.get("/api/layers/%s/2/1/1" % wms["id"], headers=H)
    assert "BBOX=-10018754.171395,0.000000,0.000000,10018754.171395" in client.calls[-1] and "SERVICE=WMS" in client.calls[-1]
    assert client.post("/api/layers/%s/ahead" % osm["id"], json={"bounds": [-1, -1, 1, 1], "minzoom": 0, "maxzoom": 2}, headers=H).status_code == 400       # its terms do not allow it
    job = client.post("/api/layers/%s/ahead" % wms["id"], json={"bounds": [-1, -1, 1, 1], "minzoom": 0, "maxzoom": 1}, headers=H).json()
    assert job["total"] == 5
    listed = client.get("/api/layers", headers=H).json()
    assert [l["name"] for l in listed["layers"]] == ["Server map", "OpenStreetMap", "Rain"] and "url" in listed["layers"][1]
    client.patch("/api/layers/%s" % wms["id"], json={"move": -1, "opacity": 0.4, "enabled": False}, headers=H)
    rows = client.get("/api/layers", headers=H).json()["layers"]
    assert [l["name"] for l in rows] == ["Server map", "Rain", "OpenStreetMap"] and rows[1]["opacity"] == 0.4 and not rows[1]["enabled"]
    assert client.delete("/api/layers/%s" % osm["id"], headers=H).json() == {"ok": True}


def test_file_layers(client):
    kml = b'<kml xmlns="http://www.opengis.net/kml/2.2"><Placemark><name>A</name><Point><coordinates>-98.1,39.1,0</coordinates></Point></Placemark></kml>'
    row = client.post("/api/layers/file?name=points.kml", content=kml, headers=H).json()
    assert row["type"] == "kml" and row["role"] == "overlay"
    assert client.get("/api/layers/%s/shapes" % row["id"], headers=H).json()["features"][0]["properties"]["name"] == "A"
    assert client.post("/api/layers/file?name=x.kml", content=b'<!DOCTYPE x [<!ENTITY a "b">]><kml/>', headers=H).status_code == 400
    assert client.post("/api/layers/file?name=x.exe", content=b"MZ", headers=H).status_code == 400
    assert client.post("/api/layers/file?name=x.geojson", content=b"not json", headers=H).status_code == 400
    path = client.tmp / "t.mbtiles"
    db = sqlite3.connect(path)
    db.executescript("CREATE TABLE metadata (name TEXT, value TEXT); CREATE TABLE tiles (zoom_level INT, tile_column INT, tile_row INT, tile_data BLOB);")
    db.execute("INSERT INTO metadata VALUES ('format', 'png')"); db.execute("INSERT INTO tiles VALUES (1, 0, 1, ?)", (PNG,)); db.commit(); db.close()
    mb = client.post("/api/layers/file?name=area.mbtiles&role=base", content=path.read_bytes(), headers=H).json()
    assert mb["type"] == "mbtiles" and mb["role"] == "base"
    assert client.get("/api/layers/%s/1/0/0" % mb["id"], headers=H).content == PNG          # the file counts rows from the south; the page from the north
    assert client.get("/api/layers/%s/1/1/1" % mb["id"], headers=H).status_code == 404


def test_pmtiles_geotiff_geopackage_shapefile_and_vector_tiles(client, tmp_path):
    import gzip, io, zipfile
    np = pytest.importorskip("numpy"); rasterio = pytest.importorskip("rasterio"); fiona = pytest.importorskip("fiona"); pytest.importorskip("pmtiles"); pytest.importorskip("rio_tiler")
    from rasterio.transform import from_bounds
    from pmtiles.writer import Writer
    from pmtiles.tile import zxy_to_tileid, TileType, Compression

    def up(name, data, extra=""):
        return client.post("/api/layers/file?name=%s%s" % (name, extra), content=data, headers=H)

    # a GeoTIFF of heights around 8 E 47 N: cut into tiles, stretched to gray, nothing outside it
    tif = tmp_path / "h.tif"
    with rasterio.open(tif, "w", driver="GTiff", height=64, width=64, count=1, dtype="float32", crs="EPSG:4326", transform=from_bounds(8.0, 47.0, 8.5, 47.5, 64, 64)) as d:
        d.write(np.linspace(300, 900, 64 * 64, dtype="float32").reshape(64, 64), 1)
    need = up("heights.tif", tif.read_bytes())
    if need.status_code == 409 and need.json().get("code") == "plugin_needed":       # the Map files plugin reads it: switched on in one press
        assert need.json()["plugin"] == "mapfiles" and "GeoTIFF" in need.json()["why"]
        got = client.post("/api/plugins/v2-get", json={"id": "mapfiles"}, headers=H)
        assert got.status_code == 200 and got.json()["enabled"], got.text
    row = up("heights.tif", tif.read_bytes()).json()
    assert row["type"] == "geotiff" and row["role"] == "overlay" and 7.9 < row["bounds"][0] < 8.1
    r = client.get("/api/layers/%s/8/133/89" % row["id"], headers=H)
    assert r.status_code == 200 and r.content[:4] == b"\x89PNG" and client.get("/api/layers/%s/8/0/0" % row["id"], headers=H).status_code == 404
    assert up("plain.tif", b"II*\x00junk").status_code == 400

    # a GeoPackage of shapes in another projection, and a zipped shapefile: both become shapes in latitude and longitude
    gp = tmp_path / "a.gpkg"
    schema = {"geometry": "Point", "properties": {"Title": "str"}}
    with fiona.open(gp, "w", driver="GPKG", crs="EPSG:3857", schema=schema, layer="huts") as d:
        d.write({"geometry": {"type": "Point", "coordinates": (890555.93, 5942074.07)}, "properties": {"Title": "Hut"}})
    row = up("a.gpkg", gp.read_bytes()).json()
    f = client.get("/api/layers/%s/shapes" % row["id"], headers=H).json()["features"][0]
    assert row["type"] == "geojson" and abs(f["geometry"]["coordinates"][0] - 8.0) < 0.001 and abs(f["geometry"]["coordinates"][1] - 47.0) < 0.001 and f["properties"]["name"] == "Hut"
    shp = tmp_path / "shp"; shp.mkdir()
    with fiona.open(shp / "l.shp", "w", driver="ESRI Shapefile", crs="EPSG:4326", schema={"geometry": "LineString", "properties": {"name": "str"}}) as d:
        d.write({"geometry": {"type": "LineString", "coordinates": [(8.0, 47.0), (8.1, 47.1)]}, "properties": {"name": "Trail"}})
    z = io.BytesIO()
    with zipfile.ZipFile(z, "w") as zf:
        for p in shp.iterdir():
            zf.write(p, p.name)
    row = up("trail.zip", z.getvalue()).json()
    assert client.get("/api/layers/%s/shapes" % row["id"], headers=H).json()["features"][0]["geometry"]["type"] == "LineString"
    assert up("empty.zip", b"PK\x05\x06" + b"\x00" * 18).status_code == 400

    # PMTiles: pictures, and vector tiles (stored gzipped, handed out plain, with the names of their layers)
    def archive(path, kind, tile, meta):
        with open(path, "wb") as fh:
            w = Writer(fh)
            w.write_tile(zxy_to_tileid(1, 1, 0), tile)
            w.finalize({"tile_type": kind, "tile_compression": Compression.GZIP if kind == TileType.MVT else Compression.NONE, "min_zoom": 1, "max_zoom": 1,
                        "min_lon_e7": 0, "min_lat_e7": 0, "max_lon_e7": 1800000000, "max_lat_e7": 850000000, "center_zoom": 1, "center_lon_e7": 0, "center_lat_e7": 0}, meta)
        return open(path, "rb").read()
    row = up("pic.pmtiles", archive(tmp_path / "p.pmtiles", TileType.PNG, PNG, {})).json()
    assert row["type"] == "pmtiles" and row["format"] == "png" and client.get("/api/layers/%s/1/1/0" % row["id"], headers=H).content == PNG
    assert client.get("/api/layers/%s/1/0/0" % row["id"], headers=H).status_code == 404
    row = up("roads.pmtiles", archive(tmp_path / "v.pmtiles", TileType.MVT, gzip.compress(b"\x1a\x02vt"), {"vector_layers": [{"id": "roads"}, {"id": "water"}]})).json()
    r = client.get("/api/layers/%s/1/1/0" % row["id"], headers=H)
    assert r.content == b"\x1a\x02vt" and r.headers["content-type"].startswith("application/x-protobuf")
    listed = next(l for l in client.get("/api/layers", headers=H).json()["layers"] if l["id"] == row["id"])
    assert listed["vector_layers"] == ["roads", "water"]
    assert up("bad.pmtiles", b"not an archive").status_code == 400

    # vector tiles in MBTiles are taken now
    mb = tmp_path / "v.mbtiles"
    db = sqlite3.connect(mb)
    db.executescript("CREATE TABLE metadata (name TEXT, value TEXT); CREATE TABLE tiles (zoom_level INT, tile_column INT, tile_row INT, tile_data BLOB);")
    db.executemany("INSERT INTO metadata VALUES (?,?)", [("format", "pbf"), ("json", json.dumps({"vector_layers": [{"id": "land"}]}))])
    db.execute("INSERT INTO tiles VALUES (1,1,1,?)", (gzip.compress(b"\x1a\x03abc"),))
    db.commit(); db.close()
    row = up("land.mbtiles", mb.read_bytes()).json()
    assert row["vector_layers"] == ["land"] and client.get("/api/layers/%s/1/1/0" % row["id"], headers=H).content == b"\x1a\x03abc"

    # a map style: its tiles, fonts and icons all come through this server; a source may be a file layer already here
    style = {"version": 8, "name": "Bright", "glyphs": "https://maps.test/fonts/{fontstack}/{range}.pbf", "sprite": "https://maps.test/sprite",
             "sources": {"omt": {"type": "vector", "url": "https://maps.test/data/v3.json"}, "mine": {"type": "vector", "url": "mbtiles://land"}},
             "layers": [{"id": "bg", "type": "background"}, {"id": "w", "type": "fill", "source": "omt", "source-layer": "water"}, {"id": "l", "type": "line", "source": "mine", "source-layer": "land"}]}
    answers = {"https://maps.test/style.json": json.dumps(style).encode(), "https://maps.test/data/v3.json": json.dumps({"tiles": ["/data/v3/{z}/{x}/{y}.pbf"], "maxzoom": 14}).encode()}

    def get(url, timeout=20):
        client.calls.append(url)
        return answers.get(url, gzip.compress(b"\x1a\x01t") if url.endswith(".pbf") and "/data/" in url else b"bytes"), "application/octet-stream"
    import meshfu.services.layers as LL
    LL._get = get                                   # put back by the fixture
    row = client.post("/api/layers", json={"type": "style", "name": "style", "url": "https://maps.test/style.json"}, headers=H).json()
    assert row["type"] == "style" and row["name"] == "Bright" and row["role"] == "base"
    st = client.get("/api/layers/%s/style" % row["id"], headers=H).json()
    assert st["sources"]["omt"]["tiles"] == ["/api/layers/%s/vt/0/{z}/{x}/{y}" % row["id"]] and st["sources"]["omt"]["maxzoom"] == 14
    assert st["sources"]["mine"]["tiles"][0].endswith("/{z}/{x}/{y}") and "/vt/" not in st["sources"]["mine"]["tiles"][0]
    assert st["glyphs"].startswith("/api/layers/") and st["sprite"] == "/api/layers/%s/sprite" % row["id"] and "maps.test" not in json.dumps(st)
    assert client.get("/api/layers/%s/vt/0/3/1/2" % row["id"], headers=H).content == b"\x1a\x01t" and client.calls[-1] == "https://maps.test/data/v3/3/1/2.pbf"
    n = len(client.calls)
    client.get("/api/layers/%s/vt/0/3/1/2" % row["id"], headers=H)
    assert len(client.calls) == n                                                  # kept
    client.get("/api/layers/%s/glyphs/Noto%%20Sans%%20Regular,Arial/0-255.pbf" % row["id"], headers=H)
    assert client.calls[-1] == "https://maps.test/fonts/Noto%20Sans%20Regular%2CArial/0-255.pbf"
    assert client.get("/api/layers/%s/sprite@2x.png" % row["id"], headers=H).status_code == 200 and client.calls[-1] == "https://maps.test/sprite@2x.png"
    assert client.get("/api/layers/%s/sprite.exe" % row["id"], headers=H).status_code == 404 and client.get("/api/layers/%s/vt/1/3/1/2" % row["id"], headers=H).status_code == 404
    bad = dict(style, sources={"x": {"type": "vector", "url": "mbtiles://nothing"}})
    assert up("s.json", json.dumps(bad).encode()).status_code == 400
    only_local = dict(style, sources={"mine": style["sources"]["mine"]}, layers=style["layers"][2:], glyphs=None, sprite=None)
    assert up("local.json", json.dumps(only_local).encode()).json()["type"] == "style"


def test_upgrade_turns_on_map_files_for_existing_geotiff_layers(tmp_path):
    """A server from before 0.99 with a GeoTIFF layer keeps showing it: the Map files plugin is turned on, once."""
    from meshfu.core.store import Store
    st = Store(str(tmp_path / "meshfu.db"))
    st.set_pref("layers", [{"id": "l1", "name": "Heights", "type": "geotiff", "role": "overlay", "file": "l1.tif", "enabled": True}])
    with TestClient(create_app(Config(data_dir=str(tmp_path), demo=True, token="tok"))) as c:
        plugins = {p["id"]: p for p in c.get("/api/plugins/v2", headers=H).json()["plugins"]}
        if "mapfiles" not in plugins:
            pytest.skip("the Map files plugin is not here")
        assert plugins["mapfiles"]["enabled"] and "mapfiles" in c.app.state.phost.loaded


def test_overlay_looks(client):
    gj = json.dumps({"type": "FeatureCollection", "features": [{"type": "Feature", "properties": {}, "geometry": {"type": "LineString", "coordinates": [[0, 0], [1, 1]]}}]})
    row = client.post("/api/layers/file?name=trail.geojson&role=overlay", content=gj.encode(), headers=H).json()
    lid = row["id"]
    r = client.patch("/api/layers/" + lid, json={"color": "#00AA33", "width": 2, "opacity": 0.4}, headers=H)
    assert r.status_code == 200, r.text
    got = next(l for l in client.get("/api/layers", headers=H).json()["layers"] if l["id"] == lid)
    assert got["color"] == "#00aa33" and got["color_set"] and got["width"] == 2 and got["opacity"] == 0.4
    assert client.patch("/api/layers/" + lid, json={"color": "red"}, headers=H).status_code == 400
    assert client.patch("/api/layers/" + lid, json={"width": 99}, headers=H).json()["width"] == 4          # held to its range
    client.patch("/api/layers/" + lid, json={"look_reset": True}, headers=H)
    got = next(l for l in client.get("/api/layers", headers=H).json()["layers"] if l["id"] == lid)
    assert "look" not in got and not got.get("color_set")
    assert client.patch("/api/layers/server", json={"color": "#112233"}, headers=H).status_code == 400   # a base map has no look
    assert client.patch("/api/layers/nope", json={"opacity": 0.5}, headers=H).status_code in (400, 404)


def test_the_server_map_is_local_only_when_its_address_is(client, monkeypatch):
    from meshfu.services import netcheck
    monkeypatch.setattr(netcheck, "is_local", lambda host: host == "10.0.0.7")
    lay = L.Layers(None, type("C", (), {"tiles": "https://tile.example.org/{z}/{x}/{y}.png", "tiles_attribution": "", "data_dir": str(client.tmp)})())
    r = lay.get("server")
    assert not r["local"] and not r["ahead"]
    with pytest.raises(L.LayerError, match="does not allow"):
        lay.ahead("server", [0, 0, 1, 1], 0, 3)
    lay.is_dark = lambda: True
    import asyncio
    with pytest.raises(L.LayerError, match="dark"):
        asyncio.run(lay.tile("server", 3, 1, 2))
    lay.cfg.tiles = "http://10.0.0.7:8080/{z}/{x}/{y}.png"                          # a tile server on the local network
    assert lay.get("server")["local"]


def test_a_failed_file_upload_leaves_no_file(client, monkeypatch):
    class PluginNeeded(Exception):
        pass

    def need(path):
        raise PluginNeeded("Enable the Map files plugin first.")
    monkeypatch.setattr(L.mapfiles, "raster_about", need)
    lay = L.Layers(None, type("C", (), {"tiles": "", "data_dir": str(client.tmp / "x")})())
    with pytest.raises(PluginNeeded):
        lay.add_file("map.tif", b"II*\x00" + b"0" * 100, {})
    assert L.os.listdir(lay.files) == []
    db = client.tmp / "bad.mbtiles"
    con = sqlite3.connect(db)
    con.executescript("CREATE TABLE metadata (name TEXT, value TEXT); CREATE TABLE tiles (zoom_level INT, tile_column INT, tile_row INT, tile_data BLOB);"
                      "INSERT INTO metadata VALUES ('minzoom', 'zero');")
    con.close()
    with pytest.raises(L.LayerError, match="not a readable MBTiles"):
        lay.add_file("bad.mbtiles", db.read_bytes(), {})
    assert L.os.listdir(lay.files) == []


def test_fetched_tiles_are_not_kept_on_a_nearly_full_disk(client, monkeypatch):
    import asyncio, collections
    monkeypatch.setattr(L.shutil, "disk_usage", lambda p: collections.namedtuple("u", "total used free")(10, 10, 100 * 1024 ** 2))
    lay = L.Layers(None, type("C", (), {"tiles": "", "data_dir": str(client.tmp / "y")})())
    path = str(client.tmp / "y" / "tilecache" / "a" / "1" / "0" / "0")
    data, _ = asyncio.run(lay._kept(path, "http://tiles.test/1/0/0.png", 3600, False))
    assert data == PNG and not L.os.path.exists(path)                               # still served, not kept
    with pytest.raises(OSError):                                                    # a download ahead is told, so it stops
        asyncio.run(lay._kept(path, "http://tiles.test/1/0/0.png", 3600, False, fetch_only=True))


def test_route_package_manifest_with_quotes_in_names():
    import io, zipfile, xml.etree.ElementTree as ET
    from meshfu.services import routefiles
    pkg = routefiles.tak_package('My "best" route', {'a "b".gpx': b"<gpx/>"})
    root = ET.fromstring(zipfile.ZipFile(io.BytesIO(pkg)).read("MANIFEST/manifest.xml"))
    assert root.find(".//Parameter[@name='name']").get("value") == 'My "best" route' and root.find(".//Content").get("zipEntry") == 'a "b".gpx'


def test_pmtiles_pieces_survive_another_thread_clearing_the_cache(monkeypatch):
    from meshfu.services import mapfiles

    class Cleared(dict):                     # as if another thread cleared the cache right after this one stored its piece
        def __setitem__(self, k, v):
            dict.__setitem__(self, k, v)
            self.clear()

    class Answer:
        status = 206
        def __enter__(self):
            return self
        def __exit__(self, *a):
            return False
        def read(self):
            return b"piece"
    monkeypatch.setattr(mapfiles, "_pieces", Cleared())
    monkeypatch.setattr(mapfiles.urllib.request, "urlopen", lambda req, timeout=20: Answer())
    monkeypatch.setattr(mapfiles, "_need", lambda *a: None)
    import sys, types
    monkeypatch.setitem(sys.modules, "pmtiles", types.ModuleType("pmtiles"))
    reader = types.ModuleType("pmtiles.reader")
    reader.Reader = lambda get: get
    monkeypatch.setitem(sys.modules, "pmtiles.reader", reader)
    get, _ = mapfiles._reader(url="https://example.org/a.pmtiles")
    assert get(0, 100) == b"piece"


def test_a_file_layer_from_an_upload_already_on_disk(client):
    lay = L.Layers(None, type("C", (), {"tiles": "", "data_dir": str(client.tmp / "z")})())
    L.os.makedirs(lay.files)
    src = L.os.path.join(lay.files, ".upload-1")
    open(src, "w").write(json.dumps({"type": "FeatureCollection", "features": []}))
    lay._save = lambda rows: None
    lay._rows = lambda: []
    row = lay.add_file("a.geojson", None, {}, src=src)
    assert row["type"] == "geojson" and not L.os.path.exists(src)
    open(src, "wb").write(b"not a map")
    with pytest.raises(L.LayerError):
        lay.add_file("b.mbtiles", None, {}, src=src)
    assert L.os.listdir(lay.files) == [row["file"]]                                 # the failed upload is gone


def test_a_map_file_upload_is_capped_while_it_comes_in(client, monkeypatch):
    import os
    monkeypatch.setitem(L.MAX_FILE, "kml", 1000)
    folder = os.path.join(client.app.state.store_dir, "layers")

    def chunks():                                        # no Content-Length: only the stream itself shows the size
        for _ in range(10):
            yield b"<kml>" + b" " * 195
    r = client.post("/api/layers/file?name=big.kml", content=chunks(), headers=H)
    assert r.status_code == 413
    assert not [f for f in os.listdir(folder) if f.startswith(".upload-")] if os.path.isdir(folder) else True
    assert client.post("/api/layers/file?name=big.kml", content=b"x" * 2000, headers=H).status_code == 413
    assert client.post("/api/layers/file?name=x.exe", content=b"MZ", headers=H).status_code == 400
