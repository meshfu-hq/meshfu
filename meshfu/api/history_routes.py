"""The routes of message history (services/history.py): levels, contact dates, search, packet travel and export.

Everyone signed in can see the levels, search what is kept, see how a message traveled and export the history, as
they can read the messages themselves. Only an administrator changes a level or the window, because a lower level
removes what was kept, for everyone."""
import json, time

from fastapi import Body, HTTPException
from fastapi.responses import Response

from ..services.history import LEVELS


def attach(app, store, hub, history, viewer, admin):
    @app.get("/api/history")
    def history_overview(who=viewer):
        """The defaults for contacts and channels, the window, and every conversation and person with its level."""
        return history.overview()

    @app.get("/api/history/of")
    def history_of(radio: str, channel: int | None = None, peer: str | None = None, who=viewer):
        """One conversation: its level, where the level comes from (the person, its own, the default), and the days in touch."""
        if not store.radio(radio):
            raise HTTPException(404, "No such radio.")
        return history.of(radio, channel, peer)

    @app.get("/api/history/days")
    def history_days(radio: str | None = None, channel: int | None = None, peer: str | None = None, person: int | None = None, who=viewer):
        """When you were in touch, newest first: one conversation (radio and channel or peer), a person's, or all."""
        return history.days(radio, channel, peer, person)

    def _level_args(body):
        scope = body.get("scope")
        key = body.get("key")
        if scope == "person":
            key = body.get("person", key)
        elif scope == "peer":
            key = body.get("peer", key)
        elif scope == "channel":
            key = body.get("channel", key)
        if key is None or key == "":
            raise HTTPException(400, "Say which person, node, channel or default.")
        level = body.get("level")
        if level is not None and level not in LEVELS:
            raise HTTPException(400, "The history level is none, dates or full.")
        return scope, body.get("radio") or "", key, level

    @app.post("/api/history/preview")
    def history_preview(body: dict = Body(...), who=admin):
        """What a change of level would remove now, for the warning: {messages, dated, days, lowered}. Changes nothing."""
        scope, radio, key, level = _level_args(body)
        try:
            return history.set_level(scope, radio, key, level, dry_run=True)
        except ValueError as e:
            raise HTTPException(400, str(e))

    @app.put("/api/history/level")
    def history_level(body: dict = Body(...), who=admin):
        """Set a level: {scope: person|peer|channel|default, radio, person|peer|channel|key, level: none|dates|full|null}.
        A lower level removes at once what it no longer keeps; null takes a person's, node's or channel's own level back."""
        scope, radio, key, level = _level_args(body)
        try:
            out = history.set_level(scope, radio, key, level)
        except ValueError as e:
            raise HTTPException(400, str(e))
        store.audit(who["name"], "history level set", json.dumps({"scope": scope, "radio": radio, "key": str(key), "level": level,
                                                                   "removed": out["messages"], "dated": out["dated"], "days": out["days"]}))
        hub.publish(None, "history", None)
        return out

    @app.put("/api/history/settings")
    def history_settings(body: dict = Body(...), who=admin):
        """{keep_hours}: how long every message is kept in full after it arrives (1 to 168 hours)."""
        try:
            h = history.set_keep_hours(body.get("keep_hours"))
        except ValueError as e:
            raise HTTPException(400, str(e))
        store.audit(who["name"], "history window set", "%d hours" % h)
        hub.publish(None, "history", None)
        return history.overview()

    @app.get("/api/history/export")
    def history_export(format: str = "zip", radio: str | None = None, since: float | None = None, until: float | None = None, who=viewer):
        """The kept history: a zip with one CSV per conversation, channel or room and the contact dates (format=zip), or JSON."""
        store.audit(who["name"], "history exported", format)
        stamp = time.strftime("%Y%m%d-%H%M")
        if format == "json":
            return Response(json.dumps(history.export_json(radio, since, until), default=str), media_type="application/json",
                            headers={"Content-Disposition": 'attachment; filename="meshfu-history-%s.json"' % stamp})
        if format != "zip":
            raise HTTPException(400, "The format is zip or json.")
        return Response(history.export_zip(radio, since, until), media_type="application/zip",
                        headers={"Content-Disposition": 'attachment; filename="meshfu-history-%s.zip"' % stamp})

    @app.get("/api/messages/{message_id}/travel")
    def message_travel(message_id: int, who=viewer):
        """How one message traveled, as far as it is known: sender and where it was, which radios heard it and how well,
        the nodes on the way, how busy the channel was, and for a sent message its delivery."""
        out = history.travel(message_id)
        if out is None:
            raise HTTPException(404, "That message is no longer kept.")
        return out
