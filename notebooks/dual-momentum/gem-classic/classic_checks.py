"""Cross-check Mini's published tables. No substitute account values are returned."""

from collections import defaultdict
from datetime import date

import exchange_calendars as xc
import numpy as np
import pandas as pd


def _check_executions(orders, fills, prior_cash, policy):
    """Reconcile one opening fill per executed order, including cancelled remainders."""
    assert set(orders.status) <= {"CANCELLED", "FILLED"}
    assert orders.quantity.gt(0).all() and orders.quantity.mod(1).eq(0).all()
    assert orders.filled_quantity.between(0, orders.quantity).all()
    assert orders.status.eq("FILLED").equals(orders.quantity.eq(orders.filled_quantity))
    executed = orders.loc[orders.filled_quantity > 0]
    assert fills.order_id.is_unique and set(fills.order_id) == set(executed.index)
    assert fills.fill_id.is_unique
    by_order = fills.set_index("order_id")
    assert by_order.fill_quantity.eq(executed.loc[by_order.index, "filled_quantity"]).all()

    partial = executed.loc[executed.status == "CANCELLED"]
    for order_id, order in partial.iterrows():
        assert policy in (None, "sell_then_buy")
        assert order.side == "BUY" and order.reason == "unaffordable remainder"
        batch = executed.loc[executed.trading_date == order.trading_date]
        assert len(batch) == 2
        sales = batch.index[batch.side == "SELL"]
        assert len(sales) == 1
        sale_id = sales[0]
        sale, buy = by_order.loc[sale_id], by_order.loc[order_id]
        assert batch.at[sale_id, "status"] == "FILLED" and sale.filled_at == buy.filled_at
        assert sale.symbol != buy.symbol
        available = (
            prior_cash.at[order.trading_date] + sale.fill_quantity * sale.fill_price - sale.fee
        )
        spent = buy.fill_quantity * buy.fill_price + buy.fee
        # This lesson charges a proportional fee without rounding and trades whole shares.
        assert spent <= available + 1e-6
        assert spent + spent / buy.fill_quantity > available + 1e-6
    return len(partial)


def check_account(tables, bars, info, cfg):
    daily = tables["daily"].set_index("trading_date", verify_integrity=True)
    orders = tables["orders"].set_index("order_id", verify_integrity=True)
    decisions = tables["decisions"].set_index("decision_id", verify_integrity=True)
    fills, ledger = tables["fills"], tables["ledger"]
    calendar = xc.get_calendar("XNYS", start=bars["open"].index[0], end=cfg["end"])
    sessions = calendar.sessions
    dates = sessions[sessions >= pd.Timestamp(cfg["start"])]
    assert list(daily.index) == list(dates.date)
    targets = decisions.loc[decisions.weight > 0]
    reviews = sessions.to_series().groupby(sessions.to_period("M")).tail(1)
    expected = [d.date() for d in reviews[:-1] if calendar.next_session(d) >= dates[0]]
    assert targets.trading_date.tolist() == expected
    assert targets.weight.eq(cfg["portfolios"][0]["params"]["gross"]).all()
    zone = cfg["timezone"]

    def local(instant):
        return instant.tz_convert(zone).tz_localize(None)

    for row in decisions.itertuples():
        assert pd.Timestamp(row.timestamp) == local(calendar.session_close(row.trading_date))
    account = cfg["accounts"][0]
    prior_cash = daily.cash.shift(1, fill_value=account["initial_capital"])
    remainders = _check_executions(orders, fills, prior_cash, account.get("funding_policy"))
    allowed = set(cfg["strategies"][0]["instruments"])
    assert set(orders.symbol) <= allowed
    for order in orders.itertuples():
        choice = decisions.loc[order.decision_id]
        assert choice.symbol == order.symbol and choice.timestamp == order.submitted_at
        assert order.trading_date == calendar.next_session(choice.trading_date).date()
    rate = cfg["trading_gateway"]["params"]["commission_bp"] / 10_000
    for fill in fills.itertuples():
        order = orders.loc[fill.order_id]
        assert order.symbol == fill.symbol and order.side == fill.side
        assert order.trading_date == fill.trading_date and order.submitted_at == fill.submitted_at
        assert fill.fill_quantity > 0 and float(fill.fill_quantity).is_integer()
        assert order.filled_at == fill.filled_at == fill.timestamp
        assert pd.Timestamp(fill.timestamp) == local(calendar.session_open(fill.trading_date))
        assert fill.fill_price == bars["open"].at[pd.Timestamp(fill.trading_date), fill.symbol]
        # The order average is recomputed from notional and quantity.
        np.testing.assert_allclose(order.average_fill_price, fill.fill_price, atol=1e-10, rtol=0)
        np.testing.assert_allclose(
            fill.fee, fill.fill_price * fill.fill_quantity * rate, atol=1e-8, rtol=0
        )

    def close(left, right):
        np.testing.assert_allclose(left, right, atol=1e-6, rtol=0)

    assert ledger.balance_after.ge(-1e-6).all()
    close(ledger.amount.cumsum(), ledger.balance_after)
    close(
        ledger.groupby("trading_date").balance_after.last().reindex(daily.index, method="ffill"),
        daily.cash,
    )
    close(daily.cash + daily.receivable + daily.positions_value, daily.equity)
    close(fills.groupby("trading_date").fee.sum().reindex(daily.index, fill_value=0), daily.fees)
    close(fills.groupby("trading_date").size().reindex(daily.index, fill_value=0), daily.fill_count)
    assert (daily.cash >= -1e-6).all()
    quantities = tables["positions"].pivot(
        index="trading_date", columns="symbol", values="quantity"
    )
    assert set(quantities) <= allowed
    quantities = quantities.reindex(index=daily.index, columns=sorted(allowed)).fillna(0)
    signed = fills.fill_quantity * fills.side.map({"BUY": 1, "SELL": -1})
    movements = fills.assign(signed=signed).pivot_table(
        index="trading_date", columns="symbol", values="signed", aggfunc="sum"
    )
    close(movements.reindex_like(quantities).fillna(0).cumsum(), quantities)
    marks = bars["close"].loc[dates, quantities.columns]
    close((marks.to_numpy() * quantities.to_numpy()).sum(axis=1), daily.positions_value)
    cash = ledger[ledger.entry_type == "DIVIDEND"]
    trade_cash = -signed * fills.fill_price - fills.fee
    changes = trade_cash.groupby(fills.trading_date).sum().reindex(daily.index, fill_value=0)
    changes += cash.groupby("trading_date").amount.sum().reindex(daily.index, fill_value=0)
    capital = cfg["accounts"][0]["initial_capital"]
    close(daily.cash - daily.cash.shift(1, fill_value=capital), changes)
    expected_cash = defaultdict(float)
    prior = quantities.shift(1, fill_value=0)
    receivable = pd.Series(0.0, index=daily.index)
    for event in info["events"]:
        ex = date.fromisoformat(event["ex_date"])
        symbol = event["symbol"]
        if ex not in prior.index or symbol not in allowed:
            continue
        amount = prior.at[ex, symbol] * event["cash_dividend"]
        if amount == 0:
            continue
        pay = date.fromisoformat(event["payment_date"])
        assert pay < date.fromisoformat(event["available_date"])
        receivable.loc[(daily.index >= ex) & (daily.index < pay)] += amount
        if pay <= cfg["end"]:
            expected_cash[pay, symbol] += amount
    observed = cash.groupby(["trading_date", "symbol"]).amount.sum().to_dict()
    assert observed.keys() == expected_cash.keys()
    for key, value in observed.items():
        close(value, expected_cash[key])
    close(receivable, daily.receivable)
    for row in cash.itertuples():
        assert pd.Timestamp(row.timestamp) >= local(calendar.session_close(row.trading_date))
    return {
        "reviews": len(targets),
        "orders": len(orders),
        "fills": len(fills),
        "cancelled_unfilled": len(orders) - len(fills),
        "cancelled_remainders": remainders,
        "dividend_credits": len(cash),
        "sessions": len(daily),
    }
