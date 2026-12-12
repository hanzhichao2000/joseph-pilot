import math

import pandas as pd
import pytest

from joseph_pilot.strategies.gem.backtest import run_gem


def test_plot_uses_comparison_nav_and_strategy_drawdown():
    from joseph_pilot.strategies.gem.plotting import plot_diagnostics

    dates = pd.date_range("2020-01-31", periods=3, freq="ME")
    comparison = pd.DataFrame(
        {"strategy": [100, 120, 90], "benchmark": [100, 105, 110]}, index=dates
    )
    fig, axes = plot_diagnostics(comparison)
    assert axes[0].lines[0].get_ydata().tolist() == [100, 120, 90]
    assert axes[0].lines[1].get_ydata().tolist() == [100, 105, 110]
    assert axes[1].lines[0].get_ydata().tolist() == pytest.approx([0, 0, -0.25])
    assert fig is axes[0].figure
    import matplotlib.pyplot as plt

    plt.close(fig)


def test_metrics_gross_net_and_undefined_ratios():
    from joseph_pilot.strategies.gem.reporting import _summarize_ledgers as performance_report

    dates = pd.date_range("2020-01-31", periods=3, freq="ME")
    closes = pd.DataFrame(
        {"SPY": [100, 110, 99], "ACWX": [100] * 3, "BIL": [100] * 3, "AGG": [100] * 3}, index=dates
    )
    signals = pd.DataFrame({"holding": ["SPY"] * 3}, index=dates)
    signals.attrs["timing"] = "idealized month-end"
    net = run_gem(
        closes,
        signals,
        month_ends=dates,
        initial_cash=100,
        one_way_bps=100,
        charge_initial_entry=True,
    )
    gross = run_gem(closes, signals, month_ends=dates, initial_cash=100)
    report = performance_report(net, gross)
    assert report.loc["gross", "total_return"] == pytest.approx(-0.01)
    assert report.loc["net", "total_return"] == pytest.approx(99 / 101 - 1)
    assert report.loc["gross", "annualized_return"] == pytest.approx(0.99**6 - 1)
    assert report.loc["gross", "annualized_volatility"] == pytest.approx(
        math.sqrt(0.02) * math.sqrt(12)
    )
    assert report.loc["gross", "sharpe"] == pytest.approx(0)
    assert report.loc["gross", "calmar"] == pytest.approx((0.99**6 - 1) / 0.1)
    assert report.loc["net", "turnover"] == pytest.approx(1 / 1.01)
    assert report.attrs["timing"] == "idealized month-end"
    flat = gross.copy()
    flat["value"] = 100.0
    flat["return"] = [float("nan"), 0, 0]
    result = performance_report(flat, flat)
    assert pd.isna(result.loc["net", "sharpe"])
    assert pd.isna(result.loc["net", "calmar"])


def test_benchmark_coverage_and_partial_annual_returns():
    from joseph_pilot.strategies.gem.reporting import annual_results, benchmark_comparison

    dates = pd.date_range("2020-11-30", periods=15, freq="ME")
    ledger = pd.DataFrame({"value": [100, 110, 121] + [121] * 12}, index=dates)
    benchmark = pd.Series([100, 120, 132] + [132] * 12, index=dates)
    comparison = benchmark_comparison(ledger, benchmark)
    assert comparison["benchmark"].iloc[0] == 100
    assert comparison["benchmark"].iloc[-1] == pytest.approx(132)
    annual = annual_results(comparison)
    assert annual.loc[2020, "strategy"] == pytest.approx(0.1)
    assert annual.loc[2021, "strategy"] == pytest.approx(0.1)
    assert annual.loc[2020, "benchmark"] == pytest.approx(0.2)
    assert bool(annual.loc[2020, "partial"])
    assert not bool(annual.loc[2021, "partial"])
    assert bool(annual.loc[2022, "partial"])
    with pytest.raises(ValueError, match="coverage"):
        benchmark_comparison(ledger, benchmark.drop(dates[2]))


def test_distinct_drawdown_episodes_include_open_and_recovered():
    from joseph_pilot.strategies.gem.reporting import drawdown_episodes

    dates = pd.date_range("2020-01-31", periods=7, freq="ME")
    values = pd.Series([100, 90, 80, 100, 110, 99, 100], index=dates)
    episodes = drawdown_episodes(values)
    assert len(episodes) == 2
    assert episodes.iloc[0]["peak"] == dates[0]
    assert episodes.iloc[0]["trough"] == dates[2]
    assert episodes.iloc[0]["depth"] == pytest.approx(-0.2)
    assert episodes.iloc[0]["recovery"] == dates[3]
    assert not bool(episodes.iloc[0]["open"])
    assert episodes.iloc[1]["peak"] == dates[4]
    assert episodes.iloc[1]["trough"] == dates[5]
    assert pd.isna(episodes.iloc[1]["recovery"])
    assert bool(episodes.iloc[1]["open"])


def test_rejects_ledger_returns_inconsistent_with_values():
    from joseph_pilot.strategies.gem.reporting import _summarize_ledgers as performance_report

    dates = pd.date_range("2020-01-31", periods=3, freq="ME")
    closes = pd.DataFrame(100.0, index=dates, columns=["SPY", "ACWX", "BIL", "AGG"])
    signals = pd.DataFrame({"holding": ["SPY"] * 3}, index=dates)
    ledger = run_gem(closes, signals, month_ends=dates, initial_cash=100)
    ledger.loc[dates[1], "return"] = 0.1
    with pytest.raises(ValueError, match="consistent"):
        performance_report(ledger, ledger)


def test_rejects_nonmonthly_ledger():
    from joseph_pilot.strategies.gem.reporting import _summarize_ledgers as performance_report

    dates = pd.to_datetime(["2020-01-31", "2020-03-31"])
    ledger = pd.DataFrame(
        {"value": [100, 110], "return": [float("nan"), 0.1], "turnover": [0, 1]}, index=dates
    )
    with pytest.raises(ValueError, match="monthly"):
        performance_report(ledger, ledger)


def test_single_observation_annual_result_is_partial_and_undefined():
    from joseph_pilot.strategies.gem.reporting import annual_results

    comparison = pd.DataFrame(
        {"strategy": [100.0], "benchmark": [100.0]}, index=pd.to_datetime(["2020-06-30"])
    )
    annual = annual_results(comparison)
    assert bool(annual.loc[2020, "partial"])
    assert pd.isna(annual.loc[2020, "strategy"])
    assert pd.isna(annual.loc[2020, "benchmark"])


def test_sensitivity_reports_all_costs_and_switches():
    from joseph_pilot.strategies.gem import reporting

    assert hasattr(reporting, "cost_sensitivity"), "cost sensitivity reporting is missing"
    dates = pd.date_range("2020-01-31", periods=3, freq="ME")
    closes = pd.DataFrame(100.0, index=dates, columns=["SPY", "ACWX", "BIL", "AGG"])
    signals = pd.DataFrame({"holding": ["SPY", "AGG", "AGG"]}, index=dates)
    report = reporting.cost_sensitivity(closes, signals, month_ends=dates, initial_cash=100)
    assert report.index.tolist() == [0, 5, 10, 25, 50]
    assert report.loc[0, "ending_value"] == pytest.approx(100)
    assert report.loc[50, "ending_value"] == pytest.approx(100 * 0.995 / 1.005)
    assert report.loc[50, "turnover"] == pytest.approx(1 + 1 + 0.995 / 1.005)


def test_rejects_different_holdings_and_net_more_profitable_than_gross():
    from joseph_pilot.strategies.gem.reporting import _summarize_ledgers as performance_report

    dates = pd.date_range("2020-01-31", periods=3, freq="ME")
    closes = pd.DataFrame(100.0, index=dates, columns=["SPY", "ACWX", "BIL", "AGG"])
    signals = pd.DataFrame({"holding": ["SPY", "AGG", "AGG"]}, index=dates)
    gross = run_gem(closes, signals, month_ends=dates, initial_cash=100)
    other = gross.copy()
    other.loc[dates[1], "holding"] = "AGG"
    with pytest.raises(ValueError, match="holdings"):
        performance_report(other, gross)
    net = run_gem(closes, signals, month_ends=dates, initial_cash=100, one_way_bps=50)
    with pytest.raises(ValueError, match="gross"):
        performance_report(gross, net)


def test_benchmark_rejects_irregular_strategy_dates():
    from joseph_pilot.strategies.gem.reporting import benchmark_comparison

    dates = pd.to_datetime(["2020-01-31", "2020-03-31"])
    ledger = pd.DataFrame({"value": [100, 110]}, index=dates)
    benchmark = pd.Series([100, 120], index=dates)
    with pytest.raises(ValueError, match="monthly"):
        benchmark_comparison(ledger, benchmark)


def test_empty_and_single_period_ledgers():
    from joseph_pilot.strategies.gem.reporting import _summarize_ledgers as performance_report

    dates = pd.date_range("2020-01-31", periods=1, freq="ME")
    closes = pd.DataFrame(100.0, index=dates, columns=["SPY", "ACWX", "BIL", "AGG"])
    signals = pd.DataFrame({"holding": ["SPY"]}, index=dates)
    ledger = run_gem(closes, signals, month_ends=dates, initial_cash=100)
    report = performance_report(ledger, ledger)
    assert report.loc["net", "total_return"] == 0
    assert pd.isna(report.loc["net", "annualized_return"])
    with pytest.raises(ValueError):
        performance_report(ledger.iloc[:0], ledger.iloc[:0])


def test_coverage_reports_extra_and_missing_dates():
    from joseph_pilot.strategies.gem.reporting import benchmark_comparison

    dates = pd.date_range("2020-01-31", periods=5, freq="ME")
    ledger = pd.DataFrame({"value": [100, 110, 120]}, index=dates[1:4])
    benchmark = pd.Series([50, 100, 110, 120, 140], index=dates)
    comparison = benchmark_comparison(ledger, benchmark)
    assert comparison.attrs["benchmark_extra_dates"] == [dates[0], dates[4]]
    with pytest.raises(ValueError, match="coverage"):
        benchmark_comparison(ledger, benchmark.drop([dates[1], dates[3]]))


def test_rejects_invalid_turnover():
    from joseph_pilot.strategies.gem.reporting import _summarize_ledgers as performance_report

    dates = pd.date_range("2020-01-31", periods=2, freq="ME")
    closes = pd.DataFrame(100.0, index=dates, columns=["SPY", "ACWX", "BIL", "AGG"])
    signals = pd.DataFrame({"holding": ["SPY", "SPY"]}, index=dates)
    ledger = run_gem(closes, signals, month_ends=dates, initial_cash=100)
    ledger.loc[dates[1], "turnover"] = float("nan")
    with pytest.raises(ValueError, match="turnover"):
        performance_report(ledger, ledger)


def test_report_rejects_arbitrary_forged_ledgers():
    from joseph_pilot.strategies.gem.reporting import performance_report

    dates = pd.date_range("2020-01-31", periods=2, freq="ME")
    forged = pd.DataFrame(
        {
            "value": [100.0, 110.0],
            "return": [float("nan"), 0.1],
            "turnover": [0.0, 1.0],
            "holding": [None, "SPY"],
        },
        index=dates,
    )
    with pytest.raises((TypeError, ValueError)):
        performance_report(forged, forged)


def test_report_replays_same_inputs_for_gross_and_every_cost():
    from joseph_pilot.strategies.gem.reporting import performance_report

    dates = pd.date_range("2020-01-31", periods=3, freq="ME")
    closes = pd.DataFrame(
        {"SPY": [100, 110, 110], "ACWX": [100] * 3, "BIL": [100] * 3, "AGG": [100, 100, 90]},
        index=dates,
    )
    signals = pd.DataFrame({"holding": ["SPY", "AGG", "AGG"]}, index=dates)
    for bps in (0, 5, 10, 25, 50):
        report = performance_report(
            closes, signals, month_ends=dates, initial_cash=100, one_way_bps=bps
        )
        assert report.loc["gross", "ending_value"] == pytest.approx(99)
        assert report.loc["net", "ending_value"] == pytest.approx(
            99 * (1 - bps / 10000) / (1 + bps / 10000)
        )
    bad = signals.copy()
    bad.index = dates + pd.Timedelta(days=1)
    with pytest.raises(ValueError):
        performance_report(closes, bad, month_ends=dates, initial_cash=100)


def test_comparison_variants_and_reproducibility():
    from joseph_pilot.strategies.gem.reporting import comparison_variants, reproducibility_record

    dates = pd.date_range("2020-01-31", periods=3, freq="ME")
    closes = pd.DataFrame(
        {
            "SPY": [100, 110, 110],
            "ACWX": [100, 100, 120],
            "BIL": [100, 100, 100],
            "AGG": [100, 100, 90],
        },
        index=dates,
    )
    signals = pd.DataFrame(
        {
            "SPY": [0.1, -0.1, 0],
            "ACWX": [0.2, 0.2, 0],
            "BIL": [0, 0, 0],
            "holding": ["ACWX", "AGG", "AGG"],
        },
        index=dates,
    )
    result, status = comparison_variants(closes, signals, month_ends=dates, initial_cash=100)
    assert result["global_equity"].tolist() == pytest.approx([100, 105, 115.5])
    assert result["global_60_40"].tolist() == pytest.approx([100, 103, 105.06])
    assert result["relative_momentum"].tolist() == pytest.approx([100, 100, 120])
    assert result["absolute_momentum"].tolist() == pytest.approx([100, 110, 99])
    assert (status["status"] == "available").all()
    _, missing = comparison_variants(
        closes.drop(columns="ACWX"), signals, month_ends=dates, initial_cash=100
    )
    assert missing.loc["global_equity", "status"] == "unavailable"
    record = reproducibility_record({"SPY": "/secret/path"}, dates, dates[1:], mode="synthetic")
    assert "/secret/path" not in str(record)
    assert record["sessions"] == [d.date().isoformat() for d in dates]
    assert record["reporting_start"] == dates[1].date().isoformat()
