"""Carrying messages between two private channels, usually one on each network, so people on either can talk.

Rules, all enforced here and not left to the page:

- Only private channels. An open channel (a public one, a default key, a MeshCore hashtag channel) is never an end
  of a bridge. Each end is remembered by a fingerprint of its key, not by its slot, and is checked against the
  radio again before every message: if the channel was removed, re-keyed or opened up, nothing is carried.
- Only what a radio received is carried, never what this server sent, and never a message that already carries
  the bridge mark. So a message cannot go round in a loop, even with two servers bridging the same channels.
- Airtime is scarce: each direction of a bridge carries a set number of messages a minute and drops the rest, and
  every send also passes the radio's own airtime gate.

A carried message reads "»MT Alice: the words": the mark, the network it came from, the sender."""
import asyncio, time
from collections import deque

from ..drivers.base import RadioError

MARK = "»"
MACHINE = __import__("re").compile(r"^MF[A-Z]\d+ ")   # a line one MeshFu plugin wrote for another server's plugin to read (TAK over the mesh: "MFT1 ...")
ENDS = ("a", "b")


def clip(text, limit):
    """Cut to at most `limit` bytes of UTF-8 without splitting a character."""
    raw = text.encode("utf-8")
    if len(raw) <= limit:
        return text
    return raw[:max(0, limit - 3)].decode("utf-8", "ignore") + "…"


def wanted(m):
    """Only a channel message a radio received, and not one that was carried over a bridge before."""
    if not m or m.get("direction") != "rx" or m.get("peer") is not None or m.get("channel") is None:
        return False
    text = (m.get("text") or "").strip()
    return bool(text) and not text.startswith(MARK) and not MACHINE.match(text)


class Bridges:
    def __init__(self, store, radios):
        self.store, self.radios = store, radios
        self.stats, self._sent, self._tasks, self._loop_ref = {}, {}, set(), None
        radios.hub.listeners.append(self._on_event)

    def _say(self):
        """Tell the open pages, from the server's loop: update and remove run in a worker thread."""
        loop = self._loop_ref
        if loop is not None and loop.is_running():
            try:
                same = asyncio.get_running_loop() is loop
            except RuntimeError:
                same = False
            if not same:
                loop.call_soon_threadsafe(self.radios.hub.publish, None, "bridges", None)
                return
        self.radios.hub.publish(None, "bridges", None)

    def _on_event(self, radio_id, kind, data):
        if self._loop_ref is None:
            try:
                self._loop_ref = asyncio.get_running_loop()      # events come from the server's loop
            except RuntimeError:
                pass
        if kind == "message" and wanted(data):
            t = asyncio.get_running_loop().create_task(self.carry(radio_id, data))
            self._tasks.add(t)
            t.add_done_callback(self._tasks.discard)

    # ---- setting bridges up
    async def _end(self, spec):
        rid, index = str(spec.get("radio") or ""), spec.get("index")
        p = self.radios.proc(rid)
        ch = next((c for c in await self.radios.channels_fresh(rid) if c["index"] == index), None)
        if ch is None:
            raise RadioError("No channel in that slot on %s." % rid)
        if not ch["private"]:
            raise RadioError("\"%s\" is an open channel. Only private channels can be bridged. An open channel is never relayed to another network."
                             % (ch["name"] or "channel %s" % index))
        tag = "".join(c for c in str(spec.get("tag") or p.about.get("mark") or rid[:2].upper()) if c.isalnum())[:6]
        if not tag:
            raise RadioError("A network tag must be 1 to 6 letters or digits.")
        return {"radio": rid, "index": ch["index"], "name": ch["name"], "fp": ch["fp"], "tag": tag, "send": 0 if spec.get("send") is False else 1}

    @staticmethod
    def _rate(n):
        try:
            n = int(n)
        except (TypeError, ValueError):
            n = 0
        if not 1 <= n <= 30:
            raise RadioError("Messages per minute must be a number from 1 to 30.")
        return n

    async def add(self, a, b, name="", per_minute=6):
        a, b = await self._end(a or {}), await self._end(b or {})
        if (a["radio"], a["fp"]) == (b["radio"], b["fp"]):
            raise RadioError("Both ends are the same channel.")
        for row in self.store._all("SELECT * FROM bridges"):
            if {(row["a_radio"], row["a_fp"]), (row["b_radio"], row["b_fp"])} == {(a["radio"], a["fp"]), (b["radio"], b["fp"])}:
                raise RadioError("Those two channels are already bridged.")
        if not (a["send"] or b["send"]):
            raise RadioError("A bridge must relay in at least one direction.")
        cols, vals = ["name", "enabled", "per_minute", "created"], [str(name or "").strip()[:40], 1, self._rate(per_minute), time.time()]
        for side, end in (("a", a), ("b", b)):
            for k in ("radio", "index", "name", "fp", "tag", "send"):
                cols.append("%s_%s" % (side, k))
                vals.append(end[k])
        bid = self.store._run("INSERT INTO bridges (%s) VALUES (%s)" % (", ".join(cols), ", ".join("?" for _ in cols)), vals).lastrowid
        self._loop_ref = asyncio.get_running_loop()
        self._say()
        return self.one(bid)

    def update(self, bid, body):
        row = self.store._one("SELECT * FROM bridges WHERE id=?", (bid,))
        if row is None:
            raise RadioError("That bridge no longer exists.")
        sets = {}
        if "enabled" in body:
            sets["enabled"] = 1 if body["enabled"] else 0
        if "per_minute" in body:
            sets["per_minute"] = self._rate(body["per_minute"])
        if "name" in body:
            sets["name"] = str(body["name"] or "").strip()[:40]
        for side in ENDS:
            if side + "_send" in body:
                sets[side + "_send"] = 1 if body[side + "_send"] else 0
        if not (sets.get("a_send", row["a_send"]) or sets.get("b_send", row["b_send"])):
            raise RadioError("A bridge must relay in at least one direction. Disable it instead.")
        for k, v in sets.items():
            self.store._run("UPDATE bridges SET %s=? WHERE id=?" % k, (v, bid))
        self._say()
        return self.one(bid)

    def remove(self, bid):
        self.store._run("DELETE FROM bridges WHERE id=?", (bid,))
        self.stats.pop(bid, None)
        self._say()

    def _find(self, rows, fp):
        ch = next((c for c in rows if fp and c["fp"] == fp), None)
        if ch is None:
            return None, "the channel with that key is no longer on the radio"
        if not ch["private"]:
            return None, "the channel is now open"
        return ch, None

    def _view(self, row):
        out = {"id": row["id"], "name": row["name"] or "", "enabled": bool(row["enabled"]), "per_minute": row["per_minute"], "ends": []}
        for side in ENDS:
            rid = row[side + "_radio"]
            ch, problem = self._find(self.radios.channels(rid), row[side + "_fp"])
            p = self.radios.host.get(rid)
            if problem is None and (p is None or p.status["state"] != "connected"):
                problem = "the radio is not connected"
            out["ends"].append({"side": side, "radio": rid, "index": ch["index"] if ch else row[side + "_index"], "name": ch["name"] if ch else row[side + "_name"],
                                "fp": row[side + "_fp"], "tag": row[side + "_tag"], "send": bool(row[side + "_send"]), "problem": problem})
        out.update(self.stats.get(row["id"], {"carried": 0, "dropped": 0, "note": "", "t": None}))
        return out

    def list(self):
        return [self._view(r) for r in self.store._all("SELECT * FROM bridges ORDER BY id")]

    def one(self, bid):
        row = self.store._one("SELECT * FROM bridges WHERE id=?", (bid,))
        return self._view(row) if row else None

    # ---- carrying
    def _note(self, bid, note, carried=0, dropped=0):
        s = self.stats.setdefault(bid, {"carried": 0, "dropped": 0, "note": "", "t": None})
        s["carried"] += carried
        s["dropped"] += dropped
        s["note"], s["t"] = note, time.time()
        self.radios.hub.publish(None, "bridge", dict(s, id=bid))

    def _allowed(self, bid, side, per_minute):
        now = time.time()
        times = self._sent.setdefault((bid, side), deque())
        while times and now - times[0] > 60:
            times.popleft()
        if len(times) >= per_minute:
            return False
        times.append(now)
        return True

    async def carry(self, rid, m):
        """Carry one received channel message over every bridge it belongs to. Returns the messages sent."""
        rows = self.store._all("SELECT * FROM bridges WHERE enabled=1 AND (a_radio=? OR b_radio=?)", (rid, rid)) if wanted(m) else []
        if not rows:
            return []
        src_ch = next((c for c in self.radios.channels(rid) if c["index"] == m["channel"]), None)
        if src_ch is None or not src_ch["private"]:
            return []
        node = self.store.node(rid, m["from_id"]) if m.get("from_id") else None
        who = (node or {}).get("nickname") or (node or {}).get("long_name") or m.get("from_name") or (m.get("from_id") or "?")[:9]
        out = []
        for row in rows:
            for src, dst in (("a", "b"), ("b", "a")):
                if row[src + "_radio"] != rid or row[src + "_fp"] != src_ch["fp"] or not row[dst + "_send"]:
                    continue
                dst_rid = row[dst + "_radio"]
                try:
                    dst_ch, problem = self._find(await self.radios.channels_fresh(dst_rid), row[dst + "_fp"])
                    if dst_ch is None:
                        raise RadioError("On %s %s." % (dst_rid, problem))
                    if not self._allowed(row["id"], dst, row["per_minute"]):
                        self._note(row["id"], "rate limited: more than %d messages per minute" % row["per_minute"], dropped=1)
                        continue
                    limit = self.radios.text_room(dst_rid, 140)          # room left for the call sign send_text may add
                    text = clip("%s%s %s: %s" % (MARK, row[src + "_tag"], who, m["text"].strip()), limit)
                    out.append(await self.radios.send_text(dst_rid, text, channel=dst_ch["index"], relay="%s|%s" % (rid, who), automatic=True))
                    self._note(row["id"], "relayed a message from %s" % who, carried=1)
                except RadioError as e:
                    self._note(row["id"], "not relayed: %s" % (str(e)[:120] or "error"), dropped=1)
        return out
