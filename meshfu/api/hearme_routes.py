"""The routes of Who can hear me? and My mesh (services/hearme.py).

Everyone signed in sees the friends on a network, the tests and the My mesh figures. Sending a test needs an operator,
as sending any message does."""
from fastapi import Body, HTTPException
from fastapi.responses import JSONResponse

from ..services.hearme import NeedsConfirm


def attach(app, store, hearme, viewer, operator, RadioError):
    @app.get("/api/hearme/friends")
    def hearme_friends(radio: str, who=viewer):
        """The radios of contacts on this network, with how far each was last known to be: [{person, name, node_id, km, ...}]."""
        if not store.radio(radio):
            raise HTTPException(404, "Radio not found.")
        return hearme.friends(radio)

    @app.post("/api/hearme")
    async def hearme_start(body: dict = Body(...), who=operator):
        """Send a test: {radio, how: "direct" (each friend, or nodes: [...]) or "channel" (channel: slot), open_ok}.
        An open channel answers 409 with code "open_channel" until open_ok is true."""
        try:
            return await hearme.start(str(body.get("radio") or ""), body.get("how") or "direct", body.get("channel"), body.get("nodes"),
                                      bool(body.get("open_ok")), who.get("name", ""))
        except NeedsConfirm as e:
            return JSONResponse({"detail": str(e), "code": "open_channel"}, status_code=409)
        except (ValueError, RadioError) as e:
            raise HTTPException(409 if isinstance(e, RadioError) else 400, str(e))

    @app.get("/api/hearme/tests")
    def hearme_tests(radio: str | None = None, who=viewer):
        """The last tests, newest first, each with who heard it so far."""
        return hearme.recent(radio)

    @app.get("/api/hearme/tests/{test_id}")
    def hearme_test(test_id: str, who=viewer):
        """One test: each friend heard, waiting, not heard or not sent; how many heard it, the furthest."""
        out = hearme.result(test_id)
        if out is None:
            raise HTTPException(404, "Test not found.")
        return out

    @app.get("/api/mymesh")
    def my_mesh(days: int | None = None, who=viewer):
        """My mesh: messages sent and received, nodes heard, the friend heard most, the busiest day and the furthest
        message, from what is kept (since days ago, or all of it)."""
        return hearme.my_mesh(min(days, 36500) if days and days > 0 else None)
