"""The routes for sharing a contact (services/contact_card.py) and for the email and SMS gateway (services/gateway.py).

A card is made by anyone signed in (it shows only what they can already see) and sent by an operator. Cards received
are read here and added through the contacts import, with its preview: never by themselves. The gateway and each
contact's allowance are changed by an administrator only: they decide what leaves the mesh and what comes onto it."""
from fastapi import Body, HTTPException

from ..core.store import PREFIX
from ..drivers.base import RadioError
from ..services import contact_card as K
from ..services.gateway import OFF_MESH, allowance, clean_allowance


def attach(app, store, hub, radios, gateway, kinds, people_view, ways_to, viewer, operator, admin):
    def keys_of(person):
        out = {}
        for n in person.get("nodes") or []:
            row = store.node(n["radio"], n["node_id"])
            if row and row.get("public_key"):
                out[(n["protocol"], n["node_id"])] = row["public_key"]
        return out

    def position_of(person):
        best = None
        for n in person.get("nodes") or []:
            row = store.node(n["radio"], n["node_id"])
            if row and row.get("lat") is not None and (best is None or (row.get("pos_time") or row.get("last_heard") or 0) > best[2]):
                best = (row["lat"], row["lon"], row.get("pos_time") or row.get("last_heard") or 0)
        return best[:2] if best else None

    def card_of(person_id, fields):
        if getattr(store, "lock", None):             # while locked the name and details read empty: no blank card goes out
            store.lock.need("contacts")
        kinds()                                         # the plugins' radio kinds and their prefixes
        person = next((p for p in store.people() if p["id"] == person_id), None)
        if person is None:
            raise HTTPException(404, "Person not found.")
        fields = [f for f in fields or [] if f in K.FIELDS]
        return person, K.build(person, fields, keys_of(person) if "nodes" in fields else None, position_of(person) if "position" in fields else None)

    def forms(card):
        mesh = K.to_mesh(card, PREFIX)
        vcard = K.to_vcard(card)
        return {"card": card, "mesh": mesh, "mesh_bytes": len(mesh.encode("utf-8")), "vcard": vcard, "readable": K.readable(card, kinds()), "qr": K.qr_svg(vcard)}

    @app.post("/api/people/{person_id}/card")
    def person_card(person_id: int, body: dict = Body(default={}), who=viewer):
        """A contact's card with only the chosen fields ({fields: [nodes, phones, emails, calls, lxmf, notes,
        position]}; the name always): the card, its mesh line and length, its vCard, plain lines and a QR code."""
        return forms(card_of(person_id, body.get("fields"))[1])

    @app.post("/api/people/{person_id}/share")
    async def person_share(person_id: int, body: dict = Body(...), who=operator):
        """Send a contact's card ({fields}) to one of another contact's ways ({to: person id, radio, node_id}): the
        mesh line to a node, plain lines by SMS or email. Says what was sent and how."""
        person, card = card_of(person_id, body.get("fields"))
        to = body.get("to")
        if not isinstance(to, int) or not store.person(to):
            raise HTTPException(400, "Choose the contact to send the card to.")
        _, ways = ways_to(to)
        way = next((w for w in ways if w["radio"] == body.get("radio") and w["node_id"] == body.get("node_id")), None)
        if way is None or not way["can_send"]:
            raise HTTPException(400, "That way cannot be used now: choose one of the ways shown.")
        f = forms(card)
        protocol = (store.radio(way["radio"]) or {}).get("protocol")
        text = f["readable"] if protocol in OFF_MESH else f["mesh"]
        limit = radios.proc(way["radio"]).about.get("max_text") or 200
        if len(text.encode("utf-8")) > limit:
            raise HTTPException(400, "The card is %d bytes and a message on %s holds %d. Clear some of the details and try again."
                                % (len(text.encode("utf-8")), way["radio_label"], limit))
        try:
            msg = await radios.send_text(way["radio"], text, peer=way["node_id"])
        except RadioError as e:
            raise HTTPException(400, str(e))
        store.audit(who["name"], "contact card sent", "%s to %s by %s" % (person["name"], store.person(to)["name"], way["radio_label"]))
        return {"way": way, "message": msg, "text": text}

    @app.post("/api/people/card/read")
    def card_read(body: dict = Body(...), who=viewer):
        """A card received ({text}: the message), read: {card, vcard} to look at and, if wanted, to add through the
        contacts import with its preview. Nothing is added here."""
        kinds()
        card = K.parse_mesh(body.get("text"), PREFIX)
        if card is None:
            raise HTTPException(400, "That message is not a contact card.")
        return {"card": card, "vcard": K.to_vcard(card), "networks": kinds()}

    # ---- the gateway
    @app.get("/api/gateway")
    def gateway_get(who=viewer):
        """The gateway's settings, its recent log, which kinds of gateway radio this server has, and each contact's
        allowance."""
        out = gateway.view()
        out["people"] = [{"id": p["id"], "name": p["name"], "phones": len(p.get("phones") or []), "emails": len(p.get("emails") or []),
                          "gateway": allowance(p)} for p in store.people()]
        return out

    @app.put("/api/gateway")
    def gateway_put(body: dict = Body(...), who=admin):
        """{on, confirm, inbox: {radio, channel} | null}: switch the gateway, its confirmations, and the private channel
        where allowed contacts' messages go when no exchange is open."""
        try:
            s = gateway.configure(on=body.get("on"), inbox=body["inbox"] if "inbox" in body else False, confirm=body.get("confirm"))
        except RadioError as e:
            raise HTTPException(400, str(e))
        store.audit(who["name"], "gateway settings", "on" if s["on"] else "off")
        hub.publish(None, "gateway", None)
        return gateway_get(who)

    @app.put("/api/people/{person_id}/gateway")
    def person_gateway(person_id: int, body: dict = Body(...), who=admin):
        """What the gateway may do for one contact: {sms, email, send, limit}."""
        import json
        if not store.person(person_id):
            raise HTTPException(404, "Person not found.")
        try:
            g = clean_allowance(body)
        except ValueError as e:
            raise HTTPException(400, str(e))
        store.edit_person(person_id, gateway=json.dumps(g))
        store.audit(who["name"], "gateway allowance", "%s: %s" % (store.person(person_id)["name"], ", ".join(k for k in ("sms", "email", "send") if g[k]) or "nothing"))
        hub.publish(None, "people", None)
        return {"gateway": g}
