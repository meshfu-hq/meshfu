"""Contacts: what is kept for a person besides their linked nodes, the networks that puts them on, and contacts in and
out as vCard (.vcf) and CSV.

A contact has a name, linked nodes (on any radio), phones [{number, label}], email addresses, call signs (amateur or
GMRS), Reticulum (LXMF) addresses, notes, and a preferred way to be reached. Nodes named in a file that this server
has not heard yet are kept as "pending" {protocol, node_id} and linked when such a node turns up.

Files: a CSV in the columns of CSV_COLUMNS (several values in one cell separated by ";"), or vCards 3.0 or 4.0 (FN or
N, TEL with TYPE, EMAIL, NOTE, and MeshFu's own X-MESHFU-CALLSIGN, X-MESHFU-NODE, X-MESHFU-LXMF, X-MESHFU-PREFERRED).
An import is planned first (new, updated, skipped, with reasons) and only applied when asked, and it only adds: no
value already kept is removed or replaced (notes that differ are added below the existing ones, and shown so).
"""
import csv, io, json, re

LABELS = ("mobile", "home", "work", "satellite", "other")
CSV_COLUMNS = ["name", "mobile", "home", "work", "satellite", "email", "callsign", "reticulum", "nodes", "preferred", "notes"]
MAX_ROWS = 5000
EMAIL = re.compile(r"^[^@\s;,]+@[^@\s;,]+\.[^@\s;,]+$")
AMATEUR = re.compile(r"^[A-Z0-9]{1,3}[0-9][A-Z0-9]{0,3}[A-Z](-[A-Z0-9]{1,2})?$")
GMRS = re.compile(r"^(?:[A-Z]{4}\d{3}|[A-Z]{3}\d{4})$")
LXMF = re.compile(r"^[0-9a-f]{32}$")
NODE = re.compile(r"^([a-z][a-z0-9_-]{1,20}):(\S{1,64})$")
LIMITS = {"phones": 12, "emails": 12, "calls": 8, "lxmf": 8, "pending": 24}


class ContactError(ValueError):
    pass


# ---- one value at a time
def clean_phone(s):
    """A phone number as digits with an optional leading + (00 becomes +), or None. Spaces, dots, dashes and brackets go."""
    s = str(s or "").strip()
    if not s:
        return None
    if re.search(r"[^\d+\s().\-/]", s):
        return None
    d = re.sub(r"[^\d+]", "", s)
    if d.startswith("00"):
        d = "+" + d[2:]
    if "+" in d[1:] or len(re.sub(r"\D", "", d)) < 3 or len(d) > 20:
        return None
    return d


def clean_email(s):
    s = str(s or "").strip()
    return s if EMAIL.match(s) and len(s) <= 120 else None


def clean_call(s):
    """An amateur or GMRS call sign in capitals (an SSID like -7 allowed), or None."""
    s = str(s or "").strip().upper()
    return s if AMATEUR.match(s) or GMRS.match(s) else None


def clean_lxmf(s):
    s = str(s or "").strip().lower().strip("<>")
    return s if LXMF.match(s) else None


def call_kind(call):
    return "GMRS" if GMRS.match(call.split("-")[0]) else "Amateur radio"


def phone_key(number):
    """What two ways of writing one number share: its last nine digits."""
    return re.sub(r"\D", "", number or "")[-9:]


# ---- a contact's lists
def details(body):
    """The lists a request sets, checked: {phones, emails, calls, lxmf} (only those present in body). Raises
    ContactError with plain words for anything that is not a phone number, an email address, a call sign or an address."""
    out = {}
    if "phones" in body:
        phones, seen = [], set()
        for p in body["phones"] or []:
            number = clean_phone(p.get("number") if isinstance(p, dict) else p)
            if not number:
                raise ContactError("%s is not a phone number." % str(p.get("number") if isinstance(p, dict) else p)[:40])
            label = str((p.get("label") if isinstance(p, dict) else "") or "mobile").lower()
            if number not in seen:
                phones.append({"number": number, "label": label if label in LABELS else "other"})
                seen.add(number)
        out["phones"] = phones[:LIMITS["phones"]]
    for key, clean, what in (("emails", clean_email, "an email address"), ("calls", clean_call, "a call sign"), ("lxmf", clean_lxmf, "a Reticulum address (32 hexadecimal characters)")):
        if key in body:
            vals = []
            for v in body[key] or []:
                c = clean(v)
                if not c:
                    raise ContactError("%s is not %s." % (str(v)[:60], what))
                if c not in vals:
                    vals.append(c)
            out[key] = vals[:LIMITS[key]]
    return out


def networks(person, protocol_titles):
    """The networks a contact is on, from their linked nodes and the details kept: names to show."""
    out = []
    for n in person.get("nodes") or []:
        t = protocol_titles.get(n.get("protocol") or "", n.get("protocol") or "")
        if t and t not in out:
            out.append(t)
    for p in person.get("pending") or []:
        t = protocol_titles.get(p["protocol"], p["protocol"])
        if t not in out:
            out.append(t)
    if person.get("phones"):
        out.append("Phone")
    if person.get("emails"):
        out.append("Email")
    for c in person.get("calls") or []:
        k = call_kind(c)
        if k not in out:
            out.append(k)
    if person.get("lxmf") and protocol_titles.get("reticulum", "Reticulum") not in out:
        out.append(protocol_titles.get("reticulum", "Reticulum"))
    return out


def prefer_of(body_prefer):
    """A preferred way, checked: a linked node {radio, node_id}, or one of the details: {"phone"}, {"email"}, {"call"},
    {"lxmf"} (whichever radio here can use it: an SMS modem, an APRS radio, a Reticulum radio)."""
    pr = body_prefer
    if not pr:
        return None
    if not isinstance(pr, dict):
        raise ContactError("The preferred way is not understood.")
    if pr.get("radio") and pr.get("node_id"):
        return {"radio": str(pr["radio"])[:40], "node_id": str(pr["node_id"])[:64]}
    if pr.get("phone"):
        n = clean_phone(pr["phone"])
        if not n:
            raise ContactError("%s is not a phone number." % str(pr["phone"])[:40])
        return {"phone": n}
    if pr.get("call"):
        c = clean_call(pr["call"])
        if not c:
            raise ContactError("%s is not a call sign." % str(pr["call"])[:20])
        return {"call": c}
    if pr.get("lxmf"):
        x = clean_lxmf(pr["lxmf"])
        if not x:
            raise ContactError("%s is not a Reticulum address." % str(pr["lxmf"])[:40])
        return {"lxmf": x}
    if pr.get("email"):
        e = clean_email(pr["email"])
        if not e:
            raise ContactError("%s is not an email address." % str(pr["email"])[:60])
        return {"email": e}
    raise ContactError("The preferred way is not understood.")


# ---- files in
def _empty(name=""):
    return {"name": name, "phones": [], "emails": [], "calls": [], "lxmf": [], "nodes": [], "notes": "", "preferred": "", "problems": []}


def _add_value(c, key, raw, label=None):
    raw = str(raw or "").strip()
    if not raw:
        return
    if key == "phones":
        n = clean_phone(raw)
        if n:
            if all(p["number"] != n for p in c["phones"]):
                c["phones"].append({"number": n, "label": label if label in LABELS else "mobile"})
        else:
            c["problems"].append("%s is not a phone number" % raw[:40])
    elif key == "nodes":
        m = NODE.match(raw.replace(" ", ""))
        if m:
            ref = {"protocol": m.group(1).lower(), "node_id": m.group(2)}
            if ref not in c["nodes"]:
                c["nodes"].append(ref)
        else:
            c["problems"].append("%s is not a node (write it as network:id, for example meshtastic:!a1b2c3d4)" % raw[:60])
    else:
        clean = {"emails": clean_email, "calls": clean_call, "lxmf": clean_lxmf}[key]
        v = clean(raw)
        if v:
            if v not in c[key]:
                c[key].append(v)
        else:
            c["problems"].append("%s is not %s" % (raw[:60], {"emails": "an email address", "calls": "a call sign", "lxmf": "a Reticulum address"}[key]))


def _split(cell):
    return [x.strip() for x in str(cell or "").split(";") if x.strip()]


FORMULA = ("=", "+", "-", "@", "\t", "\r")


def _cell(v):
    """No formulas in a spreadsheet (as in history's export): text a spreadsheet would run starts with a quote mark."""
    return ("'" + v) if isinstance(v, str) and v[:1] in FORMULA else v


def _uncell(v):
    """The quote mark _cell added is taken off again when the file comes back."""
    return v[1:] if v[:1] == "'" and v[1:2] in FORMULA and v[1:2] else v


def parse_csv(text):
    """Contacts from CSV text in MeshFu's columns (see CSV_COLUMNS; the order may differ, unknown columns are ignored)."""
    text = text.lstrip("﻿")
    try:
        dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t")
    except csv.Error:
        dialect = csv.excel
    rows = list(csv.reader(io.StringIO(text), dialect))
    if not rows:
        return []
    head = [h.strip().lower() for h in rows[0]]
    if "name" not in head:
        raise ContactError("The first line must name the columns, starting with name. Download the template to see them.")
    out = []
    for i, row in enumerate(rows[1:MAX_ROWS + 1], start=2):
        if not any(x.strip() for x in row):
            continue
        get = lambda col: row[head.index(col)] if col in head and head.index(col) < len(row) else ""
        c = _empty(_uncell(get("name").strip())[:60])
        c["row"] = i
        for label in ("mobile", "home", "work", "satellite"):
            for v in _split(get(label)):
                _add_value(c, "phones", v, label)
        for col, key in (("email", "emails"), ("callsign", "calls"), ("reticulum", "lxmf"), ("nodes", "nodes")):
            for v in _split(get(col)):
                _add_value(c, key, v)
        c["notes"] = _uncell(get("notes").strip())[:2000]
        c["preferred"] = get("preferred").strip()[:120]
        out.append(c)
    return out


def _vunescape(v):
    return re.sub(r"\\([nN,;\\])", lambda m: "\n" if m.group(1) in "nN" else m.group(1), v)


def _unfold(text):
    return re.sub(r"\r?\n[ \t]", "", text.replace("\r\n", "\n"))


def _qp(v):
    import quopri
    try:
        return quopri.decodestring(v.encode()).decode("utf-8", "replace")
    except Exception:
        return v


def parse_vcards(text):
    """Contacts from vCards (3.0 or 4.0, and 2.1 as phones often write it). One contact per BEGIN:VCARD."""
    out, c, n_field, row = [], None, "", 0
    for line in _unfold(text.lstrip("﻿")).split("\n"):
        if not line.strip():
            continue
        if ":" not in line:
            continue
        left, value = line.split(":", 1)
        parts = left.split(";")
        prop = parts[0].upper().split(".")[-1]               # item1.TEL -> TEL
        params = {}
        for p in parts[1:]:
            k, _, v = p.partition("=")
            if v:
                params.setdefault(k.upper(), []).extend(x.strip('"').lower() for x in v.split(","))
            else:
                params.setdefault("TYPE", []).append(k.lower())            # vCard 2.1: TEL;CELL:...
        if "QUOTED-PRINTABLE" in [x.upper() for x in params.get("ENCODING", [])]:
            value = _qp(value)
        if prop == "BEGIN" and value.strip().upper() == "VCARD":
            row += 1
            c, n_field = _empty(), ""
            c["row"] = row
            continue
        if c is None:
            continue
        if prop == "END":
            if not c["name"] and n_field:
                bits = [_vunescape(x).strip() for x in n_field.split(";")]
                c["name"] = " ".join(x for x in (bits[3] if len(bits) > 3 else "", bits[1] if len(bits) > 1 else "", bits[2] if len(bits) > 2 else "", bits[0]) if x)[:60]
            if not c["name"]:
                c["name"] = (c["emails"][0] if c["emails"] else c["phones"][0]["number"] if c["phones"] else "")[:60]
            out.append(c)
            c = None
            if len(out) >= MAX_ROWS:
                break
            continue
        v = _vunescape(value).strip()
        types = params.get("TYPE", [])
        if prop == "FN":
            c["name"] = v[:60]
        elif prop == "N":
            n_field = value
        elif prop == "TEL":
            v = re.sub(r"^tel:", "", v, flags=re.I).split(";")[0]
            label = "home" if "home" in types else "work" if "work" in types else "satellite" if "x-satellite" in types or "satellite" in types else "mobile"
            _add_value(c, "phones", v, label)
        elif prop == "EMAIL":
            _add_value(c, "emails", re.sub(r"^mailto:", "", v, flags=re.I))
        elif prop == "NOTE":
            c["notes"] = (c["notes"] + "\n" + v).strip()[:2000]
        elif prop in ("X-MESHFU-CALLSIGN", "X-CALLSIGN"):
            _add_value(c, "calls", v)
        elif prop == "X-MESHFU-LXMF":
            _add_value(c, "lxmf", v)
        elif prop == "X-MESHFU-NODE":
            _add_value(c, "nodes", v)
        elif prop == "X-MESHFU-PREFERRED":
            c["preferred"] = v[:120]
    return out


def parse(fmt, text):
    if len(text) > 4 * 1024 * 1024:
        raise ContactError("The file is too large (at most 4 MB).")
    if fmt == "csv":
        return parse_csv(text)
    if fmt == "vcf":
        return parse_vcards(text)
    raise ContactError("Import a .vcf (vCard) or a .csv file.")


# ---- files out
def _vescape(v):
    return str(v).replace("\\", "\\\\").replace("\n", "\\n").replace(",", "\\,").replace(";", "\\;")


def _fold(line):
    out, b = [], line.encode("utf-8")
    while len(b) > 75:
        cut = 75
        while cut > 0 and (b[cut] & 0xC0) == 0x80:                     # never inside a character
            cut -= 1
        out.append(b[:cut].decode("utf-8"))
        b = b" " + b[cut:]
    out.append(b.decode("utf-8"))
    return "\r\n".join(out)


def preferred_text(person, node_refs):
    pr = person.get("prefer") or {}
    for k in ("email", "phone", "call", "lxmf"):
        if pr.get(k):
            return pr[k]
    if pr.get("node_id"):
        for ref in node_refs:
            if ref["node_id"] == pr["node_id"]:
                return "%s:%s" % (ref["protocol"], ref["node_id"])
        return pr["node_id"]
    return ""


def node_refs(person):
    refs = [{"protocol": n["protocol"], "node_id": n["node_id"]} for n in person.get("nodes") or [] if n.get("protocol")]
    return refs + [r for r in person.get("pending") or [] if r not in refs]


def to_vcards(people):
    out = []
    for p in people:
        refs = node_refs(p)
        lines = ["BEGIN:VCARD", "VERSION:3.0", "FN:" + _vescape(p["name"]), "N:" + _vescape(p["name"]) + ";;;;"]
        for ph in p.get("phones") or []:
            t = {"mobile": "CELL", "home": "HOME", "work": "WORK", "satellite": "X-SATELLITE"}.get(ph["label"], "VOICE")
            lines.append("TEL;TYPE=%s:%s" % (t, ph["number"]))
        lines += ["EMAIL;TYPE=INTERNET:" + e for e in p.get("emails") or []]
        lines += ["X-MESHFU-CALLSIGN:" + c for c in p.get("calls") or []]
        lines += ["X-MESHFU-LXMF:" + a for a in p.get("lxmf") or []]
        lines += ["X-MESHFU-NODE:%s:%s" % (r["protocol"], r["node_id"]) for r in refs]
        if preferred_text(p, refs):
            lines.append("X-MESHFU-PREFERRED:" + _vescape(preferred_text(p, refs)))
        if p.get("notes"):
            lines.append("NOTE:" + _vescape(p["notes"]))
        lines.append("END:VCARD")
        out.append("\r\n".join(_fold(x) for x in lines))
    return "\r\n".join(out) + ("\r\n" if out else "")


def to_csv(people):
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\r\n")
    w.writerow(CSV_COLUMNS)
    for p in people:
        refs = node_refs(p)
        phones = lambda label: "; ".join(x["number"] for x in p.get("phones") or [] if (x["label"] == label or (label == "mobile" and x["label"] == "other")))
        # the free text only: phone numbers, addresses, call signs, node ids (and the preferred one) are checked when kept, and a "+" must stay
        w.writerow([_cell(p["name"]), phones("mobile"), phones("home"), phones("work"), phones("satellite"), "; ".join(p.get("emails") or []),
                    "; ".join(p.get("calls") or []), "; ".join(p.get("lxmf") or []), "; ".join("%s:%s" % (r["protocol"], r["node_id"]) for r in refs),
                    preferred_text(p, refs), _cell(p.get("notes") or "")])
    return "﻿" + buf.getvalue()                 # the mark makes spreadsheet programs read the accents right


def template_csv():
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\r\n")
    w.writerow(CSV_COLUMNS)
    w.writerow(["Alex Example", "+1 555 0100", "", "+1 555 0101", "", "alex@example.org", "N0CALL", "", "meshtastic:!a1b2c3d4", "meshtastic:!a1b2c3d4",
                "Several values in one cell are separated by ;"])
    return "﻿" + buf.getvalue()


# ---- an import, planned then applied
def _merged(rows):
    """Rows with the same name in one file become one contact."""
    by, out = {}, []
    for r in rows:
        key = " ".join(r["name"].lower().split())
        if key and key in by:
            t = by[key]
            for k in ("emails", "calls", "lxmf", "nodes"):
                t[k] += [x for x in r[k] if x not in t[k]]
            t["phones"] += [x for x in r["phones"] if all(x["number"] != y["number"] for y in t["phones"])]
            t["notes"] = "\n".join(x for x in (t["notes"], r["notes"]) if x)
            t["preferred"] = t["preferred"] or r["preferred"]
            t["problems"] += r["problems"]
            t["rows"].append(r["row"])
        else:
            r = dict(r, rows=[r["row"]])
            out.append(r)
            if key:
                by[key] = r
    return out


def plan(rows, people):
    """What an import would do, row by row, without doing it: [{row, rows, name, action: new|update|skip, id, adds,
    reason, problems}]. Matched to an existing contact by email, then phone, then the same name."""
    by_email, by_phone, by_name = {}, {}, {}
    for p in people:
        for e in p.get("emails") or []:
            by_email.setdefault(e.lower(), p)
        for ph in p.get("phones") or []:
            by_phone.setdefault(phone_key(ph["number"]), p)
        by_name.setdefault(" ".join(p["name"].lower().split()), p)
    out = []
    for r in _merged(rows):
        item = {"row": r["row"], "rows": r["rows"], "name": r["name"], "problems": r["problems"], "data": r}
        if not r["name"]:
            out.append(dict(item, action="skip", reason="No name"))
            continue
        match = next((by_email[e.lower()] for e in r["emails"] if e.lower() in by_email), None) \
            or next((by_phone[phone_key(x["number"])] for x in r["phones"] if phone_key(x["number"]) in by_phone), None) \
            or by_name.get(" ".join(r["name"].lower().split()))
        if not match:
            adds = {k: r[k] for k in ("phones", "emails", "calls", "lxmf", "nodes") if r[k]}
            if r["notes"]:
                adds["notes"] = r["notes"]
            out.append(dict(item, action="new", adds=adds))
            continue
        have_nodes = node_refs(match)
        adds = {
            "phones": [x for x in r["phones"] if all(phone_key(x["number"]) != phone_key(y["number"]) for y in match.get("phones") or [])],
            "emails": [x for x in r["emails"] if x.lower() not in [y.lower() for y in match.get("emails") or []]],
            "calls": [x for x in r["calls"] if x not in (match.get("calls") or [])],
            "lxmf": [x for x in r["lxmf"] if x not in (match.get("lxmf") or [])],
            "nodes": [x for x in r["nodes"] if x not in have_nodes],
        }
        adds = {k: v for k, v in adds.items() if v}
        if r["notes"] and r["notes"].strip() not in (match.get("notes") or ""):
            adds["notes"] = r["notes"]
        if adds:
            out.append(dict(item, action="update", id=match["id"], match=match["name"], adds=adds))
        else:
            out.append(dict(item, action="skip", id=match["id"], match=match["name"], reason="Nothing new"))
    return out


def view(item):
    """A planned row as the page shows it (without the parsed data)."""
    return {k: v for k, v in item.items() if k != "data"}
