"""Explicit calendars, mappings and excluded sessions for DAL reads."""

import china_history as cn
import exchange_calendars as xc
import gem_history as us
import pandas as pd
from symbol_identity import GEM_CLASSIC_POOL, native


def china_request():
    days = set(xc.get_calendar("XSHG", start=cn.START, end=cn.END).sessions.date)
    excluded = {
        (symbol, pd.Timestamp(d).date()) for symbol, dates in cn.HALTS.items() for d in dates
    }
    excluded.update(("SSE.512100", d) for d in days if d < cn.LISTING.date())
    return days, excluded


def gem_request(sessions, pool=GEM_CLASSIC_POOL):
    from joseph_dal_tiingo import InstrumentMapping

    days = set(sessions.date)
    symbols = [InstrumentMapping(symbol, native(symbol), min(days), max(days)) for symbol in pool]
    return days, symbols


def gem_panel(rows, sessions, pool=GEM_CLASSIC_POOL):
    frame = pd.DataFrame(rows).rename(columns={"adj_close": "total"})
    actions = pd.DataFrame(frame.pop("extra").tolist())
    prices = {name: part for name, part in frame.join(actions).groupby("symbol")}
    return us.panel(prices, prices, sessions, pool=pool)
