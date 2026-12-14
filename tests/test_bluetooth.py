import pytest
from meshfu.services.bluetooth import Pairing, _make_agent

DEV = "/org/bluez/hci0/dev_AA_BB_CC_DD_EE_01"


def test_the_agent_allows_a_pairing_without_a_pin_only_for_the_radio_being_paired_here():
    from dbus_fast import DBusError
    p = Pairing()
    agent = _make_agent(p)
    for call in (lambda: agent.RequestAuthorization(DEV), lambda: agent.AuthorizeService(DEV, "0000110b-0000-1000-8000-00805f9b34fb")):
        with pytest.raises(DBusError):
            call()                                                  # nothing is being paired: a stranger is refused
    p._begin("AA:BB:CC:DD:EE:01", state="pairing")
    with pytest.raises(DBusError):
        agent.RequestAuthorization(DEV)                             # the radio itself asked, not the page
    p._asked = True
    agent.RequestAuthorization(DEV)
    agent.AuthorizeService(DEV, "x")
    with pytest.raises(DBusError):
        agent.RequestAuthorization("/org/bluez/hci0/dev_AA_BB_CC_DD_EE_02")     # another device during that pairing
    p._set(state="done")
    with pytest.raises(DBusError):
        agent.RequestAuthorization(DEV)                             # and nothing once it is over
