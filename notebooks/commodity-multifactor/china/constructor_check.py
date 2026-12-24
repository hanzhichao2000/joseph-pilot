"""Compare native market construction with the independent pandas selection."""

import commodity_reference as reference
from checks import inputs, windows
from commodity_sample import DECISION, PRODUCTS, contract_day_rows


def main():
    frame = contract_day_rows()
    evidence = windows(inputs(frame))
    near, far = reference.fixture_pairs(frame)
    expected_factors = reference.factors(frame)
    for product in PRODUCTS:
        window, leg = evidence[product + "%1"]
        selected = near[near["product"] == product].sort_values("day")
        expected_symbol = selected.iloc[-1].symbol
        assert window.physical_bar.symbol == expected_symbol, f"{product}: near contract"
        assert [row[3] for row in window.window.values] == selected.close.tolist(), (
            f"{product}: closes"
        )
        other = far[(far["product"] == product) & (far.day == DECISION)].iloc[0]
        assert leg is not None and leg.symbol == other.symbol == product + "2303", (
            f"{product}: far symbol"
        )
        assert leg.close == other.close, f"{product}: far close"
        assert expected_symbol in expected_factors.index, f"{product}: pandas selection"
    print("12 products: near contract, raw closes and far leg match pandas")


if __name__ == "__main__":
    main()
