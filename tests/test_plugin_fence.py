"""The fences around a plugin's own process: without a network grant it cannot reach the network (its own network
namespace where the kernel allows one, else a seccomp filter that needs no privileges, as inside Docker); local
sockets still work; with a grant it can."""
import socket, subprocess, sys, threading

import pytest

from meshfu.plugin_host import proc as P

PROBE = r"""
import socket, sys
port = int(sys.argv[1])
out = []
try:
    socket.create_connection(("127.0.0.1", port), 3).close(); out.append("reach:ok")
except OSError:
    out.append("reach:refused")
try:
    socket.socket(socket.AF_UNIX, socket.SOCK_STREAM).close(); out.append("unix:ok")
except OSError:
    out.append("unix:refused")
print(" ".join(out))
"""


@pytest.fixture
def listener():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    s.listen(8)
    stop = threading.Event()

    def accept():
        s.settimeout(0.5)
        while not stop.is_set():
            try:
                s.accept()[0].close()
            except OSError:
                pass
    threading.Thread(target=accept, daemon=True).start()
    yield s.getsockname()[1]
    stop.set()
    s.close()


def run(tmp_path, port, preexec):
    r = subprocess.run([sys.executable, "-c", PROBE, str(port)], capture_output=True, text=True, timeout=30, preexec_fn=preexec)
    return r.stdout.strip()


def test_sandbox_without_a_grant_reaches_nothing(tmp_path, listener):
    note = str(tmp_path / "note")
    assert run(tmp_path, listener, P._sandbox(note, False, False)) == "reach:refused unix:ok"
    assert "no network" in open(note).read()


def test_sandbox_with_a_grant_reaches_the_network(tmp_path, listener):
    note = str(tmp_path / "note")
    assert run(tmp_path, listener, P._sandbox(note, False, True)) == "reach:ok unix:ok"
    assert "network (granted)" in open(note).read()


@pytest.mark.skipif(P.no_network_filter() is None, reason="no seccomp filter for this machine")
def test_the_filter_alone_refuses_network_sockets(tmp_path, listener):
    """What a plugin gets inside Docker, where the network namespace is refused."""
    import ctypes

    def only_filter():
        libc = ctypes.CDLL(None, use_errno=True)
        libc.prctl(P.PR_SET_NO_NEW_PRIVS, 1, 0, 0, 0)
        assert P._install_filter(libc, P.no_network_filter())
    assert run(tmp_path, listener, only_filter) == "reach:refused unix:ok"


def test_an_unsigned_file_never_takes_the_place_of_an_official_copy(tmp_path):
    import io, json, zipfile
    from meshfu.plugin_host import package as PK

    def mfp(text, version="1.2.1"):
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr("meshfu-plugin.json", json.dumps({"manifest": 2, "id": "automation", "name": "Automation", "version": version, "api": 2,
                                                        "author": "someone", "license": "MIT", "kind": ["server"], "requires": []}))
            z.writestr("server/__init__.py", text)
        return buf.getvalue()
    dest = tmp_path / "plugins" / "automation" / "1.2.1" / "server"
    dest.mkdir(parents=True)
    (dest / "__init__.py").write_text("# the official code\n")
    with pytest.raises(PK.PackageError) as e:
        PK.unpack(mfp("# not the official code\n"), str(tmp_path / "plugins"), installed=lambda pid, v: "official")
    assert "already installed" in str(e.value) and (dest / "__init__.py").read_text() == "# the official code\n"
    assert not (tmp_path / "plugins" / "automation" / "1.2.1.new").exists()
    info = PK.unpack(mfp("# a newer someone's own\n", "1.2.2"), str(tmp_path / "plugins"), installed=lambda pid, v: "official" if v == "1.2.1" else None)
    assert info["trust"] == "unchecked"                         # a version of its own is still accepted, as unchecked
