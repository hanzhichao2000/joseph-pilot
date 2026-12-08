"""Optional time-split comparison of fixed-session momentum schedules."""

from itertools import product
from math import isclose

import pandas as pd
from etf_data import market_series
from etf_report import drawdown, turnover
from etf_strategy import run_tutorial


def _through(snapshot, end):
    return {
        **snapshot,
        "end": end,
        "sessions": [day for day in snapshot["sessions"] if day <= end],
        "bars": {
            symbol: {day: bar for day, bar in rows.items() if day <= end}
            for symbol, rows in snapshot["bars"].items()
        },
        "dividends": [row for row in snapshot["dividends"] if row[1] <= end],
        "splits": [row for row in snapshot["splits"] if row[1] <= end],
        "adjusted": {
            symbol: {day: price for day, price in rows.items() if day <= end}
            for symbol, rows in snapshot.get("adjusted", {}).items()
        },
    }


def _holdout_values(replay, selection_end, test_end):
    return replay.nav.loc[selection_end:test_end].iloc[1:] / replay.nav.loc[selection_end]


def _rank_ic(signals, prices, sessions, selection_end, lookback):
    indices = {day: i for i, day in enumerate(sessions)}
    samples = []
    for row in signals.itertuples():
        if row.scheduled_fill <= selection_end:
            continue
        i = indices[row.signal_date]
        entry = indices[row.scheduled_fill]
        if entry + 21 >= len(sessions):
            continue
        baseline, future = sessions[i - lookback], sessions[entry + 21]
        observations = [
            (
                marks[row.signal_date] / marks[baseline] - 1,
                marks[future] / marks[row.scheduled_fill] - 1,
            )
            for marks in prices.values()
            if baseline in marks
        ]
        ranks = pd.DataFrame(observations, columns=["signal", "realized"]).rank()
        if ranks["signal"].nunique() > 1 and ranks["realized"].nunique() > 1:
            samples.append(ranks["signal"].corr(ranks["realized"]))
    return (sum(samples) / len(samples) if samples else float("nan")), len(samples)


def compare_fixed_schedules(
    snapshot,
    *,
    selection_end,
    test_end,
    review_intervals=(5, 10, 15, 20, 25, 30),
    lookbacks=(60, 120, 180, 240),
    cost_bp=5,
    benchmark_lookback=120,
):
    """Choose on a physically truncated input, then extend the same ledger into the test."""
    sessions = snapshot["sessions"]
    if not (
        snapshot["start"] < selection_end < test_end <= snapshot["end"]
        and selection_end in sessions
        and test_end in sessions
    ):
        raise ValueError("Supply both chronological endpoints inside the replay calendar.")

    train = _through(snapshot, selection_end)
    settings = list(product(review_intervals, lookbacks))
    if not settings:
        raise ValueError("Supply at least one review interval and lookback.")
    training = {}
    for review, lookback in settings:
        _, runs = run_tutorial(train, lookback=lookback, review_every=review, costs_bp=(cost_bp,))
        portfolio = runs[cost_bp]["Rotation"]
        training[review, lookback] = (
            portfolio.nav.iat[-1] - 1,
            float(turnover(portfolio).sum()),
        )

    chosen = min(settings, key=lambda p: (-training[p][0], training[p][1], p))
    extended = _through(snapshot, test_end)
    _, prices, *_ = market_series(extended)
    _, benchmark_runs = run_tutorial(
        extended, lookback=benchmark_lookback, review_every=review_intervals[0], costs_bp=(cost_bp,)
    )
    benchmark = benchmark_runs[cost_bp]["Equal weight"]
    benchmark_test = _holdout_values(benchmark, selection_end, test_end)
    benchmark_return = benchmark_test.iat[-1] - 1

    results = []
    selected_test = None
    for review, lookback in settings:
        signals, runs = run_tutorial(
            extended, lookback=lookback, review_every=review, costs_bp=(cost_bp,)
        )
        portfolio = runs[cost_bp]["Rotation"]
        train_return = training[review, lookback][0]
        if not isclose(portfolio.nav.loc[selection_end] - 1, train_return, abs_tol=1e-12):
            raise ValueError("Extending the data changed the selection-period replay.")
        test = _holdout_values(portfolio, selection_end, test_end)
        if (review, lookback) == chosen:
            selected_test = test
        rank_ic, n_ic = _rank_ic(signals, prices, extended["sessions"], selection_end, lookback)
        results.append(
            {
                "Review days": review,
                "Lookback days": lookback,
                "Selected": (review, lookback) == chosen,
                "Selection net": train_return,
                "Test net": test.iat[-1] - 1,
                "Test excess": test.iat[-1] - 1 - benchmark_return,
                "Test drawdown": drawdown(test).min(),
                "Test 21d Rank IC": rank_ic,
                "IC observations": n_ic,
            }
        )
    test_nav = pd.DataFrame({"Selected rotation": selected_test, "Equal weight": benchmark_test})
    test_nav.loc[selection_end] = 1.0
    summary = {
        "selected": chosen,
        "test_start": benchmark_test.index[0],
        "test_end": benchmark_test.index[-1],
        "test_sessions": len(benchmark_test),
        "selection_benchmark": float(benchmark.nav.loc[selection_end] - 1),
        "test_benchmark": float(benchmark_return),
        "test_benchmark_drawdown": float(drawdown(benchmark_test).min()),
    }
    return pd.DataFrame(results), summary, test_nav.sort_index()
