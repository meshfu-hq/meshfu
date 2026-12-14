"""What every part of the server uses to reach a radio: sending (through the airtime gate), and the channel lists.

Channel lists with keys live in memory only, as last read from each radio. A copy without keys is kept in the
database, so names are known while a radio is disconnected."""
import asyncio, logging, time
from collections import deque

from ..drivers.base import RadioError

log = logging.getLogger("meshfu.radios")

KEY_WAIT_S = 15 * 60                # how long a direct message waits for the other node's key before it is given up
KEY_ASK_EVERY_S = 12 * 3600         # MeshFu asks a node for its key once in this time by itself. A node on current firmware answers
                                    # one asker's request once in 12 hours, and a request it ignores starts that time over
                                    # (firmware source, NodeInfoModule): asking again sooner only puts the answer off
KEY_ASK_PRESSED_S = 15 * 60         # "Request again", pressed by a person, asks once more after this: the first request may not have arrived
KEY_COLLECT_EVERY_S = 5 * 60        # getting keys ahead of time: one node at most per radio in this time...
KEY_COLLECT_NODE_S = 24 * 3600      # ...each node at most once in this time...
KEY_COLLECT_HEARD_S = 2 * 3600      # ...and only nodes heard within this time
KEY_MODES = ("off", "contacts", "direct")
KEYS_OVER_MQTT = {"meshtastic": ("meshtastic-mqtt",), "demo": ("demo",)}    # the kinds of MQTT connection whose keys a radio of a kind can use
WAITING = "waiting: its key"        # the ack of a direct message kept back until the other node's key arrives
NO_KEY = "failed: KEY_NOT_RECEIVED"
WORD_WITHIN_S = 5 * 60              # a radio that reports on every text does so within a minute or two; after this none is expected
NO_WORD = "failed: NO_WORD"         # the radio took the message and never said what became of it


class Gate:
    """Airtime is scarce. Programs (bridges, schedules, gateways) may send only so many messages a minute on one
    radio; what a person types is counted but never refused."""

    def __init__(self, per_minute=20):
        self.per_minute, self._sent = per_minute, {}

    def ok(self, radio_id, automatic):
        now = time.time()
        times = self._sent.setdefault(radio_id, deque())
        while times and now - times[0] > 60:
            times.popleft()
        if automatic and len(times) >= self.per_minute:
            return False
        times.append(now)
        return True


class Radios:
    def __init__(self, store, host, hub, gate=None):
        self.store, self.host, self.hub, self.gate = store, host, hub, gate or Gate()
        self.on_channels = []           # fn(radio_id, rows with keys), called whenever a list is read
        self.is_dark = lambda: False    # set by the server: while dark, nothing is sent
        self.blocked = lambda radio_id, node_id: False     # set by the server: a blocked node's messages are not kept
        self.identify = lambda radio_id, text: text         # set by the server: a call sign added for station identification
        self.licensed = lambda radio_id: False              # set by the server: identification on (a radio under a license sends only then)
        self.retry_after = 15           # seconds before a direct message refused for an unknown key is sent again
        self._retried = set()
        self.key_wait = KEY_WAIT_S
        self._key_waits = None          # {(radio_id, peer)} with direct messages kept back for a key; read from the database when first needed
        self._wait_since = {}           # message id -> when its present wait began (a new "Request again" starts a new one)
        self._sending = set()           # ids of kept-back messages being handed to the radio now (each goes once)
        self._releasing = set()         # (radio_id, peer) whose kept-back messages are being sent now (one release at a time)
        self._key_asked = {}            # (radio_id, node_id) -> when that node was last asked for its key (kept across restarts)
        self._asked_read = False
        self._collect_last = {}         # radio_id -> when keys were last looked for ahead of time
        self._keep_note = {}            # radio_id -> why contacts' nodes cannot be kept in that radio's list
        self.collect_every = KEY_COLLECT_EVERY_S
        hub.listeners.append(self._on_event)

    def _on_event(self, radio_id, kind, m):
        """A first direct message to a Meshtastic node is often refused: the two radios have not exchanged keys yet.
        The refusal itself makes them do so, so the message is sent again once, by itself, a little later.
        A message kept back for the other node's key goes as soon as that node's key arrives, or the radio reconnects."""
        if kind in ("node", "status"):
            waits = self._waits()
            peer = m.get("node_id") if kind == "node" and m and m.get("public_key") else None
            if peer and (radio_id, peer) in waits:
                asyncio.get_running_loop().create_task(self._release(radio_id, peer))
            elif kind == "status" and m and m.get("state") == "connected":
                for rid, p in list(waits):
                    if rid == radio_id:
                        asyncio.get_running_loop().create_task(self._release(rid, p))
            return
        if kind != "message" or not m or m.get("direction") != "tx" or not m.get("peer") or m.get("relay") or m.get("emoji"):
            return
        if "PKI_SEND_FAIL_PUBLIC_KEY" in (m.get("ack") or "") and m["id"] not in self._retried:
            self._retried.add(m["id"])
            asyncio.get_running_loop().create_task(self._key_gone(radio_id, m))
            return
        if "PKI_UNKNOWN_PUBKEY" not in (m.get("ack") or "") or "sent again" in m["ack"] or m["id"] in self._retried:
            return
        self._retried.add(m["id"])
        if m.get("text") in getattr(self, "_again", ()):
            return                               # this one WAS the second try: leave it failed
        asyncio.get_running_loop().create_task(self._send_again(radio_id, m))

    async def _key_gone(self, radio_id, m):
        """The radio refused a direct message for want of the other node's key, though it was thought to hold it: its own
        list had dropped the node (forgotten there, or pushed out when the list was full). Nothing went on the air. Once,
        by itself: a key MeshFu holds is put back and the same message goes; with none, the node is asked for its
        details and the message waits for the key, as a first message does."""
        p = self.host.get(radio_id)
        if p is None or "has_key" not in (p.about.get("extras") or ()) or self.is_dark():
            return
        await asyncio.sleep(0.3)                 # the driver has noted the refusal by now
        try:
            if await self._key_ready(p, m["peer"], ask=True, radio_id=radio_id):
                await self._send_kept(radio_id, p, m)
                return
        except RadioError:
            return
        row = self.store.set_message_sent(m["id"], None, WAITING)
        self._waits().add((radio_id, m["peer"]))
        self._wait_since[m["id"]] = time.time()
        self._time_out(m["id"], self.key_wait)
        self.hub.publish(radio_id, "message", row)

    async def _send_again(self, radio_id, m):
        await asyncio.sleep(self.retry_after)
        self._again = getattr(self, "_again", set()) | {m["text"]}
        try:
            await self.send_text(radio_id, m["text"], peer=m["peer"], reply_to=m.get("reply_to"))
            note = "failed: the other radio did not have this radio's key yet (PKI_UNKNOWN_PUBKEY); resent below"
        except RadioError as e:
            note = "failed: PKI_UNKNOWN_PUBKEY, and it could not be resent (%s)" % (str(e)[:60] or "error")
        self.store._run("UPDATE messages SET ack=? WHERE id=?", (note, m["id"]))
        self.hub.publish(radio_id, "message", self.store.message(m["id"]))
        await asyncio.sleep(120)
        self._again.discard(m["text"])

    def text_room(self, radio_id, default=200):
        """Bytes one text may have on this radio before send_text adds the call sign (station identification on each
        message): text cut to this still fits in one packet once " de CALL" is added."""
        tail = self.identify(radio_id, "") or ""
        return max(0, (self.proc(radio_id).about.get("max_text") or default) - (len((" " + tail).encode("utf-8")) if tail else 0))

    def proc(self, radio_id):
        p = self.host.get(radio_id)
        if p is None:
            raise RadioError("Radio not found.")
        return p

    def record(self, radio_id, pkt, account=None):
        """Store a packet and announce what it changed. account: the signed-in account that wrote a message sent from
        MeshFu's pages; it goes on that message's event for the services and plugins (the Safety plugin's duress code
        is its writer's own), never to the database or the air (core/hub.py keeps it from the pages)."""
        # a message with no sender id (a MeshCore channel) may name a contact it claims to be from ("claims"): a blocked
        # contact stays blocked under its name, though the name credits nobody
        if pkt.get("dir") != "tx" and pkt.get("facts") and (self.blocked(radio_id, pkt.get("src")) or (pkt.get("claims") and self.blocked(radio_id, pkt["claims"]))):
            pkt = dict(pkt, facts=[f for f in pkt["facts"] if f.get("fact") != "message"])      # the packet stays in the log; what it said is not kept
        self._key_heard(radio_id, pkt)
        events = self.store.record_packet(radio_id, pkt)
        if account:
            events = [(k, dict(d, account=account) if k == "message" and isinstance(d, dict) else d) for k, d in events]
        for kind, data in events:
            self.hub.publish(radio_id, kind, data)
        return events

    async def send_text(self, radio_id, text, channel=0, peer=None, reply_to=None, relay=None, automatic=False, emoji=False, identified=False, account=None):
        """Send, store and announce. Returns the stored message row. On a radio that identifies each message (station
        identification, services/station_id.py), the call sign is added to the text unless identified. account: the
        signed-in account that wrote it on MeshFu's pages (see record); None for every automatic message."""
        if self.is_dark():
            raise RadioError("MeshFu is dark. Go live to send.")
        p = self.proc(radio_id)
        if "licensed" in (p.about.get("capabilities") or ()) and not self.licensed(radio_id):
            raise RadioError("This radio transmits under a license. First enable station identification with your call sign on its Radio tab.")
        if not identified and not emoji:
            text = self.identify(radio_id, text)
        if not self.gate.ok(radio_id, automatic):
            raise RadioError("Rate limit reached: more than %d automatic messages per minute on this radio." % self.gate.per_minute)
        channel = int(channel or 0)
        if peer and "has_key" in (p.about.get("extras") or ()) and not await self._key_ready(p, peer, ask=True, radio_id=radio_id):
            return self._keep_back(radio_id, p, text, peer, reply_to, relay, emoji, account)
        # (a radio that takes one text every few seconds makes a quick second one wait its turn in its driver: hence the time allowed)
        sent = await p.call("send_text", timeout=90, text=text, channel=channel, peer=peer, reply_to=reply_to, emoji=bool(emoji))
        events = self.record(radio_id, {
            "dir": "tx", "src": sent.get("from_id"), "dst": peer or "^all", "channel": None if peer else channel, "kind": "text", "packet_id": sent.get("packet_id"),
            "facts": [{"fact": "message", "direction": "tx", "channel": None if peer else channel, "peer": peer, "from_id": sent.get("from_id"),
                       "from_name": sent.get("from_name"), "text": text, "ack": sent.get("ack") or "pending", "reply_to": reply_to, "relay": relay, "emoji": bool(emoji)}]}, account=account)
        return next(d for k, d in events if k == "message")

    # ---- direct messages and the other node's key. Newer Meshtastic firmware sends a direct message only with the other
    # node's public key in the radio's own node list (otherwise PKI_SEND_FAIL_PUBLIC_KEY, and nothing is sent). The key
    # comes in the node's details: broadcast every few hours, sent when asked, or put there from what MeshFu already knows.
    def asked_at(self, radio_id, peer):
        """When that node was last asked for its key (0: not that is known). Kept across restarts: the other node's
        12 hours do not start over because MeshFu did."""
        if not self._asked_read:
            self._asked_read = True
            for k, t in (self.store.pref("key_asked") or {}).items():
                rid, _, nid = k.partition("\t")
                self._key_asked.setdefault((rid, nid), t)
        return self._key_asked.get((radio_id, peer), 0)

    def _note_asked(self, radio_id, peer, now=None):
        now = now or time.time()
        self.asked_at(radio_id, peer)
        self._key_asked[(radio_id, peer)] = now
        keep = sorted(((k, t) for k, t in self._key_asked.items() if now - t < KEY_COLLECT_NODE_S), key=lambda kt: kt[1])[-2000:]
        self.store.set_pref("key_asked", {"%s\t%s" % k: t for k, t in keep})

    async def _key_ready(self, p, peer, ask, radio_id=None, gap=KEY_ASK_EVERY_S):
        """Whether a direct message can go to peer now. A key MeshFu already holds for that node (from any radio of the
        same kind) is put into the radio's list; otherwise, when ask, the node is asked for its details, with its key
        (not again within gap seconds of the last time, when the radio is named: once in 12 hours by itself)."""
        try:
            if await p.call("has_key", node_id=peer):
                return True
        except RadioError:
            return True                                  # cannot tell: send as before; the radio says if it refuses
        rid = radio_id or getattr(p, "radio_id", None)
        kind = p.about.get("protocol")
        known = self.store.known_key(peer, kind, mqtt=KEYS_OVER_MQTT.get(kind, ()) if rid and self.key_mqtt(rid) else ())
        if known:
            try:
                await p.call("add_contact", node_id=peer, user=known)
                if await p.call("has_key", node_id=peer):
                    if rid and known.get("key_from"):      # where the radio's key for this node came from, for the page to say
                        self.record(rid, {"nolog": True, "facts": [dict({k: known[k] for k in ("long_name", "short_name", "hw", "role") if known.get(k)},
                                                                        fact="node", node_id=peer, public_key=known["public_key"], key_from=known["key_from"], heard=False)]})
                    return True
            except RadioError:
                pass
        if ask and any(t[0] == "nodeinfo" for t in p.about.get("node_tools") or ()):
            if radio_id and time.time() - self.asked_at(radio_id, peer) < gap:
                return False                             # asked already: the answer is on its way, or will not come for asking again
            try:
                await p.call("node_tool", name="nodeinfo", node_id=peer)
                if radio_id:
                    self._note_asked(radio_id, peer)
            except RadioError:
                pass                                     # still waits: the node's own broadcast brings the key too
        return False

    # ---- the key before the first message. Asking only when a message is sent makes the first message to a new
    # contact wait; so the key is fetched when the conversation is opened, and (if the radio is set to it) ahead of time.
    async def prepare_key(self, radio_id, peer):
        """A conversation with one node was opened: see that the radio has that node's key before the first message is
        written. {needed: the radio uses keys for direct messages, ready: it has this node's, asked: the node was
        asked for it (now, or within the last 12 hours; then asked_at says when and ask_again_at when MeshFu would ask
        by itself again), from: where a key not heard over the air came from, changed: the node has been heard
        announcing another key than the one the radio uses (changed_at: since when)}."""
        p = self.host.get(radio_id)
        if p is None or not peer or "has_key" not in (p.about.get("extras") or ()):
            return {"needed": False, "ready": True, "asked": False}
        if (p.status or {}).get("state") != "connected":
            return {"needed": True, "ready": False, "asked": False}
        ready = await self._key_ready(p, peer, ask=not self.is_dark(), radio_id=radio_id)
        at = self.asked_at(radio_id, peer)
        asked = not ready and time.time() - at < KEY_ASK_EVERY_S
        out = {"needed": True, "ready": ready, "asked": asked}
        if asked:
            out.update(asked_at=at, ask_again_at=at + KEY_ASK_EVERY_S)
        row = self.store.node(radio_id, peer) or {}
        if ready and row.get("key_from"):
            out["from"] = row["key_from"]                # "code" (a contact code) or "mqtt": not heard over the air by this radio
        if row.get("key_new") and (row.get("key_new_t") or 0) > 0:
            out.update(changed=True, changed_at=row["key_new_t"])
        return out

    async def decide_key(self, radio_id, node_id, use_new):
        """A node was heard announcing another key than the one this radio uses for it. use_new: that key is put into
        the radio in place of the old one (the radio would otherwise keep the first key for good, and messages to the
        node, written with it, could not be read); else the old key stays and the notice about this other key ends."""
        row = self.store.node(radio_id, node_id)
        if not row or not row.get("key_new"):
            raise RadioError("That node has not announced another key.")
        if not use_new:
            return self.store.key_change(radio_id, node_id, keep=True)
        p = self.proc(radio_id)
        if "add_contact" not in (p.about.get("extras") or ()):
            raise RadioError("This radio cannot be given a node's key from here.")
        user = {k: row.get(k) for k in ("long_name", "short_name", "hw", "role")}
        user["public_key"] = row["key_new"]
        await p.call("add_contact", node_id=node_id, user=user)
        # the radio uses that key now: it is the one kept, as the radio's own list would report it
        self.record(radio_id, {"nolog": True, "facts": [{"fact": "node", "node_id": node_id, "public_key": row["key_new"], "key_accepted": True, "heard": False}]})
        out = self.store.key_change(radio_id, node_id)
        self.hub.publish(radio_id, "node", out)
        return out

    def key_mode(self, radio_id):
        return (self.store.pref("key_collect") or {}).get(radio_id) or "off"

    def set_key_mode(self, radio_id, mode):
        if mode not in KEY_MODES:
            raise RadioError("Choose off, contacts, or direct (every node heard directly).")
        modes = dict(self.store.pref("key_collect") or {})
        modes.pop(radio_id, None)
        if mode != "off":
            modes[radio_id] = mode
        self.store.set_pref("key_collect", modes)
        return mode

    # ---- keys that came over MQTT. A node's details pass through MQTT brokers too, with its key. Anyone who can send to
    # the broker can send a false key for a node, so these are used only on a radio set to it (off unless set), and a
    # key heard over the air takes their place.
    def key_mqtt(self, radio_id):
        return bool((self.store.pref("key_mqtt") or {}).get(radio_id))

    def set_key_mqtt(self, radio_id, on):
        radios = dict(self.store.pref("key_mqtt") or {})
        radios.pop(radio_id, None)
        if on:
            radios[radio_id] = True
        self.store.set_pref("key_mqtt", radios)
        return bool(on)

    def mqtt_sources(self, radio_id):
        """How many connections here hear keys over MQTT for this radio's kind (the page says when there is none)."""
        kinds = KEYS_OVER_MQTT.get((self.store.radio(radio_id) or {}).get("protocol"), ())
        return sum(1 for r in self.store.radios() if r["protocol"] in kinds and r["id"] != radio_id)

    def _key_heard(self, radio_id, pkt):
        """A node's details heard over the air, with another key than the one MeshFu put into this radio from MQTT. The
        radio keeps the first key it has for a node and would drop these details; the key heard over the air is put in
        its place."""
        if pkt.get("nolog") or pkt.get("dir") == "tx" or pkt.get("via", "radio") != "radio" or not pkt.get("src"):
            return
        for f in pkt.get("facts") or ():
            if f.get("fact") != "node" or not f.get("public_key") or f.get("key_from"):
                continue
            row = self.store.node(radio_id, f["node_id"])
            if not row or row.get("key_from") != "mqtt" or not row.get("public_key") or row["public_key"] == f["public_key"]:
                continue
            user = {k: f.get(k) or row.get(k) for k in ("long_name", "short_name", "hw", "role")}
            user["public_key"] = f["public_key"]
            try:
                asyncio.get_running_loop().create_task(self._replace_key(radio_id, f["node_id"], user))
            except RuntimeError:
                pass

    async def _replace_key(self, radio_id, node_id, user):
        p = self.host.get(radio_id)
        if p is None or "add_contact" not in (p.about.get("extras") or ()):
            return
        try:
            await p.call("add_contact", node_id=node_id, user=user)
        except RadioError as e:
            log.warning("%s: the key heard over the air for %s could not be put in place of the one from MQTT: %s", radio_id, node_id, e)
            return
        self.hub.publish(radio_id, "tool", {"tool": "nodeinfo", "node_id": node_id, "ok": True, "t": time.time(),
                                            "text": "The key heard over the air was not the one that came over MQTT. The one heard over the air is used now."})

    async def collect_keys(self, now=None):
        """One gentle step of getting keys ahead of time, on the radios set to it (off unless set): for the contacts'
        nodes, or for every node heard directly. One node at most per radio every few minutes, each node at most once
        a day, only nodes heard in the last two hours, never while dark. Returns the (radio, node) pairs asked."""
        now = now or time.time()
        out = []
        if self.is_dark():
            return out
        for rid, mode in (self.store.pref("key_collect") or {}).items():
            p = self.host.get(rid)
            if mode not in ("contacts", "direct") or p is None or (p.status or {}).get("state") != "connected":
                continue
            if "has_key" not in (p.about.get("extras") or ()) or not any(t[0] == "nodeinfo" for t in p.about.get("node_tools") or ()):
                continue
            if now - self._collect_last.get(rid, 0) < self.collect_every:
                continue
            self._collect_last[rid] = now
            me = ((p.status or {}).get("me") or {}).get("id")
            for n in self.store.nodes(rid):                  # most recently heard first
                nid = n["node_id"]
                if nid == me or (n.get("last_heard") or 0) < now - KEY_COLLECT_HEARD_S:
                    continue
                if (mode == "contacts" and not n.get("person_id")) or (mode == "direct" and n.get("hops") != 0):
                    continue
                if now - self.asked_at(rid, nid) < KEY_COLLECT_NODE_S:
                    continue
                if await self._key_ready(p, nid, ask=False):
                    continue
                try:
                    await p.call("node_tool", name="nodeinfo", node_id=nid)
                except RadioError:
                    continue
                self._note_asked(rid, nid, now)
                out.append((rid, nid))
                break
        return out

    async def collect_keys_forever(self):
        while True:
            await asyncio.sleep(60)
            try:
                await self.collect_keys()
            except Exception:
                log.exception("getting keys ahead of time failed")
            try:
                self.give_up_unconfirmed()
            except Exception:
                log.exception("looking for messages the radio never reported on failed")
            try:
                await self.keep_contacts_step()
            except Exception:
                log.exception("keeping contacts' nodes in the radios' lists failed")

    # ---- contacts' nodes kept in the radio's own list. A radio's list of nodes is short (100 to 250 on most boards);
    # when it is full the radio drops the node it has not heard for longest, and that node's key with it. A favorite
    # is never dropped. Off unless set: it writes to the radio, and a Client Base radio gives favorites another meaning.
    KEEP_AT_ONCE = 10                   # marks set in one step (each is one message to the radio itself, none on the air)

    def keep_contacts(self, radio_id):
        return bool((self.store.pref("keep_contacts") or {}).get(radio_id))

    def set_keep_contacts(self, radio_id, on):
        radios = dict(self.store.pref("keep_contacts") or {})
        radios.pop(radio_id, None)
        if on:
            radios[radio_id] = True
        self.store.set_pref("keep_contacts", radios)
        self._keep_note.pop(radio_id, None)
        return bool(on)

    def keep_note(self, radio_id):
        return self._keep_note.get(radio_id, "")

    async def keep_contacts_step(self):
        """On the radios set to it: mark the nodes of people in Contacts as favorites in the radio, a few at a time.
        Asking is free for a node already marked or not in the radio's list (nothing is sent). Returns what was marked."""
        out = []
        for rid in (self.store.pref("keep_contacts") or {}):
            p = self.host.get(rid)
            if p is None or (p.status or {}).get("state") != "connected" or "favorite" not in (p.about.get("extras") or ()) or rid in self._keep_note:
                continue
            marked = 0
            for n in self.store.nodes(rid):
                if not n.get("person_id") or marked >= self.KEEP_AT_ONCE:
                    continue
                try:
                    if await p.call("favorite", node_id=n["node_id"], on=True) == "set":
                        marked += 1
                        out.append((rid, n["node_id"]))
                except RadioError as e:
                    self._keep_note[rid] = str(e)           # this radio will not have it (said on its Radio tab); tried again when set anew
                    break
        return out

    def give_up_unconfirmed(self, now=None):
        """A sent message stays "waiting for the radio" until the radio says what became of it. When the radio never
        does (seen on real radios: the firmware dropped a text without a word, and it stayed pending for good, with no
        way to send it again), it is marked as not confirmed after a while, which offers Resend. Only on radios whose
        kind reports on every text ("acks_always"); a word from the radio that comes later still replaces the mark."""
        now = now or time.time()
        out = []
        for r in self.store.radios():
            p = self.host.get(r["id"])
            if p is None or "acks_always" not in (p.about.get("capabilities") or ()):
                continue
            for m in self.store.unconfirmed_messages(r["id"], now - WORD_WITHIN_S):
                row = self.store.give_up_message(m["id"], NO_WORD)
                if row and row.get("ack") == NO_WORD:
                    self.hub.publish(r["id"], "message", row)
                    out.append(row)
        return out

    def _waits(self):
        """The (radio, node) pairs with messages waiting for a key; on first use read from the database, with each
        message's remaining wait timed from when it was written."""
        if self._key_waits is None:
            self._key_waits = set()
            for m in self.store.waiting_messages():
                self._key_waits.add((m["radio_id"], m["peer"]))
                self._time_out(m["id"], max(0.0, (m["t"] or 0) + self.key_wait - time.time()))
        return self._key_waits

    def _time_out(self, message_id, after):
        self._wait_since.setdefault(message_id, time.time() - (self.key_wait - after))
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return
        loop.call_later(after, lambda: loop.create_task(self._expire(message_id)))

    def _keep_back(self, radio_id, p, text, peer, reply_to, relay, emoji, account=None):
        """Store the message as waiting for the node's key (nothing is sent yet) and announce it."""
        me = (p.status or {}).get("me") or {}
        events = self.record(radio_id, {"nolog": True, "dir": "tx", "facts": [{"fact": "message", "direction": "tx", "channel": None, "peer": peer,
                             "from_id": me.get("id"), "from_name": me.get("name"), "text": text, "ack": WAITING, "packet_id": None,
                             "reply_to": reply_to, "relay": relay, "emoji": bool(emoji)}]}, account=account)
        m = next(d for k, d in events if k == "message")
        self._waits().add((radio_id, peer))
        self._wait_since[m["id"]] = time.time()
        self._time_out(m["id"], self.key_wait)
        return m

    async def _send_kept(self, radio_id, p, m):
        """Send one kept-back message now, as the same message: it gets its packet id, so acknowledgements find it.
        Never twice: a message already being sent, or no longer waiting or failed (sent meanwhile), is left as it is;
        and nothing goes while dark (the message keeps waiting)."""
        cur = self.store.message(m["id"])
        if self.is_dark() or m["id"] in self._sending or not cur or not (cur["ack"] or "").startswith(("waiting", "failed")):
            return cur
        self._sending.add(m["id"])
        try:
            try:
                sent = await p.call("send_text", timeout=90, text=m["text"], channel=0, peer=m["peer"], reply_to=m["reply_to"], emoji=bool(m["emoji"]))
            except RadioError as e:
                row = self.store.set_message_sent(m["id"], None, "failed: " + (str(e)[:160] or "error"))
            else:
                self.record(radio_id, {"dir": "tx", "src": sent.get("from_id"), "dst": m["peer"], "kind": "text", "packet_id": sent.get("packet_id"), "facts": []})
                row = self.store.set_message_sent(m["id"], sent.get("packet_id"), sent.get("ack") or "pending")
        finally:
            self._sending.discard(m["id"])
        self._wait_since.pop(m["id"], None)
        self.hub.publish(radio_id, "message", row)
        return row

    def _settle(self, radio_id, peer):
        if not self.store.waiting_messages(radio_id, peer):
            self._waits().discard((radio_id, peer))

    async def _release(self, radio_id, peer):
        """The node's key arrived, or the radio is back: send what waited for it, if the radio can now."""
        p = self.host.get(radio_id)
        # one packet can bring several node events (and a reconnect a status event too): only one release runs per node
        if p is None or self.is_dark() or (p.status or {}).get("state") != "connected" or (radio_id, peer) in self._releasing:
            return
        self._releasing.add((radio_id, peer))
        try:
            if not await self._key_ready(p, peer, ask=False):
                return
            for m in self.store.waiting_messages(radio_id, peer):
                if self.is_dark():                       # went dark meanwhile: the rest keep waiting
                    return
                await self._send_kept(radio_id, p, m)
            self._settle(radio_id, peer)
        finally:
            self._releasing.discard((radio_id, peer))

    async def _expire(self, message_id):
        m = self.store.message(message_id)
        if not m or not (m["ack"] or "").startswith("waiting"):
            return
        since = self._wait_since.get(message_id, m["t"] or 0)
        if time.time() - since < self.key_wait - 1:          # asked again meanwhile: a newer wait is running
            return
        self._wait_since.pop(message_id, None)
        row = self.store.set_message_sent(message_id, None, NO_KEY)
        self.hub.publish(m["radio_id"], "message", row)
        self._settle(m["radio_id"], m["peer"])

    async def ask_again(self, radio_id, message_id):
        """"Request again" on a direct message that waited in vain or was refused for want of the node's key: send it now if
        the key is there, or ask the node again and wait another while."""
        m = self.store.message(message_id)
        if not m or m["radio_id"] != radio_id or m["direction"] != "tx" or not m["peer"]:
            raise RadioError("Message not found.")
        if not (m["ack"] or "").startswith(("failed", "waiting")):
            raise RadioError("That message was already sent.")
        if self.is_dark():
            raise RadioError("MeshFu is dark. Go live to send.")
        p = self.proc(radio_id)
        if "has_key" not in (p.about.get("extras") or ()) or await self._key_ready(p, m["peer"], ask=True, radio_id=radio_id, gap=KEY_ASK_PRESSED_S):
            return await self._send_kept(radio_id, p, m)
        row = self.store.set_message_sent(message_id, None, WAITING)
        self._waits().add((radio_id, m["peer"]))
        self._wait_since[message_id] = time.time()
        self._time_out(message_id, self.key_wait)
        self.hub.publish(radio_id, "message", row)
        return row

    async def send_file(self, radio_id, peer, name, data_b64, text=""):
        """Send a file to one peer, on a radio that can (see its `capabilities`). Stored as a message that names the file."""
        if self.is_dark():
            raise RadioError("MeshFu is dark. Go live to send.")
        p = self.proc(radio_id)
        if "send_file" not in (p.about.get("extras") or ()):
            raise RadioError("This type of radio does not support file transfer.")
        sent = await p.call("send_file", timeout=60, peer=peer, name=name, data_b64=data_b64, text=text)
        events = self.record(radio_id, {
            "dir": "tx", "src": sent.get("from_id"), "dst": peer, "channel": None, "kind": "file", "packet_id": sent.get("packet_id"),
            "facts": [{"fact": "message", "direction": "tx", "channel": None, "peer": peer, "from_id": sent.get("from_id"), "from_name": sent.get("from_name"),
                       "text": sent.get("text") or name, "ack": "pending"}]})
        return next(d for k, d in events if k == "message")

    # ---- channels
    @staticmethod
    def _public(rows):
        return [{k: c.get(k) for k in ("index", "name", "title", "private", "fp", "precision")} for c in rows if c.get("used")]

    def learned(self, radio_id, rows):
        """A list just read from the radio (with keys)."""
        self.proc(radio_id).channels = rows
        self.store.set_pref("chans:" + radio_id, self._public(rows))
        for fn in self.on_channels:
            fn(radio_id, rows)

    def channels(self, radio_id):
        """Without keys, as last read (also while the radio is disconnected)."""
        return self.store.pref("chans:" + radio_id) or []

    async def channels_fresh(self, radio_id, keys=False):
        rows = await self.proc(radio_id).call("channels", timeout=100)
        self.learned(radio_id, rows)
        return rows if keys else self._public(rows)

    async def set_channel(self, radio_id, index, name, key_b64, precision=None):
        rows = await self.proc(radio_id).call("set_channel", timeout=100, index=index, name=name, key_b64=key_b64, precision=precision)
        self.learned(radio_id, rows)
        self.hub.publish(radio_id, "channels", None)
        return rows

    async def clear_channel(self, radio_id, index, messages=False):
        p = self.proc(radio_id)
        rows = await p.call("clear_channel", timeout=100, index=index)
        if p.about.get("slots_shift"):
            self.store.shift_channels(radio_id, int(index))
        elif messages:
            self.store.delete_messages(radio_id, channel=int(index))
        self.learned(radio_id, rows)
        self.hub.publish(radio_id, "channels", None)
        self.hub.publish(radio_id, "cleared", {"channel": None, "peer": None})
        return rows
