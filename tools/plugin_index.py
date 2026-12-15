"""Writes meshfu/plugin_index.json: every official plugin, so the Plugin manager lists them all even with no internet
and no plugin store (a Lite install shows the rest as "Not installed"; installing one then needs either).
Run at each release, from the plugins repository the release is built from:
    python tools/plugin_index.py ../meshfu-plugins > meshfu/plugin_index.json"""
import json, os, sys

KEEP = ("id", "name", "about", "version", "kind", "requires", "optional", "icon", "bundle", "lite")


def main(root):
    out = []
    for d in sorted(os.listdir(root)):
        f = os.path.join(root, d, "meshfu-plugin.json")
        if not os.path.isfile(f):
            continue
        m = json.load(open(f, encoding="utf-8"))
        row = {k: m[k] for k in KEEP if k in m}
        row["optional"] = [o if isinstance(o, dict) else {"scope": str(o), "why": ""} for o in row.get("optional") or []]
        out.append(row)
    json.dump(out, sys.stdout, ensure_ascii=False, indent=1)
    sys.stdout.write("\n")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "../meshfu-plugins")
