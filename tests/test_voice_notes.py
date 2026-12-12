"""Voice notes received over Reticulum play in the page: /api/radios/<id>/voice-note gives Codec2 notes as WAV (turned
into sound by the Reticulum plugin) and Ogg notes as they came. Runs where MeshFu Loom and pycodec2 are installed; the
Loom is linked to nothing, so nothing leaves this machine."""
import io, math, os, socket, time, wave

import pytest

pytest.importorskip("meshfu_loom")
pycodec2 = pytest.importorskip("pycodec2")

from fastapi.testclient import TestClient            # noqa: E402
from meshfu.api.app import create_app                 # noqa: E402
from meshfu.config import Config                      # noqa: E402

H = {"Authorization": "Bearer tok"}


def nowhere():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close()
    return "rns:127.0.0.1:%d" % p


def codec2_tone(rate, seconds):
    import numpy as np
    c2 = pycodec2.Codec2(rate)
    spf = c2.samples_per_frame()
    n = int(8000 * seconds) // spf * spf
    pcm = (np.sin(np.arange(n) * 2 * math.pi * 440 / 8000) * 8000).astype(np.int16)
    return b"".join(c2.encode(pcm[i:i + spf]) for i in range(0, n, spf)), n


def test_a_voice_note_plays_in_the_page(tmp_path):
    with TestClient(create_app(Config(data_dir=str(tmp_path), token="tok"))) as c:
        if not any(k["id"] == "reticulum" for k in c.get("/api/kinds", headers=H).json()):
            pytest.skip("no Reticulum plugin beside MeshFu")
        c.post("/api/kinds/reticulum", json={"accept": True}, headers=H)
        r = c.post("/api/radios", json={"protocol": "reticulum", "conn": nowhere(), "options": {"name": "Notes"}}, headers=H)
        assert r.status_code == 200, r.text
        rid = r.json()["id"]
        end = time.time() + 60
        while time.time() < end and c.get("/api/radios", headers=H).json()[0]["status"]["state"] != "connected":
            time.sleep(0.3)
        files = next(os.path.join(d, "loom", "files") for d, _, _ in os.walk(str(tmp_path)) if os.path.isdir(os.path.join(d, "loom", "files")))
        data, n = codec2_tone(1300, 0.4)
        with open(os.path.join(files, "cd" * 8 + "-0__voice-note-1300.c2"), "wb") as fh:
            fh.write(data)
        with open(os.path.join(files, "cd" * 8 + "-1__voice-note.ogg"), "wb") as fh:
            fh.write(b"OggS" + b"\0" * 40)
        with open(os.path.join(files, "ef" * 8 + "-0__voice-note.c2"), "wb") as fh:          # kept before Loom 0.99.3: no mode
            fh.write(codec2_tone(2400, 0.2)[0])
        with open(os.path.join(files, "ef" * 8 + "-1__notes.txt"), "wb") as fh:
            fh.write(b"text")
        a = c.get("/api/radios/%s/voice-note?packet=%s&i=0" % (rid, "cd" * 16), headers=H)
        assert a.status_code == 200 and a.headers["content-type"] == "audio/wav" and a.headers["x-voice-note-guessed"] == "0"
        assert a.headers["x-content-type-options"] == "nosniff" and a.headers["cache-control"] == "no-store"
        assert wave.open(io.BytesIO(a.content)).getnframes() == n
        o = c.get("/api/radios/%s/voice-note?file=%s-1" % (rid, "cd" * 8), headers=H)
        assert o.status_code == 200 and o.headers["content-type"] == "audio/ogg" and o.content.startswith(b"OggS")
        g = c.get("/api/radios/%s/voice-note?packet=%s" % (rid, "ef" * 16), headers=H)
        assert g.status_code == 200 and g.headers["x-voice-note-guessed"] == "1"
        assert c.get("/api/radios/%s/voice-note?packet=%s&i=1" % (rid, "ef" * 16), headers=H).status_code == 409   # not a voice note (the radio says so)
        assert c.get("/api/radios/%s/voice-note" % rid, headers=H).status_code == 400
        assert c.get("/api/radios/%s/voice-note?packet=%s" % (rid, "cd" * 16)).status_code == 401
        assert c.post("/api/radios/%s/call" % rid, json={"method": "file_audio"}, headers=H).status_code == 403
