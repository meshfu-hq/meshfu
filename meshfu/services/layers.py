"""Map layers: every map source the page shows comes through here.

The page never fetches a map from anywhere but this server. For each layer the server either reads a file it holds
(MBTiles, GeoJSON, KML, KMZ, GPX) or fetches the tile from the layer's source and keeps a copy, so:
- a device that reaches only this server still gets online maps while the server has a way out;
- what was looked at once, or downloaded ahead for an area, is there later without the internet;
- the page can be served over https without the browser blocking plain-http map servers;
- "go dark" stops every outside request in one place.

A layer that changes (weather, for example) has a refresh time: its copies are fetched again when older than that.
"""
import asyncio, errno, io, json, math, os, re, shutil, sqlite3, time, urllib.parse, urllib.request, uuid, xml.etree.ElementTree as ET, zipfile

from . import mapfiles, netcheck
from .mapfiles import MapFileError

AGENT = "MeshFu (map layers)"
TYPES = {"xyz": "Tile server (XYZ: .../{z}/{x}/{y}.png)", "wms": "WMS server", "mbtiles": "MBTiles file", "geojson": "GeoJSON file",
         "kml": "KML or KMZ file", "gpx": "GPX file", "pmtiles": "PMTiles archive (file or web address)", "geotiff": "GeoTIFF or other georeferenced picture",
         "gpkg": "GeoPackage", "vector": "Shapefile (zipped), FlatGeobuf, GML, DXF or TopoJSON", "style": "Vector map style (MapLibre or Mapbox style JSON)"}
FILE_TYPES = {"mbtiles": (".mbtiles",), "geojson": (".geojson", ".json"), "kml": (".kml", ".kmz"), "gpx": (".gpx",), "pmtiles": (".pmtiles",), "geotiff": (".tif", ".tiff"),
              "gpkg": (".gpkg",), "vector": (".zip", ".fgb", ".gml", ".dxf", ".topojson")}
MAX_FILE = {"mbtiles": 8 * 1024 ** 3, "geojson": 32 * 1024 ** 2, "kml": 32 * 1024 ** 2, "gpx": 32 * 1024 ** 2, "pmtiles": 8 * 1024 ** 3, "geotiff": 8 * 1024 ** 3,
            "gpkg": 8 * 1024 ** 3, "vector": 256 * 1024 ** 2}
TILED = ("xyz", "wms", "mbtiles", "pmtiles", "geotiff", "gpkg-tiles")         # the kinds that hand out tiles
VECTOR_TILE = "application/x-protobuf"
PICTURE = {"jpg": "image/jpeg", "jpeg": "image/jpeg", "webp": "image/webp", "avif": "image/avif", "pbf": VECTOR_TILE}
MAX_AHEAD = 30000                       # tiles in one download-ahead job
KEEP_FREE = 1024 ** 3                   # fetched tiles are not kept when less than this is free on the data disk
# Sources people commonly use. "ahead" says whether the source's terms allow downloading an area ahead of time;
# where they do not, MeshFu only keeps what was actually looked at.
_USGS3DEP = ("https://elevation.nationalmap.gov/arcgis/rest/services/3DEPElevation/ImageServer/exportImage?bbox={bbox}&bboxSR=3857&imageSR=3857&size=256,256&format=jpgpng"
             "&renderingRule=%%7B%%22rasterFunction%%22%%3A%%22%s%%22%%7D&f=image")
_TIGER = ("https://tigerweb.geo.census.gov/arcgis/rest/services/TIGERweb/tigerWMS_Current/MapServer/export?bbox={bbox}&bboxSR=3857&imageSR=3857&size=256,256&format=png32"
          "&transparent=true&layers=show:%s&f=image")
CATALOG = [
    {"key": "usgs-topo", "name": "USGS Topo (United States)", "type": "xyz", "role": "base", "maxzoom": 16, "ahead": True,
     "url": "https://basemap.nationalmap.gov/arcgis/rest/services/USGSTopo/MapServer/tile/{z}/{y}/{x}", "attribution": "USGS The National Map"},
    {"key": "usgs-imagery", "name": "USGS Imagery (United States)", "type": "xyz", "role": "base", "maxzoom": 16, "ahead": True,
     "url": "https://basemap.nationalmap.gov/arcgis/rest/services/USGSImageryOnly/MapServer/tile/{z}/{y}/{x}", "attribution": "USGS The National Map"},
    {"key": "osm", "name": "OpenStreetMap", "type": "xyz", "role": "base", "maxzoom": 19, "ahead": False,
     "url": "https://tile.openstreetmap.org/{z}/{x}/{y}.png", "attribution": "© OpenStreetMap contributors"},
    {"key": "opentopomap", "name": "OpenTopoMap", "type": "xyz", "role": "base", "maxzoom": 17, "ahead": False,
     "url": "https://tile.opentopomap.org/{z}/{x}/{y}.png", "attribution": "© OpenStreetMap contributors, SRTM; style © OpenTopoMap (CC BY-SA)"},
    {"key": "lidar-hillshade", "name": "Lidar terrain: hillshade (United States, USGS 3DEP)", "type": "wms", "role": "base", "maxzoom": 17, "ahead": True,
     "url": _USGS3DEP % "Hillshade%20Multidirectional", "attribution": "USGS 3D Elevation Program (lidar where available, 10 m elsewhere)"},
    {"key": "lidar-overlay", "name": "Lidar terrain: hillshade over the base map (United States)", "type": "wms", "role": "overlay", "maxzoom": 17, "ahead": True, "opacity": 0.5,
     "url": _USGS3DEP % "Hillshade%20Multidirectional", "attribution": "USGS 3D Elevation Program"},
    {"key": "borders-world", "name": "Borders: countries and administrative divisions (worldwide)", "type": "geojson", "role": "overlay", "ahead": True, "color": "#7c3aed",
     "urls": [["https://raw.githubusercontent.com/nvkelso/natural-earth-vector/master/geojson/ne_50m_admin_0_boundary_lines_land.geojson", "#111827"],
              ["https://raw.githubusercontent.com/nvkelso/natural-earth-vector/master/geojson/ne_50m_admin_1_states_provinces_lines.geojson", "#7c3aed"]],
     "attribution": "Borders: Natural Earth (public domain)"},
    {"key": "borders-us", "name": "Borders: states and counties (United States)", "type": "wms", "role": "overlay", "maxzoom": 16, "ahead": True, "opacity": 0.9,
     "url": _TIGER % "80,82", "attribution": "US Census Bureau TIGER"},
    {"key": "borders-us-towns", "name": "Borders: municipalities (United States)", "type": "wms", "role": "overlay", "maxzoom": 16, "ahead": True, "opacity": 0.9,
     "url": _TIGER % "22,28", "attribution": "US Census Bureau TIGER (county subdivisions and incorporated places)"},
    {"key": "nasa-bluemarble", "name": "NASA Blue Marble (world, low zoom)", "type": "xyz", "role": "base", "maxzoom": 8, "ahead": True,
     "url": "https://gibs.earthdata.nasa.gov/wmts/epsg3857/best/BlueMarble_ShadedRelief_Bathymetry/default/GoogleMapsCompatible_Level8/{z}/{y}/{x}.jpeg",
     "attribution": "NASA GIBS"},
    {"key": "cyclosm", "name": "CyclOSM (cycling and trails)", "type": "xyz", "role": "base", "maxzoom": 19, "ahead": False,
     "url": "https://a.tile-cyclosm.openstreetmap.fr/cyclosm/{z}/{x}/{y}.png", "attribution": "© OpenStreetMap contributors; style CyclOSM"},
    {"key": "transport", "name": "Public transport (ÖPNV-Karte)", "type": "xyz", "role": "base", "maxzoom": 18, "ahead": False,
     "url": "https://tile.memomaps.de/tilegen/{z}/{x}/{y}.png", "attribution": "© OpenStreetMap contributors; style memomaps.de (CC BY-SA)"},
]
STATIC_KEEP = 60 * 86400                # a copy of a map that does not change is fetched again after this long


class LayerError(Exception):
    pass


def tile_bbox(z, x, y):
    """The square a tile covers, in web-mercator meters: west,south,east,north."""
    half, size = 20037508.342789244, 40075016.68557849 / (2 ** z)
    return "%.6f,%.6f,%.6f,%.6f" % (-half + x * size, half - (y + 1) * size, -half + (x + 1) * size, half - y * size)


def tiles_in(bounds, zmin, zmax):
    """Every (z, x, y) inside bounds [west, south, east, north] for the zooms asked."""
    w, s, e, n = bounds
    out = []
    for z in range(int(zmin), int(zmax) + 1):
        k = 2 ** z
        fx = lambda lon: min(k - 1, max(0, int((lon + 180) / 360 * k)))
        fy = lambda lat: min(k - 1, max(0, int((1 - math.asinh(math.tan(math.radians(max(-85.05, min(85.05, lat))))) / math.pi) / 2 * k)))
        for x in range(fx(w), fx(e) + 1):
            for y in range(fy(n), fy(s) + 1):
                out.append((z, x, y))
                if len(out) > MAX_AHEAD:
                    raise LayerError("That area is more than %d tiles. Choose a smaller area or fewer zoom levels." % MAX_AHEAD)
    return out


# ---- reading KML, KMZ and GPX into GeoJSON (only shapes, names and descriptions; no network links, no scripts)
def _local(tag):
    return tag.rsplit("}", 1)[-1]


def _coords(text):
    out = []
    for part in (text or "").split():
        f = part.split(",")
        try:
            out.append([float(f[0]), float(f[1])])
        except (ValueError, IndexError):
            continue
    return out


def kml_to_geojson(data):
    if data[:2] == b"PK":                                          # KMZ: a zip with the KML inside
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            name = next((n for n in z.namelist() if n.lower().endswith(".kml")), None)
            if not name or z.getinfo(name).file_size > MAX_FILE["kml"]:
                raise LayerError("That KMZ file has no readable KML inside.")
            data = z.read(name)
    if b"<!DOCTYPE" in data[:2000] or b"<!ENTITY" in data[:2000]:
        raise LayerError("That file declares its own document type, which is not accepted.")
    try:
        root = ET.fromstring(data)
    except ET.ParseError:
        raise LayerError("That file is not readable KML.")
    feats = []
    for pm in root.iter():
        if _local(pm.tag) != "Placemark":
            continue
        props = {}
        for c in pm:
            if _local(c.tag) in ("name", "description") and c.text:
                props[_local(c.tag)] = c.text.strip()[:500]
        for g in pm.iter():
            kind = _local(g.tag)
            if kind == "Point":
                pts = _coords(next((c.text for c in g.iter() if _local(c.tag) == "coordinates"), ""))
                if pts:
                    feats.append({"type": "Feature", "properties": props, "geometry": {"type": "Point", "coordinates": pts[0]}})
            elif kind == "LineString":
                pts = _coords(next((c.text for c in g.iter() if _local(c.tag) == "coordinates"), ""))
                if len(pts) > 1:
                    feats.append({"type": "Feature", "properties": props, "geometry": {"type": "LineString", "coordinates": pts}})
            elif kind == "Polygon":
                rings = [_coords(c.text) for c in g.iter() if _local(c.tag) == "coordinates"]
                rings = [r for r in rings if len(r) > 3]
                if rings:
                    feats.append({"type": "Feature", "properties": props, "geometry": {"type": "Polygon", "coordinates": rings}})
    return {"type": "FeatureCollection", "features": feats}


def gpx_to_geojson(data):
    if b"<!DOCTYPE" in data[:2000] or b"<!ENTITY" in data[:2000]:
        raise LayerError("That file declares its own document type, which is not accepted.")
    try:
        root = ET.fromstring(data)
    except ET.ParseError:
        raise LayerError("That file is not readable GPX.")
    name_of = lambda el: next((c.text.strip()[:200] for c in el if _local(c.tag) == "name" and c.text), "")
    pt = lambda el: [float(el.get("lon")), float(el.get("lat"))]
    feats = []
    for el in root.iter():
        kind = _local(el.tag)
        try:
            if kind == "wpt":
                feats.append({"type": "Feature", "properties": {"name": name_of(el)}, "geometry": {"type": "Point", "coordinates": pt(el)}})
            elif kind in ("trkseg", "rte"):
                pts = [pt(p) for p in el if _local(p.tag) in ("trkpt", "rtept")]
                if len(pts) > 1:
                    feats.append({"type": "Feature", "properties": {"name": name_of(el)}, "geometry": {"type": "LineString", "coordinates": pts}})
        except (TypeError, ValueError):
            continue
    return {"type": "FeatureCollection", "features": feats}


def _get(url, timeout=20):
    req = urllib.request.Request(url, headers={"User-Agent": AGENT, "Accept": "image/*,*/*"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read(), r.headers.get("Content-Type") or "image/png"


class Layers:
    def __init__(self, store, cfg, is_dark=lambda: False, extra=lambda: []):
        self.store, self.cfg, self.is_dark, self.extra = store, cfg, is_dark, extra       # extra: map layers plugins offer
        self.files = os.path.join(cfg.data_dir, "layers")
        self.cache = os.path.join(cfg.data_dir, "tilecache")
        self.jobs = {}
        self._server_local = ("", False)

    def server_local(self):
        """Whether the server's configured map is on this machine or a private network. Only then is it fetched while
        dark or downloaded ahead: a public tile server set there is an online source like any other. Worked out once per
        address (it may need a name lookup)."""
        url = self.cfg.tiles or ""
        if self._server_local[0] != url:
            host = urllib.parse.urlsplit(url.replace("{s}", "a").replace("{z}", "0").replace("{x}", "0").replace("{y}", "0")).hostname or ""
            self._server_local = (url, bool(host) and netcheck.is_local(host))
        return self._server_local[1]

    # ---- the list
    def _rows(self):
        return list(self.store.pref("layers") or [])

    def _save(self, rows):
        self.store.set_pref("layers", rows)

    def list(self, admin=False):
        """The layers, in the order they are stacked. The server's own configured map, if any, is always the first base."""
        out = []
        if self.cfg.tiles:
            out.append({"id": "server", "name": "Server map", "type": "xyz", "role": "base", "attribution": self.cfg.tiles_attribution or "", "minzoom": 0, "maxzoom": 19,
                        "opacity": 1, "refresh_s": 0, "enabled": True, "fixed": True, "online": False, "ahead": self.server_local()})
        for r in self._rows():
            row = {k: r.get(k) for k in ("id", "name", "type", "role", "attribution", "minzoom", "maxzoom", "opacity", "refresh_s", "enabled", "ahead", "key", "bounds", "color")}
            row["online"] = r["type"] in ("xyz", "wms") or bool(r.get("url"))
            if r.get("format") == "pbf":
                row["vector_layers"] = r.get("vector_layers") or []       # vector tiles: the page draws them itself
            if admin:
                row["url"], row["file"] = r.get("url"), r.get("file")
            out.append(row)
        out += [dict(r) for r in (self.extra() or [])]
        looks = self.store.pref("layer_looks") or {}
        for row in out:                       # how an overlay is drawn, as set in the layer manager: any overlay, a plugin's too
            lk = looks.get(row["id"]) if row.get("role") == "overlay" else None
            if lk:
                row.update({k: lk[k] for k in ("opacity", "width") if k in lk})
                if lk.get("color"):
                    row["color"], row["color_set"] = lk["color"], True
                row["look"] = lk
        return out

    def set_look(self, lid, body):
        """An overlay's colour (#rrggbb), line width (times the usual, 0.25 to 4) and opacity (0.1 to 1); "reset" goes
        back to how it is drawn by default."""
        if not any(r["id"] == lid and r.get("role") == "overlay" for r in self.list()):
            raise LayerError("Layer not found.")
        looks = dict(self.store.pref("layer_looks") or {})
        lk = {} if body.get("look_reset") else dict(looks.get(lid) or {})
        if "color" in body:
            c = str(body["color"] or "")
            if c and not re.fullmatch(r"#[0-9a-fA-F]{6}", c):
                raise LayerError("A color is written #rrggbb.")
            if c:
                lk["color"] = c.lower()
            else:
                lk.pop("color", None)
        for k, lo, hi in (("width", 0.25, 4.0), ("opacity", 0.1, 1.0)):
            if k in body:
                try:
                    lk[k] = round(max(lo, min(hi, float(body[k]))), 2)
                except (TypeError, ValueError):
                    raise LayerError("That is not a number.")
        if lk:
            looks[lid] = lk
        else:
            looks.pop(lid, None)
        self.store.set_pref("layer_looks", looks)
        return next(r for r in self.list() if r["id"] == lid)

    def get(self, lid):
        if lid == "server" and self.cfg.tiles:
            local = self.server_local()
            return {"id": "server", "type": "xyz", "url": self.cfg.tiles, "refresh_s": 0, "maxzoom": 22, "local": local, "ahead": local}
        r = next((r for r in self._rows() if r["id"] == lid), None)
        if not r:
            raise LayerError("Layer not found.")
        return r

    def add(self, body):
        key = body.get("catalog")
        if key:
            base = next((dict(c) for c in CATALOG if c["key"] == key), None)
            if not base:
                raise LayerError("That source is not in the catalog.")
            if any(r.get("key") == key for r in self._rows()):
                raise LayerError("That source has already been added.")
            if base.get("urls"):
                if self.is_dark():
                    raise LayerError("MeshFu is dark: nothing is fetched from outside.")
                feats = []
                for url, color in base.pop("urls"):
                    try:
                        data, _ = _get(url, timeout=120)
                        for f in json.loads(data).get("features") or []:
                            if f.get("geometry"):
                                feats.append({"type": "Feature", "properties": {"color": color}, "geometry": f["geometry"]})
                    except Exception as e:
                        raise LayerError("The layer could not be fetched: %s" % (str(e)[:120] or e.__class__.__name__))
                lid = uuid.uuid4().hex[:10]
                os.makedirs(self.files, exist_ok=True)
                with open(os.path.join(self.files, lid + ".geojson"), "w", encoding="utf-8") as fh:
                    json.dump({"type": "FeatureCollection", "features": feats}, fh)
                row = {"id": lid, "key": key, "name": base["name"], "type": "geojson", "role": "overlay", "file": lid + ".geojson", "enabled": True, "attribution": base.get("attribution", ""), "color": base.get("color")}
                self._tune(row, body)
                self._save(self._rows() + [row])
                return row
        else:
            kind = body.get("type")
            if kind not in ("xyz", "wms", "pmtiles", "style"):
                raise LayerError("Select a layer type.")
            url = str(body.get("url") or "").strip()
            if not re.match(r"^https?://[^\s]+$", url):
                raise LayerError("Enter the address of the map server, starting with http:// or https://.")
            if kind in ("pmtiles", "style"):
                if self.is_dark():
                    raise LayerError("MeshFu is dark: nothing is fetched from outside.")
                lid = uuid.uuid4().hex[:10]
                row = {"id": lid, "name": str(body.get("name") or "Layer")[:60], "type": kind, "url": url, "enabled": True, "attribution": str(body.get("attribution") or "")[:200], "ahead": False}
                if kind == "pmtiles":
                    try:
                        about = mapfiles.pmtiles_about(url=url, agent=AGENT)
                    except MapFileError as e:
                        raise LayerError(str(e))
                    except Exception as e:
                        raise LayerError("The archive could not be reached: %s" % (str(e)[:120] or e.__class__.__name__))
                    self._pmtiles_row(row, about, body)
                else:
                    try:
                        data, _ = _get(url, timeout=30)
                    except Exception as e:
                        raise LayerError("The style could not be reached: %s" % (str(e)[:120] or e.__class__.__name__))
                    self._style_row(row, data, url)
                self._tune(row, body)
                self._save(self._rows() + [row])
                return row
            if kind == "xyz" and not all(k in url for k in ("{z}", "{x}", "{y}")):
                raise LayerError("A tile server address must contain {z}, {x} and {y}.")
            if kind == "wms" and "{bbox}" not in url:
                url += ("&" if "?" in url else "?") + "BBOX={bbox}"
                for want, add in (("service=", "SERVICE=WMS"), ("request=", "REQUEST=GetMap"), ("srs=", "SRS=EPSG:3857"), ("width=", "WIDTH=256"), ("height=", "HEIGHT=256"),
                                  ("format=", "FORMAT=image/png"), ("transparent=", "TRANSPARENT=true"), ("version=", "VERSION=1.1.1"), ("styles=", "STYLES=")):
                    if want not in url.lower().replace("crs=", "srs="):
                        url += "&" + add
            base = {"type": kind, "url": url, "ahead": bool(body.get("ahead"))}
        base.update(id=uuid.uuid4().hex[:10], name=str(body.get("name") or base.get("name") or "Layer")[:60], role="overlay" if (body.get("role") or base.get("role")) == "overlay" else "base",
                    attribution=str(body.get("attribution") or base.get("attribution") or "")[:200], enabled=True)
        self._tune(base, body)
        self._save(self._rows() + [base])
        return base

    def _pmtiles_row(self, row, about, body):
        row.update(format=about["format"], minzoom=about["minzoom"], maxzoom=about["maxzoom"], bounds=about["bounds"], vector_layers=about["vector_layers"],
                   attribution=row.get("attribution") or about["attribution"], role="overlay" if body.get("role") == "overlay" else "base")
        if about["format"] == "pbf" and not about["vector_layers"]:
            raise LayerError("That archive holds vector tiles but does not list their layers, so MeshFu cannot draw it. Add it through a map style instead.")

    def _style_row(self, row, data, origin=""):
        """A vector map style: its sources are worked out once, so the page asks only this server for its tiles, fonts and pictures."""
        try:
            style = data if isinstance(data, dict) else json.loads(data.decode("utf-8") if isinstance(data, bytes) else data)
            assert isinstance(style, dict) and isinstance(style.get("layers"), list) and isinstance(style.get("sources"), dict) and style["layers"]
        except (ValueError, AssertionError, UnicodeDecodeError):
            raise LayerError("That is not a readable map style (a MapLibre or Mapbox style JSON with sources and layers).")
        if len(style["layers"]) > 1500 or len(style["sources"]) > 20:
            raise LayerError("That style is too large.")
        home = urllib.parse.urlsplit(origin) if origin else None

        def join(u):
            """An address in the style, made whole. A map server set up for its own machine writes "localhost" in its styles: that means the server the style came from."""
            if not home:
                return u
            parts = urllib.parse.urlsplit(urllib.parse.urljoin(origin, u))
            if parts.hostname in ("localhost", "127.0.0.1", "::1") and home.hostname not in ("localhost", "127.0.0.1", "::1"):
                parts = parts._replace(netloc=home.netloc if parts.port in (None, home.port) else "%s:%d" % (home.hostname, parts.port))
            return urllib.parse.urlunsplit(parts)
        rows, remote, zooms = self._rows(), [], []
        for name, src in list(style["sources"].items()):
            if not isinstance(src, dict) or src.get("type") not in ("vector", "raster", "raster-dem", "geojson"):
                raise LayerError('The style\'s source "%s" is of a kind MeshFu cannot show.' % str(name)[:40])
            if src["type"] == "geojson":
                if isinstance(src.get("data"), str):
                    try:
                        src["data"] = json.loads(_get(join(src["data"]), timeout=60)[0])
                    except Exception as e:
                        raise LayerError('The shapes of the style\'s source "%s" could not be fetched: %s' % (str(name)[:40], str(e)[:100]))
                continue
            ref = str(src.get("url") or "")
            local = re.match(r"^(mbtiles|pmtiles|meshfu)://(.+?)/?$", ref)
            if local:                                   # a file layer already on this server, by its name, file name or id
                want = urllib.parse.unquote(local.group(2)).replace("{", "").replace("}", "")
                hit = next((r for r in rows if r["type"] in TILED and want.lower() in (r["id"], r["name"].lower(), os.path.splitext(r["name"].lower())[0])), None)
                if not hit:
                    raise LayerError('The style uses a map file named "%s". Add that file as a layer first, with that name.' % want[:60])
                remote.append({"layer": hit["id"]})
                src.pop("url")
                src.update(minzoom=hit.get("minzoom", 0), maxzoom=hit.get("maxzoom", 14))
            else:
                if ref:                                 # a TileJSON address: read once for where the tiles are
                    try:
                        tj = json.loads(_get(join(ref), timeout=30)[0])
                        tiles = [join(urllib.parse.urljoin(join(ref), t)) for t in tj["tiles"]]
                    except Exception as e:
                        raise LayerError('The style\'s source "%s" could not be read: %s' % (str(name)[:40], str(e)[:100] or e.__class__.__name__))
                    src.pop("url")
                    for k in ("minzoom", "maxzoom", "attribution", "scheme", "bounds"):
                        if k in tj and k not in src:
                            src[k] = tj[k]
                else:
                    tiles = [join(t) for t in src.get("tiles") or [] if isinstance(t, str)]
                if not tiles or not re.match(r"^https?://", tiles[0]):
                    raise LayerError('The style\'s source "%s" does not say where its tiles are.' % str(name)[:40])
                remote.append({"tiles": tiles[0]})
            src["tiles"] = [len(remote) - 1]            # which entry of "remote": turned into an address of this server when handed out
            zooms.append(int(src.get("maxzoom") or 14))
        sprite = style.get("sprite")
        sprite = sprite if isinstance(sprite, str) else sprite[0].get("url") if isinstance(sprite, list) and sprite and isinstance(sprite[0], dict) else None
        keep = {"style": {k: style[k] for k in ("version", "name", "sources", "layers") if k in style}, "remote": remote,
                "glyphs": join(style["glyphs"]) if isinstance(style.get("glyphs"), str) else None, "sprite": join(sprite) if sprite else None}
        os.makedirs(self.files, exist_ok=True)
        with open(os.path.join(self.files, row["id"] + ".style.json"), "w", encoding="utf-8") as fh:
            json.dump(keep, fh)
        row.update(file=row["id"] + ".style.json", role="base", minzoom=0, maxzoom=22, online=any("tiles" in r for r in remote))
        if row["name"] in ("Layer", "style") and style.get("name"):
            row["name"] = str(style["name"])[:60]

    def style(self, lid):
        """The style as the page gets it: every address in it points back at this server."""
        r = self.get(lid)
        if r["type"] != "style":
            raise LayerError("This layer is not a map style.")
        with open(os.path.join(self.files, r["file"]), encoding="utf-8") as fh:
            keep = json.load(fh)
        style = keep["style"]
        for src in style["sources"].values():
            if src.get("type") != "geojson":
                ref = keep["remote"][src["tiles"][0]]
                src["tiles"] = ["/api/layers/%s/{z}/{x}/{y}" % ref["layer"] if "layer" in ref else "/api/layers/%s/vt/%d/{z}/{x}/{y}" % (lid, src["tiles"][0])]
        if keep.get("glyphs"):
            style["glyphs"] = "/api/layers/%s/glyphs/{fontstack}/{range}.pbf" % lid
        if keep.get("sprite"):
            style["sprite"] = "/api/layers/%s/sprite" % lid
        return style

    async def style_part(self, lid, what, *args):
        """A tile, a font piece or the icon sheet of a style, fetched through here and kept. -> (bytes, content type)"""
        r = self.get(lid)
        if r["type"] != "style":
            raise LayerError("This layer is not a map style.")
        with open(os.path.join(self.files, r["file"]), encoding="utf-8") as fh:
            keep = json.load(fh)
        if what == "tile":
            n, z, x, y = args
            if not (0 <= n < len(keep["remote"]) and "tiles" in keep["remote"][n] and 0 <= z <= 24 and 0 <= x < 2 ** z and 0 <= y < 2 ** z):
                raise LayerError("Tile not found.")
            url = keep["remote"][n]["tiles"].replace("{z}", str(z)).replace("{x}", str(x)).replace("{y}", str(y)).replace("{ratio}", "").replace("{r}", "")
            data, ctype = await self._kept(os.path.join(self.cache, lid, "s%d" % n, str(z), str(x), str(y)), url, STATIC_KEEP, self.is_dark(), any_kind=True)
            data = mapfiles.unzipped(data)
            return data, _kind(None, data) if data[:1] in (b"\x89", b"\xff", b"R") else VECTOR_TILE
        if what == "glyphs":
            stack, rng = args
            if not keep.get("glyphs") or not re.fullmatch(r"\d{1,6}-\d{1,6}", rng) or len(stack) > 300 or "/" in stack or ".." in stack:
                raise LayerError("Font not found.")
            url = keep["glyphs"].replace("{fontstack}", urllib.parse.quote(stack)).replace("{range}", rng)
            safe = re.sub(r"[^A-Za-z0-9 ,_-]", "_", stack)
            return (await self._kept(os.path.join(self.cache, lid, "_glyphs", safe, rng), url, STATIC_KEEP, self.is_dark(), any_kind=True))[0], VECTOR_TILE
        suffix = args[0]
        if not keep.get("sprite") or suffix not in (".json", ".png", "@2x.json", "@2x.png"):
            raise LayerError("Picture not found.")
        parts = urllib.parse.urlsplit(keep["sprite"])
        url = urllib.parse.urlunsplit(parts._replace(path=parts.path + suffix))
        data = (await self._kept(os.path.join(self.cache, lid, "_sprite", suffix.replace("@", "at")), url, STATIC_KEEP, self.is_dark(), any_kind=True))[0]
        return data, "application/json" if suffix.endswith(".json") else "image/png"

    @staticmethod
    def _tune(row, body):
        for k, lo, hi, default in (("minzoom", 0, 22, 0), ("maxzoom", 0, 22, 19), ("refresh_s", 0, 86400, 0)):
            v = body.get(k, row.get(k, default))
            try:
                row[k] = max(lo, min(hi, int(v)))
            except (TypeError, ValueError):
                row[k] = default
        try:
            row["opacity"] = max(0.1, min(1.0, float(body.get("opacity", row.get("opacity", 1)))))
        except (TypeError, ValueError):
            row["opacity"] = 1

    def add_file(self, name, data, body, src=None):
        """Add a file layer from data (bytes), or from src: the path of an upload already written to a file in the layers
        folder (so a large file never has to be held in memory). src is moved into place, or removed on any failure."""
        try:
            return self._add_file(name, data, body, src)
        finally:
            if src and os.path.isfile(src):
                os.remove(src)

    def _add_file(self, name, data, body, src):
        ext = os.path.splitext(name or "")[1].lower()
        kind = next((k for k, exts in FILE_TYPES.items() if ext in exts), None)
        if not kind:
            raise LayerError("That file type is not supported. Use MBTiles, PMTiles, GeoTIFF, GeoPackage, GeoJSON, KML, KMZ, GPX, a zipped shapefile, FlatGeobuf, GML, DXF, TopoJSON or a map style (JSON).")
        if (os.path.getsize(src) if src else len(data)) > MAX_FILE[kind]:
            raise LayerError("That file is too large.")
        if src and kind in ("geojson", "kml", "gpx"):          # small kinds (32 MB at most) are read whole
            with open(src, "rb") as fh:
                data = fh.read()

        def put(path):
            if src:
                os.replace(src, path)
            else:
                with open(path, "wb") as fh:
                    fh.write(data)
        lid = uuid.uuid4().hex[:10]
        os.makedirs(self.files, exist_ok=True)
        row = {"id": lid, "name": str(body.get("name") or os.path.splitext(os.path.basename(name))[0])[:60], "type": kind, "enabled": True, "attribution": str(body.get("attribution") or "")[:200]}
        if kind == "mbtiles":
            path = os.path.join(self.files, lid + ".mbtiles")
            put(path)
            try:
                db = sqlite3.connect("file:%s?mode=ro" % path, uri=True)
                meta = dict(db.execute("SELECT name, value FROM metadata").fetchall())
                db.execute("SELECT 1 FROM tiles LIMIT 1").fetchone()
                db.close()
            except sqlite3.Error:
                os.remove(path)
                raise LayerError("That is not a readable MBTiles file.")
            try:                                        # any failure below leaves no file behind
                if (meta.get("format") or "png").lower() == "pbf":
                    row["vector_layers"] = mapfiles.mbtiles_vector_layers(meta)
                    if not row["vector_layers"]:
                        raise LayerError("That MBTiles file holds vector tiles but does not list their layers, so MeshFu cannot draw it.")
                try:
                    zooms = int(float(meta.get("minzoom") or 0)), int(float(meta.get("maxzoom") or 19))
                except (TypeError, ValueError):
                    raise LayerError("That is not a readable MBTiles file.")
            except BaseException:
                os.remove(path)
                raise
            row.update(file=lid + ".mbtiles", role="overlay" if body.get("role") == "overlay" or meta.get("type") == "overlay" else "base", format=(meta.get("format") or "png").lower(),
                       minzoom=zooms[0], maxzoom=zooms[1], attribution=row["attribution"] or str(meta.get("attribution") or "")[:200])
        elif kind in ("pmtiles", "geotiff", "gpkg", "vector"):
            path = os.path.join(self.files, lid + ext)
            put(path)
            try:
                holds = mapfiles.gpkg_holds(path) if kind == "gpkg" else None
                if kind == "pmtiles":
                    row["file"] = lid + ext
                    self._pmtiles_row(row, mapfiles.pmtiles_about(path=path), body)
                elif kind == "geotiff" or holds == "tiles":
                    about = mapfiles.raster_about(path)
                    row.update(type="geotiff" if kind == "geotiff" else "gpkg-tiles", file=lid + ext, role="base" if body.get("role") == "base" else "overlay", raster=about,
                               minzoom=max(0, about["minzoom"] - 3), maxzoom=min(22, about["maxzoom"] + 2), bounds=about["bounds"])
                elif kind == "vector" or holds == "features":
                    shapes = mapfiles.shapes_from(("zip://" + path) if ext == ".zip" else path)
                    os.remove(path)
                    with open(os.path.join(self.files, lid + ".geojson"), "w", encoding="utf-8") as fh:
                        json.dump(shapes, fh)
                    row.update(type="geojson", file=lid + ".geojson", role="overlay", color=str(body.get("color") or "#d0245a")[:9])
                else:
                    raise MapFileError("That GeoPackage holds neither shapes nor map tiles.")
            except BaseException as e:                  # any failure (the Map files plugin missing too): no file left behind
                if os.path.isfile(path):
                    os.remove(path)
                if isinstance(e, (MapFileError, LayerError)):
                    raise LayerError(str(e))
                raise
        else:
            if kind == "geojson":
                try:
                    shapes = json.loads(data.decode("utf-8"))
                    if isinstance(shapes, dict) and isinstance(shapes.get("layers"), list) and isinstance(shapes.get("sources"), dict):     # a map style, not shapes
                        if self.is_dark() and any(isinstance(v, dict) and str(v.get("url") or "").startswith("http") for v in shapes["sources"].values()):
                            raise LayerError("MeshFu is dark: nothing is fetched from outside.")
                        row["type"] = "style"
                        self._style_row(row, shapes)
                        self._tune(row, body)
                        self._save(self._rows() + [row])
                        return row
                    if shapes.get("type") == "Topology":
                        raise LayerError("That is a TopoJSON file: give it the ending .topojson.")
                    if shapes.get("type") not in ("FeatureCollection", "Feature"):
                        raise ValueError
                except (ValueError, AttributeError, UnicodeDecodeError):
                    raise LayerError("That is not a readable GeoJSON file.")
            else:
                shapes = kml_to_geojson(data) if kind == "kml" else gpx_to_geojson(data)
                if not shapes["features"]:
                    raise LayerError("No shapes were found in that file.")
            with open(os.path.join(self.files, lid + ".geojson"), "w", encoding="utf-8") as fh:
                json.dump(shapes, fh)
            row.update(file=lid + ".geojson", role="overlay", color=str(body.get("color") or "#d0245a")[:9])
        self._tune(row, body)
        self._save(self._rows() + [row])
        return row

    def edit(self, lid, body):
        rows = self._rows()
        r = next((r for r in rows if r["id"] == lid), None)
        look = {k: body[k] for k in ("color", "width", "opacity", "look_reset") if k in body}
        if look and (not r or r.get("role") == "overlay"):
            out = self.set_look(lid, look)
            if not r or not (set(body) - set(look)):
                return out
            body = {k: v for k, v in body.items() if k not in look}
        if not r:
            raise LayerError("Layer not found.")
        if "name" in body:
            r["name"] = str(body["name"])[:60] or r["name"]
        if "enabled" in body:
            r["enabled"] = bool(body["enabled"])
        if "attribution" in body:
            r["attribution"] = str(body["attribution"])[:200]
        if "role" in body and r["type"] in TILED:
            r["role"] = "overlay" if body["role"] == "overlay" else "base"
        if "move" in body:
            i = rows.index(r)
            j = max(0, min(len(rows) - 1, i + (1 if int(body["move"]) > 0 else -1)))
            rows.insert(j, rows.pop(i))
        self._tune(r, body)
        self._save(rows)
        return r

    def remove(self, lid):
        rows = self._rows()
        r = next((r for r in rows if r["id"] == lid), None)
        if not r:
            raise LayerError("Layer not found.")
        if r.get("file") and os.path.isfile(os.path.join(self.files, r["file"])):
            os.remove(os.path.join(self.files, r["file"]))
        self.clear_cache(lid)
        self._save([x for x in rows if x["id"] != lid])
        looks = dict(self.store.pref("layer_looks") or {})
        if looks.pop(lid, None) is not None:
            self.store.set_pref("layer_looks", looks)
        return True

    # ---- handing out tiles and shapes
    def _cache_path(self, lid, z, x, y):
        return os.path.join(self.cache, lid, str(z), str(x), str(y))

    async def tile(self, lid, z, x, y, fetch_only=False):
        """One tile: (bytes, content type). Raises LayerError when there is none."""
        r = self.get(lid)
        if not (0 <= z <= 24 and 0 <= x < 2 ** z and 0 <= y < 2 ** z):
            raise LayerError("Tile not found.")
        if r["type"] == "mbtiles":
            def read():
                db = sqlite3.connect("file:%s?mode=ro" % os.path.join(self.files, r["file"]), uri=True)
                try:
                    row = db.execute("SELECT tile_data FROM tiles WHERE zoom_level=? AND tile_column=? AND tile_row=?", (z, x, 2 ** z - 1 - y)).fetchone()
                finally:
                    db.close()
                return row[0] if row else None
            data = await asyncio.to_thread(read)
            if data is None:
                raise LayerError("Tile not found.")
            return mapfiles.unzipped(bytes(data)), PICTURE.get(r.get("format"), "image/png")
        if r["type"] == "pmtiles":
            path, kind = self._cache_path(lid, z, x, y), PICTURE.get(r.get("format"), "image/png")
            if r.get("url") and os.path.isfile(path):               # a piece of an archive on the web, kept from an earlier look
                with open(path, "rb") as fh:
                    return fh.read(), kind
            if r.get("url") and self.is_dark():
                raise LayerError("MeshFu is dark: nothing is fetched from outside.")
            try:
                data = await asyncio.to_thread(lambda: mapfiles.pmtiles_tile(z, x, y, path=None if r.get("url") else os.path.join(self.files, r["file"]), url=r.get("url"), agent=AGENT))
            except Exception as e:
                raise LayerError("The archive could not be read: %s" % (str(e)[:120] or e.__class__.__name__))
            if not data:
                raise LayerError("Tile not found.")
            if r.get("url"):
                os.makedirs(os.path.dirname(path), exist_ok=True)
                with open(path + ".new", "wb") as fh:
                    fh.write(data)
                os.replace(path + ".new", path)
            return data, kind
        if r["type"] in ("geotiff", "gpkg-tiles"):
            path = self._cache_path(lid, z, x, y)                   # cutting a tile from a large picture takes a moment: each is cut once
            if os.path.isfile(path):
                with open(path, "rb") as fh:
                    return fh.read(), "image/png"
            if z > int(r.get("maxzoom") or 22) + 2:
                raise LayerError("This layer has no tiles at that zoom.")
            try:
                data = await asyncio.to_thread(mapfiles.raster_tile, os.path.join(self.files, r["file"]), z, x, y, r.get("raster") or {})
            except Exception as e:
                raise LayerError("The picture could not be read: %s" % (str(e)[:120] or e.__class__.__name__))
            if not data:
                raise LayerError("Tile not found.")
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path + ".new", "wb") as fh:
                fh.write(data)
            os.replace(path + ".new", path)
            return data, "image/png"
        if r["type"] not in ("xyz", "wms"):
            raise LayerError("This layer has no tiles.")
        if z > int(r.get("maxzoom") or 22):
            path = self._cache_path(lid, z, x, y)
            if not os.path.isfile(path):
                raise LayerError("This layer has no tiles at that zoom.")
        url = r["url"].replace("{z}", str(z)).replace("{x}", str(x)).replace("{y}", str(y)).replace("{bbox}", tile_bbox(z, x, y)).replace("{bbox-epsg-3857}", tile_bbox(z, x, y))
        return await self._kept(self._cache_path(lid, z, x, y), url, int(r.get("refresh_s") or 0) or STATIC_KEEP, self.is_dark() and not r.get("local"), fetch_only)

    async def _kept(self, path, url, keep, blocked, fetch_only=False, any_kind=False):
        """What is at url, from the kept copy while that is fresh enough (or the source cannot be asked), otherwise fetched and kept."""
        age = time.time() - os.path.getmtime(path) if os.path.isfile(path) else None
        if age is not None and (age < keep or blocked) and not fetch_only:
            with open(path, "rb") as fh:
                return fh.read(), _kind(path)
        if age is not None and age < keep and fetch_only:
            return b"", ""
        if blocked:
            raise LayerError("MeshFu is dark: nothing is fetched from outside.")
        try:
            data, ctype = await asyncio.to_thread(_get, url)
        except Exception as e:
            if age is not None:                                   # the source is unreachable: an old copy is better than none
                with open(path, "rb") as fh:
                    return fh.read(), _kind(path)
            raise LayerError("The map source could not be reached: %s" % (str(e)[:120] or e.__class__.__name__))
        if not data or not (any_kind or ctype.startswith("image/")):
            raise LayerError("The map source did not return a picture.")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        if shutil.disk_usage(os.path.dirname(path)).free - len(data) < KEEP_FREE:     # never fill the disk the database lives on
            if fetch_only:
                raise OSError(errno.ENOSPC, "Less than 1 GB is free on this server, so no more tiles are kept.")
            return data, _kind(path, data)
        try:
            with open(path + ".new", "wb") as fh:
                fh.write(data)
            os.replace(path + ".new", path)
        except OSError:
            try:
                os.remove(path + ".new")
            except OSError:
                pass
            raise
        return data, _kind(path, data)

    def shapes(self, lid):
        r = self.get(lid)
        if r["type"] not in ("geojson", "kml", "gpx"):
            raise LayerError("This layer has no shapes.")
        with open(os.path.join(self.files, r["file"]), encoding="utf-8") as fh:
            return json.load(fh)

    # ---- the kept copies
    def cache_size(self, lid=None):
        total = n = 0
        for root, _d, files in os.walk(os.path.join(self.cache, lid) if lid else self.cache):
            for f in files:
                total += os.path.getsize(os.path.join(root, f))
                n += 1
        return {"bytes": total, "tiles": n}

    def clear_cache(self, lid):
        import shutil
        if re.fullmatch(r"[a-z0-9]{1,12}", lid or ""):
            shutil.rmtree(os.path.join(self.cache, lid), ignore_errors=True)
        return True

    # ---- downloading an area ahead of time
    def ahead(self, lid, bounds, zmin, zmax):
        r = self.get(lid)
        if r["type"] not in ("xyz", "wms"):
            raise LayerError("Only online layers can be fetched ahead; a file layer is already on this server.")
        if not r.get("ahead") and not r.get("local"):
            raise LayerError("This source does not allow fetching areas ahead of time. Tiles you view are still kept for offline use.")
        if self.is_dark():
            raise LayerError("MeshFu is dark: nothing is fetched from outside.")
        try:
            bounds = [float(b) for b in bounds]
            assert len(bounds) == 4 and bounds[0] < bounds[2] and bounds[1] < bounds[3]
        except (TypeError, ValueError, AssertionError):
            raise LayerError("Give the area as west, south, east, north.")
        zmax = min(int(zmax), int(r.get("maxzoom") or 22))
        todo = tiles_in(bounds, max(0, int(zmin)), zmax)
        job = {"id": uuid.uuid4().hex[:10], "layer": lid, "total": len(todo), "done": 0, "failed": 0, "state": "working", "t": time.time()}
        self.jobs[job["id"]] = job

        async def run():
            for z, x, y in todo:
                if job["state"] != "working" or self.is_dark():
                    job["state"] = "stopped"
                    return
                try:
                    data, _ = await self.tile(lid, z, x, y, fetch_only=True)
                    if data:
                        await asyncio.sleep(0.15)                 # gentle on the source: a handful of tiles a second
                except LayerError:
                    job["failed"] += 1
                except OSError:                               # the disk is full: going on would only fetch and throw away
                    job["state"] = "stopped"
                    return
                job["done"] += 1
            job["state"] = "done"
        job["task"] = asyncio.get_running_loop().create_task(run())
        return self.job(job["id"])

    def job(self, jid):
        j = self.jobs.get(jid)
        if not j:
            raise LayerError("Download not found.")
        return {k: v for k, v in j.items() if k != "task"}

    def stop(self, jid):
        if jid in self.jobs and self.jobs[jid]["state"] == "working":
            self.jobs[jid]["state"] = "stopping"
        return self.job(jid)


def _kind(path, data=None):
    if data is None:
        with open(path, "rb") as fh:
            data = fh.read(12)
    return "image/jpeg" if data[:2] == b"\xff\xd8" else "image/webp" if data[8:12] == b"WEBP" else "image/png"
