"""Reading the map file formats that need a library: PMTiles, GeoTIFF, GeoPackage, shapefiles and the like.

Each reader is an existing, widely used tool, and each is optional: a format whose tool is not installed is
refused with the name of what to install, and everything else keeps working.
  pmtiles    PMTiles archives (raster or vector tiles), as a file or read in pieces from a web address
  rio-tiler  GeoTIFF and other georeferenced pictures (through GDAL): cut into map tiles as they are asked for
  fiona      GeoPackage, shapefile (zipped), FlatGeobuf, GML, DXF, TopoJSON, MapInfo (through GDAL): read into GeoJSON
"""
import gzip, json, os, sqlite3, threading, urllib.request

MAX_FEATURES, MAX_SHAPES_BYTES = 200_000, 96 * 1024 ** 2
PICTURE_KINDS = {1: "pbf", 2: "png", 3: "jpg", 4: "webp", 5: "avif"}        # PMTiles tile types


class MapFileError(Exception):
    pass


def _need(module, extra):
    try:
        return __import__(module)
    except ImportError:
        raise MapFileError("This file type needs the %s package on the server (pip install %s)." % (extra, extra))


def unzipped(data):
    """Vector tiles are usually stored gzipped; a browser wants them plain."""
    return gzip.decompress(data) if data[:2] == b"\x1f\x8b" else data


# ---- PMTiles
_pieces = {}                                    # (source, offset, length) -> bytes: the directories of archives read over the web
_pieces_lock = threading.Lock()


def _reader(path=None, url=None, agent="MeshFu", open_url=None):
    _need("pmtiles", "pmtiles")
    from pmtiles.reader import Reader
    if path:
        fh = open(path, "rb")

        def get(offset, length):
            fh.seek(offset)
            return fh.read(length)
        return Reader(get), fh

    def get(offset, length):
        key = (url, offset, length)
        data = _pieces.get(key)                 # one read: another thread may clear the cache between two
        if data is None:
            want = {"Range": "bytes=%d-%d" % (offset, offset + length - 1)}
            # open_url(url, headers): a caller's own way to open it (a map layer's sign-in)
            with (open_url(url, want) if open_url else urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": agent, **want}), timeout=20)) as r:
                if r.status != 206:
                    raise MapFileError("That server does not support range requests, which a PMTiles address needs.")
                data = r.read()
            if length > 65536:
                return data                     # a large tile: not kept here (the tile cache keeps it)
            with _pieces_lock:                  # tiles are read in several threads at once
                if len(_pieces) > 400:
                    _pieces.clear()
                _pieces[key] = data
        return data
    return Reader(get), None


def pmtiles_about(path=None, url=None, agent="MeshFu", open_url=None):
    """What a PMTiles archive holds: {format, minzoom, maxzoom, vector_layers, attribution, bounds}."""
    try:
        reader, fh = _reader(path, url, agent, open_url)
        try:
            h, meta = reader.header(), reader.metadata() or {}
        finally:
            if fh:
                fh.close()
    except MapFileError:
        raise
    except Exception as e:
        raise MapFileError("That is not a readable PMTiles archive: %s" % (str(e)[:100] or e.__class__.__name__))
    kind = h.get("tile_type")
    fmt = PICTURE_KINDS.get(getattr(kind, "value", kind))
    if not fmt:
        raise MapFileError("That PMTiles archive holds a kind of tile MeshFu does not know.")
    return {"format": fmt, "minzoom": int(h.get("min_zoom") or 0), "maxzoom": int(h.get("max_zoom") or 14), "attribution": str(meta.get("attribution") or "")[:200],
            "vector_layers": [str(v.get("id"))[:60] for v in (meta.get("vector_layers") or []) if v.get("id")][:60],
            "bounds": [h.get("min_lon_e7", 0) / 1e7, h.get("min_lat_e7", 0) / 1e7, h.get("max_lon_e7", 0) / 1e7, h.get("max_lat_e7", 0) / 1e7]}


def pmtiles_tile(z, x, y, path=None, url=None, agent="MeshFu", open_url=None):
    reader, fh = _reader(path, url, agent, open_url)
    try:
        data = reader.get(z, x, y)
    finally:
        if fh:
            fh.close()
    return unzipped(data) if data else None


def mbtiles_vector_layers(meta):
    try:
        return [str(v.get("id"))[:60] for v in json.loads(meta.get("json") or "{}").get("vector_layers") or [] if v.get("id")][:60]
    except (ValueError, AttributeError):
        return []


# ---- georeferenced pictures and files of shapes: read by the Map files plugin (they need GDAL, which is large)
PLUGIN = None                                   # set by the app: PLUGIN(service, **args) calls the Map files plugin


def _plugin(service, why, **args):
    from ..plugin_host.getter import PluginNeeded
    if PLUGIN is None:
        raise PluginNeeded("mapfiles", why)
    try:
        return PLUGIN(service, **args)
    except PluginNeeded:
        raise
    except Exception as e:
        raise MapFileError(str(e)[:300] or e.__class__.__name__)


def raster_about(path):
    return _plugin("raster_about", "read GeoTIFF images, GeoPackages, shapefiles and other map files", path=path)


def raster_tile(path, z, x, y, about):
    """One 256-pixel PNG tile cut from the picture, or None outside it."""
    import base64
    out = _plugin("raster_tile", "read GeoTIFF images, GeoPackages, shapefiles and other map files", path=path, z=z, x=x, y=y, about=about)
    return None if out is None else base64.b64decode(out)


# ---- GeoPackage and other files of shapes
def gpkg_holds(path):
    """What a GeoPackage holds: 'features', 'tiles' or None."""
    try:
        db = sqlite3.connect("file:%s?mode=ro" % path, uri=True)
        try:
            kinds = {r[0] for r in db.execute("SELECT data_type FROM gpkg_contents")}
        finally:
            db.close()
    except sqlite3.Error:
        raise MapFileError("That is not a readable GeoPackage.")
    return "features" if "features" in kinds else "tiles" if "tiles" in kinds else None


def shapes_from(path):
    """Every layer of a vector file as one GeoJSON collection in latitude and longitude (the Map files plugin)."""
    return _plugin("shapes_from", "read GeoTIFF images, GeoPackages, shapefiles and other map files", path=path)
