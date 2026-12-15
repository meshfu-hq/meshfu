"""Regions: a base map for an area, cut from Protomaps' daily planet (OpenStreetMap data, BSD-licensed styles), kept as
one PMTiles file on this server, with a light and a dark style that read it. Unlike the OpenStreetMap tile servers, whose
terms forbid downloading areas ahead, Protomaps publishes its planet build for exactly this: an area is cut out of it
with HTTP range requests, reading only the directory pages and tiles inside the area (what `pmtiles extract` does).

  plan(bounds, maxzoom)   the exact number of tiles and bytes, reading only directories (no tile data)
  start(name, bounds, maxzoom)   the download, in the background: progress in job(); then the file is added as a map
                          file (hidden: it feeds the styles) and the two styles "<name> (light)" and "<name> (dark)" are
                          added as base maps, their fonts and icons fetched at once so they work offline.

Nothing is fetched while MeshFu is dark. The planet is about 115 GB; an area is usually tens of MB to a few GB.
"""
import copy, gzip, io, json, math, os, threading, time, urllib.request, uuid
from bisect import bisect_left

from pmtiles.tile import Compression, deserialize_directory, deserialize_header, tileid_to_zxy, zxy_to_tileid
from pmtiles.writer import Writer

BUILDS = "https://build-metadata.protomaps.dev/builds.json"
BUILD = "https://build.protomaps.com/%s"
MAXZOOM = 15                              # the planet's highest zoom
TILES_MOST = 3_000_000                    # tiles in one region
BYTES_MOST = 8 * 1024 ** 3                # bytes in one region (the map files' own limit)
GAP = 256 * 1024                          # tiles closer than this in the planet are fetched in one request
CHUNK_MOST = 32 * 1024 * 1024
STYLES = os.path.join(os.path.dirname(os.path.dirname(__file__)), "protomaps-styles.json")
FONTS = ("Noto Sans Regular", "Noto Sans Medium", "Noto Sans Italic")
FONT_RANGES = ("0-255", "256-511", "8192-8447")      # Latin, Latin extended, punctuation


class RegionError(ValueError):
    pass


def _tiles_for(bounds, z):
    """The x and y ranges of the tiles at zoom z covering bounds (west, south, east, north)."""
    w, s, e, n = bounds
    n2 = 2 ** z

    def tx(lon):
        return min(n2 - 1, max(0, int((lon + 180.0) / 360.0 * n2)))

    def ty(lat):
        lat = max(-85.0511, min(85.0511, lat))
        r = math.radians(lat)
        return min(n2 - 1, max(0, int((1.0 - math.asinh(math.tan(r)) / math.pi) / 2.0 * n2)))
    return tx(w), tx(e), ty(n), ty(s)


def wanted_ids(bounds, maxzoom):
    ids = []
    for z in range(0, maxzoom + 1):
        x0, x1, y0, y1 = _tiles_for(bounds, z)
        for x in range(x0, x1 + 1):
            for y in range(y0, y1 + 1):
                ids.append(zxy_to_tileid(z, x, y))
        if len(ids) > TILES_MOST:
            raise RegionError("That area holds more than %d tiles at that detail. Choose a smaller area or less detail." % TILES_MOST)
    ids.sort()
    return ids


class Archive:
    """A PMTiles archive read in pieces: by HTTP range requests (a URL), or any get(offset, length) given."""

    def __init__(self, get):
        self.get = get
        self.header = deserialize_header(get(0, 127))
        self._leaves = {}

    def _dir(self, offset, length):
        return deserialize_directory(self.get(offset, length))         # the library unzips the page itself

    def metadata(self):
        h = self.header
        data = self.get(h["metadata_offset"], h["metadata_length"])
        if h["internal_compression"] == Compression.GZIP:
            data = gzip.decompress(data)
        try:
            return json.loads(data)
        except ValueError:
            return {}

    def entries_for(self, ids):
        """[(tile id, offset in the tile data, length)] for each wanted id the archive holds; reads only the directory
        pages that cover some wanted id."""
        h = self.header
        out = []

        def walk(entries):
            for i, e in enumerate(entries):
                end = entries[i + 1].tile_id if i + 1 < len(entries) else 2 ** 62
                if e.run_length == 0:                         # a leaf directory covering [tile_id, next entry)
                    k = bisect_left(ids, e.tile_id)
                    if k < len(ids) and ids[k] < end:
                        key = (e.offset, e.length)
                        if key not in self._leaves:
                            self._leaves[key] = self._dir(h["leaf_directory_offset"] + e.offset, e.length)
                        walk(self._leaves[key])
                else:                                         # tiles [tile_id, tile_id + run_length)
                    k = bisect_left(ids, e.tile_id)
                    while k < len(ids) and ids[k] < e.tile_id + e.run_length:
                        out.append((ids[k], e.offset, e.length))
                        k += 1
        walk(self._dir(h["root_offset"], h["root_length"]))
        return out


def http_get(url, agent):
    def get(offset, length, tries=4):
        for n in range(tries):
            try:
                req = urllib.request.Request(url, headers={"Range": "bytes=%d-%d" % (offset, offset + length - 1), "User-Agent": agent})
                with urllib.request.urlopen(req, timeout=60) as r:
                    data = r.read()
                if len(data) != length:
                    raise IOError("short read")
                return data
            except Exception:
                if n == tries - 1:
                    raise
                time.sleep(2 * (n + 1))
    return get


class Regions:
    def __init__(self, layers, agent, is_dark=lambda: False, fetch_json=None, get_for=None):
        self.layers, self.agent, self.is_dark = layers, agent, is_dark
        self._fetch_json = fetch_json or (lambda url: json.loads(urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": agent}), timeout=30).read()))
        self._get_for = get_for or (lambda url: http_get(url, agent))
        self._job = {"state": "idle"}
        self._lock = threading.Lock()

    # ---- the planet build
    def latest(self):
        builds = self._fetch_json(BUILDS)
        keys = [b["key"] for b in builds if str(b.get("key", "")).endswith(".pmtiles")]
        if not keys:
            raise RegionError("Protomaps lists no planet builds just now. Try again later.")
        return sorted(keys)[-1]

    def _archive(self, build=None):
        if self.is_dark():
            raise RegionError("MeshFu is dark: nothing is fetched from outside.")
        build = build or self.latest()
        return build, Archive(self._get_for(BUILD % build))

    @staticmethod
    def _bounds(b):
        try:
            w, s, e, n = (float(x) for x in b)
        except (TypeError, ValueError):
            raise RegionError("Choose an area.")
        if not (-180 <= w < e <= 180 and -85 <= s < n <= 85):
            raise RegionError("Choose an area.")
        return (w, s, e, n)

    def plan(self, bounds, maxzoom=14, build=None):
        """{"build", "tiles", "bytes", "maxzoom"}: the exact size, from the planet's directories only."""
        bounds, maxzoom = self._bounds(bounds), max(6, min(MAXZOOM, int(maxzoom)))
        build, arc = self._archive(build)
        entries = arc.entries_for(wanted_ids(bounds, maxzoom))
        size = sum(ln for _, ln in {(o, ln) for _, o, ln in entries})                # a tile stored once (the sea) counts once
        return {"build": build, "tiles": len(entries), "bytes": size, "maxzoom": maxzoom}

    # ---- the download
    def job(self):
        return dict(self._job)

    def start(self, name, bounds, maxzoom=14, label=""):
        name = " ".join(str(name or "").split())[:50] or "Region"
        bounds, maxzoom = self._bounds(bounds), max(6, min(MAXZOOM, int(maxzoom)))
        with self._lock:
            if self._job.get("state") == "running":
                raise RegionError("A region is being downloaded already.")
            self._job = {"state": "running", "name": name, "step": "Reading the planet's directories", "done": 0, "total": 0, "t": time.time(), "error": ""}
        threading.Thread(target=self._run, args=(name, bounds, maxzoom, label), daemon=True).start()
        return self.job()

    def _run(self, name, bounds, maxzoom, label):
        tmp = None
        try:
            build, arc = self._archive()
            entries = arc.entries_for(wanted_ids(bounds, maxzoom))
            if not entries:
                raise RegionError("The planet has no map data in that area.")
            pieces = sorted({(o, ln) for _, o, ln in entries})
            total = sum(ln for _, ln in pieces)
            if total > BYTES_MOST:
                raise RegionError("That area is %.1f GB at that detail, more than the %d GB a map file may be. Choose a smaller area or less detail." % (total / 1024 ** 3, BYTES_MOST // 1024 ** 3))
            self._job.update(step="Downloading the map", total=total, done=0, build=build)
            by_piece = {}
            for tid, o, ln in entries:
                by_piece.setdefault((o, ln), []).append(tid)
            base = arc.header["tile_data_offset"]
            os.makedirs(self.layers.files, exist_ok=True)
            tmp = os.path.join(self.layers.files, ".region-" + uuid.uuid4().hex + ".pmtiles")
            with open(tmp, "wb") as fh:
                writer = Writer(fh)
                i = 0
                while i < len(pieces):                 # neighbouring tiles in the planet fetched together
                    j, start, end = i, pieces[i][0], pieces[i][0] + pieces[i][1]
                    while j + 1 < len(pieces) and pieces[j + 1][0] - end <= GAP and pieces[j + 1][0] + pieces[j + 1][1] - start <= CHUNK_MOST:
                        j += 1
                        end = max(end, pieces[j][0] + pieces[j][1])
                    if self.is_dark():
                        raise RegionError("MeshFu went dark: the download stopped.")
                    blob = arc.get(base + start, end - start)
                    for o, ln in pieces[i:j + 1]:
                        data = blob[o - start:o - start + ln]
                        for tid in by_piece[(o, ln)]:
                            writer.write_tile(tid, data)
                        self._job["done"] += ln
                    i = j + 1
                h = arc.header
                w_, s_, e_, n_ = bounds
                header = {"tile_type": h["tile_type"], "tile_compression": h["tile_compression"],
                          "min_lon_e7": int(w_ * 1e7), "min_lat_e7": int(s_ * 1e7), "max_lon_e7": int(e_ * 1e7), "max_lat_e7": int(n_ * 1e7),
                          "center_zoom": max(0, maxzoom - 4), "center_lon_e7": int((w_ + e_) / 2 * 1e7), "center_lat_e7": int((s_ + n_) / 2 * 1e7)}
                meta = arc.metadata()
                meta = {k: meta[k] for k in ("name", "description", "attribution", "vector_layers", "version", "planetiler:osm:osmosisreplicationtime") if k in meta}
                meta.update(name="Protomaps base map: " + name, region=name, build=build)
                writer.finalize(header, meta)
            self._job.update(step="Adding the map")
            row = self.layers.add_file(name + ".pmtiles", None, {"role": "overlay", "name": name + " (map data)"}, src=tmp)
            tmp = None
            self._finish(row, name, bounds, maxzoom, build, label)
            self._job.update(state="done", step="Done", region=row["id"])
        except Exception as e:
            self._job.update(state="failed", error=str(e)[:300] or e.__class__.__name__)
        finally:
            if tmp and os.path.isfile(tmp):
                os.remove(tmp)

    def _finish(self, row, name, bounds, maxzoom, build, label):
        """The map file is hidden (it feeds the styles); a light and a dark style read it; their fonts and icons are fetched now."""
        with open(STYLES, encoding="utf-8") as fh:
            styles = json.load(fh)["styles"]
        rows = self.layers._rows()
        for r in rows:
            if r["id"] == row["id"]:
                r.update(enabled=False, region={"name": name, "bounds": list(bounds), "maxzoom": maxzoom, "build": build, "label": label, "t": time.time()})
        added = []
        for flavor in ("light", "dark"):
            style = copy.deepcopy(styles[flavor])
            style["sources"]["protomaps"]["url"] = "pmtiles://" + row["id"]
            sid = uuid.uuid4().hex[:10]
            srow = {"id": sid, "name": "%s (%s)" % (name, flavor), "type": "style", "url": "", "enabled": True, "ahead": False,
                    "attribution": "Protomaps © OpenStreetMap contributors", "region_of": row["id"], "max_age_d": 3650}
            self.layers._save(rows)                       # the map file must be listed before a style can name it
            self.layers._style_row(srow, style)
            srow.update(role="base", bounds=list(bounds))
            rows = self.layers._rows() + [srow]
            self.layers._save(rows)
            added.append(sid)
        if not getattr(self, "_finish_assets", True):     # tests: no fonts or icons from the internet
            return
        self._job.update(step="Fetching fonts and icons")
        import asyncio
        for sid in added:
            for suffix in (".json", ".png", "@2x.json", "@2x.png"):
                try:
                    asyncio.run(self.layers.style_part(sid, "sprite", suffix, fetch_only=True))
                except Exception:
                    pass
            for font in FONTS:
                for rng in FONT_RANGES:
                    try:
                        asyncio.run(self.layers.style_part(sid, "glyphs", font, rng, fetch_only=True))
                    except Exception:
                        pass

    def remove(self, lid):
        """A region: its map file and the styles that read it."""
        rows = self.layers._rows()
        r = next((r for r in rows if r["id"] == lid and r.get("region")), None)
        if not r:
            raise RegionError("There is no such region.")
        for s in [x for x in rows if x.get("region_of") == lid] + [r]:
            self.layers.remove(s["id"])

    def list(self):
        rows = self.layers._rows()
        out = []
        for r in rows:
            if r.get("region"):
                path = os.path.join(self.layers.files, r.get("file") or "")
                out.append(dict(r["region"], id=r["id"], bytes=os.path.getsize(path) if os.path.isfile(path) else 0,
                                styles=[{"id": s["id"], "name": s["name"]} for s in rows if s.get("region_of") == r["id"]]))
        return out
