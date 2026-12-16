"""Public component replay. No reference engine imports."""

from dataclasses import asdict

import pandas as pd
from joseph_mini.cash import settle
from sample import CAPITAL, DATES, POOLS, START, validate

from joseph_pilot.strategies.gem.signals import select_holding


def run_full(frame, case, months=12, bp=5):
    validate(frame, case)
    if months not in (6, 12):
        raise ValueError("Use 12 months or the exploratory 6 months.")
    prices = frame.total.unstack()
    cash, held, shares = CAPITAL, "", 0
    rows = []
    for i in range(START, len(DATES)):
        day, prior = DATES[i], DATES[i - 1]
        signal, target = pd.NaT, held
        if case == "gem" and day.month != prior.month:
            signal = prior
            base = (prior.to_period("M") - months).strftime("%Y-%m")
            momentum = prices.loc[prior] / prices.loc[base].iloc[-1] - 1
            choice = select_holding(
                momentum.SPY, momentum.ACWX, momentum.BIL, mode="us_gate", period=str(prior.date())
            )
            target = {"us": "SPY", "international": "ACWX", "bonds": "AGG"}[choice]
        elif case == "china" and (i - START) % 5 == 0:
            signal = prior
            score = prices.iloc[i - 1] / prices.iloc[i - 181] - 1
            best = max(POOLS[case], key=score.get)
            target = best if score[best] > 0 else ""
        bars = frame.loc[day]
        result = settle(
            cash,
            held,
            shares,
            target,
            bars.close.to_dict(),
            bars.dividend.to_dict(),
            bars.split.to_dict(),
            bp,
        )
        cash, held, shares = result.cash, result.symbol, result.shares
        rows.append(dict(signal=signal, target=target, **asdict(result)))
    return pd.DataFrame(rows, index=DATES[START:])
