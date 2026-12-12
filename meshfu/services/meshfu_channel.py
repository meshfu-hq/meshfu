"""The MeshFu channel: one public channel that every MeshFu user can join, on Meshtastic and on MeshCore.

Its key is published: the first 16 bytes of SHA-256 of "#meshfu", which is MeshCore's own rule for the hashtag channel
"#meshfu", so any MeshCore app that joins "#meshfu" has the same key. On Meshtastic it is the channel "MeshFu" with that
key, always in a secondary slot (1 to 7): the primary channel's name sets a Meshtastic radio's frequency slot. Nothing
is added to a radio by itself, and MeshFu never sends anything on it by itself (docs/MESHFU-CHANNEL.md)."""
import base64, hashlib
from urllib.parse import quote

KEY = hashlib.sha256(b"#meshfu").digest()[:16]
NAMES = {"meshtastic": "MeshFu", "meshcore": "#meshfu"}


def meshtastic_url():
    """The Meshtastic app's "add channel" link: adds this one channel without replacing the others. Position precision
    0 (not shared on it); proto3 leaves a zero out of the encoding, so it reads the same as unset."""
    from meshtastic.protobuf import apponly_pb2
    cs = apponly_pb2.ChannelSet()
    ch = cs.settings.add()
    ch.name, ch.psk = NAMES["meshtastic"], KEY
    ch.module_settings.position_precision = 0
    return "https://meshtastic.org/e/?add=true#" + base64.urlsafe_b64encode(cs.SerializeToString()).decode().rstrip("=")


def meshcore_url():
    """The MeshCore apps' link for adding a channel by name and key (hex)."""
    return "meshcore://channel/add?name=%s&secret=%s" % (quote(NAMES["meshcore"], safe=""), KEY.hex())


def info():
    from .library import qr_svg
    out = {"key_hex": KEY.hex(), "key_b64": base64.b64encode(KEY).decode()}
    try:
        url = meshtastic_url()
        out["meshtastic"] = {"name": NAMES["meshtastic"], "url": url, "qr": qr_svg(url)}
    except ImportError:                           # a server without the Meshtastic library still offers MeshCore's
        out["meshtastic"] = {"name": NAMES["meshtastic"], "url": "", "qr": ""}
    url = meshcore_url()
    out["meshcore"] = {"name": NAMES["meshcore"], "url": url, "qr": qr_svg(url)}
    return out
