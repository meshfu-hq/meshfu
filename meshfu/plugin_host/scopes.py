"""Scopes: what an app or plugin may do (interface version 2; docs/PLUGIN-HOST.md, Permissions).

A scope is written  area:action[@target][?key=value&key=value]

  messages:send@mt1/channel/3?rate=lora:6/h,ip:60/h
  positions:read@all?precision=1500m
  tracks:read@mt1?since=24h
  internet:fetch@api.weather.gov,api.open-meteo.com
  network:connect@local          (a broker or server on this machine or the private network)

A grant covers a request when the area and action match and the grant's target covers the request's target:
no target or "all" covers everything; a path covers itself and everything below it ("mt1" covers "mt1/channel/3");
a list covers each of its members. The covering grant's settings (precision, rate, since) then apply to the request.
"""
import math, re, threading, time

AREAS = {
    "radios": ("read", "configure", "control"),
    "nodes": ("read",),
    "positions": ("read", "request"),
    "tracks": ("read",),
    "location": ("read",),
    "messages": ("read", "send"),
    "packets": ("read",),
    "metrics": ("read",),
    "contacts": ("read", "write"),
    "incidents": ("read",),         # the incident list (emergency reports heard or sent)
    "patients": ("read", "write"),  # patients and incident forms another plugin keeps (Teams): read them; add a patient. Guarded
                                    # by MeshFu on the services that give them out (ctx.offer(..., needs=...))
    "tak": ("read", "write"),       # the TAK devices connected to this server (SifuTAK). read: who they are, where they are, what they say to
                                    # everyone and put on the map. write: show things on their maps, chat with them, keep files for them
    "history": ("read",),
    "alerts": ("read", "raise"),
    "map": ("draw",),
    "maps": ("use",),
    "places": ("read",),
    "files": ("read", "write"),
    "internet": ("fetch",),
    "network": ("connect", "listen"),   # connect: a TCP connection, @local (this machine and private networks) or @any;
                                        # listen: a TCP port of 1024 or above, on the address MeshFu itself listens on
    "web": ("public",),             # routes that answer people who are not signed in (a public page, a link handed out)
    "signin": ("check",),
    "containers": ("manage",),      # run the container tool (Docker, Podman) on this machine: official plugins only           # check a MeshFu name and password (for a gateway such as IRC); answers only name and role
    "stats": ("read",),
    "logs": ("read",),
    "devices": ("serial", "print"),    # serial: serial ports; print: this machine's printers
}
# never granted to any app, whatever it asks for
NEVER = ("accounts", "plugins", "apps", "settings", "backups", "instance", "secrets", "keys")
# position requests go to one named node at a time: never to all
NAMED_ONLY = {("positions", "request")}

SCOPE = re.compile(r"^(loom:)?([a-z]+):([a-z]+)(?:@([^?\s]+))?(?:\?(\S+))?$")


class ScopeError(ValueError):
    pass


class CompanionError(RuntimeError):
    """A plugin's companion container did not answer, or not usably. Answered as HTTP 502 (504 when it was too slow)."""


class PermissionDenied(Exception):
    """A call outside the grants. Answered as HTTP 403 with code permission_denied."""

    def __init__(self, scope, detail=None):
        self.scope = scope
        super().__init__(detail or "This plugin has not been granted %s." % scope)


class Scope:
    __slots__ = ("loom", "area", "action", "target", "params", "text")

    def __init__(self, text):
        m = SCOPE.match((text or "").strip())
        if not m:
            raise ScopeError("Not a scope: %r" % text)
        loom, self.area, self.action, target, query = m.groups()
        self.loom = bool(loom)
        if self.area in NEVER:
            raise ScopeError("%s can never be granted to an app." % self.area)
        if self.area not in AREAS or self.action not in AREAS[self.area]:
            raise ScopeError("Unknown scope %s:%s." % (self.area, self.action))
        self.target = target or None
        if (self.area, self.action) in NAMED_ONLY and (not self.target or self.target == "all" or "*" in self.target):
            raise ScopeError("%s:%s is granted one named node at a time, never to all." % (self.area, self.action))
        self.params = {}
        for part in (query or "").split("&"):
            if not part:
                continue
            k, _, v = part.partition("=")
            if k not in ("precision", "since", "rate", "airtime", "per"):
                raise ScopeError("Unknown setting %r in %s." % (k, text))
            self.params[k] = v
        if "precision" in self.params:
            precision_bits(self.params["precision"])             # checks it
        if "since" in self.params:
            seconds(self.params["since"])
        if "rate" in self.params:
            parse_rate(self.params["rate"])
        if "airtime" in self.params:
            airtime(self.params["airtime"])
        if self.params.get("per", "account") not in ("account", "app"):
            raise ScopeError("per= is account or app.")
        self.text = text.strip()

    @property
    def key(self):
        return ("loom:" if self.loom else "") + self.area + ":" + self.action

    def __repr__(self):
        return "Scope(%r)" % self.text

    def __str__(self):
        return self.text

    def covers(self, other):
        """Whether this grant covers the request `other` (a Scope)."""
        if self.key != other.key:
            return False
        return target_covers(self.target, other.target)


def target_covers(grant, want):
    if grant in (None, "all"):
        return True
    if want in (None, "all"):
        return False                               # a narrow grant never covers "everything"
    if "," in grant or (grant and "." in grant and "/" not in grant):   # a list (or one host name)
        return want in [g.strip() for g in grant.split(",")]
    return want == grant or want.startswith(grant.rstrip("/") + "/")


def parse(texts):
    return [t if isinstance(t, Scope) else Scope(t) for t in (texts or [])]


def find(grants, want):
    """The grant that covers `want` (a scope string or Scope), or None."""
    want = want if isinstance(want, Scope) else Scope(want)
    best = None
    for g in grants:
        if g.covers(want):
            # the narrowest matching grant wins, so a specific setting beats a general one
            if best is None or _specific(g) > _specific(best):
                best = g
    return best


def _specific(g):
    return -1 if g.target in (None, "all") else len(g.target)


def check(grants, want):
    g = find(grants, want)
    if g is None:
        raise PermissionDenied(str(want))
    return g


# ---- precision: Meshtastic's position precision grid, the same for every network

# bits kept -> about how many metres a cell is (Meshtastic's documented sizes)
GRID = [(32, 0), (19, 45), (18, 91), (17, 182), (16, 364), (15, 729), (14, 1458), (13, 2916), (12, 5832), (11, 11664), (10, 23328)]


def precision_bits(text):
    """'exact' -> 32, 'none' -> 0, else a size in m or km, rounded UP to the next coarser step."""
    t = (text or "exact").strip().lower()
    if t == "exact":
        return 32
    if t == "none":
        return 0
    m = re.fullmatch(r"(\d+(?:\.\d+)?)(m|km)", t)
    if not m:
        raise ScopeError("Precision is exact, none, or a size such as 1500m or 3km.")
    metres = float(m.group(1)) * (1000 if m.group(2) == "km" else 1)
    for bits, size in GRID[1:]:
        if size >= metres:
            return bits
    return GRID[-1][0]


def blur(lat, lon, bits):
    """A position kept to `bits` bits, as the centre of its grid cell (always the same answer, never random)."""
    if lat is None or lon is None or bits <= 0:
        return None, None
    if bits >= 32:
        return lat, lon

    def one(v):
        i = int(round(v * 1e7)) & 0xFFFFFFFF
        i &= (0xFFFFFFFF << (32 - bits)) & 0xFFFFFFFF
        i += 1 << (31 - bits)                      # the centre of the cell
        if i >= 1 << 31:
            i -= 1 << 32
        return i / 1e7

    return one(lat), one(lon)


def coarser(a, b):
    return min(a, b)


# ---- time spans

def seconds(text):
    m = re.fullmatch(r"(\d+)([smhd])", (text or "").strip())
    if not m:
        raise ScopeError("A time span is a number and s, m, h or d, such as 24h.")
    return int(m.group(1)) * {"s": 1, "m": 60, "h": 3600, "d": 86400}[m.group(2)]


# ---- rates: limits by kind of link

KINDS = ("lora", "hf", "ip", "other")
DEFAULT_RATES = {"lora": [(6, 3600)], "hf": [(3, 3600)], "ip": [(60, 3600)], "other": [(10, 3600)]}
DEFAULT_AIRTIME = 0.02


def parse_rate(text):
    """'lora:6/h,ip:60/h,1/m' -> {"lora": [(6, 3600)], "ip": [(60, 3600)], "*": [(1, 60)]}"""
    out = {}
    for part in (text or "").split(","):
        part = part.strip()
        if not part:
            continue
        kind, _, spec = part.rpartition(":")
        kind = kind or "*"
        if kind != "*" and kind not in KINDS:
            raise ScopeError("Rate kinds are %s." % ", ".join(KINDS))
        m = re.fullmatch(r"(\d+)/([smhd])", spec)
        if not m:
            raise ScopeError("A rate is a count and a period, such as 6/h.")
        out.setdefault(kind, []).append((int(m.group(1)), {"s": 1, "m": 60, "h": 3600, "d": 86400}[m.group(2)]))
    if not out:
        raise ScopeError("Empty rate.")
    return out


def airtime(text):
    m = re.fullmatch(r"(\d+(?:\.\d+)?)%", (text or "").strip())
    if not m or not 0 < float(m.group(1)) <= 100:
        raise ScopeError("Airtime is a percentage, such as 2%.")
    return float(m.group(1)) / 100


def limits_for(grant, kind):
    """The (count, seconds) limits that apply to sending over a link of `kind` under `grant`."""
    rates = parse_rate(grant.params["rate"]) if grant is not None and "rate" in grant.params else {}
    out = list(rates.get("*", []))
    out += rates.get(kind, []) if kind in rates else ([] if "*" in rates else DEFAULT_RATES.get(kind, DEFAULT_RATES["other"]))
    return out


class RateLimited(Exception):
    def __init__(self, retry_after, remaining=0, limit=0):
        self.retry_after, self.remaining, self.limit = retry_after, remaining, limit
        super().__init__("Rate limit reached; try again in %d s." % math.ceil(retry_after))


class Buckets:
    """Token buckets: a burst up to the count, refilled evenly over the period. Thread safe."""

    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.state = {}
        self.lock = threading.Lock()

    def take(self, key, limits):
        self.take_all([(key, limits)])

    def take_all(self, pairs):
        """Take one token from every bucket named, or none at all: [(key, limits)]. A count of 0 ("lora:0/h") never
        allows a send."""
        now = self.clock()
        with self.lock:
            waits = []
            for key, limits in pairs:
                for count, period in limits:
                    if count <= 0:
                        waits.append((float(period), 0))
                        continue
                    k = (key, count, period)
                    tokens, then = self.state.get(k, (float(count), now))
                    tokens = min(float(count), tokens + (now - then) * count / period)
                    if tokens < 1:
                        waits.append(((1 - tokens) * period / count, count))
                    self.state[k] = (tokens, now)
            if waits:
                wait, limit = max(waits)
                raise RateLimited(wait, 0, limit)
            for key, limits in pairs:
                for count, period in limits:
                    k = (key, count, period)
                    tokens, _ = self.state[k]
                    self.state[k] = (tokens - 1, now)
