"""The uplink's gates (services/tak_uplink.py): what passes between SifuTAK and an outside TAK server, each way, by
kind of event and by group; what never passes; and the guard that keeps an event from going round. The events are
built as a TAK app writes them (the same shapes as in test_tak_server.py) and read with tak_route.read_any."""
import re
import pytest
from meshfu.services import tak_route as R
from meshfu.services import tak_uplink as U

T0, T1 = "2026-01-01T00:00:00Z", "2026-01-01T00:05:00Z"
NOW = 1_800_000_000
EVERYONE = {"everyone"}


def sa(uid, callsign, team="Cyan", t=T0):
    """A device's own position report, as ATAK sends it."""
    return ('<?xml version="1.0" encoding="UTF-8"?><event version="2.0" uid="%s" type="a-f-G-U-C" how="m-g" time="%s" start="%s" stale="2099-01-01T00:00:00Z">'
            '<point lat="47.1" lon="8.1" hae="400" ce="5" le="5"/><detail><takv os="34" version="5.2.0.6 (abc).1719" device="GOOGLE PIXEL 8" platform="ATAK-CIV"/>'
            '<contact endpoint="*:-1:stcp" callsign="%s"/><uid Droid="%s"/><__group role="Team Member" name="%s"/><status battery="87"/><track course="12.5" speed="1.2"/></detail></event>'
            % (uid, t, t, callsign, callsign, team)).encode()


def chat(sender_uid, sender, words, to_uid=None, to=None, mid="m1"):
    """A chat line: to everyone ("All Chat Rooms") or, with to, to one contact."""
    room, rid = (to, to_uid) if to else ("All Chat Rooms", "All Chat Rooms")
    dest = '<marti><dest callsign="%s"/></marti>' % to if to else ""
    return ('<?xml version="1.0" encoding="UTF-8"?><event version="2.0" uid="GeoChat.%s.%s.%s" type="b-t-f" how="h-g-i-g-o" time="2026-01-01T00:00:00Z" start="2026-01-01T00:00:00Z" stale="2099-01-01T00:00:00Z">'
            '<point lat="47.1" lon="8.1" hae="400" ce="5" le="5"/><detail><__chat parent="RootContactGroup" groupOwner="false" messageId="%s" chatroom="%s" id="%s" senderCallsign="%s">'
            '<chatgrp uid0="%s" uid1="%s" id="%s"/></__chat><link uid="%s" type="a-f-G-U-C" relation="p-p"/><remarks source="BAO.F.ATAK.%s" to="%s" time="2026-01-01T00:00:00Z">%s</remarks>%s</detail></event>'
            % (sender_uid, rid, mid, mid, room, rid, sender, sender_uid, rid, rid, sender_uid, sender_uid, rid, words, dest)).encode()


def marker(uid, name, kind="a-h-G", t=T0):
    return ('<event version="2.0" uid="%s" type="%s" how="h-g-i-g-o" time="%s" start="%s" stale="2099-01-01T00:00:00Z"><point lat="47.2" lon="8.2" hae="400" ce="5" le="5"/>'
            '<detail><contact callsign="%s"/><link uid="ANDROID-a" type="a-f-G-U-C" relation="p-p"/></detail></event>' % (uid, kind, t, t, name)).encode()


DELETE = lambda uid: ('<event version="2.0" uid="del-1" type="t-x-d-d" how="m-g" time="2026-01-01T00:00:00Z" start="2026-01-01T00:00:00Z" stale="2099-01-01T00:00:00Z">'
                      '<point lat="0" lon="0" hae="0" ce="9999999" le="9999999"/><detail><link uid="%s" relation="none" type="none"/><__forcedelete/></detail></event>' % uid).encode()
PING = (b'<event version="2.0" uid="ANDROID-a-ping" type="t-x-c-t" how="m-g" time="2026-01-01T00:00:00Z" start="2026-01-01T00:00:00Z" stale="2099-01-01T00:00:00Z">'
        b'<point lat="0.0" lon="0.0" hae="0.0" ce="9999999" le="9999999"/><detail/></event>')
OFFER = PING.replace(b"t-x-c-t", b"t-x-takp-q").replace(b"-ping", b"-takp")
ALERT = lambda uid, kind="b-a-o-tbl", words="911 Alert": ('<event version="2.0" uid="%s-9-1-1" type="%s" how="m-g" time="2026-01-01T00:00:00Z" start="2026-01-01T00:00:00Z" stale="2099-01-01T00:00:00Z">'
                                                          '<point lat="47.1" lon="8.1" hae="400" ce="5" le="5"/><detail><link uid="%s" type="a-f-G-U-C" relation="p-p"/><contact callsign="Alpha-Alert"/>'
                                                          '<emergency type="%s">Alpha</emergency></detail></event>' % (uid, kind, uid, words)).encode()
CANCEL = lambda uid: ALERT(uid, "b-a-o-can", "x").replace(b'<emergency type="x">', b'<emergency cancel="true">')
FILE = (b'<event version="2.0" uid="9c5f4a5e-3b1d-4c0e-8f7a-2d6b1e0c9a11" type="b-f-t-r" time="2026-01-01T00:00:00Z" start="2026-01-01T00:00:00Z" stale="2026-01-01T00:00:10Z" how="h-e">'
        b'<point lat="44.197" lon="-72.502" hae="9999999" ce="9999999" le="9999999"/><detail><fileshare filename="DP-ALPHA.zip" senderUrl="https://203.0.113.10:8443/Marti/sync/content?hash=3f2a"'
        b' sizeInBytes="48213" sha256="3f2a" senderUid="ANDROID-a" senderCallsign="Alpha" name="DP-ALPHA"/><ackrequest uid="5d2e" ackrequested="true" tag="DP-ALPHA"/>'
        b'<marti><dest callsign="Bravo"/></marti></detail></event>')
RECEIPT = (b'<event version="2.0" uid="0f6a2c9b" type="b-t-f-d" time="2026-01-01T00:00:01Z" start="2026-01-01T00:00:01Z" stale="2026-01-02T00:00:01Z" how="m-g">'
           b'<point lat="44.26" lon="-72.575" hae="160.0" ce="9.9" le="9999999.0"/><detail><__chatreceipt id="ANDROID-a" messageId="0f6a2c9b" senderCallsign="Bravo" chatroom="Alpha"'
           b' parent="RootContactGroup" groupOwner="false"><chatgrp id="ANDROID-a" uid0="ANDROID-b" uid1="ANDROID-a"/></__chatreceipt><link uid="ANDROID-b" type="a-f-G-U-C" relation="p-p"/>'
           b'<marti><dest callsign="Alpha"/></marti></detail></event>')
H = R.read_any
ALL_ON = {"up": {k: True for k in U.SWITCHES["up"]}, "down": {k: True for k in U.SWITCHES["down"]}}


def addressed(xml, *dests):
    return xml.replace(b"</detail>", b"<marti>%s</marti></detail>" % b"".join(dests))


def team_chat():
    """A line to a team room ("Cyan"): sent once for each member, each copy addressed to that member."""
    return chat("ANDROID-a", "Alpha", "team words", "Cyan", "Cyan", mid="t1").replace(b'<dest callsign="Cyan"/>', b'<dest callsign="Bravo"/>')


def test_kinds_of_real_events():
    k = lambda xml, **kw: U.classify(H(xml), **kw)
    assert k(sa("ANDROID-a", "Alpha")) == "positions" and k(sa("ANDROID-a", "Alpha"), sender_uid="ANDROID-a") == "positions"
    assert k(sa("ANDROID-b", "Bravo"), sender_uid="ANDROID-a") == "other"           # a report under another device's uid is not the sender's position
    for kind in ("a-h-G", "a-u-G", "a-n-G", "a-f-G-U-C", "b-m-p-s-m", "b-m-p-w", "b-m-p-c", "b-m-r", "u-d-f", "u-d-r", "u-d-c-c", "u-rb-a", "u-r-b-c-c",
                 "u-r-b-bullseye", "b-r-f-h-c"):
        assert k(marker("m-1", "Bridge out", kind)) == "markers", kind              # what a device drew names no endpoint: not its own report
    # chat: a line for everyone; any other chat event is private, also once a server has taken its addressees out
    assert k(chat("ANDROID-a", "Alpha", "hello all")) == "chat"
    direct = chat("ANDROID-a", "Alpha", "only you", "ANDROID-b", "Bravo")
    assert k(direct) == "private" and k(R.without_marti(direct)) == "private"
    assert k(team_chat()) == "private" and k(R.without_marti(team_chat())) == "private"
    assert k(RECEIPT) == "private" and k(RECEIPT.replace(b"b-t-f-d", b"b-t-f-r")) == "private" and k(R.failed_chat(direct)) == "private"
    assert k(addressed(chat("ANDROID-a", "Alpha", "for one"), b'<dest callsign="Bravo"/>')) == "private"   # the room's line, but sent to one device
    assert k(chat("ANDROID-a", "Alpha", "x").replace(b'id="All Chat Rooms" senderCallsign', b'id="ANDROID-b" senderCallsign')) == "private"
    assert U.classify({"type": "b-t-f", "uid": "GeoChat.x"}) == "private"           # its conversation cannot be seen: not taken as for everyone
    # alerts and their cancels
    for kind, words in (("b-a-o-tbl", "911 Alert"), ("b-a-o-pan", "Ring The Bell"), ("b-a-g", "Geo-fence Breached"), ("b-a-o-opn", "In Contact"), ("b-a-o-c", "Lost")):
        assert k(ALERT("ANDROID-a", kind, words)) == "alerts", kind
    assert k(CANCEL("ANDROID-a")) == "alerts"
    # file offers, addressed or not
    assert k(FILE) == "files" and k(R.without_marti(FILE)) == "files" and k(FILE.replace(b"b-f-t-r", b"b-f-t-a")) == "files"
    # the connection's own events
    for xml in (PING, OFFER, OFFER.replace(b"t-x-takp-q", b"t-x-takp-v"), OFFER.replace(b"t-x-takp-q", b"t-x-takp-r"), R.pong(NOW), DELETE("m-1"),
                R.gone_event("ANDROID-a"), PING.replace(b"t-x-c-t", b"t-b-a"), PING.replace(b"t-x-c-t", b"t-b"), PING.replace(b"t-x-c-t", b"t-x-m-c")):
        assert k(xml) == "control", xml[:80]
    # anything else
    for kind in ("b-i-x-i", "b-i-v", "y-c-r", "t-k-d"):
        assert k(marker("x-1", "X", kind)) == "other", kind
    assert U.classify(None) == "other" and U.classify({}) == "other" and U.classify({"type": "a-h-G", "uid": "x"}) == "markers"
    assert set(U.KINDS) == set(U.SHARED) | set(U.NEVER) and len(U.KINDS) == 8


def test_the_settings_at_first_and_as_stored():
    assert U.Gates().conf == U.defaults() == U.DEFAULTS
    assert U.defaults() == {"up": {"positions": False, "markers": False, "chat": False, "alerts": False, "plugins": False, "mesh": True, "groups": ["everyone"]},
                            "down": {"positions": False, "markers": False, "chat": False, "alerts": False, "group": "everyone"}}
    d = U.defaults()
    d["up"]["groups"].append("search")
    assert U.defaults()["up"]["groups"] == ["everyone"]                               # each caller gets its own copy
    g = U.Gates()
    g.conf["up"]["chat"] = True
    assert not g.conf["up"]["chat"]                                                   # nor can a reader change the gates
    # a conf saved by another version, or damaged: what cannot be read is its default, and an unreadable group is none
    junk = {"up": {"positions": "yes", "chat": True, "groups": ["search", 7, "", " x", "search", "a\nb"], "sideways": 1}, "down": {"group": 5, "alerts": 1}, "extra": 1}
    assert U.Gates(junk).conf == {"up": dict(U.DEFAULTS["up"], chat=True, groups=["search"]), "down": dict(U.DEFAULTS["down"], group=None)}
    for bad in (None, "nonsense", [], {"up": "x", "down": 3}):
        assert U.Gates(bad).conf == U.defaults()
    assert U.Gates({"down": {}}).conf["down"]["group"] == "everyone" and U.Gates({"down": {"group": None}}).conf["down"]["group"] is None
    assert U.Gates({"up": {"groups": []}}).conf["up"]["groups"] == []
    assert len(U.Gates({"up": {"groups": ["g%d" % i for i in range(400)]}}).conf["up"]["groups"]) == U.GROUPS_MOST


def test_each_kind_goes_up_only_when_its_gate_is_on():
    events = {"positions": sa("ANDROID-a", "Alpha"), "markers": marker("m-1", "Bridge out", "b-m-p-s-m"), "chat": chat("ANDROID-a", "Alpha", "hello all"),
              "alerts": ALERT("ANDROID-a")}
    assert not any(U.Gates().up(H(x), EVERYONE, "ANDROID-a") for x in events.values())     # at first nothing of devices goes up
    for kind, xml in events.items():
        g = U.Gates()
        g.conf = g.clean({"up": {kind: True}})
        assert g.up(H(xml), EVERYONE, "ANDROID-a", now=NOW), kind
        assert [o for o, x in events.items() if g.up(H(x), EVERYONE, "ANDROID-a", now=NOW)] == [kind]
        g.conf = g.clean({"up": {kind: False}})
        assert not g.up(H(xml), EVERYONE, "ANDROID-a", now=NOW)
    assert U.Gates(ALL_ON).up(H(CANCEL("ANDROID-a")), EVERYONE, "ANDROID-a")            # an alert's cancel goes with the alerts
    # the room's line with the old room name for everyone among its addressees is still for everyone
    assert U.Gates(ALL_ON).up(H(addressed(marker("m-2", "All"), b'<dest callsign="All Streaming"/>')), EVERYONE)


def test_only_from_devices_that_send_to_a_chosen_group():
    g = U.Gates({"up": {"positions": True, "groups": ["search", "medical"]}})
    report = H(sa("ANDROID-a", "Alpha"))
    assert g.up(report, {"medical"}) and g.up(report, ["search", "logistics"]) and g.up(report, ("medical",))
    assert not g.up(report, EVERYONE) and not g.up(report, {"logistics"}) and not g.up(report, set()) and not g.up(report, None)
    g.conf = g.clean({"up": {"groups": []}})
    assert not g.up(report, {"search", "medical", "everyone"})                       # no group chosen: nothing of devices goes up
    g.conf = g.clean({"up": {"groups": ["everyone"]}})
    assert g.up(report, EVERYONE) and not g.up(report, {"search"})


def test_what_never_goes_up():
    g = U.Gates(ALL_ON)
    never = [PING, OFFER, OFFER.replace(b"t-x-takp-q", b"t-x-takp-v"), DELETE("m-1"), R.gone_event("ANDROID-a"), FILE, R.without_marti(FILE),
             chat("ANDROID-a", "Alpha", "only you", "ANDROID-b", "Bravo"), team_chat(), RECEIPT, marker("x-1", "Picture", "b-i-x-i"),
             addressed(marker("m-1", "For Bravo"), b'<dest callsign="Bravo"/>'),                      # addressed to particular devices
             addressed(marker("m-2", "Mission"), b'<dest mission="jimmy"/>'),
             addressed(ALERT("ANDROID-a"), b'<dest callsign="Bravo"/>'),
             marker("meshfu-r1-abc", "A mesh node", "a-f-G-U-C"), sa("meshfu-server-MeshFu", "MeshFu"), marker("meshfu-aircraft-a1", "Plane", "a-n-A-C-F")]
    for xml in never:
        assert not g.up(H(xml), EVERYONE, "ANDROID-a"), xml[:100]
    assert not g.up(H(sa("ANDROID-b", "Bravo")), EVERYONE, "ANDROID-a")             # a report under another device's uid
    assert not g.up(None, EVERYONE) and not g.up({}, EVERYONE)
    assert g.echo.counts() == (0, 0)                                                  # and nothing refused is noted as gone up


def test_each_kind_comes_down_only_when_its_gate_is_on_and_to_one_group():
    events = {"positions": sa("ANDROID-z", "Zulu"), "markers": marker("z-1", "Their marker", "u-d-f"), "chat": chat("ANDROID-z", "Zulu", "hello all"),
              "alerts": ALERT("ANDROID-z")}
    assert all(U.Gates().down(H(x)) is None for x in events.values())               # at first nothing comes down
    for kind, xml in events.items():
        g = U.Gates()
        g.conf = g.clean({"down": {kind: True}})
        assert g.down(H(xml)) == "everyone", kind
        assert [o for o, x in events.items() if g.down(H(x))] == [kind]
        g.conf = g.clean({"down": {"group": "search"}})
        assert g.down(H(xml)) == "search"
        g.conf = g.clean({"down": {"group": None}})
        assert g.down(H(xml)) is None                                                 # no group chosen: to nobody
        g.conf = g.clean({"down": {"group": "search", kind: False}})
        assert g.down(H(xml)) is None


def test_what_never_comes_down():
    g = U.Gates(ALL_ON)
    # a one-to-one line as the outside server delivers it (addressees taken out): still private
    for xml in (PING, R.pong(NOW), OFFER.replace(b"t-x-takp-q", b"t-x-takp-v"), DELETE("z-1"), R.gone_event("ANDROID-z"), FILE, R.without_marti(FILE),
                R.without_marti(chat("ANDROID-z", "Zulu", "to MeshFu", "meshfu-server-MeshFu", "MeshFu")), RECEIPT, marker("z-2", "Video", "b-i-v"),
                addressed(marker("z-3", "For one"), b'<dest callsign="Bravo"/>')):
        assert g.down(H(xml)) is None, xml[:100]
    assert g.down(None) is None and g.down({}) is None


def test_mesh_and_plugins():
    g = U.Gates()
    assert g.up_mesh() and not g.up_things("aircraft")                               # as the relay did before: MeshFu's own events, no plugin's
    g.conf = g.clean({"up": {"plugins": True, "mesh": False}})
    assert not g.up_mesh() and g.up_things("aircraft") and not g.up_things("") and not g.up_things(None)
    # what is shown to Everyone goes by its gate alone; what is shown to particular groups only when one of them is chosen
    assert g.up_things("aircraft", []) and g.up_things("aircraft", ["everyone", "medical"]) and g.up_things("aircraft", "everyone")
    assert not g.up_things("aircraft", ["medical"]) and not g.up_things("aircraft", "medical")
    g.conf = g.clean({"up": {"mesh": True, "groups": ["medical"]}})
    assert g.up_things("aircraft", ["medical", "search"]) and g.up_mesh(["medical"]) and not g.up_mesh(["search"]) and g.up_mesh()
    assert g.up_things("aircraft")                                                    # Everyone's things go up though Everyone is not chosen for devices


def test_what_went_up_is_not_taken_again_when_it_comes_back():
    g = U.Gates({"up": {"positions": True, "markers": True}, "down": {"positions": True, "markers": True}})
    report = sa("ANDROID-a", "Alpha")
    assert g.up(H(report), EVERYONE, "ANDROID-a", now=NOW) and g.echo.went_up(H(report), NOW + 1) and g.echo.went_up(report, NOW + 1)
    assert g.down(H(report), now=NOW + 1) is None                                     # sent back as it went
    assert g.down(H(R.restamped(report, NOW + 2)), now=NOW + 2) is None               # with the outside server's own time on it: its start is the same
    assert g.down(H(report.replace(b'00:00:00Z"', b'00:00:00.000Z"')), now=NOW + 3) is None   # the same second, written otherwise
    assert not g.echo.came_down(H(report), NOW + 3)                                   # an echo is not noted as come down:
    assert g.up(H(report), EVERYONE, "ANDROID-a", now=NOW + 4)                        # it does not hold back what goes up
    assert g.up(H(sa("ANDROID-a", "Alpha", t=T1)), EVERYONE, "ANDROID-a", now=NOW + 5)
    # the same uid with a time and a start of its own is another event (the device also connected there, a marker moved there)
    moved = marker("m-1", "Bridge out", "b-m-p-s-m")
    assert g.up(H(moved), EVERYONE, now=NOW + 6) and g.down(H(marker("m-1", "Bridge out", "b-m-p-s-m", t=T1)), now=NOW + 7) == "everyone"
    # remembered for two minutes after it last went up
    assert g.echo.went_up(H(report), NOW + 4 + U.ECHO_S - 1) and not g.echo.went_up(H(report), NOW + 4 + U.ECHO_S)
    assert g.down(H(report), now=NOW + 4 + U.ECHO_S) == "everyone"


def test_what_came_down_never_goes_back_up():
    g = U.Gates({"up": {"markers": True, "alerts": True}, "down": {"markers": True, "alerts": True}})
    theirs = marker("z-1", "Their marker", "u-d-f")
    assert g.down(H(theirs), now=NOW) == "everyone" and g.echo.came_down(H(theirs), NOW + 1)
    assert not g.up(H(theirs), EVERYONE, "ANDROID-a", now=NOW + 5)                    # a device here sends it on as it came
    assert not g.up(H(R.restamped(theirs, NOW + 6)), EVERYONE, "ANDROID-a", now=NOW + 6)    # or with a time of its own
    assert not g.echo.went_up(H(theirs), NOW + 6)                                     # and a refused event is not noted as gone up
    # noted even when its gate is shut, or no group takes it: it reached MeshFu, so it is never sent back
    g.conf = g.clean({"down": {"markers": False}})
    other = marker("z-2", "Another", "u-d-f")
    assert g.down(H(other), now=NOW + 7) is None and g.echo.came_down(H(other), NOW + 8)
    g.conf = g.clean({"down": {"markers": True, "group": None}})
    assert g.down(H(ALERT("ANDROID-z")), now=NOW + 8) is None and not g.up(H(ALERT("ANDROID-z")), EVERYONE, now=NOW + 9)
    # after two minutes it is forgotten
    assert g.up(H(theirs), EVERYONE, "ANDROID-a", now=NOW + U.ECHO_S + 1)


def test_the_echo_guard_is_bounded():
    e = U.Echo(seconds=60, most=10)
    for i in range(50):
        assert e.up(marker("m-%d" % i, "M"), NOW + i % 3)                             # bytes are read as events too
        assert e.down(marker("z-%d" % i, "Z"), NOW + i % 3)
    assert e.counts() == (10, 10)
    assert e.went_up(marker("m-49", "M"), NOW + 3) and not e.went_up(marker("m-0", "M"), NOW + 3)      # the oldest are forgotten first
    assert e.came_down(marker("z-49", "Z"), NOW + 3) and not e.came_down(marker("z-0", "Z"), NOW + 3)
    # by time as well: what is too old goes as soon as something new is noted
    e = U.Echo(seconds=60, most=1000)
    e.up(marker("m-1", "M"), NOW)
    e.up(R.restamped(marker("m-2", "M"), NOW), NOW)                                   # a time and a start of its own: known by both
    assert e.counts() == (3, 0)
    e.up(marker("m-3", "M"), NOW + 61)
    assert e.counts() == (1, 0) and not e.went_up(marker("m-1", "M"), NOW + 61)
    e.clear()
    assert e.counts() == (0, 0)
    # what cannot be read is neither sent nor taken, and not noted
    assert not e.up(b"not an event", NOW) and not e.down(b"", NOW) and not e.up(None) and not e.down({"type": "a-h-G"}) and e.counts() == (0, 0)
    assert not e.went_up(None) and not e.came_down(b"x")


def test_the_page_settings_are_checked():
    g = U.Gates()
    refused = [
        ("x", "The uplink settings were not sent in the expected form."),
        ([{"up": {}}], "The uplink settings were not sent in the expected form."),
        ({"sideways": {}}, 'There is no uplink setting called "sideways".'),
        ({"up": []}, "The settings for what goes up were not sent in the expected form."),
        ({"down": True}, "The settings for what comes down were not sent in the expected form."),
        ({"up": {"files": True}}, 'There is no setting called "files" for what goes up.'),
        ({"up": {"group": "everyone"}}, 'There is no setting called "group" for what goes up.'),
        ({"down": {"mesh": True}}, 'There is no setting called "mesh" for what comes down.'),
        ({"down": {"plugins": True}}, 'There is no setting called "plugins" for what comes down.'),
        ({"down": {"groups": ["everyone"]}}, 'There is no setting called "groups" for what comes down.'),
        ({"down": {"bad\nkey" + "x" * 80: 1}}, 'There is no setting called "bad key' + "x" * 33 + '" for what comes down.'),   # on one line, cut to 40
        ({"up": {"chat": "yes"}}, 'The setting "chat" for what goes up must be on or off.'),
        ({"up": {"chat": 1}}, 'The setting "chat" for what goes up must be on or off.'),
        ({"down": {"alerts": None}}, 'The setting "alerts" for what comes down must be on or off.'),
        ({"up": {"groups": "everyone"}}, "The groups for what goes up must be a list."),
        ({"up": {"groups": None}}, "The groups for what goes up must be a list."),
        ({"up": {"groups": [""]}}, "One of the chosen groups was not sent in the expected form."),
        ({"up": {"groups": [7]}}, "One of the chosen groups was not sent in the expected form."),
        ({"up": {"groups": ["a\nb"]}}, "One of the chosen groups was not sent in the expected form."),
        ({"up": {"groups": ["x" * 65]}}, "One of the chosen groups was not sent in the expected form."),
        ({"up": {"groups": ["g%d" % i for i in range(257)]}}, "At most 256 groups can be chosen."),
        ({"down": {"group": ["everyone"]}}, "One of the chosen groups was not sent in the expected form."),
        ({"down": {"group": 3}}, "One of the chosen groups was not sent in the expected form."),
        ({"up": {"positions": True, "sideways": True}}, 'There is no setting called "sideways" for what goes up.'),
    ]
    for body, words in refused:
        with pytest.raises(ValueError) as e:
            g.clean(body)
        assert str(e.value) == words, body
    assert g.conf == U.defaults()                                                     # a refusal changes nothing
    # a group that is not there (any more) is refused when the caller says which there are
    for body in ({"up": {"groups": ["everyone", "gone"]}}, {"down": {"group": "gone"}}):
        with pytest.raises(ValueError, match="^One of the chosen groups no longer exists. Reload the page and choose again.$"):
            g.clean(body, known={"everyone", "search"})
    # what is good is put in, part by part; the rest stays as it was; nothing changes until it is set
    conf = g.clean({"up": {"positions": True, "groups": ["search", "search", "everyone"]}, "down": {"group": None}}, known={"everyone", "search"})
    assert conf == {"up": dict(U.DEFAULTS["up"], positions=True, groups=["search", "everyone"]), "down": dict(U.DEFAULTS["down"], group=None)}
    assert g.conf == U.defaults() and g.clean({}) == U.defaults() and g.clean({"up": {}, "down": {}}) == U.defaults()
    assert g.clean({"down": {"group": ""}})["down"]["group"] is None and len(g.clean({"up": {"groups": ["g%d" % i for i in range(256)]}})["up"]["groups"]) == 256
    g.conf = conf
    assert g.conf == conf and g.clean({"down": {"chat": True}}) == dict(conf, down=dict(conf["down"], chat=True))


def test_a_group_that_is_removed():
    g = U.Gates({"up": {"groups": ["search", "medical"]}, "down": {"group": "search"}})
    conf = g.drop_group("search")
    assert conf["up"]["groups"] == ["medical"] and conf["down"]["group"] is None      # nothing comes down until another group is chosen
    assert g.conf["down"]["group"] == "search"                                        # nothing changes until it is set
    assert g.drop_group("other") == g.conf


def test_what_the_page_is_told():
    never = "Control events, file offers and private chat never pass either way."
    assert U.describe(U.defaults()) == ["Up: MeshFu's own mesh nodes, drawings and this server.", "Nothing comes down from the outside server.", never]
    conf = {"up": {"positions": True, "chat": True, "mesh": False, "groups": ["search", "medical"]}, "down": {"positions": True, "alerts": True, "group": "everyone"}}
    assert U.describe(conf, {"search": "Search", "medical": "Medical"}) == [
        "Up: the positions of devices here.", "Up: chat lines for everyone, never private ones.",
        "These go up only from devices that send to one of the groups Search, Medical.",
        "Down: the positions of the outside server's devices.", "Down: alerts and their cancels.",
        "What comes down goes to the members of the group Everyone.", never]
    assert U.describe({"up": {"mesh": False}}) == ["Nothing goes up to the outside server.", "Nothing comes down from the outside server.", never]
    assert U.describe({"up": {"markers": True, "alerts": True, "plugins": True, "groups": ["search"]}, "down": {"markers": True, "chat": True, "group": "medical"}},
                      {"search": "Search"}) == [
        "Up: the markers and drawings of devices here.", "Up: alerts and their cancels.", "These go up only from devices that send to the group Search.",
        "Up: MeshFu's own mesh nodes, drawings and this server.", "Up: what plugins show.",
        "Down: the markers and drawings shared there.", "Down: chat lines for everyone.", "What comes down goes to the members of the group medical.", never]
    assert U.describe({"up": {"chat": True, "groups": []}, "down": {"chat": True, "group": None}})[:3] == [
        "Up: chat lines for everyone, never private ones.", "No group is chosen, so nothing from devices here goes up.", "Up: MeshFu's own mesh nodes, drawings and this server."]
    assert "Nothing comes down: no group is chosen to receive it." in U.describe({"down": {"chat": True, "group": None}})
    assert U.describe("damaged") == U.describe(U.defaults())


def test_every_sentence_a_person_sees_is_whole():
    """Each is a whole sentence in US English, translated as a whole: a capital first, a stop at the end, and values
    only as {0} (a group's name, a setting's name, a number)."""
    for key, words in U.T.items():
        assert re.match(r'^[A-Z]', words) and words.endswith(".") and "  " not in words, key
        assert re.findall(r"\{\w*\}", words) in ([], ["{0}"]), key
        assert not re.search(r"colour|licence|cancell|centre|favour|organis|recognis|behaviour", words), key
    said = U.describe(ALL_ON) + U.describe(U.defaults()) + U.describe({"up": {"chat": True, "groups": []}, "down": {"chat": True, "group": None}})
    patterns = [re.compile("^" + re.escape(w).replace(r"\{0\}", ".+") + "$") for w in U.T.values()]
    assert all(any(p.match(s) for p in patterns) for s in said)
