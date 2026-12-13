"""A cap on the size of what a client sends. FastAPI reads and parses a request's whole body before a route's sign-in
check runs, so without this anyone who can reach the server could make it hold and parse a body of any size. Every
request with a body under /api/ (and Loom's pages) may send GENERAL bytes at most; the few routes that take files
have their own, larger caps (each route still checks its own exact limit), and a plugin's routes take more only from
a signed-in account. Refused by its Content-Length before anything is read, or as soon as a streamed body passes the
cap: 413."""
import json, re

from starlette.datastructures import Headers
from starlette.exceptions import HTTPException

GENERAL = 8 * 1024 * 1024        # the largest JSON the page sends is a contact file (4 MB at most) or a 512 KB file as base64
WATCHED = ("/api/", "/loom/")


def words(n):
    return "%g GB" % (n / 1024 ** 3) if n >= 1024 ** 3 else "%g MB" % round(n / 1024 ** 2, 1)


class TooLarge(HTTPException):
    def __init__(self, limit):
        super().__init__(413, "The request is too large (%s at most)." % words(limit))


class BodyLimit:
    """Pure ASGI, outside the other middleware. limits: [(regex on the path, bytes)]; more(scope): a larger cap for this
    request or None, asked only when a body passes GENERAL on a path with no limit of its own."""

    def __init__(self, app, limits=(), more=None, general=GENERAL):
        self.app, self.limits, self.more, self.general = app, [(re.compile(p), n) for p, n in limits], more, general

    def own(self, path):
        return next((n for p, n in self.limits if p.fullmatch(path)), None)

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["method"] in ("GET", "HEAD", "OPTIONS") or not scope["path"].startswith(WATCHED):
            return await self.app(scope, receive, send)
        path, asked = scope["path"], [False]
        limit = self.own(path) or self.general

        def grow(n):                                  # past the general cap: may this request send more?
            nonlocal limit
            if not asked[0] and self.own(path) is None and self.more:
                asked[0] = True
                limit = max(limit, self.more(scope) or 0)
            return n <= limit

        length = Headers(scope=scope).get("content-length", "")
        if length.isdigit() and int(length) > limit and not grow(int(length)):
            return await self.refuse(send, limit)
        seen, started, refused = 0, [False], [False]

        async def counted():
            nonlocal seen
            msg = await receive()
            if msg["type"] == "http.request":
                seen += len(msg.get("body") or b"")
                if seen > limit and not grow(seen):
                    if not started[0]:            # answered here: the middleware in between may turn the error into another answer
                        refused[0] = True
                        await self.refuse(send, limit)
                    raise TooLarge(limit)
            return msg

        async def sending(msg):
            if refused[0]:
                return
            if msg["type"] == "http.response.start":
                started[0] = True
            await send(msg)
        try:
            await self.app(scope, counted, sending)
        except Exception:
            if not refused[0]:
                raise

    @staticmethod
    async def refuse(send, limit):
        body = json.dumps({"detail": TooLarge(limit).detail}).encode()
        await send({"type": "http.response.start", "status": 413, "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode()),
                                                                              (b"connection", b"close")]})
        await send({"type": "http.response.body", "body": body})
