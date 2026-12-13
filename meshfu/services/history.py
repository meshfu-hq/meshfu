"""Message history: how much is kept of each conversation, searching what is kept, how a message traveled, export.

  levels    for each contact (a person, or a node no person is linked to) and for each channel or room, one of:
              none   no history: messages go once the window below has passed
              dates  contact dates only: when you were in touch, and on which network, without what was said
              full   the whole conversation
            A person's level covers every node of theirs; a node's own level counts only while it belongs to no person
            with a level; otherwise the defaults for contacts and for channels apply. A new install keeps no history
            (both defaults "none"). An install that already held messages when levels arrived keeps them in full until
            an administrator chooses otherwise (store step: the defaults are written as "full" there), so nothing is
            lost by an upgrade.
  window    every message is kept in full for a while after it arrives, so it can be read: 24 hours unless an
            administrator sets 1 to 168. After that only what the level allows stays.
  lowering  a lower level applies at once to what was already kept. preview() says what would go, for the warning.
  packets   when a message goes, the raw bytes of the packet it came in go too (they hold its words); the packet's
            routing details stay in the packet log, which is capped and rolls over by itself.
  search    words, person, channel, network, dates and route, through everything kept.
  travel    everything known about how one message got here (or went out): the sender and where it was, which of
            this server's radios heard it and how well, the nodes it came through, how busy the channel was, delivery.
  export    a zip with one CSV per conversation, channel or room (with the travel details of each message) and the
            contact dates, or the same as JSON. Contacts are exported by the people routes (CSV and vCard).

Nothing here transmits."""
import asyncio, csv, io, json, logging, math, re, time, zipfile

from ..core.radios import NO_KEY

LEVELS = ("none", "dates", "full")
RANK = {"none": 0, "dates": 1, "full": 2}
SCOPES = ("person", "peer", "channel", "default")
KEEP_HOURS, KEEP_MIN, KEEP_MAX = 24, 1, 168
FIRST_S, EVERY_S = 120, 600                     # the first tidy two minutes after start, then every ten minutes
SAME_MESH = {"meshtastic": ("meshtastic", "meshtastic-mqtt"), "meshtastic-mqtt": ("meshtastic", "meshtastic-mqtt")}
BUSY_KEYS = ("channelUtilization", "airUtilTx", "channel_utilization", "air_util_tx")

log = logging.getLogger("meshfu.history")


def conv_key(channel=None, peer=None):
    """How contact_days names a conversation: p:<node id> for a direct one, c:<slot> for a channel."""
    return "p:" + str(peer) if peer is not None else "c:%d" % int(channel or 0)


def split_key(key):
    return (None, key[2:]) if key.startswith("p:") else (int(key[2:]), None)


def _where(channel, peer, alias=""):
    a = alias + "." if alias else ""
    if peer is not None:
        return "%sradio_id=? AND %speer=?" % (a, a), [peer]
    return "%sradio_id=? AND %speer IS NULL AND %schannel=?" % (a, a, a), [int(channel or 0)]


def _km(a, b):
    if not a or not b or a.get("lat") is None or b.get("lat") is None:
        return None
    p1, p2 = math.radians(a["lat"]), math.radians(b["lat"])
    dp, dl = p2 - p1, math.radians(b["lon"] - a["lon"])
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return round(6371.0088 * 2 * math.asin(min(1, math.sqrt(h))), 2)


def _day(t):
    return time.strftime("%Y-%m-%d", time.localtime(t))


def _cell(v):
    """No formulas in a spreadsheet: text that a spreadsheet would run starts with a quote mark."""
    return ("'" + v) if isinstance(v, str) and v[:1] in ("=", "+", "-", "@", "\t", "\r") else v


def _ack(v):
    """A message's delivery mark from a file. One that was still waiting for the other node's key comes back as given up:
    core/radios.py would otherwise send it again (a "waiting" mark means "send when the key arrives")."""
    v = _text(v, 200)
    return NO_KEY if v and v.startswith("waiting") else v


def _text(v, most):
    """A value from a file as text of a sensible length, or None."""
    return None if v is None else str(v)[:most]


def _iso(t):
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(t)) if t else ""


def _safe_name(s):
    s = re.sub(r"[^\w .,()!#+@-]+", "_", str(s or "")).strip(" ._")
    return s[:80] or "conversation"


class History:
    def __init__(self, store, publish=lambda radio_id, kind, data: None, me_of=lambda radio_id: None, here=lambda: None,
                 about_of=lambda radio_id: {}, channel_title=lambda radio_id, channel: ""):
        self.store, self.publish = store, publish
        self.me_of, self.here, self.about_of, self.channel_title = me_of, here, about_of, channel_title
        self._task = self._loop = None

    def _say(self, radio_id, kind, data):
        """Announce to the open pages, from the server's loop even when the work ran in a worker thread."""
        loop = self._loop
        if loop is not None and loop.is_running():
            try:
                same = asyncio.get_running_loop() is loop
            except RuntimeError:
                same = False
            if not same:
                loop.call_soon_threadsafe(self.publish, radio_id, kind, data)
                return
        self.publish(radio_id, kind, data)

    # ---- settings
    def keep_hours(self):
        try:
            return max(KEEP_MIN, min(KEEP_MAX, int(self.store.pref("history.keep_hours") or KEEP_HOURS)))
        except (TypeError, ValueError):
            return KEEP_HOURS

    def set_keep_hours(self, hours):
        try:
            h = int(float(hours))
        except (TypeError, ValueError):
            raise ValueError("Enter a number of hours from %d to %d." % (KEEP_MIN, KEEP_MAX))
        if not KEEP_MIN <= h <= KEEP_MAX:
            raise ValueError("Enter a number of hours from %d to %d." % (KEEP_MIN, KEEP_MAX))
        self.store.set_pref("history.keep_hours", h)
        return h

    def levels(self):
        """Every level that was set: {(scope, radio_id, key): level}."""
        return {(r["scope"], r["radio_id"], r["key"]): r["level"] for r in self.store._all("SELECT scope, radio_id, key, level FROM history_levels")}

    @staticmethod
    def defaults(levels):
        return {"contacts": levels.get(("default", "", "contacts"), "none"), "channels": levels.get(("default", "", "channels"), "none")}

    def _people_of(self):
        """{(radio_id, node_id): person_id} for every node that belongs to a person."""
        return {(r["radio_id"], r["node_id"]): r["person_id"] for r in self.store._all("SELECT radio_id, node_id, person_id FROM nodes WHERE person_id IS NOT NULL")}

    def resolve(self, radio_id, channel=None, peer=None, levels=None, people=None):
        """The level that applies to one conversation: (level, source, person_id); source is "person", "own" or "default"."""
        lv = self.levels() if levels is None else levels
        if peer is not None:
            pid = (self._people_of() if people is None else people).get((radio_id, peer))
            if pid is not None and lv.get(("person", "", str(pid))):
                return lv[("person", "", str(pid))], "person", pid
            if lv.get(("peer", radio_id, peer)):
                return lv[("peer", radio_id, peer)], "own", pid
            return self.defaults(lv)["contacts"], "default", pid
        if lv.get(("channel", radio_id, str(int(channel or 0)))):
            return lv[("channel", radio_id, str(int(channel or 0)))], "own", None
        return self.defaults(lv)["channels"], "default", None

    def _all_convs(self):
        """Every conversation something is kept of: {(radio_id, channel, peer)} (channel None for a direct one)."""
        out = {(r["radio_id"], r["channel"], r["peer"]) for r in self.store._all(
            "SELECT DISTINCT radio_id, CASE WHEN peer IS NULL THEN channel END AS channel, peer FROM messages")}
        for r in self.store._all("SELECT DISTINCT radio_id, conv FROM contact_days"):
            ch, peer = split_key(r["conv"])
            out.add((r["radio_id"], ch, peer))
        return out

    def _affected(self, scope, radio_id, key):
        if scope == "peer":
            return {(radio_id, None, key)}
        if scope == "channel":
            return {(radio_id, int(key), None)}
        if scope == "person":
            return {(r["radio_id"], None, r["node_id"]) for r in self.store._all("SELECT radio_id, node_id FROM nodes WHERE person_id=?", (int(key),))}
        return self._all_convs()

    # ---- what goes
    def _thin(self, radio_id, channel, peer, level, cutoff, dry_run, out):
        """Bring one conversation down to its level: messages older than cutoff go (as contact dates at "dates");
        at "none" the contact dates go as well."""
        if level == "full":
            return
        where, args = _where(channel, peer)
        rows = self.store._all("SELECT id, t, direction, packet FROM messages WHERE %s AND t<?" % where, [radio_id] + args + [cutoff])
        key = conv_key(channel, peer)
        if level == "none":
            n = self.store._one("SELECT COUNT(*) AS n FROM contact_days WHERE radio_id=? AND conv=?", (radio_id, key))["n"]
            if n:
                out["days"] += n
                if not dry_run:
                    self.store._run("DELETE FROM contact_days WHERE radio_id=? AND conv=?", (radio_id, key))
        if not rows:
            return
        out["messages"] += len(rows)
        if level == "dates":
            out["dated"] += len(rows)
        out["radios"].add(radio_id)
        if dry_run:
            return
        with self.store.tx() as db:
            if level == "dates":
                days = {}
                for r in rows:
                    d = days.setdefault(_day(r["t"]), {"first": r["t"], "last": r["t"], "sent": 0, "received": 0})
                    d["first"], d["last"] = min(d["first"], r["t"]), max(d["last"], r["t"])
                    d["sent" if r["direction"] == "tx" else "received"] = 1
                for day, d in days.items():
                    db.execute("INSERT INTO contact_days (radio_id, conv, day, first, last, sent, received) VALUES (?,?,?,?,?,?,?) "
                               "ON CONFLICT(radio_id, conv, day) DO UPDATE SET first=MIN(first, excluded.first), last=MAX(last, excluded.last), "
                               "sent=MAX(sent, excluded.sent), received=MAX(received, excluded.received)",
                               (radio_id, key, day, d["first"], d["last"], d["sent"], d["received"]))
            ids = [r["id"] for r in rows]
            packets = [r["packet"] for r in rows if r["packet"]]
            for i in range(0, len(ids), 500):
                chunk = ids[i:i + 500]
                db.execute("DELETE FROM messages WHERE id IN (%s)" % ",".join("?" * len(chunk)), chunk)
            for i in range(0, len(packets), 500):
                chunk = packets[i:i + 500]
                db.execute("UPDATE packets SET raw=NULL WHERE id IN (%s)" % ",".join("?" * len(chunk)), chunk)

    def _announce(self, out):
        for rid in sorted(out["radios"]):
            self._say(rid, "cleared", {"history": True})

    def prune(self, now=None):
        """Apply every level to what is older than the window. Returns {messages, dated, days}."""
        now = now or time.time()
        cutoff = now - self.keep_hours() * 3600
        lv, people = self.levels(), self._people_of()
        out = {"messages": 0, "dated": 0, "days": 0, "radios": set()}
        convs = {(r["radio_id"], r["channel"], r["peer"]) for r in self.store._all(
            "SELECT DISTINCT radio_id, CASE WHEN peer IS NULL THEN channel END AS channel, peer FROM messages WHERE t<?", (cutoff,))}
        for r in self.store._all("SELECT DISTINCT radio_id, conv FROM contact_days"):
            ch, peer = split_key(r["conv"])
            convs.add((r["radio_id"], ch, peer))
        for rid, ch, peer in convs:
            level = self.resolve(rid, ch, peer, lv, people)[0]
            self._thin(rid, ch, peer, level, cutoff, False, out)
        self._announce(out)
        out.pop("radios")
        return out

    def set_level(self, scope, radio_id, key, level, dry_run=False, now=None):
        """Set (level None: take back) the level of a person, a node, a channel, or a default ("contacts" or "channels").
        A lower level applies at once to what was kept; with dry_run nothing changes and the counts say what would go.
        Returns {messages, dated, days, lowered}."""
        if scope not in SCOPES:
            raise ValueError("Unknown history setting.")
        if level is not None and level not in LEVELS:
            raise ValueError("The history level is none, dates or full.")
        radio_id, key = ("" if scope in ("person", "default") else str(radio_id or "")), str(key)
        if scope == "default" and (key not in ("contacts", "channels") or level is None):
            raise ValueError("A default is set for contacts or for channels, to none, dates or full.")
        if scope == "channel" and not key.lstrip("-").isdigit():
            raise ValueError("A channel is named by its slot number.")
        if scope == "person" and not key.isdigit():
            raise ValueError("A person is named by their number.")
        if scope in ("peer", "channel") and not radio_id:
            raise ValueError("Select a radio.")
        now = now or time.time()
        before, people = self.levels(), self._people_of()
        after = dict(before)
        if level is None:
            after.pop((scope, radio_id, key), None)
        else:
            after[(scope, radio_id, key)] = level
        out = {"messages": 0, "dated": 0, "days": 0, "radios": set()}
        lowered = False
        cutoff = now - self.keep_hours() * 3600
        for rid, ch, peer in self._affected(scope, radio_id, key):
            old, new = self.resolve(rid, ch, peer, before, people)[0], self.resolve(rid, ch, peer, after, people)[0]
            if RANK[new] < RANK[old]:
                lowered = True
                self._thin(rid, ch, peer, new, cutoff, dry_run, out)
        if not dry_run:
            if level is None:
                self.store._run("DELETE FROM history_levels WHERE scope=? AND radio_id=? AND key=?", (scope, radio_id, key))
            else:
                self.store._run("INSERT INTO history_levels (scope, radio_id, key, level, set_at) VALUES (?,?,?,?,?) "
                                "ON CONFLICT(scope, radio_id, key) DO UPDATE SET level=excluded.level, set_at=excluded.set_at",
                                (scope, radio_id, key, level, now))
            self._announce(out)
        out.pop("radios")
        return dict(out, lowered=lowered)

    # ---- what is kept, for the page
    def of(self, radio_id, channel=None, peer=None):
        """One conversation: its level and where that comes from, the window, and the days in touch."""
        level, source, pid = self.resolve(radio_id, channel, peer)
        person = self.store._one("SELECT id, name FROM people WHERE id=?", (pid,)) if pid is not None else None
        return {"level": level, "source": source, "person": person, "keep_hours": self.keep_hours(), "defaults": self.defaults(self.levels()),
                "days": self.days(radio_id, channel, peer)}

    def days(self, radio_id=None, channel=None, peer=None, person=None):
        """When you were in touch, newest first: [{radio_id, protocol, channel, peer, day, first, last, sent, received}],
        from the contact dates kept and from the messages still kept. One conversation, or a person's, or all."""
        convs = None
        if person is not None:
            convs = {(r["radio_id"], None, r["node_id"]) for r in self.store._all("SELECT radio_id, node_id FROM nodes WHERE person_id=?", (int(person),))}
        elif radio_id:
            convs = {(radio_id, None if peer is not None else int(channel or 0), peer)}
        merged = {}

        def add(rid, key, day, first, last, sent, received):
            d = merged.setdefault((rid, key, day), {"radio_id": rid, "day": day, "first": first, "last": last, "sent": 0, "received": 0})
            d["first"], d["last"] = min(d["first"], first), max(d["last"], last)
            d["sent"], d["received"] = d["sent"] or sent, d["received"] or received

        keys = None if convs is None else {(rid, conv_key(ch, p)) for rid, ch, p in convs}
        for r in self.store._all("SELECT * FROM contact_days"):
            if keys is None or (r["radio_id"], r["conv"]) in keys:
                add(r["radio_id"], r["conv"], r["day"], r["first"], r["last"], r["sent"], r["received"])
        if convs is None:
            rows = self.store._all("SELECT radio_id, channel, peer, t, direction FROM messages")
        else:
            rows = []
            for rid, ch, p in convs:
                where, args = _where(ch, p)
                rows += self.store._all("SELECT radio_id, channel, peer, t, direction FROM messages WHERE " + where, [rid] + args)
        for r in rows:
            add(r["radio_id"], conv_key(r["channel"], r["peer"]), _day(r["t"]), r["t"], r["t"], int(r["direction"] == "tx"), int(r["direction"] != "tx"))
        protocols = {r["id"]: r["protocol"] for r in self.store.radios()}
        out = []
        for (rid, key, _day_), d in merged.items():
            ch, p = split_key(key)
            out.append(dict(d, channel=ch, peer=p, protocol=protocols.get(rid)))
        return sorted(out, key=lambda d: (d["day"], d["last"]), reverse=True)

    def overview(self):
        """For the History page: the defaults, the window, every conversation kept or set, and every person."""
        lv, people = self.levels(), self._people_of()
        counts = {(r["radio_id"], r["channel"], r["peer"]): r for r in self.store._all(
            "SELECT radio_id, CASE WHEN peer IS NULL THEN channel END AS channel, peer, COUNT(*) AS messages, MIN(t) AS oldest, MAX(t) AS newest "
            "FROM messages GROUP BY 1, 2, 3")}
        days = {}
        for r in self.store._all("SELECT radio_id, conv, COUNT(*) AS n, MIN(first) AS oldest FROM contact_days GROUP BY radio_id, conv"):
            days[(r["radio_id"],) + split_key(r["conv"])] = r
        convs = set(counts) | set(days)
        for (scope, rid, key), _l in lv.items():
            if scope == "peer":
                convs.add((rid, None, key))
            elif scope == "channel":
                convs.add((rid, int(key), None))
        radios = {r["id"] for r in self.store.radios()}
        rows = []
        for rid, ch, peer in convs:
            if rid not in radios:
                continue
            level, source, pid = self.resolve(rid, ch, peer, lv, people)
            c, d = counts.get((rid, ch, peer)) or {}, days.get((rid, ch, peer)) or {}
            rows.append({"radio_id": rid, "channel": ch, "peer": peer, "person_id": pid, "level": level, "source": source,
                         "own": lv.get(("peer", rid, peer)) if peer is not None else lv.get(("channel", rid, str(ch))),
                         "messages": c.get("messages", 0), "oldest": min(x for x in (c.get("oldest"), d.get("oldest")) if x) if (c.get("oldest") or d.get("oldest")) else None,
                         "newest": c.get("newest"), "days": d.get("n", 0)})
        persons = [{"id": p["id"], "name": p["name"], "level": lv.get(("person", "", str(p["id"])))} for p in self.store._all("SELECT id, name FROM people ORDER BY name")]
        return {"defaults": self.defaults(lv), "keep_hours": self.keep_hours(), "conversations": rows, "people": persons}

    # ---- search
    def search(self, q="", radio=None, channel=None, peer=None, person=None, protocol=None, since=None, until=None, route=None,
               relay=None, direction=None, limit=200):
        """Messages kept, newest first. Every word of q must be in the text; each other filter narrows it further.
        route: direct (heard with no hops), relayed (through other nodes), mqtt (over the internet), bridged (from
        another radio by a MeshFu bridge). relay: a node id that relayed it (Meshtastic names the last relay)."""
        sql, args = "SELECT m.*, r.protocol AS protocol FROM messages m JOIN radios r ON r.id = m.radio_id WHERE 1=1", []
        words, lk = (q or "").split(), getattr(self.store, "lock", None)
        opened = bool(words) and lk is not None and bool(lk.kr)     # the words are locked on disk (core/lock.py): looked for once opened
        if opened:
            lk.need("search")
        for w in ([] if opened else words):
            sql += " AND m.text LIKE ? ESCAPE '\\'"
            args.append("%" + w.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%")
        if radio:
            sql, args = sql + " AND m.radio_id=?", args + [radio]
        if peer:
            sql, args = sql + " AND m.peer=?", args + [peer]
        elif channel is not None:
            sql, args = sql + " AND m.peer IS NULL AND m.channel=?", args + [int(channel)]
        if person is not None:
            sql += " AND EXISTS (SELECT 1 FROM nodes n WHERE n.person_id=? AND n.radio_id=m.radio_id AND (n.node_id=m.peer OR n.node_id=m.from_id))"
            args.append(int(person))
        if protocol:
            sql, args = sql + " AND r.protocol=?", args + [protocol]
        if since:
            sql, args = sql + " AND m.t>=?", args + [float(since)]
        if until:
            sql, args = sql + " AND m.t<?", args + [float(until)]
        if direction in ("rx", "tx"):
            sql, args = sql + " AND m.direction=?", args + [direction]
        if route == "direct":
            sql += " AND m.direction='rx' AND m.hops=0 AND COALESCE(m.via, 'radio')<>'mqtt'"
        elif route == "relayed":
            sql += " AND m.direction='rx' AND m.hops>0"
        elif route == "mqtt":
            sql += " AND m.via='mqtt'"
        elif route == "bridged":
            sql += " AND m.relay IS NOT NULL"
        if relay:
            byte = self._last_byte(relay)
            if byte is None:
                return []
            sql += " AND EXISTS (SELECT 1 FROM packets p WHERE p.id=m.packet AND json_extract(p.info, '$.relay_node')=?)"
            args.append(byte)
        limit = max(1, min(int(limit or 200), 2000))
        if not opened:
            return self.store._all(sql + " ORDER BY m.id DESC LIMIT ?", args + [limit])
        words = [w.lower() for w in words]
        out = []
        for m in self.store._all(sql + " ORDER BY m.id DESC LIMIT 50000", args):
            low = (m["text"] or "").lower()
            if all(w in low for w in words):
                out.append(m)
                if len(out) >= limit:
                    break
        return out

    # ---- packet travel
    @staticmethod
    def _last_byte(node_id):
        try:
            return int(str(node_id).lstrip("!"), 16) & 0xFF
        except ValueError:
            return None

    def _node(self, radio_id, node_id, t=None):
        """A node as the travel view shows it: id, name, and where it was at time t (or last known)."""
        if not node_id:
            return None
        n = self.store._one("SELECT node_id, long_name, short_name, nickname, lat, lon, alt, pos_time, precision, pin_lat, pin_lon FROM nodes WHERE radio_id=? AND node_id=?",
                            (radio_id, node_id)) or {"node_id": node_id}
        pos = None
        if t is not None:
            p = self.store._one("SELECT lat, lon, alt, t, precision FROM positions WHERE radio_id=? AND node_id=? AND t<=? ORDER BY t DESC LIMIT 1",
                                (radio_id, node_id, t + 600))
            if p:
                pos = p
        if pos is None and n.get("lat") is not None:
            pos = {"lat": n["lat"], "lon": n["lon"], "alt": n.get("alt"), "t": n.get("pos_time"), "precision": n.get("precision")}
        if pos is None and n.get("pin_lat") is not None:
            pos = {"lat": n["pin_lat"], "lon": n["pin_lon"], "alt": None, "t": None, "precision": None, "pin": True}
        return {"node_id": node_id, "name": n.get("nickname") or n.get("long_name") or n.get("short_name"), "position": pos}

    def _here(self, radio_id, t):
        """Where one of this server's radios was: its own node's position, else the server's."""
        me = self.me_of(radio_id) or {}
        own = self._node(radio_id, me.get("id"), t) if me.get("id") else None
        if own and own["position"]:
            return dict(own, name=own["name"] or me.get("name"))
        fix = self.here()
        if fix and fix.get("lat") is not None:
            return {"node_id": me.get("id"), "name": me.get("name"), "position": {"lat": fix["lat"], "lon": fix["lon"], "alt": fix.get("alt"), "t": None, "precision": None, "server": True}}
        return {"node_id": me.get("id"), "name": me.get("name"), "position": None}

    def _busy(self, radio_id, t):
        me = self.me_of(radio_id) or {}
        if not me.get("id"):
            return None
        rows = self.store._all("SELECT key, value, t FROM metrics WHERE radio_id=? AND node_id=? AND key IN (%s) AND t BETWEEN ? AND ? ORDER BY ABS(t-?)"
                               % ",".join("?" * len(BUSY_KEYS)), [radio_id, me["id"]] + list(BUSY_KEYS) + [t - 3600, t + 600, t])
        out = {}
        for r in rows:
            k = "utilization" if r["key"] in ("channelUtilization", "channel_utilization") else "air_tx"
            if k not in out:
                out[k], out[k + "_t"] = round(r["value"], 1), r["t"]
        return out or None

    def _resolve_hop(self, radio_id, hop, sender=None):
        """A hop as a driver names it (a node id, or the start of one, or of its key) -> the nodes it can be."""
        h = str(hop).lower().lstrip("!")
        if not h:
            return []
        rows = self.store._all("SELECT node_id FROM nodes WHERE radio_id=? AND (lower(node_id)=? OR lower(ltrim(node_id, '!')) LIKE ? OR lower(COALESCE(public_key, '')) LIKE ?) "
                               "ORDER BY COALESCE(last_heard, 0) DESC LIMIT 6", (radio_id, str(hop).lower(), h + "%", h + "%"))
        return [self._node(radio_id, r["node_id"]) for r in rows if r["node_id"] != sender]

    def travel(self, message_id):
        """Everything known about how one message traveled; None if there is no such message."""
        m = self.store.message(message_id)
        if not m:
            return None
        radio = self.store.radio(m["radio_id"]) or {}
        protocol = radio.get("protocol")
        about = self.about_of(m["radio_id"]) or {}
        out = {"message": {k: m[k] for k in ("id", "radio_id", "t", "direction", "channel", "peer", "from_id", "from_name", "packet_id", "ack", "hops", "snr", "via", "relay")},
               "network": {"protocol": protocol, "title": about.get("title") or protocol, "radio": radio.get("label") or m["radio_id"],
                           "channel": None if m["peer"] else (self.channel_title(m["radio_id"], m["channel"]) or None),
                           "settings": {k: about[k] for k in ("preset", "region", "frequency", "bandwidth", "spread_factor", "coding_rate") if about.get(k) not in (None, "")}},
               "heard": [], "path": [], "points": []}
        if m["direction"] == "tx":
            sender = self._here(m["radio_id"], m["t"])
            out["sender"] = dict(sender, you=True)
            out["delivery"] = {"ack": m["ack"], "sent": m["t"], "answered": m.get("acked"),
                               "seconds": round(m["acked"] - m["t"], 1) if m.get("acked") and m["ack"] in ("delivered", "sent") else None,
                               "to": self._node(m["radio_id"], m["peer"], m["t"]) if m["peer"] else None}
            if out["delivery"]["to"] and out["delivery"]["to"]["position"] and sender["position"]:
                out["delivery"]["to"]["km"] = _km(sender["position"], out["delivery"]["to"]["position"])
        else:
            out["sender"] = self._node(m["radio_id"], m["from_id"], m["t"]) or {"node_id": None, "name": m["from_name"], "position": None}
            if not out["sender"].get("name"):
                out["sender"]["name"] = m["from_name"]
            rows = []
            if m["packet_id"] and m["from_id"]:
                family = SAME_MESH.get(protocol, (protocol,))
                rows = self.store._all("SELECT p.*, r.label AS radio_label, r.protocol AS protocol FROM packets p JOIN radios r ON r.id = p.radio_id "
                                       "WHERE p.packet_id=? AND p.src=? AND p.dir='rx' AND ABS(p.t-?)<3600 AND r.protocol IN (%s) ORDER BY p.t"
                                       % ",".join("?" * len(family)), [m["packet_id"], m["from_id"], m["t"]] + list(family))
            if not rows and m.get("packet"):
                rows = self.store._all("SELECT p.*, r.label AS radio_label, r.protocol AS protocol FROM packets p JOIN radios r ON r.id = p.radio_id WHERE p.id=?", (m["packet"],))
            if not rows:
                rows = [{"radio_id": m["radio_id"], "radio_label": radio.get("label"), "protocol": protocol, "t": m["t"], "via": m["via"], "snr": m["snr"],
                         "rssi": None, "hops": m["hops"], "hop_limit": None, "info": None}]
            seen_path = False
            for p in rows:
                info = json.loads(p["info"]) if isinstance(p.get("info"), str) and p["info"] else (p.get("info") or {})
                here = self._here(p["radio_id"], p["t"])
                h = {"radio_id": p["radio_id"], "radio": p.get("radio_label") or p["radio_id"], "t": p["t"], "via": p.get("via") or "radio",
                     "snr": p.get("snr"), "rssi": p.get("rssi"), "hops": p.get("hops"), "hop_limit": p.get("hop_limit"),
                     "hop_start": (p["hops"] + p["hop_limit"]) if p.get("hops") is not None and p.get("hop_limit") is not None else None,
                     "delay": round(p["t"] - info["sent_at"], 1) if isinstance(info.get("sent_at"), (int, float)) and 0 <= p["t"] - info["sent_at"] < 86400 else None,
                     "here": here, "km": _km(out["sender"].get("position"), here.get("position")), "busy": self._busy(p["radio_id"], p["t"]),
                     "rate": info.get("bitrate") or info.get("rate"), "relay": None}
                if isinstance(info.get("relay_node"), int) and (p.get("hops") or 0) > 0:
                    cands = [n for n in self.store._all("SELECT node_id FROM nodes WHERE radio_id=? ORDER BY COALESCE(last_heard, 0) DESC", (p["radio_id"],))
                             if n["node_id"] != m["from_id"] and self._last_byte(n["node_id"]) == info["relay_node"]]
                    h["relay"] = {"byte": "%02x" % info["relay_node"], "nodes": [self._node(p["radio_id"], n["node_id"], p["t"]) for n in cands[:5]]}
                out["heard"].append(h)
                if not seen_path and isinstance(info.get("path"), list) and info["path"]:
                    seen_path = True
                    for hop in info["path"][:16]:
                        nodes = self._resolve_hop(p["radio_id"], hop, m["from_id"])
                        out["path"].append({"hop": str(hop), "nodes": nodes[:5]})
            # where it went, for the map: the sender, the hops known for certain, the radio that heard it first
            pts = []
            if out["sender"].get("position"):
                pts.append({"lat": out["sender"]["position"]["lat"], "lon": out["sender"]["position"]["lon"], "label": out["sender"].get("name") or out["sender"].get("node_id") or "", "kind": "sender"})
            for hop in out["path"]:
                if len(hop["nodes"]) == 1 and hop["nodes"][0]["position"]:
                    pos = hop["nodes"][0]["position"]
                    pts.append({"lat": pos["lat"], "lon": pos["lon"], "label": hop["nodes"][0]["name"] or hop["nodes"][0]["node_id"], "kind": "hop"})
            first = out["heard"][0]
            if not out["path"] and first.get("relay") and len(first["relay"]["nodes"]) == 1 and first["relay"]["nodes"][0]["position"]:
                pos = first["relay"]["nodes"][0]["position"]
                pts.append({"lat": pos["lat"], "lon": pos["lon"], "label": first["relay"]["nodes"][0]["name"] or first["relay"]["nodes"][0]["node_id"], "kind": "hop"})
            for h in out["heard"]:
                if h["here"].get("position"):
                    pts.append({"lat": h["here"]["position"]["lat"], "lon": h["here"]["position"]["lon"], "label": h["radio"], "kind": "radio"})
                    break
            out["points"] = pts
        return out

    # ---- export
    def _title(self, radio_id, channel, peer):
        if peer is not None:
            n = self._node(radio_id, peer)
            return "%s (%s)" % (n["name"], peer) if n and n["name"] else str(peer)
        name = self.channel_title(radio_id, channel)
        return "channel %d%s" % (int(channel or 0), " " + name if name else "")

    def _export_rows(self, radio=None, since=None, until=None):
        if getattr(self.store, "lock", None) is not None:
            self.store.lock.need("export")
        sql, args = ("SELECT m.*, r.protocol AS protocol, r.label AS radio_label, p.rssi AS p_rssi, p.hop_limit AS p_hop_limit, p.info AS p_info "
                     "FROM messages m JOIN radios r ON r.id = m.radio_id LEFT JOIN packets p ON p.id = m.packet WHERE 1=1"), []
        if radio:
            sql, args = sql + " AND m.radio_id=?", args + [radio]
        if since:
            sql, args = sql + " AND m.t>=?", args + [float(since)]
        if until:
            sql, args = sql + " AND m.t<?", args + [float(until)]
        rows = self.store._all(sql + " ORDER BY m.id", args)
        for r in rows:
            info = {}
            try:
                info = json.loads(r.pop("p_info") or "null") or {}
            except ValueError:
                pass
            r["rssi"], r["hop_limit"] = r.pop("p_rssi"), r.pop("p_hop_limit")
            r["relay_node"] = ("%02x" % info["relay_node"]) if isinstance(info.get("relay_node"), int) else None
            r["path"] = " ".join(str(h) for h in info["path"]) if isinstance(info.get("path"), list) else None
            r["conv"] = (r["radio_id"], None if r["peer"] is not None else int(r["channel"] or 0), r["peer"])
        return rows

    COLUMNS = (("time (UTC)", lambda r: _iso(r["t"])), ("direction", lambda r: "sent" if r["direction"] == "tx" else "received"),
               ("from id", lambda r: r["from_id"]), ("from name", lambda r: r["from_name"]), ("text", lambda r: r["text"]),
               ("reaction", lambda r: "yes" if r["emoji"] else ""), ("reply to", lambda r: r["reply_to"]), ("delivery", lambda r: r["ack"]),
               ("answered (UTC)", lambda r: _iso(r.get("acked"))), ("network", lambda r: r["protocol"]), ("radio", lambda r: r["radio_label"] or r["radio_id"]),
               ("heard via", lambda r: r["via"]), ("hops", lambda r: r["hops"]), ("hop limit", lambda r: r["hop_limit"]), ("snr (dB)", lambda r: r["snr"]),
               ("rssi (dBm)", lambda r: r["rssi"]), ("last relay", lambda r: r["relay_node"]), ("path", lambda r: r["path"]),
               ("bridged from", lambda r: r["relay"]), ("packet id", lambda r: r["packet_id"]))

    def export_zip(self, radio=None, since=None, until=None):
        """A zip: one CSV per conversation, channel or room, and contact dates.csv. Returns bytes."""
        groups = {}
        for r in self._export_rows(radio, since, until):
            groups.setdefault(r["conv"], []).append(r)
        buf, used = io.BytesIO(), set()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            for (rid, ch, peer), rows in sorted(groups.items(), key=lambda kv: (kv[0][0], kv[0][2] is not None, str(kv[0][1] if kv[0][2] is None else kv[0][2]))):
                name = _safe_name("%s - %s" % (rows[0]["radio_label"] or rid, self._title(rid, ch, peer)))
                n, i = name, 2
                while n.lower() in used:
                    n, i = "%s (%d)" % (name, i), i + 1
                used.add(n.lower())
                out = io.StringIO()
                w = csv.writer(out)
                w.writerow([c for c, _f in self.COLUMNS])
                for r in rows:
                    w.writerow([_cell(f(r)) for _c, f in self.COLUMNS])
                z.writestr(n + ".csv", "﻿" + out.getvalue())          # the mark tells spreadsheets it is UTF-8
            out = io.StringIO()
            w = csv.writer(out)
            w.writerow(["day", "network", "radio", "conversation", "first (UTC)", "last (UTC)", "sent", "received"])
            labels = {r["id"]: r["label"] or r["id"] for r in self.store.radios()}
            for d in self.days():
                if (radio and d["radio_id"] != radio) or (since and d["last"] < float(since)) or (until and d["first"] >= float(until)):
                    continue
                w.writerow([d["day"], d["protocol"], labels.get(d["radio_id"], d["radio_id"]), _cell(self._title(d["radio_id"], d["channel"], d["peer"])),
                            _iso(d["first"]), _iso(d["last"]), "yes" if d["sent"] else "", "yes" if d["received"] else ""])
            z.writestr("contact dates.csv", "﻿" + out.getvalue())
        return buf.getvalue()

    def export_json(self, radio=None, since=None, until=None):
        lv, people = self.levels(), self._people_of()
        convs = {}
        for r in self._export_rows(radio, since, until):
            rid, ch, peer = r.pop("conv")
            c = convs.get((rid, ch, peer))
            if c is None:
                c = convs[(rid, ch, peer)] = {"radio_id": rid, "radio": r["radio_label"] or rid, "network": r["protocol"], "channel": ch, "peer": peer,
                                              "title": self._title(rid, ch, peer), "history": self.resolve(rid, ch, peer, lv, people)[0], "messages": []}
            c["messages"].append({k: r[k] for k in ("id", "t", "direction", "from_id", "from_name", "text", "emoji", "reply_to", "ack", "acked", "via", "hops",
                                                    "hop_limit", "snr", "rssi", "relay_node", "path", "relay", "packet_id")})
        days = [d for d in self.days() if not ((radio and d["radio_id"] != radio) or (since and d["last"] < float(since)) or (until and d["first"] >= float(until)))]
        return {"meshfu": "history", "exported": time.time(), "conversations": list(convs.values()), "contact_dates": days}

    # ---- import: what export_json wrote, brought back. A conversation is restored whole or not at all; messages already
    # here are left as they are (told apart by radio, time, direction and sender), so the same file can be read twice.
    IMPORT_MOST = 500_000              # messages in one file

    def _import_doc(self, doc):
        if not isinstance(doc, dict) or doc.get("meshfu") != "history" or not isinstance(doc.get("conversations"), list):
            raise ValueError("That is not a history file from MeshFu. Use \"History as JSON\" to make one.")
        if sum(len(c.get("messages") or []) for c in doc["conversations"] if isinstance(c, dict)) > self.IMPORT_MOST:
            raise ValueError("That file holds more than %d messages. Export a shorter stretch of time." % self.IMPORT_MOST)
        return [c for c in doc["conversations"] if isinstance(c, dict) and c.get("radio_id") and isinstance(c.get("messages"), list)]

    def _import_targets(self, conv):
        """The radios here a conversation can be restored into: the one it came from if it is here, else those of its network."""
        radios = self.store.radios()
        own = [r for r in radios if r["id"] == conv.get("radio_id") and (not conv.get("network") or r["protocol"] == conv["network"])]
        return own or [r for r in radios if conv.get("network") and r["protocol"] == conv["network"]]

    def _import_have(self, radio_id, channel, peer):
        rows = self.store._all("SELECT t, direction, from_id FROM messages WHERE radio_id=? AND " + ("peer=?" if peer is not None else "peer IS NULL AND channel=?"),
                               (radio_id, peer if peer is not None else int(channel or 0)))
        return {(round(float(r["t"] or 0), 3), r["direction"], r["from_id"]) for r in rows}

    def import_preview(self, doc):
        """What a history file holds and what restoring each conversation would do. Nothing is changed. Each row:
        {key, title, network, radio (as named in the file), channel, peer, messages, first, last, targets: [{id, label}],
        to: the radio suggested, here: how many of its messages are already there, level: the history level it would
        have here (a level that keeps nothing removes restored messages again within a day)}."""
        lv, people, out = self.levels(), self._people_of(), []
        for i, c in enumerate(self._import_doc(doc)):
            targets = self._import_targets(c)
            to = targets[0]["id"] if len(targets) == 1 or (targets and targets[0]["id"] == c.get("radio_id")) else None
            ch, peer = (None, str(c["peer"])) if c.get("peer") is not None else (int(c.get("channel") or 0), None)
            times = [m.get("t") for m in c["messages"] if isinstance(m, dict) and isinstance(m.get("t"), (int, float))]
            have = self._import_have(to, ch, peer) if to else set()
            here = sum(1 for m in c["messages"] if isinstance(m, dict) and (round(float(m.get("t") or 0), 3), m.get("direction"), m.get("from_id")) in have)
            out.append({"key": i, "title": str(c.get("title") or "")[:120], "network": c.get("network"), "radio": str(c.get("radio") or c["radio_id"])[:60],
                        "channel": ch, "peer": peer, "messages": len(c["messages"]), "first": min(times) if times else None, "last": max(times) if times else None,
                        "targets": [{"id": r["id"], "label": r["label"] or r["id"]} for r in targets], "to": to, "here": here,
                        "level": self.resolve(to, ch, peer, lv, people)[0] if to else None})
        return {"conversations": out, "exported": doc.get("exported")}

    def import_apply(self, doc, picks):
        """Restore the chosen conversations: picks is [{key, to}] (the row's key from the preview, and the radio here to
        restore into). Messages keep their own times and delivery marks and count as read; those already here are
        skipped. Returns {restored, skipped, conversations}."""
        if getattr(self.store, "lock", None) is not None:
            self.store.lock.need("import")
        convs = self._import_doc(doc)
        restored = skipped = done = 0
        radios = set()
        for pick in picks or []:
            try:
                c = convs[int(pick.get("key"))]
            except (TypeError, ValueError, IndexError):
                raise ValueError("That conversation is not in the file.")
            to = str(pick.get("to") or "")
            if to not in [r["id"] for r in self._import_targets(c)]:
                raise ValueError("%s cannot be restored into that radio: it is not of the same network." % (c.get("title") or "That conversation"))
            ch, peer = (None, str(c["peer"])) if c.get("peer") is not None else (int(c.get("channel") or 0), None)
            have = self._import_have(to, ch, peer)
            rows = []
            for m in c["messages"]:
                if not isinstance(m, dict) or not isinstance(m.get("t"), (int, float)) or m.get("direction") not in ("rx", "tx"):
                    skipped += 1
                    continue
                k = (round(float(m["t"]), 3), m["direction"], m.get("from_id"))
                if k in have:
                    skipped += 1
                    continue
                have.add(k)
                num = lambda v: v if isinstance(v, (int, float)) and not isinstance(v, bool) else None
                rows.append((to, float(m["t"]), m["direction"], ch, peer, _text(m.get("from_id"), 80), _text(m.get("from_name"), 80),
                             self.store._sealed("text", _text(m.get("text"), 4000) or ""), _text(m.get("packet_id"), 40), _ack(m.get("ack")),
                             num(m.get("snr")), num(m.get("hops")), 1, _text(m.get("relay"), 80), _text(m.get("reply_to"), 40), 1 if m.get("emoji") else 0,
                             _text(m.get("via"), 20) or "radio", num(m.get("acked"))))
            with self.store.tx() as db:
                db.executemany("INSERT INTO messages (radio_id, t, direction, channel, peer, from_id, from_name, text, packet_id, ack, snr, hops, seen, relay, "
                               "reply_to, emoji, via, acked) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", rows)
            restored, done = restored + len(rows), done + 1
            radios.add(to)
        return {"restored": restored, "skipped": skipped, "conversations": done, "radios": sorted(radios)}

    # ---- the tidy round
    def start(self):
        if self._task is None:
            self._loop = asyncio.get_running_loop()
            self._task = self._loop.create_task(self._run())

    async def close(self):
        if self._task:
            self._task.cancel()
            self._task = None

    async def _run(self):
        await asyncio.sleep(FIRST_S)
        while True:
            try:
                out = await asyncio.get_running_loop().run_in_executor(None, self.prune)
                if out["messages"] or out["days"]:
                    log.info("history: %d messages past the window removed (%d kept as contact dates), %d contact dates removed",
                             out["messages"], out["dated"], out["days"])
            except Exception:
                log.exception("history tidy")
            await asyncio.sleep(EVERY_S)
