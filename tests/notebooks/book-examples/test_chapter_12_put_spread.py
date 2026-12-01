import importlib.util
from datetime import date
from pathlib import Path

import pandas as pd
import pytest

MODULE = Path(
    "notebooks/book-examples/natenberg-option-volatility-and-pricing/"
    "chapter-12-put-spread/put_spread.py"
)
ENTRY = date(2024, 1, 2)
DAY_2 = date(2024, 1, 3)
EXPIRY = date(2024, 1, 4)


@pytest.fixture
def spread():
    assert MODULE.is_file(), f"Missing strategy module: {MODULE}"
    spec = importlib.util.spec_from_file_location("chapter_12_put_spread", MODULE)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def chain():
    return pd.DataFrame(
        [
            {"symbol": "P90", "option_type": "P", "strike": 90, "expiry_date": EXPIRY},
            {"symbol": "P100", "option_type": "P", "strike": 100, "expiry_date": EXPIRY},
            {"symbol": "P110", "option_type": "P", "strike": 110, "expiry_date": EXPIRY},
            {"symbol": "C100", "option_type": "C", "strike": 100, "expiry_date": EXPIRY},
        ]
    )


@pytest.fixture
def legs():
    return {"short_symbol": "P100", "short_strike": 100, "long_symbol": "P90", "long_strike": 90}


@pytest.fixture
def bars():
    return pd.DataFrame(
        [
            {"trade_date": ENTRY, "symbol": "P100", "settle": 8.0},
            {"trade_date": ENTRY, "symbol": "P90", "settle": 3.0},
            {"trade_date": DAY_2, "symbol": "P100", "settle": 12.0},
            {"trade_date": DAY_2, "symbol": "P90", "settle": 5.0},
        ]
    )


def test_select_legs_uses_entry_chain_and_same_expiry(spread, chain):
    selected = spread.select_legs(chain, expiry_date=EXPIRY, short_strike=100, long_strike=90)
    assert selected["short_symbol"] == "P100"
    assert selected["long_symbol"] == "P90"
    assert selected["short_strike"] == 100
    assert selected["long_strike"] == 90


def test_select_legs_rejects_missing_or_duplicate_entry_contract(spread, chain):
    with pytest.raises(ValueError):
        spread.select_legs(
            chain[chain.symbol != "P90"], expiry_date=EXPIRY, short_strike=100, long_strike=90
        )
    duplicate = pd.concat([chain, chain[chain.symbol == "P90"]], ignore_index=True)
    with pytest.raises(ValueError):
        spread.select_legs(duplicate, expiry_date=EXPIRY, short_strike=100, long_strike=90)


def test_select_legs_rejects_inverted_strikes(spread, chain):
    with pytest.raises(ValueError):
        spread.select_legs(chain, expiry_date=EXPIRY, short_strike=90, long_strike=100)


def test_daily_pnl_preserves_gap_without_reselecting(spread, legs, bars):
    incomplete = bars[~((bars.trade_date == DAY_2) & (bars.symbol == "P90"))]
    result = spread.daily_pnl(legs, incomplete, dates=[ENTRY, DAY_2], multiplier=100)
    assert result.trade_date.tolist() == [ENTRY, DAY_2]
    assert result.loc[0, "combined_pnl"] == pytest.approx(0)
    assert result.loc[1, "short_pnl"] == pytest.approx(-400)
    assert pd.isna(result.loc[1, "long_pnl"])
    assert pd.isna(result.loc[1, "combined_pnl"])


def test_daily_pnl_rejects_duplicate_symbol_date(spread, legs, bars):
    duplicate = pd.concat([bars, bars.iloc[[0]]], ignore_index=True)
    with pytest.raises(ValueError):
        spread.daily_pnl(legs, duplicate, dates=[ENTRY, DAY_2], multiplier=100)


def test_daily_pnl_matches_hand_calculation(spread, legs, bars):
    result = spread.daily_pnl(legs, bars, dates=[ENTRY, DAY_2], multiplier=100)
    assert result.loc[1, "short_pnl"] == pytest.approx(-400)
    assert result.loc[1, "long_pnl"] == pytest.approx(200)
    assert result.loc[1, "combined_pnl"] == pytest.approx(-200)


@pytest.mark.parametrize(
    ("settlement", "short_pnl", "long_pnl", "combined_pnl"),
    [
        (80, -1200, 700, -500),
        (90, -200, -300, -500),
        (95, 300, -300, 0),
        (100, 800, -300, 500),
        (110, 800, -300, 500),
    ],
)
def test_expiration_uses_official_settlement_and_leg_intrinsic_values(
    spread, legs, settlement, short_pnl, long_pnl, combined_pnl
):
    result = spread.expiration_pnl(
        legs, short_entry=8.0, long_entry=3.0, settlement=settlement, multiplier=100
    )
    assert result["short_pnl"] == pytest.approx(short_pnl)
    assert result["long_pnl"] == pytest.approx(long_pnl)
    assert result["combined_pnl"] == pytest.approx(combined_pnl)


def test_official_settlement_supplies_expiry_value_without_option_bars(spread, legs, bars):
    result = spread.daily_pnl(
        legs, bars, dates=[ENTRY, DAY_2, EXPIRY], multiplier=100, settlement=95
    )
    assert result.trade_date.tolist() == [ENTRY, DAY_2, EXPIRY]
    assert result.loc[2, "short_pnl"] == pytest.approx(300)
    assert result.loc[2, "long_pnl"] == pytest.approx(-300)
    assert result.loc[2, "combined_pnl"] == pytest.approx(0)
    assert result.loc[2, "valuation_source"] == "official_settlement"


@pytest.mark.parametrize("settlement", [None, float("nan"), pd.NA])
def test_missing_official_settlement_keeps_expiry_gap(spread, legs, bars, settlement):
    expiry_bars = pd.DataFrame(
        [
            {"trade_date": EXPIRY, "symbol": "P100", "settle": 50.0},
            {"trade_date": EXPIRY, "symbol": "P90", "settle": 40.0},
        ]
    )
    result = spread.daily_pnl(
        {**legs, "expiry_date": EXPIRY},
        pd.concat([bars, expiry_bars], ignore_index=True),
        dates=[ENTRY, DAY_2, EXPIRY],
        multiplier=100,
        settlement=settlement,
    )
    assert result.loc[1, "combined_pnl"] == pytest.approx(-200)
    assert result.loc[2, ["short_pnl", "long_pnl", "combined_pnl"]].isna().all()
    assert result.loc[2, "valuation_source"] != "official_settlement"


@pytest.mark.parametrize("settlement", [None, float("nan"), pd.NA])
def test_missing_settlement_without_expiry_retains_option_marks(spread, legs, bars, settlement):
    result = spread.daily_pnl(
        legs, bars, dates=[ENTRY, DAY_2], multiplier=100, settlement=settlement
    )
    assert result.loc[1, "combined_pnl"] == pytest.approx(-200)
    assert result.loc[1, "valuation_source"] == "option_settlement"


def test_spread_summary_matches_hand_calculation(spread, legs):
    result = spread.spread_summary(legs, short_entry=8.0, long_entry=3.0, multiplier=100)
    assert result["net_credit"] == pytest.approx(5)
    assert result["spread_width"] == pytest.approx(10)
    assert result["break_even"] == pytest.approx(95)
    assert result["max_profit"] == pytest.approx(500)
    assert result["max_loss"] == pytest.approx(-500)


def test_selected_legs_ignore_other_contracts_on_later_dates(spread, chain, bars):
    selected = spread.select_legs(chain, expiry_date=EXPIRY, short_strike=100, long_strike=90)
    other_contract = pd.DataFrame([{"trade_date": DAY_2, "symbol": "P110", "settle": 50.0}])
    result = spread.daily_pnl(
        selected,
        pd.concat([bars, other_contract], ignore_index=True),
        dates=[ENTRY, DAY_2],
        multiplier=100,
    )
    assert result.loc[1, "short_pnl"] == pytest.approx(-400)
    assert result.loc[1, "long_pnl"] == pytest.approx(200)
    assert result.loc[1, "combined_pnl"] == pytest.approx(-200)


def test_missing_entry_price_remains_missing_even_when_later_price_exists(spread, legs, bars):
    missing_entry = bars[~((bars.trade_date == ENTRY) & (bars.symbol == "P90"))]
    result = spread.daily_pnl(legs, missing_entry, dates=[ENTRY, DAY_2], multiplier=100)
    assert result.short_pnl.tolist() == pytest.approx([0, -400])
    assert result.long_pnl.isna().all()
    assert result.combined_pnl.isna().all()


def test_official_settlement_overrides_expiry_option_prices_only_on_expiry(spread, chain, bars):
    selected = spread.select_legs(chain, expiry_date=EXPIRY, short_strike=100, long_strike=90)
    expiry_bars = pd.DataFrame(
        [
            {"trade_date": EXPIRY, "symbol": "P100", "settle": 50.0},
            {"trade_date": EXPIRY, "symbol": "P90", "settle": 40.0},
        ]
    )
    result = spread.daily_pnl(
        selected,
        pd.concat([bars, expiry_bars], ignore_index=True),
        dates=[ENTRY, DAY_2, EXPIRY],
        multiplier=100,
        settlement=95,
    )
    assert result.valuation_source.tolist() == [
        "option_settlement",
        "option_settlement",
        "official_settlement",
    ]
    assert result.short_pnl.tolist() == pytest.approx([0, -400, 300])
    assert result.long_pnl.tolist() == pytest.approx([0, 200, -300])
    assert result.combined_pnl.tolist() == pytest.approx([0, -200, 0])


def test_zero_entry_premiums_are_valid_prices(spread, chain):
    selected = spread.select_legs(chain, expiry_date=EXPIRY, short_strike=100, long_strike=90)
    zero_bars = pd.DataFrame(
        [
            {"trade_date": ENTRY, "symbol": "P100", "settle": 0.0},
            {"trade_date": ENTRY, "symbol": "P90", "settle": 0.0},
            {"trade_date": DAY_2, "symbol": "P100", "settle": 2.0},
            {"trade_date": DAY_2, "symbol": "P90", "settle": 1.0},
        ]
    )
    result = spread.daily_pnl(
        selected, zero_bars, dates=[ENTRY, DAY_2, EXPIRY], multiplier=100, settlement=95
    )
    assert result.short_pnl.tolist() == pytest.approx([0, -200, -500])
    assert result.long_pnl.tolist() == pytest.approx([0, 100, 0])
    assert result.combined_pnl.tolist() == pytest.approx([0, -100, -500])
    summary = spread.spread_summary(selected, short_entry=0, long_entry=0, multiplier=100)
    assert summary["net_credit"] == 0
    assert summary["break_even"] == 100
    assert summary["max_profit"] == 0
    assert summary["max_loss"] == -1000
