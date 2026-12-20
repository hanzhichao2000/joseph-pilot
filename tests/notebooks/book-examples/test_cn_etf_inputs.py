import importlib
from pathlib import Path

import pytest

GROUP = Path(
    "notebooks/book-examples/antonacci-dual-momentum-investing/chapter-08-cn-etf-momentum-tutorial"
)
SYMBOL = "510500.SH"
RECORD = "2025-01-02"
EX = "2025-01-03"
PAYMENT = "2025-01-06"


@pytest.fixture
def inputs(monkeypatch):
    monkeypatch.syspath_prepend(str(GROUP.resolve()))
    return importlib.import_module("etf_data")


@pytest.fixture
def snapshot():
    return {
        "sessions": [RECORD, EX, PAYMENT],
        "bars": {SYMBOL: {RECORD: [10, 100], EX: [9, 100], PAYMENT: [9, 100]}},
        "dividends": [(SYMBOL, EX, RECORD, PAYMENT, 1)],
        "splits": [],
    }


def test_cash_dividend_aligns_signal_and_ledger(inputs, snapshot):
    marks, total_return, _, records, ex_dates, payments = inputs.market_series(snapshot)
    assert marks[SYMBOL][EX] == 9
    assert total_return[SYMBOL][EX] == pytest.approx(10)
    assert records[RECORD] == [(0, SYMBOL, 1)]
    assert ex_dates[EX] == [0]
    assert payments[PAYMENT] == [0]


@pytest.mark.parametrize(
    ("ex", "record", "payment"),
    [(EX, EX, PAYMENT), (EX, RECORD, RECORD), (EX, RECORD, "2025-01-04")],
)
def test_rejects_unsupported_dividend_order_or_payment_session(
    inputs, snapshot, ex, record, payment
):
    snapshot["dividends"] = [(SYMBOL, ex, record, payment, 1)]
    with pytest.raises(ValueError, match="Unsupported dividend dates"):
        inputs.market_series(snapshot)


def test_rejects_duplicate_dividends_on_one_ex_date(inputs, snapshot):
    snapshot["dividends"].append((SYMBOL, EX, RECORD, PAYMENT, 0.25))
    with pytest.raises(ValueError, match="Multiple cash dividends"):
        inputs.market_series(snapshot)


@pytest.mark.parametrize("action", ["dividend", "split"])
def test_rejects_actions_without_native_bar(inputs, snapshot, action):
    del snapshot["bars"][SYMBOL][EX]
    if action == "split":
        snapshot["dividends"] = []
        snapshot["splits"] = [(SYMBOL, EX, 2)]
    with pytest.raises(ValueError, match=f"Missing bar for {action}"):
        inputs.market_series(snapshot)


def test_historical_mode_requires_dal_and_does_not_fall_back(inputs, monkeypatch):
    monkeypatch.delenv("PILOT_ETF_DATA_MODE", raising=False)
    monkeypatch.delenv("PILOT_ETF_DAL_ROOT", raising=False)
    monkeypatch.delenv("PILOT_ETF_DAL_REVISION_ID", raising=False)
    monkeypatch.delenv("PILOT_ETF_SNAPSHOT", raising=False)
    monkeypatch.delenv("PILOT_ETF_SOURCE_CONFIG", raising=False)
    with pytest.raises(ValueError, match="Set PILOT_ETF_SOURCE_CONFIG"):
        inputs.load_input(180)
    monkeypatch.setenv("PILOT_ETF_SNAPSHOT", "legacy.json")
    with pytest.raises(ValueError, match="requires a verified Joseph DAL revision"):
        inputs.load_input(180)


def test_retired_mode_never_starts_an_export(inputs, monkeypatch):
    monkeypatch.setenv("PILOT_ETF_DATA_MODE", "synthetic")
    monkeypatch.setenv("PILOT_ETF_SOURCE_CONFIG", "unused")
    monkeypatch.setattr(inputs, "export_source", lambda *_: pytest.fail("started export"))
    with pytest.raises(ValueError, match="Only verified Joseph DAL"):
        inputs.load_input(180)
