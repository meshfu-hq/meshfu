"""Voice bridges: one conversation across networks. Push-to-talk on a Meshtastic channel, a Reticulum voice room
joined in Loom, and an analog radio on a sound card join the way text bridges join channels (services/bridges.py).

What travels:
- voice to voice: sound heard at one end is sent from the other, as it comes, one person at a time. Between the
  ends it is 16-bit sound at 8 kHz: each radio's own driver turns it into what its network carries (Meshtastic:
  Codec2 1300; Loom: whatever its call settles on; analog: sound on the sound card), so it is transcoded here.
- text to an analog radio: a text message on the other end's channel is spoken there (text to speech, in the
  analog radio's driver), when the bridge is set to speak them.
- nothing from voice to a text-only channel: MeshFu has no speech-to-text engine of its own.

Rules, all enforced here and not left to the page:
- Only an administrator sets one up, and a new bridge starts switched off.
- Mesh ends are private channels only (as text bridges), checked again before each transmission. A Reticulum voice
  room is an end only while it is locked with a password. An open channel is never an end.
- An analog radio transmits under a license: it is an end only with station identification switched on for it, with
  the operator's call sign (services/station_id.py), and only after its administrator has confirmed in the radio's
  own settings that the radio and its frequency are theirs to use (its driver refuses otherwise).
- One person at a time: while someone at one end is talking, what comes from the other end is dropped.
- No loops: what a radio hears while MeshFu is sending into it (and for a moment after) is never carried. Voice has
  no room for a mark as text does, so two servers bridging the same two channels could pass a transmission back
  and forth: every transmission is cut at a set length and each direction has a set number of seconds a minute.
- Nothing is sent while MeshFu is dark.
"""
import array, asyncio, base64, math, time
from collections import deque

from ..drivers.base import RadioError
from .bridges import clip, wanted

RATE = 8000
GAP = 1.2                  # seconds of quiet that end a transmission
ECHO = 1.5                 # seconds after MeshFu stops sending into a radio during which what it hears is not carried
ENDS = ("a", "b")
VOICE = ("ptt", "room", "analog")
COLS = ("radio", "channel", "kind", "ref", "name", "send")
LICENSE = ("%s transmits under a license. Enable station identification for it, with your call sign (the radio's "
           "Radio tab), before it can be used.")


def kind_of(about):
    """What a radio can be in a voice bridge: ptt (push-to-talk on a channel), room (a Loom voice room), analog (a
    radio on a sound card, under a license), text (text only) or None (it cannot send)."""
    ex, caps = set(about.get("extras") or ()), set(about.get("capabilities") or ())
    if "receive_only" in caps:
        return None
    if {"ptt_begin", "ptt_audio", "ptt_end"} <= ex:
        return "analog" if "licensed" in caps else "ptt"
    if {"rooms_talk", "loom_endpoint", "rooms_status"} <= ex:
        return "room"
    return "text"


# ---- sound
def level(pcm):
    """How loud a piece of 16-bit sound is: its RMS, 0 to 32767."""
    a = array.array("h")
    a.frombytes(pcm[: len(pcm) // 2 * 2])
    return math.sqrt(sum(v * v for v in a) / len(a)) if a else 0.0


def down6(pcm):
    """48 kHz to 8 kHz: the average of each six samples (enough for speech after a call's own filtering)."""
    a = array.array("h")
    a.frombytes(pcm[: len(pcm) // 12 * 12])
    return array.array("h", (sum(a[i:i + 6]) // 6 for i in range(0, len(a), 6))).tobytes()


def up6(pcm):
    """8 kHz to 48 kHz: straight lines between the samples."""
    a = array.array("h")
    a.frombytes(pcm[: len(pcm) // 2 * 2])
    out = array.array("h")
    for i, v in enumerate(a):
        w = a[i + 1] if i + 1 < len(a) else v
        out.extend(v + (w - v) * k // 6 for k in range(6))
    return out.tobytes()


class RoomLink:
    """The sound of a Reticulum radio's Loom voice room: a WebSocket to Loom's Voice plugin (16-bit PCM at 48 kHz both
    ways, as the page's own calls use). What the room says, gated by loudness, comes out as 8 kHz pieces."""
    GATE, HANG, PIECE = 400.0, 0.8, 2560 * 2

    def __init__(self, rid, endpoint, heard):
        self.rid, self.endpoint, self.heard = rid, endpoint, heard
        self.ws, self.task, self.buf, self.open_until, self.error = None, None, b"", 0.0, ""

    def start(self):
        if self.task is None:
            self.task = asyncio.get_running_loop().create_task(self._run())

    async def stop(self):
        if self.task:
            self.task.cancel()
            self.task = None
        self.ws = None

    async def _run(self):
        from websockets.asyncio.client import connect
        import urllib.parse
        wait = 2
        while True:
            try:
                ep = await self.endpoint(self.rid)
                url = ep["url"].replace("http", "ws", 1) + "/api/plugins/voice/audio?" + urllib.parse.urlencode({"token": ep["token"]})
                async with connect(url, max_size=1024 * 1024) as ws:
                    self.ws, self.error, wait = ws, "", 2
                    async for m in ws:
                        if isinstance(m, bytes):
                            self.take(down6(m))
            except asyncio.CancelledError:
                raise
            except Exception as e:
                self.error = str(e)[:120] or e.__class__.__name__
            self.ws = None
            await asyncio.sleep(wait)
            wait = min(60, wait * 2)

    def take(self, pcm8):
        """Sound from the room at 8 kHz: passed on in pieces of a third of a second while someone is talking."""
        self.buf += pcm8
        while len(self.buf) >= self.PIECE:
            piece, self.buf = self.buf[:self.PIECE], self.buf[self.PIECE:]
            now = time.time()
            if level(piece) >= self.GATE:
                self.open_until = now + self.HANG
            if now < self.open_until:
                self.heard(self.rid, piece)

    async def send(self, pcm8):
        if self.ws is None:
            raise RadioError("Not connected to the voice room's sound yet%s." % (": " + self.error if self.error else ""))
        await self.ws.send(up6(pcm8))


class VoiceBridges:
    def __init__(self, store, radios, licensed=lambda rid: False, loom=None):
        self.store, self.radios, self.licensed, self.loom = store, radios, licensed, loom
        cols = ", ".join("%s_%s %s" % (s, c, "INTEGER" if c in ("channel", "send") else "TEXT") for s in ENDS for c in COLS)
        store._run("CREATE TABLE IF NOT EXISTS voice_bridges (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, enabled INTEGER, "
                   "max_s INTEGER, per_minute_s INTEGER, speak INTEGER, created REAL, %s)" % cols)
        self.stats, self.floor, self._queues, self._workers, self._links = {}, {}, {}, {}, {}
        self._used, self._tx_until, self._tasks, self._watch = {}, {}, set(), None
        radios.hub.listeners.append(self._on_event)

    # ---- setting up
    def _proc(self, rid):
        p = self.radios.host.get(rid)
        if p is None:
            raise RadioError("Radio not found.")
        return p

    async def _end(self, spec):
        if not isinstance(spec, dict):
            raise RadioError("Each end of a voice bridge is {radio, channel or peer}.")
        rid = str((spec or {}).get("radio") or "")
        p = self._proc(rid)
        kind = kind_of(p.about or {})
        send = 0 if (spec or {}).get("send") is False else 1
        if kind is None:
            raise RadioError("%s only receives." % rid)
        if kind in ("ptt", "text"):
            index = (spec or {}).get("channel")
            ch = next((c for c in await self.radios.channels_fresh(rid) if c["index"] == index), None)
            if ch is None:
                raise RadioError("No channel in that slot on %s." % rid)
            if not ch["private"]:
                raise RadioError("\"%s\" is an open channel. Only private channels can be bridged." % (ch["name"] or "channel %s" % index))
            return {"radio": rid, "channel": ch["index"], "kind": kind, "ref": ch["fp"], "name": ch["name"] or "", "send": send}
        if kind == "room":
            room = await self._room(rid, p)
            return {"radio": rid, "channel": None, "kind": kind, "ref": room["ref"], "name": room["name"], "send": send}
        if send:                                      # it will transmit: under its license, with identification on
            if not self.licensed(rid):
                raise RadioError(LICENSE % rid)
            chk = await p.call("ptt_check")
            if not (chk or {}).get("ok"):
                raise RadioError((chk or {}).get("why") or "This radio cannot transmit now.")
        ch = (self.radios.channels(rid) or [{}])[0]
        return {"radio": rid, "channel": 0, "kind": kind, "ref": "analog", "name": ch.get("name") or "", "send": send}

    async def _room(self, rid, p):
        st = await p.call("rooms_status") or {}
        if not st.get("available", True):
            raise RadioError(st.get("why") or "Voice rooms are not available on %s." % rid)
        room = next((r for r in st.get("rooms") or [] if r.get("id") == st.get("room")), None)
        if not st.get("server") or room is None:
            raise RadioError("%s is not in a voice room. Join one in Loom's Voice rooms first." % rid)
        if not room.get("locked"):
            raise RadioError("The voice room \"%s\" has no password, so anyone on its server could hear it. Only a room locked "
                             "with a password can be bridged." % (room.get("name") or room["id"]))
        return {"ref": "%s:%s" % (st["server"], room["id"]), "name": room.get("name") or str(room["id"])}

    @staticmethod
    def _limits(max_s, per_minute_s):
        try:
            max_s, per_minute_s = int(max_s), int(per_minute_s)
        except (TypeError, ValueError):
            raise RadioError("The limits are whole numbers of seconds.")
        if not 5 <= max_s <= 120:
            raise RadioError("The longest transmission must be 5 to 120 seconds.")
        if not 10 <= per_minute_s <= 60:
            raise RadioError("Seconds of voice per minute must be 10 to 60.")
        return max_s, per_minute_s

    async def add(self, a, b, name="", max_s=30, per_minute_s=40, speak=False):
        a, b = await self._end(a), await self._end(b)
        if (a["radio"], a["ref"]) == (b["radio"], b["ref"]):
            raise RadioError("Both ends are the same.")
        kinds = {a["kind"], b["kind"]}
        if not kinds & set(VOICE):
            raise RadioError("Neither end carries voice. Use a text bridge (Bridges, above) for two text channels.")
        for e, o in ((a, b), (b, a)):
            if e["kind"] == "text":
                if o["kind"] != "analog":
                    raise RadioError("A text-only channel can only be joined to an analog radio, whose end speaks its messages.")
                o["send"], e["send"] = 1, 0               # text one way only: MeshFu has no speech-to-text
        if not (a["send"] or b["send"]):
            raise RadioError("A bridge must carry in at least one direction.")
        for row in self.store._all("SELECT * FROM voice_bridges"):
            if {(row["a_radio"], row["a_ref"]), (row["b_radio"], row["b_ref"])} == {(a["radio"], a["ref"]), (b["radio"], b["ref"])}:
                raise RadioError("Those two are already joined.")
        max_s, per_minute_s = self._limits(max_s, per_minute_s)
        cols = ["name", "enabled", "max_s", "per_minute_s", "speak", "created"]
        vals = [str(name or "").strip()[:40], 0, max_s, per_minute_s, 1 if speak and "analog" in kinds else 0, time.time()]
        for side, end in (("a", a), ("b", b)):
            for k in COLS:
                cols.append("%s_%s" % (side, k))
                vals.append(end[k])
        bid = self.store._run("INSERT INTO voice_bridges (%s) VALUES (%s)" % (", ".join(cols), ", ".join("?" for _ in cols)), vals).lastrowid
        self._changed()
        return self.one(bid)

    async def update(self, bid, body):
        row = self._row(bid)
        sets = {}
        if "name" in body:
            sets["name"] = str(body["name"] or "").strip()[:40]
        if "max_s" in body or "per_minute_s" in body:
            sets["max_s"], sets["per_minute_s"] = self._limits(body.get("max_s", row["max_s"]), body.get("per_minute_s", row["per_minute_s"]))
        if "speak" in body:
            sets["speak"] = 1 if body["speak"] and "analog" in (row["a_kind"], row["b_kind"]) else 0
        for side in ENDS:
            if side + "_send" in body:
                if body[side + "_send"] and row[side + "_kind"] == "text":
                    raise RadioError("Voice cannot be carried to a text-only channel: MeshFu has no speech-to-text.")
                sets[side + "_send"] = 1 if body[side + "_send"] else 0
        if not (sets.get("a_send", row["a_send"]) or sets.get("b_send", row["b_send"])):
            raise RadioError("A bridge must carry in at least one direction. Disable it instead.")
        if "enabled" in body:
            if body["enabled"]:
                for side in ENDS:                        # switched on: each end is checked as it is now
                    problem = await self._problem(row, side)
                    if problem:
                        raise RadioError("%s: %s" % (row[side + "_radio"], problem))
            sets["enabled"] = 1 if body["enabled"] else 0
        for k, v in sets.items():
            self.store._run("UPDATE voice_bridges SET %s=? WHERE id=?" % k, (v, bid))
        if sets.get("enabled") == 0:
            await self._finish(bid, "switched off")
        self._changed()
        return self.one(bid)

    async def remove(self, bid):
        await self._finish(bid, "removed")
        self.store._run("DELETE FROM voice_bridges WHERE id=?", (bid,))
        self.stats.pop(bid, None)
        self._changed()

    def _row(self, bid):
        row = self.store._one("SELECT * FROM voice_bridges WHERE id=?", (bid,))
        if row is None:
            raise RadioError("That voice bridge no longer exists.")
        return row

    def _changed(self):
        self.radios.hub.publish(None, "voice_bridges", None)
        if self._watch is not None:
            self._sync_links()

    def _view(self, row):
        out = {k: row[k] for k in ("id", "max_s", "per_minute_s")}
        out.update(name=row["name"] or "", enabled=bool(row["enabled"]), speak=bool(row["speak"]), ends=[])
        for side in ENDS:
            out["ends"].append({"side": side, "radio": row[side + "_radio"], "channel": row[side + "_channel"], "kind": row[side + "_kind"],
                                "name": row[side + "_name"] or "", "send": bool(row[side + "_send"]), "problem": self._quick_problem(row, side)})
        out.update(self.stats.get(row["id"], {"carried": 0, "dropped": 0, "seconds": 0.0, "note": "", "t": None}))
        f = self.floor.get(row["id"])
        out["talking"] = {"side": f["side"], "who": f["who"]} if f else None
        return out

    def list(self):
        return [self._view(r) for r in self.store._all("SELECT * FROM voice_bridges ORDER BY id")]

    def one(self, bid):
        row = self.store._one("SELECT * FROM voice_bridges WHERE id=?", (bid,))
        return self._view(row) if row else None

    # ---- what stands in the way
    def _quick_problem(self, row, side):
        """From what is known without asking a radio: for the list."""
        rid, kind = row[side + "_radio"], row[side + "_kind"]
        p = self.radios.host.get(rid)
        if p is None:
            return "the radio was removed"
        if p.status.get("state") != "connected":
            return "the radio is not connected"
        if kind in ("ptt", "text"):
            ch = next((c for c in self.radios.channels(rid) if c.get("fp") == row[side + "_ref"]), None)
            if ch is None:
                return "the channel with that key is no longer on the radio"
            if not ch.get("private"):
                return "the channel is now open"
        if kind == "analog" and row[side + "_send"] and not self.licensed(rid):
            return "station identification is off for this radio"
        if kind == "room":
            link = self._links.get(rid)
            if link is not None and link.error:
                return "the voice room's sound: " + link.error
        return None

    async def _problem(self, row, side):
        """Everything, asking the radio where needed: before each transmission starts."""
        problem = self._quick_problem(row, side)
        if problem:
            return problem
        rid, kind = row[side + "_radio"], row[side + "_kind"]
        try:
            if kind == "room":
                if (await self._room(rid, self._proc(rid)))["ref"] != row[side + "_ref"]:
                    return "the radio is in another voice room now"
            elif kind == "analog" and row[side + "_send"]:     # it transmits: its driver says whether it may
                chk = await self._proc(rid).call("ptt_check")
                if not (chk or {}).get("ok"):
                    return (chk or {}).get("why") or "it cannot transmit now"
        except RadioError as e:
            return str(e)[:160] or "error"
        return None

    def _note(self, bid, note, carried=0, dropped=0, seconds=0.0):
        s = self.stats.setdefault(bid, {"carried": 0, "dropped": 0, "seconds": 0.0, "note": "", "t": None})
        s["carried"] += carried
        s["dropped"] += dropped
        s["seconds"] = round(s["seconds"] + seconds, 1)
        s["note"], s["t"] = note, time.time()
        self.radios.hub.publish(None, "voice_bridge", dict(s, id=bid))

    # ---- what is heard
    def _on_event(self, rid, kind, data):
        if not rid or not isinstance(data, dict):
            return
        if kind == "ptt" and data.get("pcm") and not data.get("error"):
            try:
                pcm = base64.b64decode(data["pcm"])
            except (ValueError, TypeError):
                return
            self.heard(rid, pcm, channel=int(data.get("channel") or 0), who=str(data.get("from") or "?"))
        elif kind == "message" and wanted(data):
            self._text(rid, data)

    def _rows_with(self, rid, channel, kinds):
        out = []
        for row in self.store._all("SELECT * FROM voice_bridges WHERE enabled=1 AND (a_radio=? OR b_radio=?)", (rid, rid)):
            for side in ENDS:
                if row[side + "_radio"] == rid and row[side + "_kind"] in kinds and (row[side + "_kind"] == "room" or row[side + "_channel"] == channel):
                    out.append((row, side))
        return out

    def heard(self, rid, pcm, channel=None, who="room"):
        """Sound heard by a radio (16-bit, 8 kHz): queued for every bridge it belongs to, in order."""
        if not pcm or time.time() < self._tx_until.get(rid, 0):
            return                                    # what a radio hears while we send into it is never carried
        for row, side in self._rows_with(rid, channel, VOICE):
            other = "b" if side == "a" else "a"
            if row[other + "_send"] and row[other + "_kind"] in VOICE:
                try:
                    self._queue(row["id"]).put_nowait((side, who, pcm))
                except asyncio.QueueFull:                # the other end cannot keep up: this piece is lost, the bridge goes on
                    pass

    def _queue(self, bid):
        q = self._queues.get(bid)
        if q is None:
            q = self._queues[bid] = asyncio.Queue(maxsize=200)
        w = self._workers.get(bid)
        if w is None or w.done():
            self._workers[bid] = asyncio.get_running_loop().create_task(self._work(bid, q))
        return q

    async def _work(self, bid, q):
        while True:
            side, who, pcm = await q.get()
            try:
                await self._carry(bid, side, who, pcm)
            except Exception as e:                    # one bad piece must not stop the bridge
                self._note(bid, "not relayed: %s" % (str(e)[:120] or e.__class__.__name__), dropped=1)
                await self._finish(bid, None)

    def _seconds_used(self, bid, side, now):
        used = self._used.setdefault((bid, side), deque())
        while used and now - used[0][0] > 60:
            used.popleft()
        return sum(s for _, s in used)

    async def _carry(self, bid, side, who, pcm):
        row = self.store._one("SELECT * FROM voice_bridges WHERE id=?", (bid,))
        if row is None or not row["enabled"]:
            return
        dst = "b" if side == "a" else "a"
        now = time.time()
        f = self.floor.get(bid)
        if f and now - f["last"] >= GAP:
            await self._finish(bid, None)
            f = None
        if f and (f["side"], f["who"]) != (side, who):
            if not f.get("told"):                     # said once for a transmission, not for each piece of sound
                f["told"] = True
                self._note(bid, "someone else talked at the same time and was not carried", dropped=1)
            return
        if f is None:
            if self.radios.is_dark():
                self._note(bid, "not relayed: MeshFu is dark", dropped=1)
                return
            for s in ENDS:
                problem = await self._problem(row, s)
                if problem:
                    self._note(bid, "not relayed: %s: %s" % (row[s + "_radio"], problem), dropped=1)
                    return
            if self._seconds_used(bid, dst, now) >= row["per_minute_s"]:
                self._note(bid, "not relayed: more than %d seconds of voice in a minute" % row["per_minute_s"], dropped=1)
                return
            f = self.floor[bid] = {"side": side, "who": who, "dst": dst, "start": now, "last": now, "seconds": 0.0, "cut": False,
                                   "session": await self._begin(row, dst)}
        f["last"] = now
        if f["cut"]:
            return                                    # over the longest transmission: the rest of it is not carried
        await self._audio(row, dst, f, pcm)
        secs = len(pcm) / (2.0 * RATE)
        f["seconds"] += secs
        self._used.setdefault((bid, dst), deque()).append((now, secs))
        self._tx_until[row[dst + "_radio"]] = time.time() + ECHO
        if f["seconds"] >= row["max_s"]:
            f["cut"] = True
            await self._end_tx(row, f)
            self._note(bid, "cut at %d seconds, the longest transmission" % row["max_s"])
        elif self._seconds_used(bid, dst, now) >= row["per_minute_s"]:
            f["cut"] = True
            await self._end_tx(row, f)
            self._note(bid, "cut: more than %d seconds of voice in a minute" % row["per_minute_s"])

    async def _begin(self, row, dst):
        rid, kind = row[dst + "_radio"], row[dst + "_kind"]
        p = self._proc(rid)
        if kind == "room":
            link = self._link(rid)
            if link.ws is None:
                raise RadioError("not connected to the voice room's sound yet")
            await p.call("rooms_talk", down=True)
            return ""
        r = await p.call("ptt_begin", channel=row[dst + "_channel"] or 0)
        return (r or {}).get("session") or ""

    async def _audio(self, row, dst, f, pcm):
        rid, kind = row[dst + "_radio"], row[dst + "_kind"]
        if kind == "room":
            await self._link(rid).send(pcm)
        else:
            await self._proc(rid).call("ptt_audio", pcm=base64.b64encode(pcm).decode(), session=f["session"])

    async def _end_tx(self, row, f):
        if f.get("ended"):
            return
        f["ended"] = True
        rid, kind = row[f["dst"] + "_radio"], row[f["dst"] + "_kind"]
        try:
            p = self._proc(rid)
            if kind == "room":
                await p.call("rooms_talk", down=False)
            else:
                await p.call("ptt_end", session=f["session"])
        except RadioError:
            pass
        self._tx_until[rid] = time.time() + ECHO

    async def _finish(self, bid, note):
        """A transmission over: the radio told, the floor free."""
        f = self.floor.pop(bid, None)
        if f is None:
            return
        row = self.store._one("SELECT * FROM voice_bridges WHERE id=?", (bid,))
        if row is not None:
            await self._end_tx(row, f)
            self._note(bid, note or "relayed %.0f s from %s" % (f["seconds"], f["who"]), carried=1, seconds=f["seconds"])

    # ---- text to an analog radio's speech
    def _text(self, rid, m):
        for row, side in self._rows_with(rid, m["channel"], ("ptt", "text")):
            other = "b" if side == "a" else "a"
            if row["speak"] and row[other + "_send"] and row[other + "_kind"] == "analog":
                t = asyncio.get_running_loop().create_task(self._speak(row, side, m))
                self._tasks.add(t)
                t.add_done_callback(self._tasks.discard)

    async def _speak(self, row, side, m):
        other = "b" if side == "a" else "a"
        for s in ENDS:
            problem = await self._problem(row, s)
            if problem:
                self._note(row["id"], "not spoken: %s: %s" % (row[s + "_radio"], problem), dropped=1)
                return
        node = self.store.node(m["radio_id"] if m.get("radio_id") else row[side + "_radio"], m["from_id"]) if m.get("from_id") else None
        who = (node or {}).get("nickname") or (node or {}).get("long_name") or m.get("from_name") or (m.get("from_id") or "someone")[:9]
        try:
            await self.radios.send_text(row[other + "_radio"], clip("Message from %s: %s" % (who, m["text"].strip()), 400), channel=0,
                                        relay="voice bridge|%s" % who, automatic=True)
            self._note(row["id"], "spoke a message from %s" % who, carried=1)
        except RadioError as e:
            self._note(row["id"], "not spoken: %s" % (str(e)[:120] or "error"), dropped=1)

    # ---- the voice rooms' sound, and the watch that ends quiet transmissions
    def _link(self, rid):
        link = self._links.get(rid)
        if link is None:
            if self.loom is None:
                raise RadioError("Voice rooms are not available on this server.")
            link = self._links[rid] = RoomLink(rid, self.loom, lambda r, pcm: self.heard(r, pcm, who="room"))
            link.start()
        return link

    def _sync_links(self):
        want = {row[s + "_radio"] for row in self.store._all("SELECT * FROM voice_bridges WHERE enabled=1") for s in ENDS if row[s + "_kind"] == "room"}
        for rid in list(self._links):
            if rid not in want:
                link = self._links.pop(rid)
                t = asyncio.get_running_loop().create_task(link.stop())
                self._tasks.add(t)
                t.add_done_callback(self._tasks.discard)
        for rid in want:
            try:
                self._link(rid)
            except RadioError:
                pass

    def start(self):
        self._watch = asyncio.get_running_loop().create_task(self._watcher())
        self._sync_links()

    async def _watcher(self):
        while True:
            await asyncio.sleep(0.3)
            await self.tick()

    async def tick(self, now=None):
        now = now or time.time()
        for bid, f in list(self.floor.items()):
            if now - f["last"] >= GAP:
                await self._finish(bid, None)

    async def close(self):
        for bid in list(self.floor):
            await self._finish(bid, "MeshFu stopped")
        for t in [self._watch, *self._workers.values()]:
            if t:
                t.cancel()
        for link in self._links.values():
            await link.stop()
