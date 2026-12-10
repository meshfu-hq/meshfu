"""ctx.download: a large file streamed into the plugin's own folder, only from granted hosts, never while dark,
nothing left behind when it fails."""
import http.server, os, threading

import pytest
from fastapi.testclient import TestClient
from meshfu.api.app import create_app
from meshfu.config import Config
from meshfu.plugin_host.host import Ctx
from meshfu.plugin_host import scopes as S

BODY = os.urandom(3 * 1024 * 1024 + 7)


class Serve(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/short":
            self.send_response(200); self.send_header("Content-Length", str(len(BODY))); self.end_headers(); self.wfile.write(BODY[:1000]); return
        self.send_response(200); self.send_header("Content-Length", str(len(BODY))); self.end_headers(); self.wfile.write(BODY)

    def log_message(self, *a):
        pass


@pytest.fixture
def server():
    s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Serve)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield "http://127.0.0.1:%d" % s.server_address[1]
    s.shutdown()


def test_download(tmp_path, server, monkeypatch):
    with TestClient(create_app(Config(data_dir=str(tmp_path), demo=True, token="tok"))) as c:
        host = c.app.state.phost
        ctx = Ctx(host, "dl")
        monkeypatch.setattr(host, "granted", lambda pid, account=None: S.parse(["internet:fetch@127.0.0.1"]))
        seen = []
        assert ctx.download(server + "/big", "big.bin", progress=lambda d, t: seen.append((d, t))) == len(BODY)
        assert open(os.path.join(ctx.data_dir, "big.bin"), "rb").read() == BODY and seen[-1] == (len(BODY), len(BODY))
        with pytest.raises(RuntimeError, match="larger"):
            ctx.download(server + "/big", "small.bin", max_bytes=1000)
        with pytest.raises(Exception):
            ctx.download(server + "/short", "short.bin")
        assert not [f for f in os.listdir(ctx.data_dir) if f.startswith(("small", "short"))]
        with pytest.raises(ValueError):
            ctx.download(server + "/big", "../escape.bin")
        with pytest.raises(S.PermissionDenied):
            ctx.download("file:///etc/passwd", "x.bin")
        monkeypatch.setattr(host, "granted", lambda pid, account=None: S.parse(["internet:fetch@example.org"]))
        with pytest.raises(S.PermissionDenied):
            ctx.download(server + "/big", "x.bin")
