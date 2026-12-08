"""Signals and next-close portfolio accounting for the ETF tutorial."""

from dataclasses import dataclass

import pandas as pd
from etf_data import INSTRUMENTS, market_series


@dataclass(frozen=True)
class Replay:
    nav: pd.Series
    trades: pd.DataFrame


def run_tutorial(
    snapshot, *, lookback=120, review_every=5, costs_bp=(0, 5, 10, 20), benchmark_lookback=None
):
    sessions, bars = snapshot["sessions"], snapshot["bars"]
    if sessions != sorted(set(sessions)) or set(bars) != set(INSTRUMENTS):
        raise ValueError("Supply unique sorted exchange sessions and the four tutorial ETFs.")
    first, last = (sessions.index(snapshot[key]) for key in ("start", "end"))
    if benchmark_lookback is None:
        benchmark_lookback = lookback
    if not (
        0 < min(lookback, benchmark_lookback)
        and max(lookback, benchmark_lookback) < first < last
        and review_every > 0
    ):
        raise ValueError("Supply a valid lookback, review interval and replay window.")
    if not costs_bp or any(not 0 <= bp < 10_000 for bp in costs_bp):
        raise ValueError("Supply per-side cost scenarios in basis points, below 10,000.")
    marks, total_return, splits, records, ex_dates, payments = market_series(snapshot)

    def momentum(signal_index, horizon):
        past, signal = sessions[signal_index - horizon], sessions[signal_index]
        return {
            symbol: prices[signal] / prices[past] - 1
            for symbol, prices in total_return.items()
            if past in prices
        }

    def tradable(symbol, day):
        return day in bars[symbol] and float(bars[symbol][day][1]) > 0

    signals = {}
    for i in range(first, last + 1, review_every):
        scores = momentum(i - 1, lookback)
        best = min(scores, key=lambda symbol: (-scores[symbol], symbol)) if scores else None
        signals[sessions[i]] = (sessions[i - 1], best if best and scores[best] > 0 else None)

    benchmarks = {
        sessions[i]: tuple(momentum(i - 1, benchmark_lookback))
        for i in range(first, last + 1)
        if i == first or sessions[i - 1][:7] != sessions[i][:7]
    }

    def backtest(*, rotate, fee):
        cash = 1.0
        positions, entitled, receivable = {}, {}, {}
        trades, levels = [], {}
        pending = None
        benchmark_bought = set()

        def buy(symbol, budget, day, signal_day):
            nonlocal cash
            price = marks[symbol][day]
            units = budget / (price * (1 + fee))
            gross = price * units
            positions[symbol] = units
            cash -= budget
            trades.append(
                (signal_day, day, symbol, "buy", units, price, gross, gross * fee, -budget)
            )

        for i in range(first, last + 1):
            day = sessions[i]
            for event_id in ex_dates[day]:
                receivable[event_id] = entitled.get(event_id, 0.0)
            for event_id in payments[day]:
                cash += receivable.pop(event_id, 0.0)
            for symbol in positions:
                positions[symbol] *= splits.get((symbol, day), 1.0)

            if rotate:
                if day in signals:
                    pending = signals[day]
                if pending is not None:
                    signal_day, target = pending
                    current = next(iter(positions), None)
                    if current == target:
                        pending = None
                    elif all(tradable(symbol, day) for symbol in {current, target} - {None}):
                        if current:
                            units = positions.pop(current)
                            price = marks[current][day]
                            gross = units * price
                            net = gross * (1 - fee)
                            cash += net
                            trades.append(
                                (
                                    signal_day,
                                    day,
                                    current,
                                    "sell",
                                    units,
                                    price,
                                    gross,
                                    gross * fee,
                                    net,
                                )
                            )
                        if target:
                            buy(target, cash, day, signal_day)
                        pending = None
            elif day in benchmarks:
                for symbol in benchmarks[day]:
                    if symbol not in benchmark_bought and tradable(symbol, day):
                        buy(symbol, 0.25, day, sessions[i - 1])
                        benchmark_bought.add(symbol)

            for event_id, symbol, amount in records[day]:
                entitled[event_id] = positions.get(symbol, 0.0) * amount
            position_value = sum(units * marks[symbol][day] for symbol, units in positions.items())
            levels[day] = cash + position_value + sum(receivable.values())

        columns = [
            "signal_date",
            "fill_date",
            "symbol",
            "side",
            "units",
            "close_price",
            "gross_value",
            "fee",
            "net_cash_flow",
        ]
        return Replay(
            pd.Series(levels, name="nav", dtype=float), pd.DataFrame(trades, columns=columns)
        )

    signal_table = pd.DataFrame(
        [(signal_date, day, target or "Cash") for day, (signal_date, target) in signals.items()],
        columns=["signal_date", "scheduled_fill", "target"],
    )
    runs = {
        bp: {
            "Rotation": backtest(rotate=True, fee=bp / 10_000),
            "Equal weight": backtest(rotate=False, fee=bp / 10_000),
        }
        for bp in costs_bp
    }
    return signal_table, runs
