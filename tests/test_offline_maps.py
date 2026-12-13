"""Offline maps in one press (services/offline_maps.py): size first, one region at a time, never while dark, continuing
where it stopped, and forgetting a region without taking tiles another region needs."""
import asyncio, os, time

import pytest
from fastapi.testclient import TestClient

from meshfu.api.app import create_app
from meshfu.config import Config
from meshfu.services import offline_maps as OM
from meshfu.services.layers import LayerError

H = {"Authorization": "Bearer tok"}
VT = [-73.44, 42.72, -71.46, 45.02]                 # roughly Vermont


class FakeLayers:
    """A stand-in for services/layers.py: one layer that allows downloading ahead, one that does not."""
    def __init__(self, folder):
        self.cache, self.fetched = folder, []
        self.rows = {"topo": {"id": "topo", "name": "Topo", "type": "xyz", "ahead": True, "maxzoom": 16},
                     "osm": {"id": "osm", "name": "OSM", "type": "xyz", "ahead": False, "maxzoom": 19}}

    def get(self, lid):
        if lid not in self.rows:
            raise LayerError("Layer not found.")
        return self.rows[lid]

    def list(self):
        return list(self.rows.values())

    def cache_size(self, lid=None):
        n = sum(len(f) for _r, _d, f in os.walk(os.path.join(self.cache, lid or "")))
        return {"bytes": n * 1000, "tiles": n}

    def _cache_path(self, lid, z, x, y):
        return os.path.join(self.cache, lid, str(z), str(x), str(y))

    async def tile(self, lid, z, x, y, fetch_only=False):
        p = self._cache_path(lid, z, x, y)
        if os.path.isfile(p):
            return b"", ""
        self.fetched.append((z, x, y))
        os.makedirs(os.path.dirname(p), exist_ok=True)
        open(p, "wb").write(b"png")
        return b"png", "image/png"


def test_tiles_in_a_fixed_order_and_from_where_it_stopped():
    every = list(OM.tiles(VT, 8))
    assert len(every) == OM.count(VT, 8) == len(set(every))
    assert list(OM.tiles(VT, 8, 17)) == every[17:]
    assert every[0] == (0, 0, 0)
    assert all(OM.inside(t, {"bounds": VT, "maxzoom": 8}) for t in every)
    assert not OM.inside((9, 0, 0), {"bounds": VT, "maxzoom": 8})


def disk(free):
    return lambda path: __import__("collections").namedtuple("usage", "total used free")(free * 2, free, free)


def test_size_before_anything_is_fetched(tmp_path, monkeypatch):
    monkeypatch.setattr(OM.shutil, "disk_usage", disk(500 * 1024 ** 3))
    om = OM.OfflineMaps(FakeLayers(str(tmp_path / "cache")), str(tmp_path))
    est = om.estimate("topo", VT)
    assert est["maxzoom"] <= 15 and est["allowed"] and not est["measured"]
    assert est["bytes"] == est["tiles"] * OM.TYPICAL_TILE
    assert [c["maxzoom"] for c in est["choices"]] == [10, 13, 15, 16]          # capped at the layer's own most detail
    assert est["choices"][-1]["tiles"] > est["choices"][0]["tiles"]
    with pytest.raises(LayerError, match="does not allow"):
        om.estimate("osm", VT)
    with pytest.raises(LayerError, match="west, south"):
        om.estimate("topo", [1, 2, 0, 3])
    big = om.estimate("topo", [-125, 25, -66, 49], 16)                          # the lower 48 at zoom 16 is far too much
    assert big["too_many"] and not big["allowed"]
    with pytest.raises(LayerError, match="more than"):
        om.add("US", "topo", [-125, 25, -66, 49], 16)
    monkeypatch.setattr(OM.shutil, "disk_usage", disk(3 * 1024 ** 3))          # 3 GB free: only choices under 2 GB can be chosen
    small = om.estimate("topo", VT)
    assert all(c["allowed"] == (c["bytes"] < 2 * 1024 ** 3 and c["tiles"] <= OM.MAX_TILES) for c in small["choices"])
    assert not small["choices"][-1]["allowed"]
    with pytest.raises(LayerError, match="free space"):
        om.add("VT", "topo", VT, 16)


def test_download_never_while_dark_and_goes_on_where_it_stopped(tmp_path, monkeypatch):
    monkeypatch.setattr(OM.shutil, "disk_usage", disk(500 * 1024 ** 3))
    dark = {"on": False}
    fl = FakeLayers(str(tmp_path / "cache"))
    om = OM.OfflineMaps(fl, str(tmp_path), lambda: dark["on"], pause=0)
    small = [-72.6, 44.2, -72.5, 44.3]

    async def go():
        r = om.add("Montpelier", "topo", small, 12)
        total = r["total"]
        for _ in range(400):
            await asyncio.sleep(0.01)
            if om.list()[0]["state"] == "done":
                break
        assert om.list()[0]["state"] == "done" and om.list()[0]["done"] == total and len(fl.fetched) == total
        om.close()

        dark["on"] = True
        with pytest.raises(LayerError, match="dark"):
            om.add("Again", "topo", small, 12)
        dark["on"] = False
        return total
    total = asyncio.run(go())

    # a download cut off by a restart: the list says how far it got, and the next start goes on from there
    fl2 = FakeLayers(str(tmp_path / "cache2"))
    os.makedirs(tmp_path / "two")
    om2 = OM.OfflineMaps(fl2, str(tmp_path / "two"), pause=0)
    r = om2.add("Barre", "topo", small, 12)
    om2.regions[0].update(state="working", done=5)
    om2._save()
    om3 = OM.OfflineMaps(fl2, str(tmp_path / "two"), pause=0)
    assert om3.list()[0]["state"] == "waiting"

    async def again():
        om3.kick()
        for _ in range(400):
            await asyncio.sleep(0.01)
            if om3.list()[0]["state"] == "done":
                break
        om3.close()
    asyncio.run(again())
    assert om3.list()[0]["state"] == "done" and len(fl2.fetched) == total - 5
    assert fl2.fetched[0] == list(OM.tiles(small, 12))[5]


def test_forgetting_a_region_keeps_tiles_another_one_needs(tmp_path):
    fl = FakeLayers(str(tmp_path / "cache"))
    om = OM.OfflineMaps(fl, str(tmp_path), pause=0)
    a, b = [-72.6, 44.2, -72.5, 44.3], [-72.55, 44.25, -72.45, 44.35]
    for name, area in (("A", a), ("B", b)):
        om.regions.append({"id": name, "name": name, "layer": "topo", "bounds": area, "minzoom": 0, "maxzoom": 11, "total": OM.count(area, 11),
                           "done": 0, "fetched": 0, "failed": 0, "state": "waiting", "note": ""})

    async def fill():
        for r in list(om.regions):
            await om._one(r)
    asyncio.run(fill())
    shared = set(OM.tiles(a, 11)) & set(OM.tiles(b, 11))
    assert shared
    out = om.forget("A", remove_tiles=True)
    assert out["tiles_removed"] == len(set(OM.tiles(a, 11)) - shared)
    assert all(os.path.isfile(fl._cache_path("topo", *t)) for t in OM.tiles(b, 11))
    assert [r["id"] for r in om.list()] == ["B"]


def test_routes_for_admins_and_the_list_for_everyone(tmp_path):
    with TestClient(create_app(Config(data_dir=str(tmp_path), demo=True, token="tok"))) as c:
        lid = c.post("/api/layers", json={"type": "xyz", "name": "Topo here", "url": "http://127.0.0.1:9/{z}/{x}/{y}.png", "role": "base", "ahead": True}, headers=H).json()["id"]
        est = c.post("/api/offline-maps/estimate", json={"layer": lid, "bounds": [-72.6, 44.2, -72.5, 44.3]}, headers=H)
        assert est.status_code == 200 and est.json()["tiles"] > 0, est.text
        bad = c.post("/api/offline-maps/estimate", json={"layer": lid, "bounds": [0, 0]}, headers=H)
        assert bad.status_code == 400
        r = c.post("/api/offline-maps", json={"name": "Home", "layer": lid, "bounds": [-72.6, 44.2, -72.5, 44.3], "maxzoom": 6}, headers=H)
        assert r.status_code == 200, r.text
        rid = r.json()["id"]
        assert c.post("/api/offline-maps/%s/stop" % rid, headers=H).status_code == 200
        listed = c.get("/api/offline-maps", headers=H).json()
        assert [x["id"] for x in listed["regions"]] == [rid] and listed["regions"][0]["layer_name"] == "Topo here"
        assert c.delete("/api/offline-maps/%s?tiles=true" % rid, headers=H).json()["forgotten"] == rid
        assert c.get("/api/offline-maps", headers=H).json()["regions"] == []


def test_a_download_that_keeps_failing_backs_off_and_stops(tmp_path, monkeypatch):
    lay = FakeLayers(str(tmp_path / "cache"))
    calls = []

    async def broken(lid, z, x, y, fetch_only=False):
        calls.append((z, x, y))
        raise LayerError("The map source could not be reached: down")
    lay.tile = broken
    slept = []
    real_sleep = asyncio.sleep
    monkeypatch.setattr(OM.asyncio, "sleep", lambda s: (slept.append(s), real_sleep(0))[1])
    om = OM.OfflineMaps(lay, str(tmp_path), pause=0.01)
    r = {"id": "r1", "name": "x", "layer": "topo", "bounds": VT, "minzoom": 0, "maxzoom": 12, "total": OM.count(VT, 12), "done": 0, "fetched": 0, "failed": 0, "state": "waiting", "note": ""}
    om.regions = [r]
    asyncio.run(om._one(r))
    assert len(calls) == OM.GIVE_UP and r["state"] == "stopped" and "could not be fetched" in r["note"]
    assert r["done"] == 0 and r["failed"] == 0                                      # Resume tries them again
    assert slept and slept[-1] > slept[0]                                           # it slowed down

    async def full(lid, z, x, y, fetch_only=False):
        raise OSError(OM.errno.ENOSPC, "No space left on device")
    lay.tile = full
    r.update(state="waiting", note="")
    asyncio.run(om._one(r))
    assert r["state"] == "stopped" and "1 GB" in r["note"] and r["failed"] == 0

    lay.tile = broken
    lay.rows.pop("topo")                                                           # the layer was removed during the download
    r.update(state="waiting", note="")
    asyncio.run(om._one(r))
    assert r["state"] == "stopped" and "removed" in r["note"]


def test_the_list_file_is_written_safely_from_two_threads(tmp_path):
    import threading
    om = OM.OfflineMaps(FakeLayers(str(tmp_path / "cache")), str(tmp_path))
    om.regions = [{"id": "r%d" % i, "state": "stopped"} for i in range(200)]
    errors = []

    def save():
        try:
            for _ in range(100):
                om._save()
        except Exception as e:
            errors.append(e)
    ts = [threading.Thread(target=save) for _ in range(4)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert not errors and len(OM.json.load(open(om.path))["regions"]) == 200
    assert [f for f in os.listdir(tmp_path) if f != "cache"] == ["offline-maps.json"]
