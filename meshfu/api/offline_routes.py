"""Routes for offline maps in one press (services/offline_maps.py): the list for everyone signed in, changes for admins."""
from fastapi import Body, HTTPException

from ..services.layers import LayerError
from ..services.offline_maps import MAX_TILES


def attach(app, offline, viewer, admin, audit):
    def run(job):
        try:
            return job()
        except LayerError as e:
            raise HTTPException(400, str(e))

    @app.get("/api/offline-maps")
    def offline_list(who=viewer):
        """The regions kept offline, with how far fetching each has got."""
        return {"regions": offline.list(), "max_tiles": MAX_TILES}

    @app.post("/api/offline-maps/estimate")
    def offline_estimate(body: dict = Body(...), who=admin):
        """What keeping an area offline would take: tiles and bytes, for each level of detail."""
        return run(lambda: offline.estimate(body.get("layer", ""), body.get("bounds"), body.get("maxzoom")))

    @app.post("/api/offline-maps")
    async def offline_add(body: dict = Body(...), who=admin):
        """Keep an area's map offline: fetched once, in the background, and kept."""
        r = run(lambda: offline.add(body.get("name", ""), body.get("layer", ""), body.get("bounds"), body.get("maxzoom"), who["name"]))
        audit(who["name"], "offline map started", "%s: %s, %d tiles" % (r["name"], r["layer"], r["total"]))
        return r

    @app.post("/api/offline-maps/{rid}/resume")
    async def offline_resume(rid: str, who=admin):
        """Go on fetching an area kept offline."""
        return run(lambda: offline.resume(rid))

    @app.post("/api/offline-maps/{rid}/stop")
    def offline_stop(rid: str, who=admin):
        """Stop fetching an area kept offline."""
        return run(lambda: offline.stop(rid))

    @app.delete("/api/offline-maps/{rid}")
    def offline_forget(rid: str, tiles: bool = False, who=admin):
        """Forget a region; with tiles=true its tiles go too, except those another region needs."""
        out = run(lambda: offline.forget(rid, tiles))
        audit(who["name"], "offline map forgotten", "%s%s" % (rid, ", %d tiles removed" % out["tiles_removed"] if tiles else ""))
        return out
