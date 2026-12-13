"""MeshFu installs no TAK server (decided 2026-12-12): it connects to the one a person has. Nothing of another
project is built, changed or named after MeshFu here; the management screens attach to a person's own containers."""
import os, subprocess

from fastapi.testclient import TestClient
from meshfu import licenses
from meshfu.api.app import create_app
from meshfu.config import Config
from meshfu.services import takadmin as TA

H = {"Authorization": "Bearer tok"}
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def test_there_is_no_installer(tmp_path):
    assert not os.path.exists(os.path.join(ROOT, "meshfu", "services", "installer.py"))
    with TestClient(create_app(Config(data_dir=str(tmp_path), demo=True, token="tok"))) as c:
        assert "tak_offer" not in c.get("/api/me", headers=H).json()                  # nothing is offered after first-run setup
        for method, path in (("get", "/api/installer"), ("post", "/api/installer/freetakserver"), ("post", "/api/installer/opentakserver"),
                             ("post", "/api/installer/official"), ("put", "/api/installer/official/file")):
            assert getattr(c, method)(path, headers=H).status_code in (404, 405), path
        assert not [r.path for r in c.app.routes if "installer" in getattr(r, "path", "")]
    assert not hasattr(Config(data_dir=str(tmp_path)), "data_host") and not hasattr(Config(data_dir=str(tmp_path)), "local_host")


def test_no_tak_server_carries_meshfus_name_or_is_fetched():
    """The names a TAK server's containers are looked for under are its makers' own, and no TAK server is among the
    software MeshFu fetches."""
    for kind in ("official", "opentakserver", "freetakserver"):
        k = TA.KINDS[kind]
        assert not k.get("install"), kind                                            # MeshFu makes no container of it
        assert not any("meshfu" in n.lower() for n in k["containers"] + [k["main"]]), kind
    fetched = " ".join(r["name"] + " " + r["what"] for r in licenses.FETCHED)
    assert "TAK" not in fetched and "installer" not in fetched


def test_management_attaches_to_a_persons_own_containers(tmp_path, monkeypatch):
    ran = []

    def run(cmd, **kw):
        ran.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, b"running|Up 2 hours|img:1\n" if cmd[1] == "ps" else b"", b"")
    monkeypatch.setattr(TA.subprocess, "run", run)
    with TestClient(create_app(Config(data_dir=str(tmp_path), demo=True, token="tok"))) as c:
        c.put("/api/plugins/takadmin", json={"enabled": True}, headers=H)
        own = ["takserver-db-5.7", "takserver-5.7"]                                   # named as the makers' own guide names them, by version
        v = c.put("/api/takadmin", json={"tool": "docker", "server": {"kind": "official", "host": "tak.test", "containers": own}}, headers=H).json()
        assert v["servers"][0]["containers"] == own and v["servers"][0]["main"] == "takserver-5.7"      # the last one is the server itself
        ran.clear()
        c.post("/api/takadmin/official/control", json={"action": "stop"}, headers=H)
        assert [r[1:3] for r in ran if r[1] == "stop"] == [["stop", "takserver-5.7"], ["stop", "takserver-db-5.7"]]
        assert c.put("/api/takadmin", json={"server": {"kind": "official", "host": "tak.test", "containers": ["bad name;x"]}}, headers=H).status_code == 400
        # back to the makers' names when none are given, and the main container follows
        v = c.put("/api/takadmin", json={"server": {"kind": "official", "id": "official", "host": "tak.test"}}, headers=H).json()
        assert v["servers"][0]["containers"] == ["tak-database", "takserver"] and v["servers"][0]["main"] == "takserver"


def test_voice_and_video_containers_carry_their_own_names_and_others_are_left_alone(tmp_path, monkeypatch):
    """Mumble and MediaMTX run under their own names, marked by a label as made by MeshFu; a container of the same name
    that MeshFu did not make is never started, stopped, replaced or removed; a server saved earlier keeps its names."""
    from meshfu.core.store import Store
    import pytest
    assert TA.KINDS["mumble"]["containers"] == ["mumble-server"] and TA.KINDS["mediamtx"]["containers"] == ["mediamtx"]
    there, ran = {}, []                                   # name -> the label column the container tool shows for it

    def run(cmd, capture_output=True, timeout=60, input=None):
        ran.append(cmd)
        out = b""
        if cmd[1] == "ps":
            name = cmd[4].split("^/?")[1].rstrip("$")
            if name in there:
                out = ("%s|running\n" % there[name]).encode() if cmd[-1].startswith("{{.Label") else ("running|Up|img|%s\n" % there[name]).encode()
        elif cmd[1] == "run":
            there[cmd[cmd.index("--name") + 1]] = "1" if "com.meshfu.made=1" in cmd else ""
        elif cmd[1] == "rm":
            there.pop(cmd[-1], None)
        return subprocess.CompletedProcess(cmd, 0, out, b"")
    monkeypatch.setattr(TA.subprocess, "run", run)

    class Vault:
        seal = staticmethod(lambda v: "sealed:" + v)
        open = staticmethod(lambda v: v[7:])
    ta = TA.TakAdmin(Store(str(tmp_path / "m.db")), str(tmp_path), Vault())
    ta.save_server({"kind": "mediamtx", "host": "tak.test"})
    # another program's container of that name (OpenTAKServer's own project has one called mediamtx)
    there["mediamtx"] = ""
    assert ta.status("mediamtx")["containers"][0].get("other") is True
    for act in (lambda: ta.install("mediamtx"), lambda: ta.uninstall("mediamtx"), lambda: ta.control("mediamtx", "stop")):
        with pytest.raises(TA.TakAdminError, match="did not make"):
            act()
    assert not [c for c in ran if c[1] in ("run", "rm", "stop", "start")]                 # nothing was done to it
    # with the name free MeshFu makes its own, labeled, and may then stop and remove it
    del there["mediamtx"]
    ta.install("mediamtx")
    made = next(c for c in ran if c[1] == "run")
    assert made[made.index("--name") + 1] == "mediamtx" and "com.meshfu.made=1" in made and not any("meshfu" in a for a in made if a != "com.meshfu.made=1")
    assert "other" not in ta.status("mediamtx")["containers"][0]
    ta.control("mediamtx", "stop"); ta.uninstall("mediamtx")
    assert "mediamtx" not in there
    # the voice server's stored data follows the container's name
    ran.clear()
    ta.save_server({"kind": "mumble", "host": "tak.test"})
    ta.install("mumble")
    assert "mumble-server-data:/data" in next(c for c in ran if c[1] == "run")
    # a server saved before the names changed keeps its container and its volume, and still counts as MeshFu's
    ta.save_server({"kind": "mumble", "id": "old", "host": "tak.test", "containers": ["meshfu-mumble"]})
    there["meshfu-mumble"] = ""                           # made before the label existed
    assert "other" not in ta.status("old")["containers"][0]
    ta.uninstall("old"); ran.clear(); ta.install("old")
    assert "meshfu-mumble-data:/data" in next(c for c in ran if c[1] == "run")
