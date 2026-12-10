"""MeshFu's own tests run with the official plugins from the sibling repository meshfu-plugins when it is there (as
a release build is), so radio kinds such as Meshtastic exist. Unsigned plugins there count as official: development
only (MESHFU_DEV_TRUST)."""
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SIBLING = os.path.join(os.path.dirname(ROOT), "meshfu-plugins")
if os.path.isdir(SIBLING):
    os.environ.setdefault("MESHFU_PLUGINS", SIBLING)
    os.environ.setdefault("MESHFU_DEV_TRUST", "1")
