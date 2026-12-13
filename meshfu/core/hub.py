"""Where events go: to the open pages (each a queue) and to the services that listen (bridges, web hooks)."""
import asyncio, json, time


class Hub:
    redact = None

    def __init__(self):
        self.clients = set()
        self.listeners = []         # fn(radio_id, kind, data); must not block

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
        for q in list(self.clients):
            try:
                q.put_nowait(msg)
            except asyncio.QueueFull:   # a page that falls behind is dropped; it reconnects and reads the state again
                self.clients.discard(q)
                q.dropped = True
