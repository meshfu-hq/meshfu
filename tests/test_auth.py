import time
import pytest
from meshfu.core.auth import Auth, AuthError
from meshfu.core.store import Store


def make():
    s = Store(":memory:")
    a = Auth(s, api_token="tok")
    a.add_account("ann", "admin", "correct horse")
    return s, a


def test_sign_in_and_levels():
    s, a = make()
    with pytest.raises(AuthError):
        a.login("ann", "wrong")
    t = a.login("ann", "correct horse")
    assert a.who(t)["role"] == "admin" and a.who("tok")["role"] == "admin" and a.who("nope") is None
    a.logout(t)
    assert a.who(t) is None
    assert "pw" not in a.accounts()[0]


def test_the_last_administrator_cannot_be_removed():
    s, a = make()
    with pytest.raises(AuthError):
        a.edit_account(1, "ann", role="viewer")
    with pytest.raises(AuthError):
        a.edit_account(1, "ann", disabled=True)
    assert a.accounts()[0]["role"] == "admin" and a.accounts()[0]["disabled"] == 0


def test_break_glass_works_once_and_is_recorded():
    s, a = make()
    code = a.glass_issue("operator", 20)
    t = a.glass_redeem(code.lower(), "10.0.0.9")
    who = a.who(t)
    assert who["role"] == "operator" and who["kind"] == "breakglass" and who["expires"] - time.time() <= 20 * 60
    with pytest.raises(AuthError):
        a.glass_redeem(code)
    assert s.pref("glass_unreviewed") == 1
    whats = [r["what"] for r in s.audit_list()]
    assert "BREAK GLASS used" in whats and "break-glass code issued" in whats and "break-glass code refused" in whats
    with pytest.raises(AuthError):
        a.glass_issue("viewer")


def test_a_stale_break_glass_code_is_refused():
    s, a = make()
    code = a.glass_issue()
    s._run("UPDATE glass SET expires=?", (time.time() - 1,))
    with pytest.raises(AuthError):
        a.glass_redeem(code)


def test_parallel_wrong_passwords_are_all_counted(monkeypatch):
    """Sign-ins run in a thread pool and the password check is slow: a burst of parallel guesses is still limited to five."""
    import threading
    import meshfu.core.auth as A
    s, a = make()
    slow = A._check_pw
    monkeypatch.setattr(A, "_check_pw", lambda p, stored: (time.sleep(0.05), slow(p, stored))[1])
    out, go = [], threading.Barrier(30)

    def guess():
        go.wait()
        try:
            a.check("ann", "a wrong guess")
        except AuthError as e:
            out.append(str(e))
    ts = [threading.Thread(target=guess) for _ in range(30)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert sum("Incorrect" in m for m in out) == 5 and sum("Too many" in m for m in out) == 25
    with pytest.raises(AuthError, match="Too many"):
        a.login("ann", "correct horse")                                # the right one waits too


def test_right_password_after_a_few_wrong_ones_and_many_other_names():
    s, a = make()
    for _ in range(4):
        with pytest.raises(AuthError, match="Incorrect"):
            a.check("ann", "wrong")
    assert a.check("ann", "correct horse")["name"] == "ann"           # under the limit: in, and the count starts again
    for _ in range(5):
        with pytest.raises(AuthError):
            a.check("ann", "wrong")
    a._fails.update({("name", "-sign-in", "name%d" % i): [time.time()] for i in range(10001)})   # failing once for 10,001 other names
    with pytest.raises(AuthError, match="Incorrect"):
        a.check("someone else", "x")
    with pytest.raises(AuthError, match="Too many"):
        a.check("ann", "correct horse")                                # still refused: not forgotten with the rest
    a._fails.update({("name", "-sign-in", "old%d" % i): [time.time() - 3600] for i in range(10001)})
    with pytest.raises(AuthError):
        a.check("one more", "x")
    assert not any(k[-1].startswith("old") for k in a._fails) and ("name", "-sign-in", "ann") in a._fails   # old ones go, recent ones stay


def test_a_non_ascii_token_is_not_valid():
    s, a = make()
    assert a.who("\xe9") is None and a.who("toké") is None and a.who("tok")["role"] == "admin"


def test_values_of_another_type_are_refused_not_crashed():
    s, a = make()
    for bad in ((["ann"], "admin", "correct horse"), ("bob", "admin", 12345678), ("bob", {"x": 1}, "correct horse")):
        with pytest.raises(AuthError):
            a.add_account(*bad)
    with pytest.raises(AuthError):
        a.edit_account(1, "ann", password=12345678)
    with pytest.raises(AuthError):
        a.edit_account(1, "ann", role=["admin"])
    with pytest.raises(AuthError):
        a.check(["ann"], "correct horse")
    with pytest.raises(AuthError):
        a.check("ann", b"correct horse")
    assert a.who(12345) is None and a.who(b"tok") is None and a.who("tök") is None


def test_the_same_account_made_twice_at_once_is_refused_not_an_error(tmp_path):
    """Found by racing requests: the second of two at the same moment raced the name check."""
    import threading
    from meshfu.core.store import Store
    from meshfu.core.auth import Auth, AuthError
    a = Auth(Store(str(tmp_path / "db.sqlite")))
    out, gate = [], threading.Barrier(8)

    def one():
        gate.wait()
        try:
            a.add_account("racer", "viewer", "long enough pw")
            out.append("ok")
        except AuthError:
            out.append("refused")
    ts = [threading.Thread(target=one) for _ in range(8)]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert out.count("ok") == 1 and out.count("refused") == 7


def test_a_break_glass_code_opens_one_session_even_when_redeemed_at_once(tmp_path):
    import threading
    from meshfu.core.store import Store
    from meshfu.core.auth import Auth, AuthError
    store = Store(str(tmp_path / "m.db"))
    auth = Auth(store)
    for _ in range(5):
        code = auth.glass_issue("admin", 15)
        ok, go = [], threading.Barrier(12)

        def redeem():
            go.wait()
            try:
                ok.append(auth.glass_redeem(code))
            except AuthError:
                pass
        ts = [threading.Thread(target=redeem) for _ in range(12)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        assert len(ok) == 1


def test_wrong_passwords_lock_out_only_the_address_they_come_from(capsys):
    s, a = make()
    for _ in range(5):
        with pytest.raises(AuthError, match="Incorrect"):
            a.check("ann", "wrong", address="10.0.0.66")
    with pytest.raises(AuthError, match="Too many"):
        a.check("ann", "correct horse", address="10.0.0.66")          # the guesser is refused, right password or not
    assert a.check("ann", "correct horse", address="10.0.0.7")["name"] == "ann"     # ann herself, elsewhere, still gets in


def test_an_address_guessing_many_names_is_blocked_for_everything(capsys):
    s, a = make()
    for i in range(20):                                                 # a few tries at each of many names
        with pytest.raises(AuthError, match="Incorrect"):
            a.check("name%d" % (i // 3), "wrong", address="10.0.0.66")
    assert "sign-in blocked for 10.0.0.66 for 10 minutes" in capsys.readouterr().err      # one line a firewall can act on
    with pytest.raises(AuthError, match="Too many"):
        a.check("ann", "correct horse", address="10.0.0.66")
    assert a.check("ann", "correct horse", address="10.0.0.7")["name"] == "ann"
    a._fails[("address", "10.0.0.66")] = [t - 601 for t in a._fails[("address", "10.0.0.66")]]   # ten minutes later
    assert a.check("ann", "correct horse", address="10.0.0.66")["name"] == "ann"
