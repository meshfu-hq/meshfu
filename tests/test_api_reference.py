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
