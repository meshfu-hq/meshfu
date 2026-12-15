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
    {"name": "Country bounding boxes", "what": "The area of each country in Download a region (country_bounds.json), from country-bounding-boxes by Anders Sandström, extracted from Natural Earth (110m cultural vectors, admin 0).",
     "terms": "The Unlicense (public domain); Natural Earth: public domain", "credit": "Natural Earth", "home": "https://github.com/sandstrom/country-bounding-boxes"},
    {"name": "US state outlines", "what": "The area of each US state, the District of Columbia and Puerto Rico in Download a region (district_bounds.json), from the US Census Bureau's 2023 cartographic boundary files.",
     "terms": "Public domain (US Government work)", "credit": "US Census Bureau", "home": "https://www.census.gov/geographies/mapping-files/time-series/geo/cartographic-boundary.html"},
    {"name": "Mesh-Tac-Toe", "what": "The tic-tac-toe plugin follows the message format of the Mesh-Tac-Toe app so that the two can play each other. No code of the app is in MeshFu.",
     "terms": "GNU General Public License, version 3", "credit": "Message format by SpecFive (specfive.com)", "home": "https://github.com/dev-specfive/Mesh-Tac-Toe"},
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
    return {"license": LICENSE_NAME, "server": server, "page": page_parts(), "credits": CREDITS, "fetched": FETCHED,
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
