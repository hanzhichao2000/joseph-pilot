"""Standalone pandas reference. Imports no Joseph packages."""

import math

import pandas as pd
from sample import CAPITAL, DATES, POOLS, START, validate


def signals(frame, case, months):
    levels = frame.total.unstack()[POOLS[case]]
    if case == "china":
        scores = levels.pct_change(180).iloc[START - 1 : -1 : 5]
        return scores.idxmax(axis=1).where(scores.max(axis=1) > 0, "")
    ends = levels.groupby(DATES.to_period("M")).tail(1)
    scores = ends.pct_change(months).loc["2020-12":].iloc[:-1]
    leader = scores[["SPY", "ACWX"]].idxmax(axis=1)
    return leader.where(scores.SPY > scores.BIL, "AGG")


def run(frame, case, months=12, bp=5, benchmark=False):
    validate(frame, case)
    if months not in (6, 12):
        raise ValueError("Use 12 months or the exploratory 6 months.")
    orders = signals(frame, case, months).to_dict()
    if benchmark:
        orders = {DATES[START - 1]: POOLS[case][0]}
    cash, held, units = CAPITAL, "", 0
    rate = bp / 10000
    rows = []
    for i, day in enumerate(DATES[START:], START):
        bars = frame.loc[day]
        signal = DATES[i - 1]
        target = orders.get(signal, held)
        income = units * bars.at[held, "dividend"] if held else 0.0
        cash += income
        if held:
            units *= int(bars.at[held, "split"])
        sale = purchase = sold = bought = 0
        if target != held:
            if held:
                sold = units
                sale = sold * bars.at[held, "close"]
                cash += sale * (1 - rate)
            if target:
                price = bars.at[target, "close"]
                bought = math.floor(cash / (price * (1 + rate)))
                purchase = bought * price
                cash -= purchase * (1 + rate)
            units, held = bought, target if bought else ""
        nav = cash + (units * bars.at[held, "close"] if held else 0)
        rows.append(
            (
                signal if signal in orders else pd.NaT,
                target,
                held,
                units,
                sold,
                bought,
                sale,
                purchase,
                income,
                (sale + purchase) * rate,
                0.0,
                cash,
                nav,
            )
        )
    return pd.DataFrame(
        rows,
        index=DATES[START:],
        columns=[
            "signal",
            "target",
            "symbol",
            "shares",
            "sold",
            "bought",
            "sale",
            "purchase",
            "dividend",
            "fee",
            "slippage",
            "cash",
            "nav",
        ],
    )
