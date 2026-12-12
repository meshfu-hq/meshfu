"""Place names, kept on this machine: which town is that, and where is the town called X. Nothing here asks the
internet at the time of a question. The names come from files an administrator brings in once:

- United States: the Census Bureau's Gazetteer files (places, and county subdivisions, which is what a New England
  town is). Public domain.
- Everywhere: GeoNames "cities" files (cities500.zip and its like). CC BY 4.0, credit "GeoNames".

`meshfu places fetch us|world` downloads and reads them in; `meshfu places add FILE` reads a file already at hand.
"""
import io, math, os, sqlite3, threading, time, unicodedata, urllib.request, zipfile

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
CREATE TABLE IF NOT EXISTS sources (name TEXT PRIMARY KEY, credit TEXT, t REAL, rows INTEGER);""")
        return self._db

    def status(self):
        with self._lock:
            db = self._open()
            if not db:
                return {"places": 0, "sources": [], "job": self.job}
            return {"places": db.execute("SELECT COUNT(*) FROM places").fetchone()[0], "job": self.job,
                    "sources": [{"name": n, "credit": c, "t": t, "rows": r} for n, c, t, r in db.execute("SELECT name, credit, t, rows FROM sources ORDER BY name")]}

    def fetching(self):
        return bool(self.job and self.job.get("step") == "fetching")

    def fetch_later(self, which, fetch=None):
        """Fetch a list in the background (asked for from the page): the United States ("us") or cities worldwide
        ("world"). Progress and the outcome are in status()["job"]. Returns the job."""
        if which not in SOURCES:
            raise ValueError("Choose the United States or cities worldwide.")
        if self.fetching():
            raise ValueError("A list of place names is being fetched already.")
        job = self.job = {"which": which, "step": "fetching", "added": 0, "error": "", "t": time.time()}

        def run():
            try:
                job["added"] = (fetch or self.fetch)(which, say=lambda line: None)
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
            db.execute("INSERT INTO sources (name, credit, t, rows) VALUES (?,?,?,?) ON CONFLICT(name) DO UPDATE SET credit=excluded.credit, t=excluded.t, rows=excluded.rows",
                       (source, credit, time.time(), added))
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
