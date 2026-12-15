"""Place names, kept on this machine: which town is that, and where is the town called X. Nothing here asks the
internet at the time of a question. The names come from files an administrator brings in once:

- United States: the Census Bureau's Gazetteer files (places, and county subdivisions, which is what a New England
  town is). Public domain.
- Everywhere: GeoNames "cities" files (cities500.zip and its like). CC BY 4.0, credit "GeoNames".

`meshfu places fetch us|world` downloads and reads them in; `meshfu places add FILE` reads a file already at hand.
"""
import io, json, math, os, sqlite3, struct, threading, time, unicodedata, urllib.request, zipfile

SOURCES = {
    "us": (["https://www2.census.gov/geo/docs/maps-data/data/gazetteer/2024_Gazetteer/2024_Gaz_place_national.zip",
            "https://www2.census.gov/geo/docs/maps-data/data/gazetteer/2024_Gazetteer/2024_Gaz_cousubs_national.zip"],
           "US Census Bureau Gazetteer 2024 (public domain)"),
    "world": (["https://download.geonames.org/export/dump/cities500.zip"], "GeoNames (CC BY 4.0)"),
}
# the words the Census puts after a name to say what kind of place it is
KINDS = ("city and borough", "consolidated government", "metropolitan government", "unified government", "urban county", "charter township",
         "city", "town", "village", "borough", "township", "municipality", "plantation", "gore", "grant", "location", "purchase", "reservation",
         "district", "precinct", "barrio", "comunidad", "zona urbana", "CDP", "UT", "CCD", "UNORG", "unorganized territory")
SKIP_KINDS = ("CCD", "UNORG", "UT", "unorganized territory", "precinct", "district")      # census bookkeeping areas, not places people name
CELL = 0.5                                                                                  # degrees; the size of one square of the lookup grid


def key_of(name):
    """A name as it is searched: no accents, lower case."""
    return "".join(c for c in unicodedata.normalize("NFKD", name) if not unicodedata.combining(c)).lower().strip()


def cell_of(lat, lon):
    return int(math.floor((lat + 90) / CELL)) * 1000 + int(math.floor((lon + 180) / CELL))


def km(lat1, lon1, lat2, lon2):
    r = math.pi / 180
    h = math.sin((lat2 - lat1) * r / 2) ** 2 + math.cos(lat1 * r) * math.cos(lat2 * r) * math.sin((lon2 - lon1) * r / 2) ** 2
    return 12742.0176 * math.asin(min(1.0, math.sqrt(h)))


def bearing(lat1, lon1, lat2, lon2):
    r = math.pi / 180
    y = math.sin((lon2 - lon1) * r) * math.cos(lat2 * r)
    x = math.cos(lat1 * r) * math.sin(lat2 * r) - math.sin(lat1 * r) * math.cos(lat2 * r) * math.cos((lon2 - lon1) * r)
    return (math.degrees(math.atan2(y, x)) + 360) % 360


# ---- boundaries: which municipality a point is in. The nearest place's centre is the wrong answer near a border
# (seen on a real install: a server in one town, close to its line, was named for the next town). The Census Bureau's
# cartographic boundary files (public domain, 1:500,000) give the lines: county subdivisions (towns, townships) and
# places (cities, villages), one small pair of files for each state.
BOUNDS = "https://www2.census.gov/geo/tiger/GENZ2023/shp/cb_2023_%s_%s_500k.zip"
BOUNDS_CREDIT = "US Census Bureau cartographic boundary files 2023 (public domain)"
# the administrative divisions boundaries can be fetched for: postal code -> (the Census's number, name)
DIVISIONS = {"AL": ("01", "Alabama"), "AK": ("02", "Alaska"), "AZ": ("04", "Arizona"), "AR": ("05", "Arkansas"), "CA": ("06", "California"), "CO": ("08", "Colorado"),
             "CT": ("09", "Connecticut"), "DE": ("10", "Delaware"), "DC": ("11", "District of Columbia"), "FL": ("12", "Florida"), "GA": ("13", "Georgia"), "HI": ("15", "Hawaii"),
             "ID": ("16", "Idaho"), "IL": ("17", "Illinois"), "IN": ("18", "Indiana"), "IA": ("19", "Iowa"), "KS": ("20", "Kansas"), "KY": ("21", "Kentucky"), "LA": ("22", "Louisiana"),
             "ME": ("23", "Maine"), "MD": ("24", "Maryland"), "MA": ("25", "Massachusetts"), "MI": ("26", "Michigan"), "MN": ("27", "Minnesota"), "MS": ("28", "Mississippi"),
             "MO": ("29", "Missouri"), "MT": ("30", "Montana"), "NE": ("31", "Nebraska"), "NV": ("32", "Nevada"), "NH": ("33", "New Hampshire"), "NJ": ("34", "New Jersey"),
             "NM": ("35", "New Mexico"), "NY": ("36", "New York"), "NC": ("37", "North Carolina"), "ND": ("38", "North Dakota"), "OH": ("39", "Ohio"), "OK": ("40", "Oklahoma"),
             "OR": ("41", "Oregon"), "PA": ("42", "Pennsylvania"), "RI": ("44", "Rhode Island"), "SC": ("45", "South Carolina"), "SD": ("46", "South Dakota"), "TN": ("47", "Tennessee"),
             "TX": ("48", "Texas"), "UT": ("49", "Utah"), "VT": ("50", "Vermont"), "VA": ("51", "Virginia"), "WA": ("53", "Washington"), "WV": ("54", "West Virginia"),
             "WI": ("55", "Wisconsin"), "WY": ("56", "Wyoming"), "PR": ("72", "Puerto Rico")}


def _district_bounds():
    """Each division's outline box [w, s, e, n], carried with MeshFu (from the US Census Bureau's state boundaries, 2023;
    Alaska's cut at 180°), so a map can be downloaded for any of them with no boundary files here."""
    try:
        with open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "district_bounds.json"), encoding="utf-8") as fh:
            return {k: v for k, v in json.load(fh).items() if isinstance(v, list) and len(v) == 4}
    except (OSError, ValueError):
        return {}


DISTRICT_BOUNDS = _district_bounds()


def _country_bounds():
    """Each country's box, as published by country-bounding-boxes (Natural Earth 110m, admin 0; the Unlicense), unchanged:
    {ISO code: (name, [w, s, e, n])}. A country across 180° (Russia, Fiji, Antarctica) has a box round the globe."""
    try:
        with open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "country_bounds.json"), encoding="utf-8") as fh:
            return {k: (v[0], v[1]) for k, v in json.load(fh).items() if isinstance(v, list) and len(v) == 2 and len(v[1]) == 4}
    except (OSError, ValueError):
        return {}


COUNTRY_BOUNDS = _country_bounds()


def read_shapes(shp, dbf):
    """The polygons of a shapefile with their attributes: [(attributes, rings)], each ring a list of (lon, lat).
    Reads the two parts that matter (.shp and .dbf); anything that is not a polygon is left out."""
    n, head_len, rec_len = struct.unpack("<IHH", dbf[4:12])
    fields, at = [], 32
    while at + 32 <= head_len and dbf[at] != 0x0D:
        fields.append((dbf[at:at + 11].split(b"\0", 1)[0].decode("ascii", "replace"), dbf[at + 16]))
        at += 32
    rows = []
    for i in range(n):
        rec, off, row = dbf[head_len + i * rec_len: head_len + (i + 1) * rec_len], 1, {}
        for name, size in fields:
            row[name] = rec[off:off + size].decode("utf-8", "replace").strip()
            off += size
        rows.append(row)
    out, at, i = [], 100, 0
    while at + 8 <= len(shp) and i < len(rows):
        (words,) = struct.unpack(">I", shp[at + 4:at + 8])
        body = shp[at + 8: at + 8 + words * 2]
        at += 8 + words * 2
        (kind,) = struct.unpack("<i", body[:4]) if len(body) >= 4 else (0,)
        if kind in (5, 15, 25) and len(body) >= 44:
            parts, points = struct.unpack("<ii", body[36:44])
            starts = list(struct.unpack("<%di" % parts, body[44:44 + 4 * parts])) + [points]
            xy = struct.unpack("<%dd" % (2 * points), body[44 + 4 * parts: 44 + 4 * parts + 16 * points])
            rings = [[(xy[2 * j], xy[2 * j + 1]) for j in range(starts[k], starts[k + 1])] for k in range(parts)]
            out.append((rows[i], [r for r in rings if len(r) >= 4]))
        i += 1
    return out


def inside(rings, lon, lat):
    """Whether a point is inside a polygon given as rings (outer lines and holes): it is, when a line drawn from it
    crosses the rings an odd number of times."""
    odd = False
    for ring in rings:
        j = len(ring) - 1
        for i in range(len(ring)):
            (xi, yi), (xj, yj) = ring[i], ring[j]
            if (yi > lat) != (yj > lat) and lon < (xj - xi) * (lat - yi) / (yj - yi) + xi:
                odd = not odd
            j = i
    return odd


def name_kind(namelsad, name=""):
    """"Springfield town" -> ("Springfield", "town"), by the words the Census puts after a name."""
    for k in KINDS:
        if namelsad.endswith(" " + k):
            return namelsad[:-len(k) - 1], k
    return (name or namelsad), ""


def _steps(lo, hi):
    """Values from lo to hi, a grid square apart, both ends included (for the squares a boundary's box touches)."""
    out, v = [], lo
    while v < hi:
        out.append(v)
        v += CELL
    return out + [hi]


def census_rows(text):
    lines = text.splitlines()
    head = [h.strip() for h in lines[0].split("\t")]
    col = {h: i for i, h in enumerate(head)}
    for line in lines[1:]:
        f = [x.strip() for x in line.split("\t")]
        if len(f) < len(head):
            continue
        name, kind = f[col["NAME"]], ""
        for k in KINDS:
            if name.endswith(" " + k):
                name, kind = name[:-len(k) - 1], k
                break
        if kind in SKIP_KINDS or not name:
            continue
        try:
            yield name, kind, f[col["USPS"]], "US", 0, float(f[col["INTPTLAT"]]), float(f[col["INTPTLONG"]])
        except ValueError:
            continue


def geonames_rows(text, skip=()):
    for line in text.splitlines():
        f = line.split("\t")
        if len(f) < 15 or f[8] in skip:
            continue
        try:
            yield f[1], "", f[10] if f[8] in ("US", "CA") else "", f[8], int(f[14] or 0), float(f[4]), float(f[5])
        except ValueError:
            continue


class Places:
    def __init__(self, data_dir):
        self.dir = os.path.join(data_dir, "places")
        self.path = os.path.join(self.dir, "places.db")
        self._lock, self._db = threading.Lock(), None
        self.job = None             # a list being fetched from the page: {"which", "step": fetching | done | failed, "added", "error", "t"}

    def _open(self, make=False):
        if self._db is None:
            if not make and not os.path.isfile(self.path):
                return None
            os.makedirs(self.dir, exist_ok=True)
            self._db = sqlite3.connect(self.path, check_same_thread=False)
            self._db.executescript("""
CREATE TABLE IF NOT EXISTS places (name TEXT NOT NULL, key TEXT NOT NULL, kind TEXT, admin TEXT, country TEXT, pop INTEGER, lat REAL, lon REAL, cell INTEGER, source TEXT,
  UNIQUE (key, kind, admin, country, cell));
CREATE INDEX IF NOT EXISTS places_key ON places (key);
CREATE INDEX IF NOT EXISTS places_cell ON places (cell);
CREATE TABLE IF NOT EXISTS sources (name TEXT PRIMARY KEY, credit TEXT, t REAL, rows INTEGER);
CREATE TABLE IF NOT EXISTS areas (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, kind TEXT, admin TEXT, country TEXT, level TEXT, w REAL, s REAL, e REAL, n REAL, rings BLOB, source TEXT);
CREATE TABLE IF NOT EXISTS area_cells (cell INTEGER, area INTEGER);
CREATE INDEX IF NOT EXISTS area_cells_cell ON area_cells (cell);""")
        return self._db

    def status(self):
        with self._lock:
            db = self._open()
            if not db:
                return {"places": 0, "sources": [], "job": self.job, "bounds": []}
            return {"places": db.execute("SELECT COUNT(*) FROM places").fetchone()[0], "job": self.job,
                    "bounds": [{"admin": a, "areas": n} for a, n in db.execute("SELECT admin, COUNT(*) FROM areas GROUP BY admin ORDER BY admin")],
                    "sources": [{"name": n, "credit": c, "t": t, "rows": r} for n, c, t, r in db.execute("SELECT name, credit, t, rows FROM sources ORDER BY name")]}

    def fetching(self):
        return bool(self.job and self.job.get("step") == "fetching")

    def fetch_later(self, which, fetch=None):
        """Fetch a list in the background (asked for from the page): the United States ("us") or cities worldwide
        ("world"). Progress and the outcome are in status()["job"]. Returns the job."""
        bounds = which[7:] if which.startswith("bounds:") else None
        if bounds is not None and bounds not in DIVISIONS:
            raise ValueError("Choose one of the divisions offered.")
        if bounds is None and which not in SOURCES:
            raise ValueError("Choose the United States or cities worldwide.")
        if self.fetching():
            raise ValueError("A list of place names is already being fetched.")
        job = self.job = {"which": which, "step": "fetching", "added": 0, "error": "", "t": time.time()}

        def run():
            try:
                job["added"] = self.fetch_bounds(bounds, say=lambda line: None) if bounds is not None else (fetch or self.fetch)(which, say=lambda line: None)
                job.update(step="done", t=time.time())
            except Exception as e:
                job.update(step="failed", error=str(e)[:200] or e.__class__.__name__, t=time.time())
        threading.Thread(target=run, daemon=True).start()
        return job

    def add_text(self, text, source, credit, skip=()):
        first = text[:200].split("\n", 1)[0]
        rows = census_rows(text) if first.startswith("USPS") else geonames_rows(text, skip)
        with self._lock:
            db = self._open(make=True)
            before = db.execute("SELECT COUNT(*) FROM places").fetchone()[0]
            db.executemany("INSERT OR IGNORE INTO places (name, key, kind, admin, country, pop, lat, lon, cell, source) VALUES (?,?,?,?,?,?,?,?,?,?)",
                           ((n, key_of(n), k, a, c, p, la, lo, cell_of(la, lo), source) for n, k, a, c, p, la, lo in rows))
            added = db.execute("SELECT COUNT(*) FROM places").fetchone()[0] - before
            held = db.execute("SELECT COUNT(*) FROM places WHERE source=?", (source,)).fetchone()[0]     # all of this list's, not only the new ones (a second fetch adds none)
            db.execute("INSERT INTO sources (name, credit, t, rows) VALUES (?,?,?,?) ON CONFLICT(name) DO UPDATE SET credit=excluded.credit, t=excluded.t, rows=excluded.rows",
                       (source, credit, time.time(), held))
            db.commit()
        return added

    def add_file(self, path, credit="", skip=()):
        """A .txt or .zip in one of the two formats. Returns how many places were new."""
        name, total = os.path.basename(path), 0
        if zipfile.is_zipfile(path):
            with zipfile.ZipFile(path) as z:
                for n in z.namelist():
                    if n.lower().endswith(".txt") and "readme" not in n.lower() and z.getinfo(n).file_size < 400 * 1024 * 1024:
                        total += self.add_text(z.read(n).decode("utf-8", "replace"), os.path.basename(n), credit, skip)
        else:
            with open(path, encoding="utf-8", errors="replace") as fh:
                total = self.add_text(fh.read(), name, credit, skip)
        return total

    def fetch(self, which, say=print):
        urls, credit = SOURCES[which]
        have_us = any("Gaz_" in s["name"] for s in self.status()["sources"])
        src = os.path.join(self.dir, "src")
        os.makedirs(src, exist_ok=True)
        total = 0
        for url in urls:
            path = os.path.join(src, url.rsplit("/", 1)[1])
            say("fetching " + url)
            req = urllib.request.Request(url, headers={"User-Agent": "MeshFu (place-name files for offline use)"})
            with urllib.request.urlopen(req, timeout=120) as r, open(path, "wb") as out:
                while True:
                    block = r.read(1 << 16)
                    if not block:
                        break
                    out.write(block)
            # the world file also lists US places; with the Census files in, those would only be doubles
            total += self.add_file(path, credit, skip=("US",) if which == "world" and have_us else ())
        return total

    # ---- boundaries
    def add_bounds(self, admin, level, shapes, source):
        """Take in one file's polygons for a division: level "place" (cities, villages) or "cousub" (towns, townships).
        What was there for that division and level is replaced. Returns how many were kept."""
        import zlib
        rows = []
        for attrs, rings in shapes:
            name, kind = name_kind(attrs.get("NAMELSAD") or attrs.get("NAME") or "", attrs.get("NAME") or "")
            if not name or not rings or kind in SKIP_KINDS or (level == "place" and kind == "CDP"):
                continue                                  # census bookkeeping areas and places with no government of their own are not municipalities
            xs, ys = [x for r in rings for x, _ in r], [y for r in rings for _, y in r]
            blob = zlib.compress(json.dumps([[[round(x, 5), round(y, 5)] for x, y in r] for r in rings], separators=(",", ":")).encode())
            rows.append((name, kind, admin, "US", level, min(xs), min(ys), max(xs), max(ys), blob, source))
        with self._lock:
            db = self._open(make=True)
            old = [r[0] for r in db.execute("SELECT id FROM areas WHERE admin=? AND level=?", (admin, level))]
            if old:
                db.execute("DELETE FROM area_cells WHERE area IN (%s)" % ",".join("?" * len(old)), old)
                db.execute("DELETE FROM areas WHERE admin=? AND level=?", (admin, level))
            for row in rows:
                cur = db.execute("INSERT INTO areas (name, kind, admin, country, level, w, s, e, n, rings, source) VALUES (?,?,?,?,?,?,?,?,?,?,?)", row)
                w, s_, e, n = row[5:9]
                cells = {int(math.floor((la + 90) / CELL)) * 1000 + int(math.floor((lo + 180) / CELL))
                         for la in _steps(s_, n) for lo in _steps(w, e)}
                db.executemany("INSERT INTO area_cells (cell, area) VALUES (?,?)", [(c, cur.lastrowid) for c in cells])
            db.commit()
        return len(rows)

    def districts(self, admin=None):
        """The administrative districts boundaries are here for, for downloading a map by district. No division asked for: the
        divisions (a state is the union of its towns and places), each {admin, name, bounds [w, s, e, n], areas}. A division:
        its districts, each {name, kind, level, bounds}, by name."""
        with self._lock:
            db = self._open()
            if not db:
                return []
            if admin is None:
                rows = db.execute("SELECT admin, MIN(w), MIN(s), MAX(e), MAX(n), COUNT(*) FROM areas WHERE country='US' GROUP BY admin ORDER BY admin").fetchall()
                return [{"admin": a, "name": DIVISIONS.get(a, ("", a))[1], "bounds": [w, s, e, n], "areas": c} for a, w, s, e, n, c in rows]
            rows = db.execute("SELECT name, kind, level, w, s, e, n FROM areas WHERE admin=? ORDER BY name, level", (admin,)).fetchall()
            return [{"name": n, "kind": k or "", "level": lv, "bounds": [w, s, e, n_]} for n, k, lv, w, s, e, n_ in rows]

    def within(self, lat, lon):
        """The municipality a point is in, by its boundary: a city or village when the point is inside one, else the town
        or township. None when no boundary here holds the point (none fetched for that division, or open land)."""
        import zlib
        with self._lock:
            db = self._open()
            if not db:
                return None
            got = db.execute("SELECT a.name, a.kind, a.admin, a.country, a.level, a.rings FROM area_cells c JOIN areas a ON a.id = c.area "
                             "WHERE c.cell=? AND a.w<=? AND a.e>=? AND a.s<=? AND a.n>=? ORDER BY a.level='place' DESC", (cell_of(lat, lon), lon, lon, lat, lat)).fetchall()
        for name, kind, admin, country, level, blob in got:
            if inside(json.loads(zlib.decompress(blob)), lon, lat):
                return {"name": name, "kind": kind or "", "admin": admin or "", "country": country or "", "by": "boundary"}
        return None

    def at(self, lat, lon, max_km=50.0):
        """Where a point is, as well as this server can say: the municipality by its boundary when boundaries for that
        division are here, else the nearest place by the distance to its center (said so: "by": "nearest")."""
        hit = self.within(lat, lon)
        if hit:
            return hit
        near = self.near(lat, lon, 1, max_km)
        return dict({k: near[0][k] for k in ("name", "kind", "admin", "country")}, by="nearest", km=near[0]["km"]) if near else None

    def named(self, lat, lon):
        """The place a point is named for, in the shape near() gives a row: the municipality the point is inside where
        boundaries are here (km 0, "by": "boundary"), else the nearest place by its center, or None. For what names a
        point (a route's stop, where a plugin says the server is); near() stays the list of places around a point."""
        here = self.within(lat, lon)
        if here:
            return dict(here, lat=lat, lon=lon, km=0.0, bearing=0.0)
        near = self.near(lat, lon, limit=1)
        return dict(near[0], by="nearest") if near else None

    def fetch_bounds(self, admin, say=print, get=None):
        """Download a division's two boundary files from the Census Bureau and read them in. Returns how many areas."""
        if admin not in DIVISIONS:
            raise ValueError("Boundaries can be fetched for the United States' divisions, by their two letters (VT, NY...).")
        total = 0
        for level in ("cousub", "place"):
            url = BOUNDS % (DIVISIONS[admin][0], level)
            say("fetching " + url)
            if get is None:
                req = urllib.request.Request(url, headers={"User-Agent": "MeshFu (boundary files for offline use)"})
                with urllib.request.urlopen(req, timeout=120) as r:
                    raw = r.read(64 * 1024 * 1024)
            else:
                raw = get(url)
            try:
                with zipfile.ZipFile(io.BytesIO(raw)) as z:
                    shp = next(n for n in z.namelist() if n.lower().endswith(".shp"))
                    dbf = next(n for n in z.namelist() if n.lower().endswith(".dbf"))
                    shapes = read_shapes(z.read(shp), z.read(dbf))
            except (zipfile.BadZipFile, StopIteration, struct.error) as e:
                raise OSError("The boundary file could not be read (%s)." % (e or type(e).__name__))
            total += self.add_bounds(admin, level, shapes, url.rsplit("/", 1)[1])
        return total

    @staticmethod
    def _row(r, lat=None, lon=None):
        out = {"name": r[0], "kind": r[1] or "", "admin": r[2] or "", "country": r[3] or "", "pop": r[4] or 0, "lat": r[5], "lon": r[6]}
        if lat is not None:
            out["km"], out["bearing"] = round(km(lat, lon, r[5], r[6]), 2), round(bearing(lat, lon, r[5], r[6]))
        return out

    def near(self, lat, lon, limit=10, max_km=100.0):
        """The places closest to a point, nearest first."""
        limit = max(1, min(int(limit), 100))
        with self._lock:
            db = self._open()
            if not db:
                return []
            base_row, base_col, found, ring = int(math.floor((lat + 90) / CELL)), int(math.floor((lon + 180) / CELL)), [], 0
            wide = max(0.2, math.cos(math.radians(lat)))
            while True:
                cells = [(base_row + dr) * 1000 + (base_col + dc) % 720 for dr in range(-ring, ring + 1) for dc in range(-ring, ring + 1) if max(abs(dr), abs(dc)) == ring]
                for r in db.execute("SELECT name, kind, admin, country, pop, lat, lon FROM places WHERE cell IN (%s)" % ",".join("?" * len(cells)), cells):
                    found.append(self._row(r, lat, lon))
                reach = ring * CELL * 111.0 * wide                       # everything nearer than this has been looked at
                good = sorted((p for p in found if p["km"] <= max(reach, 1e-9)), key=lambda p: p["km"])
                if len(good) >= limit or reach >= max_km or ring > 40:
                    return [p for p in sorted(found, key=lambda p: p["km"]) if p["km"] <= max_km][:limit]
                ring += 1

    def search(self, text, lat=None, lon=None, limit=20):
        """Places by name: those starting with the text first, then those containing it; nearest (or largest) first."""
        k = key_of(text or "")
        limit = max(1, min(int(limit), 100))
        if len(k) < 2:
            return []
        with self._lock:
            db = self._open()
            if not db:
                return []
            cols = "name, kind, admin, country, pop, lat, lon"
            rows = db.execute("SELECT %s FROM places WHERE key >= ? AND key < ? LIMIT 3000" % cols, (k, k + "￿")).fetchall()
            if len(rows) < limit and len(k) >= 3:
                rows += db.execute("SELECT %s FROM places WHERE key LIKE ? AND NOT (key >= ? AND key < ?) LIMIT 500" % cols, ("%" + k + "%", k, k + "￿")).fetchall()
        out = [self._row(r, lat, lon) for r in rows]
        exact = lambda p: 0 if key_of(p["name"]) == k else 1
        out.sort(key=(lambda p: (exact(p), p["km"])) if lat is not None else (lambda p: (exact(p), -p["pop"], p["name"])))
        return out[:limit]
