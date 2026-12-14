"""Who can hear me? and My mesh: the two "MeshFu for everyone" views of a mesh's reach.

Who can hear me? One press sends a test, marked DRILL: as Safety's drills are, so nobody takes it for a real call.
  - to each friend: a direct message to each radio linked to a contact (on that network). A direct message is answered
    by the friend's radio itself when it arrives (the ✓✓ of a chat), so a friend counts as heard when that answer comes,
    or when they reply. At most MAX_FRIENDS radios, one message each.
  - on a channel: one message; on a channel nobody answers for their radio, so a friend counts as heard when they
    reply. An open channel (anyone can read it) is used only when the person asked for it after the warning.
  Distances are from where this radio (or else this server) was to where the friend's radio was last known to be.

My mesh: figures worked out from what MeshFu keeps (Settings, History): messages sent and received, the friend heard
most, the busiest day, the furthest message (the sender's position against this radio's at the time). Nothing is sent
anywhere; the page draws the card a person may download and share."""
import asyncio, time

from .history import _km

DRILL = "DRILL: Who can hear me? A test from %s. A reply helps; nothing else to do."
MAX_FRIENDS = 12           # direct messages in one test (each is a transmission)
WINDOW = 30 * 60           # replies counted for this long after the test
WAIT = 3 * 60              # a radio's answer to a direct message usually comes within this
KEEP = 20                  # tests remembered


class NeedsConfirm(Exception):
    """The test would go on an open channel: the page asks first."""


class HearMe:
    def __init__(self, store, radios, history, me_of=lambda radio_id: None, channels=lambda radio_id: []):
        self.store, self.radios, self.history = store, radios, history
        self.me_of, self.channels = me_of, channels
        self.gap = 1.0                                       # seconds between two direct messages of one test

    # ---- the friends on one network
    def friends(self, radio_id):
        """The radios of contacts heard on this network: [{person, name, node_id, node_name, km, last_heard}]."""
        me = (self.me_of(radio_id) or {}).get("id")
        here = self.history._here(radio_id, time.time())
        out, seen = [], set()
        for p in self.store.people():
            for n in p.get("nodes") or []:
                if n["radio"] != radio_id or n["node_id"] == me or n["node_id"] in seen:
                    continue
                seen.add(n["node_id"])
                node = self.history._node(radio_id, n["node_id"]) or {}
                row = self.store.node(radio_id, n["node_id"]) or {}
                out.append({"person": p["id"], "name": p.get("name") or node.get("name") or n["node_id"], "node_id": n["node_id"],
                            "node_name": node.get("name") or n["node_id"], "km": _km(here.get("position"), node.get("position")),
                            "last_heard": row.get("last_heard")})
        return sorted(out, key=lambda f: (f["name"] or "").lower())

    # ---- a test
    def _tests(self):
        return self.store.pref("hearme_tests") or []

    def _keep(self, test):
        tests = [x for x in self._tests() if x["id"] != test["id"]] + [test]
        self.store.set_pref("hearme_tests", tests[-KEEP:])

    async def start(self, radio_id, how="direct", channel=None, nodes=None, open_ok=False, by=""):
        """Send the test. how "direct" (to each friend's radio, or the nodes given) or "channel" (one message on it).
        Raises NeedsConfirm for an open channel unless open_ok, ValueError for nothing to send to."""
        if not self.store.radio(radio_id):
            raise ValueError("Radio not found.")
        me = self.me_of(radio_id) or {}
        text = DRILL % (me.get("name") or me.get("short_name") or "a MeshFu radio")
        t = time.time()
        test = {"id": "%d" % int(t * 1000), "radio_id": radio_id, "t": t, "how": how, "channel": None, "by": by, "targets": []}
        if how == "channel":
            ch = int(channel or 0)
            info = next((c for c in self.channels(radio_id) if c.get("index") == ch), None)
            if info is None:
                raise ValueError("That channel is not on the radio.")
            if not info.get("private") and not open_ok:
                raise NeedsConfirm("This is an open channel: anyone on it, strangers too, will see the test. Send it anyway?")
            m = await self.radios.send_text(radio_id, text, channel=ch)
            test["channel"], test["message_id"] = ch, m.get("id")
            test["targets"] = [{"node_id": f["node_id"]} for f in self.friends(radio_id)]
        elif how == "direct":
            friends = {f["node_id"] for f in self.friends(radio_id)}
            want = [n for n in (nodes or sorted(friends)) if n and n != me.get("id")]
            want = list(dict.fromkeys(want))
            if not want:
                raise ValueError("No friends with a radio on this network yet. Add people under Contacts and link their radios, or use a channel.")
            if len(want) > MAX_FRIENDS:
                raise ValueError("At most %d friends in one test, so the mesh is not flooded. Choose fewer." % MAX_FRIENDS)
            for i, n in enumerate(want):
                if i and self.gap:
                    await asyncio.sleep(self.gap)
                try:
                    m = await self.radios.send_text(radio_id, text, peer=n)
                    test["targets"].append({"node_id": n, "message_id": m.get("id")})
                except Exception as e:
                    test["targets"].append({"node_id": n, "error": str(e)[:160] or "not sent"})
        else:
            raise ValueError("A test goes to each friend (direct) or on a channel.")
        self._keep(test)
        return self.result(test["id"])

    def result(self, test_id, now=None):
        """A test as the page shows it: each friend heard, waiting or not heard, and a summary."""
        test = next((x for x in self._tests() if x["id"] == str(test_id)), None)
        if not test:
            return None
        now = now or time.time()
        rid, t0 = test["radio_id"], test["t"]
        here = self.history._here(rid, t0)
        names = {f["node_id"]: f for f in self.friends(rid)}
        sent = self.store.message(test["message_id"]) if test.get("message_id") else None
        rows = []
        for tg in test["targets"]:
            n = tg["node_id"]
            node = self.history._node(rid, n, now) or {}
            reply = self.store._one("SELECT id, t, hops, snr, channel, peer FROM messages WHERE radio_id=? AND direction='rx' AND from_id=? AND t>? AND t<=? "
                                    "AND COALESCE(emoji, 0)=0 ORDER BY t LIMIT 1", (rid, n, t0, t0 + WINDOW))
            row = {"node_id": n, "name": (names.get(n) or {}).get("name") or node.get("name") or n, "km": _km(here.get("position"), node.get("position")),
                   "reply": reply, "error": tg.get("error"), "ack": None, "seconds": None}
            if tg.get("message_id"):
                m = self.store.message(tg["message_id"]) or {}
                row["ack"] = m.get("ack")
                if m.get("ack") == "delivered" and m.get("acked"):
                    row["seconds"] = round(m["acked"] - m["t"], 1)
            if row["error"]:
                row["state"] = "not sent"
            elif row["ack"] == "delivered" or reply:
                row["state"] = "heard"
            elif now - t0 < (WAIT if test["how"] == "direct" else WINDOW) and (row["ack"] in (None, "pending", "sent") or test["how"] == "channel"):
                row["state"] = "waiting"
            else:
                row["state"] = "not heard"
            if reply and reply.get("hops") is not None:
                row["hops"] = reply["hops"]
            rows.append(row)
        heard = [r for r in rows if r["state"] == "heard"]
        kms = [r["km"] for r in heard if r["km"] is not None]
        out = {"id": test["id"], "radio_id": rid, "t": t0, "how": test["how"], "channel": test.get("channel"), "by": test.get("by"),
               "friends": rows, "heard": len(heard), "of": len(rows), "waiting": sum(r["state"] == "waiting" for r in rows),
               "furthest_km": max(kms) if kms else None, "here": here.get("position") is not None,
               "done": now - t0 >= WINDOW or not any(r["state"] == "waiting" for r in rows)}
        if sent is not None:
            out["passed_on"] = sent.get("ack") == "sent"         # on a channel: another radio was heard repeating it
        return out

    def recent(self, radio_id=None, now=None):
        return [self.result(x["id"], now) for x in reversed(self._tests()) if not radio_id or x["radio_id"] == radio_id]

    # ---- My mesh
    def my_mesh(self, days=None, now=None):
        """Figures from what is kept: since days ago, or everything kept."""
        now = now or time.time()
        since = now - days * 86400 if days else 0
        own = {(r["id"], (self.me_of(r["id"]) or {}).get("id")) for r in self.store.radios()}
        q = "SELECT radio_id, t, direction, channel, peer, from_id, from_name FROM messages WHERE t>=? AND COALESCE(emoji, 0)=0"
        msgs = self.store._all(q, (since,))
        sent = sum(m["direction"] == "tx" for m in msgs)
        got = [m for m in msgs if m["direction"] != "tx" and (m["radio_id"], m["from_id"]) not in own]
        per_day = {}
        for m in msgs:
            d = time.strftime("%Y-%m-%d", time.localtime(m["t"]))
            per_day[d] = per_day.get(d, 0) + 1
        since_day = time.strftime("%Y-%m-%d", time.localtime(since)) if since else ""
        for r in self.store._all("SELECT day, sent, received FROM contact_days WHERE day>=?", (since_day,)):
            per_day[r["day"]] = per_day.get(r["day"], 0) + (r["sent"] or 0) + (r["received"] or 0)
        busiest = max(per_day.items(), key=lambda kv: (kv[1], kv[0])) if per_day else None
        # the friend heard most: a contact (all their radios), else a node
        people = {(n["radio"], n["node_id"]): p for p in self.store.people() for n in p.get("nodes") or []}
        tally = {}
        for m in got:
            if not m["from_id"]:
                continue
            p = people.get((m["radio_id"], m["from_id"]))
            key = ("p", p["id"]) if p else ("n", m["radio_id"], m["from_id"])
            e = tally.setdefault(key, {"n": 0, "name": (p.get("name") if p else "") or "", "node_id": m["from_id"], "radio_id": m["radio_id"], "contact": bool(p)})
            e["n"] += 1
            if not e["name"]:
                e["name"] = (self.history._node(m["radio_id"], m["from_id"]) or {}).get("name") or m["from_name"] or m["from_id"]
        most = max(tally.values(), key=lambda e: (e["n"], e["contact"])) if tally else None
        # the furthest message: each sender's latest message, its position then against this radio's then
        latest = {}
        for m in got:
            if m["from_id"] and m["t"] > latest.get((m["radio_id"], m["from_id"]), (0,))[0]:
                latest[(m["radio_id"], m["from_id"])] = (m["t"], m["from_name"])
        far = None
        for (rid, nid), (t, fname) in list(latest.items())[:2000]:
            them = self.history._node(rid, nid, t) or {}
            km = _km(self.history._here(rid, t).get("position"), them.get("position"))
            if km is not None and (far is None or km > far["km"]):
                p = people.get((rid, nid))
                far = {"km": km, "name": (p.get("name") if p else "") or them.get("name") or fname or nid, "node_id": nid, "radio_id": rid, "t": t}
        return {"since": since or None, "sent": sent, "received": len(got), "nodes": len(latest), "days": len(per_day),
                "busiest": {"day": busiest[0], "messages": busiest[1]} if busiest else None,
                "most": {k: most[k] for k in ("name", "n", "node_id", "radio_id", "contact")} if most else None, "furthest": far}

