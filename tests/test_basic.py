from agent_tools import EVERY_TOOL, add_days, convert_units, hash_text


def test_all_tools_have_descriptions():
    for t in EVERY_TOOL:
        assert t.name and t.description


def test_add_days():
    assert "2026-01-02" in add_days.invoke({"date": "2026-01-01", "days": 1})


def test_convert_units():
    assert "1000" in convert_units.invoke({"value": 1, "from_unit": "km", "to_unit": "m"})


def test_hash_text():
    out = hash_text.invoke({"text": "hello"})
    assert out.startswith("2cf24dba")
