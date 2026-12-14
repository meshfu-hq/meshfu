"""The Provisioner plugin: getting a device ready for the field without typing anything into it. No firmware is
written here: this hands a device what it should KNOW, not what it runs.

  kit        a named bundle an administrator puts together once: the channels (from the key library), the mesh role the
             device should have, the region and modem preset, the TAK server with a team and a role, and map files
  sheet      one page per person or device, made from a kit, to print or to show on a screen: who it is for, the roles,
             and QR codes. One QR code sets every channel of the kit (and the region and preset) in the Meshtastic app;
             one enrolls ATAK, iTAK or WinTAK with the TAK server (a user is made for it); one per map file downloads
             it; one opens MeshFu. A sheet is as good as the keys it holds: it is logged, and it says so on its face
  write      the same kit written straight into a radio connected to this server: name, role, region, preset, channels

Map files and TAK packages are fetched by the device through a link that works for a day and needs no sign-in: the
link itself is the secret, and only what was put on that sheet is behind it.

A Meshtastic QR code cannot carry a device's role (the app's own format has no place for it), so on a sheet the role is
printed for the person to set; the direct write sets it.
"""
import base64, glob, os, re, secrets, time
from urllib.parse import quote

from .library import qr_svg

MESH_ROLES = [("CLIENT", "Client"), ("CLIENT_MUTE", "Client, does not relay"), ("CLIENT_HIDDEN", "Client, hidden"), ("TRACKER", "Tracker"), ("SENSOR", "Sensor"),
              ("TAK", "TAK"), ("TAK_TRACKER", "TAK tracker"), ("ROUTER", "Router"), ("ROUTER_LATE", "Router, relays last"), ("CLIENT_BASE", "Client base")]
TAK_TEAMS = ["White", "Yellow", "Orange", "Magenta", "Red", "Maroon", "Purple", "Dark Blue", "Blue", "Cyan", "Teal", "Green", "Dark Green", "Brown"]
TAK_ROLES = ["Team Member", "Team Lead", "HQ", "Sniper", "Medic", "Forward Observer", "RTO", "K9"]
REGIONS = ["", "US", "EU_433", "EU_868", "CN", "JP", "ANZ", "KR", "TW", "RU", "IN", "NZ_865", "TH", "UA_433", "UA_868", "MY_433", "MY_919", "SG_923", "LORA_24", "BR_902", "PH_915"]
PRESETS = ["", "LONG_FAST", "LONG_SLOW", "LONG_MODERATE", "MEDIUM_FAST", "MEDIUM_SLOW", "SHORT_FAST", "SHORT_SLOW", "SHORT_TURBO"]
MAX_KITS, MAX_CHANNELS, LINK_S = 40, 8, 24 * 3600
NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 _.-]{0,29}$")


HERE = "sifutak"                                  # the "server" of a kit that is this server itself: SifuTAK's own (services/tak.py)


class ProvisionError(Exception):
    pass


def channel_set_url(channels, region="", preset=""):
    """The link the Meshtastic app reads to set EVERY channel at once (and, when given, the region and modem preset).
    channels: [(name, key bytes)], the first one primary. Returns None where the Meshtastic library is not installed."""
    try:
        from meshtastic.protobuf import apponly_pb2, config_pb2
    except ImportError:
        return None
    cs = apponly_pb2.ChannelSet()
    for name, key in channels:
        ch = cs.settings.add()
        ch.name, ch.psk = name.encode()[:11].decode("utf-8", "ignore"), bytes(key)
    if region or preset:
        lora = config_pb2.Config.LoRaConfig()
        lora.use_preset, lora.tx_enabled = True, True
        if region:
            lora.region = config_pb2.Config.LoRaConfig.RegionCode.Value(region)
        if preset:
            lora.modem_preset = config_pb2.Config.LoRaConfig.ModemPreset.Value(preset)
        cs.lora_config.CopyFrom(lora)
    return "https://meshtastic.org/e/#" + base64.urlsafe_b64encode(cs.SerializeToString()).decode().rstrip("=")


class Provision:
    def __init__(self, store, library, takadmin, maps, radios):
        self.store, self.library, self.takadmin, self.maps, self.radios = store, library, takadmin, maps, radios
        self.links = {}                             # token -> {"files": [(name, path, media type)], "until": t}
        self._sweep()

    def _sweep(self):
        """Drop links that are over, and delete the TAK packages written for them: they hold a user's credentials and
        the sheet promises them for a day only. At start-up (no links known yet) packages older than a day go too."""
        now = time.time()
        for v in [v for v in self.links.values() if v["until"] <= now]:
            for _n, path, _k in v["files"]:
                if re.fullmatch(r"provision-[0-9a-f]{12}\.zip", os.path.basename(path)):      # never a map file
                    try:
                        os.remove(path)
                    except OSError:
                        pass
        self.links = {k: v for k, v in self.links.items() if v["until"] > now}
        folder = getattr(self.takadmin, "data_dir", "") if self.takadmin is not None else ""
        if folder and isinstance(folder, str):
            live = {p for v in self.links.values() for _n, p, _k in v["files"]}
            for path in glob.glob(os.path.join(folder, "provision-*.zip")):
                try:
                    if path not in live and os.path.getmtime(path) < now - LINK_S:
                        os.remove(path)
                except OSError:
                    pass

    # ---- kits
    def conf(self):
        return dict({"kits": []}, **(self.store.pref("provision") or {}))

    def _here(self):
        """This server as a TAK server for devices: there when TAK devices is enabled and lets them in over TLS."""
        tak = getattr(self, "tak", None)
        return bool(tak and tak.allowed() and tak.conf["serve"]["on"] and tak.conf["serve"].get("tls"))

    def view(self):
        servers = [{"id": s["id"], "name": s["name"], "kind": s["kind"]} for s in self.takadmin.conf()["servers"] if s["kind"] in ("official", "opentakserver", "freetakserver")]
        if self._here():
            servers.insert(0, {"id": HERE, "name": "This server (SifuTAK)", "kind": HERE})
        return {"kits": self.conf()["kits"], "library": [{"id": r["id"], "name": r["name"]} for r in self.library.list(keys=False)], "servers": servers,
                "maps": [f for f in self.maps.exports() if f["kind"] == "mbtiles"], "mesh_roles": [list(r) for r in MESH_ROLES], "tak_teams": TAK_TEAMS, "tak_roles": TAK_ROLES,
                "regions": REGIONS, "presets": PRESETS}

    def save_kit(self, body):
        name = " ".join(str(body.get("name") or "").split())[:40]
        if not name:
            raise ProvisionError("Enter a kit name.")
        known = {r["id"] for r in self.library.list(keys=False)}
        channels = [int(c) for c in (body.get("channels") or []) if str(c).lstrip("-").isdigit() and int(c) in known][:MAX_CHANNELS]
        role = body.get("mesh_role") if body.get("mesh_role") in dict(MESH_ROLES) else "CLIENT"
        region, preset = (body.get("region") if body.get("region") in REGIONS else ""), (body.get("preset") if body.get("preset") in PRESETS else "")
        tak = body.get("tak") if isinstance(body.get("tak"), dict) else {}
        server = str(tak.get("server") or "")
        if server and server != HERE and server not in {s["id"] for s in self.takadmin.conf()["servers"]}:
            raise ProvisionError("That TAK server is no longer in the list.")
        files = {f["file"] for f in self.maps.exports()}
        kit = {"id": str(body.get("id") or "") or "k" + secrets.token_hex(5), "name": name, "channels": channels, "mesh_role": role, "region": region, "preset": preset,
               "tak": {"server": server, "team": tak.get("team") if tak.get("team") in TAK_TEAMS else "Cyan", "role": tak.get("role") if tak.get("role") in TAK_ROLES else "Team Member"},
               "maps": [m for m in (body.get("maps") or []) if m in files][:6], "note": " ".join(str(body.get("note") or "").split())[:200]}
        c = self.conf()
        kits = [k for k in c["kits"] if k["id"] != kit["id"]] + [kit]
        if len(kits) > MAX_KITS:
            raise ProvisionError("There are %d kits already; remove one first." % MAX_KITS)
        self.store.set_pref("provision", dict(c, kits=sorted(kits, key=lambda k: k["name"].lower())))
        return kit

    def remove_kit(self, kit_id):
        c = self.conf()
        self.store.set_pref("provision", dict(c, kits=[k for k in c["kits"] if k["id"] != kit_id]))

    def _kit(self, kit_id):
        kit = next((k for k in self.conf()["kits"] if k["id"] == kit_id), None)
        if not kit:
            raise ProvisionError("That kit no longer exists.")
        return kit

    def _channels(self, kit):
        out = []
        for cid in kit["channels"]:
            row = self.library.get(cid)
            if row:
                out.append((row["name"], base64.b64decode(row["key_b64"])))
        return out

    # ---- a sheet
    def sheet(self, kit_id, who, base_url, with_tak=True):
        """Everything one device or person is handed, with the QR codes drawn. Makes the TAK user when the kit names a server."""
        kit = self._kit(kit_id)
        who = " ".join(str(who or "").split())
        if not NAME.match(who):
            raise ProvisionError("Give the person or device a name of up to 30 letters, digits, spaces, dots, dashes or underscores.")
        base_url = str(base_url or "").rstrip("/")
        if not re.match(r"^https?://[A-Za-z0-9.\-\[\]:]+$", base_url):
            raise ProvisionError("The address of this MeshFu, as the device reaches it, is needed for the links.")
        out = {"kit": kit["name"], "who": who, "t": time.time(), "note": kit["note"], "mesh": None, "tak": None, "maps": [],
               "page": {"url": base_url + "/", "qr": qr_svg(base_url + "/")}}
        channels = self._channels(kit)
        role = dict(MESH_ROLES)[kit["mesh_role"]]
        if channels or kit["region"] or kit["preset"]:
            url = channel_set_url(channels, kit["region"], kit["preset"])
            out["mesh"] = {"role": role, "region": kit["region"], "preset": kit["preset"].replace("_", " ").title() if kit["preset"] else "", "channels": [n for n, _k in channels],
                           "qr": qr_svg(url) if url else "", "replaces": True,
                           "meshcore": [{"name": n, "qr": qr_svg("meshcore://channel/add?name=%s&secret=%s" % (quote(n, safe=""), k.hex()))} for n, k in channels if len(k) == 16]}
        else:
            out["mesh"] = {"role": role, "region": "", "preset": "", "channels": [], "qr": "", "replaces": False, "meshcore": []}
        files = []
        if kit["tak"]["server"] and with_tak:
            out["tak"] = self._tak(kit, who, files, base_url)
        for name in kit["maps"]:
            try:
                files.append((name, self.maps.export_path(name), "application/vnd.mapbox-vector-tile" if False else "application/octet-stream"))
            except Exception:
                continue
        if files:
            token = secrets.token_urlsafe(18)
            self._sweep()
            self.links[token] = {"files": files, "until": time.time() + LINK_S}
            for i, (name, _path, _kind) in enumerate(files):
                url = "%s/provision/get/%s/%d" % (base_url, token, i)
                row = {"name": name, "url": url, "qr": qr_svg(url)}
                if out["tak"] and name == out["tak"].get("package_name"):
                    out["tak"]["package"] = row
                else:
                    out["maps"].append(row)
            out["links_until"] = time.time() + LINK_S
        return out

    def _tak(self, kit, who, files, base_url=""):
        """The TAK part of a sheet: a user on the kit's server for this person, and how their device joins."""
        ta, sid = self.takadmin, kit["tak"]["server"]
        user = re.sub(r"[^A-Za-z0-9_]", "_", who)[:30]
        if sid == HERE:                              # this server itself: the device's own package, fetched by the sheet's code
            if not self._here():
                raise ProvisionError("This server does not let TAK devices connect with certificates now. Enable that under TAK devices first.")
            from urllib.parse import urlsplit
            try:
                data = self.tak.package(user, urlsplit(base_url).hostname)
            except ValueError as e:
                raise ProvisionError(str(e))
            path = os.path.join(ta.data_dir, "provision-%s.zip" % secrets.token_hex(6))
            with open(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as fh:
                fh.write(data)
            name = "%s-tak.zip" % user
            files.append((name, path, "application/zip"))
            return {"server": "SifuTAK", "host": urlsplit(base_url).hostname or "", "team": kit["tak"]["team"], "role": kit["tak"]["role"], "user": user, "enroll": None, "package": None,
                    "package_name": name, "how": "Scan the code, save the package and import it in the TAK app (ATAK: Import Manager). It holds this device's own certificate: "
                                                 "hand it to nobody else. Then set the team color and role in the device's own settings."}
        s = ta._server(sid)
        out = {"server": s["name"], "host": s.get("host") or "", "team": kit["tak"]["team"], "role": kit["tak"]["role"], "user": user, "enroll": None, "package": None, "how": ""}
        if s["kind"] == "official":
            made = ta.user_set(sid, user)
            out["enroll"], out["how"] = ta.enroll_code(sid, user, made.get("password") or ""), "ATAK: Settings, Network Preferences, TAK Servers, scan the code. iTAK: Settings, Network, Servers, scan."
        elif s["kind"] == "opentakserver":
            made = ta.ots_user_set(sid, user)
            out["enroll"], out["how"] = ta.enroll_code(sid, user, made.get("password") or ""), "ATAK: Settings, Network Preferences, TAK Servers, scan the code. iTAK: Settings, Network, Servers, scan."
        else:
            row = ta.fts_user_add(sid, user, team=kit["tak"]["team"])
            _name, data = ta.fts_package(sid, row.get("uid") or row.get("id") or "")
            path = os.path.join(ta.data_dir, "provision-%s.zip" % secrets.token_hex(6))
            with open(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as fh:
                fh.write(data)
            out["package_name"] = "%s-tak.zip" % user
            files.append((out["package_name"], path, "application/zip"))
            out["how"] = "Download the package to the device and import it: ATAK, Import Manager, Local SD. Set the team color and role in the device's own settings."
        if out["enroll"]:
            out["enroll"] = {"qr": out["enroll"]["qr"], "host": out["enroll"]["host"], "enroll_port": out["enroll"]["enroll_port"], "stream_port": out["enroll"]["stream_port"]}
            out["how"] += " Then set the team color and role in the device's own settings."
        return out

    def fetch(self, token, index):
        """A file behind a sheet's link: (name, path, media type), or None when the link is unknown or over."""
        self._sweep()
        link = self.links.get(token)
        if not link or link["until"] < time.time() or not 0 <= index < len(link["files"]):
            return None
        return link["files"][index]

    # ---- straight into a radio connected to this server
    async def write(self, kit_id, radio_id, who):
        """Name, role, region, preset and channels of the kit, written to the radio. Returns what was done, in words."""
        kit = self._kit(kit_id)
        p = self.radios.proc(radio_id)
        if (p.status or {}).get("state") != "connected":
            raise ProvisionError("That radio is not connected.")
        have = {f["key"]: f for f in await p.call("settings", timeout=60)}
        values, done, skipped = {}, [], []
        who = " ".join(str(who or "").split())[:39]
        for key, value, words in (("long_name", who, "name"), ("name", who, "name"), ("device.role", kit["mesh_role"], "role"), ("lora.region", kit["region"], "region"),
                                  ("lora.modem_preset", kit["preset"], "modem preset")):
            if not value:
                continue
            if key in have:
                values[key] = value
            elif key not in ("long_name", "name"):
                skipped.append(words)
        if values:
            await p.call("set_settings", timeout=120, values=values)
            done += sorted({"name" if k in ("long_name", "name") else k.split(".")[-1].replace("_", " ") for k in values})
        channels = self._channels(kit)
        for i, (name, key) in enumerate(channels):
            await self.radios.set_channel(radio_id, i, name, base64.b64encode(key).decode())
        if channels:
            done.append("%d channel%s" % (len(channels), "" if len(channels) == 1 else "s"))
        return {"done": done, "skipped": sorted(set(skipped)), "channels": [n for n, _k in channels]}
