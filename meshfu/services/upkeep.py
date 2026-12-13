"""Looking after the server itself: the settings that belong to the whole install, not to one person.

  protocols    every kind of radio is in the program, but only Meshtastic is switched on to begin with. An administrator
               switches on the kinds wanted; a kind that is off has no radios running and none can be added, so it costs
               no memory or processor time. Reticulum, whose license adds conditions of use, asks for those to be accepted
  log          the last lines of what the server and its radio drivers said, and a log file when asked for
  adverts      a radio that announces itself (MeshCore advert, Reticulum announce) can do so on a schedule
  places       saved positions for the home base
  retention    forgetting nodes never named or long unheard, and limits on stored nodes and messages
  alerts       a watched node gone quiet, a radio link down, a degraded mesh, a watched callsign heard
  blocked      nodes whose messages are not kept or shown
  data         export and merge of nodes and messages, a snapshot for fault finding, and the clears

Everything here is off or harmless until an administrator sets it. Nothing in this file transmits except a
scheduled advert, which is off by default and rate limited."""
import asyncio, collections, importlib.metadata, io, json, logging, os, platform, time, zipfile
from logging.handlers import RotatingFileHandler

from . import diagnostics

ADVERTS = ("advert", "advert_flood", "announce")        # the driver actions that may be put on a schedule
ADVERT_MIN_H = {"advert": 1, "announce": 1, "advert_flood": 6}
LEVELS = ("debug", "info", "warning")
DEFAULTS = {
    "protocols_on": None,                                # kinds of radio switched on; None until first decided (see Upkeep.__init__)
    "log_file": False, "log_level": "info",
    "advert": {},                                        # radio id -> {"name": action, "every_h": hours}
    "places": [],                                        # [{"name", "lat", "lon", "alt"}]
    "follow_min": 5,
    "retention": {"unnamed_days": 0, "unheard_days": 0, "max_nodes": 0, "max_messages": 0},
    "alerts": {"silence_on": False, "silence_hours": 6, "link_on": True, "link_minutes": 5, "diag_on": False, "callsigns": []},
    "blocked": [],                                       # ["radio id|node id"]
    "mecp": {"buttons": True, "ic": False, "repeat_s": 60, "blocked": [], "rebroadcast": []},
}
CLEARS = {"messages": ("messages",), "nodes": ("nodes", "positions", "metrics"), "tracks": ("positions",), "readings": ("metrics",), "packets": ("packets",),
          "incidents": ("incidents",), "waypoints": ("waypoints",)}
PARTS = ("fastapi", "uvicorn", "meshtastic", "meshcore", "rns", "lxmf", "paho-mqtt", "cryptography", "pmtiles", "rio-tiler", "fiona", "bleak", "pyserial")
START_ON = ("meshtastic", "demo")                        # what a new install has switched on
# What a person is told, and must accept, before a kind of radio is switched on.
ACCEPT = {"reticulum": "Reticulum and LXMF are not under the GPL. Their license adds two conditions of use: \u201cThe Software shall not be used in any kind of system which includes amongst its functions "
                       "the ability to purposefully do harm to human beings.\u201d and \u201cThe Software shall not be used, directly or indirectly, in the creation of an artificial intelligence, machine "
                       "learning or language model training dataset, including but not limited to any use that contributes to the training or development of such a model or algorithm.\u201d "
                       "By enabling Reticulum you accept those conditions from its author for this install."}
NOTES = {"reticulum": "LoRa only for now, through a Reticulum node that has a LoRa radio. Full Reticulum support is planned.", "aprs": "Receive only until the radio is given a call sign: amateur, or GMRS on a radio modem.", "meshcom": "Receive only until the radio is given an amateur call sign.", "lora-sdr": "Receive only.",
         "adsb": "Receive only. Needs a decoder that is already running.", "ais": "Receive only. Needs a decoder that is already running.",
         "rtl433": "Receive only. Needs an SDR receiver, and rtl_433 on this server or another computer.",
         "same": "Receive only. Needs an SDR receiver tuned to a weather radio channel, and multimon-ng on this server or another computer.",
         "sms": "Carrier texting and data rates apply.", "iridium": "Carrier data rates apply: every exchange with the satellite uses a credit of the account."}
FEEDS = ("adsb", "ais")                                  # these tidy themselves and are left alone here


def _int(v, lo, hi, default=0):
    try:
        return max(lo, min(hi, int(float(v))))
    except (TypeError, ValueError):
        return default


class _Ring(logging.Handler):
    def __init__(self, keep):
        super().__init__()
        self.keep = keep

    def emit(self, record):
        try:
            self.keep("debug" if record.levelno < 20 else "info" if record.levelno < 30 else "warning", record.getMessage(), record.name)
        except Exception:
            pass


class Upkeep:
    def __init__(self, store, radios, data_dir, is_dark=lambda: False):
        self.store, self.radios, self.hub, self.data_dir, self.is_dark = store, radios, radios.hub, data_dir, is_dark
        saved = store.pref("upkeep") or {}
        self.conf = {k: (dict(v, **(saved.get(k) or {})) if isinstance(v, dict) and k != "advert" else saved.get(k, v)) for k, v in DEFAULTS.items()}
        if self.conf["protocols_on"] is None:        # an install from before kinds were switched on one by one keeps every kind it uses
            self.conf["protocols_on"] = sorted(set(START_ON) | {r["protocol"] for r in store.radios()})
            store.set_pref("upkeep", self.conf)
        self.lines = collections.deque(maxlen=3000)
        self.alerts = collections.deque(maxlen=100)
        self._active, self._down, self._heard, self._task, self._loop, self._file, self._n = {}, {}, {}, None, None, None, 0
        self._ring = _Ring(self.note)
        logging.getLogger().addHandler(self._ring)
        self._logging()
        self.hub.listeners.append(self._on_event)
        radios.blocked = self.is_blocked

    # ---- settings
    def view(self):
        return dict(self.conf, advert_last=self.store.pref("advert_last") or {}, log_path=self._log_path() if self.conf["log_file"] else "")

    def save(self):
        self.store.set_pref("upkeep", self.conf)
        self._publish("upkeep", self.public())

    def public(self):
        """What every signed-in person's page needs of this."""
        return {"mecp": {k: self.conf["mecp"][k] for k in ("buttons", "ic", "repeat_s")}, "blocked": self.conf["blocked"], "protocols_on": self.conf["protocols_on"]}

    def configure(self, body, protocols=()):
        """Take the settings given; anything not given stays. Returns the protocols switched on and off by this change."""
        c, before = self.conf, set(self.conf["protocols_on"])
        if "protocols_on" in body:
            want = {p for p in body["protocols_on"] or [] if p in protocols}
            for p in sorted(want - before):
                if p in ACCEPT and p not in (body.get("accept") or []):
                    raise ValueError("Read and accept the conditions of %s first." % p.capitalize())
            c["protocols_on"] = sorted(want)
        if "log_file" in body:
            c["log_file"] = bool(body["log_file"])
        if body.get("log_level") in LEVELS:
            c["log_level"] = body["log_level"]
        if "advert" in body:
            out, last = {}, self.store.pref("advert_last") or {}
            for rid, a in (body["advert"] or {}).items():
                name = (a or {}).get("name")
                if name not in ADVERTS or not self.store.radio(rid):
                    continue
                hours = _int(a.get("every_h"), 0, 720)
                if hours:
                    out[rid] = {"name": name, "every_h": max(hours, ADVERT_MIN_H[name])}
                    if c["advert"].get(rid) != out[rid]:
                        last[rid] = time.time()          # the first one goes out a full interval from now, never at once
            c["advert"] = out
            self.store.set_pref("advert_last", {k: v for k, v in last.items() if k in out})
        if "places" in body:
            places = []
            for p in (body["places"] or [])[:50]:
                try:
                    lat, lon = float(p["lat"]), float(p["lon"])
                except (KeyError, TypeError, ValueError):
                    continue
                if abs(lat) <= 90 and abs(lon) <= 180 and str(p.get("name") or "").strip():
                    places.append({"name": str(p["name"]).strip()[:80], "lat": lat, "lon": lon, "alt": p.get("alt") if isinstance(p.get("alt"), (int, float)) else None})
            c["places"] = places
        if "follow_min" in body:
            c["follow_min"] = _int(body["follow_min"], 1, 1440, 5)
        if isinstance(body.get("retention"), dict):
            r = body["retention"]
            c["retention"] = {"unnamed_days": _int(r.get("unnamed_days"), 0, 3650), "unheard_days": _int(r.get("unheard_days"), 0, 3650),
                              "max_nodes": _int(r.get("max_nodes"), 0, 1000000), "max_messages": _int(r.get("max_messages"), 0, 100000000)}
            for k in ("max_nodes", "max_messages"):          # a limit low enough to empty the list by accident is refused
                if 0 < c["retention"][k] < 50:
                    c["retention"][k] = 50
        if isinstance(body.get("alerts"), dict):
            a = body["alerts"]
            calls = sorted({str(x).strip().upper()[:12] for x in a.get("callsigns") or [] if str(x).strip()})[:100]
            c["alerts"] = {"silence_on": bool(a.get("silence_on")), "silence_hours": _int(a.get("silence_hours"), 1, 720, 6), "link_on": bool(a.get("link_on")),
                           "link_minutes": _int(a.get("link_minutes"), 1, 1440, 5), "diag_on": bool(a.get("diag_on")), "callsigns": calls}
            self._active = {k: v for k, v in self._active.items() if self._wanted(k)}
        if "blocked" in body:
            c["blocked"] = sorted({str(x)[:200] for x in body["blocked"] or [] if "|" in str(x)})[:2000]
        if isinstance(body.get("mecp"), dict):
            m, targets = body["mecp"], []
            for t in (m.get("rebroadcast") or [])[:8]:
                if isinstance(t, dict) and self.store.radio(str(t.get("radio"))):
                    targets.append({"radio": str(t["radio"]), "channel": _int(t.get("channel"), 0, 255)})
            c["mecp"] = {"buttons": bool(m.get("buttons", True)), "ic": bool(m.get("ic")), "repeat_s": _int(m.get("repeat_s"), 15, 3600, 60),
                         "blocked": sorted({str(x)[:200] for x in m.get("blocked") or [] if "|" in str(x)})[:500], "rebroadcast": targets}
        self._logging()
        self.save()
        after = set(c["protocols_on"])
        return sorted(after - before), sorted(before - after)

    def _wanted(self, key):
        a, kind = self.conf["alerts"], key.split("|")[0]
        return {"link": a["link_on"], "quiet": a["silence_on"], "diag": a["diag_on"]}.get(kind, True)

    def off(self, protocol):
        return protocol not in self.conf["protocols_on"]

    def kinds(self, protocols):
        """Every kind of radio in the program, for the page: [{id, name, on, accept, note, radios}]."""
        count = collections.Counter(r["protocol"] for r in self.store.radios())
        return [{"id": k, "name": v, "on": not self.off(k), "accept": ACCEPT.get(k, ""), "note": NOTES.get(k, ""), "radios": count.get(k, 0)} for k, v in protocols.items()]

    def is_blocked(self, radio_id, node_id):
        return bool(node_id) and "%s|%s" % (radio_id, node_id) in self.conf["blocked"]

    def mecp_blocked(self, radio_id, node_id):
        return self.is_blocked(radio_id, node_id) or (bool(node_id) and "%s|%s" % (radio_id, node_id) in self.conf["mecp"]["blocked"])

    # ---- the log
    def _log_path(self):
        return os.path.join(self.data_dir, "logs", "meshfu.log")

    def _logging(self):
        logging.getLogger().setLevel({"debug": logging.DEBUG, "info": logging.INFO, "warning": logging.WARNING}[self.conf["log_level"]])
        if self.conf["log_file"] and self._file is None and self.data_dir and os.path.isdir(self.data_dir):
            os.makedirs(os.path.dirname(self._log_path()), mode=0o700, exist_ok=True)
            self._file = RotatingFileHandler(self._log_path(), maxBytes=2 * 1024 ** 2, backupCount=3)
            self._file.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s", "%Y-%m-%d %H:%M:%S"))
            self._flog = logging.getLogger("meshfu.file")
            self._flog.propagate = False
            self._flog.setLevel(logging.DEBUG)
            self._flog.addHandler(self._file)
            try:
                os.chmod(self._log_path(), 0o600)
            except OSError:
                pass
        elif not self.conf["log_file"] and self._file is not None:
            self._flog.removeHandler(self._file)
            self._file.close()
            self._file = None

    def note(self, level, text, source="meshfu"):
        if LEVELS.index(level) < LEVELS.index(self.conf["log_level"]):
            return
        self._n += 1
        text = str(text)[:2000]
        self.lines.append({"n": self._n, "t": time.time(), "level": level, "source": str(source)[:60], "text": text})
        if self._file is not None:
            self._flog.log({"debug": 10, "info": 20, "warning": 30}[level], "[%s] %s", source, text)

    def log(self, after=0, level="debug", limit=500):
        want = LEVELS.index(level) if level in LEVELS else 0
        return [x for x in self.lines if x["n"] > after and LEVELS.index(x["level"]) >= want][-limit:]

    def log_text(self):
        return "\n".join("%s %-7s %s: %s" % (time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(x["t"])), x["level"], x["source"], x["text"]) for x in self.lines) + "\n"

    # ---- events
    def _publish(self, kind, data):
        if self._loop is not None and self._loop.is_running():
            self._loop.call_soon_threadsafe(self.hub.publish, None, kind, data)

    def _on_event(self, radio_id, kind, data):
        if kind == "log" and isinstance(data, dict):
            self.note(data.get("level") if data.get("level") in LEVELS else "info", data.get("text") or "", radio_id or "driver")
        elif kind == "status" and isinstance(data, dict):
            self.note("warning" if data.get("state") == "error" else "info", "%s%s" % (data.get("state"), (": " + str(data.get("error"))) if data.get("error") else ""), radio_id or "radio")
        elif kind == "node" and radio_id and isinstance(data, dict) and self.conf["alerts"]["callsigns"]:
            self._callsign(radio_id, data)

    def _callsign(self, radio_id, n):
        heard = n.get("last_heard") or 0
        key = "%s|%s" % (radio_id, n.get("node_id"))
        before = self._heard.get(key)
        self._heard[key] = heard
        if time.time() - heard > 300 or (before and heard - before < 1800):
            return                                       # old news, or it has been on the air all along
        names = {str(n.get(k) or "").upper().split("-")[0].strip() for k in ("long_name", "short_name", "node_id", "nickname")}
        names |= {w for k in ("long_name", "nickname") for w in str(n.get(k) or "").upper().replace("-", " ").split()}
        hit = next((c for c in self.conf["alerts"]["callsigns"] if c.split("-")[0] in names), None)
        if hit:
            self.alert("call|" + key, "callsign", "attention", "Watched callsign heard", "%s was heard on %s." % (hit, radio_id), radio_id, n.get("node_id"), once=False)

    def alert(self, key, kind, level, title, text, radio_id=None, node_id=None, once=True):
        if once and key in self._active:
            return None
        self._active[key] = time.time()
        row = {"t": time.time(), "key": key, "kind": kind, "level": level, "title": title, "text": text, "radio": radio_id, "node_id": node_id}
        self.alerts.appendleft(row)
        self.note("warning", "%s: %s" % (title, text), "alert")
        self._publish("alert", row)
        return row

    def _clear(self, prefix, keep):
        for k in [k for k in self._active if k.startswith(prefix) and k not in keep]:
            del self._active[k]

    # ---- the regular round
    def start(self):
        self._loop = asyncio.get_running_loop()
        self._task = self._loop.create_task(self._run())
        self.note("info", "server started")

    async def close(self):
        if self._task:
            self._task.cancel()
        logging.getLogger().removeHandler(self._ring)

    async def _run(self):
        rounds = 0
        while True:
            await asyncio.sleep(60)
            rounds += 1
            for job in (self.watch, self.adverts) + ((self.tidy,) if rounds % 60 == 5 else ()) + ((self.health,) if rounds % 15 == 3 else ()):
                try:
                    out = job()
                    if asyncio.iscoroutine(out):
                        await out
                except Exception as e:
                    self.note("warning", "%s: %s" % (job.__name__, str(e)[:200] or e.__class__.__name__), "upkeep")

    def _state(self, radio_id):
        p = self.radios.host.get(radio_id)
        return (p.status if p else {}).get("state")

    def watch(self, now=None):
        """A radio link that stays down, and a personal or team node gone quiet. Each is said once, and again only after it recovered."""
        now, a = now or time.time(), self.conf["alerts"]
        down, quiet = set(), set()
        groups = self.store.pref("node_groups") or {}           # a group switched off (Settings, Node colors) is not watched
        for r in self.store.radios():
            rid = r["id"]
            if self.is_dark() or not r["enabled"] or self.off(r["protocol"]) or self._state(rid) == "connected":
                self._down.pop(rid, None)
            else:
                since = self._down.setdefault(rid, now)
                if a["link_on"] and now - since >= a["link_minutes"] * 60:
                    down.add("link|" + rid)
                    self.alert("link|" + rid, "link", "degraded", "Radio link down", "%s has not been connected for %d minutes." % (r.get("label") or rid, (now - since) // 60), rid)
            if a["silence_on"] and r["protocol"] not in FEEDS:
                for n in self.store.nodes(rid):
                    heard = n["last_heard"] or 0
                    if ((n["owned"] and groups.get("personal", {}).get("on", True)) or (n["team"] and groups.get("team", {}).get("on", True))) and heard and a["silence_hours"] * 3600 < now - heard < 30 * 86400:
                        key = "quiet|%s|%s" % (rid, n["node_id"])
                        quiet.add(key)
                        self.alert(key, "silence", "attention", "A watched node has gone quiet", "%s was last heard %d hours ago." % (n["nickname"] or n["long_name"] or n["node_id"], (now - heard) // 3600), rid, n["node_id"])
        self._clear("link|", down)
        self._clear("quiet|", quiet)

    def health(self):
        """What the diagnostics page would call degraded, said as an alert."""
        if not self.conf["alerts"]["diag_on"] or self.is_dark():
            return
        found = set()
        for r in self.store.radios():
            if r["protocol"] in FEEDS or self._state(r["id"]) != "connected":
                continue
            p = self.radios.host.get(r["id"])
            for f in diagnostics.findings(self.store, r["id"], 3, (p.status.get("me") or {}).get("id") if p else None)["findings"]:
                if f["level"] != "degraded":
                    continue
                key = "diag|%s|%s|%s" % (r["id"], f["title"], f["node_id"] or "")
                found.add(key)
                self.alert(key, "diagnostics", "degraded", f["title"], "%s: %s" % (r.get("label") or r["id"], f["why"]), r["id"], f["node_id"])
        self._clear("diag|", found)

    async def adverts(self, now=None):
        now = now or time.time()
        if self.is_dark() or not self.conf["advert"]:
            return
        last = self.store.pref("advert_last") or {}
        for rid, a in self.conf["advert"].items():
            r = self.store.radio(rid)
            if not r or self.off(r["protocol"]) or self._state(rid) != "connected" or now - last.get(rid, 0) < a["every_h"] * 3600:
                continue
            p = self.radios.host.get(rid)
            if a["name"] not in [x[0] for x in (p.about.get("actions") or [])]:
                continue
            last[rid] = now
            self.store.set_pref("advert_last", last)
            try:
                await p.call("action", name=a["name"])
                self.note("info", "scheduled %s sent" % a["name"].replace("_", " "), rid)
            except Exception as e:
                self.note("warning", "scheduled %s not sent: %s" % (a["name"], str(e)[:120] or "error"), rid)

    # ---- retention
    @staticmethod
    def _marked(n):
        return bool(n["nickname"] or n["notes"] or n["color"] or n["owned"] or n["team"] or n["pin_lat"] is not None or n["person_id"])

    def tidy(self, dry_run=False, now=None):
        """Apply the retention settings. Nodes a person marked (a name, a note, a color, a pin, one of ours, a team member, a person) are never forgotten."""
        now, r, out = now or time.time(), self.conf["retention"], {"unnamed": 0, "unheard": 0, "over_limit": 0, "messages": 0}
        for radio in self.store.radios():
            if radio["protocol"] in FEEDS:
                continue
            rid, gone = radio["id"], {}
            nodes = [n for n in self.store.nodes(rid) if not self._marked(n)]
            for n in nodes:
                heard = n["last_heard"] or n["first_seen"] or 0
                if r["unnamed_days"] and not (n["long_name"] or n["short_name"]) and (n["first_seen"] or heard) < now - r["unnamed_days"] * 86400:
                    gone[n["node_id"]] = "unnamed"
                elif r["unheard_days"] and heard < now - r["unheard_days"] * 86400:
                    gone[n["node_id"]] = "unheard"
            if r["max_nodes"]:
                total = self.store._one("SELECT COUNT(*) AS n FROM nodes WHERE radio_id=?", (rid,))["n"] - len(gone)
                for n in sorted((n for n in nodes if n["node_id"] not in gone), key=lambda n: n["last_heard"] or 0):
                    if total <= r["max_nodes"]:
                        break
                    gone[n["node_id"]] = "over_limit"
                    total -= 1
            for nid, why in gone.items():
                out[why] += 1
                if not dry_run:
                    self.store.forget_node(rid, nid)
                    self._publish_radio(rid, "node_gone", {"node_id": nid})
            if r["max_messages"]:
                n = self.store._one("SELECT COUNT(*) AS n FROM messages WHERE radio_id=?", (rid,))["n"]
                if n > r["max_messages"]:
                    out["messages"] += n - r["max_messages"]
                    if not dry_run:
                        self.store._run("DELETE FROM messages WHERE radio_id=? AND id IN (SELECT id FROM messages WHERE radio_id=? ORDER BY id LIMIT ?)", (rid, rid, n - r["max_messages"]))
        if not dry_run and any(out.values()):
            self.note("info", "retention: forgot %d unnamed, %d unheard and %d over-limit nodes, and %d old messages" % (out["unnamed"], out["unheard"], out["over_limit"], out["messages"]), "upkeep")
        return dict(out, dry_run=dry_run)

    def _publish_radio(self, radio_id, kind, data):
        if self._loop is not None and self._loop.is_running():
            self._loop.call_soon_threadsafe(self.hub.publish, radio_id, kind, data)
        else:
            self.hub.publish(radio_id, kind, data)

    # ---- data: out, in, and gone
    def export(self, days=None):
        """Nodes, people and messages as one JSON document another MeshFu can merge in (nodes and messages; the people are in
        the file for reading, and merge() does not add them). No keys of channels and no secrets are in it."""
        since = time.time() - float(days) * 86400 if days else 0
        if self.store.lock is not None:
            self.store.lock.need("export")
        return {"meshfu_export": 1, "t": time.time(), "radios": [{"id": r["id"], "protocol": r["protocol"], "label": r.get("label")} for r in self.store.radios()],
                "nodes": [{k: v for k, v in n.items() if k != "picture"} for n in self.store._all("SELECT * FROM nodes")], "people": self.store._all("SELECT * FROM people"),
                "messages": self.store._all("SELECT * FROM messages WHERE t>=? ORDER BY id", (since,))}

    def merge(self, data):
        """Add what an export holds to what is here. Nothing here is overwritten: a node already known only gains what it lacked,
        and a message already stored is skipped. Rows for radios this install does not have are counted and left out.
        People are not merged (nor which node belongs to whom): they are counted in people_skipped so that is said."""
        if not isinstance(data, dict) or data.get("meshfu_export") != 1:
            raise ValueError("That is not a MeshFu export file.")
        mine = {r["id"]: r["protocol"] for r in self.store.radios()}
        theirs = {r.get("id"): r.get("protocol") for r in data.get("radios") or [] if isinstance(r, dict)}
        ok = {rid for rid, proto in theirs.items() if mine.get(rid) == proto}
        out = {"nodes_added": 0, "nodes_filled": 0, "messages_added": 0, "skipped_other_radios": 0, "radios": sorted(ok),
               "people_skipped": len([p for p in data.get("people") or [] if isinstance(p, dict)])}
        with self.store.tx() as db:
            ncols = [c[1] for c in db.execute("PRAGMA table_info(nodes)")]
            mcols = [c[1] for c in db.execute("PRAGMA table_info(messages)") if c[1] not in ("id", "packet")]
            for n in (data.get("nodes") or [])[:500000]:
                if not isinstance(n, dict) or n.get("radio_id") not in ok or not n.get("node_id"):
                    out["skipped_other_radios"] += 1
                    continue
                n = {k: v for k, v in n.items() if k in ncols and k not in ("person_id", "picture") and isinstance(v, (str, int, float, type(None)))}
                have = db.execute("SELECT * FROM nodes WHERE radio_id=? AND node_id=?", (n["radio_id"], n["node_id"])).fetchone()
                if have is None:
                    keys = list(n)
                    db.execute("INSERT INTO nodes (%s) VALUES (%s)" % (",".join(keys), ",".join("?" * len(keys))), [n[k] for k in keys])
                    out["nodes_added"] += 1
                    continue
                fill = {k: v for k, v in n.items() if v not in (None, "", 0) and dict(have).get(k) in (None, "")}
                if fill:
                    db.execute("UPDATE nodes SET %s WHERE radio_id=? AND node_id=?" % ",".join(k + "=?" for k in fill), list(fill.values()) + [n["radio_id"], n["node_id"]])
                    out["nodes_filled"] += 1
            for m in (data.get("messages") or [])[:2000000]:
                if not isinstance(m, dict) or m.get("radio_id") not in ok:
                    out["skipped_other_radios"] += 1
                    continue
                locked = self.store.lock is not None and self.store.lock.kr     # words locked on disk: the same message is the same moment and sender
                if db.execute("SELECT 1 FROM messages WHERE radio_id=? AND t=? AND direction IS ? AND from_id IS ?" + ("" if locked else " AND text IS ?"),
                              (m["radio_id"], m.get("t"), m.get("direction"), m.get("from_id")) + (() if locked else (m.get("text"),))).fetchone():
                    continue
                keys = [k for k in mcols if k in m and isinstance(m[k], (str, int, float, type(None)))]
                db.execute("INSERT INTO messages (%s) VALUES (%s)" % (",".join(keys), ",".join("?" * len(keys))),
                           [1 if k == "seen" else self.store._sealed(k, m[k]) if k == "text" else m[k] for k in keys])
                out["messages_added"] += 1
        self.note("info", "merge: %(nodes_added)d nodes added, %(nodes_filled)d filled in, %(messages_added)d messages added" % out, "upkeep")
        return out

    def clear(self, what, radio_id=None):
        tables = CLEARS.get(what)
        if not tables:
            raise ValueError("Unknown data type.")
        n = 0
        with self.store.tx() as db:
            for t in tables:
                cur = db.execute("DELETE FROM %s WHERE radio_id=?" % t, (radio_id,)) if radio_id else db.execute("DELETE FROM %s" % t)
                n += cur.rowcount
        self.note("warning", "cleared %s%s: %d rows" % (what, (" of " + radio_id) if radio_id else "", n), "upkeep")
        return n

    def counts(self):
        return {k: self.store._one("SELECT COUNT(*) AS n FROM %s" % v[0])["n"] for k, v in CLEARS.items()}

    def about(self, version, build, api, started):
        parts = []
        for name in PARTS:
            try:
                parts.append({"name": name, "version": importlib.metadata.version(name)})
            except importlib.metadata.PackageNotFoundError:
                pass
        return {"version": version, "build": build, "api": api, "license": "GPL-3.0-only", "python": platform.python_version(), "system": "%s %s" % (platform.system(), platform.machine()),
                "uptime_s": int(time.time() - started), "database_step": self.store.version(), "parts": parts,
                "page_parts": ["Svelte", "MapLibre GL JS", "uPlot", "emoji-picker-element", "mgrs", "jsQR"]}

    def snapshot(self, about):
        """What someone helping with a fault needs, and nothing secret: no connection addresses, keys, names of people, messages or positions."""
        rad = []
        for r in self.store.radios():
            p = self.radios.host.get(r["id"])
            st = p.status if p else {}
            rad.append({"id": r["id"], "protocol": r["protocol"], "connection_kind": str(r["conn"]).split(":")[0], "enabled": bool(r["enabled"]), "state": st.get("state"),
                        "error": st.get("error"), "restarts": p.restarts if p else 0, "capabilities": (p.about if p else {}).get("capabilities"),
                        "nodes": self.store._one("SELECT COUNT(*) AS n FROM nodes WHERE radio_id=?", (r["id"],))["n"],
                        "packets_1h": self.store._one("SELECT COUNT(*) AS n FROM packets WHERE radio_id=? AND t>=?", (r["id"], time.time() - 3600))["n"]})
        conf = dict(self.conf, places=len(self.conf["places"]), blocked=len(self.conf["blocked"]), mecp=dict(self.conf["mecp"], blocked=len(self.conf["mecp"]["blocked"])),
                    alerts=dict(self.conf["alerts"], callsigns=len(self.conf["alerts"]["callsigns"])))
        return {"meshfu_snapshot": 1, "t": time.time(), "about": about, "radios": rad, "rows": self.counts(), "settings": conf, "dark": bool(self.is_dark()),
                "plugins": [p["id"] for p in self.store.plugin_rows() if p["enabled"]], "alerts": list(self.alerts)[:30], "log": self.log(limit=800)}

    def bundle(self, about):
        """The snapshot and the log in one zip, to hand to whoever is helping."""
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("README.txt", "MeshFu support bundle, %s.\nsnapshot.json: versions, radio states, row counts and settings.\nlog.txt: the server log held in memory.\n"
                       "It holds no keys, passwords, messages or positions. The log can name radios and nodes: read it before sending it on.\n" % time.strftime("%Y-%m-%d %H:%M"))
            z.writestr("snapshot.json", json.dumps(self.snapshot(about), indent=1, default=str))
            z.writestr("log.txt", self.log_text())
        return buf.getvalue()
