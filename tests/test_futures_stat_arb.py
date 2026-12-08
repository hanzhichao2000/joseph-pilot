import importlib.util
import json
import socket
import subprocess
import sys
from datetime import datetime, time, timedelta
from pathlib import Path

import pandas as pd
import pytest
from joseph_api import RevisionRecord
from joseph_dal.exceptions import RevisionVerificationError

from joseph_pilot.manifest import Manifest
from joseph_pilot.strategies.futures_stat_arb.simulation import (
    Schedule,
    roll_at,
    simulate,
    validate_inputs,
)

SCRIPT = Path(__file__).resolve().parents[1] / "examples/futures-stat-arb/run.py"
SPEC = importlib.util.spec_from_file_location("futures_stat_arb_example", SCRIPT)
assert SPEC is not None and SPEC.loader is not None
example = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(example)


def test_synthetic_run_is_offline_and_reproducible(tmp_path, monkeypatch):
    def no_network(*args, **kwargs):
        pytest.fail("synthetic run attempted network access")

    monkeypatch.setattr(socket.socket, "connect", no_network)
    monkeypatch.setattr(socket.socket, "connect_ex", no_network)
    monkeypatch.setattr(socket, "getaddrinfo", no_network)
    first, manifest = example.run(tmp_path / "first")
    second, _ = example.run(tmp_path / "second")
    assert first == second
    for name in ("audit.json", "config.json", "manifest.json"):
        assert (tmp_path / "first" / name).read_bytes() == (tmp_path / "second" / name).read_bytes()
    assert Manifest.model_validate_json((tmp_path / "first/manifest.json").read_text()) == manifest
    assert set(manifest.inputs) == {example.BARS, example.CONTRACTS}
    for name, expected in example.read_expectations().items():
        assert manifest.inputs[name].content_digest == expected.content_digest


def test_scores_roll_and_held_contract_fills_match_hand_calculation(tmp_path):
    audit, _ = example.run(tmp_path / "run")
    first = audit["days"][1]
    assert [order["instrument"] for order in first["orders"]] == list("ABCDEF")
    assert [order["side"] for order in first["orders"]] == [1, 1, 1, -1, -1, -1]
    assert first["signal_cutoff"] == "2024-01-03T10:00:00"
    assert first["coverage"][0]["price"] == pytest.approx(106)
    assert first["rankings"][0]["feature"] == pytest.approx(0.06)
    rolled = audit["days"][2]
    transition = rolled["rolls"][0]
    assert (transition["outgoing"], transition["incoming"]) == ("A-01", "A-02")
    assert transition["factor"] == pytest.approx(1.10)
    assert transition["available_at"] == "2024-01-04T09:01:00"
    ranked_a = next(row for row in rolled["rankings"] if row["instrument"] == "A")
    assert ranked_a["feature"] == pytest.approx(0)
    entry_a = first["entries"][0]
    exit_a = rolled["exits"][0]
    assert entry_a["price"] == pytest.approx(100)
    assert exit_a["price"] == pytest.approx(105)
    assert entry_a["symbol"] == exit_a["symbol"] == "A-01"
    assert exit_a["return"] == pytest.approx(0.05)
    assert rolled["gross_return"] == pytest.approx(0.05 / 6)


def test_roll_anchors_are_unavailable_until_the_incoming_bar_end(tmp_path):
    example.run(tmp_path / "run")
    revisions = example.load_inputs(tmp_path / "run", example.read_expectations())
    bars, _ = validate_inputs(
        revisions[example.BARS].rows, revisions[example.CONTRACTS].rows, example.SCHEDULE
    )
    at_switch = datetime.fromisoformat("2024-01-04T09:00")
    at_next_close = datetime.fromisoformat("2024-01-04T09:01")
    pending = roll_at(bars, "A-01", "A-02", at_switch, at_switch)
    assert pending["factor"] is None
    assert pending["incoming_anchor"] is None
    available = roll_at(bars, "A-01", "A-02", at_switch, at_next_close)
    assert available["factor"] == pytest.approx(1.10)


def test_roll_at_previous_window_end_uses_outgoing_contract_for_history(tmp_path):
    tables = example.fixture_tables()
    outgoing = next(row for row in tables[example.CONTRACTS] if row["symbol"] == "A-01")
    outgoing["front_until"] = datetime(2024, 1, 3, 11, 30)
    audit, _ = run_counterexample(tmp_path / "revision", tables)
    rolled = audit["days"][2]
    history = next(
        row
        for row in rolled["coverage"]
        if row["role"] == "feature_history" and row["symbol"].startswith("A-")
    )
    assert history["symbol"] == "A-01"
    assert history["window_end"] == "2024-01-03T11:30:00"
    assert history["price"] == pytest.approx(100)
    assert rolled["rolls"][0]["factor"] == pytest.approx(1.10)
    ranked_a = next(row for row in rolled["rankings"] if row["instrument"] == "A")
    assert ranked_a["symbol"] == "A-02"
    assert ranked_a["feature"] == pytest.approx(0)


def test_late_bar_changes_fill_and_never_changes_the_earlier_decision(tmp_path):
    baseline, _ = example.run(tmp_path / "baseline")
    tables = example.fixture_tables()
    for row in tables[example.BARS]:
        if row["symbol"] == "A-01" and row["bar_start"] == datetime(2024, 1, 3, 10, 30):
            row.update(open=160.0, high=160.0, low=160.0, close=160.0)
    revised, _ = run_counterexample(tmp_path / "revision", tables)
    before, after = baseline["days"][1], revised["days"][1]
    for name in ("signal_cutoff", "rankings", "orders"):
        assert before[name] == after[name]
    assert before["entries"][0]["price"] == pytest.approx(100)
    assert after["entries"][0]["price"] == pytest.approx(101)


def run_counterexample(root, tables):
    root.mkdir()
    records = {name: example.write_revision(root, name, rows) for name, rows in tables.items()}
    return example.evaluate(root, records)


def test_a_different_valid_receipt_is_rejected(tmp_path):
    root = tmp_path / "variant"
    tables = example.fixture_tables()
    tables[example.BARS][0]["volume"] += 1
    run_counterexample(root, tables)
    record = RevisionRecord.model_validate_json(
        (root / f"{example.BARS}.revision.json").read_text()
    )
    assert record.content_digest != example.read_expectations()[example.BARS].content_digest
    with pytest.raises(RevisionVerificationError, match=example.BARS):
        example.evaluate(root, example.read_expectations())


@pytest.mark.parametrize(
    ("mutation", "reason"),
    [("missing", "missing_minutes"), ("zero", "zero_volume")],
)
def test_incomplete_held_contract_exit_remains_unresolved(tmp_path, mutation, reason):
    tables = example.fixture_tables()
    held_exit = [
        row
        for row in tables[example.BARS]
        if row["symbol"] == "A-01" and row["bar_start"].date().isoformat() == "2024-01-04"
    ]
    if mutation == "missing":
        tables[example.BARS].remove(held_exit[10])
    else:
        for row in held_exit:
            row["volume"] = 0
    audit, _ = run_counterexample(tmp_path / "revision", tables)
    day = audit["days"][2]
    assert day["exits"][0]["status"] == reason
    assert day["exits"][0]["symbol"] == "A-01"
    assert day["gross_return"] is None
    assert {row["symbol"] for row in audit["unresolved"]} == {"A-01"}
    assert day["orders"] == []


@pytest.mark.parametrize("hour", [9, 10])
def test_missing_signal_or_entry_minute_does_not_substitute_a_contract(tmp_path, hour):
    tables = example.fixture_tables()
    unavailable_minute = datetime(2024, 1, 3, hour, 30)
    tables[example.BARS] = [
        row
        for row in tables[example.BARS]
        if row["symbol"] != "A-01" or row["bar_start"] != unavailable_minute
    ]
    audit, _ = run_counterexample(tmp_path / "revision", tables)
    day = audit["days"][1]
    if hour == 9:
        assert day["decision"] == "fewer_than_six_eligible"
        assert day["orders"] == []
        assert day["excluded"] == [{"instrument": "A", "reason": "unavailable_window"}]
    else:
        assert len(day["orders"]) == 6
        assert day["entries"][0]["symbol"] == "A-01"
        assert day["entries"][0]["status"] == "missing_minutes"
        assert day["entries"][0]["price"] is None
        assert len(day["entries"]) == 6
        assert audit["days"][2]["gross_return"] is None


@pytest.mark.parametrize("mutation", ["orphan", "duplicate", "wrong_date", "wrong_interval"])
def test_invalid_bar_link_or_timing_is_rejected(tmp_path, mutation):
    tables = example.fixture_tables()
    first = tables[example.BARS][0]
    if mutation == "orphan":
        first["symbol"] = "UNKNOWN"
    elif mutation == "duplicate":
        tables[example.BARS].append(first.copy())
    elif mutation == "wrong_date":
        first["trade_date"] = datetime(2024, 1, 4).date()
    else:
        first["bar_end"] = first["bar_start"]
    with pytest.raises(ValueError, match="invalid bar"):
        run_counterexample(tmp_path / "revision", tables)


def test_cli_writes_the_documented_artifacts(tmp_path):
    root = tmp_path / "cli"
    result = subprocess.run(
        [sys.executable, str(SCRIPT), "--work-dir", str(root)],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert "synthetic engineering diagnostic" in result.stdout
    assert json.loads((root / "config.json").read_text())["volume_unit"] == "contracts"


def test_reversal_uses_same_physical_fills_and_equal_weights(tmp_path):
    example.run(tmp_path / "run")
    revisions = example.load_inputs(tmp_path / "run", example.read_expectations())
    bars, universe = validate_inputs(
        revisions[example.BARS].rows, revisions[example.CONTRACTS].rows, example.SCHEDULE
    )
    audit = simulate(bars, universe, example.SCHEDULE, score_mode="negative_lag_one")
    entry, exit_day = audit["days"][1:3]
    assert [row["instrument"] for row in entry["orders"]] == list("FEDCBA")
    assert [row["side"] for row in entry["orders"]] == [1, 1, 1, -1, -1, -1]
    assert all(row["score"] == pytest.approx(-row["feature"]) for row in entry["rankings"])
    assert all(row["signal_cutoff"] == "2024-01-03T10:00:00" for row in entry["orders"])
    assert all(row["earliest_entry"] == "2024-01-03T10:30:00" for row in entry["orders"])
    held = next(row for row in exit_day["exits"] if row["instrument"] == "A")
    assert (held["symbol"], held["side"], held["entry_price"], held["price"]) == (
        "A-01",
        -1,
        100,
        105,
    )
    assert held["return"] == pytest.approx(-0.05)
    assert exit_day["gross_return"] == pytest.approx(-0.05 / 6)


def test_reversal_retains_failed_fill_reason(tmp_path):
    tables = example.fixture_tables()
    tables[example.BARS] = [
        row
        for row in tables[example.BARS]
        if not (row["symbol"] == "A-01" and row["bar_start"] == datetime(2024, 1, 3, 10, 30))
    ]
    root = tmp_path / "revision"
    root.mkdir()
    records = {name: example.write_revision(root, name, rows) for name, rows in tables.items()}
    revisions = example.load_inputs(root, records)
    bars, universe = validate_inputs(
        revisions[example.BARS].rows, revisions[example.CONTRACTS].rows, example.SCHEDULE
    )
    audit = simulate(bars, universe, example.SCHEDULE, score_mode="negative_lag_one")
    entry = next(row for row in audit["days"][1]["entries"] if row["instrument"] == "A")
    assert entry["status"] == "missing_minutes"
    assert audit["days"][2]["gross_return"] is None


def test_provided_scores_use_the_same_contract_orders_and_fills(tmp_path):
    root = tmp_path / "run"
    example.run(root)
    revisions = example.load_inputs(root, example.read_expectations())
    bars, universe = validate_inputs(
        revisions[example.BARS].rows, revisions[example.CONTRACTS].rows, example.SCHEDULE
    )
    reversal = simulate(bars, universe, example.SCHEDULE, score_mode="negative_lag_one")
    scores = {
        example.SCHEDULE.dates[1]: {
            row["instrument"]: row["score"] for row in reversal["days"][1]["rankings"]
        }
    }
    provided = simulate(bars, universe, example.SCHEDULE, scores_by_date=scores)
    assert provided["days"][1]["orders"] == reversal["days"][1]["orders"]
    assert provided["days"][1]["entries"] == reversal["days"][1]["entries"]
    assert provided["days"][2]["exits"] == reversal["days"][2]["exits"]
    assert provided["days"][2]["orders"] == []


def test_five_minute_turnover_replays_the_same_two_windows():
    inputs = example.fixture_tables()
    five_minute = []
    for (symbol, start), rows in pd.DataFrame(inputs[example.BARS]).groupby(
        ["symbol", pd.Grouper(key="bar_start", freq="5min")]
    ):
        five_minute.append(
            {
                "symbol": symbol,
                "trade_date": start.date(),
                "bar_start": start,
                "bar_end": start + timedelta(minutes=5),
                "open": rows["open"].iloc[0],
                "high": rows["high"].max(),
                "low": rows["low"].min(),
                "close": rows["close"].iloc[-1],
                "volume": rows["volume"].sum(),
                "turnover": (rows["close"] * rows["volume"]).sum(),
            }
        )
    schedule = Schedule(example.SCHEDULE.dates, time(9), time(10, 30), bar_minutes=5)
    contracts = pd.DataFrame(inputs[example.CONTRACTS])
    bars, universe = validate_inputs(pd.DataFrame(five_minute), contracts, schedule)
    replay = simulate(bars, universe, schedule)
    assert replay["days"][1]["rankings"][0]["feature"] == pytest.approx(0.06)
    assert replay["days"][2]["gross_return"] == pytest.approx(0.05 / 6)
    assert replay["days"][2]["exits"][0]["symbol"] == "A-01"
    assert replay["days"][2]["rolls"][0]["available_at"] == "2024-01-04T09:05:00"
    assert not replay["unresolved"]

    missing = datetime(2024, 1, 3, 10, 30)
    del bars["A-01"][missing]
    without_bar = simulate(bars, universe, schedule)
    first_entry = without_bar["days"][1]["entries"][0]
    assert first_entry["status"] == "missing_bars"
    assert first_entry["missing_bars"] == [missing.isoformat()]
    assert without_bar["days"][2]["gross_return"] is None

    with pytest.raises(ValueError, match="aligned local windows"):
        Schedule(example.SCHEDULE.dates, time(9), time(10, 31), bar_minutes=5)
    with pytest.raises(ValueError, match="bars or contract schema"):
        validate_inputs(pd.DataFrame(five_minute).drop(columns="turnover"), contracts, schedule)
