from pathlib import Path

import nbformat
import pandas as pd
import pytest

ROOT = Path("notebooks/guided")


@pytest.mark.parametrize("case", ["gem", "china"])
def test_lesson(case, monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT.resolve()))
    from compare import compare
    from reference import run
    from sample import dal_sample, fixture, validate

    paths = sorted((ROOT / case).glob("*.ipynb"))
    assert [p.name[:2] for p in paths] == ["01", "02", "03", "04"]
    for path in paths:
        nbformat.validate(nbformat.read(path, 4))
    source = (ROOT / case / "SOURCE.md").read_text()
    for field in ("Publication:", "Edition:", "Chapter:", "Published parameters:"):
        assert field in source
    raw = fixture(case)
    verified = dal_sample(case)
    compare(raw, verified, 1e-12)
    book = run(verified, case)
    assert book.signal.iloc[0] == pd.Timestamp("2020-12-31")
    assert book.symbol.iloc[0] == ("SPY" if case == "gem" else "512100.SH")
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
    from gem_history import VENUES, panel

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
        for name in VENUES
    }
    frame = panel(rows, rows, days)
    assert frame.at[(days[-1], "SPY"), "dividend"] == 1
    with pytest.raises(ValueError, match="calendar"):
        panel({**rows, "SPY": rows["SPY"].iloc[:1]}, rows, days)
    with pytest.raises(ValueError, match="calendar"):
        panel(rows, {**rows, "AGG": rows["AGG"].assign(date=days[0])}, days)
    with pytest.raises(ValueError, match="conversion"):
        panel(rows, {**rows, "ACWX": rows["ACWX"].assign(split=2)}, days)


def test_gem_month_end_decisions_follow_configured_start(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT.resolve()))
    from reference import signals

    dates = pd.date_range("2013-12-31", "2015-03-31", freq="ME")
    levels = pd.DataFrame(100.0, index=dates, columns=["SPY", "ACWX", "BIL", "AGG"])
    levels.loc[dates[12], "SPY"] = 110
    levels.loc[dates[13], ["SPY", "ACWX"]] = [101, 105]
    choices = signals(levels.stack().to_frame("total"), "gem", 12, dates, 13, 5)
    assert choices.index.equals(dates[12:-1])
    assert choices.tolist() == ["SPY", "ACWX", "AGG"]
