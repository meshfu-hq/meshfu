"""A simulated radio, for trying the program and for the tests. Options: {"period": seconds between simulated packets,
"leak": True to start a thread per tick and never end it (to test that the host kills a leaking driver)}."""
import base64, hashlib, itertools, random, threading, time

from .base import Driver, RadioError, fingerprint

PUBLISHED = hashlib.sha256(b"#meshfu").digest()[:16]   # the MeshFu channel's key (docs/MESHFU-CHANNEL.md)

NAMES = [("Alpha", "ALFA"), ("Bravo", "BRVO"), ("Charlie", "CHAR"), ("Delta", "DELT"), ("Echo", "ECHO")]
WORDS = ["at the bridge", "radio check", "all quiet", "moving to the hut", "copy", "battery low", "weather closing in"]


class DemoDriver(Driver):
    protocol, title, mark = "demo", "Demo", "DM"
    capabilities = ("channels", "direct", "position", "replies", "reactions", "waypoints")
    extras = ("send_waypoint", "delete_waypoint", "silence", "hear")
    key_lengths = (16, 32)
    node_tools = (("position", "Request position"),)
    actions = (("reboot", "Restart radio", "Restart this radio now?"),)
    backup_parts = (("channels", "Channels and keys"), ("owner", "Name"))

    def start(self):
        self._stop = threading.Event()
        self._seq = itertools.count(1000)
        self.rnd = random.Random(self.conn)
        self.me = {"id": "!demo0000", "name": "Demo base"}
        self._chans = {0: ("", b"\x01"), 1: ("Hikers", bytes(range(16)))}
        self.set_state("connecting")
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def stop(self):
        self._stop.set()
        self.set_state("disconnected")

    def _nid(self, i):
        return "!demo%04x" % (i + 1)

    def _packet(self, i, kind, facts, **more):
        raw = bytes(self.rnd.randrange(256) for _ in range(24))
        self.emit("packet", dict({"t": time.time(), "dir": "rx", "via": "radio", "src": self._nid(i), "dst": "^all", "channel": 0, "kind": kind,
                                  "packet_id": next(self._seq), "hops": self.rnd.randrange(3), "hop_limit": 3, "snr": round(self.rnd.uniform(-12, 9), 1),
                                  "rssi": self.rnd.randrange(-120, -60), "raw_b64": base64.b64encode(raw).decode(), "facts": facts}, **more))

    def _run(self):
        self.set_state("connected")
        period = float(self.options.get("period", 5))
        for i, (long_name, short) in enumerate(NAMES):
            self._packet(i, "nodeinfo", [{"fact": "node", "node_id": self._nid(i), "long_name": long_name, "short_name": short, "hw": "DEMO", "role": "CLIENT"}])
            self._packet(i, "position", [{"fact": "position", "node_id": self._nid(i), "lat": 47.0 + i * 0.01, "lon": 8.0 + i * 0.01, "alt": 300, "precision": 32}])
        while not self._stop.wait(period):
            if self.options.get("leak"):
                threading.Thread(target=time.sleep, args=(3600,), daemon=True).start()
            i = self.rnd.randrange(len(NAMES))
            nid, name = self._nid(i), NAMES[i][0]
            pick = self.rnd.random()
            if pick < 0.4:
                self._packet(i, "text", [{"fact": "node", "node_id": nid}, {"fact": "message", "direction": "rx", "channel": 0, "from_id": nid, "from_name": name, "text": self.rnd.choice(WORDS)}])
            elif pick < 0.7:
                self._packet(i, "position", [{"fact": "position", "node_id": nid, "lat": 47.0 + i * 0.01 + self.rnd.uniform(-.002, .002), "lon": 8.0 + i * 0.01, "precision": 32}])
            else:
                self._packet(i, "telemetry", [{"fact": "node", "node_id": nid, "battery": self.rnd.randrange(20, 100)},
                                              {"fact": "metric", "node_id": nid, "values": {"battery": self.rnd.randrange(20, 100), "voltage": 3.9}}])

    def send_text(self, text, channel=0, peer=None, reply_to=None, emoji=False):
        if self.state != "connected":
            raise RadioError("The radio is not connected.")
        if len(text.encode()) > self.max_text:
            raise RadioError("That message is too long for one packet.")
        pid = next(self._seq)
        ack = "delivered" if peer else "sent"
        if peer and self.options.get("nokey") and peer not in getattr(self, "_keyed", set()):     # as a Meshtastic node that has not met this radio yet
            self._keyed = getattr(self, "_keyed", set()) | {peer}
            ack = "failed: PKI_UNKNOWN_PUBKEY"
        threading.Timer(0.05, lambda: self.emit("packet", {"t": time.time(), "dir": "rx", "via": "radio", "src": peer or "^all", "dst": self.me["id"], "kind": "routing",
                                                           "packet_id": next(self._seq), "facts": [{"fact": "ack", "packet_id": pid, "ack": ack}]})).start()
        return {"packet_id": pid, "from_id": self.me["id"], "from_name": self.me["name"]}

    def channels(self):
        out = []
        for i in range(4):
            used = i in self._chans
            name, key = self._chans.get(i, ("", b""))
            private = used and len(key) > 1 and bytes(key) != PUBLISHED          # the MeshFu channel's key is public
            out.append({"index": i, "used": used, "name": name, "primary": i == 0, "private": private, "precision": None,
                        "key_b64": base64.b64encode(key).decode() if used else "", "fp": fingerprint(key) if used else "",
                        "title": "Demo (public)" if used and not name else ""})
        return out

    def set_channel(self, index, name, key_b64, precision=None):
        key = base64.b64decode(key_b64 or "")
        self.check_channel(name, key)
        if not 0 <= int(index) < 4:
            raise RadioError("The demo radio has slots 0 to 3.")
        self._chans[int(index)] = (name, key)
        return self.channels()

    def clear_channel(self, index):
        if int(index) not in self._chans or int(index) == 0:
            raise RadioError("Slot %d cannot be removed." % int(index))
        del self._chans[int(index)]
        return self.channels()

    def hear(self, text, channel=0, name="Alpha"):
        """For the tests: act as if a channel message was heard."""
        i = [n for n, _ in NAMES].index(name)
        self._packet(i, "text", [{"fact": "message", "direction": "rx", "channel": channel, "from_id": self._nid(i), "from_name": name, "text": text}], channel=channel)
        return True

    def settings(self):
        return [{"key": "name", "section": "Names", "label": "Name", "kind": "text", "value": self.me["name"], "max": 20},
                {"key": "wifi_psk", "section": "Network", "label": "Wi-Fi password", "kind": "text", "value": "", "kept": True, "max": 60}]

    def set_settings(self, values):
        if set(values) - {"name", "wifi_psk"}:
            raise RadioError("Unknown setting.")
        if "name" in values:
            if not str(values["name"]).strip():
                raise RadioError("Name must be 1 to 20 characters.")
            self.me = dict(self.me, name=str(values["name"]).strip())
            self.emit("status", {"state": self.state, "error": self.error, "me": self.me})
            return ["names"]
        return []

    def silence(self, on):
        self.silent = bool(on)
        return "transmitter " + ("off" if on else "on")

    def action(self, name):
        if name != "reboot":
            raise RadioError("Unknown action.")
        return "The radio will restart shortly."

    def node_tool(self, name, node_id):
        if name != "position":
            raise RadioError("Unknown request.")
        threading.Timer(0.05, lambda: self.emit("tool", {"tool": name, "node_id": node_id, "ok": True, "text": "position received", "t": time.time()})).start()
        return "Position requested."

    def snapshot(self, with_private_key=False):
        snap = {"node_id": self.me["id"], "name": self.me["name"], "has_private_key": bool(with_private_key),
                "channels": [{"index": i, "name": n, "key_b64": base64.b64encode(k).decode()} for i, (n, k) in sorted(self._chans.items())]}
        if with_private_key:
            snap["private_key_b64"] = base64.b64encode(b"demo identity key").decode()
        return snap

    def restore(self, snap, parts):
        done = []
        if "channels" in parts:
            self._chans = {int(c["index"]): (c["name"], base64.b64decode(c["key_b64"])) for c in snap.get("channels") or []}
            done.append("channels")
        if "owner" in parts and snap.get("name"):
            self.me = dict(self.me, name=snap["name"])
            done.append("name")
        return done

    def forget_node(self, node_id):
        return True

    def set_position(self, lat, lon, alt=None):
        self.emit("packet", {"nolog": True, "t": time.time(), "facts": [{"fact": "position", "node_id": self.me["id"], "lat": lat, "lon": lon, "alt": alt, "precision": 32, "source": "station"}]})
        return True

    def send_waypoint(self, name, lat, lon, description="", icon="", expire_hours=24, channel=0, wp_id=None):
        if not str(name or "").strip():
            raise RadioError("A waypoint name must be 1 to 29 characters.")
        wid = int(wp_id or next(self._seq))
        self.emit("packet", {"t": time.time(), "dir": "tx", "src": self.me["id"], "dst": "^all", "channel": channel, "kind": "waypoint",
                             "facts": [{"fact": "waypoint", "wp_id": wid, "name": name, "description": description, "lat": float(lat), "lon": float(lon), "icon": icon[:1] or None,
                                        "expire": time.time() + float(expire_hours) * 3600, "from_id": self.me["id"]}]})
        return {"wp_id": wid}

    def delete_waypoint(self, wp_id, channel=0):
        self.emit("packet", {"nolog": True, "t": time.time(), "facts": [{"fact": "waypoint", "wp_id": int(wp_id), "lat": 0, "lon": 0, "deleted": True}]})
        return True

    CALLABLE = Driver.CALLABLE + ("hear",)
