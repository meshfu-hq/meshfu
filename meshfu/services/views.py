"""The simple view and the kids' screen: which view each account uses, and who may leave it.

Three views: "full" (MeshFu as it always was), "simple" (four big buttons: Messages, Where is everyone, I'm OK or I need
help, Find; no channel numbers, signal figures, presets or settings) and "kids" (three buttons: I'm OK, come and get me,
where am I; a PIN to leave it). Kept in the preference "views", by account name:

    {"start": view an administrator chose for the account (or None), "leave": may it switch to the full view itself,
     "now": the view it is in, "pin": scrypt hash of the PIN that leaves the kids' screen (or None), "by": who set it,
     "pin_self": true when the account chose that PIN itself}

Anyone may move from the full view to the simple view or the kids' screen and back. An administrator may make the simple
view or the kids' screen an account's start, with or without the right to leave it. Leaving the kids' screen always
takes its PIN; five wrong PINs in a minute and it waits a minute. A PIN the account chose itself does not take an
account kept from leaving to the full view (else it would go to the kids' screen, set a PIN and leave with it).

For an ordinary account these are pages, not permissions: what it may do on the server is still its role. The two
simplified levels, adult and kid (api/simple_access.py), are permissions: an adult account always has the simple view and a
kid account the kids' screen, and the server answers them only with what that view needs.
"""
import re
import time

from ..core.auth import _check_pw, _hash_pw

MODES = ("full", "simple", "kids")
LEVEL_VIEW = {"adult": "simple", "kid": "kids"}          # the simplified levels always have their view (api/simple_access.py)
PIN = re.compile(r"\d{4,8}")
TRIES, WAIT_S = 5, 60


class ViewError(Exception):
    pass


class Views:
    def __init__(self, store, clock=time.time):
        self.store, self.clock = store, clock
        self._wrong = {}                                     # account -> [times of wrong PINs]

    def _all(self):
        v = self.store.pref("views")
        return v if isinstance(v, dict) else {}

    def _save(self, allv):
        self.store.set_pref("views", allv)

    def _one(self, name):
        v = self._all().get(str(name)) or {}
        start = v.get("start") if v.get("start") in MODES else None
        now = v.get("now") if v.get("now") in MODES else (start or "full")
        return {"start": start, "leave": bool(v.get("leave", True)), "now": now, "pin": v.get("pin") or None, "by": v.get("by") or "",
                "pin_self": bool(v.get("pin") and v.get("pin_self"))}

    def of(self, name):
        """What the page needs: the view to show, whether this account may go back to the full view by itself, whether
        a PIN is set, and whether an administrator chose its view."""
        v = self._one(name)
        return {"mode": v["now"], "start": v["start"] or "full", "may_leave": v["leave"] or v["start"] in (None, "full"),
                "pin": bool(v["pin"]), "chosen_by_admin": bool(v["by"])}

    def _check_pin(self, name, pin):
        now = self.clock()
        tries = [t for t in self._wrong.get(name, []) if now - t < WAIT_S]
        if len(tries) >= TRIES:
            raise ViewError("Too many wrong PINs. Wait a minute and try again.")
        v = self._one(name)
        if not v["pin"] or not _check_pw(str(pin or ""), v["pin"]):
            self._wrong[name] = tries + [now]
            raise ViewError("Incorrect PIN.")
        self._wrong.pop(name, None)

    def choose(self, name, mode, pin=None, new_pin=None):
        """The account's own move between views. Into the kids' screen: a PIN is set first (new_pin) unless one is.
        Out of it: its PIN. To the full view: only if an administrator did not keep it from leaving."""
        if mode not in MODES:
            raise ViewError("Choose the full view, the simple view or the kids' screen.")
        v = self._one(name)
        if mode == v["now"]:
            return self.of(name)
        unlocked = False
        if v["now"] == "kids":                               # the kids' screen is left with its PIN, to any view
            self._check_pin(name, pin)
            unlocked = not v["pin_self"]                     # its own PIN does not let a kept account out to the full view
        if mode == "full" and not unlocked and not v["leave"] and v["start"] in ("simple", "kids"):
            raise ViewError("Only an administrator can switch this account to the full view.")
        allv = self._all()
        rec = dict(allv.get(str(name)) or {})
        if mode == "kids" and not v["pin"]:
            if not PIN.fullmatch(str(new_pin or "")):
                raise ViewError("Choose a PIN of 4 to 8 digits first. It is needed to leave the kids' screen.")
            rec["pin"], rec["pin_self"] = _hash_pw(str(new_pin)), True
        rec["now"] = mode
        allv[str(name)] = rec
        self._save(allv)
        return self.of(name)

    def set(self, name, start, leave=True, pin=None, clear_pin=False, by="admin"):
        """An administrator's choice for an account: the view it starts in (and is put in now), whether it may switch to
        the full view by itself, and the PIN that leaves the kids' screen."""
        if start not in MODES:
            raise ViewError("Choose the full view, the simple view or the kids' screen.")
        allv = self._all()
        rec = dict(allv.get(str(name)) or {})
        if pin not in (None, ""):
            if not PIN.fullmatch(str(pin)):
                raise ViewError("A PIN is 4 to 8 digits.")
            rec["pin"] = _hash_pw(str(pin))
            rec.pop("pin_self", None)
        elif clear_pin:
            rec.pop("pin", None)
            rec.pop("pin_self", None)
        if start == "kids" and not rec.get("pin"):
            raise ViewError("Set a PIN for the kids' screen: it is needed to leave it.")
        if start == "full":
            rec.pop("start", None)
            rec["leave"] = True
            rec.pop("by", None)
        else:
            rec["start"], rec["leave"], rec["by"] = start, bool(leave), str(by)
        rec["now"] = start
        allv[str(name)] = rec
        self._save(allv)
        self._wrong.pop(str(name), None)
        return self.of(name)

    def listing(self, accounts):
        """Every account with its view, for administrators (never the PIN itself)."""
        out = []
        for a in accounts:
            if a["role"] in LEVEL_VIEW:                      # adult and kid accounts: their level decides (api/simple_access.py)
                out.append({"id": a["id"], "name": a["name"], "role": a["role"], "disabled": bool(a.get("disabled")), "start": LEVEL_VIEW[a["role"]],
                            "now": LEVEL_VIEW[a["role"]], "leave": False, "pin": False, "by_level": True})
                continue
            v = self._one(a["name"])
            out.append({"id": a["id"], "name": a["name"], "role": a["role"], "disabled": bool(a.get("disabled")), "start": v["start"] or "full",
                        "now": v["now"], "leave": v["leave"] or v["start"] in (None, "full"), "pin": bool(v["pin"])})
        return out

    def forget(self, name):
        allv = self._all()
        if allv.pop(str(name), None) is not None:
            self._save(allv)
