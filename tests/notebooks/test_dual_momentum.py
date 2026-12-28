from pathlib import Path

import nbformat
import pandas as pd
import pytest

ROOT = Path("notebooks/dual-momentum")


def test_china_lesson(monkeypatch):
    case = "china"
    monkeypatch.syspath_prepend(str(ROOT.resolve()))
    import reference
    import sample
    from compare import compare
    from dual_momentum_fixture import dal_sample, fixture, fixture_window, validate

    paths = sorted((ROOT / "china-etf").glob("*.ipynb"))
    assert [p.name[:2] for p in paths] == ["01", "02", "03", "04", "05"]
    for path in paths:
        nbformat.validate(nbformat.read(path, 4))
    source = (ROOT / "china-etf" / "SOURCE.md").read_text()
    for field in ("Publication:", "Edition:", "Chapter:", "Published parameters:"):
        assert field in source
    raw = fixture(case)
    verified = dal_sample(case)
    compare(raw, verified, 1e-12)
    assert not any(hasattr(sample, name) for name in ("fixture", "dal_sample", "write_sample"))
    with pytest.raises(ValueError, match="trading calendar"):
        reference.run(verified, case)
    # Only this test supplies the generated calendar. Keep the actual signal and ledger.
    monkeypatch.setattr(reference, "window", fixture_window)
    book = reference.run(verified, case)
    assert book.signal.iloc[0] == pd.Timestamp("2020-12-31")
    assert book.symbol.iloc[0] == "SSE.512100"
    assert book.cash.min() >= 0 and book.dividend.sum() > 0
    assert (book.sold.gt(0) & book.bought.gt(0) & book.fee.gt(0)).any()
    changed = book.copy()
    changed.loc[book.index[2], "cash"] += 1
    with pytest.raises(ValueError, match="First difference .* cash"):
        compare(book, changed)
    with pytest.raises(ValueError, match="gaps"):
        validate(raw.iloc[1:], case)
    with pytest.raises(ValueError, match="Duplicate"):
        validate(pd.concat([raw, raw]), case)
    raw.iloc[100, 0] *= 2
    with pytest.raises(ValueError, match="Conflicting"):
        validate(raw, case)


def test_gem_history_calendar_and_actions(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT.resolve()))
    from gem_history import panel
    from symbol_identity import GEM_CLASSIC_POOL

    days = pd.DatetimeIndex(["2014-12-31", "2015-01-02"])
    rows = {
        name: pd.DataFrame(
            {
                "date": days,
                "close": [10, 9],
                "total": [9, 9],
                "dividend": [0, 1],
                "split": [1, 1],
            }
        )
        for name in GEM_CLASSIC_POOL
    }
    frame = panel(rows, rows, days)
    assert frame.index.unique("date").equals(days)
    assert frame.at[(days[-1], "NYSE_ARCA.SPY"), "dividend"] == 1
    with pytest.raises(ValueError, match="calendar"):
        panel({**rows, "NYSE_ARCA.SPY": rows["NYSE_ARCA.SPY"].iloc[:1]}, rows, days)
    with pytest.raises(ValueError, match="calendar"):
        panel(rows, {**rows, "NASDAQ.BND": rows["NASDAQ.BND"].assign(date=days[0])}, days)
    with pytest.raises(ValueError, match="conversion"):
        panel(rows, {**rows, "NYSE_ARCA.VEU": rows["NYSE_ARCA.VEU"].assign(split=2)}, days)


def test_benchmarks_wait_for_eligibility_and_drift_between_reviews(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT.resolve()))
    from benchmarks import funded_basket, ideal_basket
    from sample import CAPITAL

    dates = pd.date_range("2024-01-01", periods=4)
    marks = pd.DataFrame({"A": [10, 10, 20, 30], "B": [None, 10, 10, 10]}, index=dates)
    members = pd.DataFrame({"A": [True, True], "B": [False, True]}, index=dates[:2])
    expected = [CAPITAL, CAPITAL, 1.5 * CAPITAL, 2 * CAPITAL]
    assert ideal_basket(marks, members).tolist() == pytest.approx(expected)
    bars = marks.stack().to_frame("close")
    plan = {dates[0]: ["A"], dates[1]: ["A", "B"]}
    assert funded_basket(bars, dates, plan, 0).tolist() == pytest.approx(expected)
    single = funded_basket(bars, dates, {dates[0]: ["A"]}, 0)
    assert single.iloc[-1] == pytest.approx(3 * CAPITAL)


def test_weighted_accounts_resize_trade_then_hold_cash(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT.resolve()))
    from benchmarks import funded_basket
    from sample import CAPITAL

    days = pd.date_range("2024-01-01", periods=4)
    prices = pd.DataFrame({"A": [10, 20, 20, 10], "B": [10, 10, 20, 30]}, index=days)
    bars = prices.stack().to_frame("close")
    plan = {days[0]: {"A": 0.75, "B": 0.25}, days[1]: {"A": 0.5, "B": 0.5}, days[2]: {}}
    result = funded_basket(bars, days, plan, 0)
    assert result.tolist() == pytest.approx(
        [CAPITAL, 1.75 * CAPITAL, 2.625 * CAPITAL, 2.625 * CAPITAL]
    )
