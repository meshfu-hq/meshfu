"""Sensors: the readings nodes send besides their own health (temperature, humidity, pressure, power channels, air
quality, light, and whatever a wireless sensor receiver hears), for the Sensor manager under Network, and limits on
them that raise an alert (the same alerts as a node gone quiet: Upkeep and alerts).

A reading is one name (metrics.key) from one node of one radio. Left out: a node's own health (battery, voltage, air
time, uptime, packet counts: the Node manager shows those) and the tracks of aircraft and ships (ADS-B, AIS).

A limit says: alert when a reading goes below (or above) a value, for every node or for one. It alerts once when the
latest reading crosses it, and again only after the reading has come back within the limit.
"""
import re, secrets, time

DEVICE = {"battery", "battery_level", "voltage", "channel_utilization", "air_util_tx", "uptime_seconds", "snr", "rssi", "noise_floor"}
DEVICE_PREFIX = ("num_",)                          # packet and node counters of the radio itself
TRACKS = ("adsb", "ais")                           # radios whose readings are vehicle tracks, not sensors
RULES_MOST = 200
FRESH_S = 3 * 3600                                 # a reading older than this does not raise an alert


def is_sensor(key):
    return key not in DEVICE and not key.startswith(DEVICE_PREFIX)


class Sensors:
    def __init__(self, store, upkeep=None, protocol_of=None):
        self.store, self.upkeep = store, upkeep
        self.protocol_of = protocol_of or (lambda rid: "")

    def _skip(self, radio_id):
        return self.protocol_of(radio_id) in TRACKS

    def readings(self, hours=24):
        """Every sensor reading heard in the last hours: radio, node, key, the latest value and its time, the lowest and
        highest, and how many."""
        since = time.time() - max(1, min(24 * 30, float(hours))) * 3600
        rows = self.store._all("SELECT radio_id, node_id, key, COUNT(*) AS n, MIN(value) AS lo, MAX(value) AS hi, MAX(t) AS t FROM metrics "
                               "WHERE t>=? GROUP BY radio_id, node_id, key", (since,))
        out = []
        for r in rows:
            if not is_sensor(r["key"]) or self._skip(r["radio_id"]):
                continue
            last = self.store._one("SELECT value FROM metrics WHERE radio_id=? AND node_id=? AND key=? AND t=?", (r["radio_id"], r["node_id"], r["key"], r["t"]))
            r["value"] = last["value"] if last else None
            out.append(r)
        return out

    def history(self, radio_id, node_id, key, hours=24):
        since = time.time() - max(1, min(24 * 30, float(hours))) * 3600
        return [[r["t"], r["value"]] for r in self.store._all("SELECT t, value FROM metrics WHERE radio_id=? AND node_id=? AND key=? AND t>=? ORDER BY t",
                                                             (radio_id, node_id, key, since))]

    # ---- limits
    def rules(self):
        r = self.store.pref("sensor_rules")
        return r if isinstance(r, list) else []

    def add_rule(self, body, who=""):
        rules = self.rules()
        if len(rules) >= RULES_MOST:
            raise ValueError("There are %d limits already: remove some first." % RULES_MOST)
        key = str(body.get("key") or "").strip()
        if not re.fullmatch(r"[a-z0-9_]{1,40}", key) or not is_sensor(key):
            raise ValueError("Choose a reading.")
        op = body.get("op")
        if op not in ("below", "above"):
            raise ValueError("Choose below or above.")
        try:
            value = float(body.get("value"))
        except (TypeError, ValueError):
            raise ValueError("Enter a value.")
        if value != value or abs(value) > 1e9:
            raise ValueError("Enter a value.")
        radio, node = str(body.get("radio") or "")[:40], str(body.get("node") or "")[:40]
        if bool(radio) != bool(node):
            raise ValueError("Choose a node, or every node.")
        rule = {"id": secrets.token_hex(5), "key": key, "op": op, "value": value, "radio": radio, "node": node,
                "name": str(body.get("name") or "").strip()[:60], "by": who, "t": time.time()}
        self.store.set_pref("sensor_rules", rules + [rule])
        return rule

    def remove_rule(self, rid):
        rules = self.rules()
        if not any(r["id"] == rid for r in rules):
            raise KeyError(rid)
        self.store.set_pref("sensor_rules", [r for r in rules if r["id"] != rid])
        if self.upkeep:
            self.upkeep._clear("sensor|%s|" % rid, set())

    def check(self, now=None):
        """Compare the latest readings with the limits; alert once per crossing. Returns the alerts raised."""
        now = now or time.time()
        raised, rules = [], self.rules()
        if not rules or not self.upkeep:
            return raised
        latest = [r for r in self.readings(hours=FRESH_S / 3600) if now - r["t"] <= FRESH_S]
        for rule in rules:
            out = set()
            for r in latest:
                if r["key"] != rule["key"] or (rule["node"] and (r["radio_id"], r["node_id"]) != (rule["radio"], rule["node"])) or r["value"] is None:
                    continue
                crossed = r["value"] < rule["value"] if rule["op"] == "below" else r["value"] > rule["value"]
                if not crossed:
                    continue
                key = "sensor|%s|%s|%s" % (rule["id"], r["radio_id"], r["node_id"])
                out.add(key)
                node = self.store.node(r["radio_id"], r["node_id"]) or {}
                who = node.get("nickname") or node.get("long_name") or r["node_id"]
                what = rule["name"] or r["key"].replace("_", " ")
                text = "%s: %s is %g, %s the limit of %g." % (who, what, round(r["value"], 2), "below" if rule["op"] == "below" else "above", rule["value"])
                row = self.upkeep.alert(key, "sensor", "attention", "Sensor limit", text, r["radio_id"], r["node_id"], once=True)
                if row:
                    raised.append(row)
            self.upkeep._clear("sensor|%s|" % rule["id"], out)     # back within the limit: it may alert again later
        return raised
