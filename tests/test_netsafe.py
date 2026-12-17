import http.server, threading, urllib.error, urllib.request

import pytest

from meshfu.core import netsafe


def test_only_web_addresses():
    for bad in ("file:///etc/passwd", "ftp://example.org/x", "data:text/plain,hi", "gopher://x/", "http:///nohost"):
        with pytest.raises(netsafe.Refused):
            netsafe.check(bad)
    assert netsafe.check("https://tiles.example.org/{z}/{x}/{y}.png")


def test_an_address_from_elsewhere_may_not_lead_to_this_server():
    home = "https://maps.example.org/style.json"
    for inward in ("http://127.0.0.1:8200/api/config", "http://localhost./x", "http://127.0.0.2/x", "http://[::ffff:127.0.0.1]/x",
                   "http://0.0.0.0/x", "http://2130706433/x", "http://169.254.169.254/latest", "http://[::1]/x"):
        with pytest.raises(netsafe.Refused):
            netsafe.check(inward, home)
    assert netsafe.check("http://127.0.0.1:9000/t.png", "http://127.0.0.1:9000/style.json")      # the administrator's own local server
    assert netsafe.check("http://192.168.1.20/t.png", home)                                       # the local network is not this server


def test_a_redirect_into_this_server_is_refused_and_one_elsewhere_followed():
    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == "/in":
                self.send_response(302); self.send_header("Location", "http://127.0.0.1:%d/ok" % self.server.server_port); self.end_headers()
            elif self.path == "/file":
                self.send_response(302); self.send_header("Location", "file:///etc/passwd"); self.end_headers()
            else:
                self.send_response(200); self.end_headers(); self.wfile.write(b"fine")

        def log_message(self, *a):
            pass
    srv = http.server.HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        base = "http://127.0.0.1:%d" % srv.server_port
        # given directly as a local address by an administrator: its own redirects within this machine are allowed
        assert netsafe.urlopen(base + "/in").read() == b"fine"
        with pytest.raises(urllib.error.HTTPError):
            netsafe.urlopen(base + "/file")                                       # never into a file
        # the same redirect, met while following an address from elsewhere, is refused
        with pytest.raises(netsafe.Refused):
            netsafe.urlopen(base + "/in", origin="https://maps.example.org/")
    finally:
        srv.shutdown()
