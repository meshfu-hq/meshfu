"""Collects every English sentence a person may see, for translators.

    cd web && node tools/svelte-strings.mjs > /tmp/page.json && cd .. && python tools/lang/strings.py /tmp/page.json > strings.json

With the plugins repository as well (its plugins' names, descriptions, permission reasons, options, screens and
server messages):

    cd web && node tools/svelte-strings.mjs src ../../meshfu-plugins > /tmp/page.json && cd .. && \
        python tools/lang/strings.py /tmp/page.json --plugins ../meshfu-plugins > strings.json

Sources: the page (through the list made by web/tools/svelte-strings.mjs), what the server says (errors, notes,
names of things) and the plugins shipped as single files. A place where a value is put in is written {0}, {1}...
"""
import ast, json, os, re, sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SKIP = re.compile(r"^(SELECT|INSERT|UPDATE|DELETE|CREATE|DROP|ALTER|PRAGMA|BEGIN|WITH)\b|^<\?xml|^<[a-zA-Z_!]|^https?://|^[A-Za-z-]+: [a-z-]+/|^Bearer |^MeshFu \(|%Y|^\s*$")
FORMAT = re.compile(r"%(\([a-z_]+\))?[-+0 #]*\d*(\.\d+)?[sdifrx]")


def wordy(s):
    return re.search(r"[A-Za-z]{2}", re.sub(r"\{\d+\}", "", s)) is not None


def sentence(s):
    t = s.strip()
    if not wordy(t) or SKIP.search(t):
        return False
    if re.fullmatch(r"[A-Z][a-z]{2,}[a-z…:.!?]*", t):
        return True
    if re.match(r"\{\d+\}", t):                 # it starts with a value: "{0} could not be found: {1}"
        # but not a piece of SQL ("{0} IS NOT NULL AND ..."), markup ("{0}<strokeColor ...") or an IRC reply ("{0} :No such room")
        return re.search(r"[A-Za-z]{2,} [A-Za-z(]{2,}", t) is not None and not re.search(r"[<>=]|\bIS (NOT )?NULL\b|^\{\d+\} :", t)
    return re.search(r"[A-Za-z] [A-Za-z(]", t) is not None and re.match(r"[A-Z\"'(»]", t) is not None


def numbered(s):
    n = [0]

    def one(_m):
        n[0] += 1
        return "{%d}" % (n[0] - 1)
    return FORMAT.sub(one, s.replace("%%", "\0")).replace("\0", "%")


def from_python(path, out):
    tree = ast.parse(open(path, encoding="utf-8").read())
    docs = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and node.body and isinstance(node.body[0], ast.Expr) and isinstance(getattr(node.body[0], "value", None), ast.Constant):
            docs.add(id(node.body[0].value))
    for node in ast.walk(tree):
        if isinstance(node, ast.JoinedStr):
            s, n = "", 0
            for part in node.values:
                if isinstance(part, ast.Constant):
                    s += str(part.value)
                    docs.add(id(part))
                else:
                    s += "{%d}" % n
                    n += 1
            if sentence(s):
                out.add(s)
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docs and "\n" not in node.value and len(node.value) < 600:
            s = numbered(node.value)
            if sentence(s):
                out.add(s)


def from_plugin(path, out):
    text = open(path, encoding="utf-8").read()
    for m in re.finditer(r"<!--\s*(name|about):\s*(.+?)\s*-->", text[:3000]):
        out.add(m.group(2).strip())
    for m in re.finditer(r"<!--\s*option:\s*(.+?)\s*-->", text[:6000]):
        for part in m.group(1).split("|"):
            part = part.strip()
            if sentence(part):
                out.add(part)
    scripts = re.findall(r"<script[^>]*>(.*?)</script>", text, re.S)
    body = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", re.sub(r"<!--.*?-->", " ", text, flags=re.S), flags=re.S)
    for piece in re.split(r"<[^>]+>", body):
        piece = " ".join(piece.split())
        if len(piece) > 1 and wordy(piece):
            out.add(piece)
    for m in re.finditer(r"(?:placeholder|title|aria-label)=\"([^\"]+)\"", body):
        out.add(m.group(1))
    for js in scripts:
        for m in re.finditer(r"'((?:[^'\\\n]|\\.)*)'|\"((?:[^\"\\\n]|\\.)*)\"|`((?:[^`\\]|\\.)*)`", js):
            s = next(g for g in m.groups() if g is not None)
            n = [0]

            def one(_m):
                n[0] += 1
                return "{%d}" % (n[0] - 1)
            s = re.sub(r"\$\{[^}]*\}", one, re.sub(r"\\(['\"`])", r"\1", s))
            if sentence(s) and "\\" not in s and "<" not in s:
                out.add(s)


def from_manifest(path, out):
    """A plugin's own words in its manifest: name, description, why it asks for each optional permission, options."""
    m = json.load(open(path, encoding="utf-8"))
    for k in ("name", "about"):
        if isinstance(m.get(k), str) and wordy(m[k]):
            out.add(m[k].strip())
    for o in m.get("optional") or []:
        if isinstance(o, dict) and isinstance(o.get("why"), str) and wordy(o["why"]):
            out.add(o["why"].strip())
    for o in m.get("options") or []:
        for k in ("label", "help", "about", "placeholder"):
            if isinstance(o.get(k), str) and wordy(o[k]):
                out.add(o[k].strip())
        for c in o.get("choices") or []:
            if isinstance(c, list) and len(c) > 1 and isinstance(c[1], str) and wordy(c[1]):
                out.add(c[1].strip())


def from_plugins_repo(root, out):
    for name in sorted(os.listdir(root)):
        folder = os.path.join(root, name)
        if not os.path.isfile(os.path.join(folder, "meshfu-plugin.json")):
            continue
        from_manifest(os.path.join(folder, "meshfu-plugin.json"), out)
        for sub, _d, names in os.walk(folder):
            if "__pycache__" in sub or os.sep + "tests" in sub or "node_modules" in sub:
                continue
            for n in sorted(names):
                p = os.path.join(sub, n)
                if n.endswith(".py"):
                    from_python(p, out)
                elif n == "index.html" and os.path.basename(sub) == "page" and not os.path.isdir(os.path.join(folder, "page-src")):
                    from_plugin(p, out)              # a hand-written page; built ones are read from page-src


def main():
    args = sys.argv[1:]
    plugins = None
    if "--plugins" in args:
        i = args.index("--plugins")
        plugins = args[i + 1]
        del args[i:i + 2]
    page = set(json.load(open(args[0], encoding="utf-8"))) if args else set()
    out = set(page)
    if plugins:
        from_plugins_repo(os.path.abspath(plugins), out)
    for folder, _d, names in os.walk(os.path.join(ROOT, "meshfu")):
        if "static" in folder or "__pycache__" in folder:
            continue
        for n in sorted(names):
            p = os.path.join(folder, n)
            if n.endswith(".py"):
                from_python(p, out)
            elif n.endswith(".html") and os.path.basename(folder) == "plugins":
                from_plugin(p, out)
    # one letter is kept only from the page's list, where it was handed to t() on purpose (compass points: N, E, S, W)
    out = sorted(" ".join(s.split()) for s in out if (1 < len(s.strip()) or s in page) and len(s.strip()) < 700)
    json.dump(sorted(set(out)), sys.stdout, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main()
