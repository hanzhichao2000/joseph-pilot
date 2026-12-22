"""Compare native market construction with the independent pandas selection."""

import commodity_reference as reference
from commodity_sample import DECISION, PRODUCTS, catalog_rows, contract_day_rows
from joseph_dal.market_inputs import build_market_inputs
from joseph_dal.ranked_futures import far_leg, point_in_time_window


def main():
    frame = contract_day_rows()
    catalog = catalog_rows()
    sessions = sorted(day for day in frame.day.unique() if day <= DECISION)
    catalog_by_day = {day: group.to_dict("records") for day, group in catalog.groupby("day")}
    markets, mappings = build_market_inputs(
        sessions, PRODUCTS, frame.to_dict("records"), catalog_by_day
    )
    history = frame.loc[frame.day <= DECISION].sort_values(
        ["day", "product", "open_interest", "symbol"], ascending=[True, True, False, True]
    )
    pairs = history.groupby(["day", "product"])
    near, far = pairs.head(1), pairs.tail(1)
    expected_factors = reference.factors(frame)
    for product in PRODUCTS:
        window = point_in_time_window(
            sessions,
            markets[product],
            rank=1,
            rule="ratio",
            contract_products=mappings,
            open_interest_min_days=15,
        )
        selected = near[near["product"] == product].sort_values("day")
        expected_symbol = selected.iloc[-1].symbol
        assert window.physical_bar.symbol == expected_symbol, f"{product}: near contract"
        assert [row[3] for row in window.window.values] == selected.close.tolist(), (
            f"{product}: closes"
        )
        other = far[(far["product"] == product) & (far.day == DECISION)].iloc[0]
        leg = far_leg(
            window.window.decisions[-1], target_days=365, tolerance_days=90, min_gap_days=60
        )
        assert leg is not None and leg.symbol == other.symbol == product + "2303", (
            f"{product}: far symbol"
        )
        assert leg.close == other.close, f"{product}: far close"
        assert expected_symbol in expected_factors.index, f"{product}: pandas selection"
    print("12 products: near contract, raw closes and far leg match pandas")


if __name__ == "__main__":
    main()
