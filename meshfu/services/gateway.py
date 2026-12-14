"""The email and SMS gateway: reaching a contact who is not on a LoRa radio right now, and their answer back onto the mesh.

Off until an administrator switches it on (Settings, Gateway), and it needs an SMS radio (the SMS plugin, a cellular
modem) or an email radio (the Email plugin, an ordinary mailbox) to go through. Each contact is allowed separately:

- sms / email: this contact may be reached that way through the gateway, and what they send that way may be passed
  onto the mesh;
- send: this contact's own mesh nodes may use the gateway to reach other contacts;
- limit: how many of this contact's messages a hour may be passed onto the mesh (the rest are kept in their SMS or
  email conversation only), so the gateway cannot flood a radio channel.

From the mesh, a direct message to one of this server's radios starting with @ and a contact's name goes out:
    @Mom running late, home by six
The contact is reached by SMS if allowed and an SMS radio is connected, else by email; the sender gets a short
"Sent to Mom by SMS." (or why not) back. For a day after, what Mom answers by SMS or email comes back to that node.
What an allowed contact sends with no such exchange open goes to the gateway's channel, if one is chosen (a private
channel only), and otherwise stays in their SMS or email conversation.

Every message the gateway sends carries the mark "gateway" (shown in the conversation), and is sent as automatic, so
the radios' own limits for automatic messages apply too. Nothing is sent while MeshFu is dark. SMS and email leave
the mesh: they cross the phone network or the internet and are not end-to-end encrypted.
"""
import asyncio, json, re, time
from collections import deque

from ..drivers.base import RadioError
from . import contacts as C

OFF_MESH = ("sms", "email")
WAY_WORD = {"sms": "SMS", "email": "email"}
THREAD_S = 24 * 3600
DEFAULT_LIMIT = 6
COMMAND = re.compile(r"^@(\S.*)$", re.S)
LIMITS = (1, 60)


def allowance(person):
    """A contact's gateway allowance: {sms, email, send, limit}; nothing allowed unless set."""
    raw = person.get("gateway") if person else None
    try:
        g = json.loads(raw) if isinstance(raw, str) else (raw or {})
    except ValueError:
        g = {}
    limit = g.get("limit")
    limit = int(limit) if isinstance(limit, (int, float)) and LIMITS[0] <= limit <= LIMITS[1] else DEFAULT_LIMIT
    return {"sms": bool(g.get("sms")), "email": bool(g.get("email")), "send": bool(g.get("send")), "limit": limit}


def clean_allowance(body):
    g = allowance({"gateway": body if isinstance(body, dict) else {}})
    if isinstance(body, dict) and "limit" in body and not (isinstance(body["limit"], (int, float)) and LIMITS[0] <= body["limit"] <= LIMITS[1]):
        raise ValueError("The limit is %d to %d messages an hour." % LIMITS)
    return g


def clip(text, limit):
    raw = text.encode("utf-8")
    if len(raw) <= limit:
        return text
    return raw[:max(0, limit - 3)].decode("utf-8", "ignore") + "…"


class Gateway:
    def __init__(self, store, radios):
        self.store, self.radios = store, radios
        self.log = deque(maxlen=100)
        self.sent_on = {}                        # person id -> times their messages were passed onto the mesh (the last hour)
        self._tasks = set()
        radios.hub.listeners.append(self._on_event)

    # ---- settings
    def settings(self):
        s = self.store.pref("gateway") or {}
        inbox = s.get("inbox") if isinstance(s.get("inbox"), dict) else None
        return {"on": bool(s.get("on")), "inbox": inbox, "confirm": s.get("confirm", True) is not False}

    def configure(self, on=None, inbox=False, confirm=None):
        s = self.settings()
        if on is not None:
            s["on"] = bool(on)
        if confirm is not None:
            s["confirm"] = bool(confirm)
        if inbox is not False:
            if inbox:
                rid, index = str(inbox.get("radio") or ""), inbox.get("channel")
                ch = next((c for c in self.radios.channels(rid) if c["index"] == index), None) if rid else None
                if ch is None:
                    raise RadioError("No channel in that slot on that radio.")
                if not ch.get("private"):
                    raise RadioError("\"%s\" is an open channel. The gateway only uses a private channel." % (ch.get("name") or "channel %s" % index))
                s["inbox"] = {"radio": rid, "channel": index, "fp": ch.get("fp")}
            else:
                s["inbox"] = None
        self.store.set_pref("gateway", s)
        return self.settings()

    def threads(self):
        return self.store.pref("gateway_threads") or {}

    def _note(self, direction, who, to, way, result):
        self.log.appendleft({"t": time.time(), "direction": direction, "from": who, "to": to, "way": way, "result": result})

    def view(self):
        kinds = {r["protocol"] for r in self.store.radios()}
        return {"settings": self.settings(), "log": list(self.log), "ways": {k: k in kinds for k in OFF_MESH}}

    # ---- who is who
    def _person_of_node(self, radio_id, node_id):
        n = self.store.node(radio_id, node_id) if node_id else None
        return self.store.person(n["person_id"]) if n and n.get("person_id") else None

    def _person_of_address(self, protocol, address):
        a = str(address or "").strip()
        for p in self.store.people():
            if protocol == "sms" and any(C.phone_key(ph["number"]) == C.phone_key(a) for ph in p.get("phones") or []):
                return p
            if protocol == "email" and a.lower() in [e.lower() for e in p.get("emails") or []]:
                return p
        return None

    def _named(self, words):
        """The contact a command names, and the rest of its words: the longest name that starts it (case and a trailing
        colon or comma aside). Returns (person, text) or (None, reason)."""
        low = words.lower()
        best = None
        for p in self.store.people():
            name = (p.get("name") or "").strip()
            if not name:
                continue
            n = name.lower()
            if low == n or low.startswith(n + " ") or low.startswith(n + ":") or low.startswith(n + ","):
                if best is None or len(n) > len(best["name"]):
                    best = p
        if best is not None:
            rest = words[len(best["name"]):].lstrip(" :,").strip()
            return (best, rest) if rest else (None, "Nothing to send to %s." % best["name"])
        said = words.split()[0] if words.split() else ""
        first = said.lower()
        many = [p["name"] for p in self.store.people() if (p.get("name") or "").lower().startswith(first)] if first else []
        if len(many) == 1:
            p = next(x for x in self.store.people() if x["name"] == many[0])
            rest = words.split(None, 1)[1].strip() if len(words.split(None, 1)) > 1 else ""
            return (p, rest) if rest else (None, "Nothing to send to %s." % p["name"])
        if many:
            return None, "More than one contact matches %s: %s. Use more of the name." % (said, ", ".join(sorted(many)[:4]))
        return None, "No contact is called %s." % said

    def _way(self, person):
        """The way out to a contact: SMS first, then email, each only if allowed and a radio of that kind is connected."""
        g = allowance(person)
        prefer = person.get("prefer")                     # a dict from store.people(), a JSON string from older callers
        if isinstance(prefer, str):
            try:
                prefer = json.loads(prefer or "null")
            except ValueError:
                prefer = None
        prefer = prefer if isinstance(prefer, dict) else {}
        order = ["email", "sms"] if prefer.get("email") else ["sms", "email"]
        for kind in order:
            if not g[kind]:
                continue
            for r in self.store.radios():
                p = self.radios.proc(r["id"]) if r["protocol"] == kind else None
                if p is None or (p.status or {}).get("state") != "connected":
                    continue
                if kind == "sms" and person.get("phones"):
                    phones = sorted(person["phones"], key=lambda ph: (ph.get("number") != prefer.get("phone"), ph.get("label") != "mobile"))
                    return kind, r["id"], phones[0]["number"]
                if kind == "email" and person.get("emails"):
                    mail = prefer.get("email") if prefer.get("email") in person["emails"] else person["emails"][0]
                    return kind, r["id"], mail
        return None

    # ---- messages
    def _on_event(self, radio_id, kind, m):
        if kind != "message" or not m or m.get("direction") != "rx" or not self.settings()["on"] or self.radios.is_dark():
            return
        if str(m.get("relay") or "").startswith("gateway"):
            return
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return
        t = loop.create_task(self.handle(radio_id, m))
        self._tasks.add(t)
        t.add_done_callback(self._tasks.discard)

    async def handle(self, radio_id, m):
        r = self.store.radio(radio_id) or {}
        text = (m.get("text") or "").strip()
        if not text or m.get("emoji"):
            return None
        if r.get("protocol") in OFF_MESH:
            return await self.from_outside(radio_id, r["protocol"], m)
        if m.get("peer") and COMMAND.match(text):
            return await self.from_mesh(radio_id, m, COMMAND.match(text).group(1).strip())
        return None

    async def _answer(self, radio_id, node_id, text):
        try:
            await self.radios.send_text(radio_id, clip(text, self.radios.text_room(radio_id, 140)), peer=node_id, relay="gateway", automatic=True)
        except (RadioError, AttributeError):
            pass

    async def from_mesh(self, radio_id, m, words):
        sender = self._person_of_node(radio_id, m.get("from_id"))
        who = (sender or {}).get("name") or m.get("from_name") or m.get("from_id")
        if not sender or not allowance(sender)["send"]:
            self._note("out", who, "", "", "not allowed: this node is not a contact allowed to use the gateway")
            await self._answer(radio_id, m["from_id"], "The gateway here is not open to you.")
            return None
        person, rest = self._named(words)
        if person is None:
            self._note("out", who, "", "", rest)
            await self._answer(radio_id, m["from_id"], rest)
            return None
        way = self._way(person)
        if way is None:
            reason = "%s cannot be reached through the gateway now." % person["name"]
            self._note("out", who, person["name"], "", reason)
            await self._answer(radio_id, m["from_id"], reason)
            return None
        kind, way_radio, address = way
        try:
            sent = await self.radios.send_text(way_radio, "%s (from the mesh): %s" % (who, rest), peer=address, relay="gateway|%s|%s" % (radio_id, m["from_id"]), automatic=True)
        except RadioError as e:
            self._note("out", who, person["name"], WAY_WORD[kind], "not sent: %s" % e)
            await self._answer(radio_id, m["from_id"], "Not sent to %s: %s" % (person["name"], e))
            return None
        threads = self.threads()
        threads[str(person["id"])] = {"radio": radio_id, "node": m["from_id"], "t": time.time()}
        self.store.set_pref("gateway_threads", {k: v for k, v in threads.items() if time.time() - v["t"] < THREAD_S})
        self._note("out", who, person["name"], WAY_WORD[kind], "sent")
        if self.settings()["confirm"]:
            await self._answer(radio_id, m["from_id"], "Sent to %s by %s." % (person["name"], WAY_WORD[kind]))
        return sent

    def _within_limit(self, person):
        now = time.time()
        times = [t for t in self.sent_on.get(person["id"], []) if now - t < 3600]
        ok = len(times) < allowance(person)["limit"]
        if ok:
            times.append(now)
        self.sent_on[person["id"]] = times
        return ok

    async def from_outside(self, radio_id, kind, m):
        person = self._person_of_address(kind, m.get("from_id"))
        if person is None or not allowance(person)[kind]:
            return None                               # stays in its SMS or email conversation
        thread = self.threads().get(str(person["id"]))
        if thread and time.time() - thread["t"] < THREAD_S:
            target = {"radio": thread["radio"], "peer": thread["node"], "channel": 0}
        else:
            inbox = self.settings()["inbox"]
            if not inbox:
                return None
            ch = next((c for c in self.radios.channels(inbox["radio"]) if c["index"] == inbox["channel"]), None)
            if ch is None or not ch.get("private") or (inbox.get("fp") and ch.get("fp") != inbox["fp"]):
                self._note("in", person["name"], "", WAY_WORD[kind], "not passed on: the gateway's channel is gone or no longer private")
                return None
            target = {"radio": inbox["radio"], "peer": None, "channel": inbox["channel"]}
        if not self._within_limit(person):
            self._note("in", person["name"], "", WAY_WORD[kind], "not passed on: over %d an hour" % allowance(person)["limit"])
            return None
        p = self.radios.proc(target["radio"])
        if p is None:
            return None
        line = clip("%s (%s): %s" % (person["name"], WAY_WORD[kind], m["text"].strip()), self.radios.text_room(target["radio"], 140))
        try:
            sent = await self.radios.send_text(target["radio"], line, channel=target["channel"], peer=target["peer"], relay="gateway|%s|%s" % (radio_id, m.get("from_id")), automatic=True)
        except RadioError as e:
            self._note("in", person["name"], target["peer"] or "channel", WAY_WORD[kind], "not passed on: %s" % e)
            return None
        self._note("in", person["name"], target["peer"] or "channel %s" % target["channel"], WAY_WORD[kind], "passed onto the mesh")
        return sent
