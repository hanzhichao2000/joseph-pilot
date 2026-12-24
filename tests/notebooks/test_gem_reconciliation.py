"""Offline checks for the GEM account reconciliation."""

import json
from datetime import date, datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[2]
SHARED = ROOT / "notebooks/dual-momentum"
GEM = SHARED / "gem"
ACCOUNTS = ["Rotation", "Equal_weight", "SPY", "ACWX", "AGG"]


@pytest.fixture
def gem_check(monkeypatch):
    monkeypatch.syspath_prepend(str(SHARED))
    import gem_check

    return gem_check


def test_check_reports_first_difference_beyond_tolerance(gem_check):
    a = [("d1", 1.0), ("d2", 2.0)]
    assert gem_check.check(a, a, 2)["first_difference"] is None
    assert gem_check.check(a, [a[0], ("d2", 2.0 + 5e-8)], 2)["first_difference"] is None
    assert gem_check.check(a, [a[0], ("d2", 3.0)], 2)["first_difference"] == "d2"
    dated = [(date(2015, 1, 2), 1.0), (datetime(2015, 1, 5), 2.0)]
    assert gem_check.check(dated, [("2015-01-02", 1.0), ("2015-01-05", 2.0)], 2)["max_abs_usd"] == 0
    for broken in (
        a[::-1],
        [a[0]],
        [a[0], a[0]],
        [a[0], ("d2", float("nan"))],
        [a[0], ("d2", None)],
        [a[0], ("d3", 2.0)],
    ):
        with pytest.raises(ValueError):
            gem_check.check(a, broken, 2)


def test_mapping_and_constants_match_the_lessons(gem_check):
    assert list(gem_check.NAMES.values()) == ACCOUNTS
    assert set(gem_check.NAMES) == {
        "Rotation",
        "Equal weight",
        "NYSE_ARCA.SPY",
        "NASDAQ.ACWX",
        "NYSE_ARCA.AGG",
    }
    assert gem_check.HURDLE == "NYSE_ARCA.BIL" and gem_check.HURDLE not in gem_check.NAMES.values()
    assert gem_check.SESSIONS == 2516 and gem_check.TOLERANCE == 1e-7
    assert gem_check.CAPITAL == 100_000


def test_self_test_passes_and_detects_tampering(gem_check):
    gem_check.self_test()
    paths, results = gem_check.synthetic()
    with pytest.raises(ValueError, match="account set differs"):
        gem_check.compare({**paths, "Extra": paths["Rotation"]}, results, sessions=8)
    with pytest.raises(ValueError, match="account set differs"):
        gem_check.compare(paths, SimpleNamespace(instances={}), sessions=8)


def test_reconcile_reads_pyarrow_tables_like_the_published_results(gem_check):
    pa = pytest.importorskip("pyarrow")
    paths, results = gem_check.synthetic()
    for instance in results.instances.values():
        for name, table in instance.tables.items():
            rows = [
                {
                    key: date.fromisoformat(value) if key.endswith("date") and value else value
                    for key, value in row.items()
                }
                for row in table.to_pylist()
            ]
            instance.tables[name] = pa.Table.from_pylist(rows)
    report = gem_check.reconcile(paths, results, sessions=len(gem_check.SESSION_DAYS))
    assert list(report["accounts"]) == ACCOUNTS
    assert all(facts["days"] == 8 for facts in report["accounts"].values())
    assert report["accounts"]["SPY"]["max_abs_usd"] == pytest.approx(1e-9, rel=0.01)
    assert report["accounts"]["SPY"]["first_difference"] is None
    assert report["audit"]["Rotation"]["first_signal_date"] == "2014-12-31"
    assert report["audit"]["SPY"]["signal_dates"] == 1


def test_audit_labels_signal_dates_and_fill_dates_separately(gem_check):
    _, results = gem_check.synthetic()
    facts = gem_check.audit(results)
    rotation, single = facts["Rotation"], facts["AGG"]
    assert rotation["signal_dates"] == 4 and rotation["fill_dates"] == 4
    assert rotation["first_signal_date"] == "2014-12-31"  # warm-up month-end close
    assert rotation["first_fill_date"] == "2015-01-02"  # next session
    assert (
        rotation["last_signal_date"] == "2015-03-31" and rotation["last_fill_date"] == "2015-04-01"
    )
    assert rotation["first_fill_is_next_session"] and rotation["orders_off_next_session"] == []
    assert rotation["last_signal_has_forward_session"] is True
    assert single["signal_dates"] == 1 and single["first_fill_date"] == "2015-01-02"
    assert single["dividend_accruals"] == 1 and single["fees_usd"] == 5.0
    assert json.dumps(facts)  # the report stays serializable


def test_last_signal_without_a_forward_session_may_not_fill(gem_check):
    paths, results = gem_check.synthetic()
    rows = results.instances["AGG"].tables["decisions"].to_pylist()
    rows[0]["trading_date"] = gem_check.SESSION_DAYS[-1]
    rows[0]["execution_date"] = None
    results.instances["AGG"].tables["decisions"] = gem_check._Table(gem_check._rows(rows))
    facts = gem_check.audit(results)["AGG"]
    assert facts["last_signal_has_forward_session"] is False
    with pytest.raises(ValueError, match="first fill does not follow"):
        gem_check.reconcile(paths, results, sessions=len(gem_check.SESSION_DAYS))


def test_summary_table_names_days_difference_and_first_date(gem_check):
    paths, results = gem_check.synthetic()
    summary = gem_check.compare(paths, results, sessions=8)
    text = gem_check.format_summary(summary)
    assert "days" in text and "max abs USD" in text and "first difference" in text
    assert all(name in text for name in ACCOUNTS)


@pytest.mark.parametrize("day", ["2015-01-30", "2015-03-02"])
def test_later_fill_must_follow_its_own_signal(gem_check, day):
    paths, results = gem_check.synthetic()
    fills = results.instances["Rotation"].tables["fills"].columns
    fills["trading_date"][1] = day
    with pytest.raises(ValueError, match="fill.*next session"):
        gem_check.reconcile(paths, results, sessions=8)


def test_each_fill_needs_an_order_even_when_other_fills_match(gem_check):
    paths, results = gem_check.synthetic()
    fills = results.instances["Rotation"].tables["fills"].columns
    fills["order_id"][1] = "unknown"
    with pytest.raises(ValueError, match="unknown order"):
        gem_check.reconcile(paths, results, sessions=8)


def test_saved_sources_match_configuration():
    import yaml

    config = yaml.safe_load((GEM / "batch.yaml").read_text())
    lesson = json.loads((GEM / "05_joseph_batch.ipynb").read_text())
    first = next(cell for cell in lesson["cells"] if cell["cell_type"] == "code")
    shown = "".join(first["outputs"][0]["data"]["text/plain"])
    for key, providers in config["dal"]["sources"].items():
        assert f"{key}: {providers[0]}" in shown


def test_split_order_rejects_only_the_late_fill(gem_check):
    paths, results = gem_check.synthetic()
    fills = results.instances["Rotation"].tables["fills"].columns
    for values in fills.values():
        values.append(values[1])
    fills["fee"][1] = fills["fee"][-1] = 2.5
    gem_check.reconcile(paths, results, sessions=8)
    fills["trading_date"][-1] = "2015-03-02"
    with pytest.raises(ValueError, match="fills off the next session"):
        gem_check.reconcile(paths, results, sessions=8)


def test_compare_failure_captures_private_equity_and_order_diagnostics(gem_check, monkeypatch):
    monkeypatch.syspath_prepend(str(SHARED))
    import gem_reconcile

    paths, results = gem_check.synthetic()
    instance = results.instances["SPY"]
    instance.tables["daily"].columns["equity"][3] += 25
    orders = instance.tables["orders"].columns
    orders["status"][0] = "REJECTED"
    orders["reason"][0] = "unsupported bar class"
    with pytest.raises(AssertionError) as caught:
        gem_check.compare(paths, results, sessions=8)
    details = gem_reconcile._comparison_failure(paths, results, caught.value.args[0])
    row = details["SPY"]
    assert row["date"] == caught.value.args[0]["SPY"]["first_difference"]
    assert row["expected_equity"] == list(paths["NYSE_ARCA.SPY"].values())[3]
    assert row["actual_equity"] == gem_check.daily_equity(instance)[3][1]
    assert row["equity_difference"] == pytest.approx(25)
    assert row["first_order_status"] == "REJECTED"
    assert row["first_order_reason"] == "unsupported bar class"
    assert json.dumps(details)


def test_lesson_assertion_preserves_generic_blocked_report(gem_check, monkeypatch):
    monkeypatch.syspath_prepend(str(SHARED))
    import gem_reconcile

    def fail(*args, **kwargs):
        raise AssertionError({"unexpected": "lesson failure"})

    monkeypatch.setattr(gem_reconcile, "_execute", fail)
    monkeypatch.chdir(ROOT)
    status = gem_reconcile.reconcile_live(GEM, requests=gem_reconcile._Requests(interval=0))
    assert status["status"] == "blocked"
    assert status["error"] == "AssertionError"
    assert status["request_count"] == 0
    assert "comparison" not in status and "failure_details" not in status
