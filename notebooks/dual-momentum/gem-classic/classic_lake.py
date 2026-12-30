"""Prepare an explicit iFinD Lake request without reading or writing a lake."""

import re


def build_ifind_request(
    sessions,
    roles,
    *,
    market,
    exchange,
    source_family,
    source,
    calendar_root,
    calendar_pin,
    units,
    transform,
    symbol_mapping,
):
    """Build a single-exchange plan request; callers must verify each input."""
    if exchange not in {"NYSE_ARCA", "NASDAQ"}:
        raise ValueError("Expected one of the two configured ETF exchanges")
    values = (market, source_family, source, calendar_root, units, transform, symbol_mapping)
    if any(not isinstance(value, str) or not value.strip() for value in values):
        raise ValueError("Lake identity and layout must be explicitly supplied")
    if not source.startswith("ifind_spot_daily_bars:"):
        raise ValueError("Use the verified iFinD spot provider source identity")
    if not isinstance(calendar_pin, str) or not re.fullmatch(r"[0-9a-f]{64}", calendar_pin):
        raise ValueError("Calendar must have a verified 64-character pin")
    symbols = [roles[key] for key in ("us", "international", "bonds", "hurdle")]
    symbols = [symbol for symbol in symbols if symbol.split(".", 1)[0] == exchange]
    if not symbols or not len(sessions):
        raise ValueError("Empty exchange or session demand")
    cells = [
        {"capability_id": "spot-bar", "day": str(day.date()), "symbol": symbol, "interval": None}
        for day in sessions
        for symbol in symbols
    ]
    return {
        "source_family": source_family,
        "market": market,
        "exchange": exchange,
        "source": source,
        "provider": "ifind_spot_daily_bars",
        "capability": "spot-bar",
        "cells": cells,
        "timezone": "America/New_York",
        "units": units,
        "transform": transform,
        "symbol_mapping": symbol_mapping,
        "dal": {
            "providers": {"lake_trading_calendar": {"root": calendar_root, "pin": calendar_pin}},
            "sources": {
                "spot-bar": ["ifind_spot_daily_bars"],
                "trading-calendar": ["lake_trading_calendar"],
            },
        },
    }
