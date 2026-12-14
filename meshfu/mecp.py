"""MECP, the Mesh Emergency Communication Protocol (https://mecp.radio, protocol CC0): structured emergency text
sent as ordinary chat, so any client can read it and every code means the same in every language.

    MECP/<severity>/<codes> [freetext]        severity 0 MAYDAY, 1 URGENT, 2 SAFETY, 3 ROUTINE; codes like M01 T04
    MECP/0/M01 M02 T04 3pax 48.8566,2.3522 @1430 @en

Here: reading a message, writing one (never over 200 bytes), and the English words for the codes."""
import json, os, re

LIMIT = 200
PATTERN = re.compile(r"^MECP/([0-3])/([A-Z][0-9]{2}(?: [A-Z][0-9]{2})*)(?: (\S(?:.*\S)?))?$")
PAX = re.compile(r"(?<![.,0-9])0*([1-9][0-9]{0,5}) ?[Pp][Aa][Xx]")       # at most 999999: an absurd count is left out, never an error that drops a MAYDAY
GPS = re.compile(r"([+-]?[0-9]+\.[0-9]+), ?([+-]?[0-9]+\.[0-9]+)")
WORDS = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "mecp_en.json"), encoding="utf-8"))
SEVERITY = WORDS["severities"]
DRILL = ("D01", "D02")
ENDS = ("R07", "B03", "D03", "D04", "D05")          # all clear, cancel beacon, end of drill or test, sent in error
ANSWERS = ("R01", "R02", "R03", "R06", "B02")       # acknowledged, help coming, ETA, stand by, beacon acknowledged


def parse(text):
    """A chat line -> what it says as MECP, or None when it is not MECP."""
    if not text or not text.startswith("MECP/"):
        return None
    for end in ("\r\n", "\n", "\r"):
        if text.endswith(end):
            text = text[:-len(end)]
            break
    m = PATTERN.match(text)
    if not m or any(c in text for c in "\r\n\f\u0085  "):
        return None
    codes, free = m.group(2).split(" "), m.group(3) or ""
    out = {"severity": int(m.group(1)), "severity_name": SEVERITY[m.group(1)], "codes": codes, "labels": [WORDS["codes"].get(c, c) for c in codes],
           "freetext": free, "pax": None, "lat": None, "lon": None, "drill": any(c in DRILL for c in codes),
           "ends": any(c in ENDS for c in codes), "answers": any(c in ANSWERS for c in codes) and not any(c[0] in "MTWSPXB" and c not in ("B02", "B03") for c in codes)}
    g = GPS.search(free)
    if g and -90 <= float(g.group(1)) <= 90 and -180 <= float(g.group(2)) <= 180:
        out["lat"], out["lon"] = float(g.group(1)), float(g.group(2))
        free = free[:g.start()] + free[g.end():]
    p = PAX.search(free)
    if p:
        out["pax"] = int(p.group(1))
    return out


def encode(severity, codes, text="", pax=None, lat=None, lon=None):
    """The line to send. Raises ValueError when it is not well formed or would not fit in one packet."""
    if int(severity) not in (0, 1, 2, 3):
        raise ValueError("severity is 0 (MAYDAY) to 3 (ROUTINE)")
    codes = [str(c).upper() for c in codes or []]
    if not codes or not all(re.fullmatch(r"[A-Z][0-9]{2}", c) for c in codes):
        raise ValueError("choose at least one code, such as M01")
    parts = []
    if pax:
        parts.append("%dpax" % int(pax))
    if lat is not None and lon is not None:
        parts.append("%.5f,%.5f" % (float(lat), float(lon)))
    free = " ".join(str(text or "").split())
    if free:
        parts.append(free)
    line = "MECP/%d/%s" % (int(severity), " ".join(codes)) + ((" " + " ".join(parts)) if parts else "")
    if len(line.encode("utf-8")) > LIMIT:
        raise ValueError("that report is %d bytes; one packet takes %d. Shorten the words." % (len(line.encode("utf-8")), LIMIT))
    return line


def in_words(p):
    return "%s: %s" % (p["severity_name"], " · ".join(p["labels"])) + (" · %d people" % p["pax"] if p["pax"] else "")
