"""The uplink: what passes between SifuTAK, the TAK server in MeshFu (services/tak.py), and an outside TAK server that
MeshFu is connected to at the same time (the relay). Both run at once and an administrator gates what passes, each
way, for each kind of event and for groups of devices (decided 2026-12-13; before that, connecting to an outside
server paused SifuTAK).

  kinds   what an event is, read from its head (tak_route.read_any) as the TAK apps and the official server read it
          (the reading is recorded in the project's research notes on the TAK stream, with file and line):
            positions  a device's own report: a contact with a callsign and an endpoint (the official server's own
                       test for one), under the uid of the device that sent it
            markers    what devices place and draw: points (a-..., b-m-p-...), routes (b-m-r), drawings (u-d-...),
                       range and bearing lines and circles (u-rb-..., u-r-b-...), casualty evacuation requests
                       (b-r-f-h-c); not a device's own report
            chat       a line in the room for everyone: type b-t-f, conversation "All Chat Rooms", no addressees
            private    every other chat event: a line to one contact, to a group or a team, the "delivered" and
                       "read" receipts, a delivery failure. Never passes: it was written for particular people
            alerts     an emergency (b-a-...) and its cancel
            files      a file offer (b-f-t-...). Never passes in this version: the offer is a link to the server that
                       holds the file, where devices on the other server cannot fetch it, and files are not copied
                       from one server to the other
            control    the connection's own events (t-x-..., t-b...): ping and answer, protocol negotiation, the
                       notice that a device left, deletions. Never passes: each server answers or drops them, and a
                       device that is shown another server's protocol offer stops sending and reconnects
            other      anything else, such as links to pictures or video, or a report under another device's uid.
                       Never passes
  gates   up, from devices here to the outside server: positions, markers, chat and alerts, each on or off, and only
          from devices that send (out) to one of the groups chosen; plugins (what plugins show) and mesh (MeshFu's own
          mesh nodes, drawings and this server itself). Down, from the outside server to devices here: positions,
          markers, chat and alerts, each on or off, delivered to the members of one group, or to nobody. At first
          only mesh is on, which is what the relay did before. An event addressed to particular devices passes
          neither way; an event a device sends under one of MeshFu's own uids (meshfu-...) does not go up as the
          device's: MeshFu's own events and plugins' things go by their own gates.
  echo    an event that went up is known again if the outside server sends it back, and is not taken a second time;
          an event that came down is never sent back up. An event is known by its uid, its type and its time or its
          start, to the second (a server may write its own time on what it passes on, as the official one does; the
          start stays). Each is remembered for two minutes, at most 5000 each way.
Plain values and no network, so that it can be tested by itself. Groups are plain values here: the group ids an
administrator chose, and for each event the ids of the groups its sender sends that kind of event to.
"""
import calendar, copy, threading, time
from collections import OrderedDict

from . import tak_route as R

GROUP_EVERYONE = "everyone"                      # the group every device is in, both ways, until an administrator changes that
ROOM = "All Chat Rooms"                          # the chat room for everyone
SHARED = ("positions", "markers", "chat", "alerts")                         # the kinds of devices' events a gate can open, each way
KINDS = ("positions", "markers", "chat", "private", "alerts", "files", "control", "other")   # every kind classify() gives
NEVER = ("private", "files", "control", "other")                            # the kinds that pass neither way, whatever is on
MARKERS = ("a-", "b-m-", "u-d-", "u-rb-", "u-r-b-", "b-r-f-h-c")
SWITCHES = {"up": SHARED + ("plugins", "mesh"), "down": SHARED}
GROUPS_MOST, GROUP_ID_MOST = 256, 64
ECHO_S, ECHO_MOST = 120, 5000
DEFAULTS = {"up": {"positions": False, "markers": False, "chat": False, "alerts": False, "plugins": False, "mesh": True, "groups": [GROUP_EVERYONE]},
            "down": {"positions": False, "markers": False, "chat": False, "alerts": False, "group": GROUP_EVERYONE}}

# every sentence a person can see, whole, with {0} for a value (the page's translations go by these)
T = {
    "up_nothing": "Nothing goes up to the outside server.",
    "up_positions": "Up: the positions of devices here.",
    "up_markers": "Up: the markers and drawings of devices here.",
    "up_chat": "Up: chat lines for everyone, never private ones.",
    "up_alerts": "Up: alerts and their cancels.",
    "up_group": "These go up only from devices that send to the group {0}.",
    "up_groups": "These go up only from devices that send to one of the groups {0}.",
    "up_no_group": "No group is chosen, so nothing from devices here goes up.",
    "up_mesh": "Up: MeshFu's own mesh nodes, drawings and this server.",
    "up_plugins": "Up: what plugins show.",
    "down_nothing": "Nothing comes down from the outside server.",
    "down_no_group": "Nothing comes down: no group is chosen to receive it.",
    "down_positions": "Down: the positions of the outside server's devices.",
    "down_markers": "Down: the markers and drawings shared there.",
    "down_chat": "Down: chat lines for everyone.",
    "down_alerts": "Down: alerts and their cancels.",
    "down_group": "What comes down goes to the members of the group {0}.",
    "never": "Control events, file offers and private chat never pass either way.",
    "form": "The uplink settings were not sent in the expected form.",
    "form_up": "The settings for what goes up were not sent in the expected form.",
    "form_down": "The settings for what comes down were not sent in the expected form.",
    "no_part": "There is no uplink setting called \"{0}\".",
    "no_up": "There is no setting called \"{0}\" for what goes up.",
    "no_down": "There is no setting called \"{0}\" for what comes down.",
    "switch_up": "The setting \"{0}\" for what goes up must be on or off.",
    "switch_down": "The setting \"{0}\" for what comes down must be on or off.",
    "groups_form": "The groups for what goes up must be a list.",
    "groups_most": "At most {0} groups can be chosen.",
    "group_form": "One of the chosen groups was not sent in the expected form.",
    "group_gone": "One of the chosen groups no longer exists. Reload the page and choose again.",
}


def say(key, *values):
    return T[key].format(*values)


# ---- what an event is
def _directed(head):
    """Is the event addressed to particular devices? (An addressee list that holds "All Streaming" means everyone.)"""
    return bool(head.get("to")) and R.directed(head)


def _conversation(head):
    ev = head.get("ev")
    chat = ev.find("detail/__chat") if ev is not None else None
    return chat.get("id") if chat is not None else None


def classify(head, sender_uid=None):
    """The kind of an event (one of KINDS), from its head as tak_route.read_any() gives it. sender_uid: the uid of the
    device that sent it, when known (an event from a device here): a report under another uid is not its position."""
    kind = str((head or {}).get("type") or "")
    if not kind:
        return "other"
    if kind in R.CONTROL or kind == "t-b" or kind.startswith(("t-x-", "t-b-")):
        return "control"
    ev = head.get("ev")
    if kind.startswith("b-f-t") or (ev is not None and ev.find("detail/fileshare") is not None):
        return "files"
    if kind == R.CHAT or kind.startswith(R.CHAT + "-"):
        # for everyone only when a TAK app would file it under the room for everyone and nobody is named: a line to
        # one contact keeps the conversation with that contact even after a server took its addressees out
        return "chat" if kind == R.CHAT and not _directed(head) and _conversation(head) == ROOM else "private"
    if kind == "b-a" or kind.startswith("b-a-"):
        return "alerts"
    contact = head.get("contact") or {}
    if contact.get("callsign") and contact.get("endpoint") is not None:
        return "other" if sender_uid and sender_uid != head.get("uid") else "positions"
    if kind.startswith(MARKERS):
        return "markers"
    return "other"


# ---- the settings
def defaults():
    """The gates as they are at first: only MeshFu's own events go up, which is what the relay did before."""
    return copy.deepcopy(DEFAULTS)


def _group_id(value):
    return isinstance(value, str) and 0 < len(value) <= GROUP_ID_MOST and value.isprintable() and value == value.strip()


def _unique(values):
    out = []
    for v in values:
        if v not in out:
            out.append(v)
    return out


def _normal(conf):
    """A stored conf as the gates use it: every setting there, unknown ones dropped, and one that is not right read as
    its default (a conf saved by another version must not stop the server). A group that cannot be read is no group."""
    conf = conf if isinstance(conf, dict) else {}
    out = defaults()
    for part in ("up", "down"):
        given = conf.get(part) if isinstance(conf.get(part), dict) else {}
        for key in SWITCHES[part]:
            if isinstance(given.get(key), bool):
                out[part][key] = given[key]
        if part == "up" and isinstance(given.get("groups"), list):
            out["up"]["groups"] = _unique(g for g in given["groups"] if _group_id(g))[:GROUPS_MOST]
        if part == "down" and "group" in given:
            out["down"]["group"] = given["group"] if _group_id(given["group"]) else None
    return out


def _shown(key):
    return " ".join(str(key).split())[:40]


def describe(conf, names=None):
    """What passes each way, as a short list of whole sentences for the page. names: {group id: its name}."""
    c = _normal(conf)
    names = {GROUP_EVERYONE: "Everyone", **dict(names or {})}
    named = lambda ids: ", ".join(str(names.get(g) or g) for g in ids)
    up, down, out = c["up"], c["down"], []
    kinds = [k for k in SHARED if up[k]]
    if not kinds and not up["mesh"] and not up["plugins"]:
        out.append(say("up_nothing"))
    out += [say("up_" + k) for k in kinds]
    if kinds:
        groups = up["groups"]
        out.append(say("up_no_group") if not groups else say("up_group", named(groups)) if len(groups) == 1 else say("up_groups", named(groups)))
    if up["mesh"]:
        out.append(say("up_mesh"))
    if up["plugins"]:
        out.append(say("up_plugins"))
    kinds = [k for k in SHARED if down[k]]
    if not kinds:
        out.append(say("down_nothing"))
    elif not down["group"]:
        out.append(say("down_no_group"))
    else:
        out += [say("down_" + k) for k in kinds]
        out.append(say("down_group", named([down["group"]])))
    out.append(say("never"))
    return out


# ---- what went up and what came down
def _second(text):
    try:
        return calendar.timegm(time.strptime(str(text).split(".")[0].rstrip("Z"), "%Y-%m-%dT%H:%M:%S"))
    except (TypeError, ValueError):
        return None


def _keys(head):
    """What an event is known by: (uid, type, second) for its time and for its start. head: from read_any, or the
    event itself (bytes)."""
    if isinstance(head, (bytes, bytearray)):
        head = R.read_any(bytes(head))
    if not head or not head.get("uid") or not head.get("type"):
        return ()
    ev = head.get("ev")
    seconds = {_second(ev.get(k) if ev is not None else head.get(k)) for k in ("time", "start")}
    return tuple((head["uid"], head["type"], s) for s in seconds)


class Echo:
    """What went up and what came down, for a while, so that nothing goes round: an event that went up and that the
    outside server sends back is not taken again, and an event that came down is not sent back up.
    seconds: how long each is remembered after it was last seen; most: how many are remembered each way at most (the
    oldest are forgotten first). Safe to use from more than one thread."""

    def __init__(self, seconds=ECHO_S, most=ECHO_MOST):
        self.seconds, self.most = seconds, most
        self._up, self._down, self._mu = OrderedDict(), OrderedDict(), threading.Lock()

    def _seen(self, rows, keys, now):
        return any(k in rows and now - rows[k] < self.seconds for k in keys)

    def _note(self, rows, keys, now):
        for k in keys:
            rows.pop(k, None)
            rows[k] = now
        while rows:
            first, when = next(iter(rows.items()))
            if len(rows) <= self.most and now - when < self.seconds:
                break
            del rows[first]

    def up(self, head, now=None):
        """An event is about to go up: False when it came down (it is not sent back), else True, and it is noted as
        gone up. head: from read_any, or the event itself (bytes)."""
        keys = _keys(head)
        if not keys:
            return False
        now = time.time() if now is None else now
        with self._mu:
            if self._seen(self._down, keys, now):
                return False
            self._note(self._up, keys, now)
        return True

    def down(self, head, now=None):
        """An event came down: False when it is one that went up (the outside server sent it back), else True, and it
        is noted as come down. An echo is not noted: it must not hold back what goes up next."""
        keys = _keys(head)
        if not keys:
            return False
        now = time.time() if now is None else now
        with self._mu:
            if self._seen(self._up, keys, now):
                return False
            self._note(self._down, keys, now)
        return True

    def went_up(self, head, now=None):
        """Is this an event that went up a short while ago? (Nothing is noted.)"""
        keys, now = _keys(head), time.time() if now is None else now
        with self._mu:
            return bool(keys) and self._seen(self._up, keys, now)

    def came_down(self, head, now=None):
        """Is this an event that came down a short while ago? (Nothing is noted.)"""
        keys, now = _keys(head), time.time() if now is None else now
        with self._mu:
            return bool(keys) and self._seen(self._down, keys, now)

    def counts(self):
        """How many are remembered now: (went up, came down)."""
        with self._mu:
            return len(self._up), len(self._down)

    def clear(self):
        with self._mu:
            self._up.clear()
            self._down.clear()


# ---- the gates
class Gates:
    """The uplink's gates as an administrator set them (conf: as stored; see DEFAULTS), and the Echo that keeps events
    from going round. Change the settings with gates.conf = gates.clean(body): the Echo is kept."""

    def __init__(self, conf=None, echo=None):
        self._conf = _normal(conf)
        self.echo = Echo() if echo is None else echo

    @property
    def conf(self):
        return copy.deepcopy(self._conf)

    @conf.setter
    def conf(self, value):
        self._conf = _normal(value)

    def clean(self, body, known=None):
        """The settings with what the page sent put in, checked: {"up": {...}, "down": {...}}, either part or any of its
        settings alone. known: the ids of the groups there are, when the caller has them. Returns the whole conf, and
        changes nothing here; raises ValueError with a sentence for the person when something is not right."""
        if not isinstance(body, dict):
            raise ValueError(say("form"))
        out = copy.deepcopy(self._conf)
        for part, given in body.items():
            if part not in SWITCHES:
                raise ValueError(say("no_part", _shown(part)))
            if not isinstance(given, dict):
                raise ValueError(say("form_" + part))
            for key, value in given.items():
                if part == "up" and key == "groups":
                    out["up"]["groups"] = self._groups(value, known)
                elif part == "down" and key == "group":
                    out["down"]["group"] = None if value in (None, "") else self._groups([value], known)[0]
                elif key in SWITCHES[part]:
                    if not isinstance(value, bool):
                        raise ValueError(say("switch_" + part, _shown(key)))
                    out[part][key] = value
                else:
                    raise ValueError(say("no_" + part, _shown(key)))
        return out

    @staticmethod
    def _groups(value, known):
        if not isinstance(value, list):
            raise ValueError(say("groups_form"))
        if any(not _group_id(g) for g in value):
            raise ValueError(say("group_form"))
        value = _unique(value)
        if len(value) > GROUPS_MOST:
            raise ValueError(say("groups_most", GROUPS_MOST))
        if known is not None and any(g not in known for g in value):
            raise ValueError(say("group_gone"))
        return value

    def drop_group(self, group_id):
        """The settings without a group that was removed: it is no longer chosen for what goes up, and when it was the
        group what comes down goes to, nothing comes down until another is chosen. Returns the whole conf."""
        out = copy.deepcopy(self._conf)
        out["up"]["groups"] = [g for g in out["up"]["groups"] if g != group_id]
        if out["down"]["group"] == group_id:
            out["down"]["group"] = None
        return out

    def up(self, head, sender_out_groups, sender_uid=None, now=None):
        """May an event from a device here go up? Its kind's gate must be on and its sender must send that kind to one
        of the groups chosen (sender_out_groups: the ids of the groups where it is a member with out and its role
        allows that kind). Never control, files, private chat or anything else not shared, never an event addressed
        to particular devices, never one under MeshFu's own uids (those go by their own gates), never an event that
        came down. When True, the event is noted as gone up. sender_uid: the uid of the device that sent it."""
        if not head or str(head.get("uid") or "").startswith("meshfu-") or _directed(head):
            return False
        kind = classify(head, sender_uid)
        if kind not in SHARED or not self._conf["up"][kind]:
            return False
        if set(sender_out_groups or ()).isdisjoint(self._conf["up"]["groups"]):
            return False
        return self.echo.up(head, now)

    def down(self, head, now=None):
        """May an event from the outside server come in to devices here? None when it may not (an echo of what went up,
        a kind that is off or never passes, an event addressed to particular devices, no group chosen), else the id of
        the group whose members (with in) it is delivered to. Every event that is not an echo is noted as come down,
        delivered or not, so that it is never sent back up."""
        if not head or not self.echo.down(head, now) or _directed(head):
            return None
        kind, d = classify(head), self._conf["down"]
        if kind not in SHARED or not d[kind] or not d["group"]:
            return None
        return d["group"]

    def _reaches(self, groups):
        """Something meant for those groups (empty or None: Everyone) may go up: what is for Everyone goes by its own
        gate alone; what is for particular groups only when one of them is chosen."""
        if isinstance(groups, str):
            groups = (groups,)
        groups = set(groups or ())
        return not groups or GROUP_EVERYONE in groups or not groups.isdisjoint(self._conf["up"]["groups"])

    def up_things(self, plugin_id, groups=None):
        """May what that plugin shows (its things and its lines for everyone) go up? groups: the groups the thing is
        shown to (None: Everyone)."""
        return bool(plugin_id) and self._conf["up"]["plugins"] and self._reaches(groups)

    def up_mesh(self, groups=None):
        """May MeshFu's own events (its mesh nodes, the drawings made here, this server itself and what it says in the
        room for everyone) go up? groups: the groups they are shown to, when an administrator picked some."""
        return self._conf["up"]["mesh"] and self._reaches(groups)
