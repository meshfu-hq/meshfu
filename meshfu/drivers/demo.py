"""A simulated radio, for trying the program and for the tests. Options: {"period": seconds between simulated packets,
"leak": True to start a thread per tick and never end it (to test that the host kills a leaking driver)}."""
import base64, hashlib, itertools, json, random, threading, time

from .base import Driver, RadioError, fingerprint

PUBLISHED = hashlib.sha256(b"#meshfu").digest()[:16]   # the MeshFu channel's key (docs/MESHFU-CHANNEL.md)

NAMES = [("Alpha", "ALFA"), ("Bravo", "BRVO"), ("Charlie", "CHAR"), ("Delta", "DELT"), ("Echo", "ECHO")]
WORDS = ["at the bridge", "radio check", "all quiet", "moving to the hut", "copy", "battery low", "weather closing in"]


class DemoDriver(Driver):
    protocol, title, mark = "demo", "Demo", "DM"
    capabilities = ("channels", "direct", "position", "replies", "reactions", "waypoints", "acks_always")
    extras = ("send_waypoint", "delete_waypoint", "silence", "hear", "hear_node", "has_key", "add_contact", "read_contact", "contact_code", "asks", "key_of", "favorite",
              "remote_sections", "remote_settings", "remote_set", "remote_action")
    key_lengths = (16, 32)
    node_tools = (("position", "Request position"), ("nodeinfo", "Request its key"))
    actions = (("reboot", "Restart radio", "Restart this radio now?"),)
    backup_parts = (("channels", "Channels and keys"), ("owner", "Name"))

    def start(self):
        self._stop = threading.Event()
        self._seq = itertools.count(1000)
        self.rnd = random.Random(self.conn)
        self.me = {"id": "!demo0000", "name": "Demo base", "pki": bool(self.options.get("pki"))}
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
        hops = self.rnd.randrange(3)
        # the nodes it came through, as a radio that reports a route does (MeshCore's path); its own random numbers, so the rest stays as it was
        self._paths = getattr(self, "_paths", None) or random.Random(str(self.conn) + "/path")
        path = self._paths.sample([self._nid(j) for j in range(len(NAMES)) if j != i], hops) if hops else None
        self.emit("packet", dict({"t": time.time(), "dir": "rx", "via": "radio", "src": self._nid(i), "dst": "^all", "channel": 0, "kind": kind,
                                  "packet_id": next(self._seq), "hops": hops, "hop_limit": 3, "snr": round(self.rnd.uniform(-12, 9), 1),
                                  "rssi": self.rnd.randrange(-120, -60), "raw_b64": base64.b64encode(raw).decode(), "facts": facts,
                                  **({"info": {"path": path}} if path else {})}, **more))

    def _run(self):
        while self.options.get("needs_position") and not getattr(self, "_placed", False):    # as an online aircraft source: nothing to ask for
            self.set_state("connecting", "Waiting for a position.")                          # until it is told where the server is
            if self._stop.wait(0.1):
                return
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
        if peer and peer in self._stale():                                                   # the radio dropped this node from its list unnoticed:
            self._stale().discard(peer)                                                      # it refuses, and only then is it known here
            ack = "failed: PKI_SEND_FAIL_PUBLIC_KEY"
        elif peer and not self.has_key(peer):                                                # as newer Meshtastic firmware: no key, nothing sent
            raise RadioError("The radio refused it: PKI_SEND_FAIL_PUBLIC_KEY")
        if peer and self.options.get("nokey") and peer not in getattr(self, "_keyed", set()):     # as a Meshtastic node that has not met this radio yet
            self._keyed = getattr(self, "_keyed", set()) | {peer}
            ack = "failed: PKI_UNKNOWN_PUBKEY"
        if text.startswith("[no word]"):                                                     # as a radio that took a text and never said what became of it
            return {"packet_id": pid, "from_id": self.me["id"], "from_name": self.me["name"]}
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

    def regions(self):
        return [{"id": "demo", "name": "Demo region", "values": {"name": "Demo default"}, "source": "MeshFu's demo radio."}]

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

    # ---- keys for direct messages, as newer Meshtastic firmware (options: {"pki": true} to need them, {"silent": [node,
    # ...]} for nodes that never answer "Request its key")
    def _stale(self):
        """Nodes this program believes the radio has a key for, though the radio has dropped them (option "stale")."""
        if not hasattr(self, "_stale_nodes"):
            self._stale_nodes = set(self.options.get("stale") or ())
        return self._stale_nodes

    def has_key(self, node_id):
        return not self.options.get("pki") or node_id in getattr(self, "_keys", set()) or node_id in self._stale()

    def add_contact(self, node_id, user):
        if not (user or {}).get("public_key"):
            raise RadioError("That node's key is not known.")
        self._keys = getattr(self, "_keys", set()) | {node_id}
        self.__dict__.setdefault("_put", {})[node_id] = user["public_key"]
        return True

    def favorite(self, node_id, on=True):
        """Mark a node as a favorite in the radio's own list: "set", "already", or "absent" (not in the radio's list)."""
        if self.options.get("base"):                     # as a Meshtastic radio in the Client Base role
            raise RadioError("This radio is a Client Base: there a favorite is a node whose messages it always passes on, so MeshFu sets none.")
        favs = self.__dict__.setdefault("_favs", set())
        if node_id in (self.options.get("absent") or ()):
            return "absent"
        if (node_id in favs) == bool(on):
            return "already"
        (favs.add if on else favs.discard)(node_id)
        self.marks = getattr(self, "marks", 0) + 1
        return "set"

    def key_of(self, node_id):
        """For the tests: the key last put into this radio for a node."""
        return self.__dict__.get("_put", {}).get(node_id)

    # ---- contact codes, as Meshtastic's contact links: a link with a node's name and key (a stand-in form of its own)
    CODE = "meshfu-demo://v/#"

    @classmethod
    def code_for(cls, node_id, long_name="", short_name="", key=None):
        key = key or base64.b64encode(bytes(32 * [int(node_id[-2:], 16)])).decode()
        body = json.dumps({"node_id": node_id, "long_name": long_name, "short_name": short_name, "public_key": key}, separators=(",", ":")).encode()
        return cls.CODE + base64.urlsafe_b64encode(body).decode().rstrip("=")

    def read_contact(self, text):
        text = str(text or "").strip()
        if not text.startswith(self.CODE):
            raise RadioError("That is not a demo contact code.")
        try:
            b64 = text[len(self.CODE):]
            c = json.loads(base64.urlsafe_b64decode(b64 + "=" * (-len(b64) % 4)))
            return {"node_id": str(c["node_id"]), "long_name": str(c.get("long_name") or ""), "short_name": str(c.get("short_name") or ""),
                    "hw": "DEMO", "role": "CLIENT", "public_key": str(c["public_key"])}
        except (ValueError, KeyError, TypeError):
            raise RadioError("That contact code could not be read: part of it is missing or changed.")

    def contact_code(self, node_id=None):
        nid = node_id or self.me["id"]
        name = self.me["name"] if nid == self.me["id"] else next((n for i, (n, _) in enumerate(NAMES) if self._nid(i) == nid), "")
        return {"link": self.code_for(nid, name, name[:4].upper()), "node_id": nid, "name": name}

    def hear_node(self, node_id, key, via="radio"):
        """For the tests: act as if a node's details were heard, with this key, over the air or through MQTT."""
        self.emit("packet", {"t": time.time(), "dir": "rx", "via": via, "src": node_id, "dst": "^all", "kind": "nodeinfo", "packet_id": next(self._seq),
                             "facts": [{"fact": "node", "node_id": node_id, "public_key": key}]})
        return True

    def asks(self):
        """For the tests: how many times a node was asked for its details."""
        return getattr(self, "asked", 0)

    def node_tool(self, name, node_id):
        if name == "nodeinfo":
            self.asked = getattr(self, "asked", 0) + 1
            if node_id not in (self.options.get("silent") or ()):
                def answer():
                    self._keys = getattr(self, "_keys", set()) | {node_id}
                    key = base64.b64encode(bytes(32 * [int(node_id[-2:], 16)])).decode()
                    self.emit("packet", {"t": time.time(), "dir": "rx", "via": "radio", "src": node_id, "dst": self.me["id"], "kind": "nodeinfo",
                                         "packet_id": next(self._seq), "facts": [{"fact": "node", "node_id": node_id, "public_key": key}]})
                threading.Timer(float(self.options.get("answer_after", 0.3)), answer).start()
            return "Sent this radio's details and asked for its own, which carry its key. The answer can take a minute, and a node answers such a request only now and then."
        if name != "position":
            raise RadioError("Unknown request.")
        threading.Timer(0.05, lambda: self.emit("tool", {"tool": name, "node_id": node_id, "ok": True, "text": "position received", "t": time.time()})).start()
        return "Position requested."

    # ---- pretend remote settings of other nodes (as the Meshtastic radio's): every demo node lists this radio as an
    # administrator except Charlie, which refuses, as a node without this radio's key does
    REMOTE = {"device": ("Device", [("device.role", "Role", "choice", 0, [[0, "Client"], [1, "Client mute"], [2, "Router"], [4, "Repeater"]])]),
              "position": ("Position", [("position.position_broadcast_secs", "Position sent every (s)", "number", 900, None),
                                        ("position.gps_enabled", "GPS on", "bool", True, None)]),
              "telemetry": ("Telemetry", [("telemetry.device_update_interval", "Device readings every (s)", "number", 1800, None),
                                          ("telemetry.environment_measurement_enabled", "Environment sensor", "bool", False, None)]),
              "lora": ("LoRa", [("lora.hop_limit", "Hop limit", "number", 3, None)]),
              "security": ("Security", [("security.is_managed", "Managed remotely", "bool", False, None)])}

    def remote_sections(self):
        return [[k, v[0]] for k, v in self.REMOTE.items()]

    def _remote_node(self, node_id, section):
        if node_id == self.me["id"]:
            raise RadioError("That node is this radio itself. Use its own settings page.")
        if section not in self.REMOTE:
            raise RadioError("Unknown section.")
        if node_id == self._nid(2):
            raise RadioError("The node did not respond (timed out). It responds only to a radio whose key it lists as an administrator.")
        store = self.__dict__.setdefault("_remote", {})
        return store.setdefault(node_id, {f[0]: f[3] for sec in self.REMOTE.values() for f in sec[1]})

    def remote_settings(self, node_id, section):
        vals = self._remote_node(node_id, section)
        out = []
        for key, label, kind, _, choices in self.REMOTE[section][1]:
            f = {"key": key, "label": label, "kind": kind, "value": vals[key], "section": self.REMOTE[section][0]}
            if choices:
                f["choices"] = choices
            if kind == "number":
                f.update(min=0, max=86400)
            out.append(f)
        return out

    def remote_set(self, node_id, section, values):
        vals = self._remote_node(node_id, section)
        known = {f[0]: f for f in self.REMOTE[section][1]}
        changed = []
        for k, v in (values or {}).items():
            if k not in known:
                raise RadioError("Unknown setting: %s" % k)
            if vals[k] != v:
                vals[k] = v
                changed.append(known[k][1])
        return changed

    def remote_action(self, node_id, name):
        if name not in ("reboot", "shutdown"):
            raise RadioError("Unknown action.")
        self._remote_node(node_id, "device")
        return "Requested it to %s in 5 seconds." % ("restart" if name == "reboot" else "shut down")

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
        self._placed = True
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
