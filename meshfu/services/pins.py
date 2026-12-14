"""Pinned sites: places people keep on this server (a camp, a water point, a rally point), shown on everyone's map in
the Pins pane. Unlike a mesh waypoint, a pin is not sent on the air by itself: it stays here until someone removes
it. One can be sent to the mesh as a waypoint (through a radio, from the pane), and shown to TAK devices (SifuTAK):
those pins are TAK markers, put again every few hours so they never go stale while they are wanted.
"""
import math, re, secrets, time

MOST = 2000
NAME_MOST, NOTE_MOST = 60, 400
TAK_TYPE = "b-m-p-s-m"                  # a spot map marker in TAK apps
TAK_STALE = 7 * 86400                   # the longest a thing may last; it is put again long before that
TAK_AGAIN = 6 * 3600
COLOR = re.compile(r"^#[0-9a-fA-F]{6}$")


def _icon(v):
    v = str(v or "").strip()
    return v if v and len(v) <= 16 and not any(c in v for c in "<>&\"'\n") else ""


class Pins:
    def __init__(self, store, hub=None, tak=None):
        self.store, self.hub, self.tak = store, hub, tak
        self.store._run("CREATE TABLE IF NOT EXISTS pins (id TEXT PRIMARY KEY, name TEXT NOT NULL, lat REAL NOT NULL, lon REAL NOT NULL, "
                        "icon TEXT, color TEXT, note TEXT, tak INTEGER NOT NULL DEFAULT 0, by TEXT, t REAL, changed REAL)")
        self._last_tak = 0.0

    # ---- reading
    def list(self):
        rows = self.store._all("SELECT * FROM pins ORDER BY name COLLATE NOCASE")
        for r in rows:
            r["tak"] = bool(r["tak"])
        return rows

    def get(self, pid):
        r = self.store._one("SELECT * FROM pins WHERE id=?", (str(pid),))
        if r:
            r["tak"] = bool(r["tak"])
        return r

    # ---- changing
    def _clean(self, body, old=None):
        out = dict(old or {})
        if "name" in body or not old:
            name = str(body.get("name") or "").strip()
            if not name:
                raise ValueError("Enter a name.")
            out["name"] = name[:NAME_MOST]
        for k in ("lat", "lon"):
            if k in body or not old:
                try:
                    v = float(body.get(k))
                except (TypeError, ValueError):
                    raise ValueError("Enter a latitude and a longitude.")
                if not math.isfinite(v) or abs(v) > (90 if k == "lat" else 180):
                    raise ValueError("The latitude must be between -90 and 90, the longitude between -180 and 180.")
                out[k] = round(v, 6)
        if "icon" in body or not old:
            out["icon"] = _icon(body.get("icon")) or "📌"
        if "color" in body:
            c = str(body.get("color") or "")
            out["color"] = c if COLOR.match(c) else ""
        if "note" in body:
            out["note"] = str(body.get("note") or "").strip()[:NOTE_MOST]
        if "tak" in body:
            out["tak"] = bool(body.get("tak"))
        return out

    def add(self, body, who):
        if (self.store._one("SELECT COUNT(*) AS n FROM pins") or {}).get("n", 0) >= MOST:
            raise ValueError("There are %d pinned sites already: remove some first." % MOST)
        p = self._clean(body)
        p.update(id=secrets.token_hex(6), by=who, t=time.time(), changed=time.time())
        p.setdefault("color", ""); p.setdefault("note", ""); p.setdefault("tak", False)
        self.store._run("INSERT INTO pins (id, name, lat, lon, icon, color, note, tak, by, t, changed) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                        (p["id"], p["name"], p["lat"], p["lon"], p["icon"], p["color"], p["note"], int(p["tak"]), p["by"], p["t"], p["changed"]))
        self._show(p)
        self._told()
        return self.get(p["id"])

    def edit(self, pid, body):
        old = self.get(pid)
        if not old:
            raise KeyError(pid)
        p = self._clean(body, old)
        p["changed"] = time.time()
        self.store._run("UPDATE pins SET name=?, lat=?, lon=?, icon=?, color=?, note=?, tak=?, changed=? WHERE id=?",
                        (p["name"], p["lat"], p["lon"], p["icon"], p.get("color") or "", p.get("note") or "", int(bool(p.get("tak"))), p["changed"], pid))
        self._show(p)
        self._told()
        return self.get(pid)

    def remove(self, pid):
        old = self.get(pid)
        if not old:
            raise KeyError(pid)
        self.store._run("DELETE FROM pins WHERE id=?", (str(pid),))
        self._hide(pid)
        self._told()

    # ---- TAK devices (SifuTAK)
    def _spec(self, p):
        spec = {"name": p["name"], "lat": p["lat"], "lon": p["lon"], "type": TAK_TYPE, "stale": TAK_STALE,
                "remarks": (p.get("note") or "")}
        if p.get("color"):
            spec["color"] = p["color"]
        return spec

    def _show(self, p):
        if not self.tak:
            return
        try:
            if p.get("tak"):
                self.tak.thing_put("pins", p["id"], self._spec(p))
            else:
                self.tak.thing_drop("pins", p["id"])
        except Exception:
            pass                                          # the TAK part may be off or full: the pin is kept anyway

    def _hide(self, pid):
        if self.tak:
            try:
                self.tak.thing_drop("pins", pid)
            except Exception:
                pass

    def keep_on_tak(self, now=None):
        """Put the pins shown to TAK devices again (at the start and every few hours), so they never go stale."""
        now = now or time.time()
        if now - self._last_tak < TAK_AGAIN:
            return 0
        self._last_tak = now
        n = 0
        for p in self.list():
            if p["tak"]:
                self._show(p)
                n += 1
        return n

    def _told(self):
        if self.hub:
            try:
                self.hub.publish(None, "pins", None)
            except Exception:
                pass
