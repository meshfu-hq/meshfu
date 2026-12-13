#!/usr/bin/env python3
"""Write docs/API-REFERENCE.md from MeshFu's own routes, so the reference cannot drift from the code.

    .venv/bin/python tools/api_reference.py > docs/API-REFERENCE.md

For every route: method, path, the role it needs (read from its permission check), the plugin it belongs to (its
routes answer 404 while the plugin is disabled), and the first line of its description. tests/test_api_reference.py
fails when the file is out of date.
"""
import inspect, os, re, sys, tempfile

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)
ROLES = ("viewer", "operator", "admin", "simple")


def role_of(endpoint):
    """The role a route asks for: the need("...") behind its `who=` parameter, or "none"."""
    for p in inspect.signature(endpoint).parameters.values():
        dep = getattr(p.default, "dependency", None)
        for cell in (getattr(dep, "__closure__", None) or ()):
            try:
                if cell.cell_contents in ROLES:
                    return cell.cell_contents
            except ValueError:
                pass
    return "none"


def ws_role(endpoint):
    """The role a websocket asks for: its handler checks rank("...") itself (a websocket takes no `who=`); a sign-in
    alone means viewer."""
    m = re.search(r'rank\("(viewer|operator|admin)"\)', inspect.getsource(endpoint))
    return m.group(1) if m else "viewer"


def parts():
    """The route prefixes that belong to a plugin, from PARTS in app.py."""
    src = open(os.path.join(HERE, "meshfu", "api", "app.py"), encoding="utf-8").read()
    m = re.search(r"PARTS = \((.*?)\)\n", src, re.S)
    return re.findall(r'\("(/api/[^"]+)", "([a-z0-9_-]+)"\)', m.group(1)) if m else []


def describe(endpoint):
    """The first paragraph of the route's description; without one, its handler's name, in italics."""
    doc = inspect.getdoc(endpoint) or ""
    first = doc.strip().split("\n\n")[0].replace("\n", " ").strip()
    if not first:
        return "_%s_" % endpoint.__name__.replace("_", " ")
    return first.replace("|", "\\|")


def main(out=sys.stdout):
    from fastapi.routing import APIRoute, APIWebSocketRoute
    from meshfu.api.app import create_app
    from meshfu.config import Config
    app = create_app(Config(data_dir=tempfile.mkdtemp(), demo=True, token="reference"))
    gates = parts()
    rows = []
    for r in app.routes:
        if isinstance(r, APIRoute) and r.path.startswith("/api/"):
            methods = sorted(m for m in r.methods if m not in ("HEAD", "OPTIONS"))
            plugin = next((pid for prefix, pid in gates if r.path == prefix or r.path.startswith(prefix + "/") or r.path.startswith(prefix + "?")), "")
            for m in methods:
                rows.append((r.path.split("/")[2], r.path, m, role_of(r.endpoint), plugin, describe(r.endpoint)))
        elif isinstance(r, APIWebSocketRoute):
            # its own description where the handler has one (the call audio does); these two are written here
            text = describe(r.endpoint) if inspect.getdoc(r.endpoint) else (
                "Live events of a Reticulum radio's node (MeshFu Loom), for its node page at /loom/<radio id>/." if r.path.startswith("/loom/")
                else "Live events; the same sign-in as every route (see API.md).")
            rows.append(("ws", r.path, "WS", ws_role(r.endpoint), "", text))
    order = {"GET": 0, "POST": 1, "PUT": 2, "PATCH": 3, "DELETE": 4, "WS": 5}
    rows.sort(key=lambda x: (x[0], x[1], order.get(x[2], 9)))
    w = out.write
    w("# MeshFu API reference\n\n")
    w("Generated from the code by `tools/api_reference.py`; do not edit by hand. How to use the API (signing in,\n")
    w("tokens, roles, live events, examples) is in [API.md](API.md).\n\n")
    w("**Role** is the least an account needs: `viewer` < `operator` < `admin`; `simple`: only accounts of the simple view's\n")
    w("and the kids' screen's levels (adult, kid); `none` means no sign-in. **Plugin**: the route answers 404 while that\n")
    w("plugin is disabled. A description in italics is the handler's name: that route\n")
    w("has no written description yet. %d routes.\n" % len(rows))
    group = None
    for g, path, m, role, plugin, text in rows:
        if g != group:
            group = g
            w("\n## %s\n\n| Method | Path | Role | Plugin | What it does |\n|---|---|---|---|---|\n" % g)
        w("| %s | `%s` | %s | %s | %s |\n" % (m, path, role, plugin, text))


if __name__ == "__main__":
    main()
