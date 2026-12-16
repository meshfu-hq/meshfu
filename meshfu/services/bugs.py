"""Report a bug: what a person saw, with what the server knows about itself at that moment, in one file to pass on.

Anyone signed in can file a report. It is kept in the data folder (bugs/) for the administrator, who downloads it and
sends it to whoever is helping, for example as an attachment to an issue. MeshFu itself sends it nowhere.

A report is a zip of: issue.md (the whole report as one Markdown document, laid out to paste into a GitHub
issue), report.txt (the person's words), page.json (what the page knew: its build, the browser, the
screen open, errors the page ran into), snapshot.json (versions, radio states, row counts, settings) and log.txt (the
server log held in memory). The server log, the log file and the snapshot are for the administrator only: when
someone else files a report, the full report is kept for the administrator and its author can download only a copy
with their own words, what the page knew and the GitHub document without the log, the snapshot or the radio details.
Before anything is written, text is scrubbed of what looks like a key, a password, a
token, a channel link or a position, and, unless asked otherwise, of network addresses. Scrubbing is by pattern and
can miss things: the file says so, and it is meant to be read before it is sent on.
"""
import io, json, os, re, secrets, time, zipfile
from urllib.parse import quote

KEEP, MAX_TEXT, MAX_PAGE = 30, 6000, 40000
ISSUES = "https://github.com/meshfu-hq/meshfu/issues/new"
ID = re.compile(r"^[0-9]{8}-[0-9]{6}-[0-9a-f]{6}$")
_SCRUBS = [
    (re.compile(r"(?i)\b(bearer|basic)\s+[^\s\",;]+"), r"\1 [removed]"),
    (re.compile(r"(https?://meshtastic\.org/e/\S*|meshcore://\S+|tak://\S+|lxmf?://\S+)", re.I), "[link removed]"),
    (re.compile(r"(?i)\b(pass(?:word|phrase|code|wd)?|token|secret|psk|api[_-]?key|key|authorization|bearer|cookie)(\"?\s*[=:]\s*\"?|\s+)(?!\[)[^\s\",;]{4,}"), r"\1\2[removed]"),
    # in plain words: "my password is hunter22", "the token was abc123", "PIN is 4711"
    (re.compile(r"(?i)\b(pass(?:word|phrase|code|wd)?|token|secret|pin|psk|api[_-]?key|key)(\s+(?:is|was|=|:)\s+[\"']?)(?!\[)[^\s\",;']{3,}"), r"\1\2[removed]"),
    (re.compile(r"\b[0-9a-fA-F]{32,}\b"), "[hex removed]"),
    (re.compile(r"(?<![A-Za-z0-9+/_-])(?=[A-Za-z0-9+/_-]*[0-9])(?=[A-Za-z0-9+/_-]*[a-z])(?=[A-Za-z0-9+/_-]*[A-Z])[A-Za-z0-9+/_-]{28,}={0,2}"), "[key-like text removed]"),
    (re.compile(r"-?\b\d{1,3}\.\d{4,}\b"), "[position]"),
]
_ADDRESSES = [(re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b"), "[address]"), (re.compile(r"\b(?:[0-9a-fA-F]{2}:){5}[0-9a-fA-F]{2}\b"), "[hardware address]"),
              (re.compile(r"\b(?:[0-9a-fA-F]{1,4}:){3,7}[0-9a-fA-F]{1,4}\b"), "[address]")]


class BugError(Exception):
    pass


ISSUE_MAX = 60000                                   # GitHub refuses an issue body over 65,536 characters


def _block(text, lang="text"):
    """A fenced block that text containing ``` cannot break out of."""
    fence = "````" if "```" in text else "```"
    return "%s%s\n%s\n%s" % (fence, lang, text.rstrip("\n"), fence)


def _cell(v):
    return str(v if v not in (None, "") else "unknown").replace("|", "\\|").replace("\n", " ")[:300]


def issue_markdown(rid, about, parts, page, snap, log, addresses_hidden):
    """The report as one GitHub issue: (title, Markdown body). Everything passed in is already scrubbed.
    With log=None (the copy for an author who is not an administrator) the log, snapshot and radio details are left out."""
    what = parts[0][1]
    title = "Bug: " + (" ".join(what.split())[:80] or "report %s" % rid)
    radios = snap.get("radios") or []
    env = [("MeshFu", about.get("version")), ("Page build", page.get("build") or about.get("build")), ("System", about.get("system")),
           ("Python", about.get("python")), ("Browser", page.get("browser")), ("Window", page.get("window")),
           ("Screen open", page.get("screen")), ("Language", page.get("language") or "en")]
    if log is not None:
        env += [("Gone dark", "yes" if snap.get("dark") else "no"), ("Radios", "; ".join("%s %s (%s, %s nodes, restarted %s times)" % (r.get("id"), r.get("protocol"), r.get("state") or "stopped", r.get("nodes"), r.get("restarts"))
                                for r in radios) or "none"),
           ("Plugins on", ", ".join(snap.get("plugins") or []) or "none")]
    out = ["<!-- Made by MeshFu's Report a bug, report %s. Read it before posting: secrets are removed by pattern, which can miss things. -->" % rid, ""]
    for head, text in parts:
        out += ["### " + head, "", text or "_(nothing written)_", ""]
    out += ["### Environment", "", "| | |", "|---|---|"] + ["| %s | %s |" % (k, _cell(v)) for k, v in env] + [""]
    trouble = [t for t in (page.get("trouble") or []) if isinstance(t, dict)][-15:]
    if trouble:
        out += ["### Errors the page ran into", "", _block("\n".join("%s %s: %s" % (time.strftime("%H:%M:%S", time.localtime(t.get("t") or 0)), t.get("kind"), t.get("text")) for t in trouble)), ""]
    if log is None:
        tail = "_Text that looked like a key, password, token, channel link or position was replaced, and so were network addresses. The administrator of this MeshFu server keeps the full report, with the server log and snapshot._"
        return title, ("\n".join(out) + "\n---\n" + tail + "\n")[:ISSUE_MAX]
    errs = [r for r in radios if r.get("error")]
    if errs:
        out += ["### Radio errors", "", _block("\n".join("%s: %s" % (r.get("id"), r.get("error")) for r in errs)), ""]
    head = "\n".join(out)
    tail = ["", "---", "_Text that looked like a key, password, token, channel link or position was replaced%s. The full log and snapshot are in the report's zip file (meshfu-bug-%s.zip), which can be attached here._"
            % (", and so were network addresses" if addresses_hidden else "; network addresses were left in", rid)]
    snap_text = json.dumps({k: snap.get(k) for k in ("about", "radios", "rows", "dark", "plugins")}, indent=1, default=str)[:8000]
    room = ISSUE_MAX - len(head) - len(snap_text) - 600
    lines = log.rstrip("\n").split("\n")[-200:]
    while lines and sum(len(x) + 1 for x in lines) > room:
        lines = lines[len(lines) // 4 + 1:]
    body = head + "\n".join([
        "<details><summary>Server log (last %d lines)</summary>" % len(lines), "", _block("\n".join(lines)), "", "</details>", "",
        "<details><summary>Snapshot: versions, radio states, row counts</summary>", "", _block(snap_text, "json"), "", "</details>"] + tail) + "\n"
    return title, body[:ISSUE_MAX]


def scrub(text, addresses=True):
    """The text without what looks like a secret or a position; with addresses=True also without network addresses."""
    text = str(text)
    for pattern, put in _SCRUBS + (_ADDRESSES if addresses else []):
        text = pattern.sub(put, text)
    return text


def scrub_all(value, addresses=True):
    """scrub() over every string inside lists and dicts; a value under a name that says secret is dropped whole."""
    if isinstance(value, dict):
        return {k: ("[removed]" if re.search(r"(?i)pass|token|secret|psk|key_b64|\bkey\b", str(k)) and isinstance(v, (str, bytes)) else scrub_all(v, addresses)) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [scrub_all(v, addresses) for v in value]
    return scrub(value, addresses) if isinstance(value, str) else value


class Bugs:
    def __init__(self, data_dir, upkeep):
        self.dir, self.upkeep = (os.path.join(data_dir, "bugs") if data_dir else ""), upkeep

    def _index(self):
        try:
            with open(os.path.join(self.dir, "index.json"), encoding="utf-8") as fh:
                return json.load(fh)
        except (OSError, ValueError):
            return []

    def _save(self, rows):
        path = os.path.join(self.dir, "index.json")
        with open(os.open(path + ".new", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as fh:
            json.dump(rows, fh)
        os.replace(path + ".new", path)

    def list(self, name=None):
        """Reports, newest first; with a name, that person's own only."""
        # titles are scrubbed again as they are read: a report made before a scrub rule was added keeps nothing it would now remove
        return [dict(r, title=scrub(r.get("title", ""), False)) for r in self._index() if name is None or r["by"] == name]

    def report(self, who, body, about):
        """Make and keep a report. Returns its row: {id, t, by, role, title, bytes}."""
        if not self.dir:
            raise BugError("This server keeps nothing on disk, so it cannot keep a report.")
        what = str(body.get("what") or "").strip()[:MAX_TEXT]
        if len(what) < 10:
            raise BugError("Say what went wrong, in a sentence or more.")
        admin = who.get("role") == "admin"
        hide = body.get("hide_addresses", True) is not False or not admin     # only an administrator may keep addresses in
        page = body.get("page") if isinstance(body.get("page"), dict) else {}
        if len(json.dumps(page, default=str)) > MAX_PAGE:
            page = {"note": "what the page sent was too large and was left out"}
        now = time.time()
        rid = "%s-%s" % (time.strftime("%Y%m%d-%H%M%S", time.localtime(now)), secrets.token_hex(3))
        parts = [("What went wrong", what), ("Steps before it happened", str(body.get("steps") or "").strip()[:MAX_TEXT]), ("What I expected", str(body.get("expected") or "").strip()[:MAX_TEXT])]
        text = "MeshFu bug report %s\nMeshFu %s, page build %s, %s, Python %s\nFiled by a person signed in as: %s\n\n" % (
            rid, about.get("version"), about.get("build") or "unknown", about.get("system"), about.get("python"), who["role"])
        text += "".join("## %s\n%s\n\n" % (h, scrub(t, hide) or "(nothing written)") for h, t in parts)
        snap = scrub_all(self.upkeep.snapshot(about), hide)
        snap.pop("log", None)                               # the log is its own file
        log = scrub(self.upkeep.log_text(), hide)
        title, issue = issue_markdown(rid, about, [(h, scrub(t, hide)) for h, t in parts], scrub_all(page, hide), snap, log, hide)
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("README.txt", "MeshFu bug report %s.\n\nissue.md       the report as one document, ready to paste into a GitHub issue\nreport.txt     what the person wrote\npage.json      what the page knew: build, browser, screen, errors it ran into\n"
                       "snapshot.json  versions, radio states, row counts, settings\nlog.txt        the server log held in memory (it starts again at every restart)\n"
                       "log-file.txt   the end of the log kept on disk, when that is enabled\n\n"
                       "Before this was written, text that looked like a key, password, token, channel link or position was replaced%s.\n"
                       "That is done by pattern and can miss things. The log and the report can name radios, nodes and people.\nREAD IT BEFORE YOU SEND IT ON.\n" % (
                           rid, ", and so were network addresses" if hide else "; network addresses were left in, as asked"))
            z.writestr("issue.md", issue)
            z.writestr("report.txt", text)
            z.writestr("page.json", json.dumps(scrub_all(page, hide), indent=1, default=str))
            z.writestr("snapshot.json", json.dumps(snap, indent=1, default=str))
            z.writestr("log.txt", log)
            kept = self._file_log()
            if kept:                                        # the log from before the last restart, when it is kept in a file
                z.writestr("log-file.txt", scrub(kept, hide))
        os.makedirs(self.dir, mode=0o700, exist_ok=True)
        with open(os.open(os.path.join(self.dir, rid + ".zip"), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as fh:
            fh.write(buf.getvalue())
        if not admin:                                       # the author's own copy: the log and snapshot are for the administrator only
            _, own_issue = issue_markdown(rid, about, [(h, scrub(t, hide)) for h, t in parts], scrub_all(page, hide), {}, None, hide)
            own = io.BytesIO()
            with zipfile.ZipFile(own, "w", zipfile.ZIP_DEFLATED) as z:
                z.writestr("README.txt", "MeshFu bug report %s (your copy).\n\nissue.md       the report as one document, ready to paste into a GitHub issue\nreport.txt     what you wrote\n"
                           "page.json      what the page knew: build, browser, screen, errors it ran into\n\nThe administrator of this MeshFu server keeps the full report, with the server log and snapshot.\n"
                           "Text that looked like a key, password, token, channel link, position or network address was replaced. That is done by pattern and can miss things.\nREAD IT BEFORE YOU SEND IT ON.\n" % rid)
                z.writestr("issue.md", own_issue)
                z.writestr("report.txt", text)
                z.writestr("page.json", json.dumps(scrub_all(page, hide), indent=1, default=str))
            with open(os.open(os.path.join(self.dir, rid + "-own.zip"), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as fh:
                fh.write(own.getvalue())
        row = {"id": rid, "t": now, "by": who["name"], "role": who["role"], "title": " ".join(scrub(what, hide).split())[:90], "bytes": len(buf.getvalue()), "issue_title": title}
        rows = [row] + self._index()
        for old in rows[KEEP:]:
            self._unlink(old["id"])
        self._save(rows[:KEEP])
        self.upkeep.note("info", "bug report %s filed" % rid, "bugs")
        return row

    def issue(self, rid, name=None):
        """The GitHub issue document of a report: {title, markdown, url}, or None."""
        path = self.path(rid, name)
        if not path:
            return None
        with zipfile.ZipFile(path) as z:
            if "issue.md" not in z.namelist():
                return None                                 # a report made before the document existed
            body = z.read("issue.md").decode()
        title = next((r.get("issue_title") for r in self._index() if r["id"] == rid), None) or "Bug report %s" % rid
        return {"title": title, "markdown": body, "url": ISSUES + "?title=" + quote(title)}

    def _file_log(self, most=400000):
        """The end of the log kept on disk (Settings, Server), or "" when none is kept."""
        try:
            path = self.upkeep._log_path()
            with open(path, "rb") as fh:
                fh.seek(max(0, os.path.getsize(path) - most))
                return fh.read().decode("utf-8", "replace")
        except OSError:
            return ""

    def _unlink(self, rid):
        for end in (".zip", "-own.zip"):
            try:
                os.unlink(os.path.join(self.dir, rid + end))
            except OSError:
                pass

    def path(self, rid, name=None):
        """The file of a report, or None: unknown, or (with a name) not that person's. With a name (someone who is not an
        administrator) it is the author's own copy, without the log and snapshot; a report from before such copies has none."""
        row = next((r for r in self._index() if r["id"] == rid), None) if ID.match(rid or "") else None
        path = os.path.join(self.dir, rid + (".zip" if name is None else "-own.zip")) if row and (name is None or row["by"] == name) else ""
        return path if path and os.path.isfile(path) else None

    def remove(self, rid):
        if ID.match(rid or ""):
            self._unlink(rid)
            self._save([r for r in self._index() if r["id"] != rid])
