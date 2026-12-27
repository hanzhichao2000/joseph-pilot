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
    events, warnings = m.derive(rows, tolerance=0.001, input_digest="abc", sessions=["01", "02"])
    assert events[0]["cash_dividend"] == pytest.approx(0.2)
    assert "WARNING" in warnings[0]
    native = [{"symbol": "X", "ex_date": "02", "cash_dividend": 0.2}]
    assert m.reconcile(native, events, tolerance=0.001) == (
        [dict(native[0], matched_derived_id=events[0]["event_id"])],
        [],
    )
    assert m.reconcile(native * 2, events, tolerance=0.001)[1][0][1] == "ambiguous"
    rows[1]["conversion_ratio"] = 2
    assert m.derive(rows, tolerance=0.001, input_digest="abc", sessions=["01", "02"])[0] == []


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


def test_missing_negative_noise_and_conflict():
    rows = [
        {"symbol": "X", "date": "01", "close": 10, "adjusted_close": 10},
        {"symbol": "X", "date": "03", "close": 10.2, "adjusted_close": 10},
    ]
    events, warnings = m.derive(
        rows, tolerance=0.001, input_digest="x", sessions=["01", "02", "03"]
    )
    assert not events and "missing adjacent" in warnings[-1]
    events, warnings = m.derive(rows, tolerance=0.001, input_digest="x", sessions=["01", "03"])
    assert not events and "negative" in warnings[-1]
    rows[1]["close"] = 9.9999
    assert not m.derive(rows, tolerance=0.001, input_digest="x", sessions=["01", "03"])[0]
    n = [{"symbol": "X", "ex_date": "03", "cash_dividend": 0.2}]
    d = [{"symbol": "X", "ex_date": "03", "cash_dividend": 0.3}]
    assert m.reconcile(n, d, tolerance=0.001)[1][0][1] == "conflict"


def test_actual_holiday_and_scenario_identity():
    sessions = ["01", "02", "03", "05", "06", "07", "08", "09"]
    facts = [{"symbol": "CN", "ex_date": "01", "event_id": "a", "payment_date": "04"}]
    scenarios, summary = m.payment_scenarios(facts, sessions)
    assert scenarios[0]["payment_date"] == "04"
    assert scenarios[0]["available_date"] == "05"
    assert summary["assumed_count"] == 0
    _, alternative = m.payment_scenarios(
        [{k: v for k, v in facts[0].items() if k != "payment_date"}], sessions
    )
    assert summary["scenario_digest"] != alternative["scenario_digest"]


def test_interleaved_symbols_and_split_without_cash():
    rows = [
        {"symbol": s, "date": d, "close": c, "adjusted_close": 10}
        for d, c in [("01", 10), ("02", 9.8)]
        for s in ("A", "B")
    ]
    candidates, _ = m.derive(rows, tolerance=0.001, input_digest="x", sessions=["01", "02"])
    assert {e["symbol"] for e in candidates} == {"A", "B"}
    assumptions, _ = m.payment_scenarios(
        [{"type": "split", "ex_date": "01", "event_id": "a"}], ["01", "02"]
    )
    assert not assumptions
    with pytest.raises(ValueError, match="precedes"):
        m.payment_scenarios(
            [{"symbol": "A", "ex_date": "02", "event_id": "a", "payment_date": "01"}],
            ["01", "02", "03"],
        )


def test_matching_events_keep_both_ids_and_normalize_units():
    native = {
        "symbol": "X",
        "ex_date": "02",
        "cash_dividend": 2,
        "cash_per_shares": 10,
        "event_id": "n",
    }
    derived = {"symbol": "X", "ex_date": "02", "cash_dividend": 0.2, "event_id": "d"}
    accepted, diff = m.reconcile([native], [derived], tolerance=0.0001)
    assert not diff
    assert accepted[0]["cash_dividend"] == 0.2
    assert accepted[0]["event_id"] == "n"
    assert accepted[0]["matched_derived_id"] == "d"
    assert native["cash_dividend"] == 2
    for bad in (float("nan"), float("inf"), -1):
        with pytest.raises(ValueError):
            m.reconcile([native], [derived], tolerance=bad)
        with pytest.raises(ValueError):
            m.reconcile([native], [dict(derived, cash_dividend=bad)], tolerance=0.01)


def test_mixed_calendar_and_payment_evidence():
    sessions = ["01", "02", "03", "05", "06", "07", "08"]
    events = [
        {"symbol": "A", "event_id": "a", "ex_date": "01", "cash_dividend": 2},
        {
            "symbol": "B",
            "event_id": "b",
            "ex_date": "01",
            "cash_dividend": 2,
            "payment_date": "04",
            "quality": "low",
        },
        {"symbol": "C", "event_id": "c", "ex_date": "01", "conversion_ratio": 2},
    ]
    (assumed, actual), summary = m.payment_scenarios(iter(events), sessions)
    assert assumed["payment_date_basis"] == "assumed_default"
    assert assumed["payment_date_evidence"] == "unavailable"
    assert assumed["quality"] == actual["quality"] == "low"
    assert actual["available_date"] == "05"
    assert summary["assumed_count"] == 1
    assert "WARNING" in summary["warning"]
    assert summary == m.payment_scenarios(events, sessions)[1]


def test_reconcile_rejects_unknown_or_combined_actions():
    cash = {"symbol": "X", "ex_date": "02", "cash_dividend": 0.2}
    split = {"symbol": "X", "ex_date": "02", "conversion_ratio": 2}
    for native, derived in [
        ([dict(cash, type="rights")], []),
        ([dict(cash, conversion_ratio=2)], []),
        ([split], [cash]),
        ([dict(cash, type="split")], []),
    ]:
        with pytest.raises(ValueError, match="action"):
            m.reconcile(native, derived, tolerance=0.01)
    assert m.reconcile([split], [split], tolerance=0.01) == ([split], [])
