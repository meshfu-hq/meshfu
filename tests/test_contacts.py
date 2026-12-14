"""Contacts: details beyond linked nodes (phones, emails, call signs, Reticulum addresses), the networks they put a
contact on, ways to reach them, and contacts in and out as vCard and CSV, previewed before anything is saved."""
import time

import pytest
from fastapi.testclient import TestClient

from meshfu.api.app import create_app
from meshfu.config import Config
from meshfu.core.store import STEPS, Store
from meshfu.services import contacts as C

H = {"Authorization": "Bearer tok"}


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(Config(data_dir=str(tmp_path), demo=True, token="tok"))) as c:
        yield c


def test_contacts_made_before_keep_everything(tmp_path):
    s = Store(str(tmp_path / "m.db"))
    s.migrate(len(STEPS) - 1)                                     # the step before contact details
    s._run("INSERT INTO people (name, notes, created, prefer) VALUES ('Ann', 'neighbor', 1, NULL)")
    s.migrate()
    p = s.people()[0]
    assert (p["name"], p["notes"], p["phones"], p["emails"], p["calls"], p["lxmf"], p["pending"]) == ("Ann", "neighbor", [], [], [], [], [])
    s.migrate(len(STEPS) - 1)                                     # and back, for a step back to an older MeshFu
    assert s._one("SELECT name FROM people")["name"] == "Ann"


def test_values_are_checked():
    assert C.clean_phone("+1 (555) 010-0100") == "+15550100100" and C.clean_phone("0044 20 7946 0000") == "+442079460000"
    assert C.clean_phone("call me") is None and C.clean_phone("12") is None
    assert C.clean_email("a@b.org") == "a@b.org" and C.clean_email("a@b") is None
    assert C.clean_call("w1aw-7") == "W1AW-7" and C.clean_call("WRXX123") == "WRXX123" and C.clean_call("hello") is None
    assert C.clean_lxmf("<" + "AB" * 16 + ">") == "ab" * 16 and C.clean_lxmf("abc") is None
    with pytest.raises(C.ContactError, match="not a phone number"):
        C.details({"phones": [{"number": "nope"}]})
    d = C.details({"phones": [{"number": "+1 555 0100", "label": "home"}, "+15550100"], "calls": ["kd2abc"]})
    assert d == {"phones": [{"number": "+15550100", "label": "home"}], "calls": ["KD2ABC"]}
    titles = {"meshtastic": "Meshtastic", "reticulum": "Reticulum"}
    p = {"nodes": [{"protocol": "meshtastic"}], "phones": [{"number": "+1555"}], "emails": ["a@b.org"], "calls": ["W1AW", "WRXX123"], "lxmf": ["ab" * 16]}
    assert C.networks(p, titles) == ["Meshtastic", "Phone", "Email", "Amateur radio", "GMRS", "Reticulum"]


VCF = ("BEGIN:VCARD\r\nVERSION:3.0\r\nFN:Ann Neighbor\r\nTEL;TYPE=CELL:+1 555 010 0100\r\nTEL;TYPE=HOME:+1 555 010 0101\r\n"
       "EMAIL;TYPE=INTERNET:ann@example.org\r\nNOTE:Has a generator\\, and a dog\r\nX-MESHFU-CALLSIGN:kd2abc\r\nX-MESHFU-NODE:demo:!demo0001\r\nEND:VCARD\r\n"
       "BEGIN:VCARD\r\nVERSION:4.0\r\nN:Smith;Bo;;;\r\nTEL;VALUE=uri;TYPE=work:tel:+1-555-020-0200\r\nEND:VCARD\r\n"
       "BEGIN:VCARD\r\nVERSION:2.1\r\nN;ENCODING=QUOTED-PRINTABLE:Cl=C3=A9ment;Zo=C3=A9\r\nTEL;CELL:+33 6 12 34 56 78\r\nEND:VCARD\r\n")


def test_vcards_read_and_written():
    rows = C.parse("vcf", VCF)
    assert [r["name"] for r in rows] == ["Ann Neighbor", "Bo Smith", "Zoé Clément"]
    ann = rows[0]
    assert ann["phones"] == [{"number": "+15550100100", "label": "mobile"}, {"number": "+15550100101", "label": "home"}]
    assert ann["emails"] == ["ann@example.org"] and ann["calls"] == ["KD2ABC"] and ann["nodes"] == [{"protocol": "demo", "node_id": "!demo0001"}]
    assert ann["notes"] == "Has a generator, and a dog" and rows[1]["phones"][0] == {"number": "+15550200200", "label": "work"}
    back = C.parse("vcf", C.to_vcards([dict(ann, prefer=None, pending=[{"protocol": "demo", "node_id": "!demo0001"}], lxmf=["ab" * 16])]))
    assert back[0]["phones"] == ann["phones"] and back[0]["notes"] == ann["notes"] and back[0]["lxmf"] == ["ab" * 16] and back[0]["nodes"] == ann["nodes"]


def test_csv_template_read_and_written():
    t = C.template_csv()
    assert t.lstrip("﻿").splitlines()[0] == ",".join(C.CSV_COLUMNS)
    rows = C.parse("csv", t)
    assert rows[0]["name"] == "Alex Example" and rows[0]["phones"][1] == {"number": "+15550101", "label": "work"} and rows[0]["nodes"][0]["node_id"] == "!a1b2c3d4"
    text = "name,mobile,email,callsign,notes\nBea,+1 555 0300; +1 555 0301,bea@x.org; nope,W1AW,\n,,,\nCy,not a number,,,\n"
    rows = C.parse("csv", text)
    assert [r["name"] for r in rows] == ["Bea", "Cy"] and len(rows[0]["phones"]) == 2 and rows[0]["emails"] == ["bea@x.org"]
    assert any("nope" in p for p in rows[0]["problems"]) and any("not a number" in p for p in rows[1]["problems"])
    out = C.parse("csv", C.to_csv([{"name": "Bea", "phones": rows[0]["phones"], "emails": ["bea@x.org"], "calls": ["W1AW"], "lxmf": [], "nodes": [], "pending": [], "notes": "a, b; c", "prefer": {"email": "bea@x.org"}}]))
    assert out[0]["phones"] == rows[0]["phones"] and out[0]["notes"] == "a, b; c" and out[0]["preferred"] == "bea@x.org"
    with pytest.raises(C.ContactError, match="name"):
        C.parse("csv", "who,phone\nx,1\n")


def test_contact_details_through_the_api(client):
    r = client.post("/api/people", json={"name": "Ann", "phones": [{"number": "+1 555 0100", "label": "mobile"}], "emails": ["ann@example.org"], "calls": ["kd2abc"], "notes": "gate code 12"}, headers=H)
    ann = r.json()[0]
    assert ann["phones"] == [{"number": "+15550100", "label": "mobile"}] and ann["calls"] == ["KD2ABC"] and ann["notes"] == "gate code 12"
    assert set(ann["networks"]) == {"Phone", "Email", "Amateur radio"}
    assert client.patch("/api/people/%d" % ann["id"], json={"emails": ["not an email"]}, headers=H).status_code == 400
    assert client.patch("/api/people/%d" % ann["id"], json={"prefer": {"email": "ann@example.org"}}, headers=H).json()[0]["prefer"] == {"email": "ann@example.org"}
    ways = client.get("/api/people/%d/ways" % ann["id"], headers=H).json()
    assert ways["emails"] == ["ann@example.org"] and ways["prefer"] == {"email": "ann@example.org"} and ways["ways"] == []      # no SMS or APRS radio here
    assert client.patch("/api/people/999", json={"name": "x"}, headers=H).status_code == 404


def _demo_node(client):
    rid = client.post("/api/radios", json={"protocol": "demo", "conn": "demo", "label": "Demo"}, headers=H).json()["id"]
    for _ in range(100):
        if any(n["node_id"] == "!demo0001" for n in client.get("/api/nodes", headers=H).json()["nodes"]):
            break
        time.sleep(0.1)
    return rid


def test_import_previewed_then_applied(client):
    client.post("/api/people", json={"name": "Ann Neighbor", "emails": ["ann@example.org"]}, headers=H)
    preview = client.post("/api/people/import", json={"format": "vcf", "text": VCF}, headers=H).json()["rows"]
    by = {r["name"]: r for r in preview}
    assert by["Ann Neighbor"]["action"] == "update" and set(by["Ann Neighbor"]["adds"]) == {"phones", "calls", "nodes", "notes"}
    assert by["Bo Smith"]["action"] == "new" and by["Zoé Clément"]["action"] == "new"
    assert len(client.get("/api/people", headers=H).json()) == 1                       # a preview saves nothing
    skip = [by["Zoé Clément"]["row"]]
    done = client.post("/api/people/import", json={"format": "vcf", "text": VCF, "apply": True, "skip": skip}, headers=H).json()
    assert done["done"] == {"new": 1, "update": 1, "skip": 1}
    ann = next(p for p in done["people"] if p["name"] == "Ann Neighbor")
    assert ann["emails"] == ["ann@example.org"] and len(ann["phones"]) == 2 and ann["pending"] == [{"protocol": "demo", "node_id": "!demo0001"}]
    again = client.post("/api/people/import", json={"format": "vcf", "text": VCF}, headers=H).json()["rows"]
    assert {r["name"]: r["action"] for r in again}["Ann Neighbor"] == "skip"           # nothing new the second time
    # the node named in the file turns up: it is linked by itself
    _demo_node(client)
    ann = next(p for p in client.get("/api/people", headers=H).json() if p["name"] == "Ann Neighbor")
    assert [n["node_id"] for n in ann["nodes"]] == ["!demo0001"] and ann["pending"] == [] and "Demo" in ann["networks"]
    assert client.post("/api/people/import", json={"format": "pdf", "text": "x"}, headers=H).status_code == 400


def test_export_and_template(client):
    client.post("/api/people", json={"name": "Ann", "phones": ["+15550100"], "emails": ["ann@example.org"]}, headers=H)
    client.post("/api/people", json={"name": "Bo"}, headers=H)
    vcf = client.get("/api/people/export?format=vcf", headers=H)
    assert vcf.headers["content-type"].startswith("text/vcard") and vcf.text.count("BEGIN:VCARD") == 2 and "TEL;TYPE=CELL:+15550100" in vcf.text
    ids = [p["id"] for p in client.get("/api/people", headers=H).json() if p["name"] == "Ann"]
    csv_ = client.get("/api/people/export?format=csv&ids=%d" % ids[0], headers=H).text
    assert csv_.lstrip("﻿").splitlines()[1].startswith("Ann,+15550100") and "Bo" not in csv_
    assert client.get("/api/people/template", headers=H).text.lstrip("﻿").startswith("name,mobile,home,work,satellite,email")


def test_the_csv_export_runs_no_formulas_and_reads_back_the_same():
    from meshfu.services import contacts as C
    p = {"name": "=HYPERLINK(\"http://x\",\"click\")", "phones": [{"number": "+15550100", "label": "mobile"}], "emails": [], "calls": [], "lxmf": [],
         "nodes": [], "pending": [], "notes": "@SUM(1)", "prefer": {"phone": "+15550100"}}
    text = C.to_csv([p])
    assert "'=HYPERLINK" in text and "'@SUM(1)" in text and ",+15550100," in text         # a phone number keeps its +
    (back,) = C.parse("csv", text)
    assert back["name"] == p["name"][:60] and back["notes"] == "@SUM(1)"
