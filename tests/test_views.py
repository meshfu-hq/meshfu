"""The simple view and the kids' screen: each account's own move between views, the PIN that leaves the kids' screen,
and an administrator's choice for an account (services/views.py, api/view_routes.py)."""
from meshfu.services.views import Views, ViewError

import pytest

from test_services import H, client  # noqa: F401  (the fixture)


class Prefs:
    def __init__(self):
        self.p = {}

    def pref(self, k):
        return self.p.get(k)

    def set_pref(self, k, v):
        self.p[k] = v


def test_off_at_first_and_ones_own_move():
    v = Views(Prefs())
    assert v.of("sam") == {"mode": "full", "start": "full", "may_leave": True, "pin": False, "chosen_by_admin": False}
    assert v.choose("sam", "simple")["mode"] == "simple"
    assert v.choose("sam", "full")["mode"] == "full"
    with pytest.raises(ViewError, match="PIN of 4 to 8 digits"):
        v.choose("sam", "kids")
    with pytest.raises(ViewError, match="PIN of 4 to 8 digits"):
        v.choose("sam", "kids", new_pin="12a4")
    assert v.choose("sam", "kids", new_pin="2468")["mode"] == "kids"
    with pytest.raises(ViewError):
        v.choose("sam", "nonsense")


def test_the_kids_screen_is_left_with_its_pin_and_waits_after_wrong_ones():
    now = [1000.0]
    s = Prefs()
    v = Views(s, clock=lambda: now[0])
    v.choose("kid", "kids", new_pin="1357")
    assert "1357" not in str(s.p) and s.p["views"]["kid"]["pin"].startswith("scrypt$")      # the PIN is kept hashed
    with pytest.raises(ViewError, match="Incorrect PIN"):
        v.choose("kid", "full")
    for _ in range(4):
        with pytest.raises(ViewError, match="Incorrect PIN"):
            v.choose("kid", "full", pin="0000")
    with pytest.raises(ViewError, match="Too many"):
        v.choose("kid", "full", pin="1357")                       # even the right one waits now
    now[0] += 61
    assert v.choose("kid", "simple", pin="1357")["mode"] == "simple"
    assert v.choose("kid", "kids")["mode"] == "kids"               # back in: the PIN is already set


def test_an_administrators_choice():
    v = Views(Prefs())
    with pytest.raises(ViewError, match="Set a PIN"):
        v.set("gran", "kids")
    out = v.set("gran", "simple", leave=False, by="ann")
    assert out == {"mode": "simple", "start": "simple", "may_leave": False, "pin": False, "chosen_by_admin": True}
    with pytest.raises(ViewError, match="Only an administrator"):
        v.choose("gran", "full")
    assert v.choose("gran", "kids", new_pin="9999")["mode"] == "kids"
    with pytest.raises(ViewError, match="Only an administrator"):
        v.choose("gran", "full", pin="9999")                         # a PIN it chose itself is no way out to the full view
    assert v.choose("gran", "simple", pin="9999")["mode"] == "simple"   # back to the view the administrator chose
    assert v.choose("gran", "kids")["mode"] == "kids"
    v.set("gran", "kids", pin="4321", leave=False, by="ann")
    with pytest.raises(ViewError, match="Incorrect PIN"):
        v.choose("gran", "simple", pin="9999")                       # the administrator's new PIN replaced it
    assert v.choose("gran", "full", pin="4321")["mode"] == "full"    # the administrator's PIN leaves to any view
    assert v.set("gran", "full")["mode"] == "full" and v.of("gran")["may_leave"] and not v.of("gran")["chosen_by_admin"]
    with pytest.raises(ViewError, match="4 to 8 digits"):
        v.set("gran", "simple", pin="12")


def test_routes(client):  # noqa: F811
    assert client.get("/api/me", headers=H).json()["view"]["mode"] == "full"
    client.post("/api/accounts", json={"name": "kid", "role": "viewer", "password": "kid password"}, headers=H)
    assert client.put("/api/views/nobody", json={"start": "simple"}, headers=H).status_code == 404
    assert client.put("/api/views/kid", json={"start": "kids"}, headers=H).status_code == 400
    r = client.put("/api/views/kid", json={"start": "kids", "pin": "2580", "leave": False}, headers=H).json()
    row = next(a for a in r["accounts"] if a["name"] == "kid")
    assert (row["start"], row["now"], row["leave"], row["pin"]) == ("kids", "kids", False, True) and "2580" not in str(r)
    assert any(a["what"] == "account view set" for a in client.get("/api/audit", headers=H).json())
    client.post("/api/login", json={"name": "kid", "password": "kid password"})
    assert client.get("/api/me").json()["view"]["mode"] == "kids"
    assert client.get("/api/views").status_code == 403 and client.put("/api/views/kid", json={"start": "full"}).status_code == 403
    assert client.post("/api/view", json={"mode": "full", "pin": "1111"}).status_code == 400
    assert client.post("/api/view", json={"mode": "full", "pin": "2580"}).json()["mode"] == "full"
    assert client.get("/api/view").json()["mode"] == "full"
