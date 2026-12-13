"""A small HTTP server for the TAK devices' own door (services/tak_api.py): the web interface TAK apps call beside the
event stream, for files and the like ("Marti").

It is not MeshFu's web server and shares nothing with it: no sessions, no accounts, no page. It listens on a port of its
own with the TAK authority's server certificate and lets in only devices that hold a certificate issued here (or, as
the stream does on a trusted network, anyone, when TLS is off). HTTP itself is read by h11, the library MeshFu's own
web server uses; what is here is the loop around it: one request at a time on a connection, bodies written to a file
as they arrive and never held in memory, hard limits on sizes and on waiting.
"""
import asyncio, os, tempfile, time
from urllib.parse import parse_qs, unquote, urlsplit

import h11

HEAD_MOST = 16 * 1024                 # request line and headers
SMALL_BODY = 256 * 1024               # a body up to this is also given as bytes
WAIT_S, IDLE_S = 30, 75               # for the next bytes of a request; for the next request on a kept connection
CHUNK = 256 * 1024


class Request:
    def __init__(self, method, target, headers, peer, device):
        parts = urlsplit(target)
        self.method, self.path = method, unquote(parts.path)
        self.query = {k: v[-1] for k, v in parse_qs(parts.query, keep_blank_values=True).items()}
        self.headers = headers                                    # names in lower case
        self.peer, self.device = peer, device                     # device: the name on the certificate it showed, or ""
        self.body_path, self.size, self.body = None, 0, b""

    def header(self, name, default=""):
        return self.headers.get(name.lower(), default)


class Reply:
    """status, a body as bytes or as a file to send, and headers."""

    def __init__(self, status=200, body=b"", kind="text/plain; charset=utf-8", file=None, headers=None, start=0):
        self.status, self.body, self.kind, self.file, self.headers = status, body if isinstance(body, bytes) else str(body).encode("utf-8"), kind, file, dict(headers or {})
        self.start = max(0, int(start or 0))              # of a file: the byte to begin at (a download taken up again)


def _device_of(writer):
    """The common name on the certificate the device showed (the name its package was made for), or ""."""
    try:
        cert = writer.get_extra_info("ssl_object").getpeercert() or {}
        for rdn in cert.get("subject", ()):
            for key, value in rdn:
                if key == "commonName":
                    return str(value)[:60]
    except Exception:
        pass
    return ""


class Http:
    def __init__(self, handle, spool_dir, most_body=lambda req: SMALL_BODY, refused=lambda peercert: False):
        """handle(Request) -> Reply (may be a coroutine function). most_body(Request) -> the largest body that request
        may carry; a larger one is refused with 413 before it is read. refused(peercert): True for a certificate that
        is no longer let in (a revoked one): its connection is closed before anything is read."""
        self.handle, self.spool_dir, self.most_body, self.refused = handle, spool_dir, most_body, refused
        self.server = None

    async def start(self, host, port, ssl_context=None):
        os.makedirs(self.spool_dir, mode=0o700, exist_ok=True)
        for f in os.listdir(self.spool_dir):                      # what a stop in mid-upload left behind
            if f.startswith("up-"):
                try:
                    os.remove(os.path.join(self.spool_dir, f))
                except OSError:
                    pass
        self.server = await asyncio.start_server(self._conn, host, port, ssl=ssl_context)
        return self.server

    async def close(self):
        if self.server:
            self.server.close()
            self.server = None

    async def _conn(self, reader, writer):
        peer = "%s:%s" % (writer.get_extra_info("peername") or ("?", 0))[:2]
        device, conn = _device_of(writer), h11.Connection(h11.SERVER, max_incomplete_event_size=HEAD_MOST)
        try:
            ssl_object = writer.get_extra_info("ssl_object")
            if ssl_object is not None and self.refused(ssl_object.getpeercert()):
                return
            while True:
                again = await self._one(reader, writer, conn, peer, device)
                if not again:
                    break
                conn.start_next_cycle()
        except (asyncio.TimeoutError, ConnectionError, OSError, h11.ProtocolError):
            pass
        finally:
            try:
                writer.close()
            except Exception:
                pass

    async def _event(self, reader, conn, wait):
        while True:
            ev = conn.next_event()
            if ev is h11.NEED_DATA:
                conn.receive_data(await asyncio.wait_for(reader.read(65536), wait))
                continue
            return ev

    async def _send(self, writer, conn, event):
        data = conn.send(event)
        if data:
            writer.write(data)
            await asyncio.wait_for(writer.drain(), WAIT_S)

    async def _one(self, reader, writer, conn, peer, device):
        """One request and its answer. False when the connection is done."""
        try:
            ev = await self._event(reader, conn, IDLE_S)
        except h11.RemoteProtocolError:
            return await self._refuse(writer, conn, 400, "That is not a request this server reads.")
        if not isinstance(ev, h11.Request):
            return False                                          # closed, or nothing more came
        headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in ev.headers}
        req = Request(ev.method.decode("ascii", "replace").upper(), ev.target.decode("latin-1"), headers, peer, device)
        most = int(self.most_body(req) or 0)
        try:
            declared = int(headers.get("content-length") or 0)
        except ValueError:
            declared = 0
        if declared > most:
            return await self._refuse(writer, conn, 413, "That is larger than this server takes (%d MB at most)." % max(1, most // 1048576))
        if conn.they_are_waiting_for_100_continue:
            await self._send(writer, conn, h11.InformationalResponse(status_code=100, headers=[]))
        spool = None
        try:
            while True:
                try:
                    ev = await self._event(reader, conn, WAIT_S)
                except h11.RemoteProtocolError:
                    return await self._refuse(writer, conn, 400, "That is not a request this server reads.")
                if isinstance(ev, h11.Data):
                    if spool is None:
                        fd, req.body_path = tempfile.mkstemp(prefix="up-", dir=self.spool_dir)
                        spool = os.fdopen(fd, "wb")
                    req.size += len(ev.data)
                    if req.size > most:
                        return await self._refuse(writer, conn, 413, "That is larger than this server takes (%d MB at most)." % max(1, most // 1048576))
                    spool.write(ev.data)
                elif isinstance(ev, h11.EndOfMessage):
                    break
                else:
                    return False
            if spool is not None:
                spool.close()
                spool = None
                if req.size <= SMALL_BODY:
                    with open(req.body_path, "rb") as fh:
                        req.body = fh.read()
            try:
                reply = self.handle(req)
                if asyncio.iscoroutine(reply):
                    reply = await reply
            except Exception:
                reply = Reply(500, "This server could not do that.")
            return await self._answer(writer, conn, reply, req.method == "HEAD")
        finally:
            if spool is not None:
                spool.close()
            if req.body_path and os.path.exists(req.body_path):   # a handler that keeps the upload moves it away first
                try:
                    os.remove(req.body_path)
                except OSError:
                    pass

    async def _refuse(self, writer, conn, status, words):
        try:
            await self._send(writer, conn, h11.Response(status_code=status, headers=[("Content-Type", "text/plain; charset=utf-8"), ("Content-Length", str(len(words.encode()))), ("Connection", "close")]))
            await self._send(writer, conn, h11.Data(data=words.encode()))
            await self._send(writer, conn, h11.EndOfMessage())
        except (h11.ProtocolError, OSError, asyncio.TimeoutError):
            pass
        return False

    async def _answer(self, writer, conn, reply, head_only=False):
        size = max(0, os.path.getsize(reply.file) - reply.start) if reply.file else len(reply.body)
        headers = [("Content-Type", reply.kind), ("Content-Length", str(size)), ("Date", time.strftime("%a, %d %b %Y %H:%M:%S GMT", time.gmtime())), ("Server", "MeshFu")]
        headers += [(k, str(v)) for k, v in reply.headers.items()]
        await self._send(writer, conn, h11.Response(status_code=reply.status, headers=headers))
        if not head_only:
            if reply.file:
                with open(reply.file, "rb") as fh:
                    fh.seek(reply.start)
                    while True:
                        chunk = fh.read(CHUNK)
                        if not chunk:
                            break
                        await self._send(writer, conn, h11.Data(data=chunk))
            elif reply.body:
                await self._send(writer, conn, h11.Data(data=reply.body))
        await self._send(writer, conn, h11.EndOfMessage())
        return conn.our_state is h11.DONE and conn.their_state is h11.DONE
