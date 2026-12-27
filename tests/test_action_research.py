import importlib.util
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location(
    "action_research", Path(__file__).parents[1] / "notebooks/dual-momentum/action_research.py"
)
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)


def test_derive_and_reconcile():
    rows = [
        {"symbol": "X", "date": "01", "close": 10, "adjusted_close": 10},
        {"symbol": "X", "date": "02", "close": 9.8, "adjusted_close": 10},
    ]
    events, warnings = m.derive(rows, tolerance=0.001, input_digest="abc")
    assert events[0]["cash_dividend"] == pytest.approx(0.2)
    assert not warnings
    native = [{"symbol": "X", "ex_date": "02", "cash_dividend": 0.2}]
    assert m.reconcile(native, events, tolerance=0.001) == (native, [])
    assert m.reconcile(native * 2, events, tolerance=0.001)[1][0][1] == "ambiguous"
    rows[1]["split"] = 2
    assert m.derive(rows, tolerance=0.001, input_digest="abc")[0] == []


def test_scenarios_are_independent():
    sessions = ["01", "02", "03", "05", "06", "07", "08", "09"]
    facts = [{"symbol": "SPY", "ex_date": "01", "event_id": "a"}]
    assumptions, summary = m.payment_scenarios(facts, sessions)
    assert assumptions[0]["payment_date"] == "07"
    assert assumptions[0]["available_date"] == "08"
    assert "payment_date" not in facts[0]
    assert summary["assumed_count"] == 1
    with pytest.raises(ValueError, match="window"):
        m.payment_scenarios(facts, sessions[:5])
