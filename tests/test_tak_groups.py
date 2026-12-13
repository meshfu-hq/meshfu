"""Groups and roles of SifuTAK (services/tak_groups.py): who sees whom, and what each member may do. The devices here
are plain dicts as the stream keeps them (cert, uid, callsign); every name is made up."""
import json, random, time
import pytest
from meshfu.services import tak_groups as G

KINDS = ("position", "marker", "chat", "file", "alert")


def make(stored=None):
    """A Groups on a store kept in memory (JSON in and out, as the settings store would), with its audit lines."""
    box = {"data": stored, "audit": [], "saves": 0}

    def save(d):
        box["data"] = json.loads(json.dumps(d))
        box["saves"] += 1
    return G.Groups(lambda: json.loads(json.dumps(box["data"])) if box["data"] is not None else None, save,
                    lambda text, detail: box["audit"].append((text, detail))), box


def dev(uid, callsign=None, cert=None):
    return {"uid": uid, "callsign": callsign or uid.upper(), "cert": cert}


def every(sender, receiver, g, group=None):
    """For each kind: does sender reach receiver?"""
    return {k: G.may_reach(g.device_view(sender), g.device_view(receiver), k, group) for k in KINDS}


def test_defaults_everyone_reaches_everyone():
    g, box = make()
    v = g.view()
    assert [x["id"] for x in v["groups"]] == ["everyone"] and v["groups"][0]["name"] == "Everyone" and v["groups"][0]["builtin"]
    assert [r["name"] for r in v["roles"]] == ["Team Member", "Team Lead", "HQ", "Sniper", "Medic", "Forward Observer", "RTO", "K9"]
    assert all(r["builtin"] and all(r["may"].values()) and set(r["may"]) == set(G.PERMISSIONS) for r in v["roles"])
    assert v["unlisted"] is True and v["own"] == ["everyone"] and v["members"] == [] and v["note"] is None
    assert v["limits"]["groups"] == 256 and v["limits"]["roles"] == 256 and v["limits"]["members"] == 4000
    a, b = dev("ANDROID-aa01", "ALDER"), dev("ANDROID-bb02", "BIRCH")
    assert all(every(a, b, g).values()) and all(every(b, a, g).values())
    va = g.device_view(a)
    assert va["listed"] is False and va["groups"]["everyone"] == {"in": True, "out": True, "role": "team-member", "may": dict.fromkeys(G.PERMISSIONS, True), "by": ""}
    assert G.reach_things(None, va) and G.reach_things([], va) and G.reach_things(g.own_groups(), va)
    assert G.may(va, "missions") and G.may_send(va, "chat") and g.role_of(a) == {"id": "team-member", "name": "Team Member", "builtin": True}
    json.dumps(g.view()), json.dumps(va)                       # both go to the page as they are
    assert box["saves"] == 0 and box["data"] is None           # nothing is written until something changes


def test_a_device_in_two_groups():
    g, box = make()
    north, south = g.add_group("North ridge")["id"], g.add_group("South fork", "Camp crew", "#3366CC")["id"]
    assert g.view()["groups"][2]["color"] == "#3366cc"
    x, y, z, w = dev("ANDROID-x1", "XENON"), dev("ANDROID-y2", "YARROW"), dev("ANDROID-z3", "ZINNIA"), dev("ANDROID-w4", "WILLOW")
    for gid in (north, south):
        assert g.set_member(gid, "uid:ANDROID-x1", "both", "team-member")["ok"]
    g.set_member(north, "uid:ANDROID-y2", "both", "team-lead")
    g.set_member(south, "callsign:ZINNIA", "both", "medic")
    assert every(x, y, g) == dict.fromkeys(KINDS, True) and every(x, z, g) == dict.fromkeys(KINDS, True)
    assert every(y, x, g) == dict.fromkeys(KINDS, True) and every(z, x, g) == dict.fromkeys(KINDS, True)
    assert not any(every(y, z, g).values()) and not any(every(z, y, g).values())          # no group in common
    # a listed device is not in Everyone by default: the unlisted one does not reach it, nor it the unlisted one
    assert g.device_view(w)["listed"] is False and not any(every(w, x, g).values()) and not any(every(x, w, g).values())
    views = {"x": g.device_view(x), "y": g.device_view(y), "z": g.device_view(z), "w": g.device_view(w)}
    assert G.recipients(views["x"], {k: v for k, v in views.items() if k != "x"}, "position") == ["y", "z"]
    assert G.recipients(views["y"], views, "chat") == ["x", "y"]                           # the caller leaves the sender out
    assert list(g.device_view(x)["groups"]) == [north, south] and g.device_view(x)["groups"][north]["by"] == "uid:ANDROID-x1"
    assert g.role_of(y)["name"] == "Team Lead" and g.role_of(z)["name"] == "Medic"
    counts = {r["id"]: r["members"] for r in g.view()["groups"]}
    assert counts == {"everyone": 0, north: 2, south: 2}
    # explicitly in Everyone too: then it meets the unlisted devices again
    g.set_member("everyone", "uid:ANDROID-x1", "both", "team-member")
    assert all(every(w, x, g).values()) and all(every(x, w, g).values()) and not any(every(w, y, g).values())


def test_in_only_and_out_only():
    g, _ = make()
    gid = g.add_group("Relay")["id"]
    g.set_member(gid, "uid:ANDROID-talk", "out", "hq")
    g.set_member(gid, "uid:ANDROID-hear", "in", "team-member")
    g.set_member(gid, "uid:ANDROID-hear2", "in", "team-member")
    talk, hear, hear2 = dev("ANDROID-talk"), dev("ANDROID-hear"), dev("ANDROID-hear2")
    assert all(every(talk, hear, g).values())                 # out reaches in
    assert not any(every(hear, talk, g).values())             # in sends nothing, out hears nothing
    assert not any(every(hear, hear2, g).values())            # two listeners do not hear each other
    v = g.device_view(talk)["groups"][gid]
    assert v["in"] is False and v["out"] is True and g.device_view(hear)["groups"][gid]["out"] is False
    assert not G.reach_things([gid], g.device_view(talk)) and G.reach_things(["Relay"], g.device_view(hear))
    assert G.in_groups(g.device_view(talk), ["relay"], "out") and not G.in_groups(g.device_view(talk), ["relay"], "in")


def test_what_a_role_allows():
    g, _ = make()
    gid = g.add_group("Valley")["id"]
    listener = g.add_role("Listener", ["receive"])
    assert listener["may"] == {"receive": True, "send": False, "chat": False, "files": False, "alert": False, "missions": False} and not listener["builtin"]
    quiet = g.add_role("Quiet", {"receive": True, "send": True, "files": True})            # no chat, no alert
    deaf = g.add_role("Deaf", {"send": True, "chat": True, "alert": True, "files": True})    # sends, never hears
    for uid, role in (("lis", listener["id"]), ("qui", quiet["id"]), ("dea", deaf["id"]), ("lead", "team-lead")):
        assert g.set_member(gid, "uid:" + uid, "both", role, confirm_custom=True)["ok"]
    lis, qui, dea, lead = dev("lis"), dev("qui"), dev("dea"), dev("lead")
    assert every(lis, lead, g) == dict.fromkeys(KINDS, False)                                # a listener sends nothing
    assert every(lead, lis, g) == {"position": True, "marker": True, "chat": True, "file": False, "alert": True}   # and hears all but files
    assert every(qui, lead, g) == {"position": True, "marker": True, "chat": False, "file": True, "alert": False}
    assert every(lead, qui, g) == dict.fromkeys(KINDS, True)
    assert every(dea, lead, g) == dict.fromkeys(KINDS, True) and every(lead, dea, g) == dict.fromkeys(KINDS, False)
    # a receipt goes back where the chat line came from, also from a role that may not chat
    assert G.may_reach(g.device_view(lis), g.device_view(lead), "receipt") and G.may_reach(g.device_view(lead), g.device_view(dea), "receipt")
    assert not G.may_reach(g.device_view(lead), g.device_view(lis), "receipt")              # the listener never chats, so nothing to confirm
    assert not G.may_reach(g.device_view(dea), g.device_view(lead), "receipt")              # nor does one that never hears get a line to confirm
    assert not G.may(g.device_view(lis), "missions") and G.may(g.device_view(lead), "missions") and G.may(g.device_view(lead), "files", "Valley")
    assert not G.may(g.device_view(lead), "nonsense") and not G.may(g.device_view(lead), "files", "Nowhere")
    assert not G.may_reach(g.device_view(lead), g.device_view(qui), "weather")             # an unknown kind reaches nothing
    # a built-in role's permissions change for everyone who has it
    g.edit_role("team-lead", permissions={"alert": False})
    assert not G.may_reach(g.device_view(lead), g.device_view(qui), "alert") and G.may_reach(g.device_view(lead), g.device_view(qui), "chat")
    # the default for devices not listed is the Team Member role, as it is set
    g.edit_role("team-member", permissions={"send": False})
    assert not G.may_reach(g.device_view(dev("u1")), g.device_view(dev("u2")), "position") and G.may_reach(g.device_view(dev("u1")), g.device_view(dev("u2")), "chat")


def test_kind_of_an_event():
    assert G.kind_of({"type": "a-f-G-U-C"}, own=True) == "position" and G.kind_of({"type": "a-f-G-U-C"}) == "marker"
    assert G.kind_of({"type": "u-d-f"}) == "marker" and G.kind_of({"type": "t-x-d-d"}) == "marker"
    assert G.kind_of({"type": "b-t-f"}) == "chat" and G.kind_of({"type": "b-t-f-d"}) == "receipt" and G.kind_of({"type": "b-t-f-r"}) == "receipt"
    assert G.kind_of({"type": "b-f-t-r"}) == "file"
    assert G.kind_of({"type": "b-a-o-tbl", "alert": {"kind": "911 Alert"}}, own=True) == "alert"
    assert G.kind_of({"type": "b-a-o-can", "alert": {"cancel": True}}) == "alert" and G.kind_of(None) == "marker"


def test_a_dest_group():
    g, _ = make()
    a, b = g.add_group("Alpha team")["id"], g.add_group("Bravo team")["id"]
    c = g.add_group("Charlie team")["id"]
    for gid in (a, b):
        g.set_member(gid, "uid:send", "both", "team-member")
        g.set_member(gid, "uid:recv", "both", "team-member")
    g.set_member(c, "uid:send", "in", "team-member")
    g.set_member(c, "uid:recv", "both", "team-member")
    s, r = g.device_view(dev("send")), g.device_view(dev("recv"))
    assert G.may_reach(s, r, "chat", "Alpha team") and G.may_reach(s, r, "chat", "  alpha   TEAM ") and G.may_reach(s, r, "chat", b)
    assert not G.may_reach(s, r, "chat", "Charlie team") and not G.may_send(s, "chat", "Charlie team")   # in it, but not with out
    assert not G.may_reach(s, r, "chat", "Delta team") and not G.may_send(s, "marker", "Delta team")    # not in it at all: refused
    assert G.may_send(s, "marker", "Alpha team") and G.may_send(s, "marker")
    # the receiver must hear that very group
    g.set_member(b, "uid:recv", "out", "team-member")
    s, r = g.device_view(dev("send")), g.device_view(dev("recv"))
    assert not G.may_reach(s, r, "position", "Bravo team") and G.may_reach(s, r, "position", "Alpha team") and G.may_reach(s, r, "position")
    assert G.recipients(s, {"r": r, "s2": s}, "position", "Alpha team") == ["r", "s2"] and G.recipients(s, {"r": r}, "position", "Bravo team") == []
    # the official server's open group means Everyone
    u1, u2 = g.device_view(dev("someone")), g.device_view(dev("another"))
    assert G.may_reach(u1, u2, "marker", "__ANON__") and G.may_reach(u1, u2, "marker", "Everyone") and not G.may_reach(u1, u2, "marker", "Alpha team")


def test_switch_off_for_devices_not_listed():
    g, box = make()
    gid = g.add_group("Base")["id"]
    g.set_member(gid, "uid:one", "both", "team-member")
    g.set_member(gid, "uid:two", "both", "team-member")
    assert g.set_unlisted(False) == {"unlisted": False} and box["audit"][-1] == ("TAK groups: devices not listed in Everyone", "off")
    stranger, other, one = dev("stranger"), dev("other"), dev("one")
    v = g.device_view(stranger)
    assert v["groups"] == {} and v["listed"] is False
    assert not any(every(stranger, other, g).values()) and not any(every(stranger, one, g).values()) and not any(every(one, stranger, g).values())
    assert not G.reach_things(None, v) and not G.reach_things(["everyone"], v) and not G.may(v, "missions") and g.role_of(stranger) is None
    assert all(every(one, dev("two"), g).values())             # listed devices go on as before
    assert g.view()["unlisted"] is False
    g.set_unlisted("true")
    assert all(every(stranger, other, g).values())


def test_identity_order():
    assert G.identity_of({"cert": "anna-field", "uid": "ANDROID-77", "callsign": "ASPEN"}) == ["cert:anna-field", "uid:ANDROID-77", "callsign:ASPEN"]
    assert G.identity_of({"uid": " ANDROID-77 ", "callsign": "", "cert": None}) == ["uid:ANDROID-77"]
    assert G.identity_of({"callsign": "BAD\x00NAME", "uid": "x" * 201}) == [] and G.identity_of(None) == [] and G.identity_of("ASPEN") == []
    assert G.clean_identity(" UID: ANDROID-77 ") == "uid:ANDROID-77" and G.clean_identity("cert:a:b") == "cert:a:b"
    g, _ = make()
    gid, other = g.add_group("Command post")["id"], g.add_group("Kitchen")["id"]
    g.set_member(gid, "cert:anna-field", "in", "medic")
    g.set_member(gid, "uid:ANDROID-77", "both", "hq")             # the same group under a name anyone could claim
    g.set_member(other, "callsign:ASPEN", "both", "team-member")
    real = {"cert": "anna-field", "uid": "ANDROID-77", "callsign": "ASPEN"}
    v = g.device_view(real)
    assert v["groups"][gid] == {"in": True, "out": False, "role": "medic", "may": dict.fromkeys(G.PERMISSIONS, True), "by": "cert:anna-field"}
    assert v["groups"][other]["by"] == "callsign:ASPEN" and v["listed"]
    # a device without that certificate that claims the uid gets what the uid membership gives: plain TCP proves nothing
    claim = g.device_view({"uid": "ANDROID-77", "callsign": "FAKE"})
    assert claim["groups"][gid]["role"] == "hq" and other not in claim["groups"]
    assert g.view()["identity_note"].startswith("Without TLS") and {m["kind"] for m in g.view()["members"]} == {"cert", "uid", "callsign"}


def test_the_limits_for_groups_and_roles(monkeypatch):
    g, _ = make()
    for i in range(255):
        g.add_group("Group %03d" % i)
    assert len(g.view()["groups"]) == 256
    with pytest.raises(G.GroupError, match="256 groups at most") as e:
        g.add_group("One too many")
    assert e.value.status == 409
    for i in range(248):
        g.add_role("Role %03d" % i, ["receive"])
    assert len(g.view()["roles"]) == 256 and len(g.custom_roles()) == 248
    with pytest.raises(G.GroupError, match="256 roles at most"):
        g.add_role("One too many", ["receive"])
    # one identity in more groups than allowed (the bound is set low here: at 256 it is the number of groups)
    monkeypatch.setattr(G, "PER_IDENTITY_MOST", 2)
    ids = [x["id"] for x in g.view()["groups"]]
    g.set_member(ids[0], "uid:busy", "both", "team-member")
    g.set_member(ids[1], "uid:busy", "both", "team-member")
    with pytest.raises(G.GroupError, match="in 2 groups at most"):
        g.set_member(ids[2], "uid:busy", "both", "team-member")
    assert g.set_member(ids[1], "uid:busy", "in", "hq")["ok"]          # a change in a group it is in is not a new one


def test_the_membership_bound():
    rows = [{"identity": "uid:dev-%04d" % i, "group": "everyone", "direction": "both", "role": "team-member"} for i in range(4100)]
    g, box = make({"v": 1, "groups": [], "roles": [], "members": rows, "unlisted": True})
    assert len(g.view()["members"]) == 4000                    # a store with more is cut to the bound
    with pytest.raises(G.GroupError, match="4000 memberships at most"):
        g.set_member("everyone", "uid:newcomer", "both", "team-member")
    assert g.set_member("everyone", "uid:dev-0001", "in", "rto")["ok"]           # changing one that is there still works
    g.remove_member("everyone", "uid:dev-0002")
    assert g.set_member("everyone", "uid:newcomer", "both", "team-member")["ok"] and len(box["data"]["members"]) == 4000


def test_built_in_roles_and_the_built_in_group():
    g, _ = make()
    for rid in ("team-member", "hq", "k9"):
        with pytest.raises(G.GroupError, match="cannot be removed") as e:
            g.remove_role(rid)
        assert e.value.status == 409
        with pytest.raises(G.GroupError, match="cannot be renamed"):
            g.edit_role(rid, name="Boss")
    assert g.edit_role("hq", name="HQ", permissions={"missions": False})["may"]["missions"] is False      # its own name again is no rename
    assert g.edit_role("sniper", permissions=["receive", "send"])["may"] == {"receive": True, "send": True, "chat": False, "files": False, "alert": False, "missions": False}
    with pytest.raises(G.GroupError, match="cannot be removed"):
        g.remove_group("everyone")
    with pytest.raises(G.GroupError, match="cannot be renamed"):
        g.edit_group("everyone", name="All of us")
    assert g.edit_group("everyone", description="Anyone who connects", color="#112233")["description"] == "Anyone who connects"
    with pytest.raises(G.GroupError, match="Another role already has that name"):
        g.add_role("medic", ["receive"])
    r = g.add_role("Scout", ["receive", "send"])
    assert g.edit_role(r["id"], name="Pathfinder")["name"] == "Pathfinder"
    with pytest.raises(G.GroupError, match="Another role already has that name"):
        g.edit_role(r["id"], name="TEAM LEAD")


def test_a_role_in_use_cannot_be_removed():
    g, box = make()
    a, b = g.add_group("Upper camp")["id"], g.add_group("Lower camp")["id"]
    scout = g.add_role("Scout", ["receive", "send", "chat"])["id"]
    g.set_member(a, "uid:s1", "both", scout, confirm_custom=True)
    with pytest.raises(G.GroupError) as e:
        g.remove_role(scout)
    assert str(e.value) == "One member still has that role. Give that member another role first." and e.value.status == 409
    g.set_member(b, "uid:s1", "both", scout, confirm_custom=True)
    g.set_member(a, "callsign:SAGE", "in", scout, confirm_custom=True)
    with pytest.raises(G.GroupError) as e:
        g.remove_role(scout)
    assert str(e.value) == "3 members still have that role. Give them another role first."
    assert {r["id"]: r["members"] for r in g.view()["roles"]}[scout] == 3
    g.remove_group(b)                                           # its memberships go with it
    g.remove_member(a, "callsign:SAGE")
    g.set_member(a, "uid:s1", "both", "team-member")
    assert g.remove_role(scout) == {"ok": True} and g.custom_roles() == [] and box["audit"][-1] == ("TAK role removed", "Scout")
    with pytest.raises(G.GroupError) as e:
        g.remove_role(scout)
    assert e.value.status == 404


def test_the_custom_role_warning_and_the_standing_note():
    g, box = make()
    gid = g.add_group("Ridge")["id"]
    assert g.custom_note() is None and g.role_warning("medic") is None
    scout = g.add_role("Scout", ["receive", "send"])["id"]
    runner = g.add_role("Runner", ["receive"])["id"]
    assert g.custom_note() == {"text": "{n} of your roles are not among the TAK apps' own eight: TAK apps may not show or report them properly.", "n": 2}
    assert g.view()["note"]["n"] == 2 and [r["name"] for r in g.custom_roles()] == ["Scout", "Runner"]
    warning = {"text": "{role} is not one of the TAK apps' own roles. TAK apps may not show or report it properly. Give it anyway?", "role": "Scout"}
    assert g.role_warning(scout) == warning
    saves = box["saves"]
    assert g.set_member(gid, "uid:hawk", "both", scout) == {"ok": False, "confirm": warning}          # asked, nothing changed
    assert box["saves"] == saves and g.view()["members"] == []
    assert g.set_member(gid, "uid:hawk", "both", scout, confirm_custom=True)["ok"]
    assert g.set_member(gid, "uid:hawk", "in", scout)["ok"]                         # the same role, another direction: nothing to ask
    assert g.set_member(gid, "uid:hawk", "in", runner)["confirm"]["role"] == "Runner"   # changed to another of its own: asked again
    assert g.set_member(gid, "uid:hawk", "in", "medic")["ok"]                       # a built-in one: never asked
    g.remove_role(runner)
    assert g.custom_note()["n"] == 1
    with pytest.raises(G.GroupError) as e:
        g.role_warning("r-nothere")
    assert e.value.status == 404


def test_persistence_through_load_and_save():
    g, box = make()
    gid = g.add_group("Fire line", "Crew on the line", "#aa0000")["id"]
    scout = g.add_role("Scout", {"receive": True, "send": True})["id"]
    g.edit_role("rto", permissions={"files": False})
    g.set_member(gid, "cert:pat-crew", "out", scout, confirm_custom=True)
    g.set_member(gid, "callsign:OSPREY", "in", "rto")
    g.set_unlisted(False)
    g.set_own([gid])
    assert [t for t, _ in box["audit"]] == ["TAK group added", "TAK role added", "TAK role changed", "TAK group member set", "TAK group member set",
                                            "TAK groups: devices not listed in Everyone", "TAK groups: MeshFu's own events"]
    stored = box["data"]
    assert stored["v"] == 1 and stored["unlisted"] is False and stored["own"] == [gid]
    again = G.Groups(lambda: json.loads(json.dumps(stored)), lambda d: None)
    assert again.view() == g.view()
    sender, receiver = {"cert": "pat-crew", "uid": "u-1"}, {"uid": "u-2", "callsign": "OSPREY"}
    assert G.may_reach(again.device_view(sender), again.device_view(receiver), "position") and not G.may_reach(again.device_view(sender), again.device_view(receiver), "chat")
    assert again.device_view(receiver)["groups"][gid]["may"]["files"] is False and again.own_groups() == [gid]
    # what the store holds is checked again: nonsense is left out, the built-in group and roles are always there
    messy = dict(stored, groups=stored["groups"] + [{"id": "../x", "name": "Bad id"}, {"id": "g-dup", "name": "FIRE LINE"}, "not a row"],
                 roles=[{"id": "medic", "name": "Renamed", "may": {"chat": False, "send": "yes"}}] + stored["roles"][8:],
                 members=stored["members"] + [{"identity": "nobody", "group": gid}, {"identity": "uid:z", "group": "g-gone"}, {"identity": "uid:y", "group": gid, "role": "r-gone", "direction": "sideways"}],
                 own=["g-gone"])
    m = G.Groups(lambda: messy, lambda d: None)
    v = m.view()
    assert [x["name"] for x in v["groups"]] == ["Everyone", "Fire line"] and [r["name"] for r in v["roles"]][:8] == [n for _, n in G.BUILT_IN]
    medic = next(r for r in v["roles"] if r["id"] == "medic")
    assert medic["may"]["chat"] is False and medic["may"]["send"] is True
    assert {"group": gid, "identity": "uid:y", "kind": "uid", "direction": "both", "role": "team-member"} in v["members"] and len(v["members"]) == 3
    assert v["own"] == ["everyone"]
    # a change that cannot be saved changes nothing
    def broken(d):
        raise OSError("disk full")
    b = G.Groups(lambda: stored, broken)
    with pytest.raises(OSError):
        b.add_group("Never kept")
    assert [x["name"] for x in b.view()["groups"]] == ["Everyone", "Fire line"]


def test_the_cache_and_a_change():
    g, _ = make()
    heard = []
    g.on_change(lambda: heard.append(g.version))
    a = dev("ANDROID-c1", "CEDAR")
    v1 = g.device_view(a)
    assert g.device_view(dict(a, battery=40, team="Cyan")) is v1 and not g.stale(v1) and g.stale(None)   # the same identity: the same View
    assert g.device_view(dict(a, callsign="OTHER")) is not v1
    gid = g.add_group("Orchard")["id"]
    assert heard == [g.version] and g.stale(v1)
    v2 = g.device_view(a)
    assert v2 is not v1 and v2["groups"] == v1["groups"]
    g.set_member(gid, "callsign:CEDAR", "both", "hq")
    v3 = g.device_view(a)
    assert list(v3["groups"]) == [gid] and v3["groups"][gid]["role"] == "hq" and v3.version == g.version and len(heard) == 2
    g.edit_group(gid, name="Old orchard")
    assert G.may_reach(g.device_view(a), g.device_view(a), "chat", "old orchard") and not G.may_reach(g.device_view(a), g.device_view(a), "chat", "Orchard")
    with pytest.raises(G.GroupError):                           # a refused change is no change
        g.set_member(gid, "callsign:CEDAR", "both", "r-nothere")
    assert len(heard) == 3 and not g.stale(g.device_view(a))


def test_things_and_meshfus_own_events():
    g, _ = make()
    gid = g.add_group("Trail crew")["id"]
    g.set_member(gid, "uid:crew", "in", "team-member")
    crew, other = g.device_view(dev("crew")), g.device_view(dev("other"))
    assert not G.reach_things(None, crew) and G.reach_things(None, other)            # by default things go to Everyone
    assert G.reach_things(["Trail crew"], crew) and G.reach_things([gid, "everyone"], other) and G.reach_things("trail CREW", crew)
    assert not G.reach_things(["Nowhere"], crew) and not G.reach_things(["Trail crew"], other)
    assert G.clean_groups(None) == [] and G.clean_groups("Trail crew") == ["Trail crew"] and G.clean_groups(["a", "a", " ", "b"]) == ["a", "b"]
    with pytest.raises(G.GroupError):
        G.clean_groups(42)
    g.set_own([gid, "everyone"])
    assert G.reach_things(g.own_groups(), g.device_view(dev("crew"))) and G.reach_things(g.own_groups(), g.device_view(dev("other")))
    g.set_own([gid])
    assert not G.reach_things(g.own_groups(), g.device_view(dev("other")))
    with pytest.raises(G.GroupError, match="at least one group"):
        g.set_own([])
    with pytest.raises(G.GroupError) as e:
        g.set_own(["g-nothere"])
    assert e.value.status == 404
    g.remove_group(gid)                                         # the only group picked is gone: back to the default
    assert g.own_groups() == ["everyone"]


def test_plain_word_errors():
    g, _ = make()
    gid = g.add_group("Harbor")["id"]
    bad = [(lambda: g.add_group(""), "1 to 40 printable characters"), (lambda: g.add_group("x" * 41), "1 to 40"), (lambda: g.add_group("Tab\x07bell"), "printable"),
           (lambda: g.add_group("HARBOR"), "Another group already has that name"), (lambda: g.add_group("__anon__"), "kept for the group Everyone"),
           (lambda: g.add_group("Dock", color="red"), "six hexadecimal digits"), (lambda: g.add_group("Dock", "d" * 201), "at most 200"),
           (lambda: g.edit_group("g-nothere", name="X"), "no such group"), (lambda: g.add_role("", []), "1 to 30"),
           (lambda: g.add_role("Cook", {"cook": True}), "receive, send, chat, files, alert and missions"), (lambda: g.add_role("Cook", {"chat": "yes"}), "on or off"),
           (lambda: g.add_role("Cook", ["fly"]), "receive, send"), (lambda: g.set_member(gid, "ASPEN", "both", "hq"), "cert:, uid: or callsign:"),
           (lambda: g.set_member(gid, "mac:00:11", "both", "hq"), "cert:, uid: or callsign:"), (lambda: g.set_member(gid, "uid:", "both", "hq"), "followed by the name"),
           (lambda: g.set_member(gid, "uid:a", "sideways", "hq"), "in, out or both"), (lambda: g.set_member(gid, "uid:a", "both", "boss"), "no such role"),
           (lambda: g.remove_member(gid, "uid:nobody"), "not in that group")]
    for fn, words in bad:
        with pytest.raises(G.GroupError, match=words) as e:
            fn()
        text = str(e.value)
        assert text[0].isupper() and text.endswith((".", "?")) and "  " not in text, text       # whole sentences, as they are translated
    assert g.add_group("  Two   words  ")["name"] == "Two words"


def test_speed():
    g, _ = make()
    rnd = random.Random(7)
    gids = [g.add_group("Squad %02d" % i)["id"] for i in range(20)]
    roles = [g.add_role("Kind %d" % i, rnd.sample(G.PERMISSIONS, 4))["id"] for i in range(5)] + [r for r, _ in G.BUILT_IN]
    devices = []
    for i in range(200):
        d = {"uid": "ANDROID-%04d" % i, "callsign": "UNIT%03d" % i, "cert": "unit-%03d" % i if i % 2 else None}
        devices.append(d)
        for gid in rnd.sample(gids, rnd.randint(1, 3)):
            ident = "cert:" + d["cert"] if d["cert"] else "uid:" + d["uid"]
            g.set_member(gid, ident, rnd.choice(G.DIRECTIONS), rnd.choice(roles), confirm_custom=True)
    t = time.perf_counter()
    views = [g.device_view(d) for d in devices]
    made = time.perf_counter() - t
    pairs = [(rnd.choice(views), rnd.choice(views), rnd.choice(KINDS)) for _ in range(10000)]
    t = time.perf_counter()
    reached = sum(G.may_reach(a, b, k) for a, b, k in pairs)
    took = time.perf_counter() - t
    assert 0 < reached < 10000 and took < 0.2, took             # well under a second
    t = time.perf_counter()
    everyone = dict(enumerate(views))
    for v in views[:50]:
        G.recipients(v, everyone, "position")
    assert time.perf_counter() - t < 0.2 and made < 0.5
    t = time.perf_counter()
    for d in devices * 10:
        g.device_view(d)                                        # kept: no new work
    assert time.perf_counter() - t < 0.2
