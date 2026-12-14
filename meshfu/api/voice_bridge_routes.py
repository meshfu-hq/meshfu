"""Routes for voice bridges (services/voice_bridges.py): the list for everyone signed in, changes for admins."""
from fastapi import Body, HTTPException

from ..drivers.base import RadioError


def attach(app, voice_bridges, viewer, admin, audit):
    async def run(job):
        try:
            return await job()
        except RadioError as e:
            raise HTTPException(400, str(e))

    @app.get("/api/voice-bridges")
    def voice_bridges_list(who=viewer):
        """The voice bridges: each end (a Meshtastic channel's push-to-talk, a Reticulum voice room, an analog radio, or a
        text-only channel whose messages an analog radio speaks), what each carries, what stands in the way, and who is
        talking now."""
        return voice_bridges.list()

    @app.post("/api/voice-bridges")
    async def voice_bridge_add(body: dict = Body(...), who=admin):
        """Join two ends: {a: {radio, channel, send}, b: {...}, name, max_s, per_minute_s, speak}. A new bridge starts
        disabled."""
        b = await run(lambda: voice_bridges.add(body.get("a"), body.get("b"), body.get("name") or "", body.get("max_s", 30),
                                                body.get("per_minute_s", 40), bool(body.get("speak"))))
        audit(who["name"], "voice bridge added", "%s <-> %s" % (b["ends"][0]["radio"], b["ends"][1]["radio"]))
        return b

    @app.patch("/api/voice-bridges/{bridge_id}")
    async def voice_bridge_edit(bridge_id: int, body: dict = Body(...), who=admin):
        """Enable or disable it, rename it, change the limits, which ways it carries, and whether messages are spoken."""
        b = await run(lambda: voice_bridges.update(bridge_id, body))
        if "enabled" in body:
            audit(who["name"], "voice bridge switched %s" % ("on" if body["enabled"] else "off"), str(bridge_id))
        return b

    @app.delete("/api/voice-bridges/{bridge_id}")
    async def voice_bridge_remove(bridge_id: int, who=admin):
        """Remove a voice bridge."""
        await voice_bridges.remove(bridge_id)
        audit(who["name"], "voice bridge removed", str(bridge_id))
        return {"ok": True}
