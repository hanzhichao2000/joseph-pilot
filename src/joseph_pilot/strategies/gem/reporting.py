"""Monthly GEM diagnostic reporting, using supplied ledgers and benchmark levels."""

from __future__ import annotations

import hashlib
import math

import numpy as np
import pandas as pd


def _levels(values: pd.Series) -> None:
    if (
        values.empty
        or not isinstance(values.index, pd.DatetimeIndex)
        or values.index.has_duplicates
        or not values.index.is_monotonic_increasing
        or not np.isfinite(values.to_numpy(dtype=float)).all()
        or (values <= 0).any()
    ):
        raise ValueError("levels require ordered unique dates and positive finite values")


def _summarize_ledgers(net: pd.DataFrame, gross: pd.DataFrame) -> pd.DataFrame:
    """Summarize monthly returns; Sharpe uses zero risk-free and sample volatility.

    Annualization assumes 12 monthly periods. Turnover sums the ledger's gross
    traded notional divided by pre-trade NAV; undefined ratios are NaN.
    """
    if not net.index.equals(gross.index):
        raise ValueError("gross and net windows must match")
    if "holding" in net and "holding" in gross and not net["holding"].equals(gross["holding"]):
        raise ValueError("gross and net holdings must match")
    results = {}
    for name, ledger in (("gross", gross), ("net", net)):
        values = ledger["value"]
        _levels(values)
        if not np.isfinite(ledger["turnover"]).all() or (ledger["turnover"] < 0).any():
            raise ValueError("turnover must be finite and nonnegative")
        index = values.index
        if any(
            (index[i].year - index[i - 1].year) * 12 + index[i].month - index[i - 1].month != 1
            for i in range(1, len(index))
        ):
            raise ValueError("ledger requires consecutive monthly dates")
        returns = ledger["return"].dropna()
        if (
            len(returns) != len(values) - 1
            or not pd.isna(ledger["return"].iloc[0])
            or not np.isfinite(returns).all()
        ):
            raise ValueError("ledger returns must cover all periods")
        if not np.allclose(
            returns.to_numpy(),
            values.pct_change(fill_method=None).iloc[1:].to_numpy(),
            rtol=1e-10,
            atol=1e-12,
        ):
            raise ValueError("ledger returns must be consistent with values")
        total = float(values.iloc[-1] / values.iloc[0] - 1)
        annual = float((1 + total) ** (12 / len(returns)) - 1) if len(returns) else float("nan")
        volatility = (
            float(returns.std(ddof=1) * math.sqrt(12)) if len(returns) >= 2 else float("nan")
        )
        sharpe = float(returns.mean() * 12 / volatility) if volatility > 0 else float("nan")
        drawdown = float((values / values.cummax() - 1).min())
        results[name] = {
            "ending_value": float(values.iloc[-1]),
            "total_return": total,
            "annualized_return": annual,
            "annualized_volatility": volatility,
            "sharpe": sharpe,
            "max_drawdown": drawdown,
            "calmar": annual / -drawdown if drawdown < 0 else float("nan"),
            "turnover": float(ledger["turnover"].sum()),
        }
    if float(net["value"].iloc[0]) != float(gross["value"].iloc[0]):
        raise ValueError("gross and net starting capital must match")
    if (net["value"] > gross["value"] * (1 + 1e-10)).any():
        raise ValueError("gross cannot be below net")
    report = pd.DataFrame.from_dict(results, orient="index")
    report.attrs.update(timing=net.attrs.get("timing", "unknown"), executable_pit=False)
    return report


def performance_report(
    closes: pd.DataFrame,
    signals: pd.DataFrame,
    *,
    month_ends: pd.DatetimeIndex,
    initial_cash: float = 10_000_000,
    one_way_bps: float = 0,
    charge_initial_entry: bool = False,
) -> pd.DataFrame:
    """Compare zero-cost and net replays of the same closes and signals."""
    from joseph_pilot.strategies.gem.backtest import run_gem

    gross = run_gem(closes, signals, month_ends=month_ends, initial_cash=initial_cash)
    net = run_gem(
        closes,
        signals,
        month_ends=month_ends,
        initial_cash=initial_cash,
        one_way_bps=one_way_bps,
        charge_initial_entry=charge_initial_entry,
    )
    report = _summarize_ledgers(net, gross)
    report.attrs.update(one_way_bps=one_way_bps, charge_initial_entry=charge_initial_entry)
    return report


def benchmark_comparison(ledger: pd.DataFrame, benchmark: pd.Series) -> pd.DataFrame:
    """Align exact strategy dates; reject missing benchmark coverage rather than shrink."""
    values = ledger["value"]
    _levels(values)
    _levels(benchmark)
    if any(
        (values.index[i].year - values.index[i - 1].year) * 12
        + values.index[i].month
        - values.index[i - 1].month
        != 1
        for i in range(1, len(values))
    ):
        raise ValueError("strategy requires consecutive monthly dates")
    missing = values.index.difference(benchmark.index)
    if len(missing):
        raise ValueError(f"benchmark coverage missing dates: {missing.tolist()}")
    selected = benchmark.loc[values.index]
    result = pd.DataFrame(
        {"strategy": values, "benchmark": selected / selected.iloc[0] * values.iloc[0]}
    )
    result.attrs.update(
        timing=ledger.attrs.get("timing", "unknown"),
        executable_pit=False,
        benchmark_start=benchmark.index[0],
        benchmark_end=benchmark.index[-1],
        comparison_start=values.index[0],
        comparison_end=values.index[-1],
        benchmark_extra_dates=benchmark.index.difference(values.index).tolist(),
    )
    return result


def annual_results(comparison: pd.DataFrame) -> pd.DataFrame:
    """Compound calendar-year returns; partial means fewer than 12 monthly returns."""
    _levels(comparison["strategy"])
    _levels(comparison["benchmark"])
    index = comparison.index
    if len(index) > 1 and not all(
        (index[i].year - index[i - 1].year) * 12 + index[i].month - index[i - 1].month == 1
        for i in range(1, len(index))
    ):
        raise ValueError("comparison requires consecutive monthly dates")
    returns = comparison[["strategy", "benchmark"]].pct_change(fill_method=None).iloc[1:]
    rows = []
    if returns.empty:
        rows.append(
            {
                "year": index[0].year,
                "strategy": float("nan"),
                "benchmark": float("nan"),
                "partial": True,
            }
        )
    for year, group in returns.groupby(returns.index.year):
        rows.append(
            {
                "year": year,
                "strategy": float((1 + group["strategy"]).prod() - 1),
                "benchmark": float((1 + group["benchmark"]).prod() - 1),
                "partial": len(group) != 12,
            }
        )
    result = pd.DataFrame(rows, columns=["year", "strategy", "benchmark", "partial"]).set_index(
        "year"
    )
    result.attrs.update(comparison.attrs)
    return result


def drawdown_episodes(values: pd.Series) -> pd.DataFrame:
    """Return distinct peak-to-recovery episodes, including unfinished drawdowns."""
    _levels(values)
    peak_date = values.index[0]
    peak_value = float(values.iloc[0])
    trough_date = peak_date
    depth = 0.0
    active = False
    episodes = []
    for date, value in values.iloc[1:].items():
        if value >= peak_value:
            if active:
                episodes.append(
                    {
                        "peak": peak_date,
                        "trough": trough_date,
                        "depth": depth,
                        "recovery": date,
                        "open": False,
                    }
                )
            peak_date, peak_value, active, depth = date, float(value), False, 0.0
        else:
            active = True
            current = float(value / peak_value - 1)
            if current < depth:
                depth, trough_date = current, date
    if active:
        episodes.append(
            {
                "peak": peak_date,
                "trough": trough_date,
                "depth": depth,
                "recovery": pd.NaT,
                "open": True,
            }
        )
    result = pd.DataFrame(episodes, columns=["peak", "trough", "depth", "recovery", "open"])
    result.attrs.update(values.attrs)
    return result


def cost_sensitivity(
    closes: pd.DataFrame,
    signals: pd.DataFrame,
    *,
    month_ends: pd.DatetimeIndex,
    initial_cash: float = 10_000_000,
    charge_initial_entry: bool = False,
) -> pd.DataFrame:
    """Replay and summarize the teaching one-way cost sensitivities."""
    rows = []
    for bps in (0, 5, 10, 25, 50):
        report = performance_report(
            closes,
            signals,
            month_ends=month_ends,
            initial_cash=initial_cash,
            one_way_bps=bps,
            charge_initial_entry=charge_initial_entry,
        )
        rows.append(report.loc["net"])
    result = pd.DataFrame(rows, index=pd.Index([0, 5, 10, 25, 50], name="one_way_bps"))
    result.attrs.update(
        timing=signals.attrs.get("timing", "unknown"),
        executable_pit=False,
        charge_initial_entry=charge_initial_entry,
    )
    return result


def comparison_variants(
    closes: pd.DataFrame,
    signals: pd.DataFrame,
    *,
    month_ends: pd.DatetimeIndex,
    initial_cash: float = 10_000_000,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Zero-cost illustrative portfolios, rebalanced at each supplied month end."""
    from joseph_pilot.strategies.gem.backtest import run_gem

    definitions = {
        "us_equity": {"SPY": 1.0},
        "non_us_equity": {"ACWX": 1.0},
        "global_equity": {"SPY": 0.5, "ACWX": 0.5},
        "global_60_40": {"SPY": 0.3, "ACWX": 0.3, "AGG": 0.4},
    }
    result = pd.DataFrame(index=signals.index)
    status = {}
    for name, weights in definitions.items():
        missing = [role for role in weights if role not in closes]
        if not missing:
            levels = closes.reindex(signals.index)[list(weights)]
            if levels.isna().any().any() or (levels <= 0).any().any():
                missing = ["complete positive levels"]
        if missing:
            status[name] = {"status": "unavailable", "reason": ", ".join(missing)}
            continue
        growth = levels.pct_change(fill_method=None).iloc[1:].mul(pd.Series(weights)).sum(axis=1)
        result[name] = initial_cash * pd.concat(
            [pd.Series([1.0], index=signals.index[:1]), (1 + growth).cumprod()]
        )
        status[name] = {"status": "available", "reason": ""}
    for name, required in (
        ("relative_momentum", ["SPY", "ACWX"]),
        ("absolute_momentum", ["SPY", "BIL"]),
    ):
        missing = [role for role in ["SPY", "ACWX", "BIL", "AGG"] if role not in closes]
        missing += [role for role in required if role not in signals]
        if missing:
            status[name] = {"status": "unavailable", "reason": ", ".join(missing)}
            continue
        variant = signals.copy()
        if name == "relative_momentum":
            variant["holding"] = np.where(signals["SPY"] >= signals["ACWX"], "SPY", "ACWX")
        else:
            variant["holding"] = np.where(signals["SPY"] > signals["BIL"], "SPY", "AGG")
        result[name] = run_gem(closes, variant, month_ends=month_ends, initial_cash=initial_cash)[
            "value"
        ]
        status[name] = {"status": "available", "reason": ""}
    return result, pd.DataFrame.from_dict(status, orient="index")


def reproducibility_record(
    mapping: dict[str, str],
    month_ends: pd.DatetimeIndex,
    reporting_dates: pd.DatetimeIndex,
    *,
    mode: str,
) -> dict[str, object]:
    """Record sessions and opaque source identities without disclosing source names."""
    return {
        "mode": mode,
        "source_mapping_sha256": {
            role: hashlib.sha256(value.encode()).hexdigest()
            for role, value in sorted(mapping.items())
        },
        "source_status": (
            "synthetic teaching; no historical authority"
            if mode == "synthetic"
            else "pinned receipts checked; rights and calendar not independently verified"
        ),
        "sessions": [date.date().isoformat() for date in month_ends],
        "warmup_start": month_ends[0].date().isoformat(),
        "reporting_start": reporting_dates[0].date().isoformat(),
        "first_return": reporting_dates[1].date().isoformat() if len(reporting_dates) > 1 else None,
        "reporting_end": reporting_dates[-1].date().isoformat(),
        "lookback_months": 12,
        "replay": "signals use vintages at cutoff; closes frozen at own cutoff; next-period return; same-close idealized, not executable PIT; unknown availability is idealized",
    }
