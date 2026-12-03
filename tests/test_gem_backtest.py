import pandas as pd
import pytest


def test_hand_calculated_signals_and_lagged_ledger():
    from joseph_pilot.strategies.gem.backtest import build_monthly_signals, run_gem, summarize_gem

    dates = pd.date_range("2020-01-31", periods=15, freq="ME")
    closes = pd.DataFrame(
        {
            "SPY": [100.0] * 12 + [110.0, 120.0, 108.0],
            "ACWX": [100.0] * 12 + [105.0, 105.0, 105.0],
            "BIL": [100.0] * 12 + [101.0, 101.0, 101.0],
            "AGG": [100.0] * 15,
        },
        index=dates,
    )
    signals = build_monthly_signals(closes, month_ends=dates)
    assert signals.index.equals(dates[12:])
    assert signals.iloc[0]["SPY"] == pytest.approx(0.10)
    assert signals.iloc[0]["ACWX"] == pytest.approx(0.05)
    assert signals.iloc[0]["BIL"] == pytest.approx(0.01)
    assert signals["holding"].tolist() == ["SPY", "SPY", "SPY"]

    ledger = run_gem(closes, signals, month_ends=dates)
    assert ledger.index.equals(dates[12:])
    assert ledger["value"].tolist() == pytest.approx(
        [10_000_000, 120_000_000 / 11, 108_000_000 / 11]
    )
    assert ledger["return"].iloc[1:].tolist() == pytest.approx([1 / 11, -0.1])
    assert ledger["holding"].iloc[1:].tolist() == ["SPY", "SPY"]
    summary = summarize_gem(ledger)
    assert summary["ending_value"] == pytest.approx(108_000_000 / 11)
    assert summary["total_return"] == pytest.approx(-1 / 55)
    assert summary["max_drawdown"] == pytest.approx(-0.1)
    assert summary["sharpe"] == pytest.approx(-0.1166423687)


def test_us_gate_ties_and_strict_hurdle():
    from joseph_pilot.strategies.gem.backtest import build_monthly_signals

    dates = pd.date_range("2020-01-31", periods=15, freq="ME")
    closes = pd.DataFrame(
        {
            "SPY": [100.0] * 12 + [110.0, 110.0, 110.0],
            "ACWX": [100.0] * 12 + [120.0, 110.0, 120.0],
            "BIL": [100.0] * 12 + [110.0, 105.0, 105.0],
            "AGG": [100.0] * 15,
        },
        index=dates,
    )
    assert build_monthly_signals(closes, month_ends=dates)["holding"].tolist() == [
        "AGG",
        "SPY",
        "ACWX",
    ]


@pytest.mark.parametrize("kind", ["missing", "duplicate", "nonfinite", "zero"])
def test_bad_closes_are_rejected(kind):
    from joseph_pilot.strategies.gem.backtest import build_monthly_signals

    dates = pd.date_range("2020-01-31", periods=14, freq="ME")
    closes = pd.DataFrame(100.0, index=dates, columns=["SPY", "ACWX", "BIL", "AGG"])
    if kind == "missing":
        closes = closes.drop(dates[3])
    elif kind == "duplicate":
        closes.index = (
            dates[:3].append(pd.DatetimeIndex([pd.Timestamp("2020-03-30")])).append(dates[4:])
        )
    elif kind == "nonfinite":
        closes.iloc[3, 0] = float("nan")
    else:
        closes.iloc[3, 0] = 0.0
    with pytest.raises(ValueError):
        build_monthly_signals(closes, month_ends=dates)


def test_sharpe_undefined_for_insufficient_or_constant_returns():
    from joseph_pilot.strategies.gem.backtest import summarize_gem

    ledger = pd.DataFrame({"return": [float("nan"), 0.0, 0.0], "value": [100.0] * 3})
    assert pd.isna(summarize_gem(ledger, initial_cash=100)["sharpe"])
    assert pd.isna(summarize_gem(ledger.iloc[:2], initial_cash=100)["sharpe"])


def test_ledger_rejects_missing_signal_month():
    from joseph_pilot.strategies.gem.backtest import build_monthly_signals, run_gem

    dates = pd.date_range("2020-01-31", periods=15, freq="ME")
    closes = pd.DataFrame(100.0, index=dates, columns=["SPY", "ACWX", "BIL", "AGG"])
    signals = build_monthly_signals(closes, month_ends=dates).iloc[[0, 2]]
    with pytest.raises(ValueError):
        run_gem(closes, signals, month_ends=dates)


def test_mid_month_closes_are_rejected_against_supplied_month_ends():
    from joseph_pilot.strategies.gem.backtest import build_monthly_signals, run_gem

    month_ends = pd.date_range("2023-01-31", periods=14, freq="ME")
    mid_month = pd.date_range("2023-01-15", periods=14, freq="MS") + pd.Timedelta(days=14)
    closes = pd.DataFrame(100.0, index=mid_month, columns=["SPY", "ACWX", "BIL", "AGG"])
    with pytest.raises(ValueError, match="month-end"):
        build_monthly_signals(closes, month_ends=month_ends)
    signals = pd.DataFrame({"holding": ["SPY", "SPY"]}, index=month_ends[-2:])
    with pytest.raises(ValueError, match="month-end"):
        run_gem(closes, signals, month_ends=month_ends)


def test_month_ends_with_different_datetime_resolution_are_accepted():
    from joseph_pilot.strategies.gem.backtest import build_monthly_signals

    dates = pd.date_range("2020-01-31", periods=14, freq="ME")
    closes = pd.DataFrame(100.0, index=dates.as_unit("us"), columns=["SPY", "ACWX", "BIL", "AGG"])
    assert len(build_monthly_signals(closes, month_ends=dates)) == 2


def test_twelve_closes_raise_warm_up_error_and_thirteen_yield_one_signal():
    from joseph_pilot.strategies.gem.backtest import build_monthly_signals

    dates = pd.date_range("2020-01-31", periods=13, freq="ME")
    closes = pd.DataFrame(100.0, index=dates, columns=["SPY", "ACWX", "BIL", "AGG"])
    with pytest.raises(ValueError, match="warm-up"):
        build_monthly_signals(closes.iloc[:12], month_ends=dates[:12])
    assert len(build_monthly_signals(closes, month_ends=dates)) == 1


def test_caller_supplied_month_ends_are_trusted_even_when_mid_month():
    """The utilities do not derive a calendar; the notebook owns the XNYS sessions."""

    from joseph_pilot.strategies.gem.backtest import build_monthly_signals

    mid_month = pd.date_range("2023-01-15", periods=14, freq="MS") + pd.Timedelta(days=14)
    closes = pd.DataFrame(100.0, index=mid_month, columns=["SPY", "ACWX", "BIL", "AGG"])
    assert len(build_monthly_signals(closes, month_ends=mid_month)) == 2
