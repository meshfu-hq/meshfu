"""Map layers: every map source the page shows comes through here.

The page never fetches a map from anywhere but this server. For each layer the server either reads a file it holds
(MBTiles, GeoJSON, KML, KMZ, GPX) or fetches the tile from the layer's source and keeps a copy, so:
- a device that reaches only this server still gets online maps while the server has a way out;
- what was looked at once, or downloaded ahead for an area, is there later without the internet;
- the page can be served over https without the browser blocking plain-http map servers;
- "go dark" stops every outside request in one place.

A layer that changes (weather, for example) has a refresh time: its copies are fetched again when older than that.
"""
import asyncio, errno, io, json, math, os, re, shutil, sqlite3, time, urllib.error, urllib.parse, urllib.request, uuid, xml.etree.ElementTree as ET, zipfile
from ..core import netsafe

from . import mapfiles, netcheck
from .mapfiles import MapFileError

try:
    from .. import __version__ as _VERSION
except ImportError:                       # run outside the package (a test of this file alone)
    _VERSION = "dev"
AGENT = "MeshFu/%s (map layers)" % _VERSION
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
    # OpenFreeMap: free vector tiles of OpenStreetMap (planet, OpenMapTiles schema), no key. Its terms for offline use: at most 3,000
    # tiles and 50 MB in one download, at most 4 requests at once, a User-Agent that names the program (AGENT above).
    {"key": "ofm-liberty", "name": "OpenFreeMap Liberty (vector)", "type": "style", "role": "base", "ahead": True, "ahead_tiles": 3000, "ahead_mb": 50, "max_age_d": 30,
     "url": "https://tiles.openfreemap.org/styles/liberty", "attribution": "OpenFreeMap © OpenMapTiles Data from OpenStreetMap", "about": "full detail, buildings and place names"},
    {"key": "ofm-bright", "name": "OpenFreeMap Bright (vector)", "type": "style", "role": "base", "ahead": True, "ahead_tiles": 3000, "ahead_mb": 50, "max_age_d": 30,
     "url": "https://tiles.openfreemap.org/styles/bright", "attribution": "OpenFreeMap © OpenMapTiles Data from OpenStreetMap", "about": "strong colors"},
    {"key": "ofm-positron", "name": "OpenFreeMap Positron (vector)", "type": "style", "role": "base", "ahead": True, "ahead_tiles": 3000, "ahead_mb": 50, "max_age_d": 30,
     "url": "https://tiles.openfreemap.org/styles/positron", "attribution": "OpenFreeMap © OpenMapTiles Data from OpenStreetMap", "about": "quiet and light"},
    {"key": "ofm-dark", "name": "OpenFreeMap Dark (vector)", "type": "style", "role": "base", "ahead": True, "ahead_tiles": 3000, "ahead_mb": 50, "max_age_d": 30,
     "url": "https://tiles.openfreemap.org/styles/dark", "attribution": "OpenFreeMap © OpenMapTiles Data from OpenStreetMap", "about": "dark, for night use"},
    {"key": "ofm-fiord", "name": "OpenFreeMap Fiord (vector)", "type": "style", "role": "base", "ahead": True, "ahead_tiles": 3000, "ahead_mb": 50, "max_age_d": 30,
     "url": "https://tiles.openfreemap.org/styles/fiord", "attribution": "OpenFreeMap © OpenMapTiles Data from OpenStreetMap", "about": "dark blue-gray"},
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


def _get(url, timeout=20, auth=None):
    if auth is not None:
        try:
            with _open(url, {"Accept": "image/*,*/*"}, timeout, auth) as r:
                return r.read(), r.headers.get("Content-Type") or "image/png"
        except urllib.error.HTTPError as e:             # rebuilt, so nothing of the request (its address) rides along
            raise FetchError("HTTP Error %d: %s" % (e.code, auth.scrub(str(e.reason or ""))[:80]), e.code) from None
        except Exception as e:
            raise FetchError(auth.scrub(str(e))[:200] or e.__class__.__name__) from None
    req = urllib.request.Request(url, headers={"User-Agent": AGENT, "Accept": "image/*,*/*"})
    try:
        with netsafe.urlopen(req, timeout=timeout) as r:
            return r.read(), r.headers.get("Content-Type") or "image/png"
    except netsafe.Refused as e:
        raise FetchError(str(e)) from None


# ---- signing in to a secured map server. The details stay on this server: sealed in the database, opened only for
# a fetch, sent only to the layer's own host (scheme, name and port), never handed to the page.
AUTH_KINDS = ("none", "basic", "bearer", "header", "query")
REFUSED = "The server refused the sign-in."
ASKS = "The server asks for a sign-in."
_HEADER_NAME = re.compile(r"[!#$%&'*+.^_`|~0-9A-Za-z-]{1,64}")
_PARAM_NAME = re.compile(r"[A-Za-z0-9._~-]{1,64}")
_NOT_HEADERS = {"host", "cookie", "cookie2", "set-cookie", "content-length", "content-type", "content-encoding", "content-range", "transfer-encoding", "connection",
                "keep-alive", "upgrade", "te", "trailer", "expect", "range", "if-range", "accept", "accept-encoding", "user-agent", "forwarded", "via", "origin", "referer",
                "max-forwards", "date"}
_NOT_HEADER_STARTS = ("proxy-", "sec-", "x-forwarded-", "x-real-ip", "access-control-")
MOST_USER, MOST_SECRET = 256, 4096


class FetchError(Exception):
    def __init__(self, text, code=None):
        super().__init__(text)
        self.code = code


def _origin(url):
    p = urllib.parse.urlsplit(url.replace("{", "").replace("}", ""))
    return p.scheme.lower(), (p.hostname or "").lower(), p.port or (443 if p.scheme.lower() == "https" else 80)


def _drop_param(url, name):
    """url without the query parameter `name` (the other parameters exactly as written)."""
    head, q, rest = url.partition("?")
    if not q:
        return url
    query, h, frag = rest.partition("#")
    keep = [p for p in query.split("&") if p and urllib.parse.unquote_plus(p.split("=", 1)[0]) != name]
    return head + ("?" + "&".join(keep) if keep else "") + h + frag


class Signed:
    """A layer's sign-in, opened from the vault for fetching."""

    def __init__(self, kind, home, user="", name="", secret=""):
        self.kind, self.home, self.user, self.name, self.secret = kind, _origin(home), user, name, secret

    def applies(self, url):
        """Only the layer's own host gets the details: the same name and port, and https (or the very scheme it was added with)."""
        scheme, host, port = _origin(url)
        if not (host == self.home[1] and port == self.home[2] and scheme in ("https", self.home[0])):
            return False
        # plain http only while the host is still this machine or a private network: a name that pointed there when the
        # sign-in was saved may point elsewhere now (a laptop on another network)
        return scheme == "https" or netcheck.is_local(host)

    def headers(self):
        if self.kind == "basic":
            import base64
            return {"Authorization": "Basic " + base64.b64encode(("%s:%s" % (self.user, self.secret)).encode("utf-8")).decode("ascii")}
        if self.kind == "bearer":
            return {"Authorization": "Bearer " + self.secret}
        if self.kind == "header":
            return {self.name: self.secret}
        return {}

    def sign_url(self, url):
        if self.kind != "query" or not self.applies(url):
            return url
        url = _drop_param(url, self.name)
        head, h, frag = url.partition("#")
        return head + ("&" if "?" in head else "?") + urllib.parse.quote(self.name, safe="") + "=" + urllib.parse.quote(self.secret, safe="") + h + frag

    def strip(self, url):
        """An address as it may be kept or shown: without the key, when the key belongs in it."""
        return _drop_param(url, self.name) if self.kind == "query" and self.applies(url) else url

    def scrub(self, text):
        """Text (an error message) with the secret taken out, in every form it may have been written in."""
        for s in {self.secret, urllib.parse.quote(self.secret, safe=""), urllib.parse.quote_plus(self.secret)} - {""}:
            text = text.replace(s, "…")
        return text


class _SameHostOnly(netsafe.Redirects):
    """Follows a redirect, signing the next request only when it goes to the layer's own host. The sign-in headers are
    "unredirected" headers, so the standard handler never carries them; they are added again only here."""

    def __init__(self, auth):
        self.auth = auth

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if self.auth.kind == "query":
            newurl = self.auth.sign_url(newurl)
        new = super().redirect_request(req, fp, code, msg, headers, newurl)
        if new is not None and self.auth.applies(new.full_url):
            for k, v in self.auth.headers().items():
                new.add_unredirected_header(k, v)
        return new


def _open(url, headers, timeout, auth):
    """An open response for url, signed in with auth (a Signed) where it applies."""
    netsafe.check(url)
    url = auth.sign_url(url)
    req = urllib.request.Request(url, headers={"User-Agent": AGENT, **headers})
    if auth.applies(url):
        for k, v in auth.headers().items():
            req.add_unredirected_header(k, v)
    return urllib.request.build_opener(_SameHostOnly(auth)).open(req, timeout=timeout)


def _fetch(url, timeout=20, auth=None):
    return _get(url, timeout=timeout) if auth is None else _get(url, timeout=timeout, auth=auth)


def _control(text):
    return any(ord(c) < 32 or ord(c) == 127 for c in text)


def check_auth(body, url, old=None):
    """The sign-in asked for (body: {kind, user, password, token, name, value}) checked: -> (kind, user, name, secret).
    secret is None when an unchanged one is kept (old: the layer's stored sign-in, same kind)."""
    body = body if isinstance(body, dict) else {}
    kind = str(body.get("kind") or "none")
    if kind not in AUTH_KINDS:
        raise LayerError("Select a kind of sign-in.")
    if kind == "none":
        return "none", "", "", ""
    same = bool(old) and old.get("kind") == kind
    field = {"basic": "password", "bearer": "token"}.get(kind, "value")
    secret = body.get(field)
    secret = None if secret in (None, "") else str(secret)
    user = name = ""
    if kind == "basic":
        user = str(body.get("user") if body.get("user") is not None else (old or {}).get("user", "") if same else "").strip()
        if not user:
            raise LayerError("Enter the user name.")
        if ":" in user:
            raise LayerError("A user name cannot contain a colon.")
        if len(user) > MOST_USER:
            raise LayerError("A sign-in detail is too long.")
        if secret is None and not same:
            secret = ""                                  # Basic sign-in with an empty password
    elif kind in ("header", "query"):
        name = str(body.get("name") if body.get("name") is not None else (old or {}).get("name", "") if same else "").strip()
        if not name:
            raise LayerError("Enter the header name." if kind == "header" else "Enter the parameter name.")
        if kind == "header" and (not _HEADER_NAME.fullmatch(name) or name.lower() in _NOT_HEADERS or name.lower().startswith(_NOT_HEADER_STARTS)):
            raise LayerError("That header name is not allowed.")
        if kind == "query" and not _PARAM_NAME.fullmatch(name):
            raise LayerError("That parameter name is not allowed.")
    if secret is None and not same:
        raise LayerError({"bearer": "Enter the token.", "header": "Enter the header value.", "query": "Enter the key."}[kind])
    if secret is not None:
        if kind != "basic":
            secret = secret.strip()
        if len(secret) > MOST_SECRET:
            raise LayerError("A sign-in detail is too long.")
        if _control(secret) or _control(user):
            raise LayerError("Sign-in details cannot contain line breaks or other control characters.")
        if kind in ("bearer", "header") and not all(32 <= ord(c) < 127 for c in secret):
            raise LayerError("A token or header value can hold only plain letters, digits and punctuation.")
        if kind == "bearer" and " " in secret:
            raise LayerError("A token cannot contain spaces.")
        if not secret and kind != "basic":
            raise LayerError({"bearer": "Enter the token.", "header": "Enter the header value.", "query": "Enter the key."}[kind])
    scheme, host, _port = _origin(url)
    if scheme != "https" and not (scheme == "http" and host and netcheck.is_local(host)):
        raise LayerError("Sign-in details can be sent only to an https address. Use https, or an address on this machine or a private network.")
    return kind, user, name, secret


class Layers:
    def __init__(self, store, cfg, is_dark=lambda: False, extra=lambda: [], seal=None, unseal=None):
        self.store, self.cfg, self.is_dark, self.extra = store, cfg, is_dark, extra       # extra: map layers plugins offer
        self.seal, self.unseal = seal, unseal           # the vault's, for the sign-in details of secured map servers
        self.files = os.path.join(cfg.data_dir, "layers")
        self.cache = os.path.join(cfg.data_dir, "tilecache")
        self.jobs = {}
        self.refused = {}                               # layer id -> the status (401, 403) its server last answered a fetch with
        self._server_local = ("", False)

    # ---- sign-in to a secured map server
    def _signed(self, r):
        """The layer's sign-in, opened for a fetch (None when it has none)."""
        a = r.get("auth")
        if not a or a.get("kind") in (None, "none") or not r.get("url"):
            return None
        try:
            secret = (self.unseal or (lambda v: v))(a.get("secret") or "") or ""
        except Exception:
            raise LayerError("The sign-in of this layer could not be read. Enter it again.")
        return Signed(a["kind"], r["url"], a.get("user", ""), a.get("name", ""), secret)

    def _set_auth(self, row, body):
        """Set, change or remove the sign-in of an online layer from body["auth"]; an unchanged secret need not be given again."""
        old = row.get("auth")
        kind, user, name, secret = check_auth(body, row["url"], old)
        if kind == "none":
            row.pop("auth", None)
        else:
            if not self.seal:
                raise LayerError("This server cannot keep sign-in details.")
            row["auth"] = {"kind": kind, "user": user, "name": name, "secret": self.seal(secret) if secret is not None else old["secret"]}
            if kind == "query":
                row["url"] = _drop_param(row["url"], name)     # a key written into the address is kept sealed instead
        self.refused.pop(row["id"], None)

    def _noted(self, lid, err):
        """Remember a refusal (401 or 403) so the layer list can say so."""
        code = getattr(err, "code", None)
        if code in (401, 403) and lid:
            self.refused[lid] = code

    def _public(self, r, admin):
        row = {k: r.get(k) for k in ("id", "name", "type", "role", "attribution", "minzoom", "maxzoom", "opacity", "refresh_s", "enabled", "ahead", "key", "bounds", "color",
                                  "max_age_d", "ahead_tiles", "ahead_mb", "fetched")}
        row["online"] = r["type"] in ("xyz", "wms") or bool(r.get("url"))
        if r.get("format") == "pbf":
            row["vector_layers"] = r.get("vector_layers") or []       # vector tiles: the page draws them itself
        a = r.get("auth")
        if admin:
            row["url"], row["file"] = r.get("url"), r.get("file")
            if a:                                       # which sign-in is set, never the secret
                row["auth"] = {"kind": a["kind"], "set": True, **({"user": a.get("user", "")} if a["kind"] == "basic" else {}),
                               **({"name": a.get("name", "")} if a["kind"] in ("header", "query") else {}), "plain_http": _origin(r["url"])[0] == "http"}
        code = self.refused.get(r["id"])
        if code and (a or code == 401):
            row["problem"] = REFUSED if a else ASKS
        return row

    def public(self, lid):
        return next(r for r in self.list(admin=True) if r["id"] == lid)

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
            out.append(self._public(r, admin))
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
            if base.get("type") == "style":
                if self.is_dark():
                    raise LayerError("MeshFu is dark: nothing is fetched from outside.")
                lid = uuid.uuid4().hex[:10]
                row = {"id": lid, "key": key, "name": base["name"], "type": "style", "url": base["url"], "enabled": True,
                       "attribution": base.get("attribution", ""), "ahead": bool(base.get("ahead"))}
                for k in ("ahead_tiles", "ahead_mb", "max_age_d"):
                    if base.get(k):
                        row[k] = base[k]
                try:
                    data, _ = _fetch(base["url"], 30)
                except Exception as e:
                    raise LayerError("The style could not be reached: %s" % (str(e)[:120] or e.__class__.__name__))
                self._style_row(row, data, base["url"])
                self._tune(row, body)
                self._save(self._rows() + [row])
                return row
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
            lid = uuid.uuid4().hex[:10]
            signin = {"id": lid, "url": url}
            if body.get("auth"):
                self._set_auth(signin, body["auth"])     # checked (and the key taken out of the address) before anything is fetched
                url = signin["url"]
            auth = self._signed(signin)
            if kind in ("pmtiles", "style"):
                if self.is_dark():
                    raise LayerError("MeshFu is dark: nothing is fetched from outside.")
                row = {"id": lid, "name": str(body.get("name") or "Layer")[:60], "type": kind, "url": url, "enabled": True, "attribution": str(body.get("attribution") or "")[:200], "ahead": False}
                if signin.get("auth"):
                    row["auth"] = signin["auth"]
                if kind == "pmtiles":
                    seen = {}
                    try:
                        about = mapfiles.pmtiles_about(url=url, agent=AGENT, **self._pm_open(auth, seen))
                    except Exception as e:
                        if seen.get("code") in (401, 403) and auth:
                            raise LayerError(REFUSED)
                        if isinstance(e, MapFileError):
                            raise LayerError(auth.scrub(str(e)) if auth else str(e))
                            raise LayerError(REFUSED)
                        raise LayerError("The archive could not be reached: %s" % ((auth.scrub(str(e)) if auth else str(e))[:120] or e.__class__.__name__))
                    self._pmtiles_row(row, about, body)
                else:
                    try:
                        data, _ = _fetch(url, 30, auth)
                    except Exception as e:
                        if getattr(e, "code", None) in (401, 403) and auth:
                            raise LayerError(REFUSED)
                        raise LayerError("The style could not be reached: %s" % (str(e)[:120] or e.__class__.__name__))
                    self._style_row(row, data, url, auth)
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
            base = {"type": kind, "url": url, "ahead": bool(body.get("ahead")), "id": lid}
            if signin.get("auth"):
                base["auth"] = signin["auth"]
        base.update(id=base.get("id") or uuid.uuid4().hex[:10], name=str(body.get("name") or base.get("name") or "Layer")[:60], role="overlay" if (body.get("role") or base.get("role")) == "overlay" else "base",
                    attribution=str(body.get("attribution") or base.get("attribution") or "")[:200], enabled=True)
        self._tune(base, body)
        self._save(self._rows() + [base])
        return base

    @staticmethod
    def _pm_open(auth, seen=None):
        """How a PMTiles archive on the web is read with the layer's sign-in: {"open_url": ...} for mapfiles, or {} without one."""
        if auth is None:
            return {}

        def open_url(url, headers):
            try:
                return _open(url, headers, 20, auth)
            except urllib.error.HTTPError as e:
                if seen is not None:
                    seen["code"] = e.code
                raise FetchError("HTTP Error %d" % e.code, e.code) from None
            except Exception as e:
                raise FetchError(auth.scrub(str(e))[:200] or e.__class__.__name__) from None
        return {"open_url": open_url}

    def _pmtiles_row(self, row, about, body):
        row.update(format=about["format"], minzoom=about["minzoom"], maxzoom=about["maxzoom"], bounds=about["bounds"], vector_layers=about["vector_layers"],
                   attribution=row.get("attribution") or about["attribution"], role="overlay" if body.get("role") == "overlay" else "base")
        if about["format"] == "pbf" and not about["vector_layers"]:
            raise LayerError("That archive holds vector tiles but does not list their layers, so MeshFu cannot draw it. Add it through a map style instead.")

    def _style_row(self, row, data, origin="", auth=None):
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
            if home:
                parts = urllib.parse.urlsplit(urllib.parse.urljoin(origin, u))
                if parts.hostname in ("localhost", "127.0.0.1", "::1") and home.hostname not in ("localhost", "127.0.0.1", "::1"):
                    parts = parts._replace(netloc=home.netloc if parts.port in (None, home.port) else "%s:%d" % (home.hostname, parts.port))
                u = urllib.parse.urlunsplit(parts)
            # an address written in the style: http(s) only, and not this server itself unless the style came from it
            # (an uploaded style has no home: its addresses count as coming from elsewhere)
            try:
                return netsafe.check(u, origin or "http://uploaded-style.invalid/")
            except netsafe.Refused as e:
                raise LayerError("The style asks for an address MeshFu will not fetch (%s): %s" % (str(u)[:80], e))
        rows, remote, zooms = self._rows(), [], []
        for name, src in list(style["sources"].items()):
            if not isinstance(src, dict) or src.get("type") not in ("vector", "raster", "raster-dem", "geojson"):
                raise LayerError('The style\'s source "%s" is of a kind MeshFu cannot show.' % str(name)[:40])
            if src["type"] == "geojson":
                if isinstance(src.get("data"), str):
                    try:
                        src["data"] = json.loads(_fetch(join(src["data"]), 60, auth)[0])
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
                        tj = json.loads(_fetch(join(ref), 30, auth)[0])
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
                remote.append({"tiles": auth.strip(tiles[0]) if auth else tiles[0]})     # a key is added again when fetching
            src["tiles"] = [len(remote) - 1]            # which entry of "remote": turned into an address of this server when handed out
            zooms.append(int(src.get("maxzoom") or 14))
        sprite = style.get("sprite")
        sprite = sprite if isinstance(sprite, str) else sprite[0].get("url") if isinstance(sprite, list) and sprite and isinstance(sprite[0], dict) else None
        strip = auth.strip if auth else (lambda u: u)
        keep = {"style": {k: style[k] for k in ("version", "name", "sources", "layers") if k in style}, "remote": remote,
                "glyphs": strip(join(style["glyphs"])) if isinstance(style.get("glyphs"), str) else None, "sprite": strip(join(sprite)) if sprite else None}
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

    async def style_part(self, lid, what, *args, fetch_only=False, force=False):
        """A tile, a font piece or the icon sheet of a style, fetched through here and kept. -> (bytes, content type)"""
        r = self.get(lid)
        if r["type"] != "style":
            raise LayerError("This layer is not a map style.")
        with open(os.path.join(self.files, r["file"]), encoding="utf-8") as fh:
            keep = json.load(fh)
        signed = {"auth": self._signed(r), "owner": lid}
        if what == "tile":
            n, z, x, y = args
            if not (0 <= n < len(keep["remote"]) and "tiles" in keep["remote"][n] and 0 <= z <= 24 and 0 <= x < 2 ** z and 0 <= y < 2 ** z):
                raise LayerError("Tile not found.")
            url = keep["remote"][n]["tiles"].replace("{z}", str(z)).replace("{x}", str(x)).replace("{y}", str(y)).replace("{ratio}", "").replace("{r}", "")
            data, ctype = await self._kept(os.path.join(self.cache, lid, "s%d" % n, str(z), str(x), str(y)), url, 0 if force else self._keep(r), self.is_dark(), fetch_only=fetch_only, any_kind=True, **signed)
            data = mapfiles.unzipped(data)
            return data, _kind(None, data) if data[:1] in (b"\x89", b"\xff", b"R") else VECTOR_TILE
        if what == "glyphs":
            stack, rng = args
            if not keep.get("glyphs") or not re.fullmatch(r"\d{1,6}-\d{1,6}", rng) or len(stack) > 300 or "/" in stack or ".." in stack:
                raise LayerError("Font not found.")
            url = keep["glyphs"].replace("{fontstack}", urllib.parse.quote(stack)).replace("{range}", rng)
            safe = re.sub(r"[^A-Za-z0-9 ,_-]", "_", stack)
            return (await self._kept(os.path.join(self.cache, lid, "_glyphs", safe, rng), url, 0 if force else self._keep(r), self.is_dark(), fetch_only=fetch_only, any_kind=True, **signed))[0], VECTOR_TILE
        suffix = args[0]
        if not keep.get("sprite") or suffix not in (".json", ".png", "@2x.json", "@2x.png"):
            raise LayerError("Picture not found.")
        parts = urllib.parse.urlsplit(keep["sprite"])
        url = urllib.parse.urlunsplit(parts._replace(path=parts.path + suffix))
        data = (await self._kept(os.path.join(self.cache, lid, "_sprite", suffix.replace("@", "at")), url, 0 if force else self._keep(r), self.is_dark(), fetch_only=fetch_only, any_kind=True, **signed))[0]
        return data, "application/json" if suffix.endswith(".json") else "image/png"

    @staticmethod
    def _keep(r):
        """How long a kept copy of this layer's tiles is used before it is fetched again: a layer that changes (weather) by its
        refresh time, else the number of days chosen for it (max_age_d), else 60 days. A failed fetch still serves the old copy."""
        return int(r.get("refresh_s") or 0) or int(r.get("max_age_d") or 0) * 86400 or STATIC_KEEP

    @staticmethod
    def _tune(row, body):
        for k, lo, hi, default in (("minzoom", 0, 22, 0), ("maxzoom", 0, 22, 19), ("refresh_s", 0, 86400, 0), ("max_age_d", 0, 3650, 0)):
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
        if "auth" in body:
            if not r.get("url") or r.get("key"):
                raise LayerError("Only a layer added by its address can have a sign-in.")
            self._set_auth(r, body["auth"])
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

    async def tile(self, lid, z, x, y, fetch_only=False, force=False):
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
            auth, seen = self._signed(r), {}
            try:
                data = await asyncio.to_thread(lambda: mapfiles.pmtiles_tile(z, x, y, path=None if r.get("url") else os.path.join(self.files, r["file"]), url=r.get("url"), agent=AGENT,
                                                                             **self._pm_open(auth, seen)))
            except Exception as e:
                self._noted(lid, FetchError("", seen.get("code") or getattr(e, "code", None)))
                if seen.get("code") in (401, 403) and auth:
                    raise LayerError(REFUSED)
                raise LayerError("The archive could not be read: %s" % ((auth.scrub(str(e)) if auth else str(e))[:120] or e.__class__.__name__))
            self.refused.pop(lid, None)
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
        return await self._kept(self._cache_path(lid, z, x, y), url, 0 if force else self._keep(r), self.is_dark() and not r.get("local"), fetch_only,
                                auth=self._signed(r), owner=lid)

    async def _kept(self, path, url, keep, blocked, fetch_only=False, any_kind=False, auth=None, owner=None):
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
            data, ctype = await (asyncio.to_thread(_get, url) if auth is None else asyncio.to_thread(_get, url, 20, auth))
        except Exception as e:
            self._noted(owner, e)
            if age is not None:                                   # the source is unreachable: an old copy is better than none
                with open(path, "rb") as fh:
                    return fh.read(), _kind(path)
            if getattr(e, "code", None) in (401, 403) and auth:
                raise LayerError(REFUSED)
            raise LayerError("The map source could not be reached: %s" % (str(e)[:120] or e.__class__.__name__))
        self.refused.pop(owner, None)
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
    def _style_steps(self, r, bounds, zmin, zmax):
        """Everything a vector style needs for an area: its tiles (each tile source down to the source's own highest zoom), its icon
        sheet and the first font pieces of every font it uses. Sources that are files on this server need nothing."""
        with open(os.path.join(self.files, r["file"]), encoding="utf-8") as fh:
            keep = json.load(fh)
        steps, fonts = [], []
        for src in keep["style"]["sources"].values():
            if src.get("type") == "geojson" or not src.get("tiles"):
                continue
            n = src["tiles"][0]
            if "tiles" not in keep["remote"][n]:
                continue
            top = min(zmax, int(src.get("maxzoom") or 14))
            steps += [("s", n, z, x, y) for z, x, y in tiles_in(bounds, zmin, top)] if top >= zmin else []
        if keep.get("sprite"):
            steps += [("sprite", suffix) for suffix in (".json", ".png", "@2x.json", "@2x.png")]
        if keep.get("glyphs"):
            for layer in keep["style"]["layers"]:
                f = (layer.get("layout") or {}).get("text-font")
                if isinstance(f, list) and f and all(isinstance(x, str) for x in f) and ",".join(f) not in fonts and len(fonts) < 8:
                    fonts.append(",".join(f))
            steps += [("glyph", stack, rng) for stack in fonts for rng in ("0-255", "256-511")]
        return steps

    def ahead(self, lid, bounds, zmin, zmax, dry=False, refetch=False, label=""):
        r = self.get(lid)
        if r["type"] not in ("xyz", "wms", "style"):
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
        zmin = max(0, int(zmin))
        if r["type"] == "style":
            steps = self._style_steps(r, bounds, zmin, int(zmax))
        else:
            zmax = min(int(zmax), int(r.get("maxzoom") or 22))
            steps = [("tile", z, x, y) for z, x, y in tiles_in(bounds, zmin, zmax)]
        tiles = sum(1 for st in steps if st[0] in ("tile", "s"))
        cap, mb = int(r.get("ahead_tiles") or 0), int(r.get("ahead_mb") or 0)
        if cap and tiles > cap:
            raise LayerError("That area is %d tiles at those zooms; this source allows %d in one download. Choose a smaller district, "
                             "or a lower highest zoom." % (tiles, cap))
        if dry:
            return {"tiles": tiles, "requests": len(steps), "limit_tiles": cap or None, "limit_mb": mb or None}
        job = {"id": uuid.uuid4().hex[:10], "layer": lid, "total": len(steps), "done": 0, "failed": 0, "bytes": 0, "state": "working", "t": time.time(), "refetch": bool(refetch)}
        self.jobs[job["id"]] = job

        async def run():
            for st in steps:
                if job["state"] != "working" or self.is_dark():
                    job["state"] = "stopped"
                    return
                try:
                    if st[0] == "tile":
                        data, _ = await self.tile(lid, st[1], st[2], st[3], fetch_only=True, force=refetch)
                    elif st[0] == "s":
                        data, _ = await self.style_part(lid, "tile", st[1], st[2], st[3], st[4], fetch_only=True, force=refetch)
                    elif st[0] == "sprite":
                        data, _ = await self.style_part(lid, "sprite", st[1], fetch_only=True, force=refetch)
                    else:
                        data, _ = await self.style_part(lid, "glyphs", st[1], st[2], fetch_only=True, force=refetch)
                    if data:
                        job["bytes"] += len(data)
                        await asyncio.sleep(0.15)                 # gentle on the source: a handful of tiles a second, one at a time
                except LayerError:
                    job["failed"] += 1
                except OSError:                               # the disk is full: going on would only fetch and throw away
                    job["state"] = "stopped"
                    return
                job["done"] += 1
                if mb and job["bytes"] > mb * 1048576:
                    job["state"], job["note"] = "stopped", "This source allows %d MB in one download: stopped there. Start another for the rest." % mb
                    return
            job["state"] = "done"
            self._fetched(lid, bounds, zmin, int(zmax), label)
        job["task"] = asyncio.get_running_loop().create_task(run())
        return self.job(job["id"])

    def _fetched(self, lid, bounds, zmin, zmax, label=""):
        """Remember that this area was fetched ahead (newest first, the last 20), so the page offers Refetch for it afterwards."""
        rows = self._rows()
        r = next((r for r in rows if r["id"] == lid), None)
        if not r:
            return
        area = [round(b, 5) for b in bounds]
        kept = [f for f in r.get("fetched") or [] if not (f["bounds"] == area and f["z"] == [zmin, zmax])]
        r["fetched"] = ([{"bounds": area, "z": [zmin, zmax], "t": time.time(), "label": str(label or "")[:60]}] + kept)[:20]
        self._save(rows)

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
