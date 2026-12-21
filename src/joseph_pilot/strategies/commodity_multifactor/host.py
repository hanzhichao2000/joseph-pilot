"""Registered commodity research snapshot strategy for a receipt-bound host."""

from datetime import date, datetime
from importlib import import_module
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
    clock = "contract-day"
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
        self.far_rule = far_rule
        self._cached: tuple[datetime, int, Any, dict[str, Any]] | None = None
        self.exclusions: dict[str, str] = {}

    def plan(self, sessions: list[date], warmup_sessions: list[date]) -> None:
        super().plan(sessions, warmup_sessions)
        self.calendar = tuple(warmup_sessions) + tuple(sessions)
        if any(a >= b for a, b in zip(self.calendar, self.calendar[1:])):
            raise ValueError("calendar must be strictly increasing")
        self._cached = None

    def demands(self, start: date, end: date) -> set[CoverageCell]:
        days = set(self.calendar)
        if not days:
            raise ValueError("plan requires an explicit session calendar")
        return {CoverageCell(self.clock, d, None) for d in days} | {
            CoverageCell(capability, d, product)
            for capability in ("contract-day", "contract-catalog")
            for d in days
            for product in self.products
        }

    def decide(self, as_of: datetime, data: Any) -> Any:
        raise ValueError("commodity research uses standard snapshot publication")

    def publish(self, as_of: datetime, view: Any, *, strategy_id: str) -> Any:
        if view.verified_clock != self.clock or as_of.utcoffset() is None:
            raise ValueError("expected a verified offset-aware research clock")
        day = as_of.astimezone(ZoneInfo(self.timezone)).date()
        if day not in self.calendar or self.calendar.index(day) + 1 >= len(self.calendar):
            raise ValueError("next trading session is not verified")
        end = self.calendar.index(day) + 1
        if day.isocalendar()[:2] == self.calendar[end].isocalendar()[:2]:
            self._cached = None
            return None
        window_sessions = self.calendar[max(0, end - 253) : end]
        window_days = set(window_sessions)

        def row_day(row: Any) -> date:
            value = row["day"]
            return date.fromisoformat(value) if isinstance(value, str) else value

        day_rows = [row for row in view.rows("contract-day") if row_day(row) in window_days]
        tick_rows = [row for row in day_rows if row_day(row) == day]
        if not tick_rows or any(
            (
                datetime.fromisoformat(row["known_at"])
                if isinstance(row["known_at"], str)
                else row["known_at"]
            )
            != as_of
            for row in tick_rows
        ):
            raise ValueError("decision time must match the verified session clock")
        catalog_rows: dict[date, list[Any]] = {d: [] for d in window_sessions}
        for row in view.rows("contract-catalog"):
            d = row_day(row)
            if d in catalog_rows:
                catalog_rows[d].append(row)
        if any(not rows for rows in catalog_rows.values()):
            raise ValueError("required catalog data source is missing")
        try:
            constructor = import_module("joseph_dal.market_inputs").build_market_inputs
        except (ImportError, AttributeError) as exc:
            raise ValueError(
                "missing joseph_dal.market_inputs.build_market_inputs; the DAL pin must move"
            ) from exc
        markets, mappings = constructor(window_sessions, self.products, day_rows, catalog_rows)
        if set(mappings) != window_days:
            raise ValueError("required catalog mapping is incomplete")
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
            sources = {}
            for item in decisions:
                market = markets[item.product][item.day]
                sources[item.day.isoformat()] = {
                    "roster": market.roster_digest,
                    "mapping": mappings[item.day].source_digest,
                    "bars": {bar.symbol: bar.source_digest for bar in market.bars},
                }
            details[selector] = {
                "selector": selector,
                "product": decisions[-1].product,
                "rank": 1,
                "rule": "ratio",
                "open_interest_min_days": 15,
                "sessions": [item.day.isoformat() for item in decisions],
                "physical_symbol": raw,
                "raw_symbol": raw,
                "available_after": window.available_after.isoformat(),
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
