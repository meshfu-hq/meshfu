"""Offline maps in one press: a region's whole base map downloaded once and kept on this server.

A region is an area (west, south, east, north), a map layer whose source allows downloading ahead ("ahead" in its
entry, or a source on this machine), and how much detail (zoom levels 0 to the one chosen). Its tiles go into the same
store as tiles that were looked at, so the map shows them with no internet at all.

- the size is worked out before anything is fetched: the number of tiles, and the bytes from the tiles of that layer
  already stored (or a typical figure when there are too few to tell);
- one region is downloaded at a time, gently (a handful of tiles a second), skipping tiles already stored and fresh;
- where it got to is written down as it goes, so a download stopped by a restart, by going dark or by the stop button
  continues from there;
- nothing is fetched while MeshFu is dark;
- tiles that keep failing slow the download down, and it stops with a note when the disk is full, the map layer is
  gone or many tiles in a row could not be fetched (Resume tries those again);
- forgetting a region can also remove its tiles, except those another region still needs.
"""
import asyncio, errno, json, math, os, shutil, tempfile, threading, time, uuid

from .layers import LayerError

MAX_TILES = 500000                     # tiles in one region (about 5 to 15 GB of typical map tiles)
TYPICAL_TILE = 25 * 1024               # bytes, when too few tiles of a layer are stored to tell
SAVE_EVERY = 50                        # tiles between two notes of where a download got to
GIVE_UP = 50                           # tiles in a row that could not be fetched before a download stops
DETAIL = [(10, "Overview: towns and main roads"), (13, "Roads and villages"), (15, "Trails and buildings"), (17, "Most detail")]


def _x(lon, k):
    return min(k - 1, max(0, int((lon + 180) / 360 * k)))


def _y(lat, k):
    lat = max(-85.05, min(85.05, lat))
    return min(k - 1, max(0, int((1 - math.asinh(math.tan(math.radians(lat))) / math.pi) / 2 * k)))


def spans(bounds, zmax, zmin=0):
    """For each zoom: (z, x0, x1, y0, y1), the tiles covering bounds [west, south, east, north]."""
    w, s, e, n = bounds
    out = []
    for z in range(int(zmin), int(zmax) + 1):
        k = 2 ** z
        out.append((z, _x(w, k), _x(e, k), _y(n, k), _y(s, k)))
    return out


def count(bounds, zmax, zmin=0):
    return sum((x1 - x0 + 1) * (y1 - y0 + 1) for _z, x0, x1, y0, y1 in spans(bounds, zmax, zmin))


def tiles(bounds, zmax, start=0, zmin=0):
    """Every tile of the region in a fixed order, from the start-th on (so a download continues where it stopped)."""
    skip = int(start)
    for z, x0, x1, y0, y1 in spans(bounds, zmax, zmin):
        n = (x1 - x0 + 1) * (y1 - y0 + 1)
        if skip >= n:
            skip -= n
            continue
        width = y1 - y0 + 1
        for i in range(skip, n):
            yield z, x0 + i // width, y0 + i % width
        skip = 0


def inside(t, region):
    z, x, y = t
    if z > region["maxzoom"] or z < region.get("minzoom", 0):
        return False
    for zz, x0, x1, y0, y1 in spans(region["bounds"], z, z):
        return x0 <= x <= x1 and y0 <= y <= y1
    return False


class OfflineMaps:
    def __init__(self, layers, data_dir, is_dark=lambda: False, pause=0.15):
        self.layers, self.path, self.is_dark, self.pause = layers, os.path.join(data_dir, "offline-maps.json"), is_dark, pause
        self.regions = []
        self.lock = threading.Lock()           # stop and forget run in worker threads while the downloader saves on the loop
        self.task = None
        self.wake = None
        try:
            with open(self.path, encoding="utf-8") as fh:
                self.regions = json.load(fh).get("regions", [])
        except (OSError, ValueError):
            self.regions = []
        for r in self.regions:
            if r.get("state") in ("working", "stopping"):
                r["state"] = "waiting"          # cut off by a restart: it continues where it got to

    # ---- the list
    def _save(self):
        with self.lock:
            text = json.dumps({"regions": self.regions})
            fd, tmp = tempfile.mkstemp(prefix=".offline-maps-", dir=os.path.dirname(self.path))
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as fh:
                    fh.write(text)
                os.replace(tmp, self.path)
            except BaseException:
                try:
                    os.remove(tmp)
                except OSError:
                    pass
                raise

    def _get(self, rid):
        r = next((r for r in self.regions if r["id"] == rid), None)
        if r is None:
            raise LayerError("Offline map not found.")
        return r

    def view(self, r):
        out = dict(r)
        layer = next((l for l in self.layers.list() if l["id"] == r["layer"]), None)
        out["layer_name"] = layer["name"] if layer else "(removed layer)"
        out["percent"] = round(100.0 * r["done"] / r["total"], 1) if r["total"] else 100.0
        return out

    def list(self):
        return [self.view(r) for r in self.regions]

    # ---- before downloading: what it would take
    def _layer(self, lid):
        r = self.layers.get(lid)
        if r["type"] not in ("xyz", "wms"):
            raise LayerError("Only map layers fetched from a server can be fetched ahead; a map file is already on this server.")
        if not r.get("ahead") and not r.get("local"):
            raise LayerError("This map's source does not allow fetching whole areas. Tiles you view are still kept for offline use.")
        return r

    @staticmethod
    def _bounds(bounds):
        try:
            b = [float(v) for v in bounds]
            assert len(b) == 4 and -180 <= b[0] < b[2] <= 180 and -90 <= b[1] < b[3] <= 90
        except (TypeError, ValueError, AssertionError):
            raise LayerError("Give the area as west, south, east, north.")
        return [round(v, 5) for v in b]

    def tile_size(self, lid):
        """Typical bytes of one tile of this layer: from the tiles already stored, when there are enough."""
        have = self.layers.cache_size(lid)
        return (int(have["bytes"] / have["tiles"]), True) if have["tiles"] >= 50 else (TYPICAL_TILE, False)

    def estimate(self, lid, bounds, maxzoom=None):
        layer, b = self._layer(lid), self._bounds(bounds)
        top = int(layer.get("maxzoom") or 19)
        each, measured = self.tile_size(lid)
        free = shutil.disk_usage(os.path.dirname(self.path)).free
        fits = lambda n: n <= MAX_TILES and n * each < free - 1024 ** 3
        choices = []
        for z, label in DETAIL:
            z = min(z, top)
            if any(c["maxzoom"] == z for c in choices):
                continue
            n = count(b, z)
            choices.append({"maxzoom": z, "label": label, "tiles": n, "bytes": n * each, "allowed": fits(n)})
        if maxzoom is None:                  # the most detail that is allowed, up to "Trails and buildings"
            ok = [c for c in choices if c["allowed"] and c["maxzoom"] <= 15]
            maxzoom = ok[-1]["maxzoom"] if ok else choices[0]["maxzoom"]
        z = max(0, min(int(maxzoom), top))
        n = count(b, z)
        return {"layer": lid, "layer_name": layer["name"], "bounds": b, "maxzoom": z, "tiles": n, "bytes": n * each, "measured": measured,
                "allowed": fits(n), "too_many": n > MAX_TILES, "free_bytes": free, "max_tiles": MAX_TILES, "choices": choices}

    # ---- downloading
    def add(self, name, lid, bounds, maxzoom, who=""):
        est = self.estimate(lid, bounds, maxzoom)
        if est["too_many"]:
            raise LayerError("That is more than %d tiles. Choose less detail or a smaller area." % MAX_TILES)
        if not est["allowed"]:
            raise LayerError("There is not enough free space on this server for that (1 GB is kept free).")
        if self.is_dark():
            raise LayerError("MeshFu is dark: nothing is fetched from outside.")
        r = {"id": uuid.uuid4().hex[:10], "name": (str(name or "").strip() or "Offline map")[:60], "layer": lid, "bounds": est["bounds"], "minzoom": 0,
             "maxzoom": est["maxzoom"], "total": est["tiles"], "done": 0, "fetched": 0, "failed": 0, "bytes_est": est["bytes"], "state": "waiting",
             "created": int(time.time()), "finished": None, "by": who, "note": ""}
        self.regions.append(r)
        self._save()
        self.kick()
        return self.view(r)

    def resume(self, rid):
        r = self._get(rid)
        if r["state"] == "done" and r["failed"]:         # try again the tiles that could not be fetched (stored ones are skipped)
            r.update(state="stopped", done=0, failed=0)
        if r["state"] != "done":
            if self.is_dark():
                raise LayerError("MeshFu is dark: nothing is fetched from outside.")
            r["state"], r["note"] = "waiting", ""
            self._save()
            self.kick()
        return self.view(r)

    def stop(self, rid):
        r = self._get(rid)
        if r["state"] in ("working", "waiting"):
            r["state"] = "stopping" if r["state"] == "working" else "stopped"
            self._save()
        return self.view(r)

    def forget(self, rid, remove_tiles=False):
        r = self._get(rid)
        r["state"] = "stopping" if r["state"] == "working" else r["state"]
        self.regions = [x for x in self.regions if x["id"] != rid]
        self._save()
        removed = 0
        if remove_tiles:
            others = [x for x in self.regions if x["layer"] == r["layer"]]
            for t in tiles(r["bounds"], r["maxzoom"]):
                if any(inside(t, o) for o in others):
                    continue
                try:
                    os.remove(self.layers._cache_path(r["layer"], *t))
                    removed += 1
                except OSError:
                    pass
        return {"forgotten": rid, "tiles_removed": removed}

    def kick(self):
        """Start the downloader if it is not running (inside the server's event loop)."""
        if self.wake is not None:
            self.wake.set()
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return
        if self.task is None or self.task.done():
            self.task = loop.create_task(self.run())

    def close(self):
        if self.task is not None and not self.task.done():
            self.task.cancel()

    async def run(self):
        self.wake = self.wake or asyncio.Event()
        while True:
            r = next((x for x in self.regions if x["state"] == "waiting"), None)
            if r is None:
                self.wake.clear()
                try:
                    await asyncio.wait_for(self.wake.wait(), 600)
                except asyncio.TimeoutError:
                    pass
                continue
            if self.is_dark():                          # waits for MeshFu to come out of dark, then goes on
                r["note"] = "dark"
                await asyncio.sleep(30)
                continue
            await self._one(r)

    def _halt(self, r, note, failed):
        """Stop a download with a note. The last `failed` tiles, the one being fetched included, are tried again when it is
        resumed (the one being fetched is not yet counted as done)."""
        r["done"], r["failed"] = max(0, r["done"] - (failed - 1)), max(0, r["failed"] - failed)
        r["state"], r["note"] = "stopped", note

    async def _one(self, r):
        r["state"], r["note"] = "working", ""
        self._save()
        n = streak = 0
        for t in tiles(r["bounds"], r["maxzoom"], r["done"]):
            if r["state"] != "working" or r not in self.regions:
                r["state"] = "stopped"
                break
            if self.is_dark():
                r["state"], r["note"] = "waiting", "dark"
                break
            try:
                data, _ = await self.layers.tile(r["layer"], *t, fetch_only=True)
                streak = 0
                if data:
                    r["fetched"] += 1
                    await asyncio.sleep(self.pause)       # gentle on the source
            except Exception as e:
                r["failed"] += 1
                streak += 1
                if isinstance(e, OSError) and e.errno == errno.ENOSPC:
                    self._halt(r, "Stopped: less than 1 GB is free on this server.", 1)
                    break
                try:
                    self.layers.get(r["layer"])
                except LayerError:
                    self._halt(r, "Stopped: its map layer was removed.", 1)
                    break
                if streak >= GIVE_UP:
                    self._halt(r, "Stopped: %d tiles in a row could not be fetched. Resume to try again later." % GIVE_UP, streak)
                    break
                await asyncio.sleep(min(30, self.pause * 2 ** min(streak, 8)))      # back off: the source may be down
            r["done"] += 1
            n += 1
            if n % SAVE_EVERY == 0:
                self._save()
        else:
            r["state"], r["finished"] = "done", int(time.time())
        if r in self.regions:
            self._save()
