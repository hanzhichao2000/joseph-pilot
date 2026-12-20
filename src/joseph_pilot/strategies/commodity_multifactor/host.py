"""Registered commodity research snapshot strategy for a receipt-bound host."""

from datetime import date, datetime, time
from typing import Any
from zoneinfo import ZoneInfo

from joseph_alpha.strategy import WeightStrategy
from joseph_dal.coverage import CoverageCell

from . import research_snapshot


class CommodityResearch(WeightStrategy):  # type: ignore[misc]
    """Publish cross-sectional intents; the host owns allocation and execution."""

    name = "commodity_research"
    products: tuple[str, ...] = ("placeholder",)
    timezone = "Asia/Shanghai"
    clock = "research-decision-clock"
    decision_timing = "next_close"
    planning = "calendar"
    lookback_sessions = 252
    warmup_sessions = 252
    session_admission = False

    def __init__(
        self,
        products: list[str],
        far_rule: str = "strict",
    ) -> None:
        super().__init__()
        if len(products) < 10 or len(set(products)) != len(products):
            raise ValueError("expected at least ten unique products")
        if far_rule not in ("strict", "liquid"):
            raise ValueError("expected a research far rule")
        self.products = tuple(products)
        self.primary_instrument = self.products[0] + "%1"
        self.additional_instruments = tuple(p + "%1" for p in self.products[1:])
        self.coverage: frozenset[tuple[date, str]] | None = None
        self.decode: Any = None
        self.symbol_maps: Any = None
        self.far_rule = far_rule
        self._cached: tuple[datetime, int, Any, dict[str, Any]] | None = None
        self.exclusions: dict[str, str] = {}

    def bind_research_inputs(self, *, coverage: Any, decoder: Any, symbol_maps: Any) -> None:
        """Bind the already admitted provider inputs, never arbitrary YAML imports."""
        scope = frozenset(coverage)
        if not callable(decoder) or any(
            type(d) is not date or p not in self.products for d, p in scope
        ):
            raise ValueError("invalid admitted research coverage or decoder")
        if not all(
            key in symbol_maps for key in ("raw_to_canonical", "canonical_to_raw", "evidence")
        ):
            raise ValueError("missing admitted symbol mapping")
        self.coverage = scope
        self.decode = decoder
        self.symbol_maps = symbol_maps

    def plan(self, sessions: list[date], warmup_sessions: list[date]) -> None:
        super().plan(sessions, warmup_sessions)
        self.calendar = tuple(warmup_sessions) + tuple(sessions)
        if any(a >= b for a, b in zip(self.calendar, self.calendar[1:])):
            raise ValueError("calendar must be strictly increasing")
        self._cached = None

    def demands(self, start: date, end: date) -> set[CoverageCell]:
        days = set(self.calendar)
        if self.coverage is None:
            raise ValueError("research inputs have not been admitted")
        if not days:
            raise ValueError("plan requires an explicit session calendar")
        return {CoverageCell(self.clock, d, None) for d in days} | {
            CoverageCell("research-futures-day", d, p) for d, p in self.coverage if d in days
        }

    def decide(self, as_of: datetime, data: Any) -> Any:
        raise ValueError("commodity research uses standard snapshot publication")

    def publish(self, as_of: datetime, view: Any, *, strategy_id: str) -> Any:
        if self.coverage is None or self.symbol_maps is None:
            raise ValueError("research inputs have not been admitted")
        if view.verified_clock != self.clock or as_of.utcoffset() is None:
            raise ValueError("expected a verified offset-aware research clock")
        day = as_of.astimezone(ZoneInfo(self.timezone)).date()
        if as_of.astimezone(ZoneInfo(self.timezone)).time() != time(18):
            raise ValueError("research decision clock must be 18:00 Shanghai")
        rows = [row for row in view.rows(self.clock) if row["day"] == day.isoformat()]
        if len(rows) != 1 or rows[0]["is_decision_day"] is None:
            raise ValueError("decision day is unknown")
        if not rows[0]["is_decision_day"]:
            self._cached = None
            return None
        next_day = date.fromisoformat(rows[0]["next_trading_day"])
        if day not in self.calendar or self.calendar.index(day) + 1 >= len(self.calendar):
            raise ValueError("next trading session is not verified")
        if self.calendar[self.calendar.index(day) + 1] != next_day:
            raise ValueError("research clock and trading calendar disagree")
        if day.isocalendar()[:2] == next_day.isocalendar()[:2]:
            raise ValueError("research clock does not mark a completed week")
        markets: dict[str, dict[date, Any]] = {p: {} for p in self.products}
        mappings: dict[date, Any] = {}
        raw_rows: dict[tuple[date, str], Any] = {}
        seen: set[tuple[date, str]] = set()
        end = self.calendar.index(day) + 1
        window_days = set(self.calendar[max(0, end - 253) : end])
        for row in view.rows("research-futures-day"):
            row_day = date.fromisoformat(row["day"])
            if row_day not in window_days:
                continue
            market, mapping = self.decode(row["market_day"])
            if market.product not in markets or (market.day, market.product) not in self.coverage:
                raise ValueError("undeclared research observation")
            if market.day in markets[market.product]:
                raise ValueError("duplicate research observation")
            if market.day in mappings and mappings[market.day] != mapping:
                raise ValueError("conflicting product mappings")
            markets[market.product][market.day] = market
            seen.add((market.day, market.product))
            raw_rows[(market.day, market.product)] = row["market_day"]
            mappings[market.day] = mapping
        if not mappings or day not in mappings:
            raise ValueError("required research data source is missing")
        if seen != {(d, p) for d, p in self.coverage if d in window_days}:
            raise ValueError("admitted research data is incomplete")
        snapshot, evidence, self.exclusions = research_snapshot(
            calendar=self.calendar,
            as_of=as_of,
            markets=markets,
            contract_products=mappings,
            products=self.products,
            far_rule=self.far_rule,
            strategy_id=strategy_id,
        )
        details = {}
        for selector, (window, _far) in evidence.items():
            decisions = window.window.decisions
            raw = window.physical_bar.symbol
            canonical = self.symbol_maps["raw_to_canonical"].get(raw)
            if not canonical or self.symbol_maps["canonical_to_raw"].get(canonical) != raw:
                raise ValueError("missing authoritative physical symbol mapping")
            sources = {}
            for item in decisions:
                source = raw_rows[(item.day, item.product)]
                sources[item.day.isoformat()] = {
                    "roster": source["roster_digest"],
                    "mapping": source["mapping"]["source_digest"],
                    "bars": {bar["symbol"]: bar["source_digest"] for bar in source["bars"]},
                }
            details[selector] = {
                "selector": selector,
                "product": decisions[-1].product,
                "rank": 1,
                "rule": "ratio",
                "open_interest_min_days": 15,
                "sessions": [item.day.isoformat() for item in decisions],
                "physical_symbol": canonical,
                "raw_symbol": raw,
                "available_after": window.available_after.isoformat(),
                "listing_source_sha256": self.symbol_maps["evidence"][raw]["listing_source_sha256"],
                "sources": sources,
            }
        self._cached = (as_of, id(getattr(view, "view", view)), snapshot, details)
        return snapshot

    def selection_evidence(self, as_of: datetime, view: Any) -> dict[str, Any]:
        if self._cached is None or self._cached[:2] != (
            as_of,
            id(getattr(view, "view", view)),
        ):
            raise ValueError("selection evidence requires the same published decision")
        return self._cached[3]


STRATEGIES = {"CommodityResearch": CommodityResearch}
