"""What a radio driver is. A driver runs in its OWN process (see runner.py and host.py), owns one radio connection,
and speaks to the core only through emit() and the return values of its methods. It never touches the database.

Events a driver emits:
  status  {state: disconnected|connecting|connected|error, error, me: {id, name}}
  packet  {t, dir: rx|tx, via: radio|mqtt, src, dst, channel, kind, packet_id, hops, hop_limit, snr, rssi,
           raw_b64, info: {...}, facts: [...]}
          facts are what the packet says, for the core to store with it:
            {fact: node, node_id, long_name, short_name, hw, role, public_key, battery, voltage, snr, rssi, hops}
            {fact: position, node_id, lat, lon, alt, precision, t}
                (a source that knows which way the node is going may add course: degrees from true north, speed:
                metres a second, and motion: "reported" or "worked out"; given as None, they clear what was kept)
            {fact: message, direction, channel | peer, from_id, from_name, text, reply_to, emoji}
            {fact: metric, node_id, values: {key: number}}
            {fact: ack, packet_id, ack: sent|delivered|failed: why}
  tool    the answer to something asked of a node
  alert   {key, kind, level: info|attention|urgent, title, text, node_id}: an alert the radio itself carries (a weather
          radio's warning), put in MeshFu's list of alerts; the same key is said once
  log     {level, text}
"""


def fingerprint(key):
    """Names a channel key without giving it away; what a bridge remembers in place of a slot number."""
    import hashlib
    return hashlib.sha256(b"meshfu-channel" + bytes(key)).hexdigest()[:16]


class RadioError(Exception):
    """A problem worth showing to the person at the page (not connected, radio said no)."""


class Driver:
    protocol = ""
    title = ""
    capabilities = ()           # names of what this protocol and radio can do; the page shows only these
                                # ("acks_always": the radio says what became of every text within minutes, so one it
                                # never reported on is shown as not confirmed, with Resend; see core/radios.py)
    max_text = 200              # longest message in bytes
    mark = ""                   # two letters that stand for this network in a bridged message

    def __init__(self, conn, emit, options=None):
        self.conn, self.emit, self.options = conn, emit, options or {}
        self.state, self.error, self.me = "disconnected", "", {}

    def set_state(self, state, error=""):
        if (state, error) != (self.state, self.error):
            self.state, self.error = state, error
            self.emit("status", {"state": state, "error": error, "me": self.me})

    def describe(self):
        return {"protocol": self.protocol, "title": self.title, "capabilities": list(self.capabilities), "max_text": self.max_text, "mark": self.mark,
                "key_lengths": list(self.key_lengths), "max_name": self.max_name, "slots_shift": self.slots_shift,
                "known_channels": [{"name": n, "key_b64": k, "about": a} for n, k, a in self.known_channels],
                "node_tools": [list(t) for t in self.node_tools], "actions": [list(a) for a in self.actions], "backup_parts": [list(b) for b in self.backup_parts], "extras": list(self.extras)}

    def start(self):
        raise NotImplementedError

    def stop(self):
        raise NotImplementedError

    # methods the core may call by name; each returns something JSON can carry
    def send_text(self, text, channel=0, peer=None, reply_to=None, emoji=False):
        """Send, and return {packet_id, from_id, from_name}. The core stores the sent message itself."""
        raise NotImplementedError

    def channels(self):
        """Every slot WITH keys: [{index, used, name, title, primary, private, key_b64, fp, precision}]."""
        return []

    def set_channel(self, index, name, key_b64, precision=None):
        raise RadioError("%s channels cannot be edited from MeshFu." % self.title)

    def clear_channel(self, index):
        raise RadioError("%s channels cannot be removed from MeshFu." % self.title)

    node_tools = ()             # [(name, label)] things to ask of one node; the answer arrives as a "tool" event
    actions = ()                # [(name, label)] or [(name, label, question to confirm)]: the radio's own buttons
    backup_parts = ()           # [(part, description)] offered on restore

    def settings(self):
        """[{key, section, label, kind: text|number|choice|bool, value, choices, hint, min, max}]"""
        return []

    def set_settings(self, values):
        raise RadioError("%s radios have no settings that can be changed from MeshFu." % self.title)

    def regions(self):
        """Regional defaults this kind of radio offers: [{id, name, values: {settings key: value}, note, source}]. The
        page fills the settings form with a region's values and nothing is sent until Save. Each plugin takes its list
        from its own project's published presets, kept in the plugin so it works without the internet."""
        return []

    def action(self, name):
        raise RadioError("Unknown action.")

    def node_tool(self, name, node_id):
        raise RadioError("%s radios do not support that." % self.title)

    def forget_node(self, node_id):
        """Take a node out of the radio's own list. True when the radio keeps such a list and dropped it."""
        return False

    def set_position(self, lat, lon, alt=None):
        raise RadioError("The position of %s radios cannot be set from MeshFu." % self.title)

    def notify_rules(self):
        """What the radio itself would alert its owner for, where it has such a setting: {message, bell}; else None."""
        return None

    def snapshot(self, with_private_key=False):
        raise RadioError("%s radios cannot be backed up from MeshFu." % self.title)

    def restore(self, snap, parts):
        raise RadioError("%s radios cannot be restored from MeshFu." % self.title)

    def import_contact(self, text):
        raise RadioError("%s radios do not support importing contact cards." % self.title)

    def export_card(self):
        raise RadioError("%s radios do not have a contact card." % self.title)

    extras = ()                 # names of further methods of this driver that the page may call (through /api/radios/ID/call)

    key_lengths = (16,)         # channel key sizes in bytes this protocol accepts
    max_name = 31               # longest channel name in bytes
    slots_shift = False         # removing a channel moves the channels in higher slots down by one
    # well-known channels the page offers by name, so their published key never has to be typed: (name, key in
    # base64, a sentence about it)
    known_channels = ()

    def check_channel(self, name, key):
        if len(name.encode("utf-8")) > self.max_name:
            raise RadioError("%s channel names can be up to %d characters." % (self.title, self.max_name))
        if len(key) not in self.key_lengths:
            raise RadioError("%s channel keys must be %s bytes long; this one is %d." % (self.title, " or ".join(str(n) for n in self.key_lengths), len(key)))

    CALLABLE = ("send_text", "describe", "channels", "set_channel", "clear_channel", "settings", "set_settings", "regions", "action", "node_tool",
                "forget_node", "set_position", "notify_rules", "snapshot", "restore", "import_contact", "export_card")


def load(protocol):
    if protocol == "demo":
        from .demo import DemoDriver
        return DemoDriver
    raise RadioError("No driver for %s in this build." % protocol)
