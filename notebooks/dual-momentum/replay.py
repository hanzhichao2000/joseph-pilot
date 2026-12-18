"""Public component replay. No reference engine imports."""

from dataclasses import asdict

import pandas as pd
from joseph_mini.cash_batch import CashSession, run_cash_batch
from sample import CAPITAL, POOLS, window


def cash_sessions(frame, dates):
    for day in dates:
        bars = frame.loc[day]
        payments = {}
        if "payment" in bars:
            payments = {s: d.date() for s, d in bars.payment.dropna().items()}
        rounding, suspended = {}, frozenset()
        if "tradable" in bars:
            suspended = frozenset(bars.index[~bars.tradable])
            rounding = {
                s: "up" if up else "down"
                for s, up in bars.loc[bars.split.ne(1), "round_up"].items()
            }
        yield CashSession(
            day.date(),
            bars.close.to_dict(),
            bars.dividend.to_dict(),
            bars.split.to_dict(),
            payments,
            split_rounding=rounding,
            suspended=suspended,
        )


def cash_ledger(batch):
    rows = []
    for day in batch:
        row = asdict(day.settlement)
        row["nav"] += day.receivable
        rows.append(
            dict(
                date=pd.Timestamp(day.day),
                signal=pd.Timestamp(day.signal) if day.signal else pd.NaT,
                target=day.target,
                receivable=day.receivable,
                **row,
            )
        )
    return pd.DataFrame(rows).set_index("date")


def run_full(frame, case, months=12, bp=5, interval=5, benchmark=False):
    if case == "china" and "tradable" in frame:
        from china_history import FIRST

        dates = frame.index.unique("date")
        start = dates.searchsorted(FIRST)
        if start < 181 or start == len(dates):
            raise ValueError("Insufficient warm-up or missing evaluation window.")
    else:
        dates, start = window(frame, case)
    if months not in (6, 12) or interval < 1:
        raise ValueError("Use 6 or 12 months and a positive review interval.")
    if case == "gem":
        from joseph_pilot.strategies.gem.signals import select_holding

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
                momentum["NYSE_ARCA.SPY"],
                momentum["NASDAQ.ACWX"],
                momentum["NYSE_ARCA.BIL"],
                mode="us_gate",
                period=str(prior.date()),
            )
            return {
                "us": "NYSE_ARCA.SPY",
                "international": "NASDAQ.ACWX",
                "bonds": "NYSE_ARCA.AGG",
            }[choice]
        if case == "china" and (i - start + 1) % interval == 0:
            score = prices.iloc[i] / prices.iloc[i - 180] - 1
            best = score.reindex(POOLS[case]).dropna().idxmax()
            return best if score[best] > 0 else ""
        return None

    batch = run_cash_batch(
        cash_sessions(frame, dates[start:]),
        decide,
        previous_day=dates[start - 1].date(),
        capital=CAPITAL,
        fee_bp=bp,
    )
    return cash_ledger(batch)
