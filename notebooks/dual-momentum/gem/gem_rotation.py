"""Monthly GEM and benchmark weights on Joseph Batch's admitted daily bars."""

from math import isfinite

from joseph_dal import CoverageCell
from symbol_admission import validate_universe
from symbol_identity import GEM_POOL


class _Monthly:
    hold_between_reviews = True
    clock = "daily_bars"
    target_kind = "weights"
    timezone = "America/New_York"
    planning = "calendar"
    decision_timing = "next_close"
    session_admission = False
    warmup_sessions = 252
    lookback_sessions = 270

    def __init__(self, primary_instrument, additional_instruments):
        self.symbols = (primary_instrument, *additional_instruments)
        self.primary_instrument = primary_instrument
        validate_universe(self.symbols, pool=GEM_POOL, complete=True)
        if self.symbols != ("NYSE_ARCA.SPY", "NASDAQ.ACWX", "NYSE_ARCA.AGG", "NYSE_ARCA.BIL"):
            raise ValueError("GEM requires US, international, bonds, hurdle in that order")

    def plan(self, sessions, warmup):
        self.days = [*warmup, *sessions]
        self.reviews = {day for i, day in enumerate(sessions)
                        if i + 1 == len(sessions) or sessions[i + 1].month != day.month}

    def demands(self, start, end):
        return [CoverageCell("daily_bars", d, s) for d in self.days for s in self.symbols]

    def needs_review(self, day):
        return day in self.reviews

    def decide(self, as_of, view):
        day = as_of.date()
        rows = {(r["symbol"], r["day"]): r["adj_close"] for r in view.rows("daily_bars")}
        return list(self.allocate(day, rows).items())

    @staticmethod
    def price(rows, symbol, day):
        price = rows[symbol, day.isoformat()]
        if not isfinite(price) or price <= 0:
            raise ValueError("Invalid adjusted close")
        return price


class GEM(_Monthly):
    def allocate(self, day, rows):
        previous = [d for d in self.days if d.year * 12 + d.month == day.year * 12 + day.month - 12]
        if not previous:
            raise ValueError("Missing 12-month lookback")
        then = previous[-1]
        scores = {s: self.price(rows, s, day) / self.price(rows, s, then) - 1 for s in self.symbols}
        us, international, bonds, hurdle = self.symbols
        choice = (us if scores[us] >= scores[international] else international) if scores[us] > scores[hurdle] else bonds
        return {choice: 1.0}


class EqualWeight(_Monthly):
    def allocate(self, day, rows):
        return dict.fromkeys(self.symbols[:3], 1 / 3)


class BuyAndHold(_Monthly):
    def __init__(self, holding, **kwargs):
        super().__init__(**kwargs)
        if holding not in self.symbols[:3]:
            raise ValueError("Invalid holding")
        self.holding = holding

    def allocate(self, day, rows):
        return {self.holding: 1.0}


STRATEGIES = {"GEM": GEM, "EqualWeight": EqualWeight, "BuyAndHold": BuyAndHold}
