import io, json, os, zipfile

import pytest
from fastapi.testclient import TestClient
from meshfu.api.app import create_app
from meshfu.config import Config
from meshfu.services.bugs import scrub, scrub_all

H = {"Authorization": "Bearer tok"}
HEX, B64 = "0123456789abcdef" * 2, "Zm9vYmFyQmF6MTIzNDU2Nzg5MGFiY2RlZmdoaWo="


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(Config(data_dir=str(tmp_path), demo=True, token="tok"))) as c:
        yield c


def test_scrub_plain_words():
    out = scrub("my password is Xy9kQ2abcd and the PIN is 4711, the token was abc123; a token of thanks; the keyboard is fine")
    assert "Xy9kQ2abcd" not in out and "4711" not in out and "abc123" not in out and "a token of thanks" in out and "keyboard is fine" in out


def test_scrub():
    out = scrub("login password=hunter22 ok; psk: abcd1234 at 10.1.2.3 from aa:bb:cc:dd:ee:ff pos 12.345678, -98.765432 key %s b64 %s link https://meshtastic.org/e/#CgMSAQE Authorization: Bearer abc.def.ghi" % (HEX, B64))
    for secret in ("hunter22", "abcd1234", "10.1.2.3", "aa:bb:cc:dd:ee:ff", "12.345678", "98.765432", HEX, B64, "CgMSAQE", "abc.def.ghi"):
        assert secret not in out, secret
    assert "login" in out and "[address]" in out and "[position]" in out
    assert "10.1.2.3" in scrub("at 10.1.2.3", addresses=False)
    assert scrub("radio mt1 connected, 14 nodes, version 2.5.20, 12.5 dB, restart 3") == "radio mt1 connected, 14 nodes, version 2.5.20, 12.5 dB, restart 3"   # ordinary lines are left alone
    assert scrub_all({"a": [{"password": "x1y2z3", "note": "host 10.0.0.9"}], "n": 5}) == {"a": [{"password": "[removed]", "note": "host [address]"}], "n": 5}


def test_report(client):
    assert client.post("/api/bugs", json={"what": "short"}, headers=H).status_code == 400
    assert client.post("/api/bugs", json={"what": "It broke"}).status_code == 401
    client.app.state.upkeep.note("warning", "driver said token=SECRETTOKEN99 at 192.168.7.7", "test")
    r = client.post("/api/bugs", json={"what": "The map stayed blank after adding a radio at 192.168.7.7", "steps": "Added a radio", "page": {"build": "b1", "trouble": [{"kind": "error", "text": "x is undefined"}],
                                                                                                                                   "token": "PAGETOKEN123"}}, headers=H).json()
    assert r["issues"].startswith("https://") and r["bytes"] > 300
    z = zipfile.ZipFile(io.BytesIO(client.get("/api/bugs/%s.zip" % r["id"], headers=H).content))
    assert set(z.namelist()) == {"README.txt", "issue.md", "report.txt", "page.json", "snapshot.json", "log.txt"}
    everything = "".join(z.read(n).decode() for n in z.namelist())
    assert "SECRETTOKEN99" not in everything and "192.168.7.7" not in everything and "PAGETOKEN123" not in everything and "tok" not in json.loads(z.read("snapshot.json")).get("settings", {}).values()
    assert "The map stayed blank" in z.read("report.txt").decode() and "driver said" in z.read("log.txt").decode() and "x is undefined" in z.read("page.json").decode()
    assert "log" not in json.loads(z.read("snapshot.json")) and "READ IT BEFORE" in z.read("README.txt").decode()
    client.put("/api/upkeep", json={"log_file": True}, headers=H)
    client.app.state.upkeep.note("warning", "kept on disk, password=DISKSECRET7", "test")
    r3 = client.post("/api/bugs", json={"what": "Third one, with the log file switched on"}, headers=H).json()
    kept = zipfile.ZipFile(io.BytesIO(client.get("/api/bugs/%s.zip" % r3["id"], headers=H).content)).read("log-file.txt").decode()
    assert "kept on disk" in kept and "DISKSECRET7" not in kept
    client.delete("/api/bugs/%s" % r3["id"], headers=H)
    r2 = client.post("/api/bugs", json={"what": "Second one, with the address 192.168.7.7 kept", "hide_addresses": False}, headers=H).json()
    assert "192.168.7.7" in zipfile.ZipFile(io.BytesIO(client.get("/api/bugs/%s.zip" % r2["id"], headers=H).content)).read("report.txt").decode()
    assert [x["id"] for x in client.get("/api/bugs", headers=H).json()["reports"]] == [r2["id"], r["id"]]
    assert client.get("/api/bugs/../../meshfu.db.zip", headers=H).status_code == 404 and client.get("/api/bugs/20000101-000000-abcdef.zip", headers=H).status_code == 404
    assert [x["id"] for x in client.delete("/api/bugs/%s" % r["id"], headers=H).json()["reports"]] == [r2["id"]]
    assert client.get("/api/bugs/%s.zip" % r["id"], headers=H).status_code == 404


def test_a_person_sees_only_their_own(client):
    client.post("/api/accounts", json={"name": "vic", "role": "viewer", "password": "viewer pass"}, headers=H)
    mine = client.post("/api/bugs", json={"what": "The administrator's own report"}, headers=H).json()
    with TestClient(client.app) as v:
        assert v.post("/api/login", json={"name": "vic", "password": "viewer pass"}).status_code == 200
        theirs = v.post("/api/bugs", json={"what": "A viewer can report a bug too"}).json()
        assert [x["id"] for x in v.get("/api/bugs").json()["reports"]] == [theirs["id"]]
        assert v.get("/api/bugs/%s.zip" % theirs["id"]).status_code == 200 and v.get("/api/bugs/%s.zip" % mine["id"]).status_code == 404
        assert v.delete("/api/bugs/%s" % theirs["id"]).status_code == 403
    assert len(client.get("/api/bugs", headers=H).json()["reports"]) == 2
    assert any(a["title"] == "Bug report filed" for a in client.get("/api/upkeep/alerts", headers=H).json())


def test_report_as_a_github_issue(client):
    client.app.state.upkeep.note("warning", "driver said password=HIDDENPASS1 at 10.9.8.7", "test")
    r = client.post("/api/bugs", json={"what": "Chat stops scrolling after 200 messages", "steps": "Opened a busy channel",
                                       "page": {"build": "b2", "browser": "TestBrowser/1", "screen": "inbox", "trouble": [{"t": 1, "kind": "error", "text": "list is null"}]}}, headers=H).json()
    doc = client.get("/api/bugs/%s/issue" % r["id"], headers=H).json()
    md = doc["markdown"]
    assert doc["title"] == "Bug: Chat stops scrolling after 200 messages" and doc["url"].endswith("?title=Bug%3A%20Chat%20stops%20scrolling%20after%20200%20messages")
    for part in ("### What went wrong", "Chat stops scrolling", "### Steps before it happened", "### Environment", "| Browser | TestBrowser/1 |", "| Screen open | inbox |",
                 "### Errors the page ran into", "list is null", "<details><summary>Server log", "driver said", "</details>"):
        assert part in md, part
    assert "HIDDENPASS1" not in md and "10.9.8.7" not in md and len(md) < 65536
    f = client.get("/api/bugs/%s.md" % r["id"], headers=H)
    assert f.status_code == 200 and f.text == md and "attachment" in f.headers["content-disposition"]
    assert client.get("/api/bugs/20000101-000000-abcdef/issue", headers=H).status_code == 404
    from meshfu.services.bugs import _block
    assert _block("a ``` b").startswith("````") and _block("plain").startswith("```text")      # text holding a fence cannot break out


def test_a_viewer_gets_no_log_or_snapshot_through_a_report(client):
    client.post("/api/accounts", json={"name": "vic", "role": "viewer", "password": "viewer pass"}, headers=H)
    client.app.state.upkeep.note("warning", "admin-only line from 192.168.7.7", "test")
    with TestClient(client.app) as v:
        assert v.post("/api/login", json={"name": "vic", "password": "viewer pass"}).status_code == 200
        r = v.post("/api/bugs", json={"what": "Something broke at 192.168.7.7 for me", "hide_addresses": False}).json()
        z = zipfile.ZipFile(io.BytesIO(v.get("/api/bugs/%s.zip" % r["id"]).content))
        assert set(z.namelist()) == {"README.txt", "issue.md", "report.txt", "page.json"}
        everything = "".join(z.read(n).decode() for n in z.namelist())
        assert "admin-only line" not in everything and "192.168.7.7" not in everything            # a viewer cannot keep addresses in either
        md = v.get("/api/bugs/%s/issue" % r["id"]).json()["markdown"]
        assert "Something broke" in md and "Server log" not in md and "admin-only line" not in md and "Snapshot" not in md
    full = zipfile.ZipFile(io.BytesIO(client.get("/api/bugs/%s.zip" % r["id"], headers=H).content))
    assert "log.txt" in full.namelist() and "admin-only line" in full.read("log.txt").decode()     # the administrator keeps the whole report
    client.delete("/api/bugs/%s" % r["id"], headers=H)
    assert not [f for f in os.listdir(client.app.state.bugs.dir) if f.startswith(r["id"])]


def test_the_list_of_reports_holds_no_secret(client):
    pw = "Hunter2Secret99"
    assert client.post("/api/bugs", json={"what": "it broke after I typed my password is %s into the box" % pw}, headers=H).status_code == 200
    assert pw not in client.get("/api/bugs", headers=H).text
