"""Reconcile the public one-rebalance fixture, without inspecting private inputs."""

from datetime import datetime
from zoneinfo import ZoneInfo

import commodity_reference as reference
import numpy as np
import pandas as pd
from commodity_sample import CAPITAL, DECISION, EXECUTION, PRODUCTS


def inputs(frame):
    calendar = sorted(frame.day.unique())
    history = frame[frame.day <= DECISION]
    catalog = history[["day", "symbol", "product", "listing_date", "maturity_date", "known_at"]]
    return {
        "calendar": calendar,
        "window_inputs": {
            "contract_day_rows": history.to_dict("records"),
            "contract_catalog_rows": {
                day: group.to_dict("records") for day, group in catalog.groupby("day")
            },
            "cutoffs": {
                product: group.groupby("day").known_at.max().to_dict()
                for product, group in history.groupby("product")
            },
        },
        "products": PRODUCTS,
        "as_of": datetime(2022, 3, 4, 18, tzinfo=ZoneInfo("Asia/Shanghai")),
    }


def windows(data):
    from joseph_dal.futures_universe import FuturesUniverseFilter
    from joseph_dal.ranked_futures import far_leg

    from joseph_pilot.strategies.commodity_multifactor import EXPIRY_CUTOFF_DAYS

    days = [day for day in data["calendar"] if day <= DECISION][-253:]
    source = data["window_inputs"]
    result = {}
    for product in PRODUCTS:
        window = FuturesUniverseFilter().ranked_window(
            days,
            product + "%1",
            contract_day_rows=[r for r in source["contract_day_rows"] if r["product"] == product],
            contract_catalog_rows=source["contract_catalog_rows"],
            cutoffs=source["cutoffs"][product],
            rule="ratio",
            open_interest_min_days=EXPIRY_CUTOFF_DAYS,
        )
        far = far_leg(
            window.window.decisions[-1], target_days=365, tolerance_days=90, min_gap_days=60
        )
        if far is None or window.available_after > data["as_of"]:
            raise ValueError(f"Unavailable pair for {product}")
        result[product + "%1"] = (window, far)
    return result


def compare_history(frame, evidence):
    rows = {}
    for window, far in evidence.values():
        legs = window.window.decisions
        symbol = window.physical_bar.symbol
        raw = frame[(frame.symbol == symbol) & (frame.day <= DECISION)].sort_values("day")
        if [leg.day for leg in legs] != raw.day.tolist() or len(raw) != 253:
            raise ValueError("Different sessions")
        if any(leg.symbol != symbol for leg in legs):
            raise ValueError("Unexpected roll in fixed-contract sample")
        np.testing.assert_allclose(
            [r[3] for r in window.window.values], raw.close, rtol=0, atol=1e-9
        )
        other = frame[
            (frame.day == DECISION)
            & (frame["product"] == legs[-1].product)
            & (frame.symbol != symbol)
        ].iloc[0]
        if far.symbol != other.symbol or far.close != other.close:
            raise ValueError("Far leg differs")
        rows[symbol] = (far.symbol, len(raw), raw.close.iloc[-1], far.close)
    if len(rows) != len(PRODUCTS):
        raise ValueError("Incomplete market coverage")
    return pd.DataFrame.from_dict(
        rows, orient="index", columns=["far", "sessions", "near close", "far close"]
    )


def alpha_factors(evidence):
    from joseph_alpha.components import Momentum
    from joseph_alpha.multifactor import Carry, Skew

    rows = {}
    for window, far in evidence.values():
        prices = [r[3] for r in window.window.values]
        rows[window.physical_bar.symbol] = [
            Momentum(230).compute(prices[-231:]),
            Momentum(20).compute(prices[-21:]),
            Carry().compute((prices[-1], far.close)),
            Skew(252).compute(prices),
        ]
    return pd.DataFrame.from_dict(
        rows, orient="index", columns=["long_mom", "short_mom", "carry", "skew"]
    ).sort_index()


def compare_weights(frame, evidence, weights):
    raw = reference.factors(frame)
    alpha = alpha_factors(evidence)
    pd.testing.assert_frame_equal(raw, alpha, check_names=False, atol=1e-10, rtol=1e-10)
    pd.testing.assert_frame_equal(raw.rank(), alpha.rank(), check_names=False)
    result = reference.targets(raw).rename(columns={"weight": "pandas"})
    if set(weights) != set(result.index[result.pandas != 0]):
        raise ValueError("Contract set differs")
    result["Joseph"] = pd.Series(weights).reindex(result.index, fill_value=0.0)
    np.testing.assert_allclose(result.pandas, result.Joseph, rtol=0, atol=1e-12)
    return result


def reconcile(frame, tables):
    expected = reference.settle(frame, reference.targets(reference.factors(frame)).weight)
    decisions = tables["decisions"].set_index("symbol", verify_integrity=True)
    if (
        not decisions.execution_date.eq(EXECUTION).all()
        or not decisions.trading_date.eq(DECISION).all()
    ):
        raise ValueError("Wrong decision or execution date")
    products = expected.index.str[:-4]
    if set(decisions.index) != set(products):
        raise ValueError("Product selection differs")
    np.testing.assert_allclose(
        decisions.loc[products, "weight"], expected.weight, atol=1e-12, rtol=0
    )
    for key in ("orders", "fills", "positions"):
        rows = tables[key].set_index("symbol", verify_integrity=True)
        if set(rows.index) != set(expected.index) or not rows.trading_date.eq(EXECUTION).all():
            raise ValueError(f"Unexpected contracts or dates in {key}")
        rows = rows.loc[expected.index]
        if key == "positions":
            actual = rows.quantity * rows.direction.map({"LONG": 1, "SHORT": -1})
            np.testing.assert_allclose(rows.margin, expected.margin, atol=1e-7, rtol=0)
        else:
            quantity = rows.fill_quantity if key == "fills" else rows.quantity
            actual = quantity * rows.side.map({"BUY": 1, "SELL": -1})
            if key == "fills":
                np.testing.assert_allclose(rows.fill_price, expected.close, rtol=0, atol=1e-9)
            elif not rows.status.eq("FILLED").all():
                raise ValueError("Expected a full fill for this sample")
        np.testing.assert_array_equal(actual, expected.lots)
    ledger = tables["ledger"]
    pnl = ledger[ledger.entry_type == "SETTLEMENT"].groupby("symbol").amount.sum()
    # The ledger omits a settlement entry when the fill and settlement prices coincide.
    absent = expected.index.difference(pnl.index)
    if (
        len(pnl.index.difference(expected.index))
        or expected.loc[absent, "pnl"].abs().gt(1e-8).any()
    ):
        raise ValueError("Unexpected or missing settlement")
    np.testing.assert_allclose(pnl, expected.loc[pnl.index, "pnl"], rtol=0, atol=1e-7)
    daily = tables["daily"]
    if daily.trading_date.tolist() != [DECISION, EXECUTION]:
        raise ValueError("Wrong account dates")
    for key, values in {
        "equity": [CAPITAL, CAPITAL + expected.pnl.sum()],
        "settlement_pnl": [0, expected.pnl.sum()],
        "account_margin": [0, expected.margin.sum()],
        "fees": [0, 0],
    }.items():
        np.testing.assert_allclose(daily[key], values, atol=1e-7, rtol=0)
    np.testing.assert_allclose(
        ledger.balance_after.iloc[-1], daily.equity.iloc[-1], rtol=0, atol=1e-7
    )
    return expected
