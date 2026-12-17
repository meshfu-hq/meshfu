"""What MeshFu is made of and under which terms: for the About section and for the notices that must travel with a copy.

MeshFu itself is under the GNU General Public License, version 3. Three lists are put together here:
  server   every Python package installed beside MeshFu, read from the packages themselves as they are installed, so
           the list is always that of the copy in hand (a container image, a virtual environment)
  page     every package built into the page, written down when the page was built (page_licenses.json)
  credits  data and services that ask to be named, and software MeshFu fetches for the person but does not carry
"""
import importlib.metadata, json, os

HERE = os.path.dirname(os.path.abspath(__file__))
LICENSE_NAME = "GNU General Public License, version 3 (GPL-3.0-only), with an additional permission for Reticulum and LXMF"
TEXT_FILES = ("license", "licence", "copying", "notice", "authors")

# License texts for packages that are installed without one, taken from their makers' own repositories.
_RETICULUM = """Reticulum License

Copyright (c) YEARS Mark Qvist

Permission is hereby granted, free of charge, to any person obtaining a copy of this software and associated documentation files (the "Software"), to deal in the Software without restriction, including without limitation the rights to use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies of the Software, and to permit persons to whom the Software is furnished to do so, subject to the following conditions:

- The Software shall not be used in any kind of system which includes amongst its functions the ability to purposefully do harm to human beings.

- The Software shall not be used, directly or indirectly, in the creation of an artificial intelligence, machine learning or language model training dataset, including but not limited to any use that contributes to the training or development of such a model or algorithm.

- The above copyright notice and this permission notice shall be included in all copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE."""
EXTRA_TEXT = {"rns": _RETICULUM.replace("YEARS", "2016-2026"), "lxmf": _RETICULUM.replace("YEARS", "2020-2026")}

# Terms a person using MeshFu should know about before relying on a part of it. Shown above the lists.
CONDITIONS = [
    {"name": "Reticulum Network Stack and LXMF", "applies": "Reticulum and LXMF are in MeshFu's standard build but stay disabled, and unused, until an administrator enables the Reticulum kind of radio (Settings, Server, Radio types) and accepts these conditions.",
     "terms": "Reticulum License", "home": "https://github.com/markqvist/Reticulum/blob/master/LICENSE",
     "text": "Their license is not the GPL and adds two conditions of use, quoted in full: \u201cThe Software shall not be used in any kind of system which includes amongst its functions the ability to purposefully do harm to human beings.\u201d "
             "and \u201cThe Software shall not be used, directly or indirectly, in the creation of an artificial intelligence, machine learning or language model training dataset, including but not limited to any use that contributes to the training or development of such a model or algorithm.\u201d "
             "Whoever installs or uses the Reticulum module accepts those conditions from its author. They do not apply to the rest of MeshFu."},
]


# Named because their terms ask for it, or because a person should know where a thing comes from.
CREDITS = [
    {"name": "OpenStreetMap", "what": "Map data in the map tiles, the route engine's road and trail data, and the place search of the route planner's own map layers.",
     "terms": "Open Database License (ODbL) 1.0", "credit": "© OpenStreetMap contributors", "home": "https://www.openstreetmap.org/copyright"},
    {"name": "GeoNames", "what": "Place names outside the United States, when fetched with \"meshfu places fetch world\".", "terms": "Creative Commons Attribution 4.0", "credit": "Place names from GeoNames (geonames.org)", "home": "https://www.geonames.org/"},
    {"name": "United States Census Bureau", "what": "Place names in the United States (Gazetteer files), when fetched with \"meshfu places fetch us\".", "terms": "Public domain (a work of the United States government)", "credit": "", "home": "https://www.census.gov/geographies/reference-files/time-series/geo/gazetteer-files.html"},
    {"name": "Timezone Boundary Builder", "what": "Time zone borders, in the timezonefinder package, built from OpenStreetMap.", "terms": "Open Database License (ODbL) 1.0", "credit": "© OpenStreetMap contributors", "home": "https://github.com/evansiroky/timezone-boundary-builder"},
    {"name": "MECP (Mesh Emergency Communication Protocol)", "what": "The emergency report format MeshFu reads and writes, and the English wording of its codes (mecp_en.json).",
     "terms": "The protocol is CC0 1.0 (public domain); its language files are Creative Commons Attribution 4.0", "credit": "MECP by the mecp-org project, original author Xiang Wong", "home": "https://github.com/mecp-org/MECP"},
    {"name": "Protomaps", "what": "The downloaded region base maps: their map data is cut from the Protomaps planet build (OpenStreetMap data), and their light and dark styles are generated by @protomaps/basemaps (protomaps-styles.json).",
     "terms": "The styles: BSD 3-Clause License, Copyright 2019-2023 Protomaps LLC, Kelso Cartography; the map data: Open Database License (ODbL) 1.0", "credit": "Protomaps © OpenStreetMap contributors", "home": "https://github.com/protomaps/basemaps"},
    {"name": "Contournado", "what": "The contour lines of the Contour lines plugin, fetched for each administrative district (province, state, etc.) you choose, and the elevation they were made from.",
     "terms": "Contour lines: Creative Commons Attribution 4.0; the elevation keeps its sources' terms (Mapterhorn; in the United States, USGS 3DEP, public domain)",
     "credit": "Contour lines: Contournado (contournado.com), CC BY 4.0, from Mapterhorn elevation data (USGS 3DEP)", "home": "https://contournado.com/"},
    {"name": "Country bounding boxes", "what": "The area of each country in Download a region (country_bounds.json), from country-bounding-boxes by Anders Sandström, extracted from Natural Earth (110m cultural vectors, admin 0).",
     "terms": "The Unlicense (public domain); Natural Earth: public domain", "credit": "Natural Earth", "home": "https://github.com/sandstrom/country-bounding-boxes"},
    {"name": "US state outlines", "what": "The area of each US state, the District of Columbia and Puerto Rico in Download a region (district_bounds.json), from the US Census Bureau's 2023 cartographic boundary files.",
     "terms": "Public domain (US Government work)", "credit": "US Census Bureau", "home": "https://www.census.gov/geographies/mapping-files/time-series/geo/cartographic-boundary.html"},
    {"name": "Mesh-Tac-Toe", "what": "The tic-tac-toe plugin follows the message format of the Mesh-Tac-Toe app so that the two can play each other. No code of the app is in MeshFu.",
     "terms": "GNU General Public License, version 3", "credit": "Message format by SpecFive (specfive.com)", "home": "https://github.com/dev-specfive/Mesh-Tac-Toe"},
]
# The main projects MeshFu is built from, by part: the website's licenses page explains each (what, how MeshFu uses it,
# terms) and its features page lists them one line each. Every package's exact version and license is in the lists below.
FOUNDATIONS = [
    ("The server", [
        ("Python", "The language MeshFu's server and plugins are written in.", "Version 3.13, the official slim container image.", "PSF License", "https://www.python.org/"),
        ("FastAPI and Starlette", "The web framework behind the API and the page.", "Every route, the sign-in checks and the live-event WebSocket are FastAPI routes on Starlette.", "MIT; BSD 3-Clause", "https://fastapi.tiangolo.com/"),
        ("Uvicorn and uvloop", "The web server and its fast event loop.", "Serves HTTP, HTTPS and WebSockets; uvloop runs the asyncio loop.", "BSD 3-Clause; MIT or Apache-2.0", "https://www.uvicorn.org/"),
        ("Pydantic", "Checks the shape of what the API receives.", "Used through FastAPI for request bodies and settings.", "MIT", "https://docs.pydantic.dev/"),
        ("SQLite", "The single database file that holds everything.", "Accessed through Python's sqlite3 module, in write-ahead-log mode.", "Public domain", "https://sqlite.org/"),
        ("cryptography", "Keys, stored-secret encryption, certificates and plugin signatures.", "Ed25519 signatures on plugin files, the server's TLS certificate, TAK enrollment certificates, encrypted secrets in the database.", "Apache-2.0 or BSD 3-Clause", "https://cryptography.io/"),
        ("HTTPX and websockets", "Outgoing web requests and WebSocket connections.", "Map and data downloads, plugins' granted internet access, links to other servers.", "BSD 3-Clause", "https://www.python-httpx.org/"),
        ("Pillow", "Reads and resizes pictures.", "Pictures sent and received, map images, thumbnails.", "MIT-CMU", "https://python-pillow.org/"),
        ("Eclipse Paho MQTT", "MQTT connections.", "The MQTT data feed and the Meshtastic-over-MQTT kind of radio.", "EPL-2.0 or BSD 3-Clause", "https://eclipse.dev/paho/"),
        ("Apprise", "Sends alerts to other notification services.", "Optional alert forwarding to the services Apprise supports.", "BSD 2-Clause", "https://github.com/caronc/apprise"),
    ]),
    ("Radios", [
        ("Meshtastic Python library", "Talks to Meshtastic radios.", "The Meshtastic driver connects over USB, Bluetooth or the network through it; the packet formats are its Protocol Buffers.", "GPL-3.0", "https://github.com/meshtastic/python"),
        ("meshcore", "Talks to MeshCore companion radios.", "The MeshCore driver uses it over USB, Bluetooth or TCP.", "MIT", "https://github.com/fdlamotte/meshcore_py"),
        ("Reticulum and LXMF", "The Reticulum network stack and its messaging.", "The Reticulum kind of radio and MeshFu Loom. Disabled until an administrator enables it and accepts its license's conditions.", "Reticulum License", "https://reticulum.network/"),
        ("Protocol Buffers", "Decodes and encodes Meshtastic packets.", "Used by the Meshtastic library and MeshFu's own packet decoding.", "BSD 3-Clause", "https://protobuf.dev/"),
        ("bleak and dbus-fast", "Bluetooth Low Energy connections to radios.", "Pairing and talking to Bluetooth radios through the host's BlueZ.", "MIT", "https://github.com/hbldh/bleak"),
        ("pySerial", "USB serial connections to radios.", "Every radio plugged in by USB.", "BSD 3-Clause", "https://github.com/pyserial/pyserial"),
        ("pyais", "Decodes ship AIS messages.", "The AIS kind of radio.", "MIT", "https://github.com/M0r13n/pyais"),
        ("Codec2 (pycodec2)", "Low-bandwidth digital voice.", "Voice notes and calls over Reticulum and LoRa.", "pycodec2: BSD 3-Clause; Codec2: LGPL-2.1", "https://github.com/drowe67/codec2"),
        ("rtl_433 and rtl-sdr", "Reads wireless sensors with an SDR stick.", "The rtl433 receiver in the Super image (weather stations, door sensors and similar).", "GPL-2.0-or-later", "https://github.com/merbanan/rtl_433"),
        ("multimon-ng", "Decodes digital modes heard by an SDR.", "Emergency alert (SAME) and similar decoders in the Super image.", "GPL-2.0-or-later", "https://github.com/EliasOenal/multimon-ng"),
        ("CHIRP", "Programs handheld voice radios.", "The Voice radios plugin uses CHIRP's radio drivers.", "GPL-3.0", "https://chirpmyradio.com/"),
        ("BlueZ and ModemManager", "Bluetooth and cellular modems on Linux.", "Bluetooth radios, and SMS through a cellular modem, from the container image.", "GPL-2.0-or-later (BlueZ libraries LGPL-2.1-or-later)", "https://www.bluez.org/"),
    ]),
    ("Maps and places", [
        ("MapLibre GL JS", "Draws the map in the page.", "Every map: layers, pins, drawings, trails, offline maps.", "BSD 3-Clause", "https://maplibre.org/"),
        ("PMTiles", "Offline map files.", "Downloaded regions are single PMTiles files read from the server.", "BSD 3-Clause", "https://github.com/protomaps/PMTiles"),
        ("Protomaps basemaps", "The base map styles and data.", "Light and dark styles; map data cut from the Protomaps planet build.", "BSD 3-Clause (styles); ODbL (data)", "https://github.com/protomaps/basemaps"),
        ("OpenStreetMap", "The map data itself.", "Roads, trails, places and buildings in the base maps and route planning.", "Open Database License 1.0", "https://www.openstreetmap.org/copyright"),
        ("Contournado", "Contour lines and elevation.", "The Contour lines plugin's datasets, fetched for each administrative district (province, state, etc.): contour lines as vector tiles and the elevation they were made from (Mapterhorn; in the United States, USGS 3DEP).", "CC BY 4.0 (contours); elevation as its sources (public domain in the United States)", "https://contournado.com/"),
        ("GDAL, rasterio and rio-tiler", "Elevation and raster layers.", "Contours, elevation and raster map files served as tiles.", "MIT (GDAL); BSD 3-Clause", "https://rasterio.readthedocs.io/"),
        ("Shapely, pyproj and pyogrio", "Geometry, map projections and map-file import.", "Areas and distances, coordinate systems, importing shapefiles and GeoPackages.", "BSD 3-Clause; MIT; MIT", "https://shapely.readthedocs.io/"),
        ("supercluster and mgrs", "Groups nearby pins; MGRS grid references.", "Pin clusters on the map and military grid coordinates.", "ISC; MIT", "https://github.com/mapbox/supercluster"),
        ("timezonefinder", "The time zone at a position.", "Local times for nodes and places, from Timezone Boundary Builder data.", "MIT (data: ODbL)", "https://github.com/jannikmi/timezonefinder"),
        ("GeoNames, US Census Bureau, Natural Earth", "Place names and boundaries.", "Fetched on request for the place-name lookups; country and administrative district (province, state, etc.) outlines for region downloads.", "CC BY 4.0; public domain", "https://www.geonames.org/"),
    ]),
    ("The page", [
        ("Svelte", "The framework the page is written in.", "Every screen of the page.", "MIT", "https://svelte.dev/"),
        ("Vite", "Builds the page.", "Used when the page is built; not part of what is shipped.", "MIT", "https://vite.dev/"),
        ("uPlot", "Charts.", "Signal, battery, sensor and resource charts.", "MIT", "https://github.com/leeoniya/uPlot"),
        ("jsQR", "Reads QR codes with the camera.", "Scanning channel and pairing codes.", "Apache-2.0", "https://github.com/cozmo/jsQR"),
        ("emoji-picker-element", "The emoji picker.", "Reactions and emoji in messages.", "Apache-2.0", "https://github.com/nolanlawson/emoji-picker-element"),
    ]),
    ("Other features", [
        ("CTranslate2, SentencePiece and Argos Translate models", "Offline translation.", "The Translate plugin translates messages on the server; models are fetched on request.", "MIT; Apache-2.0; each model's terms", "https://github.com/OpenNMT/CTranslate2"),
        ("py3langid", "Detects a message's language.", "Chooses what to translate.", "BSD 3-Clause", "https://github.com/adbar/py3langid"),
        ("libzim", "Reads Kiwix offline libraries.", "Offline reference libraries in MeshFu Loom.", "GPL-3.0-or-later", "https://github.com/openzim/python-libzim"),
        ("python-chess", "Chess rules.", "The chess game played over the mesh.", "GPL-3.0-or-later", "https://github.com/niklasf/python-chess"),
        ("qrcode", "Makes QR codes.", "Channel, pairing and TAK enrollment codes.", "BSD", "https://github.com/lincolnloop/python-qrcode"),
        ("MECP", "The emergency report format.", "Reading and writing emergency reports.", "CC0 1.0; language files CC BY 4.0", "https://github.com/mecp-org/MECP"),
    ]),
    ("The container image", [
        ("Debian 13 (official Python image)", "The operating system inside the container.", "The python:3.13-slim image; each Debian package under its own license.", "Various (see each package)", "https://www.debian.org/"),
        ("Docker CLI", "Starts the containers some plugins install at your request.", "Voice (Mumble) and Video (MediaMTX) servers, only when asked.", "Apache-2.0", "https://www.docker.com/"),
        ("CUPS client", "Printing.", "Printing maps and cards to a printer the host shares.", "Apache-2.0", "https://openprinting.github.io/cups/"),
        ("Node.js", "Builds the page while the image is made.", "Not in the finished image.", "MIT", "https://nodejs.org/"),
    ]),
    ("MeshFu Escrima (the USB stick companion)", [
        ("meshtasticd", "Runs a USB LoRa stick as a Meshtastic node.", "From the Meshtastic project's package repository, checked against pinned hashes.", "GPL-3.0", "https://github.com/meshtastic/firmware"),
        ("openHop", "Runs a stick as a MeshCore node.", "openHop Repeater and openhop_core.", "MIT", "https://github.com/openhop-dev/openhop_repeater"),
        ("LoRaHAM daemon, RadioLib and libch341", "Drives the stick's LoRa chip for Reticulum.", "Built from source in the image, with the LoRaHAM Reticulum interface.", "GPL-3.0; MIT; GPL-2.0-or-later", "https://github.com/makrohard/LoRaHAM_Daemon"),
    ]),
]


# Software MeshFu downloads and runs at a person's request. None of it is part of MeshFu or shipped with it.
FETCHED = [
    {"name": "BRouter-Web", "what": "The route planner's page, served from a build placed in the data folder.", "terms": "MIT", "home": "https://github.com/nrenner/brouter-web"},
    {"name": "BRouter", "what": "The route engine MeshFu is pointed at.", "terms": "MIT", "home": "https://github.com/abrensch/brouter"},
    {"name": "Mumble server", "what": "Installed by the Voice plugin, on request, as its makers' container image.", "terms": "BSD 3-Clause", "home": "https://www.mumble.info/"},
    {"name": "MediaMTX", "what": "Installed by the Video relay plugin, on request, as its makers' container image.", "terms": "MIT", "home": "https://github.com/bluenviron/mediamtx"},
    {"name": "Argos Translate models", "what": "Translation models, fetched on request with \"meshfu translate fetch\".", "terms": "Each model's own terms (most are MIT or CC0)", "home": "https://www.argosopentech.com/argospm/index/"},
]


def own_text(name="LICENSE"):
    for path in (os.path.join(HERE, name), os.path.join(os.path.dirname(HERE), name)):
        try:
            with open(path, encoding="utf-8") as fh:
                return fh.read()
        except OSError:
            continue
    return ""


def _license_of(md):
    expr = md.get("License-Expression")
    if expr:
        return expr
    named = [c.split("::")[-1].strip() for c in md.get_all("Classifier") or [] if c.startswith("License ::")]
    return "; ".join(named) or (md.get("License") or "").strip().split("\n")[0][:80] or "not stated by the package"


def plugin_sites():
    """The package folders of the plugins that come with this copy (<plugins>/<id>/<version>/site): since 0.99 a
    plugin's own Python packages (meshtastic, chirp…) are installed there, not beside MeshFu."""
    import glob
    roots = [d for d in os.environ.get("MESHFU_PLUGINS", "").split(":") if d] or (["/app/plugins"] if os.path.isdir("/app/plugins") else [])
    return sorted(p for r in roots for p in glob.glob(os.path.join(r, "*", "*", "site")) if os.path.isdir(p))


def _distributions():
    yield from importlib.metadata.distributions()
    sites = plugin_sites()
    if sites:
        yield from importlib.metadata.distributions(path=sites)


def server_parts(texts=False):
    out = {}
    for d in _distributions():
        md = d.metadata
        name = md.get("Name")
        if not name or name.lower() == "meshfu":
            continue
        urls = md.get_all("Project-URL") or []
        home = md.get("Home-page") or next((u.split(",", 1)[-1].strip() for u in urls if any(k in u.split(",")[0].lower() for k in ("home", "source", "repo"))), "")
        row = {"name": name, "version": d.version, "license": _license_of(md), "home": home}
        if texts:
            found = []
            for f in d.files or []:
                base = os.path.basename(str(f)).lower()
                if ".dist-info" in str(f) and base.split(".")[0].split("-")[0] in TEXT_FILES:
                    try:
                        found.append(f.read_binary().decode("utf-8", "replace").strip())
                    except OSError:
                        pass
            row["text"] = "\n\n".join(t for t in found if t)
        out.setdefault((name.lower(), d.version), row)
    return sorted(out.values(), key=lambda r: (r["name"].lower(), r["version"]))


def page_parts(texts=False):
    try:
        with open(os.path.join(HERE, "page_licenses.json"), encoding="utf-8") as fh:
            rows = json.load(fh)
    except (OSError, ValueError):
        return []
    return rows if texts else [{k: v for k, v in r.items() if k != "text"} for r in rows]


def summary():
    server = server_parts()
    have = {r["name"].lower() for r in server}
    return {"license": LICENSE_NAME, "server": server, "page": page_parts(), "credits": CREDITS, "fetched": FETCHED, "foundations": FOUNDATIONS,
            "conditions": [dict(c, installed=("rns" in have)) for c in CONDITIONS]}


def notices():
    """Everything in one text: MeshFu's license, then each part's name, version, license and the license text it ships.
    This is the file that travels with a copy of MeshFu."""
    out = ["MeshFu: licenses and notices", "=" * 28, "",
           "MeshFu is free software under the %s. Its full text is at the end of this file." % LICENSE_NAME,
           "MeshFu comes with no warranty, to the extent the law allows.", "",
           "It is built with the software listed below, each under its own license, and uses the data credited after that.", ""]
    out += ["Conditions of use that come with a module", "-" * 41, ""]
    for c in CONDITIONS:
        out += ["%s (%s). %s %s" % (c["name"], c["terms"], c["applies"], c["text"]), ""]
    for title, rows in (("In the server (Python packages)", server_parts(True)), ("In the page (JavaScript packages)", page_parts(True))):
        out += ["", title, "-" * len(title), ""]
        for r in rows:
            out += ["%s %s  |  %s%s" % (r["name"], r["version"], r["license"], ("  |  " + r["home"]) if r.get("home") else "")]
        for r in rows:
            head = ["", "", "---- %s %s (%s) ----" % (r["name"], r["version"], r["license"]), ""]
            if r.get("text") or EXTRA_TEXT.get(r["name"].lower()):
                out += head + [r.get("text") or EXTRA_TEXT[r["name"].lower()]]
            else:
                out += head + ["(This package carries no license text of its own in the form it is installed in. Its terms are those named above%s.)" % ((": see " + r["home"]) if r.get("home") else "")]
    out += ["", "", "Data and acknowledgements", "-------------------------", ""]
    for c in CREDITS:
        out += ["%s: %s Terms: %s.%s %s" % (c["name"], c["what"], c["terms"], (" Credit: " + c["credit"] + ".") if c["credit"] else "", c["home"])]
    out += ["", "", "Software MeshFu fetches at a person's request (not part of MeshFu, not shipped with it)", "-" * 84, ""]
    for c in FETCHED:
        out += ["%s: %s Terms: %s. %s" % (c["name"], c["what"], c["terms"], c["home"])]
    exc = own_text("LICENSE-EXCEPTION")
    if exc:
        out += ["", ""] + [exc.rstrip()]
    out += ["", "", "The GNU General Public License, version 3", "-" * 41, "", own_text() or "(The license text was not found beside this copy. It is at https://www.gnu.org/licenses/gpl-3.0.txt)"]
    return "\n".join(out) + "\n"
