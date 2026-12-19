"""Generate a deterministic, invented fixed-leg demonstration, without fetching prices."""

import argparse
import json
from datetime import timedelta
from pathlib import Path

import pandas as pd
import yaml
from factors import compute_factors


def example():
    config = yaml.safe_load((Path(__file__).parent / "batch.yaml").read_text())
    start = config["start"]
    dates = pd.bdate_range(end=start, periods=253)
    data = {"source": "synthetic", "symbols": [], "trading_calendar": [],
            "futures_bars": [], "contract-day": [], "execution-costs": []}
    daily = []
    pairs = []
    bars = []
    terms = {}
    for i, item in enumerate(config["strategies"]):
        symbol = item["params"]["primary_instrument"]
        code = symbol.split(".")[1]
        variety = code[:-4]
        far = f"SHFE.{variety}2604"
        for j, day in enumerate(dates):
            price = 1000 + (i - 4) * j / 10 + (j % 7)
            bars.extend([(day, symbol, price), (day, far, price + 5 - i)])
            pairs.append((day, variety, symbol, far, None))
        data["symbols"].append(symbol)
        terms[symbol] = {
            "listing_date": "2024-01-01",
            "maturity_date": "2025-06-16",
            "margin_rate": 0.1,
            "multiplier": 10,
        }
        for d in (start - timedelta(days=1), start, config["end"]):
            mark = bars[-4][2] if d < start else price
            daily.append(
                {
                    "trade_date": d,
                    "exchange": "SHFE",
                    "exchange_code": code,
                    "close": mark,
                    "open": mark,
                    "high": mark,
                    "low": mark,
                    "settle": mark,
                    "volume": 10000,
                }
            )
    exposures = compute_factors(
        pd.DataFrame(bars, columns=["date", "contract", "close"]),
        pd.DataFrame(pairs, columns=["date", "variety", "main", "far", "reason"]),
    )
    panel = exposures[exposures.date == pd.Timestamp(start)].copy()
    # basket consumes raw skew; compute_factors stores its negative.
    panel["skew"] = -panel["skew"]
    panel["date"] = panel.date.dt.date
    calendar = {start + timedelta(days=i): i in (-1, 0, 3) for i in range(-1, 4)}
    for d, active in sorted(calendar.items()):
        data["trading_calendar"].append({"day": str(d), "subject": None,
            "timestamp": f"{d}T00:00:00+00:00", "is_trading": active})
    panel_rows = panel.drop(columns=["date"]).to_dict("records")
    for row in daily:
        d = row["trade_date"]
        symbol = "SHFE." + row["exchange_code"]
        product = row["exchange_code"][:-4]
        stamp, known = f"{d}T07:00:00+00:00", f"{d}T01:00:00+00:00"
        spec = terms[symbol]
        data["futures_bars"].append({"day": str(d), "subject": symbol,
            "timestamp": stamp, "start": known, "open": row["open"],
            "high": row["high"], "low": row["low"], "close": row["close"],
            "volume": row["volume"], "extra": {"panel": panel_rows} if d == start else {}})
        data["contract-day"].append({"day": str(d), "subject": product, "product": product,
            "symbol": symbol, "timestamp": stamp, "known_at": known,
            "availability": {"settle": stamp, "margin_rate": known, "multiplier": known},
            **spec, "settle": row["settle"]})
        previous = f"{d - timedelta(days=1)}T07:00:00+00:00"
        data["execution-costs"].append({"day": str(d), "subject": None,
            "timestamp": previous, "symbol": symbol, "trading_date": str(d),
            "known_at": previous, "rate": 0, "fixed_per_lot": 0,
            "multiplier": spec["multiplier"]})
    return data


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    with parser.parse_args().output.open("x") as stream:
        json.dump(example(), stream, allow_nan=False)
