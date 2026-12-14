"""Routes for the simple view and the kids' screen (services/views.py): each account's own view, and administrators'
choices for accounts."""
from fastapi import Body, HTTPException

from ..services.views import ViewError


def attach(app, views, accounts, viewer, admin, audit, changed=lambda: None, view_of=None):
    def run(job):
        try:
            return job()
        except ViewError as e:
            raise HTTPException(400, str(e))

    @app.get("/api/view")
    def view_mine(who=viewer):
        """This account's view: full, simple or kids; whether it may go back to the full view; whether a PIN is set.
        An adult or kid account always has its level's view (api/simple_access.py)."""
        return view_of(who) if view_of else views.of(who["name"])

    @app.post("/api/view")
    def view_choose(body: dict = Body(...), who=viewer):
        """Move this account to another view: {mode: full|simple|kids, pin (to leave the kids' screen), new_pin (to
        enter it the first time)}."""
        out = run(lambda: views.choose(who["name"], body.get("mode"), pin=body.get("pin"), new_pin=body.get("new_pin")))
        changed()                                 # the account's other open pages follow
        return out

    @app.get("/api/views")
    def views_list(who=admin):
        """Every account's view, for administrators."""
        return {"accounts": views.listing(accounts())}

    @app.put("/api/views/{name}")
    def views_set(name: str, body: dict = Body(...), who=admin):
        """An account's view, chosen by an administrator: {start: full|simple|kids, leave (may switch to the full view
        itself), pin (4 to 8 digits, to leave the kids' screen), clear_pin}."""
        acc = next((a for a in accounts() if a["name"] == name), None)
        if not acc:
            raise HTTPException(404, "Account not found.")
        if acc["role"] in ("adult", "kid"):
            raise HTTPException(400, "This account's level decides its view: an adult account has the simple view, a kid account the kids' screen.")
        out = run(lambda: views.set(name, body.get("start"), leave=body.get("leave", True), pin=body.get("pin"), clear_pin=bool(body.get("clear_pin")), by=who["name"]))
        changed()                                 # that account's open pages switch at once
        audit(who["name"], "account view set", "%s: %s%s" % (name, out["start"], "" if out["may_leave"] else ", may not leave it"))
        return {"accounts": views.listing(accounts()), "view": out}
