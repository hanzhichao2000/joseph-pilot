"""Input validation and notebook helpers, separate from the reference model."""

import json
import os
import runpy
from datetime import date, timedelta
from pathlib import Path

from reference import Bar, Contract, Portfolio


def config():
    # JSON is a YAML 1.2 subset, so the standard library can read this file.
    return json.loads(Path("study.yaml").read_text(encoding="utf-8"))


def synthetic(symbol):
    start = date(2020, 1, 1)
    sessions = [(start + timedelta(days=i)).isoformat() for i in range(80)]
    rows = [
        {
            "date": day,
            "symbol": symbol,
            "open": 100 + i,
            "high": 102 + i,
            "low": 99 + i,
            "close": 101 + i,
        }
        for i, day in enumerate(sessions)
    ]
    return rows, sessions


def load_input(symbol):
    adapter = os.environ.get("TURTLE_INPUT_ADAPTER")
    if not adapter:
        return (*synthetic(symbol), "synthetic")
    # The adapter is trusted local Python. It returns rows and the independently
    # supplied expected session dates; never serialize its data in this lesson.
    module = runpy.run_path(adapter)
    rows, sessions = module["load_bars"]()
    return rows, sessions, "private in-memory"


def run(rows, sessions, settings):
    symbol = settings["symbol"]
    bars = [Bar(**row) for row in rows]
    dates = [bar.date for bar in bars]
    if not dates or dates != sorted(set(dates)) or dates != list(sessions):
        raise ValueError("bars must exactly match the ordered session calendar")
    if any(bar.symbol != symbol for bar in bars):
        raise ValueError("unexpected symbol")
    portfolio = Portfolio(
        {symbol: Contract(**settings["contract"])},
        capital=settings["capital"],
        systems=[(x["entry"], x["exit"], x["profit_check"]) for x in settings["systems"]],
        atr_window=settings["atr_window"],
        warmup=settings["warmup"],
        risk_fraction=settings["risk_fraction"],
        product_limit=settings["product_limit"],
        direction_limit=settings["direction_limit"],
    )
    for bar in bars:
        portfolio.on_bar(bar)
    return portfolio
