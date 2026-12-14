"""The routes of message history (services/history.py): levels, contact dates, search, packet travel and export.

Everyone signed in can see the levels, search what is kept, see how a message traveled and export the history, as
they can read the messages themselves. Only an administrator changes a level or the window, because a lower level
removes what was kept, for everyone."""
import asyncio, json, time

from fastapi import Body, HTTPException, Request
from fastapi.responses import Response

from ..services.history import LEVELS


FILE_MOST = 80 * 1024 * 1024       # a history file sent for restoring


async def _history_file(request):
    """The history file in a request's body, as bytes (read as JSON by _parse); ValueError in plain words when too big."""
    if int(request.headers.get("content-length") or 0) > FILE_MOST:
        raise ValueError("That file is too big to restore from here (80 MB at most). Export a shorter stretch of time.")
    raw = await request.body()
    if len(raw) > FILE_MOST:
        raise ValueError("That file is too big to restore from here (80 MB at most). Export a shorter stretch of time.")
    return raw


def _parse(raw):
    try:
        return json.loads(raw.decode("utf-8-sig"))
    except (ValueError, UnicodeDecodeError):
        raise ValueError("That is not a history file from MeshFu. Use \"History as JSON\" to make one.")


def attach(app, store, hub, history, viewer, admin):
    @app.get("/api/history")
    def history_overview(who=viewer):
        """The defaults for contacts and channels, the window, and every conversation and person with its level."""
        return history.overview()

    @app.get("/api/history/of")
    def history_of(radio: str, channel: int | None = None, peer: str | None = None, who=viewer):
        """One conversation: its level, where the level comes from (the person, its own, the default), and the days in touch."""
        if not store.radio(radio):
            raise HTTPException(404, "Radio not found.")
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
            raise HTTPException(400, "Choose a person, node, channel or the default.")
        level = body.get("level")
        if level is not None and level not in LEVELS:
            raise HTTPException(400, "The history level must be none, dates or full.")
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
        stamp = time.strftime("%Y%m%d-%H%M")
        if format not in ("zip", "json"):
            raise HTTPException(400, "The format must be zip or json.")
        data = json.dumps(history.export_json(radio, since, until), default=str) if format == "json" else history.export_zip(radio, since, until)
        store.audit(who["name"], "history exported", format)        # only once it was made: a refused export (locked) is not logged
        return Response(data, media_type="application/json" if format == "json" else "application/zip",
                        headers={"Content-Disposition": 'attachment; filename="meshfu-history-%s.%s"' % (stamp, format)})

    @app.post("/api/history/import/preview")
    async def history_import_preview(request: Request, who=admin):
        """What a history file holds (the JSON that "History as JSON" makes, sent as the request body) and what restoring
        each conversation would do: its messages, how many are here already, and the radios it can be restored into.
        Nothing is changed."""
        try:
            raw = await _history_file(request)          # reading and parsing a large file runs off the event loop
            return await asyncio.to_thread(lambda: history.import_preview(_parse(raw)))
        except ValueError as e:
            raise HTTPException(400, str(e))

    @app.post("/api/history/import")
    async def history_import(request: Request, picks: str = "", who=admin):
        """Restore conversations from a history file (the request body): picks is a list "key:radio,key:radio" of the
        rows chosen in the preview and the radio each goes into. Messages keep their times and count as read; those
        already here are skipped, so a file can be read twice."""
        chosen = [{"key": p.partition(":")[0], "to": p.partition(":")[2]} for p in picks.split(",") if p]
        if not chosen:
            raise HTTPException(400, "Choose at least one conversation to restore.")
        try:
            raw = await _history_file(request)
            out = await asyncio.to_thread(lambda: history.import_apply(_parse(raw), chosen))
        except ValueError as e:
            raise HTTPException(400, str(e))
        store.audit(who["name"], "history restored", "%d messages in %d conversations (%d already here)" % (out["restored"], out["conversations"], out["skipped"]))
        for rid in out["radios"]:                  # pages read those radios' conversations again
            hub.publish(rid, "cleared", None)
        return out

    @app.get("/api/messages/{message_id}/travel")
    def message_travel(message_id: int, who=viewer):
        """How one message traveled, as far as it is known: sender and where it was, which radios heard it and how well,
        the nodes on the way, how busy the channel was, and for a sent message its delivery."""
        out = history.travel(message_id)
        if out is None:
            raise HTTPException(404, "That message is no longer stored.")
        return out
