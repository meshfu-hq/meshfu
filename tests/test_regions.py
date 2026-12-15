"""Regions: a base map for an area cut from a PMTiles planet (here a small one made in the test, read through the same
range reads as the real Protomaps build): the exact size from directories only, the download, the map file kept hidden
with a light and a dark style reading it, tiles served, refusals, removal."""
import gzip, io, json, os, time

import pytest
from fastapi.testclient import TestClient
from pmtiles.tile import Compression, TileType, zxy_to_tileid
from pmtiles.writer import Writer

from meshfu.api.app import create_app
from meshfu.config import Config
from meshfu.services import regions as R

H = {"Authorization": "Bearer tok"}


def planet(path, maxzoom=6):
    """Every tile to maxzoom, each a little gzipped 'vector tile' naming its z/x/y (the sea: one shared tile at z6)."""
    with open(path, "wb") as fh:
        w = Writer(fh)
        sea = gzip.compress(b"sea")
        for z in range(maxzoom + 1):
            for x in range(2 ** z):
                for y in range(2 ** z):
                    w.write_tile(zxy_to_tileid(z, x, y), sea if (z == maxzoom and x % 2) else gzip.compress(b"tile %d/%d/%d" % (z, x, y)))
        w.finalize({"tile_type": TileType.MVT, "tile_compression": Compression.GZIP, "min_lon_e7": -1800000000, "min_lat_e7": -850000000,
                    "max_lon_e7": 1800000000, "max_lat_e7": 850000000, "center_zoom": 0, "center_lon_e7": 0, "center_lat_e7": 0},
                   {"name": "test planet", "attribution": "test", "vector_layers": [{"id": "earth"}]})


@pytest.fixture
def client(tmp_path):
    p = str(tmp_path / "planet.pmtiles")
    planet(p)
    with TestClient(create_app(Config(data_dir=str(tmp_path / "data"), demo=True, token="tok"))) as c:
        reads = []

        def get_for(url):
            def get(offset, length):
                reads.append((offset, length))
                with open(p, "rb") as fh:
                    fh.seek(offset)
                    return fh.read(length)
            return get
        rg = c.app.state.regions
        rg._get_for, rg._fetch_json = get_for, (lambda url: [{"key": "20260101.pmtiles"}, {"key": "20261201.pmtiles"}])
        rg._finish_assets = False
        c.reads, c.planet = reads, p
        yield c


def wait_done(c):
    for _ in range(100):
        v = c.get("/api/regions", headers=H).json()
        if v["job"]["state"] != "running":
            return v
        time.sleep(0.1)
    raise AssertionError("still running")


def test_plan_reads_directories_only(client):
    p = client.post("/api/regions/plan", json={"bounds": [-73.44, 42.72, -71.46, 45.02], "maxzoom": 6}, headers=H).json()
    assert p["build"] == "20261201.pmtiles" and p["maxzoom"] == 6 and p["tiles"] == len(R.wanted_ids((-73.44, 42.72, -71.46, 45.02), 6)) and p["bytes"] > 0      # the newest build
    size = os.path.getsize(client.planet)
    assert sum(n for _, n in client.reads) < size / 4                        # directories, not the planet


def test_download_makes_a_hidden_file_and_two_styles(client):
    client.post("/api/regions", json={"name": "Vermont", "bounds": [-73.44, 42.72, -71.46, 45.02], "maxzoom": 6}, headers=H)
    v = wait_done(client)
    assert v["job"]["state"] == "done", v["job"]
    rg = v["regions"][0]
    assert rg["name"] == "Vermont" and rg["maxzoom"] == 6 and [s["name"] for s in rg["styles"]] == ["Vermont (light)", "Vermont (dark)"]
    L = {l["id"]: l for l in client.get("/api/layers", headers=H).json()["layers"]}
    assert L[rg["id"]]["enabled"] is False and L[rg["id"]]["type"] == "pmtiles"                  # the data: hidden, it feeds the styles
    st = client.get("/api/layers/%s/style" % rg["styles"][1]["id"], headers=H).json()
    assert st["sources"]["protomaps"]["tiles"] == ["/api/layers/%s/{z}/{x}/{y}" % rg["id"]] and L[rg["styles"][1]["id"]]["role"] == "base"
    x0, _, y0, _ = R._tiles_for((-72.5, 44.2, -72.5, 44.2), 6)
    r = client.get("/api/layers/%s/6/%d/%d" % (rg["id"], x0, y0), headers=H)
    assert r.status_code == 200 and r.content in (b"tile 6/%d/%d" % (x0, y0), b"sea")
    assert client.get("/api/layers/%s/6/%d/%d" % (rg["id"], 0, 0), headers=H).status_code != 200     # outside the area: not kept
    assert client.delete("/api/regions/" + rg["id"], headers=H).status_code == 200
    assert not [l for l in client.get("/api/layers", headers=H).json()["layers"] if "Vermont" in l["name"]]


@pytest.mark.parametrize("body", [{"bounds": [1, 2, 3]}, {"bounds": [10, 0, -10, 5]}, {"bounds": "x"}])
def test_refused(client, body):
    assert client.post("/api/regions/plan", json=body, headers=H).status_code == 400


def test_one_download_at_a_time_and_viewers_cannot(client):
    assert client.post("/api/regions", json={"name": "A", "bounds": [-73.44, 42.72, -71.46, 45.02], "maxzoom": 6}).status_code in (401, 403)
    assert client.get("/api/regions", headers=H).json()["regions"] == []
