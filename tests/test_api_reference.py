"""docs/API-REFERENCE.md is generated from the routes (tools/api_reference.py); it must match the code."""
import io, os, sys

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def test_api_reference_is_current():
    sys.path.insert(0, os.path.join(HERE, "tools"))
    import api_reference
    out = io.StringIO()
    api_reference.main(out)
    have = open(os.path.join(HERE, "docs", "API-REFERENCE.md"), encoding="utf-8").read()
    assert out.getvalue() == have, "docs/API-REFERENCE.md is out of date: run  .venv/bin/python tools/api_reference.py > docs/API-REFERENCE.md"
    assert "| admin |" in have and "| viewer |" in have and "`/api/radios/{radio_id}/messages`" in have


def test_websockets_have_their_own_role_and_description():
    """The call audio socket asks for operator and carries sound, not live events: the reference must say so."""
    sys.path.insert(0, os.path.join(HERE, "tools"))
    import api_reference
    out = io.StringIO()
    api_reference.main(out)
    line = next(l for l in out.getvalue().splitlines() if "`/api/radios/{radio_id}/voice/audio`" in l)
    assert "| operator |" in line and "Live events" not in line
    assert any("`/ws`" in l and "| viewer |" in l for l in out.getvalue().splitlines())
    assert any("`/loom/{radio_id}/api/events`" in l and "| admin |" in l for l in out.getvalue().splitlines())
