import pandas as pd


def select_legs(chain, *, expiry_date, short_strike, long_strike):
    if short_strike <= long_strike:
        raise ValueError("The short put strike must exceed the long put strike")
    puts = chain[(chain["option_type"] == "P") & (chain["expiry_date"] == expiry_date)]
    selected = {}
    for side, strike in (("short", short_strike), ("long", long_strike)):
        matches = puts[puts["strike"] == strike]
        if len(matches) != 1:
            raise ValueError(f"Expected exactly one {side} put contract")
        selected[f"{side}_symbol"] = matches.iloc[0]["symbol"]
        selected[f"{side}_strike"] = strike
    selected["expiry_date"] = expiry_date
    return selected


def spread_summary(legs, *, short_entry, long_entry, multiplier):
    credit = short_entry - long_entry
    width = legs["short_strike"] - legs["long_strike"]
    return {
        "net_credit": credit,
        "spread_width": width,
        "break_even": legs["short_strike"] - credit,
        "max_profit": credit * multiplier,
        "max_loss": (credit - width) * multiplier,
    }


def expiration_pnl(legs, *, short_entry, long_entry, settlement, multiplier):
    short_value = max(legs["short_strike"] - settlement, 0)
    long_value = max(legs["long_strike"] - settlement, 0)
    short_pnl = (short_entry - short_value) * multiplier
    long_pnl = (long_value - long_entry) * multiplier
    return {"short_pnl": short_pnl, "long_pnl": long_pnl, "combined_pnl": short_pnl + long_pnl}


def daily_pnl(legs, bars, *, dates, multiplier, settlement=None):
    """Calculate cumulative P&L; missing official settlement leaves an explicit expiry gap."""
    dates = list(dates)
    relevant = bars[bars["symbol"].isin([legs["short_symbol"], legs["long_symbol"]])]
    if relevant.duplicated(["trade_date", "symbol"]).any():
        raise ValueError("Duplicate option bar for symbol and date")
    if not dates:
        return pd.DataFrame(
            columns=["trade_date", "short_pnl", "long_pnl", "combined_pnl", "valuation_source"]
        )
    prices = relevant.set_index(["trade_date", "symbol"])["settle"]
    short_entry = prices.get((dates[0], legs["short_symbol"]), float("nan"))
    long_entry = prices.get((dates[0], legs["long_symbol"]), float("nan"))
    expiry = legs.get("expiry_date", dates[-1])
    rows = []
    for day in dates:
        if day == expiry and pd.notna(settlement):
            pnl = expiration_pnl(
                legs,
                short_entry=short_entry,
                long_entry=long_entry,
                settlement=settlement,
                multiplier=multiplier,
            )
            source = "official_settlement"
        elif day == expiry and "expiry_date" in legs:
            pnl = dict.fromkeys(["short_pnl", "long_pnl", "combined_pnl"], float("nan"))
            source = "missing_official_settlement"
        else:
            short_value = prices.get((day, legs["short_symbol"]), float("nan"))
            long_value = prices.get((day, legs["long_symbol"]), float("nan"))
            short_pnl = (short_entry - short_value) * multiplier
            long_pnl = (long_value - long_entry) * multiplier
            pnl = {
                "short_pnl": short_pnl,
                "long_pnl": long_pnl,
                "combined_pnl": short_pnl + long_pnl,
            }
            source = "option_settlement"
        rows.append({"trade_date": day, **pnl, "valuation_source": source})
    return pd.DataFrame(rows)
