"""Deterministic teaching data. Contract labels illustrate syntax only."""

import hashlib
import json
from datetime import date, datetime, time
from math import cos, sin
from zoneinfo import ZoneInfo

import exchange_calendars as xcals
import pandas as pd

PRODUCTS = [
    "SHFE.rb",
    "SHFE.cu",
    "SHFE.au",
    "SHFE.ag",
    "SHFE.al",
    "SHFE.zn",
    "DCE.i",
    "DCE.m",
    "DCE.y",
    "DCE.p",
    "CZCE.MA",
    "CZCE.TA",
]
DECISION = date(2022, 3, 4)
EXECUTION = date(2022, 3, 7)
CAPITAL = 1_000_000


def contract_day_rows():
    """253 observations through Friday, then one execution session."""
    days = xcals.get_calendar("XSHG").sessions_in_range("2021-02-19", EXECUTION).date
    assert len(days) == 254 and days[-2] == DECISION
    rows = []
    for i, product in enumerate(PRODUCTS):
        for t, day in enumerate(days):
            base = 800 + 75 * i + (i - 5) * t / 7 + 30 * sin(t / 10 + i) + 8 * cos(t / 3 + i)
            for far in (False, True):
                price = round(base * (1 + 0.006 * (i * 5 % 13 - 6) * far), 2)
                rows.append(
                    {
                        "day": day,
                        "product": product,
                        "listing_date": date(2021, 1, 4),
                        "symbol": product + ("2303" if far else "2206"),
                        "maturity_date": date(2023, 3, 15) if far else date(2022, 6, 15),
                        "open": price - 1,
                        "high": price + 4,
                        "low": price - 4,
                        "close": price,
                        "settle": round(price + 0.5 * (i % 7 - 3), 2),
                        "volume": 10000,
                        "amount": price * 100000,
                        "open_interest": 5000 if far else 20000,
                        "multiplier": 10,
                        "margin_rate": 0.10,
                        "known_at": datetime.combine(day, time(17), ZoneInfo("Asia/Shanghai")),
                    }
                )
    for row in rows:
        canonical = json.dumps(row, sort_keys=True, default=str)
        row["source_digest"] = hashlib.sha256(canonical.encode()).hexdigest()
    return pd.DataFrame(rows)


def catalog_rows():
    columns = ["symbol", "product", "listing_date", "maturity_date", "day", "known_at"]
    return contract_day_rows()[columns].copy()


def bars():
    return contract_day_rows()
