"""Smaller answers. Text that a browser asks for (JSON, the page's own scripts and styles) is sent gzip-compressed when
the browser says it takes that, and the page's own files, whose names carry a fingerprint of their content, are
compressed once, kept, and marked as never changing so a browser does not ask for them again.

Only kinds of content on the list below are compressed: map tiles, pictures, sound, archives and downloads are
compressed already or are read in parts, and are passed on as they are. An answer to a request for part of a file,
one that is compressed already, and a stream of events are left alone too."""
import asyncio, os, re, zlib

from fastapi.staticfiles import StaticFiles
from starlette.datastructures import Headers, MutableHeaders
from starlette.responses import FileResponse, Response

TYPES = frozenset((
    "application/json", "application/geo+json", "application/manifest+json", "application/javascript", "application/xml",
    "application/gpx+xml", "application/vnd.google-earth.kml+xml", "application/yaml", "application/x-yaml", "application/x-ndjson",
    "image/svg+xml", "text/css", "text/csv", "text/html", "text/javascript", "text/markdown", "text/plain", "text/xml", "text/yaml"))
SMALLEST = 1024                 # below this the saving is not worth the work
LEVEL = 5                       # for answers made on the spot: close to the best size at a fraction of the time
IN_A_THREAD = 64 * 1024         # bigger bodies are compressed off the event loop
NEVER = "public, max-age=31536000, immutable"
FINGERPRINT = re.compile(r"-[A-Za-z0-9_-]{8}\.[a-z0-9]+$")     # index-D5uQdbeM.js: the build names a file after its content


def takes_gzip(headers):
    for part in headers.get("accept-encoding", "").split(","):
        name, _, q = part.strip().partition(";")
        if name.strip().lower() in ("gzip", "*"):
            return q.strip().replace(" ", "") not in ("q=0", "q=0.0", "q=0.00", "q=0.000")
    return False


def kind_of(headers):
    return headers.get("content-type", "").partition(";")[0].strip().lower()


def gz(body, level=9):
    c = zlib.compressobj(level, zlib.DEFLATED, 16 + zlib.MAX_WBITS)
    return c.compress(body) + c.flush()


class Compress:
    """Around the whole app (pure ASGI, so streamed answers stay streamed). An answer whose length is known is
    compressed whole and keeps a length; one without (a true stream) is compressed piece by piece."""
    WHOLE_UP_TO = 8 * 1024 * 1024      # a longer one is not gathered in memory first

    def __init__(self, app, smallest=SMALLEST, level=LEVEL):
        self.app, self.smallest, self.level = app, smallest, level

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        asked = Headers(scope=scope)
        if not takes_gzip(asked) or "range" in asked:
            return await self.app(scope, receive, send)
        start, packer, passing, whole, begun = None, None, False, None, False

        def mark(length=None):
            h = MutableHeaders(raw=start["headers"])
            h["Content-Encoding"] = "gzip"
            h.add_vary_header("Accept-Encoding")
            etag = h.get("etag")
            if etag and not etag.startswith("W/"):
                h["ETag"] = "W/" + etag               # the same content in another form
            if length is None:
                del h["Content-Length"]
            else:
                h["Content-Length"] = str(length)

        async def out(message):
            nonlocal start, packer, passing, whole, begun
            kind = message["type"]
            if passing:
                return await send(message)
            if kind == "http.response.start":
                message.setdefault("headers", [])
                h = Headers(raw=message["headers"])
                length = h.get("content-length")
                if (message["status"] in (204, 206, 304) or "content-encoding" in h or "content-range" in h or kind_of(h) not in TYPES
                        or "no-transform" in h.get("cache-control", "") or (length is not None and length.isdigit() and int(length) < self.smallest)):
                    passing = True
                    return await send(message)
                start = message                  # held back until the body says how to go on
                if length is not None and length.isdigit() and int(length) <= self.WHOLE_UP_TO:
                    whole = []
                return
            if kind != "http.response.body" or start is None:
                if start is not None and not begun:          # a file sent by its path, or anything else: as it is
                    await send(start)
                    passing = True
                return await send(message)
            body, more = message.get("body", b""), message.get("more_body", False)
            if whole is not None:                # its length is known: gathered, compressed in one piece
                whole.append(body)
                if more:
                    return
                body = b"".join(whole)
                if len(body) < self.smallest:
                    passing = True
                    await send(start)
                    return await send({"type": "http.response.body", "body": body, "more_body": False})
                packed = await asyncio.to_thread(gz, body, self.level) if len(body) >= IN_A_THREAD else gz(body, self.level)
                mark(len(packed))
                begun = True
                await send(start)
                return await send({"type": "http.response.body", "body": packed, "more_body": False})
            if packer is None:
                if not more and len(body) < self.smallest:
                    passing = True
                    await send(start)
                    return await send(message)
                packer = zlib.compressobj(self.level, zlib.DEFLATED, 16 + zlib.MAX_WBITS)
                mark()
                begun = True
                await send(start)
            packed = packer.compress(body) + (packer.flush(zlib.Z_SYNC_FLUSH) if more else packer.flush())
            await send({"type": "http.response.body", "body": packed, "more_body": more})

        await self.app(scope, receive, out)


class PageFiles(StaticFiles):
    """The page's own files. One whose name carries the fingerprint of its content can be kept by a browser for good:
    a new build gives a new name. Scripts, styles and data among them are compressed once, as small as gzip makes
    them, and the compressed copy is kept in memory for the next browser."""
    PACKED = (".js", ".mjs", ".css", ".json", ".svg", ".html", ".map", ".txt", ".webmanifest")
    MOST = 48 * 1024 * 1024        # of compressed copies kept

    def __init__(self, *args, keep="", **kw):
        super().__init__(*args, **kw)
        self.keep = keep           # Cache-Control for files without a fingerprint in their name
        self._packed, self._held, self._making = {}, 0, {}

    async def get_response(self, path, scope):
        response = await super().get_response(path, scope)
        if response.status_code not in (200, 304):
            return response
        named = FINGERPRINT.search(os.path.basename(path)) is not None
        if named:
            response.headers["Cache-Control"] = NEVER
        elif self.keep:
            response.headers["Cache-Control"] = self.keep
        asked = Headers(scope=scope)
        if (response.status_code != 200 or not isinstance(response, FileResponse) or scope["method"] != "GET" or "range" in asked
                or not takes_gzip(asked) or not str(response.path).endswith(self.PACKED)):
            return response
        stat = response.stat_result or os.stat(response.path)
        if stat.st_size < SMALLEST:
            return response
        packed = await self._pack(str(response.path), stat)
        if packed is None:
            return response
        headers = {k: v for k, v in response.headers.items() if k.lower() not in ("content-length", "accept-ranges", "etag")}
        headers["Content-Encoding"] = "gzip"
        headers["Vary"] = "Accept-Encoding"
        if response.headers.get("etag"):
            headers["ETag"] = "W/" + response.headers["etag"]
        return Response(packed, media_type=response.media_type, headers=headers)

    async def _pack(self, path, stat):
        key = (path, stat.st_mtime_ns, stat.st_size)
        if key in self._packed:
            return self._packed[key]
        if key not in self._making:              # two browsers asking at once wait for the same work
            self._making[key] = asyncio.ensure_future(asyncio.to_thread(self._read_packed, path))
        try:
            packed = await self._making[key]
        except OSError:
            packed = None
        finally:
            self._making.pop(key, None)
        if packed is not None and key not in self._packed:
            for old in [k for k in self._packed if k[0] == path]:     # the file changed: its old copy goes
                self._held -= len(self._packed.pop(old))
            if self._held + len(packed) <= self.MOST:
                self._packed[key] = packed
                self._held += len(packed)
        return packed

    @staticmethod
    def _read_packed(path):
        with open(path, "rb") as f:
            return gz(f.read())
