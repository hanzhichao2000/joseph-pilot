"""Compare synthetic account tables with the independent monthly decision rule."""

import hashlib

import pandas as pd


def decision_comparison(tables, adjusted, roles, months):
    monthly = adjusted.groupby(adjusted.index.to_period("M")).tail(1)
    scores = monthly.pct_change(months, fill_method=None).iloc[months:]
    us, foreign, bonds, bills = (roles[k] for k in ("us", "international", "bonds", "hurdle"))
    winner = pd.Series(us, index=scores.index).where(scores[us] >= scores[foreign], foreign)
    expected = winner.where(scores[us] > scores[bills], bonds)
    targets = tables["decisions"].loc[lambda x: x.weight > 0].copy()
    targets["date"] = pd.to_datetime(targets.trading_date)
    targets["reference"] = targets["date"].map(expected)
    if targets["reference"].isna().any() or not targets.symbol.eq(targets.reference).all():
        raise AssertionError("Account targets differ from the independent reference")
    return targets[["date", "symbol", "reference", "weight"]]


def account_fingerprints(tables):
    """Identify ordered published tables for comparison between independent runs."""
    return {
        name: hashlib.sha256(
            tables[name].to_csv(index=False, lineterminator="\n").encode()
        ).hexdigest()
        for name in ("decisions", "orders", "fills", "positions", "ledger", "daily")
    }


def require_available(days, decision_at, calendar):
    """Reject a daily close that was not available by the decision instant."""
    instant = pd.Timestamp(decision_at)
    if instant.tzinfo is None:
        raise ValueError("Decision instant must have a timezone")
    for day in days:
        available = calendar.session_close(pd.Timestamp(day))
        if available > instant:
            raise ValueError(f"Future close: {day} available {available} after {instant}")


def opening_gap_bridge(tables, bars, intervals, scenario, capital, gross_target, ideal_net):
    """Explain a short fixed-path opening gap; it does not simulate orders.

    Attribute dollar effects along the observed account path and carry them to
    the last boundary using the reference gross returns. Share rounding is a
    hypothetical fractional 97%-of-current-equity benchmark; remaining cash
    also includes non-rebalancing and price changes, not only rounding.
    """
    import numpy as np

    daily = tables["daily"].set_index("trading_date", verify_integrity=True)
    positions, ledger, fills = tables["positions"], tables["ledger"], tables["fills"]
    adjusted = bars["open"] * bars["adj_close"] / bars["close"]
    boundaries = list(intervals.entry) + [intervals.exit.iloc[-1]]
    boundary_dates = [pd.Timestamp(day).date() for day in boundaries]
    for event in scenario["events"]:
        assert pd.Timestamp(event["ex_date"]).date() not in boundary_dates
        assert pd.Timestamp(event["payment_date"]).date() not in boundary_dates
    opening = []
    for day in boundary_dates:
        entries = ledger.loc[ledger.trading_date == day]
        assert set(entries.entry_type) <= {"TRADE_VALUE", "COMMISSION"}
        if not entries.empty:
            assert all(
                pd.Timestamp(ts).time().isoformat() == "09:30:00" for ts in entries.timestamp
            )
        selected = positions.loc[positions.trading_date == day]
        row = daily.loc[day]
        marked = sum(
            position.quantity * bars["open"].at[pd.Timestamp(day), position.symbol]
            for position in selected.itertuples()
        )
        opening.append(float(row.cash + row.receivable + marked))
    fee_by_day = fills.groupby("trading_date").fee.sum()
    returns = intervals.gross.to_numpy(dtype=float)
    future = np.array([np.prod(1 + returns[i + 1 :]) for i in range(len(returns))])
    parts = {
        "account fees": 0.0,
        "target cash reserve": 0.0,
        "whole-share rounding": 0.0,
        "other exposure and sizing": 0.0,
        "adjustment versus distributions": 0.0,
    }
    details = []
    for i, row in enumerate(intervals.itertuples()):
        start, end = boundary_dates[i : i + 2]
        assert not ((fills.trading_date > start) & (fills.trading_date < end)).any()
        position = positions.loc[positions.trading_date == start]
        assert len(position) == 1 and position.iloc[0].symbol == row.target
        quantity = float(position.iloc[0].quantity)
        price = float(bars["open"].at[pd.Timestamp(start), row.target])
        end_price = float(bars["open"].at[pd.Timestamp(end), row.target])
        r = float(
            adjusted.at[pd.Timestamp(end), row.target]
            / adjusted.at[pd.Timestamp(start), row.target]
            - 1
        )
        assert abs(r - row.gross) < 1e-12
        start_fee = float(fee_by_day.get(start, 0.0))
        end_fee = float(fee_by_day.get(end, 0.0))
        end_before_orders = opening[i + 1] + end_fee
        received = end_before_orders - opening[i] - quantity * (end_price - price)
        interior = ledger.loc[(ledger.trading_date > start) & (ledger.trading_date < end)]
        assert set(interior.entry_type) <= {"DIVIDEND"}
        expected_income = (
            interior.amount.sum() + daily.loc[end, "receivable"] - daily.loc[start, "receivable"]
        )
        np.testing.assert_allclose(received, expected_income, atol=1e-6, rtol=0)
        idle = opening[i] - quantity * price
        reserve = (1 - gross_target) * opening[i]
        target_shares = gross_target * opening[i] / price
        rounding = (target_shares - np.floor(target_shares)) * price
        other = idle - reserve - rounding
        terms = {
            "account fees": start_fee * (1 + r),
            "target cash reserve": reserve * r,
            "whole-share rounding": rounding * r,
            "other exposure and sizing": other * r,
            "adjustment versus distributions": quantity * price * r
            - quantity * (end_price - price)
            - received,
        }
        for key, value in terms.items():
            parts[key] += value * future[i]
        details.append(
            {
                "entry": start,
                "exit": end,
                "target": row.target,
                "idle": idle,
                "reserve": reserve,
                "rounding": rounding,
                "other_idle": other,
                "account_income": received,
                "start_fees": start_fee,
            }
        )
    ideal_gross = capital * float(np.prod(1 + returns))
    # The comparison already includes ideal proportional fees; subtract them once.
    parts["account fees"] -= ideal_gross - ideal_net
    discrepancy = ideal_net - opening[-1]
    residual = discrepancy - sum(parts.values())
    np.testing.assert_allclose(residual, 0, atol=1e-6, rtol=0)
    return pd.DataFrame(details), pd.Series(
        {**parts, "unexplained residual": residual, "ideal minus funded": discrepancy}
    )
