"""Deterministic teaching data. Contract labels illustrate syntax only."""

from datetime import date
from math import cos, sin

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


def bars():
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
                        "listed": date(2021, 1, 4),
                        "symbol": product + ("2303" if far else "2206"),
                        "expiry": date(2023, 3, 15) if far else date(2022, 6, 15),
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
                    }
                )
    return pd.DataFrame(rows)
