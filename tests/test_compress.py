"""Smaller answers (api/compress.py): what is compressed, what is left alone, and the page's own files."""
import gzip, json, os

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response, StreamingResponse
from fastapi.testclient import TestClient

from meshfu.api.compress import NEVER, Compress, PageFiles, takes_gzip

BIG = [{"id": "!%08x" % i, "name": "Node %d" % i, "snr": 5.25} for i in range(400)]


def make(tmp_path=None):
    app = FastAPI()

    @app.middleware("http")                      # as in MeshFu: answers pass through such a layer and arrive in pieces
    async def through(request: Request, call_next):
        return await call_next(request)

    @app.get("/big")
    def big():
        return BIG

    @app.get("/small")
    def small():
        return {"ok": True}

    @app.get("/tile")
    def tile():
        return Response(b"\x89PNG" + b"\0" * 5000, media_type="image/png")

    @app.get("/packed")
    def packed():
        return Response(gzip.compress(b"x" * 5000), media_type="application/json", headers={"Content-Encoding": "gzip"})

    @app.get("/events")
    def events():
        return StreamingResponse(iter([b"data: 1\n\n" * 300]), media_type="text/event-stream")

    @app.get("/stream")
    def stream():
        return StreamingResponse(iter([b"line of text\n" * 200, b"more text\n" * 200, b"the end\n"]), media_type="text/plain")

    @app.get("/part")
    def part():
        return Response(b"y" * 4000, status_code=206, media_type="text/plain", headers={"Content-Range": "bytes 0-3999/9000"})

    @app.get("/nothing")
    def nothing():
        return Response(status_code=204)

    @app.get("/fixed")
    def fixed():
        return JSONResponse(BIG, headers={"Cache-Control": "no-transform"})

    if tmp_path is not None:
        app.mount("/assets", PageFiles(directory=str(tmp_path)), name="assets")
        app.mount("/sounds", PageFiles(directory=str(tmp_path), keep="public, max-age=86400"), name="sounds")
    app.add_middleware(Compress)
    return app


def test_text_goes_out_compressed_and_the_rest_as_it_is():
    c = TestClient(make())
    r = c.get("/big")
    assert r.headers["content-encoding"] == "gzip" and "accept-encoding" in r.headers["vary"].lower() and r.json() == BIG
    plain = len(json.dumps(BIG))
    assert int(r.headers["content-length"]) < plain / 4                       # its length is known, so it keeps one
    assert "content-encoding" not in c.get("/small").headers and c.get("/small").json() == {"ok": True}
    assert "content-encoding" not in c.get("/tile").headers and len(c.get("/tile").content) == 5004
    r = c.get("/packed")
    assert r.headers["content-encoding"] == "gzip" and r.content == b"x" * 5000   # compressed once, not twice
    assert "content-encoding" not in c.get("/events").headers
    r = c.get("/stream")
    assert r.headers["content-encoding"] == "gzip" and "content-length" not in r.headers and r.text.endswith("the end\n") and r.text.count("line of text") == 200
    assert "content-encoding" not in c.get("/part").headers and c.get("/part").status_code == 206
    assert c.get("/nothing").status_code == 204
    assert "content-encoding" not in c.get("/fixed").headers
    r = c.get("/big", headers={"Accept-Encoding": "identity"})                  # a client that does not take it gets it plain
    assert "content-encoding" not in r.headers and r.json() == BIG
    assert "content-encoding" not in c.get("/big", headers={"Range": "bytes=0-99"}).headers
    assert c.head("/big").status_code in (200, 405)


def test_what_a_browser_says_it_takes():
    assert takes_gzip({"accept-encoding": "gzip, deflate, br"}) and takes_gzip({"accept-encoding": "br;q=1.0, gzip;q=0.8"}) and takes_gzip({"accept-encoding": "*"})
    assert not takes_gzip({"accept-encoding": "identity"}) and not takes_gzip({"accept-encoding": "gzip;q=0, br"}) and not takes_gzip({})


def test_the_pages_own_files(tmp_path):
    script = ("export const words = " + json.dumps(["sentence %d" % i for i in range(3000)])).encode()
    (tmp_path / "index-D5uQdbeM.js").write_bytes(script)
    (tmp_path / "ring.ogg").write_bytes(b"OggS" + os.urandom(4000))
    (tmp_path / "tiny-AbCd1234.css").write_bytes(b"a{b:c}")
    app = make(tmp_path)
    c = TestClient(app)
    r = c.get("/assets/index-D5uQdbeM.js")
    assert r.headers["cache-control"] == NEVER and r.headers["content-encoding"] == "gzip" and r.content == script
    assert int(r.headers["content-length"]) < len(script) / 3 and r.headers["etag"].startswith("W/")
    files = next(m.app for m in app.routes if getattr(m, "name", "") == "assets")
    assert len(files._packed) == 1
    again = c.get("/assets/index-D5uQdbeM.js")
    assert again.content == script and len(files._packed) == 1                  # the kept copy, not compressed again
    assert c.get("/assets/index-D5uQdbeM.js", headers={"If-None-Match": r.headers["etag"]}).status_code == 304
    plain = c.get("/assets/index-D5uQdbeM.js", headers={"Accept-Encoding": "identity"})
    assert "content-encoding" not in plain.headers and plain.content == script and plain.headers["cache-control"] == NEVER
    part = c.get("/assets/index-D5uQdbeM.js", headers={"Range": "bytes=0-9"})
    assert part.status_code == 206 and part.content == script[:10] and "content-encoding" not in part.headers
    tiny = c.get("/assets/tiny-AbCd1234.css")
    assert "content-encoding" not in tiny.headers and tiny.headers["cache-control"] == NEVER
    sound = c.get("/sounds/ring.ogg")                                           # no fingerprint in its name: kept a day, as it is
    assert sound.headers["cache-control"] == "public, max-age=86400" and "content-encoding" not in sound.headers
    assert "cache-control" not in c.get("/assets/ring.ogg").headers
    assert c.get("/assets/none.js").status_code == 404
    (tmp_path / "index-D5uQdbeM.js").write_bytes(script + b"// changed")
    os.utime(tmp_path / "index-D5uQdbeM.js", (1, 1))
    assert c.get("/assets/index-D5uQdbeM.js").content == script + b"// changed" and len(files._packed) == 1
