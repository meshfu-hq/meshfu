"""One list of variables for every message MeshFu fills in (services/variables.py): quick responses, Automation's
rules, plugins. The help page lists the same ones."""
import os, re, time

from fastapi.testclient import TestClient

from meshfu.api.app import create_app
from meshfu.config import Config
from meshfu.services import variables as V

H = {"Authorization": "Bearer tok"}


def test_filling_a_text():
    """A name in braces or angle brackets, capitals or not, is filled; an earlier name still works; a name that is not
    a variable is left as written; a variable with no value becomes "?" and is named."""
    node = {"long_name": "Alex's radio", "short_name": "ALX", "battery": 87, "last_heard": 1797000000 - 120, "lat": 44.30, "lon": -72.60}
    msg = {"radio_id": "r1", "direction": "rx", "from_id": "!a", "from_name": "Alex", "text": "anyone there?", "snr": -7.5, "rssi": -98, "hops": 2, "channel": 1, "peer": None}
    v = V.Variables(node=lambda r, n: node if n == "!a" else {"long_name": "Base", "short_name": "BASE"} if n == "!me" else None,
                    message=lambda i: msg if i == 7 else dict(msg, direction="tx", from_id="!me", snr=None, rssi=None, hops=None) if i == 8 else None,
                    radio=lambda r: {"label": "Roof"}, me=lambda r: {"id": "!me", "name": "Base"}, channels=lambda r: [{"index": 0, "name": "LongFast"}, {"index": 1, "name": "Family"}],
                    fix=lambda: {"lat": 44.2601, "lon": -72.5754, "alt": 160.2}, at=lambda lat, lon: {"name": "Springfield", "admin": "VT", "country": "US"} if lat < 44.29 else {"name": "Hilltop"},
                    clock=lambda: 1797000000)
    got = v.fill("Heard you, {node} <SHORT> {id}: {hops}, {snr}, {rssi}, {Name} said \"{text}\" on {channel}. {foo} {unknown_thing}", message_id=7)
    assert got == {"text": 'Heard you, Alex\'s radio ALX !a: 2 hops, -7.5 dB, -98 dBm, Alex\'s radio said "anyone there?" on Family. {foo} {unknown_thing}', "missing": []}
    here = v.fill("{me} ({me_short}, {me_id}) on {radio} in {municipality}, {admin}, {country} at {coords}, {grid}, {altitude}. {town} {position}", message_id=7)["text"]
    assert here == "Base (BASE, !me) on Roof in Springfield, VT, United States at 44.26010, -72.57540, FN34rg, 160 m. Springfield 44.26010, -72.57540"
    far = v.fill("{distance} {bearing} from here, at {node_coords} in {node_municipality}, {battery}, last heard {last_heard}", message_id=7)
    assert re.fullmatch(r"4\.8 km N{1,2}W? \(\d+°\) from here, at 44\.30000, -72\.60000 in Hilltop, 87%, last heard \d\d:\d\d", far["text"]), far
    assert v.fill("{distance} {altitude}", message_id=7, units="imperial")["text"] == "3.0 mi 526 ft"
    now = v.fill("{time} {date} {day} {utc}")["text"]
    assert re.fullmatch(r"\d\d:\d\d 2026-12-1\d \w+day \d\d:\d\d UTC", now), now
    assert v.fill("{time} {day}", given={"time": "2:40 PM", "day": "vendredi", "hops": "", "nonsense": "x"})["text"] == "2:40 PM vendredi"   # as the page writes them
    # a message sent from here: it made no hops, and was never received, so it has no signal readings
    own = v.fill("{node}: {hops}, {snr} {rssi}", message_id=8)
    assert own == {"text": "Base: 0 hops, ? ?", "missing": ["snr", "rssi"]}
    # nothing to go on: what is not known is named, in the order of the list
    assert v.fill("{node} {hops} {area} {value} {text}") == {"text": "? ? ? ? ?", "missing": ["node", "hops", "text", "area", "value"]}
    assert v.fill("{node} left {area}: {value}", given={"node": "Tracker", "area": "Camp", "value": "-4"}) == {"text": "Tracker left Camp: -4", "missing": []}   # a rule's own facts
    # a plugin gets the variables it is allowed: the others count as having no value, but what it gave itself stays
    only = v.fill("{node} {coords} {time} {area}", message_id=7, only={"node", "time"}, given={"area": "Camp"})
    assert only["missing"] == ["coords"] and only["text"].startswith("Alex's radio ? ") and only["text"].endswith(" Camp")
    assert v.fill("no variables here") == {"text": "no variables here", "missing": []}
    assert V.grid_of(51.4706, -0.4619) == "IO91sl" and V.country_name("FR") in ("France", "FR") and V.country_name("ZZ") == "ZZ"


def test_one_list_and_the_help_page_shows_it():
    """There is one list of variables, the server's: every one has a group with a heading, a description and an
    example. The help book shows that list as a table and keeps no copy of its own that could fall behind."""
    listed = V.Variables().list()
    assert [x["name"] for x in listed] == list(V.NAMES) and len(set(V.NAMES)) == len(V.NAMES) == 30
    heads = dict(V.GROUPS)
    for x in listed:
        assert x["about"].endswith(".") and x["example"] and x["group_title"] == heads[x["group"]], x
    assert [x["group"] for x in listed] == sorted((x["group"] for x in listed), key=[g for g, _ in V.GROUPS].index)     # each group in one run
    assert {a for x in listed for a in x["also"]} == set(V.ALIASES)
    here = os.path.dirname(os.path.abspath(__file__))
    book = open(os.path.join(here, "..", "web", "src", "lib", "helpbook.ts"), encoding="utf-8").read()
    section = book[book.index("id: 'variables'"):book.index("id: 'map'")]
    assert "id: 'var-all', title: 'All variables'" in section and section.count("{ variables: true }") == 1
    assert not re.findall(r"^\s*['\"]\{[a-z_]+\}: ", section, re.M)             # no second list written out by hand
    # the examples are what the variables really give for the same made-up case
    node = {"long_name": "Alex's radio", "short_name": "ALX", "battery": 87, "last_heard": 1797000000 - 420, "lat": 39.84, "lon": -89.70}
    msg = {"radio_id": "r1", "direction": "rx", "from_id": "!a1b2c3d4", "text": "Anyone there?", "snr": -7.5, "rssi": -98, "hops": 2, "channel": 1, "peer": None}
    v = V.Variables(node=lambda r, n: node if n == "!a1b2c3d4" else {"long_name": "Base", "short_name": "BASE"}, message=lambda i: msg, radio=lambda r: {"label": "Roof"},
                    me=lambda r: {"id": "!0a1b2c3d", "name": "Base"}, channels=lambda r: [{"index": 1, "name": "Family"}], fix=lambda: {"lat": 39.799, "lon": -89.644, "alt": 182},
                    at=lambda lat, lon: {"name": "Springfield", "admin": "IL", "country": "US"} if lat < 39.82 else {"name": "Riverton"}, clock=lambda: 1797000000)
    by_clock = {"last_heard", "time", "date", "day", "utc"}               # written in the server's own time zone
    for x in listed:
        if x["name"] not in by_clock and x["group"] != "event":
            assert v.fill("{%s}" % x["name"], message_id=7)["text"] == x["example"], x["name"]


def test_the_routes(tmp_path):
    """GET /api/variables is the list; POST /api/variables/fill fills a text for the page, about the message given."""
    with TestClient(create_app(Config(data_dir=str(tmp_path), demo=True, token="tok"))) as c:
        listed = c.get("/api/variables", headers=H).json()
        assert [x["name"] for x in listed] == list(V.NAMES) and next(x for x in listed if x["name"] == "node")["also"] == ["name"]
        assert listed[0] == {"name": "node", "group": "them", "group_title": "The other node", "example": "Alex's radio", "also": ["name"],
                             "about": "The name of the node the message is from, or of the node a rule is about."}
        rid = c.post("/api/radios", json={"protocol": "demo", "conn": "var1", "label": "Demo one", "options": {"period": 3600}}, headers=H).json()["id"]
        for _ in range(100):
            if next(r for r in c.get("/api/radios", headers=H).json() if r["id"] == rid)["status"]["state"] == "connected":
                break
            time.sleep(0.05)
        sent = c.post("/api/radios/%s/messages" % rid, json={"text": "hello from here", "channel": 0}, headers=H).json()
        mine = None
        for _ in range(100):
            mine = next((m for m in c.get("/api/radios/%s/messages?channel=0" % rid, headers=H).json() if m["text"] == "hello from here"), None)
            if mine:
                break
            time.sleep(0.05)
        assert mine, sent
        got = c.post("/api/variables/fill", json={"text": "{node}: {hops}, {snr}. {me} on {radio} said {text} at {time}", "radio_id": rid, "message_id": mine["id"],
                                                  "given": {"time": "2:40 PM", "node": "not from the page"}}, headers=H).json()
        assert got == {"text": "Demo base: 0 hops, ?. Demo base on Demo one said hello from here at 2:40 PM", "missing": ["snr"]}, (got, sent)
        assert c.post("/api/variables/fill", json={"text": "plain"}, headers=H).json() == {"text": "plain", "missing": []}
        assert c.post("/api/variables/fill", json={"text": "{hops}"}).status_code in (401, 403)
