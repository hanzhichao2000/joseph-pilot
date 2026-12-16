"""Public component replay. No reference engine imports."""

from dataclasses import asdict

import pandas as pd
from joseph_mini.cash_batch import CashSession, run_cash_batch
from sample import CAPITAL, POOLS, window

from joseph_pilot.strategies.gem.signals import select_holding


def run_full(frame, case, months=12, bp=5, interval=5, benchmark=False):
    dates, start = window(frame, case)
    if months not in (6, 12) or interval < 1:
        raise ValueError("Use 6 or 12 months and a positive review interval.")
    prices = frame.total.unstack()

    def decide(previous_day, day):
        prior = pd.Timestamp(previous_day)
        i = dates.get_loc(prior)
        if benchmark:
            return POOLS[case][0] if i == start - 1 else None
        if case == "gem" and day.month != prior.month:
            base = (prior.to_period("M") - months).strftime("%Y-%m")
            momentum = prices.loc[prior] / prices.loc[base].iloc[-1] - 1
            choice = select_holding(
                momentum.SPY, momentum.ACWX, momentum.BIL, mode="us_gate", period=str(prior.date())
            )
            return {"us": "SPY", "international": "ACWX", "bonds": "AGG"}[choice]
        if case == "china" and (i - start + 1) % interval == 0:
            score = prices.iloc[i] / prices.iloc[i - 180] - 1
            best = max(POOLS[case], key=score.get)
            return best if score[best] > 0 else ""
        return None

    def sessions():
        for day in dates[start:]:
            bars = frame.loc[day]
            payments = {}
            if "payment" in bars:
                payments = {s: d.date() for s, d in bars.payment.dropna().items()}
            yield CashSession(
                day.date(),
                bars.close.to_dict(),
                bars.dividend.to_dict(),
                bars.split.to_dict(),
                payments,
            )

    batch = run_cash_batch(
        sessions(), decide, previous_day=dates[start - 1].date(), capital=CAPITAL, fee_bp=bp
    )
    rows = []
    for day in batch:
        row = asdict(day.settlement)
        row["nav"] += day.receivable
        rows.append(
            dict(
                signal=pd.Timestamp(day.signal) if day.signal else pd.NaT,
                target=day.target,
                receivable=day.receivable,
                **row,
            )
        )
    return pd.DataFrame(rows, index=dates[start:])
