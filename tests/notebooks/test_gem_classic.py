"""Exercise the distributed lessons on invented prices, with no historical input."""

import json
from pathlib import Path

import nbformat
import numpy as np
import pandas as pd
import pytest
from nbclient import NotebookClient

ROOT = Path("notebooks/dual-momentum/gem-classic").resolve()
REPORT = """
import hashlib
bad = bounds.copy()
bad.loc[bad.index[-1], "entry"] += pd.Timedelta(days=1)
try:
    reference(bad, adjusted_open)
except ValueError as error:
    assert "Incorrect entry session" in str(error)
else:
    raise AssertionError("Accepted an incorrect final opening boundary")
import json
print(json.dumps({
    "sessions": sessions.strftime("%Y-%m-%d").tolist(),
    "prices": [hashlib.sha256(bars[k].to_numpy(dtype="<f8").tobytes()).hexdigest() for k in ("open", "close", "adj_close")],
    "decisions": signals.index.strftime("%Y-%m-%d").tolist(),
    "scores": signals[assets].values.tolist(),
    "targets": [s.split(".")[-1] for s in signals.target],
    "entries": bounds.entry.dt.strftime("%Y-%m-%d").tolist(),
    "legs": ledger.legs.tolist(),
    "returns": ledger.net.tolist(),
    "nav": wealth.net.tolist(),
}))
"""


def run_lesson(number, report=REPORT):
    (path,) = ROOT.glob(f"{number}_*.ipynb")
    book = nbformat.read(path, as_version=4)
    nbformat.validate(book)
    assert all(not c.outputs for c in book.cells if c.cell_type == "code")
    book.cells.append(nbformat.v4.new_code_cell(report))
    NotebookClient(
        book, kernel_name="python3", timeout=120, resources={"metadata": {"path": str(ROOT)}}
    ).execute()
    return json.loads(book.cells[-1].outputs[0].text)


def test_keller_hurdle_and_equity_ties():
    choices = run_lesson("01", "import json; print(json.dumps(answer.tolist()))")
    assert choices == ["BND", "VEU", "BND", "SPY"]


def test_classic_dal_and_alpha_match_reference(monkeypatch):
    for name in (
        "SOURCE",
        "MANIFEST",
        "PARQUET",
        "CONTROL_MANIFEST",
        "LAKE_LIBRARY",
        "ACCOUNT_MODE",
    ):
        monkeypatch.delenv(f"GEM_CLASSIC_{name}", raising=False)
    reference = run_lesson("02")
    assert len(reference["sessions"]) == 4298
    assert len(reference["targets"]) == 193
    assert len(reference["entries"]) == 192
    assert len(reference["returns"]) == 191
    for lesson in ("03", "04"):
        result = run_lesson(lesson)
        for key in ("prices", "sessions", "decisions", "targets", "entries", "legs"):
            assert result[key] == reference[key], (lesson, key)
        for key in ("scores", "returns", "nav"):
            np.testing.assert_allclose(result[key], reference[key], rtol=0, atol=1e-12)


def test_classic_batch_cash_and_timing(monkeypatch):
    for name in (
        "SOURCE",
        "MANIFEST",
        "PARQUET",
        "CONTROL_MANIFEST",
        "VOLATILE_DIR",
        "LAKE_LIBRARY",
        "ACCOUNT_MODE",
    ):
        monkeypatch.delenv(f"GEM_CLASSIC_{name}", raising=False)
    book = nbformat.read(ROOT / "05_joseph_batch.ipynb", as_version=4)
    nbformat.validate(book)
    assert book.metadata.kernelspec.name == "batch"
    assert all(not c.outputs for c in book.cells if c.cell_type == "code")
    book.cells.append(
        nbformat.v4.new_code_cell("""
assert audit["reviews"] == 6 and audit["sessions"] == 124
assert audit["dividend_credits"] == 1 and audit["fills"] > 1
assert cfg["trading_gateway"]["params"]["fill_timing"] == "next_open"
assert "participation" not in cfg["trading_gateway"]["params"]
assert "funding_policy" not in cfg["accounts"][0]
assert targets.weight.eq(0.97).all()

# The synthetic switch must spend confirmed sale proceeds at the same open.
day = review.loc[switch, "entry"].iloc[0]
legs = fills.loc[fills.trading_date == day].set_index("side")
assert legs.index.is_unique and set(legs.index) == {"SELL", "BUY"}
sale, buy = legs.loc["SELL"], legs.loc["BUY"]
assert sale.filled_at == buy.filled_at
before = daily.cash.shift().at[day]
proceeds = sale.fill_price * sale.fill_quantity - sale.fee
spent = buy.fill_price * buy.fill_quantity + buy.fee
assert before < spent <= before + proceeds + 1e-6
assert (daily.receivable > 0).any()

def reject(table, key, value, row=0):
    altered = tables[table].copy()
    altered.loc[altered.index[row], key] = value
    try:
        check_account({**tables, table: altered}, bars, scenario, cfg)
    except AssertionError:
        return
    raise AssertionError(f"Audit missed {table}.{key}")

reject("fills", "timestamp", fills.submitted_at.iloc[-1], -1)
reject("fills", "fill_price", fills.fill_price.iloc[0] + 0.01)
reject("daily", "cash", daily.cash.iloc[0] + 1)
reject("daily", "receivable", 0.0, int((daily.receivable > 0).argmax()))
reject("positions", "quantity", tables["positions"].quantity.iloc[0] + 1)

# A ledger can balance internally while charging the wrong trade amount.
wrong = {key: tables[key].copy() for key in ("ledger", "daily")}
book = wrong["ledger"]
day = fills.trading_date.iloc[-1]
first = book.index[book.trading_date == day][0]
book.loc[first, "amount"] += 1
book.loc[first:, "balance_after"] += 1
account = wrong["daily"]
account.loc[account.trading_date >= day, ["cash", "equity"]] += 1
try:
    check_account({**tables, **wrong}, bars, scenario, cfg)
except AssertionError:
    pass
else:
    raise AssertionError("Accepted incorrect trade cash flow")
""")
    )
    NotebookClient(
        book, kernel_name="python3", timeout=180, resources={"metadata": {"path": str(ROOT)}}
    ).execute()


def test_linked_buy_reconciles_a_cancelled_remainder(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT))
    from classic_checks import _check_executions

    # Selling ten shares nets 99.90. With 0.20 cash, five shares at 20
    # plus commission exhaust the balance exactly.
    orders = pd.DataFrame(
        {
            "side": ["SELL", "BUY"],
            "quantity": [10, 6],
            "filled_quantity": [10, 5],
            "status": ["FILLED", "CANCELLED"],
            "trading_date": [1, 1],
            "reason": [None, "unaffordable remainder"],
        },
        index=["sale", "buy"],
    )
    fills = pd.DataFrame(
        {
            "order_id": ["sale", "buy"],
            "fill_id": [1, 2],
            "symbol": ["A", "B"],
            "fill_quantity": [10, 5],
            "fill_price": [10, 20],
            "fee": [0.1, 0.1],
            "filled_at": [1, 1],
        }
    )
    cash = pd.Series({1: 0.20})
    assert _check_executions(orders, fills, cash, "sell_then_buy") == 1
    assert _check_executions(orders, fills, cash, None) == 1
    for malformed in (
        orders.assign(filled_quantity=[10, 0]),
        orders.assign(filled_quantity=[10, 6]),
        orders.assign(filled_quantity=[10, 7]),
        orders.assign(status=["FILLED", "FILLED"]),
        orders.assign(reason=[None, "other"]),
        orders.assign(side=["SELL", "SELL"]),
        orders.assign(trading_date=[0, 1]),
    ):
        with pytest.raises(AssertionError):
            _check_executions(malformed, fills, cash, None)
    for malformed in (
        fills.iloc[:1],
        fills.assign(fill_quantity=[10, 4]),
        fills.assign(filled_at=[0, 1]),
        pd.concat([fills, fills.iloc[:1]]),
    ):
        with pytest.raises(AssertionError):
            _check_executions(orders, malformed, cash, None)
    for balance in (0.19, 20.22, 20.23):
        with pytest.raises(AssertionError):
            _check_executions(orders, fills, pd.Series({1: balance}), None)
    with pytest.raises(AssertionError):
        _check_executions(orders, fills, cash, "sell_and_buy")


def test_independent_accounts_reconcile_between_lessons(monkeypatch):
    for name in (
        "SOURCE",
        "MANIFEST",
        "PARQUET",
        "CONTROL_MANIFEST",
        "VOLATILE_DIR",
        "LAKE_LIBRARY",
        "ACCOUNT_MODE",
    ):
        monkeypatch.delenv(f"GEM_CLASSIC_{name}", raising=False)
    alpha = run_lesson(
        "04",
        """import json
print(json.dumps({'fingerprints': account_fingerprints(account97),
                  'fingerprints100': account_fingerprints(account100),
                  'cancelled_100': audits['100%']['cancelled_remainders'],
                  'reviews': audits['97%']['reviews'],
                  'account_open': account_open, 'bridge': bridge.to_dict(),
                  'block_labels': len(blocks_sample)}))
""",
    )
    batch = run_lesson(
        "05",
        "import json; print(json.dumps({'97': account_fingerprints(tables), '100': account_fingerprints(tables100)}))",
    )
    assert alpha["fingerprints"] == batch["97"]
    assert alpha["fingerprints100"] == batch["100"]
    assert alpha["reviews"] == 6
    assert alpha["account_open"] > 0
    assert abs(alpha["bridge"]["unexplained residual"]) < 1e-6
    assert alpha["bridge"]["target cash reserve"] > 0
    assert alpha["block_labels"] == 176
    assert alpha["cancelled_100"] == 1


def test_future_close_rejected_before_numeric_component(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT))
    import exchange_calendars as xc
    from classic_evaluation import require_available

    calendar = xc.get_calendar("XNYS", start="2009-01-01", end="2010-03-01")
    decision = calendar.session_close("2009-12-31")
    require_available(pd.DatetimeIndex(["2009-11-30", "2009-12-31"]), decision, calendar)
    with pytest.raises(ValueError, match="Future close"):
        require_available(pd.DatetimeIndex(["2009-11-30", "2010-01-29"]), decision, calendar)
    with pytest.raises(ValueError, match="timezone"):
        require_available(pd.DatetimeIndex(["2009-12-31"]), pd.Timestamp("2009-12-31"), calendar)


def test_input_preflight_reports_first_missing_duplicate_and_field(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT))
    from classic_data import account_input_gaps, require_formal_account, validate_rows

    sessions = pd.DatetimeIndex(["2020-01-02", "2020-01-03"])
    rows = [
        {
            "day": day.date(),
            "symbol": "X",
            "open": 2.0,
            "high": 3.0,
            "low": 1.0,
            "close": 2.0,
            "adj_close": 2.0,
            "volume": 10.0,
        }
        for day in sessions
    ]
    assert validate_rows(rows, ["X"], sessions) == 2
    with pytest.raises(ValueError, match="missing symbol/session.*2020, 1, 3"):
        validate_rows(rows[:1], ["X"], sessions)
    with pytest.raises(ValueError, match="duplicate symbol/session"):
        validate_rows(rows + rows[:1], ["X"], sessions)
    bad = [dict(row) for row in rows]
    bad[1]["adj_close"] = float("nan")
    with pytest.raises(ValueError, match="invalid adj_close"):
        validate_rows(bad, ["X"], sessions)
    gaps = account_input_gaps(rows, "ifind")
    assert gaps["payment"]["count"] == 2
    assert gaps["security_status"]["first"] == ["2020-01-02", "X"]
    with pytest.raises(ValueError, match="Unverified account role"):
        require_formal_account({"pilot_preflight": {"source": "ifind", "account_role_gaps": gaps}})
    with pytest.raises(ValueError, match="Synthetic inputs"):
        require_formal_account({"pilot_preflight": {"source": "example", "account_role_gaps": {}}})
    require_formal_account({"pilot_preflight": {"source": "ifind", "account_role_gaps": {}}})


def test_formal_preflight_requires_evidence_not_merely_a_status_default(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT))
    from classic_data import account_input_gaps, require_formal_account

    row = {
        "day": pd.Timestamp("2020-01-02").date(),
        "symbol": "X",
        "tradable": True,
        "dividend": 0.0,
        "split": 1.0,
        "payment": "2020-01-02",
    }
    gaps = account_input_gaps([row], "ifind")
    assert set(gaps) == {"security_status"}
    with pytest.raises(ValueError, match="security_status"):
        require_formal_account({"pilot_preflight": {"source": "ifind", "account_role_gaps": gaps}})


def test_short_end_must_stay_inside_configured_window(monkeypatch, tmp_path):
    monkeypatch.syspath_prepend(str(ROOT))
    from classic_batch import prepare

    with pytest.raises(ValueError, match="within the configured study window"):
        prepare(tmp_path, end="2000-01-01")
    with pytest.raises(ValueError, match="account_mode"):
        prepare(tmp_path, account_mode="unknown")


def test_manifest_demand_reports_mismatch_before_local_replay(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT))
    from classic_data import validate_manifest_demand

    sessions = pd.DatetimeIndex(["2020-01-02", "2020-01-03"])
    demand = [
        {"capability_id": "spot-bar", "day": str(day.date()), "symbol": "X"} for day in sessions
    ]
    validate_manifest_demand({"demand": demand}, ["X"], sessions)
    with pytest.raises(ValueError, match="manifest missing symbol/session.*2020, 1, 3"):
        validate_manifest_demand({"demand": demand[:1]}, ["X"], sessions)
    with pytest.raises(ValueError, match="manifest duplicate symbol/session"):
        validate_manifest_demand({"demand": demand + demand[:1]}, ["X"], sessions)


def test_preflight_rejects_missing_or_naive_clock_without_arrival_test(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT))
    from classic_data import validate_rows

    sessions = pd.DatetimeIndex(["2020-01-02"])
    row = {
        "day": sessions[0].date(),
        "symbol": "X",
        "open": 2.0,
        "high": 3.0,
        "low": 1.0,
        "close": 2.0,
        "adj_close": 2.0,
        "volume": 10.0,
    }
    with pytest.raises(ValueError, match="invalid clock"):
        validate_rows([row], ["X"], sessions, require_clock=True)
    row["timestamp"] = pd.Timestamp("2020-01-02")
    with pytest.raises(ValueError, match="invalid clock"):
        validate_rows([row], ["X"], sessions, require_clock=True)
    row["timestamp"] = "not-a-time"
    with pytest.raises(ValueError, match="invalid clock"):
        validate_rows([row], ["X"], sessions, require_clock=True)
    # The clock records acquisition and need not precede the historical decision.
    row["timestamp"] = pd.Timestamp("2026-01-01", tz="UTC")
    assert validate_rows([row], ["X"], sessions, require_clock=True) == 1


def test_ifind_lake_request_is_scoped_and_requires_verified_identity(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT))
    from classic_lake import build_ifind_request

    sessions = pd.DatetimeIndex(["2020-01-02", "2020-01-03"])
    roles = {
        "us": "NYSE_ARCA.SPY",
        "international": "NYSE_ARCA.VEU",
        "bonds": "NASDAQ.BND",
        "hurdle": "NYSE_ARCA.BIL",
    }
    options = {
        "market": "US",
        "source_family": "ifind",
        "source": "ifind_spot_daily_bars:verified",
        "calendar_root": "calendar-root",
        "calendar_pin": "a" * 64,
        "units": "USD / ETF shares",
        "transform": "verified",
        "symbol_mapping": "verified",
    }
    request = build_ifind_request(sessions, roles, exchange="NYSE_ARCA", **options)
    assert len(request["cells"]) == 6
    assert {row["symbol"] for row in request["cells"]} == {
        "NYSE_ARCA.SPY",
        "NYSE_ARCA.VEU",
        "NYSE_ARCA.BIL",
    }
    assert len(build_ifind_request(sessions, roles, exchange="NASDAQ", **options)["cells"]) == 2
    assert request["dal"]["sources"]["trading-calendar"] == ["lake_trading_calendar"]
    with pytest.raises(ValueError, match="verified.*pin"):
        build_ifind_request(
            sessions, roles, exchange="NASDAQ", **{**options, "calendar_pin": "bad"}
        )
    with pytest.raises(ValueError, match="source identity"):
        build_ifind_request(sessions, roles, exchange="NASDAQ", **{**options, "source": "other"})
