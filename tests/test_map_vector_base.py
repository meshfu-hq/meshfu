"""A vector map as a base (the OpenFreeMap styles): in the catalog, added with one press, fetched through this server and kept,
a max age after which a kept tile is fetched again (an old copy still serves when the source is down), the program named in
every request, a whole area fetched ahead with the source's own limits (tile count, size, one request at a time), and the
administrative districts a download can be chosen by. A small map server on 127.0.0.1 stands in for the real one."""
import json, os, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from fastapi.testclient import TestClient

from meshfu.api.app import create_app
from meshfu.config import Config
from meshfu.services import layers as L

H = {"Authorization": "Bearer tok"}
TILE = b"\x1a\x02vt" + b"0" * 600 * 1024            # about 600 KB: two of them pass a 1 MB limit


class Stand:
    """The map server: a style, vector tiles, fonts and an icon sheet. Counts what it is asked, how many at once, and by whom."""

    def __init__(self):
        self.hits, self.agents, self.down, self.active, self.most = [], set(), False, 0, 0
        self.lock = threading.Lock()
        stand = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                with stand.lock:
                    stand.hits.append(self.path)
                    stand.agents.add(self.headers.get("User-Agent", ""))
                    stand.active += 1
                    stand.most = max(stand.most, stand.active)
                try:
                    time.sleep(0.01)
                    if stand.down:
                        self.send_response(503)
                        self.end_headers()
                        return
                    if self.path.startswith("/styles/"):
                        body, kind = json.dumps({"version": 8, "name": "Stand", "glyphs": "%s/fonts/{fontstack}/{range}.pbf" % stand.base,
                                                 "sprite": "%s/sprites/s" % stand.base,
                                                 "sources": {"v": {"type": "vector", "maxzoom": 5, "tiles": ["%s/planet/{z}/{x}/{y}.pbf" % stand.base]}},
                                                 "layers": [{"id": "bg", "type": "background"},
                                                            {"id": "names", "type": "symbol", "source": "v", "source-layer": "place",
                                                             "layout": {"text-font": ["Noto Sans Regular"], "text-field": "{name}"}}]}).encode(), "application/json"
                    elif self.path.startswith("/planet/"):
                        body, kind = TILE, "application/x-protobuf"
                    elif self.path.startswith("/fonts/"):
                        body, kind = b"\x0a\x04font", "application/x-protobuf"
                    elif self.path.endswith(".json"):
                        body, kind = b"{}", "application/json"
                    else:
                        body, kind = b"\x89PNG\r\n\x1a\n" + b"1" * 30, "image/png"
                    self.send_response(200)
                    self.send_header("Content-Type", kind)
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                finally:
                    with stand.lock:
                        stand.active -= 1

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.base = "http://127.0.0.1:%d" % self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def count(self, prefix):
        return sum(1 for h in self.hits if h.startswith(prefix))

    def close(self):
        self.server.shutdown()
        self.server.server_close()


@pytest.fixture
def stand():
    s = Stand()
    yield s
    s.close()


@pytest.fixture
def client(tmp_path, stand, monkeypatch):
    """OpenFreeMap Liberty in the catalog points at the stand-in server, with a small limit on tiles and on size."""
    entry = next(c for c in L.CATALOG if c["key"] == "ofm-liberty")
    monkeypatch.setitem(entry, "url", stand.base + "/styles/liberty")
    monkeypatch.setitem(entry, "ahead_tiles", 40)
    monkeypatch.setitem(entry, "ahead_mb", 1)
    with TestClient(create_app(Config(data_dir=str(tmp_path), demo=True, token="tok"))) as c:
        c.tmp = tmp_path
        yield c


def add_liberty(client):
    r = client.post("/api/layers", json={"catalog": "ofm-liberty"}, headers=H)
    assert r.status_code == 200, r.text
    return r.json()


def tile_file(client, lid):
    for root, _d, files in os.walk(os.path.join(str(client.tmp), "tilecache", lid, "s0")):
        for f in files:
            return os.path.join(root, f)


def test_the_openfreemap_styles_are_in_the_catalog(client):
    cat = {c["key"]: c for c in client.get("/api/layers", headers=H).json()["catalog"]}
    assert {"ofm-liberty", "ofm-bright", "ofm-positron", "ofm-dark", "ofm-fiord"} <= set(cat)
    for key in ("ofm-bright", "ofm-positron", "ofm-dark", "ofm-fiord"):
        c = cat[key]
        assert c["type"] == "style" and c["role"] == "base" and c["ahead"] and c["ahead_tiles"] == 3000 and c["ahead_mb"] == 50 and c["max_age_d"] == 30
        assert "OpenFreeMap" in c["attribution"] and "OpenStreetMap" in c["attribution"]


def test_a_style_from_the_catalog_is_a_base_map_fetched_through_this_server(client, stand):
    row = add_liberty(client)
    assert row["type"] == "style" and row["role"] == "base" and row["enabled"] and row["ahead"] and row["max_age_d"] == 30 and row["key"] == "ofm-liberty"
    style = client.get("/api/layers/%s/style" % row["id"], headers=H).json()
    assert style["sources"]["v"]["tiles"] == ["/api/layers/%s/vt/0/{z}/{x}/{y}" % row["id"]] and style["sprite"].startswith("/api/layers/")
    r = client.get("/api/layers/%s/vt/0/2/1/1" % row["id"], headers=H)
    assert r.status_code == 200 and r.content == TILE
    assert client.get("/api/layers/%s/vt/0/2/1/1" % row["id"], headers=H).status_code == 200
    assert stand.count("/planet/") == 1                                 # the second look came from this server's copy
    assert client.post("/api/layers", json={"catalog": "ofm-liberty"}, headers=H).status_code == 400      # once only


def test_every_request_names_the_program(client, stand):
    row = add_liberty(client)
    client.get("/api/layers/%s/vt/0/1/0/0" % row["id"], headers=H)
    assert stand.agents and all(a.startswith("MeshFu/") for a in stand.agents), stand.agents


def test_max_age_decides_when_a_kept_tile_is_fetched_again(client, stand):
    row = add_liberty(client)
    lid = row["id"]
    client.get("/api/layers/%s/vt/0/2/1/1" % lid, headers=H)
    path = tile_file(client, lid)
    old = time.time() - 31 * 86400
    os.utime(path, (old, old))                                          # 31 days old, the limit is 30
    client.get("/api/layers/%s/vt/0/2/1/1" % lid, headers=H)
    assert stand.count("/planet/") == 2                                 # too old: fetched again
    os.utime(path, (old, old))
    assert client.patch("/api/layers/%s" % lid, json={"max_age_d": 45}, headers=H).json()["max_age_d"] == 45
    client.get("/api/layers/%s/vt/0/2/1/1" % lid, headers=H)
    assert stand.count("/planet/") == 2                                 # 31 days is within 45: kept
    os.utime(path, (old, old))
    assert client.patch("/api/layers/%s" % lid, json={"max_age_d": 7}, headers=H).json()["max_age_d"] == 7
    stand.down = True                                                   # too old, and the source is down: the old copy still serves
    r = client.get("/api/layers/%s/vt/0/2/1/1" % lid, headers=H)
    assert r.status_code == 200 and r.content == TILE
    stand.down = False
    client.get("/api/layers/%s/vt/0/2/1/1" % lid, headers=H)
    assert stand.count("/planet/") == 4                                 # source back: fetched again (one attempt while it was down)
    assert client.patch("/api/layers/%s" % lid, json={"max_age_d": 99999}, headers=H).json()["max_age_d"] == 3650     # held to ten years
    assert client.patch("/api/layers/%s" % lid, json={"max_age_d": 0}, headers=H).json()["max_age_d"] == 0           # 0: the usual 60 days


def test_a_dry_run_counts_the_download_and_says_the_limits(client):
    lid = add_liberty(client)["id"]
    r = client.post("/api/layers/%s/ahead" % lid, json={"bounds": [-73, 44, -72, 45], "minzoom": 0, "maxzoom": 5, "dry": True}, headers=H)
    assert r.status_code == 200, r.text
    got = r.json()
    assert got["tiles"] > 0 and got["requests"] > got["tiles"] and got["limit_tiles"] == 40 and got["limit_mb"] == 1       # fonts and icons count too
    big = client.post("/api/layers/%s/ahead" % lid, json={"bounds": [-180, -80, 180, 80], "minzoom": 0, "maxzoom": 5, "dry": True}, headers=H)
    assert big.status_code == 400 and "allows 40" in big.json()["detail"] and "smaller district" in big.json()["detail"]


def test_a_download_stops_at_the_size_limit_and_fetches_one_tile_at_a_time(client, stand):
    lid = add_liberty(client)["id"]
    r = client.post("/api/layers/%s/ahead" % lid, json={"bounds": [-73, 44, -72, 45], "minzoom": 0, "maxzoom": 5}, headers=H)
    assert r.status_code == 200, r.text
    got = {}
    for _ in range(150):
        got = client.get("/api/layers/jobs/%s" % r.json()["id"], headers=H).json()
        if got["state"] != "working":
            break
        time.sleep(0.1)
    assert got["state"] == "stopped" and "1 MB" in got["note"] and got["bytes"] > 1048576, got
    assert stand.count("/planet/") == 2                                 # two 600 KB tiles pass the 1 MB limit, then it stops
    assert stand.most == 1                                              # one request at a time (the source allows four)


def test_a_download_within_the_limits_gets_everything_it_needs(client, stand):
    lid = add_liberty(client)["id"]
    r = client.post("/api/layers/%s/ahead" % lid, json={"bounds": [-72.6, 44.0, -72.5, 44.1], "minzoom": 0, "maxzoom": 0}, headers=H)
    assert r.status_code == 200, r.text
    jid = r.json()["id"]
    got = {}
    for _ in range(150):
        got = client.get("/api/layers/jobs/%s" % jid, headers=H).json()
        if got["state"] != "working":
            break
        time.sleep(0.1)
    assert got["state"] in ("done", "stopped"), got
    assert stand.count("/planet/0/0/0") == 1 and stand.count("/sprites/") == 4 and stand.count("/fonts/") == 2      # one tile, the icon sheet, two font pieces
    assert got["total"] == 1 + 4 + 2 and got["failed"] == 0


def test_the_districts_a_download_can_be_chosen_by(client):
    places = client.app.state.places
    # with no boundary files here, every district is still listed, with the outline box MeshFu carries
    first = {d["admin"]: d for d in client.get("/api/districts", headers=H).json()["divisions"]}
    assert len(first) == 52 and first["VT"]["bounds"] == [-73.437, 42.727, -71.494, 45.015] and first["VT"]["areas"] == 0
    assert first["AK"]["bounds"][2] < 0                                 # Alaska's box stops at 180°, not round the globe
    countries = {c["code"]: c for c in client.get("/api/districts", headers=H).json()["countries"]}
    assert len(countries) == 173 and countries["DE"] == {"code": "DE", "name": "Germany", "bounds": [5.99, 47.3, 15.02, 54.98]}     # as published
    ring = lambda w, s, e, n: [[(w, s), (e, s), (e, n), (w, n), (w, s)]]
    places.add_bounds("VT", "cousub", [({"NAMELSAD": "Barre town", "NAME": "Barre"}, ring(-72.6, 44.1, -72.4, 44.3)),
                                       ({"NAMELSAD": "Berlin town", "NAME": "Berlin"}, ring(-72.8, 44.2, -72.6, 44.4))], "test")
    places.add_bounds("VT", "place", [({"NAMELSAD": "Barre city", "NAME": "Barre"}, ring(-72.52, 44.17, -72.47, 44.21))], "test")
    div = client.get("/api/districts", headers=H).json()["divisions"]
    vt = next(d for d in div if d["admin"] == "VT")
    assert vt["name"] == "Vermont" and vt["bounds"] == [-72.8, 44.1, -72.4, 44.4] and vt["areas"] == 3        # the state is the union of its areas
    one = client.get("/api/districts?admin=VT", headers=H).json()["districts"]
    assert [(d["name"], d["level"]) for d in one] == [("Barre", "cousub"), ("Barre", "place"), ("Berlin", "cousub")]
    assert one[0]["bounds"] == [-72.6, 44.1, -72.4, 44.3] and one[1]["kind"] == "city"
    assert client.get("/api/districts?admin=ZZ", headers=H).status_code == 404
    assert client.get("/api/districts", headers={"Authorization": "Bearer wrong"}).status_code == 401


def test_a_second_download_of_the_same_area_is_a_refetch(client, stand):
    """The first download of an area is a fetch and is remembered; later the page offers Refetch, which fetches everything again
    however fresh the kept copies are. A plain repeat leaves fresh copies alone."""
    lid = add_liberty(client)["id"]
    area = {"bounds": [-72.6, 44.0, -72.5, 44.1], "minzoom": 0, "maxzoom": 0, "label": "Barre"}

    def run(**more):
        r = client.post("/api/layers/%s/ahead" % lid, json={**area, **more}, headers=H)
        assert r.status_code == 200, r.text
        got = {}
        for _ in range(150):
            got = client.get("/api/layers/jobs/%s" % r.json()["id"], headers=H).json()
            if got["state"] != "working":
                break
            time.sleep(0.1)
        assert got["state"] == "done", got
        return got

    def layer():
        return next(l for l in client.get("/api/layers", headers=H).json()["layers"] if l["id"] == lid)

    assert not layer()["fetched"]
    run()
    assert stand.count("/planet/0/0/0") == 1
    f = layer()["fetched"]
    assert len(f) == 1 and f[0]["bounds"] == [-72.6, 44.0, -72.5, 44.1] and f[0]["z"] == [0, 0] and f[0]["label"] == "Barre" and f[0]["t"] > 0
    run()                                                               # the copies are fresh: nothing is asked of the source
    assert stand.count("/planet/0/0/0") == 1 and stand.count("/sprites/") == 4 and len(layer()["fetched"]) == 1
    run(refetch=True)                                                   # Refetch: everything again
    assert stand.count("/planet/0/0/0") == 2 and stand.count("/sprites/") == 8 and stand.count("/fonts/") == 4
    assert len(layer()["fetched"]) == 1 and layer()["fetched"][0]["t"] >= f[0]["t"]       # the same area, not a second entry
