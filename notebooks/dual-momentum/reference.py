"""Standalone pandas reference. Imports no Joseph packages."""

import math

import pandas as pd
from sample import CAPITAL, POOLS, window


def signals(frame, case, months, dates, start, interval):
    levels = frame.total.unstack()[POOLS[case]]
    if case == "china":
        scores = levels.pct_change(180, fill_method=None).iloc[start - 1 : -1 : interval]
        return scores.idxmax(axis=1).where(scores.max(axis=1) > 0, "")
    ends = levels.groupby(dates.to_period("M")).tail(1)
    scores = ends.pct_change(months, fill_method=None).loc[dates[start - 1] :].iloc[:-1]
    leader = scores[["NYSE_ARCA.SPY", "NASDAQ.ACWX"]].idxmax(axis=1)
    return leader.where(scores["NYSE_ARCA.SPY"] > scores["NYSE_ARCA.BIL"], "NYSE_ARCA.AGG")


def run(frame, case, months=12, bp=5, benchmark=False, interval=5):
    if case == "china" and "tradable" in frame:
        from china_history import FIRST

        dates = frame.index.unique("date")
        start = dates.searchsorted(FIRST)
        if start < 181 or start == len(dates):
            raise ValueError("Insufficient warm-up or missing evaluation window.")
    else:
        dates, start = window(frame, case)
    if months not in (6, 12):
        raise ValueError("Use 12 months or the exploratory 6 months.")
    orders = signals(frame, case, months, dates, start, interval).to_dict()
    if benchmark:
        orders = {dates[start - 1]: POOLS[case][0]}
    cash, held, units = CAPITAL, "", 0
    rate = bp / 10000
    rows = []
    pending = []
    for i, day in enumerate(dates[start:], start):
        bars = frame.loc[day]
        signal = dates[i - 1]
        target = orders.get(signal, held)
        income = units * bars.at[held, "dividend"] if held else 0.0
        if income and "payment" in bars:
            pending.append((bars.at[held, "payment"], income))
            income = 0.0
        income += sum(amount for pay, amount in pending if pay == day)
        pending = [(pay, amount) for pay, amount in pending if pay > day]
        receivable = sum((amount for _, amount in pending), 0.0)
        cash += income
        if held:
            ratio = bars.at[held, "split"]
            if ratio != 1:
                up = "round_up" in bars and bars.at[held, "round_up"]
                units = math.ceil(units * ratio) if up else math.floor(units * ratio)
                if not units:
                    held = ""
        sale = purchase = sold = bought = 0
        blocked = "tradable" in bars and any(
            s and not bars.at[s, "tradable"] for s in (held, target)
        )
        if target != held and not blocked:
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
        nav = cash + receivable + (units * bars.at[held, "close"] if held else 0)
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
                receivable,
                nav,
            )
        )
    return pd.DataFrame(
        rows,
        index=dates[start:],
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
            "receivable",
            "nav",
        ],
    )
