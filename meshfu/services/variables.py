"""One list of variables for every message MeshFu fills in before it is sent: quick responses, the rules of
Automation, and whatever else sends a text written ahead of time.

A variable is a name in braces, {node}, or in angle brackets, <node>; capitals do not matter. A name that is not on
the list is left as it is written. A variable that has no value where it is used (the signal of a message that was
never received, a place when the server has no position) is filled with "?" and named in what fill() gives back.

The list is VARIABLES below, and it is the only one: GET /api/variables serves it, and the page's Help shows it as
one table (Variables in messages, All variables). To add a variable: a line here with what it gives and an example,
and its value in Variables.values()."""
import math, re, time

# (name, group, what it gives, an example of what is filled in). This is the whole list, and the only one: the page's
# Help shows it as one table (Help, Variables in messages, All variables) and GET /api/variables serves it.
# Groups, in the order shown, each with its heading:
GROUPS = (("them", "The other node"), ("message", "The message"), ("here", "This server and its radio"), ("now", "The time"), ("event", "Automation rules"))
VARIABLES = (
    ("node", "them", "The name of the node the message is from, or of the node a rule is about.", "Alex's radio"),
    ("short", "them", "Its short name.", "ALX"),
    ("id", "them", "Its node ID.", "!a1b2c3d4"),
    ("hops", "them", "How many hops its message took to get here: direct, 1 hop, 2 hops. A message sent from here took 0 hops.", "2 hops"),
    ("snr", "them", "The signal-to-noise ratio its message was received with, in dB.", "-7.5 dB"),
    ("rssi", "them", "The signal strength its message was received with, in dBm.", "-98 dBm"),
    ("battery", "them", "Its battery level.", "87%"),
    ("distance", "them", "How far it is from this server, in the units chosen.", "6.6 km"),
    ("bearing", "them", "The direction from this server to it.", "NW (314°)"),
    ("node_coords", "them", "Its position.", "39.84000, -89.70000"),
    ("node_municipality", "them", "The municipality it is in.", "Riverton"),
    ("last_heard", "them", "The time it was last heard.", "13:58"),
    ("text", "message", "The text of the message being answered, or of the message that set off a rule.", "Anyone there?"),
    ("channel", "message", "The name of the channel the message is on.", "Family"),
    ("me", "here", "The name of the radio the message is sent from.", "Base"),
    ("me_short", "here", "That radio's short name.", "BASE"),
    ("me_id", "here", "That radio's node ID.", "!0a1b2c3d"),
    ("radio", "here", "The name MeshFu has for that radio.", "Roof"),
    ("municipality", "here", "The municipality this server is in.", "Springfield"),
    ("admin", "here", "The administrative division this server is in, by its letters.", "IL"),
    ("country", "here", "The country this server is in.", "United States"),
    ("coords", "here", "This server's position.", "39.79900, -89.64400"),
    ("grid", "here", "This server's Maidenhead grid locator.", "EM59et"),
    ("altitude", "here", "This server's altitude, in the units chosen.", "182 m"),
    ("time", "now", "The time now.", "14:05"),
    ("date", "now", "The date today.", "2026-01-31"),
    ("day", "now", "The day of the week.", "Saturday"),
    ("utc", "now", "The time now in UTC.", "19:05 UTC"),
    ("area", "event", "The area the rule is about, for a rule about entering or leaving an area.", "Camp"),
    ("value", "event", "The reading that set off the rule, for a rule about a reading such as a temperature.", "-4"),
)
NAMES = tuple(v[0] for v in VARIABLES)
ALIASES = {"name": "node", "town": "municipality", "position": "coords"}       # earlier names that still work
GROUP = {v[0]: v[1] for v in VARIABLES}
# what a plugin must be allowed before a group's variables are filled for it (plugin_host/host.py)
NEEDS_POSITION = ("distance", "bearing", "node_coords", "node_municipality")   # where the other node is
NEEDS_LOCATION = ("municipality", "admin", "country", "coords", "grid", "altitude", "distance", "bearing")     # where this server is
FIELD = re.compile(r"[{<]\s*([A-Za-z_]{1,24})\s*[}>]")
BLANK = "?"
COMPASS = ("N", "NE", "E", "SE", "S", "SW", "W", "NW")
# the place list keeps Canadian provinces by GeoNames' numbers: written as their usual two letters
CA_ADMIN = {"01": "AB", "02": "BC", "03": "MB", "04": "NB", "05": "NL", "07": "NS", "08": "ON", "09": "PE", "10": "QC", "11": "SK", "12": "YT", "13": "NT", "14": "NU"}
COUNTRY_AS = {"US": "United States", "GB": "United Kingdom", "RU": "Russia", "KR": "South Korea", "KP": "North Korea", "CZ": "Czechia"}
_countries = None


def key_of(name):
    """The variable a written name stands for, or None when it is not one."""
    name = str(name or "").lower()
    name = ALIASES.get(name, name)
    return name if name in GROUP else None


def used(text):
    """The variables a text uses, as a set."""
    return {k for k in (key_of(m.group(1)) for m in FIELD.finditer(str(text or ""))) if k}


def fill(text, values, blank=BLANK):
    """Put the values in. -> (the text, the variables that had no value, in the order of the list)."""
    missing = set()

    def one(m):
        k = key_of(m.group(1))
        if not k:
            return m.group(0)                      # not a variable: left as it is written
        v = values.get(k)
        if v is None or v == "":
            missing.add(k)
            return blank
        return str(v)
    out = FIELD.sub(one, str(text or ""))
    return out, [n for n in NAMES if n in missing]


def country_name(code):
    """A country by its two letters, in English (from the time zone database's list where the computer has it)."""
    global _countries
    code = str(code or "").upper()
    if code in COUNTRY_AS:
        return COUNTRY_AS[code]
    if _countries is None:
        _countries = {}
        for path in ("/usr/share/zoneinfo/iso3166.tab", "/usr/share/zoneinfo/tzdata/iso3166.tab"):
            try:
                with open(path, encoding="utf-8") as f:
                    for line in f:
                        if not line.startswith("#") and "\t" in line:
                            c, name = line.rstrip("\n").split("\t", 1)
                            _countries[c] = name
                break
            except OSError:
                continue
    return _countries.get(code, code)


def grid_of(lat, lon):
    """The Maidenhead grid locator of a place, six characters (FN34km)."""
    lon, lat = (lon + 180) % 360, min(179.999999, max(0.0, lat + 90))
    return (chr(65 + int(lon // 20)) + chr(65 + int(lat // 10)) + str(int(lon % 20 // 2)) + str(int(lat % 10))
            + chr(97 + int(lon % 2 * 12)) + chr(97 + int(lat % 1 * 24)))


def _far(km, units):
    if units == "imperial":
        mi = km / 1.609344
        return "%d ft" % round(km * 3280.84) if mi < 0.1 else ("%.1f mi" % mi if mi < 10 else "%d mi" % round(mi))
    return "%d m" % round(km * 1000) if km < 1 else ("%.1f km" % km if km < 10 else "%d km" % round(km))


def _km(a, b):
    r = math.pi / 180
    h = math.sin((b[0] - a[0]) * r / 2) ** 2 + math.cos(a[0] * r) * math.cos(b[0] * r) * math.sin((b[1] - a[1]) * r / 2) ** 2
    return 12742.0176 * math.asin(min(1.0, math.sqrt(h)))


def _bearing(a, b):
    r = math.pi / 180
    y = math.sin((b[1] - a[1]) * r) * math.cos(b[0] * r)
    x = math.cos(a[0] * r) * math.sin(b[0] * r) - math.sin(a[0] * r) * math.cos(b[0] * r) * math.cos((b[1] - a[1]) * r)
    return (math.degrees(math.atan2(y, x)) + 360) % 360


def hops_text(hops, own=False):
    if own:
        return "0 hops"                            # a message sent from here: it made no hops
    if hops is None:
        return ""
    return "direct" if hops == 0 else "%d %s" % (hops, "hop" if hops == 1 else "hops")


class Variables:
    """The values, from what this server knows. node/message/radio/me/fix/at/channels are plain callables so the
    service stands alone in tests."""

    def __init__(self, node=None, message=None, radio=None, me=None, fix=None, at=None, channels=None, clock=time.time):
        self._node, self._message, self._radio, self._me = node or (lambda r, n: None), message or (lambda i: None), radio or (lambda r: None), me or (lambda r: None)
        self._fix, self._at, self._channels, self._clock = fix or (lambda: None), at or (lambda lat, lon: None), channels or (lambda r: []), clock

    def list(self):
        """The whole list, in the order shown: each variable with its group and that group's heading, what it gives, an
        example, and the earlier names that mean the same."""
        title = dict(GROUPS)
        return [{"name": n, "group": g, "group_title": title[g], "about": about, "example": example, "also": [a for a, to in ALIASES.items() if to == n]}
                for n, g, about, example in VARIABLES]

    def values(self, wanted, radio_id=None, node_id=None, message_id=None, units="metric"):
        """The values of the variables asked for (those with none are left out)."""
        wanted, out = set(wanted), {}
        m = self._message(message_id) if message_id is not None else None
        if m:
            radio_id = radio_id or m.get("radio_id")
        own = bool(m and m.get("direction") == "tx")
        me = (self._me(radio_id) if radio_id else None) or {}
        if m and not node_id:
            node_id = me.get("id") if own else m.get("from_id")
        n = (self._node(radio_id, node_id) if radio_id and node_id else None) or {}
        now = self._clock()
        if node_id:
            out["id"] = node_id
            out["node"] = n.get("nickname") or n.get("long_name") or ((me.get("name") if own else (m or {}).get("from_name")) or "") or n.get("short_name") or node_id
            out["short"] = n.get("short_name") or ""
            b = n.get("battery")
            out["battery"] = "" if b is None or b <= 0 else "on power" if b > 100 else "%d%%" % round(b)
            if n.get("last_heard"):
                out["last_heard"] = time.strftime("%H:%M", time.localtime(n["last_heard"]))
        if m:
            out["hops"] = hops_text(m.get("hops"), own)
            if not own:
                out["snr"] = "" if m.get("snr") is None else "%g dB" % m["snr"]
                out["rssi"] = "" if m.get("rssi") is None else "%g dBm" % m["rssi"]
            out["text"] = str(m.get("text") or "")
            if not m.get("peer") and m.get("channel") is not None:
                out["channel"] = next((str(c.get("name") or "") for c in self._channels(radio_id) or [] if c.get("index") == m.get("channel")), "")
        elif n:
            out["hops"] = hops_text(n.get("hops"))
            out["snr"] = "" if n.get("snr") is None else "%g dB" % n["snr"]
            out["rssi"] = "" if n.get("rssi") is None else "%g dBm" % n["rssi"]
        if radio_id:
            mine = (self._node(radio_id, me.get("id")) if me.get("id") else None) or {}
            out["me"], out["me_id"], out["me_short"] = me.get("name") or mine.get("long_name") or "", me.get("id") or "", mine.get("short_name") or me.get("short") or ""
            out["radio"] = (self._radio(radio_id) or {}).get("label") or radio_id
        fix = self._fix() if wanted & set(NEEDS_LOCATION) else None
        where = None
        if n:
            lat, lon = (n.get("pin_lat"), n.get("pin_lon")) if n.get("pin_lat") is not None else (n.get("lat"), n.get("lon"))
            where = (lat, lon) if lat is not None and lon is not None else None
        if where:
            out["node_coords"] = "%.5f, %.5f" % where
            if "node_municipality" in wanted:
                out["node_municipality"] = (self._at(*where) or {}).get("name") or ""
            if fix and not own:
                here = (fix["lat"], fix["lon"])
                out["distance"] = _far(_km(here, where), units)
                deg = _bearing(here, where)
                out["bearing"] = "%s (%d°)" % (COMPASS[int((deg + 22.5) // 45) % 8], round(deg) % 360)
        if fix:
            out["coords"] = "%.5f, %.5f" % (fix["lat"], fix["lon"])
            out["grid"] = grid_of(fix["lat"], fix["lon"])
            if fix.get("alt") is not None:
                out["altitude"] = "%d ft" % round(fix["alt"] * 3.28084) if units == "imperial" else "%d m" % round(fix["alt"])
            if wanted & {"municipality", "admin", "country"}:
                p = self._at(fix["lat"], fix["lon"]) or {}
                out["municipality"] = p.get("name") or ""
                out["admin"] = (CA_ADMIN.get(str(p.get("admin") or "").zfill(2), "") if p.get("country") == "CA" else p.get("admin")) or ""
                out["country"] = country_name(p["country"]) if p.get("country") else ""
        local = time.localtime(now)
        out["time"], out["date"], out["day"] = time.strftime("%H:%M", local), time.strftime("%Y-%m-%d", local), time.strftime("%A", local)
        out["utc"] = time.strftime("%H:%M UTC", time.gmtime(now))
        return {k: v for k, v in out.items() if v not in (None, "")}

    def fill(self, text, radio_id=None, node_id=None, message_id=None, given=None, units="metric", blank=BLANK, only=None):
        """Fill a text. given: values that are known already and go first (the page's own way of writing the time, an
        Automation rule's area and reading). only: the variables that may be filled (a plugin gets those it is
        allowed); the others count as having no value. -> {"text", "missing"}"""
        wanted = used(text)
        if not wanted:
            return {"text": str(text or ""), "missing": []}
        vals = self.values(wanted, radio_id, node_id, message_id, "imperial" if units == "imperial" else "metric")
        if only is not None:
            vals = {k: v for k, v in vals.items() if k in only}
        for k, v in (given or {}).items():
            k = key_of(k)
            if k and v not in (None, ""):
                vals[k] = str(v)[:300]
        out, missing = fill(text, vals, blank)
        return {"text": out, "missing": missing}
