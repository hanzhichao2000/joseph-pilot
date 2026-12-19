"""China ETF dual momentum weights on the admitted daily view."""

import os
from datetime import date
from math import isfinite
from statistics import stdev
from typing import ClassVar

from china_events import security_events
from joseph_dal import CoverageCell
from symbol_admission import validate_universe
from symbol_identity import CHINA_POOL


class _Strategy:
    listings: ClassVar[dict[str, date]] = {"SSE.512100": date(2016, 11, 4)}
    hold_between_reviews = True
    clock = "daily_bars"
    target_kind = "weights"
    timezone = "Asia/Shanghai"
    planning = "calendar"
    decision_timing = "next_close"
    session_admission = False

    def __init__(self, primary_instrument, additional_instruments):
        self.symbols = (primary_instrument, *additional_instruments)
        validate_universe(self.symbols, pool=CHINA_POOL)
        self.primary_instrument = primary_instrument
        self.security_events = security_events(os.environ["ETF_EVENTS"])

    def plan(self, sessions, warmup):
        self.days = [*warmup, *sessions]
        if hasattr(self, "interval"):
            self.reviews = set(sessions[:: self.interval])
        self.units = {}

    def demands(self, start, end):
        return [
            CoverageCell("daily_bars", d, s)
            for d in self.days
            for s in self.symbols
            if d >= self.listings.get(s, date.min)
            and self.security_events.get((d, s), {}).get("tradable", True)
        ]

    @staticmethod
    def price(panel, symbol, day, message):
        value = panel[symbol, day.isoformat()]
        if not isfinite(value) or value <= 0:
            raise ValueError(message)
        return value

    def needs_review(self, day):
        return day in self.reviews

    def decide(self, as_of, view):
        now = as_of.date()
        panel = {
            (r["symbol"], r["day"]): r["adj_close"] for r in view.rows("daily_bars")
        }
        first = self.days[self.days.index(now) - self.lookback_sessions]
        self.eligible = [s for s in self.symbols if (s, first.isoformat()) in panel]
        return list(self.allocate(now, panel).items())


class TopK(_Strategy):
    def __init__(
        self,
        primary_instrument,
        additional_instruments,
        lookback=180,
        interval=5,
        k=1,
        threshold=0.0,
        risk_lookback=None,
    ):
        super().__init__(primary_instrument, additional_instruments)
        if not all(
            type(n) is int and n > 0 for n in (lookback, interval, k)
        ) or k > len(self.symbols):
            raise ValueError("Invalid momentum settings")
        try:
            valid_threshold = not isinstance(threshold, bool) and isfinite(threshold)
        except (TypeError, ValueError, OverflowError):
            valid_threshold = False
        if not valid_threshold:
            raise ValueError("Invalid threshold")
        if risk_lookback is not None and not (
            type(risk_lookback) is int and 2 <= risk_lookback <= lookback
        ):
            raise ValueError("Invalid risk lookback")
        self.warmup_sessions = self.lookback_sessions = lookback
        self.interval, self.k = interval, k
        self.threshold, self.risk_lookback = threshold, risk_lookback

    def allocate(self, now, panel):
        idx = self.days.index(now)
        then = self.days[idx - self.lookback_sessions]
        scores = []
        for s in self.eligible:
            current = self.price(panel, s, now, "Invalid adjusted price")
            previous = self.price(panel, s, then, "Invalid adjusted price")
            score = current / previous - 1
            if score > self.threshold:
                scores.append((s, score))
        picks = [s for s, _ in sorted(scores, key=lambda item: -item[1])[: self.k]]
        if not picks:
            return {}
        if self.risk_lookback is None:
            return dict.fromkeys(picks, 1 / len(picks))
        vols = {}
        for s in picks:
            levels = [
                self.price(panel, s, d, "Invalid adjusted price")
                for d in self.days[idx - self.risk_lookback : idx + 1]
            ]
            vol = stdev(levels[i] / levels[i - 1] - 1 for i in range(1, len(levels)))
            if not isfinite(vol) or vol <= 0:
                raise ValueError("Invalid volatility")
            vols[s] = vol
        raw = {s: min(vols.values()) / vol for s, vol in vols.items()}
        total = sum(raw.values())
        return {s: value / total for s, value in raw.items()}


class EqualWeight(_Strategy):
    def __init__(
        self, primary_instrument, additional_instruments, lookback=180, interval=5
    ):
        super().__init__(primary_instrument, additional_instruments)
        if not all(type(n) is int and n > 0 for n in (lookback, interval)):
            raise ValueError("Invalid settings")
        self.warmup_sessions = self.lookback_sessions = lookback
        self.interval = interval

    def allocate(self, now, panel):
        return dict.fromkeys(self.eligible, 1 / len(self.eligible))


class BuyAndHold(EqualWeight):
    def __init__(self, holding, **kwargs):
        super().__init__(**kwargs)
        if holding not in self.symbols:
            raise ValueError("unknown holding")
        self.holding = holding

    def allocate(self, now, panel):
        return {self.holding: 1.0} if self.holding in self.eligible else {}


STRATEGIES = {"TopK": TopK, "EqualWeight": EqualWeight, "BuyAndHold": BuyAndHold}
