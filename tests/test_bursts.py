"""Bursts of the same request at the same moment, repeated: what MeshFu holds (driver processes, open files, memory
for password checks) stays bounded. The same radio added several times at once is one radio with one driver; many
sign-ins at once check only a few passwords at a time (each check takes 16 MB for a moment)."""
import hashlib, os, threading, time

import pytest
from fastapi.testclient import TestClient

from meshfu.api.app import create_app
from meshfu.config import Config
from meshfu.core import auth as auth_mod

H = {"Authorization": "Bearer tok"}


@pytest.fixture
def client(tmp_path):
    with TestClient(create_app(Config(data_dir=str(tmp_path), demo=True, token="tok"))) as c:
        yield c


def burst(fns):
    gate, out = threading.Barrier(len(fns)), [None] * len(fns)

    def one(i, fn):
        try:
            gate.wait(10)
            out[i] = fn()
        except Exception as e:
            out[i] = e
    ts = [threading.Thread(target=one, args=(i, f)) for i, f in enumerate(fns)]
    for t in ts:
        t.start()
    for t in ts:
        t.join(60)
    return out


def open_files():
    return len(os.listdir("/proc/self/fd"))


def drivers(c):
    return sum(1 for p in c.app.state.host.radios.values() if p.proc is not None and p.proc.returncode is None)


def rss_mb():
    with open("/proc/self/status") as f:
        return next(int(l.split()[1]) for l in f if l.startswith("VmRSS")) // 1024


def test_the_same_radio_added_at_once_again_and_again_is_one_radio(client):
    assert client.post("/api/kinds/demo", json={"accept": True}, headers=H).status_code < 400
    before = None
    for rnd in range(6):
        res = burst([lambda i=i: client.post("/api/radios", json={"protocol": "demo", "conn": "demo:burst", "label": "R%d" % i}, headers=H) for i in range(4)])
        codes = sorted(r.status_code for r in res)
        assert codes == ([200, 409, 409, 409] if rnd == 0 else [409] * 4), [r.text for r in res]
        assert "already here" in next(r for r in res if r.status_code == 409).json()["detail"]
        time.sleep(0.3)
        if before is None:
            before = open_files()
    assert [r["conn"] for r in client.get("/api/radios", headers=H).json()] == ["demo:burst"]
    assert drivers(client) == 1
    assert open_files() <= before + 4
    # the same connection with other settings, or another connection, is another radio
    assert client.post("/api/radios", json={"protocol": "demo", "conn": "demo:burst", "options": {"period": 2}}, headers=H).status_code == 200
    assert client.post("/api/radios", json={"protocol": "demo", "conn": "demo:other"}, headers=H).status_code == 200
    assert client.post("/api/radios", json={"protocol": "demo", "conn": "demo:burst", "options": {"period": 2}}, headers=H).status_code == 409


def test_many_sign_ins_at_once_check_a_few_passwords_at_a_time(client, monkeypatch):
    a = client.app.state.auth
    for i in range(24):
        a.add_account("racer%d" % i, "viewer", "Pw-racer-%d-long-enough" % i)
    real, now, most = hashlib.scrypt, [0], [0]
    mu = threading.Lock()

    def counted(*args, **kw):
        with mu:
            now[0] += 1
            most[0] = max(most[0], now[0])
        try:
            time.sleep(0.02)                   # long enough for the others to pile up, if they could
            return real(*args, **kw)
        finally:
            with mu:
                now[0] -= 1
    monkeypatch.setattr(hashlib, "scrypt", counted)
    start = rss_mb()
    for rnd in range(3):
        def sign_in(i):
            s = TestClient(client.app)
            r = s.post("/api/login", json={"name": "racer%d" % i, "password": "Pw-racer-%d-long-enough" % i})
            me = s.get("/api/me")
            s.post("/api/logout")
            return r.status_code, me.status_code, me.json().get("name") if me.status_code == 200 else None
        res = burst([lambda i=i: sign_in(i) for i in range(24)])
        assert res == [(200, 200, "racer%d" % i) for i in range(24)], res
    assert 1 < most[0] <= auth_mod.HASHING_AT_ONCE
    assert rss_mb() - start < 24 * 16          # never one 16 MB hash per sign-in at once
