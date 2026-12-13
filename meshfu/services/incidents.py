"""Emergencies: every MECP report heard or sent becomes a row on the incident list until it is resolved.

A report opens an incident. A later line from the same sender that says all clear, cancels a beacon, ends a drill
or withdraws a mistake closes that sender's open incidents. A line from someone else that only answers
(acknowledged, help coming, stand by) counts as an acknowledgement of the newest open incident in that
conversation. Drills are listed but are never an alarm. Node ids can be forged, so an incident is a report to be
checked, not a fact."""
import asyncio, collections, time

from .. import mecp

RETRY_AFTER = (30, 60, 120) + (300,) * 9          # then it stops: an hour of trying is enough airtime
TAK = "tak"                                       # the "radio" of an incident raised by a TAK device's alert, not heard on any radio
# a TAK app's alerts, by the words it sends with them: how grave, and what the incident says
TAK_ALERTS = {"911 alert": (0, "911 alert"), "troops in contact": (0, "In contact"), "in contact": (0, "In contact"), "ring the bell": (1, "Ring the bell"),
              "geo-fence breached": (2, "Geofence breached"), "alert": (1, "Alert")}


class Incidents:
    def __init__(self, store, radios):
        self.store, self.radios = store, radios
        self.options = lambda: {}                # set by the server: the MECP settings (services/upkeep.py)
        self.blocked = lambda radio_id, node_id: False
        self.tak_stop = lambda device_uid: 0     # set by the server: stop repeating that TAK device's alert (services/tak.py)
        self._relayed, self._aio = {}, None
        radios.hub.listeners.append(self._on_event)

    def start(self):
        self._aio = asyncio.get_running_loop()
        self._task = asyncio.get_running_loop().create_task(self._loop())

    async def close(self):
        if getattr(self, "_task", None):
            self._task.cancel()

    async def _loop(self):
        while True:
            await asyncio.sleep(10)
            await self.retry()

    async def retry(self, now=None):
        """A MAYDAY or URGENT sent from here that nobody has acknowledged is sent again: after 30 s, 1 min, 2 min, then
        every 5 min for about an hour, or until it is acknowledged, resolved or stopped."""
        now = now or time.time()
        tries = self.store.pref("incident_tries") or {}
        for i in self.store._all("SELECT * FROM incidents WHERE state='open' AND mine=1 AND drill=0 AND severity<=1 AND acks=0"):
            n, last = tries.get(str(i["id"]), [0, i["t"]])
            if n < 0 or n >= len(RETRY_AFTER) or now - last < RETRY_AFTER[n]:
                continue
            tries[str(i["id"])] = [n + 1, now]
            self.store.set_pref("incident_tries", tries)
            line = "MECP/%d/%s%s" % (i["severity"], i["codes"], (" " + i["text"]) if i["text"] else "")
            key = (i["radio_id"], None if i["peer"] else (i["channel"] or 0), i["peer"], line)
            resending = self.__dict__.setdefault("_resending", set())   # what is being sent again now: only that is not a new report
            try:
                resending.add(key)
                await self.radios.send_text(i["radio_id"], line, channel=i["channel"] or 0, peer=i["peer"], automatic=True)
                note = "resent (%d of %d), not yet acknowledged" % (n + 1, len(RETRY_AFTER))
            except Exception as e:
                note = "could not be resent: %s" % (str(e)[:80] or "error")
            finally:
                resending.discard(key)
            self.store._run("UPDATE incidents SET note=?, last_t=? WHERE id=?", (note, now, i["id"]))
            self._changed()

    def list(self, state=None):
        if state:
            return self.store._all("SELECT * FROM incidents WHERE state=? ORDER BY severity, t DESC", (state,))
        return self.store._all("SELECT * FROM incidents ORDER BY state='open' DESC, severity, t DESC LIMIT 300")

    def _changed(self):
        self.radios.hub.publish(None, "incidents", None)

    def _on_event(self, radio_id, kind, m):
        if kind != "message" or not m or not (m.get("text") or "").startswith("MECP/") or m.get("emoji"):
            return
        if self.store._one("SELECT 1 AS x FROM incidents WHERE message_id=?", (m["id"],)):
            return                               # the same message again (its delivery mark changed)
        done = self.__dict__.setdefault("_counted", collections.OrderedDict())
        if m["id"] in done:
            return                               # an answer or all-clear already counted, again with its delivery mark
        p = mecp.parse(m["text"])
        if not p:
            return
        mine = m.get("direction") == "tx"
        if mine and m["text"] in self._relayed:
            return                               # a report passed on from another radio is not ours
        if not mine and self.blocked(radio_id, m.get("from_id")):
            return
        if not mine:
            self._pass_on(radio_id, m)
        if mine and any((rid, ch, peer) == (radio_id, m.get("channel"), m.get("peer")) and m["text"].startswith(line)
                        for rid, ch, peer, line in getattr(self, "_resending", ())):
            return                               # our own report going out again is the same incident (a call sign may follow it)
        conv = (radio_id, m.get("channel"), m.get("peer"))
        same_conv = "radio_id=? AND channel IS ? AND peer IS ?"
        if mine:                                 # the same report of ours again (resent, even when its echo comes late) is the same incident
            for row in self.store._all("SELECT severity, codes, text FROM incidents WHERE state='open' AND mine=1 AND %s" % same_conv, conv):
                if "MECP/%d/%s%s" % (row["severity"], row["codes"], (" " + row["text"]) if row["text"] else "") == m["text"]:
                    return
        if p["ends"] or p["answers"]:
            done[m["id"]] = True
            while len(done) > 5000:
                done.popitem(last=False)
        if p["ends"]:
            self.store._run("UPDATE incidents SET state='resolved', last_t=?, note=? WHERE state='open' AND %s AND (from_id IS ? OR mine=?)" % same_conv,
                            (m["t"], mecp.in_words(p)) + conv + (m.get("from_id"), 1 if mine else -1))
            return self._changed()
        if p["answers"]:
            row = self.store._one("SELECT id, from_id, mine FROM incidents WHERE state='open' AND %s ORDER BY t DESC LIMIT 1" % same_conv, conv)
            if row and (bool(row["mine"]) != mine or row["from_id"] != m.get("from_id")):
                self.store._run("UPDATE incidents SET acks=acks+1, last_t=?, note=? WHERE id=?", (m["t"], mecp.in_words(p), row["id"]))
                return self._changed()
            return                               # an answer is never an incident of its own, even when what it answered has closed
        lat, lon = p["lat"], p["lon"]
        if lat is None and m.get("from_id"):     # no place in the report: where the sender was last known to be
            n = self.store.node(radio_id, m["from_id"])
            if n and n.get("lat") is not None:
                lat, lon = n["lat"], n["lon"]
        self.store._run("INSERT INTO incidents (radio_id, channel, peer, from_id, from_name, mine, severity, codes, text, words, pax, lat, lon, drill, t, last_t, message_id, seen) "
                        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        conv + (m.get("from_id"), m.get("from_name"), 1 if mine else 0, p["severity"], " ".join(p["codes"]), p["freetext"], mecp.in_words(p), p["pax"], lat, lon,
                                1 if p["drill"] else 0, m["t"], m["t"], m["id"], 1 if mine else 0))
        row = self.store._one("SELECT * FROM incidents WHERE message_id=?", (m["id"],))
        self.radios.hub.publish(radio_id, "incident", row)
        self._changed()

    def _pass_on(self, radio_id, m):
        """The rebroadcast bridge: a report heard on one radio is sent once, unchanged, on each chosen channel of the other radios."""
        targets = [t for t in self.options().get("rebroadcast") or [] if t.get("radio") != radio_id]
        now = time.time()
        self._relayed = {k: t for k, t in self._relayed.items() if now - t < 900}
        if not targets or m["text"] in self._relayed or self._aio is None:
            return                               # the same line within 15 minutes is the report coming back around
        self._relayed[m["text"]] = now
        self._aio.call_soon_threadsafe(lambda: self._aio.create_task(self._relay(m["text"], targets)))

    async def _relay(self, text, targets):
        for t in targets:
            try:
                await self.radios.send_text(t["radio"], text, channel=t.get("channel") or 0, relay="MECP rebroadcast", automatic=True)
            except Exception:
                pass                             # a radio that is off or over its limit does not stop the others

    # ---- alerts raised in a TAK app by a device connected to this server (services/tak.py)
    def tak_alert(self, uid, callsign, kind, lat=None, lon=None, now=None):
        """A device raised an alert: an incident opens, once for that device and that kind of alert. The app repeats the
        alert while it is on; a repeat only moves the incident's place and time."""
        now = now or time.time()
        severity, words = TAK_ALERTS.get(" ".join(str(kind or "").lower().split()), (1, " ".join(str(kind or "Alert").split())[:60] or "Alert"))
        if lat is not None and (not (-90 <= lat <= 90 and -180 <= lon <= 180) or (lat == 0 and lon == 0)):
            lat = lon = None
        row = self.store._one("SELECT id FROM incidents WHERE state='open' AND radio_id=? AND from_id=? AND codes=?", (TAK, uid, words))
        if row:
            self.store._run("UPDATE incidents SET last_t=?, lat=COALESCE(?, lat), lon=COALESCE(?, lon), from_name=? WHERE id=?", (now, lat, lon, callsign, row["id"]))
            return None
        self.store._run("INSERT INTO incidents (radio_id, channel, peer, from_id, from_name, mine, severity, codes, text, words, pax, lat, lon, drill, t, last_t, message_id, seen) "
                        "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        (TAK, None, None, uid, callsign, 0, severity, words, "", "%s, raised in a TAK app" % words, None, lat, lon, 0, now, now, None, 0))
        row = self.store._one("SELECT * FROM incidents WHERE radio_id=? AND from_id=? AND codes=? ORDER BY id DESC LIMIT 1", (TAK, uid, words))
        self.radios.hub.publish(None, "incident", row)
        self._changed()
        return row

    def tak_clear(self, uid, why="cancelled in the TAK app", now=None):
        """The device cancelled its alert (or the alert ran out): its open incidents are resolved."""
        if self.store._one("SELECT 1 AS x FROM incidents WHERE state='open' AND radio_id=? AND from_id=?", (TAK, uid)):
            self.store._run("UPDATE incidents SET state='resolved', last_t=?, note=? WHERE state='open' AND radio_id=? AND from_id=?", (now or time.time(), why, TAK, uid))
            self._changed()
            return True
        return False

    async def report(self, radio_id, body):
        """Send a report. The position is the server's own when asked for and known."""
        lat = lon = None
        if body.get("lat") is not None and body.get("lon") is not None:
            lat, lon = body["lat"], body["lon"]
        line = mecp.encode(body.get("severity", 3), body.get("codes"), body.get("text"), body.get("pax"), lat, lon)
        return await self.radios.send_text(radio_id, line, channel=body.get("channel") or 0, peer=body.get("peer") or None)

    async def act(self, incident_id, action, who):
        row = self.store._one("SELECT * FROM incidents WHERE id=?", (incident_id,))
        if not row:
            raise ValueError("Incident not found.")
        if action == "seen":
            self.store._run("UPDATE incidents SET seen=1 WHERE id=?", (incident_id,))
        elif action == "resolve":
            self.store._run("UPDATE incidents SET state='resolved', seen=1, last_t=?, note=? WHERE id=?", (time.time(), "resolved locally by %s" % who, incident_id))
            if row["radio_id"] == TAK:               # the alert is cancelled on the TAK devices too, and no longer repeated to them
                self.tak_stop(row["from_id"])
        elif action == "stop_retrying":
            tries = self.store.pref("incident_tries") or {}
            tries[str(incident_id)] = [-1, time.time()]
            self.store.set_pref("incident_tries", tries)
            self.store._run("UPDATE incidents SET note=? WHERE id=?", ("resending stopped by %s" % who, incident_id))
        elif action == "reopen":
            self.store._run("UPDATE incidents SET state='open' WHERE id=?", (incident_id,))
        elif action in ("acknowledge", "help_coming") and row["radio_id"] == TAK:
            raise ValueError("An alert raised in a TAK app is answered in TAK: nothing can be sent to it from here.")
        elif action in ("acknowledge", "help_coming"):
            line = mecp.encode(3 if action == "acknowledge" else 2, ["R01"] if action == "acknowledge" else ["R02"])
            await self.radios.send_text(row["radio_id"], line, channel=row["channel"] or 0, peer=row["peer"])
            self.store._run("UPDATE incidents SET seen=1, last_t=?, note=? WHERE id=?", (time.time(), "%s by %s" % ("acknowledged" if action == "acknowledge" else "help coming, reported", who), incident_id))
        else:
            raise ValueError("Unknown action.")
        self._changed()
        return self.store._one("SELECT * FROM incidents WHERE id=?", (incident_id,))
