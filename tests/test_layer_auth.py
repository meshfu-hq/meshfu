"""Signing in to a secured map server: tiles, styles and areas fetched ahead with each kind of sign-in, the secret sealed
and never handed back, and sent only to the layer's own host."""
import base64, json, os, sqlite3, threading, time, urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from fastapi.testclient import TestClient

from meshfu.api.app import create_app
from meshfu.config import Config
from meshfu.services import layers as L

H = {"Authorization": "Bearer tok"}
PNG = b"\x89PNG\r\n\x1a\n" + b"1" * 40
USER, PASSWORD, TOKEN, KEY = "mapper", "pa ss:wörd-77Qz", "tok-SECRET-8841", "key-SECRET-5523"
SECRETS = (PASSWORD, TOKEN, KEY, base64.b64encode(("%s:%s" % (USER, PASSWORD)).encode()).decode())


class Stand:
    """A small map server on 127.0.0.1 that wants a different sign-in on each path, and remembers what it was sent."""

    def __init__(self):
        self.seen, self.refuse, self.archive = [], False, b""
        stand = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                parts = urllib.parse.urlsplit(self.path)
                q = urllib.parse.parse_qs(parts.query)
                stand.seen.append({"path": self.path, "host": self.headers.get("Host"), "headers": dict(self.headers)})
                kind = parts.path.split("/")[1]
                ok = {"basic": self.headers.get("Authorization") == "Basic " + base64.b64encode(("%s:%s" % (USER, PASSWORD)).encode("utf-8")).decode(),
                      "bearer": self.headers.get("Authorization") == "Bearer " + TOKEN,
                      "header": self.headers.get("X-Api-Key") == TOKEN,
                      "query": q.get("api_key") == [KEY],
                      "catch": True, "hop": True}.get(kind, False) and not stand.refuse
                if kind == "hop":                       # sends the caller on to another host (localhost is not 127.0.0.1)
                    self.send_response(302)
                    self.send_header("Location", "http://localhost:%d/catch%s" % (stand.port, parts.path[4:]))
                    self.end_headers()
                    return
                if not ok:
                    self.send_response(401)
                    self.send_header("WWW-Authenticate", 'Basic realm="maps"')
                    self.end_headers()
                    return
                if parts.path.endswith(".pmtiles"):      # an archive read in pieces (range requests)
                    a, b = self.headers.get("Range", "bytes=0-").split("=")[1].split("-")
                    body = stand.archive[int(a):int(b) + 1 if b else None]
                    self.send_response(206)
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                    return
                if parts.path.endswith("style.json"):
                    body, kind_ = json.dumps({"version": 8, "name": "Secured", "sources": {"v": {"type": "vector", "tiles": [
                        "http://127.0.0.1:%d/query/vt/{z}/{x}/{y}.pbf?api_key=%s" % (stand.port, KEY)]}}, "layers": [{"id": "bg", "type": "background"}]}).encode(), "application/json"
                elif parts.path.endswith(".pbf"):
                    body, kind_ = b"\x1a\x02vt", "application/x-protobuf"
                else:
                    body, kind_ = PNG, "image/png"
                self.send_response(200)
                self.send_header("Content-Type", kind_)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self.server.server_address[1]
        self.base = "http://127.0.0.1:%d" % self.port
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()


@pytest.fixture
def stand():
    s = Stand()
    yield s
    s.close()


@pytest.fixture
def client(tmp_path, stand):
    with TestClient(create_app(Config(data_dir=str(tmp_path), demo=True, token="tok"))) as c:
        c.tmp = tmp_path
        yield c


def add(client, kind, auth, path=None, **more):
    body = {"type": "xyz", "name": kind, "url": "%s/%s/{z}/{x}/{y}.png" % (client.stand_base, path or kind), "auth": auth, **more}
    return client.post("/api/layers", json=body, headers=H)


def leaks(text):
    return [s for s in SECRETS if s in text]


def no_secret_anywhere(client):
    """Not in any answer the page can get, not in the activity log, not in plain in any file of the data folder."""
    for path in ("/api/layers", "/api/audit", "/api/config"):
        assert not leaks(client.get(path, headers=H).text), path
    for root, _d, files in os.walk(client.tmp):
        for f in files:
            with open(os.path.join(root, f), "rb") as fh:
                data = fh.read()
            assert not [s for s in SECRETS if s.encode("utf-8") in data], os.path.join(root, f)


AUTHS = {"basic": {"kind": "basic", "user": USER, "password": PASSWORD}, "bearer": {"kind": "bearer", "token": TOKEN},
         "header": {"kind": "header", "name": "X-Api-Key", "value": TOKEN}, "query": {"kind": "query", "name": "api_key", "value": KEY}}


@pytest.mark.parametrize("kind", list(AUTHS))
def test_tiles_with_each_kind(client, stand, kind):
    client.stand_base = stand.base
    row = add(client, kind, AUTHS[kind])
    assert row.status_code == 200, row.text
    row = row.json()
    assert row["auth"]["kind"] == kind and row["auth"]["set"] and row["auth"]["plain_http"] and not leaks(json.dumps(row))
    if kind == "basic":
        assert row["auth"]["user"] == USER
    r = client.get("/api/layers/%s/3/1/2" % row["id"], headers=H)
    assert r.status_code == 200 and r.content == PNG
    listed = next(l for l in client.get("/api/layers", headers=H).json()["layers"] if l["id"] == row["id"])
    assert "api_key" not in listed["url"] and "problem" not in listed
    no_secret_anywhere(client)


def test_sealed_in_the_database(client, stand):
    client.stand_base = stand.base
    lid = add(client, "bearer", AUTHS["bearer"]).json()["id"]
    db = sqlite3.connect(os.path.join(client.tmp, "meshfu.db"))
    stored = json.loads(db.execute("SELECT value FROM prefs WHERE key='layers'").fetchone()[0])
    db.close()
    secret = next(r for r in stored if r["id"] == lid)["auth"]["secret"]
    assert secret.startswith("enc:") and TOKEN not in secret
    assert client.app.state.vault.open(secret) == TOKEN


def test_without_a_sign_in_the_server_refuses_and_the_layer_says_so(client, stand):
    client.stand_base = stand.base
    row = add(client, "bearer", AUTHS["bearer"]).json()
    stand.refuse = True
    assert client.get("/api/layers/%s/3/1/2" % row["id"], headers=H).json()["detail"] == "The server refused the sign-in."
    listed = next(l for l in client.get("/api/layers", headers=H).json()["layers"] if l["id"] == row["id"])
    assert listed["problem"] == "The server refused the sign-in."
    stand.refuse = False                         # a new token clears the problem; the next fetch works
    client.patch("/api/layers/%s" % row["id"], json={"auth": {"kind": "bearer", "token": TOKEN}}, headers=H)
    assert client.get("/api/layers/%s/3/1/3" % row["id"], headers=H).status_code == 200
    assert "problem" not in next(l for l in client.get("/api/layers", headers=H).json()["layers"] if l["id"] == row["id"])
    plain = add(client, "plain", None, path="basic").json()      # no sign-in at all, on a path that needs one
    client.get("/api/layers/%s/3/1/2" % plain["id"], headers=H)
    assert next(l for l in client.get("/api/layers", headers=H).json()["layers"] if l["id"] == plain["id"])["problem"] == "The server asks for a sign-in."


def test_a_redirect_to_another_host_does_not_carry_it(client, stand):
    client.stand_base = stand.base
    for kind in ("bearer", "header", "query"):
        stand.seen.clear()
        row = add(client, kind, AUTHS[kind], path="hop").json()
        client.get("/api/layers/%s/3/1/2" % row["id"], headers=H)
        hop, caught = stand.seen[0], stand.seen[-1]
        assert hop["path"].startswith("/hop/") and caught["path"].startswith("/catch/") and caught["host"].startswith("localhost")
        assert leaks(json.dumps(hop)) or kind == "basic"          # the layer's own host got it ...
        assert not leaks(json.dumps(caught))                       # ... the other host did not


def test_http_to_a_public_address_is_refused(client, stand):
    r = client.post("/api/layers", json={"type": "xyz", "name": "x", "url": "http://8.8.8.8/{z}/{x}/{y}.png", "auth": AUTHS["bearer"]}, headers=H)
    assert r.status_code == 400 and "https" in r.json()["detail"]
    assert client.post("/api/layers", json={"type": "xyz", "name": "x", "url": "https://8.8.8.8/{z}/{x}/{y}.png", "auth": AUTHS["bearer"]}, headers=H).status_code == 200


def test_names_are_checked(client, stand):
    url = "https://8.8.8.8/{z}/{x}/{y}.png"
    for auth in ({"kind": "header", "name": "Host", "value": "a"}, {"kind": "header", "name": "Cookie", "value": "a"}, {"kind": "header", "name": "Content-Length", "value": "1"},
                 {"kind": "header", "name": "X Bad", "value": "a"}, {"kind": "header", "name": "X-Key", "value": "a\r\nInjected: 1"}, {"kind": "query", "name": "a&b", "value": "x"},
                 {"kind": "basic", "user": "a:b", "password": "x"}, {"kind": "bearer", "token": "x" * 5000}, {"kind": "bearer"}, {"kind": "magic"}):
        r = client.post("/api/layers", json={"type": "xyz", "name": "x", "url": url, "auth": auth}, headers=H)
        assert r.status_code == 400, auth


def test_editing_keeps_it_and_removing_works(client, stand):
    client.stand_base = stand.base
    row = add(client, "basic", AUTHS["basic"]).json()
    r = client.patch("/api/layers/%s" % row["id"], json={"name": "Renamed", "auth": {"kind": "basic", "user": USER, "password": ""}}, headers=H)
    assert r.status_code == 200 and r.json()["auth"] == {"kind": "basic", "set": True, "user": USER, "plain_http": True} and not leaks(r.text)
    assert client.get("/api/layers/%s/4/1/2" % row["id"], headers=H).status_code == 200       # the password was kept
    client.patch("/api/layers/%s" % row["id"], json={"enabled": False}, headers=H)          # an edit that leaves sign-in alone
    assert client.get("/api/layers/%s/4/1/3" % row["id"], headers=H).status_code == 200
    assert client.patch("/api/layers/%s" % row["id"], json={"auth": {"kind": "bearer"}}, headers=H).status_code == 400   # a new kind needs its secret
    r = client.patch("/api/layers/%s" % row["id"], json={"auth": {"kind": "none"}}, headers=H)
    assert r.status_code == 200 and "auth" not in r.json()
    assert client.get("/api/layers/%s/4/2/3" % row["id"], headers=H).status_code == 404          # the server now refuses it
    db = sqlite3.connect(os.path.join(client.tmp, "meshfu.db"))
    stored = json.loads(db.execute("SELECT value FROM prefs WHERE key='layers'").fetchone()[0])
    db.close()
    assert "auth" not in next(r for r in stored if r["id"] == row["id"])
    log = json.dumps(client.get("/api/audit", headers=H).json())
    assert "map layer sign-in removed" in log and "map layer sign-in changed" in log
    no_secret_anywhere(client)


def test_a_key_written_in_the_address_is_taken_out(client, stand):
    client.stand_base = stand.base
    url = "%s/query/{z}/{x}/{y}.png?api_key=%s&style=a" % (stand.base, KEY)
    row = client.post("/api/layers", json={"type": "xyz", "name": "q", "url": url, "auth": AUTHS["query"]}, headers=H).json()
    assert row["url"].endswith("/query/{z}/{x}/{y}.png?style=a")
    assert client.get("/api/layers/%s/3/1/2" % row["id"], headers=H).status_code == 200
    assert stand.seen[-1]["path"].count("api_key=") == 1
    no_secret_anywhere(client)


def test_style_and_its_tiles_and_ahead(client, stand):
    client.stand_base = stand.base
    row = client.post("/api/layers", json={"type": "style", "name": "style", "url": stand.base + "/query/style.json", "auth": AUTHS["query"]}, headers=H)
    assert row.status_code == 200, row.text
    lid = row.json()["id"]
    assert not leaks(json.dumps(client.get("/api/layers/%s/style" % lid, headers=H).json()))
    r = client.get("/api/layers/%s/vt/0/1/0/0" % lid, headers=H)
    assert r.status_code == 200 and r.content == b"\x1a\x02vt"
    xyz = add(client, "header", AUTHS["header"], ahead=True).json()
    job = client.post("/api/layers/%s/ahead" % xyz["id"], json={"bounds": [-1, -1, 1, 1], "minzoom": 0, "maxzoom": 1}, headers=H).json()
    for _ in range(100):
        job = client.get("/api/layers/jobs/" + job["id"], headers=H).json()
        if job["state"] != "working":
            break
        time.sleep(0.1)
    assert job["state"] == "done" and job["failed"] == 0 and job["total"] == 5
    no_secret_anywhere(client)


def test_pmtiles_on_the_web(client, stand, tmp_path):
    pytest.importorskip("pmtiles")
    from pmtiles.writer import Writer
    from pmtiles.tile import zxy_to_tileid, TileType, Compression
    with open(tmp_path / "a.pmtiles", "wb") as fh:
        w = Writer(fh)
        w.write_tile(zxy_to_tileid(1, 1, 0), PNG)
        w.finalize({"tile_type": TileType.PNG, "tile_compression": Compression.NONE, "min_zoom": 1, "max_zoom": 1, "min_lon_e7": 0, "min_lat_e7": 0,
                    "max_lon_e7": 1800000000, "max_lat_e7": 850000000, "center_zoom": 1, "center_lon_e7": 0, "center_lat_e7": 0}, {})
    stand.archive = (tmp_path / "a.pmtiles").read_bytes()
    url = stand.base + "/bearer/a.pmtiles"
    assert client.post("/api/layers", json={"type": "pmtiles", "name": "p", "url": url}, headers=H).status_code == 400          # it needs the token
    row = client.post("/api/layers", json={"type": "pmtiles", "name": "p", "url": url, "auth": AUTHS["bearer"]}, headers=H)
    assert row.status_code == 200, row.text
    assert client.get("/api/layers/%s/1/1/0" % row.json()["id"], headers=H).content == PNG
    no_secret_anywhere(client)


def test_signed_helpers():
    s = L.Signed("query", "https://maps.example/t/{z}/{x}/{y}.png?a=1", name="key", secret="s e/cret")
    assert s.sign_url("https://maps.example/t/1/2/3.png?a=1&key=old") == "https://maps.example/t/1/2/3.png?a=1&key=s%20e%2Fcret"
    assert s.sign_url("https://other.example/t/1/2/3.png") == "https://other.example/t/1/2/3.png"
    assert not s.applies("http://maps.example/t") and not s.applies("https://maps.example:8443/t") and s.applies("https://MAPS.example:443/x")
    assert s.scrub("bad url https://x/?key=s%20e%2Fcret") == "bad url https://x/?key=…"


def test_plain_http_sign_in_stops_when_the_host_is_no_longer_private(monkeypatch):
    """A name on a private network when the sign-in was saved may point to the internet later: then nothing is sent."""
    from meshfu.services import layers as L
    s = L.Signed("bearer", "http://maps.lan/tiles/{z}/{x}/{y}.png", secret="tok")
    monkeypatch.setattr(L.netcheck, "is_local", lambda host: True)
    assert s.applies("http://maps.lan/tiles/1/2/3.png")
    monkeypatch.setattr(L.netcheck, "is_local", lambda host: False)
    assert not s.applies("http://maps.lan/tiles/1/2/3.png")
    q = L.Signed("query", "http://maps.lan/t/{z}/{x}/{y}.png", name="key", secret="abc")
    assert "abc" not in q.sign_url("http://maps.lan/t/1/2/3.png")
