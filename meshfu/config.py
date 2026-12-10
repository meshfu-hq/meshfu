"""Settings, all by environment variable, written MESHFU_<NAME>. The older MULTIMESH_<NAME> is read too.

MULTIMESH_DATA      folder for the database                         (default ~/.local/share/meshfu)
MULTIMESH_HOST      address to listen on                            (default 127.0.0.1)
MULTIMESH_PORT      port to listen on                               (default 8200)
MULTIMESH_TOKEN     bearer token for other programs (administrator level)
MULTIMESH_DEMO      1: offer simulated radios
MULTIMESH_TLS_CERT, MULTIMESH_TLS_KEY   serve https with this certificate and key
MULTIMESH_TILES     map tile address with {z}/{x}/{y}, for example a tile server on this machine. Empty (the default)
                    draws no base map: nothing is fetched from the internet unless you name a source here
MULTIMESH_TILES_ATTRIBUTION   credit line shown on the map
MULTIMESH_STICKS    settings file for USB transceivers (see services/sticks.py)   (default <data folder>/sticks.json, if there)
MULTIMESH_ROUTER    address of a BRouter routing server (for example http://127.0.0.1:17777), for planning routes
MULTIMESH_PRINTER   address of the map print worker (for example http://127.0.0.1:8100), for maps on paper
MESHFU_LOCAL_HOST   in a container without the host's network: the name the machine itself is reached by (install.sh sets it)
MESHFU_DATA_HOST    in a container: where the data folder is on the machine itself (compose.yaml sets it)
MESHFU_PLANNER_SITE, MESHFU_PLANNER_PROFILES   folders of a BRouter-Web build and of the routing profiles (see services/planner.py)
MESHFU_PLUGINS      folders of plugins that come with this install (Lite's, the Super pack), separated by ":"
                    (default /app/plugins in the container); plugins added on this server go to <data folder>/plugins
"""
import os
from dataclasses import dataclass


@dataclass
class Config:
    data_dir: str
    host: str = "127.0.0.1"
    port: int = 8200
    token: str = ""
    demo: bool = False
    tls_cert: str = ""
    static: str = ""            # serve the page from this folder instead of the one inside the package (a deployed copy that a rebuild does not touch)
    tls: str = ""               # "self": https with a certificate MeshFu makes for itself (core/webcert.py)
    tls_names: str = ""         # further names or addresses people use for this server, for that certificate
    tls_key: str = ""
    tiles: str = ""
    tiles_attribution: str = ""
    router: str = ""
    printer: str = ""
    data_host: str = ""         # in a container: the path of the data folder on the machine itself, so that servers MeshFu installs keep their data inside it
    local_host: str = "127.0.0.1"   # where MeshFu reaches what is published on the machine itself; differs only in a container without the host's network
    planner_site: str = ""      # a build of BRouter-Web to serve at /planner/ (default <data folder>/planner/site)
    planner_profiles: str = ""  # the routing profiles (default <data folder>/planner/profiles2)
    sticks: str = ""
    usb_root: str = "/sys/bus/usb/devices"
    plugins: str = ""           # folders of bundled plugins (interface version 2), ":"-separated

    @property
    def db_path(self):
        return os.path.join(self.data_dir, "meshfu.db")

    @property
    def key_path(self):
        return os.path.join(self.data_dir, "secret.key")

    @property
    def sticks_path(self):
        return self.sticks or os.path.join(self.data_dir, "sticks.json")

    @property
    def export_dir(self):
        return os.path.join(self.data_dir, "exports")

    @property
    def backup_dir(self):
        return os.path.join(self.data_dir, "backups")


def from_env(env=None):
    env = os.environ if env is None else env
    # MESHFU_* are the names; the older MULTIMESH_* ones are still read, so an existing settings file keeps working
    get = lambda name: env.get("MESHFU_" + name) or env.get("MULTIMESH_" + name) or ""
    return Config(
        data_dir=get("DATA") or os.path.join(os.path.expanduser("~"), ".local", "share", "meshfu"),
        host=get("HOST") or "127.0.0.1", port=int(get("PORT") or 8200),
        token=get("TOKEN"), demo=get("DEMO") == "1",
        tls_cert=get("TLS_CERT"), tls_key=get("TLS_KEY"),
        tls=get("TLS").lower(), tls_names=get("TLS_NAMES"),
        static=get("STATIC"),
        tiles=get("TILES"), tiles_attribution=get("TILES_ATTRIBUTION"),
        router=get("ROUTER").rstrip("/"), printer=get("PRINTER").rstrip("/"), sticks=get("STICKS"),
        planner_site=get("PLANNER_SITE"), planner_profiles=get("PLANNER_PROFILES"), data_host=get("DATA_HOST"), local_host=get("LOCAL_HOST") or "127.0.0.1",
        plugins=get("PLUGINS") or ("/app/plugins" if os.path.isdir("/app/plugins") else ""))
