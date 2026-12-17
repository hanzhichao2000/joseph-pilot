"""Independent benchmarks for lessons 02 and 03."""

import numpy as np
import pandas as pd
from sample import CAPITAL


def ideal_basket(levels, membership):
    """Buy equal dollar amounts on review closes, let the weights drift in between."""
    weights = membership.div(membership.sum(axis=1), axis=0)
    units = weights.div(levels.loc[membership.index]).fillna(0)
    held = units.reindex(levels.index).ffill().shift()
    growth = (held * levels).sum(axis=1) / (held * levels.shift()).sum(axis=1)
    growth.iloc[0] = 1
    return CAPITAL * growth.cumprod()


def funded_basket(bars, dates, schedule, fee_bp):
    """An entry-only schedule gives buy and hold. A repeated one rebalances."""
    symbols = sorted(set().union(*schedule.values()))

    def field(name, default):
        if name not in bars:
            return np.full((len(dates), len(symbols)), default)
        return bars[name].unstack().reindex(index=dates, columns=symbols).fillna(default).to_numpy()

    prices = field("close", 0)
    dividends = field("dividend", 0)
    splits = field("split", 1)
    up = field("round_up", False)
    tradable = field("tradable", True)
    payments = bars.payment.unstack() if "payment" in bars else None
    units = np.zeros(len(symbols), dtype=int)
    cash, pending, nav = float(CAPITAL), {}, []
    for i, day in enumerate(dates):
        price = prices[i]
        for j in np.flatnonzero(dividends[i] * units):
            pay = payments.at[day, symbols[j]] if payments is not None else day
            pending[pay] = pending.get(pay, 0) + units[j] * dividends[i, j]
        cash += pending.pop(day, 0)
        converted = units * splits[i]
        units = np.where(up[i], np.ceil(converted), np.floor(converted)).astype(int)
        if day in schedule:
            target = schedule[day]
            if isinstance(target, dict):
                weights = np.array([target.get(symbol, 0.0) for symbol in symbols])
                if len(target) == 1 and np.array_equal(weights > 0, units > 0):
                    nav.append(cash + units @ price + sum(pending.values()))
                    continue
            else:
                weights = np.isin(symbols, target) / len(target)
            members = weights > 0
            if tradable[i, members | (units > 0)].all():
                wealth = cash + units @ price
                units, cash = rebalance(wealth, price, weights, units, fee_bp / 10000)
        nav.append(cash + units @ price + sum(pending.values()))
    return pd.Series(nav, index=dates)


def rebalance(wealth, prices, weights, previous, rate):
    """Use a common budget for whole units and reserve fees on net turnover."""
    members = weights > 0
    assert (prices[members] > 0).all()
    low, high = 0.0, wealth
    budget = high
    target = np.zeros_like(previous)
    for _ in range(64):
        target[members] = np.floor(budget * weights[members] / prices[members])
        cash = wealth - target @ prices - rate * (abs(target - previous) @ prices)
        if cash >= 0:
            low = budget
            if (
                budget == high
                or ((target[members] + 1) * prices[members] > high * weights[members]).all()
            ):
                return target, cash
        else:
            high = budget
        budget = (low + high) / 2
    target[members] = np.floor(low * weights[members] / prices[members])
    return target, wealth - target @ prices - rate * (abs(target - previous) @ prices)
