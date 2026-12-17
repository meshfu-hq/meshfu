"""Where events go: to the open pages (each a queue) and to the services that listen (bridges, web hooks)."""
import asyncio, json, time


class Hub:
    redact = None

    def __init__(self):
        self.clients = set()
        self.listeners = []         # fn(radio_id, kind, data); must not block
        self.loop = None            # the server's event loop, once it runs

    def publish(self, radio_id, kind, data):
        for fn in self.listeners:
            try:
                fn(radio_id, kind, data)
            except Exception:
                pass                # one listener's fault must not stop the others or the pages
        if kind == "message" and isinstance(data, dict) and "account" in data:      # which account wrote it is for the server's services only
            data = {k: v for k, v in data.items() if k != "account"}
        if self.redact is not None:     # what the open pages may not see right now (core/lock.py: a message's words while locked)
            data = self.redact(kind, data)
        msg = json.dumps({"radio": radio_id, "kind": kind, "data": data, "t": time.time()}, default=str)
        # the pages' queues belong to the event loop: from any other thread (a route in the thread pool, a driver's
        # reader) the message is handed to the loop, never put into a queue from outside (that can leave the loop
        # asleep with work waiting, and corrupt the queue)
        loop = self.loop
        if loop is not None and not loop.is_closed():
            try:
                here = asyncio.get_running_loop()
            except RuntimeError:
                here = None
            if here is not loop:
                try:
                    loop.call_soon_threadsafe(self._to_pages, msg)
                except RuntimeError:
                    pass            # the loop closed meanwhile: the server is stopping
                return
        self._to_pages(msg)

    def _to_pages(self, msg):
        for q in list(self.clients):
            try:
                q.put_nowait(msg)
            except asyncio.QueueFull:   # a page that falls behind is dropped; it reconnects and reads the state again
                self.clients.discard(q)
                q.dropped = True
