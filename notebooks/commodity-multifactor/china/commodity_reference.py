"""Independent arithmetic for the synthetic, no-roll, one-rebalance example."""

import pandas as pd
from commodity_sample import CAPITAL, DECISION, EXECUTION


def fixture_pairs(frame):
    history = frame.loc[frame.day <= DECISION].sort_values(
        ["day", "product", "open_interest", "maturity_date", "symbol"],
        ascending=[True, True, False, True, True],
    )
    pairs = history.groupby(["day", "product"])
    if not pairs.size().eq(2).all():
        raise ValueError("Expected one near and one far contract per product and day")
    near, far = pairs.head(1), pairs.tail(1)
    if any((row.maturity_date - row.day).days < 15 for row in near.itertuples()):
        raise ValueError("Expected an eligible near contract throughout the no-roll fixture")
    return near, far


def factors(frame):
    near, far = fixture_pairs(frame)
    prices = near.pivot(index="day", columns="symbol", values="close")
    if len(prices) != 253 or prices.isna().any().any():
        raise ValueError("This reference needs 253 sessions without a roll")
    products = near[near.day == DECISION].set_index("symbol")["product"]
    far_close = products.map(far[far.day == DECISION].set_index("product").close)
    return pd.DataFrame(
        {
            "long_mom": prices.iloc[-1] / prices.iloc[-231] - 1,
            "short_mom": prices.iloc[-1] / prices.iloc[-21] - 1,
            "carry": prices.iloc[-1] / far_close - 1,
            "skew": prices.pct_change(fill_method=None).iloc[1:].skew(),
        }
    ).sort_index()


def targets(values):
    if len(values) < 10 or values.isna().any().any():
        raise ValueError("Expected at least ten complete factor rows")
    signed = values.assign(skew=-values["skew"])
    scores = signed.rank(method="average").mean(axis=1).sort_index()
    scores = scores.sort_values(ascending=False, kind="stable")
    weights = pd.Series(0.0, index=scores.index)
    weights.iloc[:5], weights.iloc[-5:] = 0.1, -0.1
    return pd.DataFrame({"score": scores, "weight": weights})


def settle(frame, weights):
    """One fresh account, no fees, ample capacity and no forced liquidation."""
    weights = weights[weights != 0]
    friday = frame[frame.day == DECISION].set_index("symbol").loc[weights.index]
    monday = frame[frame.day == EXECUTION].set_index("symbol").loc[weights.index]
    lots = (CAPITAL * weights / (friday.close * friday.multiplier)).astype(int)
    if (lots.abs() > monday.volume).any() or (lots == 0).any():
        raise ValueError("The teaching case requires a full fill for every target")
    pnl = (monday.settle - monday.close) * lots * monday.multiplier
    margin = monday.settle * lots.abs() * monday.multiplier * friday.margin_rate
    return pd.DataFrame(
        {
            "weight": weights,
            "lots": lots,
            "close": monday.close,
            "settle": monday.settle,
            "pnl": pnl,
            "margin": margin,
        }
    )
