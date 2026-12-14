"""Setting up SifuTAK in one go: the parts that make it (built-in features and official plugins), what each is, whether
it is here and enabled, and installing and enabling the ones an administrator ticks (the "Install SifuTAK" button in the
Plugin manager, with its tick list and its optional guided setup).

The parts are listed here by id, because a plugin that is not installed yet says nothing of itself until it is, and the
release lists of older versions do not say which plugins belong to SifuTAK. A plugin is installed from this machine's
plugin store or the project's release (plugin_host/getter.py: signed files only) and enabled with what it requires;
its optional permissions are allowed only when the administrator asks for that. Nothing a part does by itself is
switched on: each part's own settings stay off, as they start.
"""

# the parts, in the order the page lists them, with the group each is shown under
SERVER = ("takdevices",)
PLUGINS = ("tak-mesh", "tak-tracks", "tak-hazards", "tak-sensors", "tak-replay", "tak-casualty", "tak-contacts",
           "tak-terrain", "tak-coverage", "tak-drones")
MORE = ("provision", "weather")                  # not SifuTAK's own, but offered with it: device kits and sheets, weather maps
OUTSIDE = ("takserver", "takadmin", "otsadmin", "ftsadmin")
MEDIA = ("voice", "video")
TESTING = ("takstress",)
GROUPS = (("server", SERVER), ("plugins", PLUGINS), ("more", MORE), ("outside", OUTSIDE), ("media", MEDIA), ("testing", TESTING))
# what "Recommended" ticks: the server part and the plugins that need nothing beyond what MeshFu already has
RECOMMENDED = ("takdevices", "tak-mesh", "tak-tracks", "tak-hazards", "tak-sensors", "tak-replay", "tak-casualty",
               "tak-contacts", "tak-terrain", "tak-coverage")
# other plugins a part works with (its manifest's uses), for when it is not installed yet and cannot say so itself
WORKS_WITH = {"tak-coverage": ("coverage",), "tak-terrain": ("coverage", "plan"), "tak-casualty": ("teams",)}
# names and descriptions of parts that are not on this machine and not in its release list (shown until installed)
KNOWN = {
    "tak-mesh": ("TAK over the mesh", "TAK devices at two MeshFu sites see each other and chat over one private mesh channel."),
    "tak-tracks": ("Tracks to TAK", "Aircraft, ships, APRS stations and tracker feeds MeshFu has, as moving markers on TAK maps."),
    "tak-hazards": ("Hazards to TAK", "Weather warnings, earthquakes, wildfire outlines, river gauges and weather radio alerts on TAK maps."),
    "tak-sensors": ("Sensors to TAK", "Readings from mesh nodes and wireless sensors as markers on TAK maps."),
    "tak-replay": ("TAK record and replay", "Keeps what TAK devices report, replays it on MeshFu's map, and downloads it as GPX or KML."),
    "tak-casualty": ("Casualty and ICS to TAK", "Casualty reports from TAK apps, triage markers, and ICS forms shared with TAK devices."),
    "tak-contacts": ("Contacts beyond the mesh", "People reached by SMS, email, satellite or a mesh node, as contacts TAK users can write to."),
    "tak-terrain": ("Elevation and maps for TAK", "Elevation files, map sources and offline maps shared with TAK devices."),
    "tak-coverage": ("Coverage to TAK", "Where the mesh is estimated to hear, as an overlay on TAK maps."),
    "tak-drones": ("Drones", "Remote ID drones as markers, your own drone by MAVLink, and a control framework for one pilot."),
    "coverage": ("Coverage estimate", "Estimates where each node's signal reaches from the terrain."),
    "plan": ("Plan and print", "Plans routes and makes map files and printouts."),
    "teams": ("Teams and incidents", "Check-ins, patients and ICS forms for an incident."),
    "weather": ("Weather", "Rain radar, temperature, wind, warnings and forecasts on the map."),
}


def all_ids():
    return [i for _, ids in GROUPS for i in ids]


def survey(features, host, catalog, dark=False):
    """Every part and every plugin a part works with: [{id, name, about, group, kind (feature | plugin), installed,
    enabled, available (here, or in the release list), works_with, optional: [{scope, why}], recommended}].
    features: the built-in features as services/plugins.py lists them; host: the plugin host; catalog: the getter's
    {id: row}."""
    feats = {f["id"]: f for f in features}
    out, helpers = [], []
    for group, ids in GROUPS:
        for pid in ids:
            if pid in feats:
                f = feats[pid]
                out.append({"id": pid, "name": f["name"], "about": f["about"], "group": group, "kind": "feature", "installed": True,
                            "enabled": bool(f["enabled"]), "available": True, "works_with": [], "optional": [], "recommended": pid in RECOMMENDED})
            else:                                    # a plugin (one of SifuTAK's own, or one offered with it)
                row = _plugin_row(pid, group, host, catalog)
                out.append(row)
                helpers += [h for h in row["works_with"] if h not in helpers]
    for pid in helpers:                              # what the ticked parts work with, listed after them
        row = _plugin_row(pid, "helpers", host, catalog)
        row["recommended"] = False
        out.append(row)
    return out


def _plugin_row(pid, group, host, catalog):
    e = host.entries.get(pid)
    m = e.manifest if e is not None else {}
    c = catalog.get(pid) or {}
    name, about = KNOWN.get(pid, (pid, ""))
    opt = [{"scope": o.get("scope"), "why": o.get("why") or ""} for o in m.get("optional", []) if isinstance(o, dict) and o.get("scope")]
    works = [x for x in list(m.get("uses", [])) + list(m.get("depends", [])) if x] if m else list(WORKS_WITH.get(pid, ()))
    return {"id": pid, "name": m.get("name") or c.get("name") or name, "about": m.get("about") or c.get("about") or about, "group": group, "kind": "plugin",
            "installed": e is not None and not e.reason, "enabled": bool(e is not None and host.enabled(pid)), "available": e is not None or bool(c),
            "problem": (e.reason or "") if e is not None else "", "works_with": [w for w in works if w in WORKS_WITH.get(pid, ())],      # helpers only, not radio kinds
            "optional": opt, "recommended": pid in RECOMMENDED}
