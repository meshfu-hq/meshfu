"""The page's port: the first one, or the second when another program holds the first; a plain refusal otherwise."""
import socket

import pytest

from meshfu.config import from_env
from meshfu.core import ports


def hold():
    """A port held by 'another program': a listening socket on a free port."""
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    s.listen()
    return s, s.getsockname()[1]


def a_free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


def test_first_port_when_free():
    p = a_free_port()
    said = []
    assert ports.choose("127.0.0.1", p, a_free_port(), said.append) == p and said == []


def test_second_port_when_the_first_is_held():
    s, p = hold()
    second = a_free_port()
    said = []
    try:
        assert ports.choose("127.0.0.1", p, second, said.append) == second
    finally:
        s.close()
    assert "port %d is in use" % p in said[0] and "second port, %d" % second in said[0]


def test_both_held_or_no_second_port_is_a_plain_refusal():
    s1, p1 = hold()
    s2, p2 = hold()
    try:
        with pytest.raises(SystemExit) as e:
            ports.choose("127.0.0.1", p1, p2)
        assert "both in use" in str(e.value) and "MESHFU_PORT" in str(e.value)
        with pytest.raises(SystemExit) as e:
            ports.choose("127.0.0.1", p1, 0)                     # MESHFU_PORT_SECOND=0: no second port
        assert "port %d is in use" % p1 in str(e.value)
    finally:
        s1.close()
        s2.close()


def test_settings_and_the_note_for_the_health_check(tmp_path):
    assert (from_env({}).port, from_env({}).port_second) == (8200, 8201)
    assert from_env({"MESHFU_PORT": "8842", "MESHFU_PORT_SECOND": "0"}).port_second == 0
    ports.note(str(tmp_path), 8201)
    assert (tmp_path / "listening-port").read_text() == "8201"
