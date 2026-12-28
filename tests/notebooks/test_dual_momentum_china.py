from pathlib import Path

import pandas as pd
import pytest


@pytest.fixture
def inputs(monkeypatch):
    monkeypatch.syspath_prepend(
        str(Path(__file__).resolve().parents[2] / "notebooks/dual-momentum")
    )
    import china_inputs

    return china_inputs


def test_local_mode_never_substitutes_generated_prices(inputs, monkeypatch, tmp_path):
    monkeypatch.setenv("PILOT_ETF_DAL_ROOT", str(tmp_path))
    monkeypatch.delenv("ETF_RECEIPT_SHA256", raising=False)
    with pytest.raises(ValueError, match="three local"):
        inputs.lesson("local", dal=False)
    with pytest.raises(ValueError, match="Only local"):
        inputs.lesson("synthetic", dal=True)
    (tmp_path / "etf_daily_inputs.revision.json").write_text("{}")
    monkeypatch.setenv("ETF_RECEIPT_SHA256", "wrong")
    with pytest.raises(ValueError, match="digest"):
        inputs.independent(tmp_path)
    with pytest.raises(ValueError, match="digest"):
        inputs.verified(tmp_path)


@pytest.mark.parametrize("dal", [True, False])
def test_no_generated_lesson_without_local_settings(inputs, monkeypatch, dal):
    for key in ("PILOT_ETF_DAL_ROOT", "PILOT_ETF_DAL_REVISION_ID", "ETF_RECEIPT_SHA256"):
        monkeypatch.delenv(key, raising=False)
    with pytest.raises(ValueError, match="Only local"):
        inputs.lesson("synthetic", dal=dal)
    with pytest.raises(ValueError, match="three local"):
        inputs.lesson("local", dal=dal)


def test_warmup_and_deferred_income(inputs):
    from reference import run

    dates = pd.bdate_range("2024-01-02", periods=184)
    symbols = inputs.POOLS["china"]
    index = pd.MultiIndex.from_product([dates, symbols], names=["date", "symbol"])
    frame = pd.DataFrame({"close": 10.0, "volume": 100}, index=index)
    frame.loc[(dates[0], symbols[0]), "close"] = 9
    frame.loc[(dates[-2], symbols[0]), "close"] = 9
    action = (symbols[0], dates[-2], dates[-3], dates[-1], 1)
    panel = inputs.panel(frame.copy(), dates, [action])
    book = run(panel, "china", bp=0)
    assert book.signal.iloc[0] == dates[180]
    assert book.cash.tolist() == [0, 0, 10000]
    assert book.receivable.tolist() == [0, 10000, 0]
    assert book.nav.tolist() == [100000, 100000, 110000]
    with pytest.raises(ValueError, match="gaps"):
        inputs.panel(frame.iloc[:-1].copy(), dates, [action])
    with pytest.raises(ValueError, match="warm-up"):
        inputs.panel(frame.copy(), dates[:181], [])


def test_late_listing_needs_181_closes(inputs):
    from reference import signals

    dates = pd.bdate_range("2015-01-01", periods=365)
    symbols = inputs.POOLS["china"]
    levels = pd.DataFrame(100.0, index=dates, columns=symbols)
    levels.iloc[:182, -1] = float("nan")
    levels.iloc[182:, -1] = range(100, 283)
    decisions = signals(levels.stack().to_frame("total"), "china", 12, dates, 181, 1)
    assert decisions.loc[dates[361]] == ""
    assert decisions.loc[dates[362]] == symbols[-1]


@pytest.mark.parametrize("round_up,expected", [(True, 4), (False, 3)])
def test_blocked_switch_and_conversion(inputs, monkeypatch, round_up, expected):
    import reference

    dates = pd.bdate_range(end="2015-01-05", periods=184)
    a, b = inputs.POOLS["china"][:2]
    index = pd.MultiIndex.from_product([dates, [a, b]], names=["date", "symbol"])
    frame = pd.DataFrame(
        {"close": 10000, "dividend": 0, "split": 1.0, "tradable": True, "round_up": round_up},
        index=index,
    )
    frame.loc[(dates[-2], a), "tradable"] = False
    frame.loc[(dates[-1], a), "split"] = 0.36555
    orders = pd.Series([a, b], index=dates[-4:-2])
    monkeypatch.setattr(reference, "signals", lambda *args: orders)
    ledger = reference.run(frame, "china", bp=0)
    assert ledger.symbol.tolist() == [a, a, a]
    assert ledger.shares.tolist() == [10, 10, expected]
    assert ledger.sold.sum() == 0


def test_performance_includes_first_fee_and_uses_zero_rate(inputs):
    from metrics import performance

    nav = pd.Series([99000, 100980], index=pd.to_datetime(["2015-01-05", "2015-01-06"]))
    result = performance(nav.to_frame("nav"))
    assert result["return 2015"] == pytest.approx(0.0098)
    assert result["max_drawdown"] == pytest.approx(-0.01)
    assert result["sharpe"] == pytest.approx(0.005 / pd.Series([-0.01, 0.02]).std() * 252**0.5)
    assert result["calmar"] == pytest.approx(result["cagr"] / 0.01)


def test_china_selection():
    from joseph_pilot.strategies.china_rotation.signals import select_holding

    assert select_holding({"B": 0.1, "A": 0.1}) == "B"
    assert select_holding({"B": 0, "A": -0.2}) == ""
    assert select_holding({"B": 0.05, "A": 0.1}) == "A"
    with pytest.raises(ValueError):
        select_holding({"A": float("nan")})


def test_cash_round_trip_earns_the_old_holding_return_until_each_fill(inputs):
    from reference import run

    dates = pd.bdate_range("2024-01-02", periods=193)
    symbols = inputs.POOLS["china"]
    first, second = symbols[:2]
    index = pd.MultiIndex.from_product([dates, symbols], names=["date", "symbol"])
    frame = pd.DataFrame({"close": 100.0, "volume": 100}, index=index)
    # Review at 180, 185 and 190. All four returns are zero at the middle review.
    frame.at[(dates[180], first), "close"] = 125
    frame.at[(dates[186], first), "close"] = 121
    frame.at[(dates[190], second), "close"] = 125
    frame.at[(dates[191], second), "close"] = 50
    frame.at[(dates[192], second), "close"] = 55

    book = run(inputs.panel(frame.copy(), dates, []), "china", bp=0)
    assert book.index.equals(dates[181:])
    assert book.signal.dropna().tolist() == dates[[180, 185, 190]].tolist()
    assert book.symbol.tolist() == [first] * 5 + [""] * 5 + [second] * 2
    # Sell 1,000 at 121, then spend the same cash on 2,420 at 50.
    assert book.shares.tolist() == [1000] * 5 + [0] * 5 + [2420] * 2
    assert book.cash.tolist() == [0] * 5 + [121000] * 5 + [0] * 2
    assert book.nav.tolist() == [100000] * 5 + [121000] * 6 + [133100]

    frame.at[(dates[190], second), "close"] = 90
    revised = run(inputs.panel(frame, dates, []), "china", bp=0)
    pd.testing.assert_frame_equal(book.loc[: dates[190]], revised.loc[: dates[190]])
    assert revised.cash.iloc[-2:].tolist() == [121000, 121000]
