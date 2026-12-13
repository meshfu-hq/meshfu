"""Groups and roles for SifuTAK, MeshFu's small TAK server: who sees whom, and what each member may do. The stream
(services/tak.py) asks this module about every event it passes on; the page sets it up. It holds no connection and
does no network, so that it can be tested by itself.

Groups. Up to 256, one built in: Everyone (id "everyone"). A membership puts an identity in a group with a direction,
"in" (it hears what the group carries), "out" (what it sends reaches the group) or "both", and with a role. A device
can be in several groups. A device that matches no membership is in Everyone both ways as a Team Member, unless an
administrator switches that off ("devices not listed are in Everyone"): then it hears nothing and reaches no one.
Being listed in any group takes a device out of that default: it is then in the groups it is listed in, and in
Everyone only when it is listed there too (as on the official server, where a user with groups is not in __ANON__).

Who a device is. identity_of() gives the names a device can be known by, most trusted first:
  cert:<name>       the name on the certificate it showed (TLS; the official server's "user")
  uid:<uid>         the uid of its first own report
  callsign:<name>   its callsign
A membership matches a device when it names one of these. Without TLS a device shows no certificate and anyone can
claim any uid or callsign, so a membership by uid or callsign only sorts devices that play fair. Even with TLS a uid
or callsign is what the device says of itself: a membership that must hold against a stranger names a certificate.
When memberships under two of a device's names are in the same group, the most trusted name decides its direction
and role there.

Roles. Up to 256: the eight the TAK apps know (Team Member, Team Lead, HQ, Sniper, Medic, Forward Observer, RTO, K9),
which cannot be removed or renamed but whose permissions can change, and roles an administrator makes. A role is six
permissions, each on or off: receive (hear the group), send (positions and markers reach the group), chat, files (send
and fetch files through this server), alert (raise an emergency to the group), missions (make and manage missions).
A TAK app knows only its own eight names: it shows another role as Team Member or not at all, and reports its own
role, not this one. The page says so (custom_note, role_warning) and asks before giving such a role (set_member).

How an event travels, as on the official TAK Server: an event from A reaches B only when some group has A with out and
B with in, A's role there allows sending that kind of event and B's role there allows receiving it. A <dest group>
addressee limits the event to that group, and an event that names a group its sender cannot send to is refused.
The kinds (kind_of() tells them from an event):
  position  a device's own report                  sender needs send     receiver needs receive
  marker    any other map item, and its deletion     sender needs send     receiver needs receive
  chat      a chat line                              sender needs chat     receiver needs receive
  file      a file offered to others (b-f-t-...)     sender needs files    receiver needs receive and files
  alert     an emergency, its cancel and repeats     sender needs alert    receiver needs receive
  receipt   "delivered" and "read" of a chat line    goes back wherever that chat line could have come from
The stream works out one View per device when the device's identity is known, and again after any change here
(on_change, stale): the View holds, per kind, the groups the device may send to and hear from, so that each check
is one comparison of two small sets. device_view() keeps the Views it made, by identity, until the next change.

Bounds: 256 groups (Everyone included), 256 roles (the eight included), 4000 memberships in all, 256 groups for one
identity. A group's name is 1 to 40 printable characters and a role's 1 to 30, each unique without regard to case.
Every sentence a person sees is a whole sentence, so that it is translated as a whole.
"""
import itertools, re, secrets, threading

GROUPS_MOST, ROLES_MOST, MEMBERS_MOST, PER_IDENTITY_MOST = 256, 256, 4000, 256
GROUP_NAME_MOST, ROLE_NAME_MOST, DESCRIPTION_MOST, IDENTITY_MOST = 40, 30, 200, 200
CACHE_MOST = 4096                                   # Views kept at once; more distinct identities than that and they are made anew

EVERYONE, EVERYONE_NAME = "everyone", "Everyone"
ANON = "__anon__"                                   # the official server's open group (and what this server's files door names): means Everyone
TEAM_MEMBER = "team-member"
BUILT_IN = (("team-member", "Team Member"), ("team-lead", "Team Lead"), ("hq", "HQ"), ("sniper", "Sniper"), ("medic", "Medic"),
            ("forward-observer", "Forward Observer"), ("rto", "RTO"), ("k9", "K9"))      # the TAK apps' own roles, in the apps' order
PERMISSIONS = ("receive", "send", "chat", "files", "alert", "missions")
DIRECTIONS = ("in", "out", "both")
IDENTITY_KINDS = ("cert", "uid", "callsign")       # most trusted first
NEEDS = {"position": "send", "marker": "send", "chat": "chat", "file": "files", "alert": "alert"}      # what the sender's role must allow
KINDS = tuple(NEEDS) + ("receipt",)

COLOR = re.compile(r"^#[0-9a-fA-F]{6}$")
ID = re.compile(r"^[a-z0-9][a-z0-9-]{0,39}$")
NONE = frozenset()

NOTE = "{n} of your roles are not among the TAK apps' own eight: TAK apps may not show or report them properly."
WARNING = "{role} is not one of the TAK apps' own roles. TAK apps may not show or report it properly. Give it anyway?"
IDENTITY_NOTE = "Without TLS, any device can claim a uid or a callsign. Only a certificate name shows who a device really is."


class GroupError(Exception):
    """What cannot be done, in plain words (whole sentences), with the status the page's door answers."""

    def __init__(self, words, status=400):
        super().__init__(words)
        self.status = status


class _Ask(Exception):
    """set_member wants a confirmation first (carries the warning)."""


# ---- names, identities and values a person or a device gave
def _one_line(value):
    return " ".join(str(value if value is not None else "").split())


def _group_name(value):
    name = _one_line(value)
    if not 1 <= len(name) <= GROUP_NAME_MOST or not name.isprintable():
        raise GroupError("A group's name is 1 to %d printable characters." % GROUP_NAME_MOST)
    if name.casefold() == ANON:
        raise GroupError("That name is kept for the group Everyone. Choose another name.")
    return name


def _role_name(value):
    name = _one_line(value)
    if not 1 <= len(name) <= ROLE_NAME_MOST or not name.isprintable():
        raise GroupError("A role's name is 1 to %d printable characters." % ROLE_NAME_MOST)
    return name


def _description(value):
    text = _one_line(value)
    if len(text) > DESCRIPTION_MOST or not text.isprintable():
        raise GroupError("A group's description is at most %d printable characters." % DESCRIPTION_MOST)
    return text


def _color(value):
    text = str(value if value is not None else "").strip()
    if text and not COLOR.match(text):
        raise GroupError("A group's color is written as # and six hexadecimal digits, for instance #3366cc.")
    return text.lower()


def _direction(value):
    text = str(value if value is not None else "").strip().lower()
    if text not in DIRECTIONS:
        raise GroupError("The direction is in, out or both.")
    return text


def _flag(value):
    if isinstance(value, bool):
        return value
    return str(value if value is not None else "").strip().lower() in ("true", "1", "yes", "on")


def _permissions(value, base):
    """A role's permissions from what the page sent: a dict of the ones to change ({"chat": False}), or a list of the
    ones that are on (every other one off). None keeps base."""
    if value is None:
        return dict(base)
    if isinstance(value, (list, tuple)):
        if any(p not in PERMISSIONS for p in value):
            raise GroupError("A role's permissions are receive, send, chat, files, alert and missions.")
        return {p: p in value for p in PERMISSIONS}
    if not isinstance(value, dict) or any(p not in PERMISSIONS for p in value):
        raise GroupError("A role's permissions are receive, send, chat, files, alert and missions.")
    out = dict(base)
    for p, on in value.items():
        if not isinstance(on, bool):
            raise GroupError("Each permission is on or off (true or false).")
        out[p] = on
    return out


def clean_identity(text):
    """An identity a person typed or picked, as it is kept: "cert:<name>", "uid:<uid>" or "callsign:<name>"."""
    kind, sep, value = str(text if text is not None else "").strip().partition(":")
    kind, value = kind.strip().lower(), value.strip()
    if not sep or kind not in IDENTITY_KINDS or not value or len(value) > IDENTITY_MOST or not value.isprintable():
        raise GroupError("Write an identity as cert:, uid: or callsign: followed by the name (1 to %d printable characters)." % IDENTITY_MOST)
    return kind + ":" + value


def identity_of(device):
    """The identities that may name a device, most trusted first: cert:<name> (the certificate it showed, TLS only),
    uid:<uid>, callsign:<name>. device: a dict with any of "cert", "uid", "callsign" (a stream connection's own dict
    will do). A value that is empty, too long or not printable names nothing.
    Without TLS there is no certificate, and a uid or a callsign is whatever the device says: anyone can claim them."""
    keys = []
    if isinstance(device, dict):
        for kind in IDENTITY_KINDS:
            value = device.get(kind)
            value = str(value).strip() if value is not None else ""
            if value and len(value) <= IDENTITY_MOST and value.isprintable():
                keys.append(kind + ":" + value)
    return keys


def clean_groups(value):
    """The groups a plugin's thing is for (tak_put(..., groups=[...])), as kept: a list of group names or ids, or []
    for the default (Everyone). A single name is taken as a list of one."""
    if value is None:
        return []
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, (list, tuple)):
        raise GroupError("A thing's groups are given as a list of group names.")
    out = []
    for g in itertools.islice(value, GROUPS_MOST):
        g = _one_line(g)[:GROUP_NAME_MOST]
        if g and g not in out:
            out.append(g)
    return out


def kind_of(head, own=False):
    """Which kind of event this is, for the rules here: an event as services/tak_route.py read_any() reads it, and
    whether it is the sender's own report (the stream knows: its uid is the connection's)."""
    head = head or {}
    kind = head.get("type") or ""
    if head.get("alert"):
        return "alert"
    if kind in ("b-t-f-d", "b-t-f-r"):
        return "receipt"
    if kind.startswith("b-t-f"):
        return "chat"
    if kind.startswith("b-f-t"):
        return "file"
    return "position" if own else "marker"


# ---- what one device is in, and the checks the stream makes per event
class View(dict):
    """What one device is in: {"groups": {group_id: {"in", "out", "role", "may", "by"}}, "listed", "keys"} for the
    page ("by": the identity that put it there, "" for the default; "listed": False for a device no membership names),
    and beside the dict the sets the stream compares (send and hear: per kind, the group ids). Made by
    Groups.device_view() and shared: read it, never change it."""
    __slots__ = ("send", "hear", "names", "version")


def _make_view(state, keys, version):
    found = {}
    for key in keys:                                 # most trusted first: the first membership in a group decides there
        for gid, m in state["members"].get(key, {}).items():
            if gid in state["groups"] and gid not in found:
                found[gid] = (m, key)
    listed = bool(found)
    if not listed and state["unlisted"]:
        found[EVERYONE] = ({"direction": "both", "role": TEAM_MEMBER}, "")
    groups = {}
    for gid in state["groups"]:                      # in the order the groups are listed
        if gid in found:
            m, key = found[gid]
            role = state["roles"].get(m["role"]) or state["roles"][TEAM_MEMBER]
            groups[gid] = {"in": m["direction"] != "out", "out": m["direction"] != "in", "role": role["id"], "may": dict(role["may"]), "by": key}
    view = View(groups=groups, listed=listed, keys=list(keys))
    view.send = {k: frozenset(g for g, e in groups.items() if e["out"] and e["may"][need]) for k, need in NEEDS.items()}
    view.hear = {k: frozenset(g for g, e in groups.items() if e["in"] and e["may"]["receive"] and (k != "file" or e["may"]["files"])) for k in NEEDS}
    # a receipt goes back where its chat line could have come from: B's receipt reaches A when A could reach B with chat
    view.send["receipt"], view.hear["receipt"] = view.hear["chat"], view.send["chat"]
    view.names = {state["groups"][g]["name"].casefold(): g for g in groups}
    if EVERYONE in groups:
        view.names.setdefault(ANON, EVERYONE)
    view.version = version
    return view


def _group_in(view, group):
    """The id of a group the device is in, from its id or its name (any case); None when it is in no such group."""
    if not isinstance(group, str):
        return None
    if group in view["groups"]:
        return group
    return view.names.get(_one_line(group).casefold())


def _sending(view, kind, group):
    s = view.send.get(kind, NONE)
    if group is None:
        return s
    gid = _group_in(view, group)
    return frozenset((gid,)) if gid in s else NONE


def may_reach(sender, receiver, kind, group=None):
    """Does an event of that kind from the device with View sender reach the one with View receiver? Some group must
    have the sender with out and the receiver with in, and their roles there must allow sending and receiving it.
    group: the name in a <dest group="..."/> addressee: that group only, and the sender must be in it with out.
    An unknown kind, or a View that is None, reaches nothing."""
    if sender is None or receiver is None:
        return False
    s = _sending(sender, kind, group)
    return bool(s) and not s.isdisjoint(receiver.hear.get(kind, NONE))


def recipients(sender, candidates, kind, group=None):
    """Which of the candidates ({key: View}) an event of that kind from sender reaches, in their order. The sender's
    own connection is the caller's to leave out."""
    if sender is None:
        return []
    s = _sending(sender, kind, group)
    if not s:
        return []
    return [k for k, v in candidates.items() if v is not None and not s.isdisjoint(v.hear.get(kind, NONE))]


def may_send(view, kind, group=None):
    """Can this device send that kind of event to any group (or to that group, a dest group's name) at all? An event
    with a dest group it cannot send to is refused as a whole, as on the official server."""
    return view is not None and bool(_sending(view, kind, group))


def may(view, permission, group=None):
    """Does the device's role allow that permission in some group it is in (or in that group: an id or a name)? For
    single checks: making a mission ("missions"), a file at the files door ("files")."""
    if view is None or permission not in PERMISSIONS:
        return False
    if group is None:
        return any(e["may"][permission] for e in view["groups"].values())
    gid = _group_in(view, group)
    return gid is not None and bool(view["groups"][gid]["may"][permission])


def reach_things(groups, receiver, kind="marker"):
    """Does something from MeshFu itself or from a plugin, meant for those groups (names or ids; empty or None:
    Everyone), reach the device with View receiver? The receiver must be in one of them with in, and its role there
    must allow receiving that kind."""
    if receiver is None:
        return False
    hear = receiver.hear.get(kind, NONE)
    if not hear:
        return False
    if isinstance(groups, str):
        groups = (groups,)
    for g in itertools.islice(groups or (EVERYONE,), GROUPS_MOST):
        if _group_in(receiver, g) in hear:
            return True
    return False


def in_groups(view, groups, way="out"):
    """Is the device in one of those groups (names or ids) with that direction ("in" or "out")? For what crosses to an
    outside TAK server or another MeshFu site: an event goes when its sender is in one of the chosen groups with out."""
    if view is None or way not in ("in", "out"):
        return False
    if isinstance(groups, str):
        groups = (groups,)
    for g in itertools.islice(groups or (), GROUPS_MOST):
        gid = _group_in(view, g)
        if gid is not None and view["groups"][gid][way]:
            return True
    return False


# ---- the stored settings
def _rows(value):
    return [r for r in value if isinstance(r, dict)] if isinstance(value, list) else []


def _read(stored):
    """The settings as kept, checked again (the store may be old or edited by hand): what does not fit is left out,
    bounds are kept, the built-in group and roles are always there."""
    stored = stored if isinstance(stored, dict) else {}
    groups = {EVERYONE: {"id": EVERYONE, "name": EVERYONE_NAME, "description": "", "color": ""}}
    for g in _rows(stored.get("groups")):
        gid = g.get("id")
        if not isinstance(gid, str) or not ID.match(gid):
            continue
        try:
            description = _description(g.get("description"))
        except GroupError:
            description = ""
        try:
            color = _color(g.get("color"))
        except GroupError:
            color = ""
        if gid == EVERYONE:
            groups[EVERYONE].update(description=description, color=color)
            continue
        if gid in groups or len(groups) >= GROUPS_MOST:
            continue
        try:
            name = _group_name(g.get("name"))
        except GroupError:
            continue
        if any(r["name"].casefold() == name.casefold() for r in groups.values()):
            continue
        groups[gid] = {"id": gid, "name": name, "description": description, "color": color}

    kept = {r.get("id"): r for r in _rows(stored.get("roles"))}
    roles = {}
    for rid, name in BUILT_IN:
        may_ = (kept.get(rid) or {}).get("may")
        roles[rid] = {"id": rid, "name": name, "builtin": True,
                      "may": {p: may_[p] if isinstance(may_, dict) and isinstance(may_.get(p), bool) else True for p in PERMISSIONS}}
    for r in _rows(stored.get("roles")):
        rid = r.get("id")
        if not isinstance(rid, str) or not ID.match(rid) or rid in roles or len(roles) >= ROLES_MOST:
            continue
        try:
            name = _role_name(r.get("name"))
        except GroupError:
            continue
        if any(x["name"].casefold() == name.casefold() for x in roles.values()):
            continue
        may_ = r.get("may") if isinstance(r.get("may"), dict) else {}
        roles[rid] = {"id": rid, "name": name, "builtin": False, "may": {p: may_.get(p) is True for p in PERMISSIONS}}

    members, n = {}, 0
    for m in _rows(stored.get("members")):
        if n >= MEMBERS_MOST:
            break
        try:
            ident = clean_identity(m.get("identity"))
        except GroupError:
            continue
        gid, mine = m.get("group"), members.get(ident, {})
        if gid not in groups or gid in mine or len(mine) >= PER_IDENTITY_MOST:
            continue
        mine[gid] = {"direction": m.get("direction") if m.get("direction") in DIRECTIONS else "both",
                     "role": m.get("role") if m.get("role") in roles else TEAM_MEMBER}
        members[ident] = mine
        n += 1

    own = []
    for gid in stored.get("own") if isinstance(stored.get("own"), list) else ():
        if gid in groups and gid not in own:
            own.append(gid)
    unlisted = stored.get("unlisted")
    return {"groups": groups, "roles": roles, "members": members, "unlisted": unlisted if isinstance(unlisted, bool) else True, "own": own or [EVERYONE]}


def _dump(state):
    """The settings as they are handed to save(): plain JSON."""
    return {"v": 1, "groups": [dict(g) for g in state["groups"].values()],
            "roles": [{"id": r["id"], "name": r["name"], "may": dict(r["may"])} for r in state["roles"].values()],
            "members": [{"identity": ident, "group": gid, "direction": m["direction"], "role": m["role"]} for ident, gs in state["members"].items() for gid, m in gs.items()],
            "unlisted": state["unlisted"], "own": list(state["own"])}


def _copy(state):
    return {"groups": {g: dict(r) for g, r in state["groups"].items()},
            "roles": {r: dict(x, may=dict(x["may"])) for r, x in state["roles"].items()},
            "members": {i: {g: dict(m) for g, m in gs.items()} for i, gs in state["members"].items()},
            "unlisted": state["unlisted"], "own": list(state["own"])}


def _new_id(prefix, taken):
    while True:
        rid = prefix + secrets.token_hex(4)
        if rid not in taken:
            return rid


class Groups:
    """The groups, roles and memberships of this server, and the switch for devices not listed. Thread-safe: the page
    changes them from its request threads while the stream reads Views on its loop.

    load() -> the stored dict or None; save(dict) keeps it (both: the server's settings store); audit(text, detail),
    when given, is told of every change after it is saved. A change that cannot be saved changes nothing."""

    may_reach, recipients, may_send, may, reach_things, in_groups = (staticmethod(f) for f in (may_reach, recipients, may_send, may, reach_things, in_groups))

    def __init__(self, load, save, audit=None):
        self._save, self.audit = save, audit or (lambda text, detail: None)
        self._mu = threading.RLock()
        self._cache, self._listeners = {}, []
        self.version = 1                             # goes up with every change: a View of an older version is out of date
        self._state = _read(load())

    # ---- changes: made on a copy, saved, then taken
    def _change(self, fn):
        with self._mu:
            state = _copy(self._state)
            out, text, detail = fn(state)
            self._save(_dump(state))
            self._state = state
            self.version += 1
            self._cache.clear()
        try:
            self.audit(text, detail)
        except Exception:
            pass
        for fn_ in list(self._listeners):
            try:
                fn_()
            except Exception:
                pass
        return out

    def is_open(self):
        """As at first: nobody is listed and devices not listed are in Everyone, so everyone reaches everyone."""
        with self._mu:
            return not self._state["members"] and bool(self._state["unlisted"])

    def on_change(self, fn):
        """fn() is called after every change (from the thread that made it): the moment to make the Views of the
        connected devices again."""
        self._listeners.append(fn)

    def stale(self, view):
        """Is that View from before the latest change (or missing)?"""
        return view is None or getattr(view, "version", None) != self.version

    @staticmethod
    def _group(state, group_id):
        g = state["groups"].get(group_id) if isinstance(group_id, str) else None
        if g is None:
            raise GroupError("There is no such group.", 404)
        return g

    @staticmethod
    def _role(state, role_id):
        r = state["roles"].get(role_id) if isinstance(role_id, str) else None
        if r is None:
            raise GroupError("There is no such role.", 404)
        return r

    @staticmethod
    def _counts(state):
        groups, roles = dict.fromkeys(state["groups"], 0), dict.fromkeys(state["roles"], 0)
        for gs in state["members"].values():
            for gid, m in gs.items():
                groups[gid] += 1
                roles[m["role"]] += 1
        return groups, roles

    @staticmethod
    def _group_row(g, members):
        return dict(g, builtin=g["id"] == EVERYONE, members=members)

    @staticmethod
    def _role_row(r, members):
        return {"id": r["id"], "name": r["name"], "builtin": r["builtin"], "may": dict(r["may"]), "members": members}

    # ---- groups
    def add_group(self, name, description="", color=""):
        name, description, color = _group_name(name), _description(description), _color(color)

        def do(s):
            if len(s["groups"]) >= GROUPS_MOST:
                raise GroupError("This server holds %d groups at most, Everyone included. Remove one first." % GROUPS_MOST, 409)
            if any(g["name"].casefold() == name.casefold() for g in s["groups"].values()):
                raise GroupError("Another group already has that name.", 409)
            gid = _new_id("g-", s["groups"])
            s["groups"][gid] = {"id": gid, "name": name, "description": description, "color": color}
            return self._group_row(s["groups"][gid], 0), "TAK group added", name
        return self._change(do)

    def edit_group(self, group_id, name=None, description=None, color=None):
        """Change a group's name, description or color (what is None stays). Everyone keeps its name."""
        name = _group_name(name) if name is not None else None
        description = _description(description) if description is not None else None
        color = _color(color) if color is not None else None

        def do(s):
            g = self._group(s, group_id)
            if name is not None and name != g["name"]:
                if g["id"] == EVERYONE:
                    raise GroupError("The group Everyone cannot be renamed.", 409)
                if any(o["name"].casefold() == name.casefold() and o["id"] != g["id"] for o in s["groups"].values()):
                    raise GroupError("Another group already has that name.", 409)
                g["name"] = name
            if description is not None:
                g["description"] = description
            if color is not None:
                g["color"] = color
            return self._group_row(g, self._counts(s)[0][g["id"]]), "TAK group changed", g["name"]
        return self._change(do)

    def remove_group(self, group_id):
        """Remove a group and its memberships. Everyone stays. When the group was the only one picked for MeshFu's own
        events, those go to Everyone again (the default)."""
        def do(s):
            g = self._group(s, group_id)
            if g["id"] == EVERYONE:
                raise GroupError("The group Everyone cannot be removed.", 409)
            del s["groups"][g["id"]]
            gone = 0
            for ident in list(s["members"]):
                if s["members"][ident].pop(g["id"], None) is not None:
                    gone += 1
                    if not s["members"][ident]:
                        del s["members"][ident]
            s["own"] = [x for x in s["own"] if x != g["id"]] or [EVERYONE]
            return {"ok": True, "members": gone}, "TAK group removed", "%s (%d memberships)" % (g["name"], gone)
        return self._change(do)

    def set_unlisted(self, on):
        """The switch "devices not listed are in Everyone": on, a device no membership names is in Everyone both ways
        as a Team Member; off, it hears nothing and reaches no one."""
        on = _flag(on)

        def do(s):
            s["unlisted"] = on
            return {"unlisted": on}, "TAK groups: devices not listed in Everyone", "on" if on else "off"
        return self._change(do)

    def set_own(self, group_ids):
        """The groups MeshFu's own events (mesh nodes, drawings, this server) go to (ids). Everyone by default."""
        if isinstance(group_ids, str):
            group_ids = [group_ids]
        if not isinstance(group_ids, (list, tuple)) or not group_ids:
            raise GroupError("Pick at least one group for MeshFu's own events.")

        def do(s):
            own = []
            for gid in itertools.islice(group_ids, GROUPS_MOST):
                self._group(s, gid)
                if gid not in own:
                    own.append(gid)
            s["own"] = own
            return list(own), "TAK groups: MeshFu's own events", ", ".join(s["groups"][g]["name"] for g in own)
        return self._change(do)

    def own_groups(self):
        """The groups MeshFu's own events go to (ids): hand them to reach_things()."""
        with self._mu:
            return list(self._state["own"])

    # ---- roles
    def add_role(self, name, permissions=None):
        """Make a role. permissions: a dict ({"receive": True, ...}) or a list of the ones that are on; any not given is off."""
        name = _role_name(name)
        may_ = _permissions(permissions, dict.fromkeys(PERMISSIONS, False))

        def do(s):
            if len(s["roles"]) >= ROLES_MOST:
                raise GroupError("This server holds %d roles at most, the eight built-in ones included. Remove one first." % ROLES_MOST, 409)
            if any(r["name"].casefold() == name.casefold() for r in s["roles"].values()):
                raise GroupError("Another role already has that name.", 409)
            rid = _new_id("r-", s["roles"])
            s["roles"][rid] = {"id": rid, "name": name, "builtin": False, "may": may_}
            return self._role_row(s["roles"][rid], 0), "TAK role added", name
        return self._change(do)

    def edit_role(self, role_id, name=None, permissions=None):
        """Change a role's name (not of a built-in one) or permissions (a dict changes those given; a list sets all)."""
        name = _role_name(name) if name is not None else None

        def do(s):
            r = self._role(s, role_id)
            if name is not None and name != r["name"]:
                if r["builtin"]:
                    raise GroupError("The eight built-in roles cannot be renamed.", 409)
                if any(o["name"].casefold() == name.casefold() and o["id"] != r["id"] for o in s["roles"].values()):
                    raise GroupError("Another role already has that name.", 409)
                r["name"] = name
            r["may"] = _permissions(permissions, r["may"])
            return (self._role_row(r, self._counts(s)[1][r["id"]]), "TAK role changed",
                    "%s: %s" % (r["name"], ", ".join(p for p in PERMISSIONS if r["may"][p]) or "no permissions"))
        return self._change(do)

    def remove_role(self, role_id):
        """Remove a role an administrator made. Refused while a member has it."""
        def do(s):
            r = self._role(s, role_id)
            if r["builtin"]:
                raise GroupError("The eight built-in roles cannot be removed.", 409)
            n = self._counts(s)[1][r["id"]]
            if n == 1:
                raise GroupError("One member still has that role. Give that member another role first.", 409)
            if n:
                raise GroupError("%d members still have that role. Give them another role first." % n, 409)
            del s["roles"][r["id"]]
            return {"ok": True}, "TAK role removed", r["name"]
        return self._change(do)

    def custom_roles(self):
        """The roles an administrator made (not among the TAK apps' own eight)."""
        with self._mu:
            return [{"id": r["id"], "name": r["name"], "may": dict(r["may"])} for r in self._state["roles"].values() if not r["builtin"]]

    def role_warning(self, role_id):
        """What to show before giving a role an administrator made: {"text": WARNING, "role": its name} (the page puts
        the name in for {role} after translating the sentence). None for one of the eight built-in roles."""
        with self._mu:
            r = self._role(self._state, role_id)
            return None if r["builtin"] else {"text": WARNING, "role": r["name"]}

    def custom_note(self):
        """The note that stays on the roles list while there are roles of an administrator's own: {"text": NOTE, "n":
        how many} (the page puts n in for {n} after translating the sentence), or None when there are none."""
        with self._mu:
            n = sum(1 for r in self._state["roles"].values() if not r["builtin"])
        return {"text": NOTE, "n": n} if n else None

    # ---- memberships
    def set_member(self, group_id, identity, direction="both", role_id=TEAM_MEMBER, confirm_custom=False):
        """Put an identity in a group (or change its direction and role there). Giving a role an administrator made
        (newly, or in place of another) needs confirm_custom=True; without it nothing changes and the answer is
        {"ok": False, "confirm": role_warning(role_id)}, for the page to ask. Done: {"ok": True, "member": {...}}."""
        ident, direction = clean_identity(identity), _direction(direction)

        def do(s):
            g, r = self._group(s, group_id), self._role(s, role_id)
            mine = s["members"].get(ident, {})
            old = mine.get(g["id"])
            if not r["builtin"] and not confirm_custom and (old is None or old["role"] != r["id"]):
                raise _Ask({"text": WARNING, "role": r["name"]})
            if old is None:
                if sum(len(gs) for gs in s["members"].values()) >= MEMBERS_MOST:
                    raise GroupError("This server holds %d memberships at most. Remove some first." % MEMBERS_MOST, 409)
                if len(mine) >= PER_IDENTITY_MOST:
                    raise GroupError("One identity can be in %d groups at most." % PER_IDENTITY_MOST, 409)
            mine[g["id"]] = {"direction": direction, "role": r["id"]}
            s["members"][ident] = mine
            return ({"ok": True, "member": {"group": g["id"], "identity": ident, "direction": direction, "role": r["id"]}},
                    "TAK group member set", "%s in %s: %s, %s" % (ident, g["name"], direction, r["name"]))
        try:
            return self._change(do)
        except _Ask as ask:
            return {"ok": False, "confirm": ask.args[0]}

    def remove_member(self, group_id, identity):
        ident = clean_identity(identity)

        def do(s):
            g = self._group(s, group_id)
            mine = s["members"].get(ident)
            if not mine or g["id"] not in mine:
                raise GroupError("That identity is not in that group.", 404)
            del mine[g["id"]]
            if not mine:
                del s["members"][ident]
            return {"ok": True}, "TAK group member removed", "%s from %s" % (ident, g["name"])
        return self._change(do)

    # ---- for the stream
    def device_view(self, device):
        """The View of a device (a dict with "cert", "uid", "callsign"; the stream's connection dict will do): the
        groups it is in, with direction, role and permissions. Kept by identity until the next change."""
        keys = tuple(identity_of(device))
        with self._mu:
            view = self._cache.get(keys)
            if view is None:
                if len(self._cache) >= CACHE_MOST:
                    self._cache.clear()
                view = self._cache[keys] = _make_view(self._state, keys, self.version)
            return view

    def role_of(self, device):
        """The role to write into a device's package and Provisioner sheet (atakRoleType) and to show in the device
        list: {"id", "name", "builtin"}, or None for a device in no group. In several groups: the role in the first of
        them as listed, Everyone last."""
        view = self.device_view(device)
        gids = [g for g in view["groups"] if g != EVERYONE] or list(view["groups"])
        if not gids:
            return None
        with self._mu:
            r = self._state["roles"].get(view["groups"][gids[0]]["role"]) or self._state["roles"][TEAM_MEMBER]
            return {"id": r["id"], "name": r["name"], "builtin": r["builtin"]}

    # ---- for the page
    def view(self):
        """Everything the "Groups and roles" card shows: groups and roles with member counts, every membership, the
        switch for devices not listed, the groups for MeshFu's own events, the permissions and the limits, and the
        standing notes."""
        with self._mu:
            s = self._state
            gcount, rcount = self._counts(s)
            return {"groups": [self._group_row(g, gcount[gid]) for gid, g in s["groups"].items()],
                    "roles": [self._role_row(r, rcount[rid]) for rid, r in s["roles"].items()],
                    "members": [{"group": gid, "identity": ident, "kind": ident.split(":", 1)[0], "direction": m["direction"], "role": m["role"]}
                                for ident, gs in s["members"].items() for gid, m in gs.items()],
                    "unlisted": s["unlisted"], "own": list(s["own"]), "permissions": list(PERMISSIONS), "directions": list(DIRECTIONS),
                    "limits": {"groups": GROUPS_MOST, "roles": ROLES_MOST, "members": MEMBERS_MOST, "groups_per_identity": PER_IDENTITY_MOST,
                               "group_name": GROUP_NAME_MOST, "role_name": ROLE_NAME_MOST, "description": DESCRIPTION_MOST},
                    "note": self.custom_note(), "identity_note": IDENTITY_NOTE}
