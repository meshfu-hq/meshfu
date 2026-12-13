"""The web interface TAK apps call on their server beside the event stream ("Marti"), as far as SifuTAK answers it:
files handed from one device to another or kept for all (data packages, photos), who is connected, and the few
questions an app asks of any server it connects to. services/tak_http.py is the door, services/tak_files.py the shelf.

How a file travels between two devices through a server: the sender asks whether the server has the file already
(missionquery, by its SHA-256), uploads it if not (missionupload), and then sends the other device an event on the
stream that names the file's address here (services/tak.py passes it on to that device only). The receiver fetches it
(content). A file marked "public" is also in the list every device can ask for (search).

Paths, field names and the exact form of each answer are the ones TAK apps check for; they are not MeshFu's to
choose. They were taken from the published source of the official TAK Server and of ATAK and compared with two other
open servers (the reading, with file and line for each, is in the project's research notes). Besides the files, an
app asks a few things by itself each time it connects (the server's version, who is connected, its groups, a device
profile): each gets the answer that keeps the app quiet.
"""
import json, mmap, os, re, tempfile, time

from .tak_files import FileError, FILE_MOST, HASH, clean_name
from .tak_http import Reply

UPLOAD_PATHS = ("/Marti/sync/missionupload", "/Marti/sync/upload")
API_VERSION = "3"
GROUP = "__ANON__"                                 # the one group every device here is in, as on a TAK server without groups


def _json(data, status=200):
    return Reply(status, json.dumps(data), kind="application/json")


def _iso(t):
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(t)) + ".000Z"


def file_part(body_path, content_type, field="assetfile"):
    """The file inside a multipart/form-data upload, written to a new file beside it: (path, filename), or None when
    there is no such part. The body is searched in place (it is never read into memory whole)."""
    m = re.search(r'boundary="?([^";,\s]+)"?', content_type or "", re.I)
    if not m or os.path.getsize(body_path) == 0:
        return None
    edge = b"--" + m.group(1).encode("latin-1")
    with open(body_path, "rb") as fh, mmap.mmap(fh.fileno(), 0, access=mmap.ACCESS_READ) as mm:
        at = mm.find(edge)
        while at >= 0:
            head_end = mm.find(b"\r\n\r\n", at)
            if head_end < 0 or head_end - at > 8192:
                return None
            head = mm[at + len(edge):head_end].decode("utf-8", "replace")
            start = head_end + 4
            end = mm.find(b"\r\n" + edge, start)
            while end >= 0 and mm[end + 2 + len(edge):end + 4 + len(edge)] not in (b"--", b"\r\n"):
                end = mm.find(b"\r\n" + edge, end + 2)     # the same bytes inside the file: a part ends only where "--" or a new line follows
            if end < 0:
                return None
            disp = re.search(r"content-disposition:[^\r\n]*", head, re.I)
            name = re.search(r'\bname="([^"]*)"', disp.group(0)) if disp else None
            if name and (name.group(1) == field or "filename=" in disp.group(0)):
                fn = re.search(r'filename="([^"]*)"', disp.group(0))
                fd, out = tempfile.mkstemp(prefix="up-part-", dir=os.path.dirname(body_path))
                with os.fdopen(fd, "wb") as dst:
                    pos = start
                    while pos < end:
                        dst.write(mm[pos:min(end, pos + (1 << 20))])
                        pos += 1 << 20
                return out, (fn.group(1) if fn else "")
            at = mm.find(edge, end + 2)
    return None


class TakApi:
    def __init__(self, files, devices, version, node="meshfu"):
        """files: tak_files.Files. devices(): the devices connected now, as the stream knows them
        [{uid, callsign, team, role, app, last, since}]."""
        self.files, self.devices, self.version, self.node = files, devices, version, node
        self.changed = lambda: None                       # called when the shelf changed (the page shows it)

    def most_body(self, req):
        return FILE_MOST + 64 * 1024 if req.path in UPLOAD_PATHS and req.method in ("POST", "PUT") else 256 * 1024

    def _base(self, req):
        host = (req.header("host") or "").strip()
        return "%s://%s" % (self.scheme, host) if host else ""

    scheme = "https"

    def _wrap(self, kind, data):
        return _json({"version": API_VERSION, "type": kind, "data": data, "nodeId": self.node})

    # ---- one request
    def handle(self, req):
        path, m = req.path.rstrip("/") or "/", req.method
        try:
            if m in ("GET", "HEAD"):
                if path == "/Marti/api/version":             # only asked when the next one is missing; the app looks for the words "TAK Server" in it
                    return Reply(200, "SifuTAK %s (MeshFu), speaking the TAK Server interface" % self.version)
                if path == "/Marti/api/version/config":
                    return self._wrap("ServerConfig", {"version": "SifuTAK %s (MeshFu)" % self.version, "api": API_VERSION, "hostname": (req.header("host") or "").rsplit(":", 1)[0]})
                if path == "/Marti/api/clientEndPoints":     # one item the app cannot read fails its whole list: only devices that are fully known
                    return self._wrap("com.bbn.marti.remote.ClientEndpoint", [{"callsign": d["callsign"], "uid": d["uid"], "username": d.get("cert") or "", "team": d.get("team") or "",
                                                                               "role": d.get("role") or "", "lastEventTime": _iso(d.get("last") or d.get("since") or time.time()),
                                                                               "lastStatus": "Connected", "groups": [GROUP]}
                                                                              for d in self.devices() if d.get("uid") and d.get("callsign")])
                if path == "/Marti/api/groups/all":
                    return self._wrap("com.bbn.marti.remote.groups.Group", [{"name": GROUP, "direction": way, "created": "2026-01-01", "type": "SYSTEM", "bitpos": 2, "active": True}
                                                                            for way in ("IN", "OUT")])
                if path == "/Marti/api/device/profile/connection" or path.startswith("/Marti/api/device/profile/tool/") or path == "/Marti/api/tls/profile/enrollment":
                    return Reply(204, "")                    # no profile to hand out: said so, or the app shows an error
                if path == "/Marti/api/contacts/all":
                    return _json([{"uid": d.get("uid"), "callsign": d.get("callsign") or "", "team": d.get("team") or "", "role": d.get("role") or "", "takv": d.get("app") or "",
                                   "notes": "", "filterGroups": None} for d in self.devices() if d.get("uid")])
                if path == "/Marti/sync/missionquery":
                    return self._query(req)
                if path == "/Marti/sync/content":
                    return self._content(req)
                if path == "/Marti/sync/search":
                    return self._search(req)
                tool = re.fullmatch(r"/Marti/api/sync/metadata/([0-9a-fA-F]{64})/tool", path)
                if tool:
                    got = self.files.get(tool.group(1))
                    return Reply(200, got[1].get("tool", "private")) if got else Reply(404, "There is no such file here.")
            elif m in ("POST", "PUT") and path in UPLOAD_PATHS:
                return self._upload(req)
            elif m == "PUT":
                tool = re.fullmatch(r"/Marti/api/sync/metadata/([0-9a-fA-F]{64})/tool", path)
                if tool:
                    self.files.set_tool(tool.group(1), (req.body or b"").decode("utf-8", "replace"))
                    self.changed()
                    return Reply(200, "")
        except FileError as e:
            return Reply(e.status, str(e))
        return Reply(404, "This server has nothing at that address.")

    def _address(self, req, digest):
        return "%s/Marti/sync/content?hash=%s" % (self._base(req), digest)

    def _query(self, req):
        digest = (req.query.get("hash") or "").lower()
        if not HASH.match(digest) or not self.files.has(digest):
            return Reply(404, "There is no such file here.")
        return Reply(200, self._address(req, digest))

    def _content(self, req):
        got = self.files.get(req.query.get("hash") or req.query.get("uid") or "")
        if not got:
            return Reply(404, "There is no such file here.")
        path, row = got
        name = clean_name(row.get("name")).replace('"', "")
        try:                                              # a download taken up again where it stopped
            start = min(max(0, int(req.query.get("offset") or 0)), row["size"])
        except ValueError:
            start = 0
        return Reply(200, file=path, start=start, kind=row.get("mime") or "application/octet-stream",
                     headers={"Content-Disposition": 'inline; filename="%s"' % name.encode("ascii", "replace").decode(), "api-version": API_VERSION})

    def _search(self, req):
        words = [w for w in (req.query.get("keywords") or "").lower().replace(",", " ").split() if w]
        rows = []
        for r in self.files.list(public_only=(req.query.get("tool") or "public").lower() == "public"):
            keys = [k.lower() for k in r.get("keywords") or []]
            if words and not any(w in keys for w in words):
                continue
            rows.append(self._meta(r))
        return _json({"resultCount": len(rows), "results": rows})

    @staticmethod
    def _meta(r):
        """A kept file as TAK apps read it. PrimaryKey must be a whole number: it is one made from the file's hash."""
        return {"UID": r["hash"], "Hash": r["hash"], "PrimaryKey": int(r["hash"][:7], 16), "Name": r["name"], "Size": r["size"], "MIMEType": r.get("mime") or "application/octet-stream",
                "SubmissionDateTime": _iso(r["t"]), "SubmissionUser": r.get("creator") or r.get("device") or "", "CreatorUid": r.get("creator_uid") or "",
                "Keywords": list(r.get("keywords") or []), "Tool": r.get("tool") or "private", "EXPIRATION": -1}

    def _upload(self, req):
        if not req.body_path:
            return Reply(400, "No file came with that.")
        said, part = (req.query.get("hash") or "").lower(), None
        if said and not HASH.match(said):
            return Reply(400, "That is not a file's SHA-256.")
        path, name = req.body_path, req.query.get("filename") or req.query.get("name") or ""
        kind = req.header("content-type").lower()
        try:
            if "multipart/form-data" in kind:
                part = file_part(req.body_path, req.header("content-type"))
                if not part:
                    return Reply(400, "No file came with that.")
                path, name = part[0], name or part[1]
            elif "zip" in kind and name and "." not in name:
                name += ".zip"                             # one TAK app names a data package without its ending
            uid = req.query.get("creatorUid") or req.query.get("CreatorUid") or req.query.get("uid") or ""
            who = next((d for d in self.devices() if d.get("uid") == uid), None) if uid else None
            keywords = [k for k in (req.query.get("keywords") or "missionpackage").replace(",", " ").split() if k]
            row = self.files.take(path, name, said, creator_uid=uid, creator=(who or {}).get("callsign") or "", device=req.device, keywords=keywords)
        finally:
            if part and os.path.exists(part[0]):
                os.remove(part[0])
        self.changed()
        if req.path.rstrip("/") == "/Marti/sync/upload":   # this path answers what was stored; the other one, the file's address and nothing more
            return _json(self._meta(row))
        return Reply(200, self._address(req, row["hash"]))  # no line end after it: the app hands this text on as it is
