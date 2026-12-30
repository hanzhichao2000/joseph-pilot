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
    for name in ("SOURCE", "MANIFEST", "PARQUET", "CONTROL_MANIFEST"):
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
    for name in ("SOURCE", "MANIFEST", "PARQUET", "CONTROL_MANIFEST", "VOLATILE_DIR"):
        monkeypatch.delenv(f"GEM_CLASSIC_{name}", raising=False)
    book = nbformat.read(ROOT / "05_joseph_batch.ipynb", as_version=4)
    nbformat.validate(book)
    assert book.metadata.kernelspec.name == "batch"
    assert all(not c.outputs for c in book.cells if c.cell_type == "code")
    book.cells.append(
        nbformat.v4.new_code_cell("""
assert audit["reviews"] == 6 and audit["sessions"] == 124
assert audit["dividend_credits"] == 1 and audit["fills"] > 1
from decimal import Decimal
for event in scenario["events"]:
    assert event["simulated_dividend_decimals"] == 6
    estimate = Decimal(str(event["inferred_cash_dividend"]))
    assert Decimal(str(event["cash_dividend"])) == round(estimate, 6)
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
