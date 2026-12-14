"""Contact codes: a link, usually shown as a QR code, that carries one node's name and public key.

Meshtastic's phone apps show one for any node ("Share contact": https://meshtastic.org/v/#...). Reading one gives the
node's key with no radio traffic at all, so the first private message to that node can go at once. The kinds of radio
that have such codes read and write them themselves (a driver's extras "read_contact" and "contact_code"); here the
code is shown before anything is done, the key is put into the radios chosen, and the node goes into Contacts.

A key from a code is marked as such ("code") and stays until another code replaces it: the radio itself keeps the first
key it has for a node, and so does MeshFu. The other half of a first message is this radio's own code, for the other
person to read: their radio needs this radio's key to read what it is sent."""
from ..drivers.base import RadioError
from . import contact_card


class ContactCodes:
    def __init__(self, store, host, radios, hub):
        self.store, self.host, self.radios, self.hub = store, host, radios, hub

    def _person(self, pid):
        return next(({"id": x["id"], "name": x["name"]} for x in self.store.people() if x["id"] == pid), None)

    def _readers(self):
        """One running radio of each kind that reads contact codes."""
        seen = {}
        for r in self.store.radios():
            p = self.host.get(r["id"])
            if p is not None and "read_contact" in (p.about.get("extras") or ()):
                seen.setdefault(r["protocol"], p)
        return seen

    async def _parse(self, text):
        text = str(text or "").strip()
        if not text:
            raise RadioError("Paste a contact link, or scan a contact's QR code.")
        if len(text) > 4000:
            raise RadioError("That is too long to be a contact code.")
        readers = self._readers()
        if not readers:
            raise RadioError("No radio here reads contact codes. Add a Meshtastic radio first.")
        why = None
        for kind, p in readers.items():
            try:
                c = await p.call("read_contact", text=text)
            except RadioError as e:
                why = why or e
                continue
            if c and c.get("node_id") and c.get("public_key"):
                return kind, p, c
        raise why or RadioError("That is not a contact code MeshFu can read.")

    async def read(self, text):
        """What a code says, and what adding it would do on each radio of its kind. Nothing is changed."""
        kind, p, c = await self._parse(text)
        nid = c["node_id"]
        out = {"kind": kind, "title": p.about.get("title") or kind, "node_id": nid, "long_name": c.get("long_name") or "", "short_name": c.get("short_name") or "",
               "public_key": c["public_key"], "radios": [], "person": None}
        for r in self.store.radios():
            rp = self.host.get(r["id"])
            if r["protocol"] != kind or rp is None or "add_contact" not in (rp.about.get("extras") or ()):
                continue
            row = self.store.node(r["id"], nid) or {}
            me = ((rp.status or {}).get("me") or {}).get("id")
            out["radios"].append({"id": r["id"], "label": r.get("label") or r["id"], "connected": (rp.status or {}).get("state") == "connected", "own": me == nid,
                                  "has": "none" if not row.get("public_key") else "same" if row["public_key"] == c["public_key"] else "other"})
            if row.get("person_id") and out["person"] is None:
                out["person"] = self._person(row["person_id"])
        return out

    async def add(self, text, radio_ids=None, name=None):
        """Put a code's key into the radios chosen (all of its kind when none is named) and the node into Contacts."""
        kind, _, c = await self._parse(text)
        nid = c["node_id"]
        user = {k: c.get(k) for k in ("long_name", "short_name", "hw", "role", "public_key")}
        done = []
        for r in self.store.radios():
            p = self.host.get(r["id"])
            if r["protocol"] != kind or p is None or "add_contact" not in (p.about.get("extras") or ()):
                continue
            if radio_ids and r["id"] not in radio_ids:
                continue
            if ((p.status or {}).get("me") or {}).get("id") == nid:
                continue                                     # a radio's own code is not a contact of that radio
            in_radio = False
            if (p.status or {}).get("state") == "connected":
                try:
                    await p.call("add_contact", node_id=nid, user=user)
                    in_radio = True
                except RadioError:
                    pass                                     # kept by MeshFu: the radio gets it when a conversation with the node is opened
            self.radios.record(r["id"], {"nolog": True, "facts": [dict({k: v for k, v in user.items() if v}, fact="node", node_id=nid, key_from="code", heard=False)]})
            done.append({"id": r["id"], "label": r.get("label") or r["id"], "in_radio": in_radio})
        if not done:
            raise RadioError("Choose a radio to put this contact into. A radio's own code cannot be added to itself.")
        refs = [{"radio": d["id"], "node_id": nid} for d in done]
        # whose node this already is, on any radio of its kind (as read() says), not only on the radios chosen now
        same_kind = [r["id"] for r in self.store.radios() if r["protocol"] == kind]
        owner = next((row["person_id"] for row in (self.store.node(rid, nid) for rid in same_kind) if row and row.get("person_id")), None)
        if owner:
            self.store.link_person(owner, add=[x for x in refs if not (self.store.node(x["radio"], nid) or {}).get("person_id")])
            pid = owner
        else:
            pid = self.store.add_person(str(name or "").strip()[:60] or c.get("long_name") or c.get("short_name") or nid, nodes=refs)
        self.hub.publish(None, "people", None)
        return {"node_id": nid, "radios": done, "person": self._person(pid), "new": not owner}

    async def own(self, radio_id):
        """This radio's own code, as a link and a QR code, for someone else to read."""
        p = self.host.get(radio_id)
        if p is None or "contact_code" not in (p.about.get("extras") or ()):
            raise RadioError("This type of radio has no contact code.")
        if (p.status or {}).get("state") != "connected":
            raise RadioError("The radio is not connected.")
        c = await p.call("contact_code")
        return {"link": c["link"], "node_id": c.get("node_id"), "name": c.get("name") or "", "qr": contact_card.qr_svg(c["link"])}
