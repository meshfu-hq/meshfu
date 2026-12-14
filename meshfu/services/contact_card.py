"""Sharing a contact: a card made from one contact with only the details chosen, and cards received.

What goes on a card is chosen field by field; only the name goes on it unless more is ticked:
  nodes     the contact's identities on each network: node ids, with the node's public key where MeshFu holds one
  phones, emails, calls (call signs), lxmf (Reticulum addresses), notes
  position  where the contact was last known to be (their most recent node position)

The same card is given in the form each way of sharing needs:
- a vCard (3.0, with MeshFu's X-MESHFU-* lines) for a phone or a computer: as a file, a QR code, or the phone's own
  share sheet (Bluetooth and the rest);
- a single mesh line other MeshFu servers recognise and offer to add, readable as it is in any other app:
      MFC1 n=Sam Lee;mt=!a1b2c3d4;tel=+15550100
  keys: n name, a network prefix (mt, mc, rn ...) for a node id, <prefix>k for that node's public key, tel, em, call,
  lx (Reticulum), note, pos (lat,lon); values have ";", "=", "%" and line breaks written as %3B %3D %25 %0A;
- plain lines for an SMS or an email, for a person to read.

A card received is never added by itself: it is shown, and added only through the contacts import with its preview.
"""
import io, re

from . import contacts as C

FIELDS = ("nodes", "phones", "emails", "calls", "lxmf", "notes", "position")
SAME_AS = {"meshtastic-mqtt": "meshtastic", "lora-sdr": "meshtastic"}          # Meshtastic node ids heard another way
NOT_IDENTITIES = {"sms", "email", "demo", "adsb", "ais", "rtl433", "same", "iridium"}   # phones and addresses go as tel and em
OWN_KEYS = ("n", "tel", "em", "call", "lx", "note", "pos")
MARK = "MFC1 "
NODE_ID = re.compile(r"^[^\s;=%]{1,64}$")
KEY = re.compile(r"^[A-Za-z0-9+/=]{16,96}$|^[0-9a-fA-F]{32,128}$")


def _esc(v):
    return str(v).replace("%", "%25").replace(";", "%3B").replace("=", "%3D").replace("\r", "").replace("\n", "%0A")


def _unesc(v):
    return v.replace("%0A", "\n").replace("%0a", "\n").replace("%3D", "=").replace("%3d", "=").replace("%3B", ";").replace("%3b", ";").replace("%25", "%")


def build(person, fields, keys=None, position=None):
    """A card from a contact (as store.people() gives it) with only the chosen fields. keys: {(protocol, node_id):
    public key}; position: (lat, lon) or None."""
    want = {f for f in fields or () if f in FIELDS}
    card = {"name": str(person.get("name") or "").strip()[:60]}
    if "nodes" in want:
        nodes = []
        for r in C.node_refs(person):
            proto = SAME_AS.get(r.get("protocol"), r.get("protocol"))
            if not proto or proto in NOT_IDENTITIES or not NODE_ID.match(str(r.get("node_id") or "")):
                continue
            n = {"protocol": proto, "node_id": str(r["node_id"])}
            k = (keys or {}).get((r["protocol"], str(r["node_id"])))
            if k and KEY.match(str(k)):
                n["public_key"] = str(k)
            if not any((x["protocol"], x["node_id"]) == (n["protocol"], n["node_id"]) for x in nodes):
                nodes.append(n)
        card["nodes"] = nodes
    for f in ("phones", "emails", "calls", "lxmf"):
        if f in want and person.get(f):
            card[f] = list(person[f])
    if "notes" in want and (person.get("notes") or "").strip():
        card["notes"] = person["notes"].strip()[:500]
    if "position" in want and position and None not in position:
        card["position"] = [round(float(position[0]), 5), round(float(position[1]), 5)]
    return card


def to_mesh(card, prefixes):
    """The one-line form for the mesh. prefixes: {protocol: two letters} (store.PREFIX)."""
    parts = ["n=" + _esc(card["name"])]
    for n in card.get("nodes") or []:
        p = prefixes.get(n["protocol"])
        if not p or p in OWN_KEYS or n["protocol"] in NOT_IDENTITIES:
            continue
        parts.append("%s=%s" % (p, _esc(n["node_id"])))
        if n.get("public_key"):
            parts.append("%sk=%s" % (p, _esc(n["public_key"])))
    parts += ["tel=" + _esc(ph["number"]) for ph in card.get("phones") or []]
    parts += ["em=" + _esc(e) for e in card.get("emails") or []]
    parts += ["call=" + _esc(c) for c in card.get("calls") or []]
    parts += ["lx=" + _esc(a) for a in card.get("lxmf") or []]
    if card.get("position"):
        parts.append("pos=%s,%s" % tuple(card["position"]))
    if card.get("notes"):
        parts.append("note=" + _esc(card["notes"]))
    return MARK + ";".join(parts)


def parse_mesh(text, prefixes):
    """A card from a mesh line, or None if the text is not one. Unknown keys are left out; values are checked as an
    import checks them."""
    text = str(text or "").strip()
    if not text.startswith(MARK):
        return None
    by_prefix = {v: k for k, v in prefixes.items()}
    card, nodes = {"name": ""}, []
    for part in text[len(MARK):].split(";"):
        if "=" not in part:
            continue
        k, v = part.split("=", 1)
        k, v = k.strip(), _unesc(v.strip())
        if not v:
            continue
        if k in OWN_KEYS:                    # the card's own keys first: "em" is also the Email radio's two letters
            pass
        elif by_prefix.get(k) and by_prefix[k] not in NOT_IDENTITIES and NODE_ID.match(v):
            nodes.append({"protocol": by_prefix[k], "node_id": v})
            continue
        elif k.endswith("k") and by_prefix.get(k[:-1]) and by_prefix[k[:-1]] not in NOT_IDENTITIES and KEY.match(v):
            for n in reversed(nodes):
                if n["protocol"] == by_prefix[k[:-1]] and "public_key" not in n:
                    n["public_key"] = v
                    break
            continue
        if k == "n":
            card["name"] = v[:60]
        elif k == "tel" and C.clean_phone(v):
            card.setdefault("phones", []).append({"number": C.clean_phone(v), "label": "mobile"})
        elif k == "em" and C.clean_email(v):
            card.setdefault("emails", []).append(C.clean_email(v))
        elif k == "call" and C.clean_call(v):
            card.setdefault("calls", []).append(C.clean_call(v))
        elif k == "lx" and C.clean_lxmf(v):
            card.setdefault("lxmf", []).append(C.clean_lxmf(v))
        elif k == "note":
            card["notes"] = v[:500]
        elif k == "pos":
            try:
                lat, lon = (float(x) for x in v.split(","))
                if -90 <= lat <= 90 and -180 <= lon <= 180:
                    card["position"] = [round(lat, 5), round(lon, 5)]
            except ValueError:
                pass
    if not card["name"]:
        return None
    if nodes:
        card["nodes"] = nodes
    return card


def as_person(card):
    """The card in the shape of a contact (for the vCard writer and the import)."""
    notes = card.get("notes") or ""
    if card.get("position"):
        notes = (notes + "\n" if notes else "") + "Last known position on the card: %s, %s" % tuple(card["position"])
    return {"name": card["name"], "phones": card.get("phones") or [], "emails": card.get("emails") or [], "calls": card.get("calls") or [],
            "lxmf": card.get("lxmf") or [], "notes": notes, "nodes": [], "prefer": None,
            "pending": [{"protocol": n["protocol"], "node_id": n["node_id"]} for n in card.get("nodes") or []]}


def to_vcard(card):
    return C.to_vcards([as_person(card)])


def readable(card, titles):
    """Plain lines for an SMS or an email. titles: {protocol: network name}."""
    lines = ["Contact: " + card["name"]]
    lines += ["Phone: %s" % ph["number"] for ph in card.get("phones") or []]
    lines += ["Email: " + e for e in card.get("emails") or []]
    lines += ["Call sign: " + c for c in card.get("calls") or []]
    for n in card.get("nodes") or []:
        lines.append("%s: %s" % (titles.get(n["protocol"], n["protocol"]), n["node_id"]))
    lines += ["Reticulum: " + a for a in card.get("lxmf") or []]
    if card.get("position"):
        lines.append("Last known position: %s, %s" % tuple(card["position"]))
    if card.get("notes"):
        lines.append("Notes: " + card["notes"])
    return "\n".join(lines)


def qr_svg(text):
    """A QR code of the text as SVG (the vCard, for a phone's camera), or None when it is too long for one code."""
    try:
        import qrcode
        from qrcode.image.svg import SvgPathImage
        q = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_L, box_size=8, border=3, image_factory=SvgPathImage)
        q.add_data(text)
        q.make(fit=True)
        buf = io.BytesIO()
        q.make_image().save(buf)
        return buf.getvalue().decode()
    except Exception:
        return None
