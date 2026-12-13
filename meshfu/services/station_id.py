"""Station identification for radios used under an amateur licence, and a log of what each of them sent.

Switched on per radio, with the operator's call sign (off for every radio to begin with). Then MeshFu identifies
what it sends on that radio in one of two ways:

  each     the call sign at the end of every message ("... de W1AW"); anything else MeshFu sends there (a file, a
           waypoint) is followed by a short identification as below
  timer    a short identification ("de W1AW") of its own, on the channel or to the node last sent to: before ten
           minutes have passed since the first unidentified transmission, and when sending has stopped for a while
           (the end of the communication)

This follows the common rule (in the United States, 47 CFR 97.119: the call sign at the end of each communication and
at least every ten minutes during it). Only what MeshFu sends is identified: packets the radio sends by itself (its
position, telemetry, node details) follow the radio's own settings. Nothing is sent while MeshFu is dark.

The log keeps, for each radio with identification on, every message MeshFu sent there and every other packet it
recorded as sent: time, call sign, channel or node, and the text. It is kept for 400 days.
"""
import asyncio, csv, io, re, time

EVERY_S = 9 * 60 + 30        # an identification before ten minutes have passed (half a minute to spare)
END_S = 3 * 60               # no sending for this long: the communication has ended
KEEP_DAYS = 400
HOW = ("each", "timer")
# an amateur call sign: an optional prefix for operating abroad (KH6/), a prefix of one to three characters, a digit,
# a suffix ending in a letter; an optional /P, /M, /QRP or -7 after it
CALL = re.compile(r"^(?:[A-Z0-9]{1,4}/)?[A-Z0-9]{1,3}[0-9][A-Z0-9]{0,3}[A-Z](?:[/-][A-Z0-9]{1,4})?$")
LABEL = "station identification"


class StationIdError(Exception):
    pass


def clean_call(text):
    call = str(text or "").strip().upper()
    if not CALL.match(call) or len(call) > 14:
        raise StationIdError("That is not an amateur call sign (such as W1AW, VE3ABC or W1AW/P).")
    return call


class StationId:
    def __init__(self, store, radios):
        self.store, self.radios = store, radios
        self._pending = {}            # radio -> {"first": t, "last": t, "to": (channel, peer)}: sent, not yet identified
        self._task = None
        store._run("CREATE TABLE IF NOT EXISTS station_log (id INTEGER PRIMARY KEY AUTOINCREMENT, radio_id TEXT, t REAL, call TEXT, kind TEXT, "
                   "channel INTEGER, peer TEXT, text TEXT, packet_id TEXT, message_id INTEGER UNIQUE)")
        store._run("CREATE INDEX IF NOT EXISTS station_log_radio ON station_log (radio_id, t)")
        radios.hub.listeners.append(self._on_event)

    # ---- settings
    def all(self):
        return self.store.pref("station_id") or {}

    def get(self, radio_id):
        c = dict({"on": False, "call": "", "how": "each"}, **(self.all().get(radio_id) or {}))
        c.pop("since", None)
        p = self._pending.get(radio_id)
        c["waiting"] = bool(p)
        c["last_id"] = (self.store._one("SELECT MAX(t) AS t FROM station_log WHERE radio_id=? AND kind=?", (radio_id, "identification")) or {}).get("t")
        return c

    def set(self, radio_id, body):
        c = dict({"on": False, "call": "", "how": "each"}, **(self.all().get(radio_id) or {}))
        if "call" in body:
            c["call"] = clean_call(body["call"]) if str(body.get("call") or "").strip() else ""
        if body.get("how") in HOW:
            c["how"] = body["how"]
        if "on" in body:
            if body["on"] and not c["on"]:
                c["since"] = time.time()                  # what was sent before is not this station's to log
            c["on"] = bool(body["on"])
        if c["on"] and not c["call"]:
            raise StationIdError("Enter your call sign first.")
        every = self.all()
        every[radio_id] = {k: c[k] for k in ("on", "call", "how", "since") if k in c}
        self.store.set_pref("station_id", every)
        if not c["on"]:
            self._pending.pop(radio_id, None)
        return self.get(radio_id)

    def _conf(self, radio_id):
        c = self.all().get(radio_id) or {}
        return c if c.get("on") and c.get("call") else None

    # ---- in a message
    def text(self, radio_id, text):
        """The text as it goes out: with " de <call>" at the end when the radio identifies each message (unless the
        call sign already ends it)."""
        c = self._conf(radio_id)
        if not c or c.get("how") != "each":
            return text
        tail = "de " + c["call"]
        body = str(text or "").rstrip()
        if body.upper().endswith(c["call"]):
            return body
        return (body + " " + tail) if body else tail

    # ---- what was sent
    def _on_event(self, radio_id, kind, data):
        if not radio_id or not isinstance(data, dict):
            return
        c = self._conf(radio_id)
        if not c:
            return
        if (data.get("t") or time.time()) < c.get("since", 0):
            return
        if kind == "message" and data.get("direction") == "tx":
            ack = data.get("ack") or ""
            if ack.startswith("waiting") or (ack.startswith("failed") and not data.get("packet_id")):
                return                                   # kept back, or never left the radio
            ident = data.get("relay") == LABEL
            added = self.store._run("INSERT OR IGNORE INTO station_log (radio_id, t, call, kind, channel, peer, text, packet_id, message_id) VALUES (?,?,?,?,?,?,?,?,?)",
                                    (radio_id, data.get("t") or time.time(), c["call"], "identification" if ident else "message", data.get("channel"),
                                     data.get("peer"), data.get("text"), data.get("packet_id"), data.get("id"))).rowcount
            if not added:
                return                                   # a later word on a message already counted (delivered, gave up): nothing new went out
            if ident:
                self._pending.pop(radio_id, None)
            elif c["how"] == "timer" or not (data.get("text") or "").rstrip().upper().endswith(c["call"]):
                self._sent(radio_id, data.get("channel"), data.get("peer"))
        elif kind == "packet" and data.get("dir") == "tx" and data.get("kind") not in ("text", "file"):
            self.store._run("INSERT INTO station_log (radio_id, t, call, kind, channel, peer, text, packet_id) VALUES (?,?,?,?,?,?,?,?)",
                            (radio_id, data.get("t") or time.time(), c["call"], str(data.get("kind") or "packet")[:20], data.get("channel"),
                             None if data.get("dst") in (None, "^all") else data.get("dst"), None, data.get("packet_id")))
            self._sent(radio_id, data.get("channel"), None if data.get("dst") in (None, "^all") else data.get("dst"))

    def _sent(self, radio_id, channel, peer):
        now = time.time()
        p = self._pending.setdefault(radio_id, {"first": now})
        p["last"], p["to"] = now, (channel or 0, peer)

    # ---- the identification of its own
    def start(self):
        self._task = asyncio.get_running_loop().create_task(self._loop())

    async def close(self):
        if self._task:
            self._task.cancel()

    async def _loop(self):
        while True:
            await asyncio.sleep(15)
            try:
                await self.tick()
            except Exception:
                pass

    def due(self, now=None):
        """The radios that should identify now: [(radio, channel, peer)]."""
        now = now or time.time()
        out = []
        for rid, p in list(self._pending.items()):
            if not self._conf(rid):
                self._pending.pop(rid, None)
                continue
            if now - p["first"] >= EVERY_S or now - p["last"] >= END_S:
                out.append((rid,) + tuple(p["to"]))
        return out

    async def tick(self, now=None):
        sent = []
        for rid, channel, peer in self.due(now):
            c = self._conf(rid)
            try:
                await self.radios.send_text(rid, "de " + c["call"], channel=channel, peer=peer, relay=LABEL, automatic=True, identified=True)
                sent.append(rid)
            except Exception:
                p = self._pending.get(rid)
                if p:
                    p["last"] = time.time()               # try again a little later (radio off, dark, over its limit)
        return sent

    # ---- the log
    def log(self, radio_id, days=30, limit=2000):
        self.store._run("DELETE FROM station_log WHERE t<?", (time.time() - KEEP_DAYS * 86400,))
        return self.store._all("SELECT id, radio_id, t, call, kind, channel, peer, text, packet_id FROM station_log WHERE radio_id=? AND t>=? ORDER BY t DESC LIMIT ?",
                               (radio_id, time.time() - max(1, min(KEEP_DAYS, int(days))) * 86400, max(1, min(20000, int(limit)))))

    def csv(self, radio_id, days=KEEP_DAYS):
        out = io.StringIO()
        w = csv.writer(out)
        w.writerow(["time_utc", "call_sign", "radio", "what", "channel", "to_node", "text", "packet_id"])
        for r in reversed(self.log(radio_id, days, 20000)):
            w.writerow([time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(r["t"])), r["call"], r["radio_id"], r["kind"],
                        "" if r["channel"] is None else r["channel"], r["peer"] or "", r["text"] or "", r["packet_id"] or ""])
        return out.getvalue()
