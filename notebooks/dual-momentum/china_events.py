"""Adapt archived China fund notices to security events. No network access."""

from datetime import date, datetime

import china_history as cn


def security_events(folder):
    """Collect halt, distribution and conversion events."""
    events = {}

    def event_date(value):
        if isinstance(value, datetime):
            return value.date()
        if isinstance(value, date):
            return value
        return date.fromisoformat(value)

    def merge(day, symbol, fields):
        key = (event_date(day), symbol)
        event = events.setdefault(key, {})
        for field, value in fields.items():
            if field in event and event[field] != value:
                raise ValueError(f"Conflicting {field} for {symbol} on {key[0]}.")
            event[field] = value

    for symbol, days in cn.HALTS.items():
        for day in days:
            merge(day, symbol, {"tradable": False})
    for symbol, record, ex, amount, pay in cn.distributions(folder):
        merge(ex, symbol, {"dividend": float(amount), "payment": event_date(pay).isoformat()})
    for (day, symbol), ratio in cn.CONVERSIONS.items():
        merge(day, symbol, {"split": float(ratio), "round_up": day.startswith("2022")})
    return events
