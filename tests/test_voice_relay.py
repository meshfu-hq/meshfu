"""A call through MeshFu: a Reticulum radio (MeshFu Loom with the Voice plugin) calls another Loom node, and the
sound goes both ways through MeshFu's /api/radios/<id>/voice/audio. Runs only where LXST and meshfu-loom-voice are
installed (they are not part of MeshFu)."""
import json, math, os, socket, struct, subprocess, sys, threading, time, urllib.request

import pytest

pytest.importorskip("LXST")
pytest.importorskip("meshfu_loom_voice")

from fastapi.testclient import TestClient            # noqa: E402
from meshfu.api.app import create_app                 # noqa: E402
from meshfu.config import Config                      # noqa: E402

H = {"Authorization": "Bearer tok"}


def port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p


def loom(folder, name, http_port, ifaces):
    init = {"public": False, "name": name, "interfaces": ifaces, "plugins": ["voice"], "transport": True}
    return subprocess.Popen([sys.executable, "-m", "meshfu_loom", "serve", "--data", folder, "--port", str(http_port), "--token", "t-" + name,
                             "--init", json.dumps(init)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def call(http_port, name, method, path, body=None):
    req = urllib.request.Request("http://127.0.0.1:%d%s" % (http_port, path), method=method, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Authorization": "Bearer t-" + name, "Content-Type": "application/json"})
    return json.loads(urllib.request.urlopen(req, timeout=30).read() or b"null")


def until(cond, seconds):
    end = time.time() + seconds
    while time.time() < end:
        try:
            v = cond()
            if v:
                return v
        except Exception:
            pass
        time.sleep(0.5)
    raise AssertionError("timed out")


def tone(seconds, hz):
    return b"".join(struct.pack("<h", int(12000 * math.sin(2 * math.pi * hz * i / 48000))) for i in range(int(seconds * 48000)))


def rms(p):
    n = len(p) // 2
    s = struct.unpack("<%dh" % n, p[:n * 2]) if n else ()
    return math.sqrt(sum(x * x for x in s) / n) if n else 0


def test_a_call_through_meshfu(tmp_path):
    hub, pa, pb = port(), port(), port()
    a = loom(str(tmp_path / "a"), "A", pa, [{"name": "Hub", "type": "TCPServerInterface", "listen_ip": "127.0.0.1", "listen_port": hub}])
    time.sleep(4)
    b = loom(str(tmp_path / "b"), "B", pb, [{"name": "To hub", "type": "TCPClientInterface", "target_host": "127.0.0.1", "target_port": hub}])
    try:
        ida = until(lambda: call(pa, "A", "GET", "/api/identity")["address"], 60)
        idb = until(lambda: call(pb, "B", "GET", "/api/identity")["address"], 60)
        call(pb, "B", "PUT", "/api/plugins/voice/settings", {"accept": "anyone"})
        for n, p in (("A", pa), ("B", pb)):
            call(p, n, "POST", "/api/announce")
        until(lambda: any(x["hash"] == idb for x in call(pa, "A", "GET", "/api/peers")["peers"]), 60)
        app = create_app(Config(data_dir=str(tmp_path / "mf"), token="tok"))
        with TestClient(app) as c:
            assert c.post("/api/kinds/reticulum", json={"accept": True}, headers=H).status_code == 200
            rid = c.post("/api/radios", json={"protocol": "reticulum", "conn": "loom:http://127.0.0.1:%d" % pa, "options": {"token": "t-A"}}, headers=H).json()["id"]
            until(lambda: any(r["id"] == rid and r["status"]["state"] == "connected" for r in c.get("/api/radios", headers=H).json()), 60)
            r = c.post("/api/radios/%s/call" % rid, json={"method": "voice_call", "args": {"node_id": idb}}, headers=H)
            assert r.status_code == 200 and r.json()["result"]["status"] == "calling", r.text
            until(lambda: call(pb, "B", "GET", "/api/plugins/voice/status")["status"] == "ringing", 60)
            call(pb, "B", "POST", "/api/plugins/voice/answer")
            until(lambda: c.post("/api/radios/%s/call" % rid, json={"method": "voice_status"}, headers=H).json()["result"]["status"] == "in call", 30)
            # sound: MeshFu's page side (through the relay) and B's browser side (Loom directly) talk at once
            import websockets.sync.client as wsc
            heard_meshfu, heard_b = bytearray(), bytearray()
            stop = threading.Event()
            bws = wsc.connect("ws://127.0.0.1:%d/api/plugins/voice/audio?token=t-B" % pb).__enter__()

            def b_side():
                pcm = tone(6, 660)
                for i in range(0, len(pcm), 1920):
                    bws.send(pcm[i:i + 1920]); time.sleep(0.02)

            def b_listen():
                while not stop.is_set():
                    try:
                        m = bws.recv(timeout=1)
                        if isinstance(m, bytes):
                            heard_b.extend(m)
                    except TimeoutError:
                        pass
                    except Exception:
                        return
            with c.websocket_connect("/api/radios/%s/voice/audio" % rid, headers=H) as mf:
                def mf_listen():
                    while not stop.is_set():
                        try:
                            heard_meshfu.extend(mf.receive_bytes())
                        except Exception:
                            return
                ts = [threading.Thread(target=f, daemon=True) for f in (b_side, b_listen, mf_listen)]
                [t.start() for t in ts]
                pcm = tone(6, 440)
                for i in range(0, len(pcm), 1920):
                    mf.send_bytes(pcm[i:i + 1920]); time.sleep(0.02)
                time.sleep(3)
                stop.set()
                c.post("/api/radios/%s/call" % rid, json={"method": "voice_hangup"}, headers=H)
            bws.close()
            assert len(heard_b) > 96000 and rms(bytes(heard_b)) > 1000, "B heard %d bytes, rms %.0f" % (len(heard_b), rms(bytes(heard_b)))
            assert len(heard_meshfu) > 96000 and rms(bytes(heard_meshfu)) > 1000, "MeshFu's page heard %d bytes, rms %.0f" % (len(heard_meshfu), rms(bytes(heard_meshfu)))
            # viewers cannot place calls; without signing in there is no sound
            with pytest.raises(Exception):
                with c.websocket_connect("/api/radios/%s/voice/audio" % rid) as x:
                    x.receive_bytes()
    finally:
        for p in (a, b):
            p.terminate()
            p.wait(15)                                  # an open call socket must not hold the stop up


def test_a_voice_room_through_meshfu(tmp_path):
    pytest.importorskip("partyline")
    import shutil
    hub, pa = port(), port()
    a = loom(str(tmp_path / "a"), "A", pa, [{"name": "Hub", "type": "TCPServerInterface", "listen_ip": "127.0.0.1", "listen_port": hub}])
    cfg = tmp_path / "pl-rns"
    cfg.mkdir()
    (cfg / "config").write_text("[reticulum]\n  enable_transport = No\n  share_instance = No\n[interfaces]\n  [[Hub]]\n    type = TCPClientInterface\n"
                                "    enabled = yes\n    target_host = 127.0.0.1\n    target_port = %d\n" % hub)
    time.sleep(4)
    srv = subprocess.Popen([shutil.which("partyline-server") or os.path.join(os.path.dirname(sys.executable), "partyline-server"), "--configdir", str(cfg),
                            "--statedir", str(tmp_path / "pl"), "--name", "Net", "--room", "Lobby:opus-med", "--announce-interval", "1"],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        app = create_app(Config(data_dir=str(tmp_path / "mf"), token="tok"))
        with TestClient(app) as c:
            c.post("/api/kinds/reticulum", json={"accept": True}, headers=H)
            rid = c.post("/api/radios", json={"protocol": "reticulum", "conn": "loom:http://127.0.0.1:%d" % pa, "options": {"token": "t-A"}}, headers=H).json()["id"]
            until(lambda: any(r["id"] == rid and r["status"]["state"] == "connected" for r in c.get("/api/radios", headers=H).json()), 60)
            rc = lambda method, **args: c.post("/api/radios/%s/call" % rid, json={"method": method, "args": args}, headers=H).json()["result"]
            assert rc("rooms_status")["available"] is True
            srvs = until(lambda: [x for x in rc("rooms_servers") if x["name"] == "Net"], 90)
            rc("rooms_connect", server=srvs[0]["hash"], room="Lobby")
            st = until(lambda: (lambda s: s if s.get("state") == "connected" and s.get("room") is not None else None)(rc("rooms_status")), 60)
            assert [r for r in st["rooms"] if r["id"] == st["room"]][0]["name"] == "Lobby" and any(p["me"] for p in st["people"])
            assert rc("rooms_talk", down=True)["transmitting"] is True
            rc("rooms_talk", down=False)
            assert rc("rooms_leave")["state"] == "idle"
    finally:
        srv.terminate()
        a.terminate()
        for p in (srv, a):
            try:
                p.wait(15)
            except subprocess.TimeoutExpired:
                p.kill()


def test_voicemail_through_meshfu(tmp_path):
    hub, pa, pb = port(), port(), port()
    a = loom(str(tmp_path / "a"), "A", pa, [{"name": "Hub", "type": "TCPServerInterface", "listen_ip": "127.0.0.1", "listen_port": hub}])
    time.sleep(4)
    b = loom(str(tmp_path / "b"), "B", pb, [{"name": "To hub", "type": "TCPClientInterface", "target_host": "127.0.0.1", "target_port": hub}])
    try:
        ida = until(lambda: call(pa, "A", "GET", "/api/identity")["address"], 60)
        until(lambda: call(pb, "B", "GET", "/api/identity")["address"], 60)
        call(pa, "A", "PUT", "/api/plugins/voice/settings", {"accept": "anyone"})
        call(pa, "A", "PUT", "/api/plugins/voice/voicemail/settings", {"on": True, "after_s": 5, "max_s": 15})
        for n, p in (("A", pa), ("B", pb)):
            call(p, n, "POST", "/api/announce")
        until(lambda: any(x["hash"] == ida for x in call(pb, "B", "GET", "/api/peers")["peers"]), 60)
        app = create_app(Config(data_dir=str(tmp_path / "mf"), token="tok"))
        with TestClient(app) as c:
            c.post("/api/kinds/reticulum", json={"accept": True}, headers=H)
            rid = c.post("/api/radios", json={"protocol": "reticulum", "conn": "loom:http://127.0.0.1:%d" % pa, "options": {"token": "t-A"}}, headers=H).json()["id"]
            until(lambda: any(r["id"] == rid and r["status"]["state"] == "connected" for r in c.get("/api/radios", headers=H).json()), 60)
            rc = lambda method, **args: c.post("/api/radios/%s/call" % rid, json={"method": method, "args": args}, headers=H).json()["result"]
            call(pb, "B", "POST", "/api/plugins/voice/call", {"peer": ida})
            until(lambda: call(pb, "B", "GET", "/api/plugins/voice/status")["status"] == "in call", 60)      # voicemail answered
            import websockets.sync.client as wsc
            with wsc.connect("ws://127.0.0.1:%d/api/plugins/voice/audio?token=t-B" % pb) as ws:
                time.sleep(2)
                pcm = tone(3, 500)
                for i in range(0, len(pcm), 1920):
                    ws.send(pcm[i:i + 1920]); time.sleep(0.02)
            call(pb, "B", "POST", "/api/plugins/voice/hangup")
            msgs = until(lambda: rc("voicemail_list")["messages"], 30)
            r = c.get("/api/radios/%s/voicemail/%s" % (rid, msgs[0]["id"]), headers=H)
            assert r.status_code == 200 and r.content[:4] == b"RIFF" and rms(r.content[44:]) > 1000
            assert c.get("/api/radios/%s/voicemail/../x" % rid, headers=H).status_code in (400, 404, 422)
            rc("voicemail_delete", mid=msgs[0]["id"])
            assert rc("voicemail_list")["messages"] == []
    finally:
        for p in (a, b):
            p.terminate()
            p.wait(15)
