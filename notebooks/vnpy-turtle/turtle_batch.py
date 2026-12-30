"""An offline scenario for the dual Turtle systems."""

from contextvars import ContextVar
from datetime import UTC, date, datetime, time
from types import SimpleNamespace

from joseph_dal import CapabilityDeclaration, CoverageCell
from joseph_dal.row_provider import RowFetchResult, RowProviderSpec
from joseph_dal.schemas import (
    AMOUNT_ESTIMATOR_ID,
    AMOUNT_ESTIMATOR_INPUTS,
    AMOUNT_ESTIMATOR_VERSION,
    default_registry,
)
from lesson import config
from reference import Bar, Contract, Portfolio
from turtle_scenario import MODE, PRODUCT, SYMBOL, ZONE, observed, replay_days, venue
from turtle_scenario import TERMS as assumptions

DAILY = "future-bar"
CAT = "future-contract-catalog"
CAL = "trading-calendar"
TERMS = "execution-terms"


def provider(cap):
    schema = default_registry().for_capability(cap)

    def key(row):
        return CoverageCell(cap, date.fromisoformat(str(row["day"])), row.get("subject"))

    def fetch(cells):
        settings = config()
        price = venue()
        contract = settings["contract"]
        margin = assumptions["margin"]
        rate = contract["variable"]
        volume = assumptions["volume"]
        rows = []
        complete = {}
        for c in sorted(cells, key=lambda x: x.day):
            day = c.day
            iso = day.isoformat()
            at = datetime.combine(day, time(15 if cap == DAILY else 8), ZONE).astimezone(UTC)
            if cap in (CAT, TERMS):
                at = datetime.combine(
                    date.fromisoformat(assumptions["listing"]), time(8), ZONE
                ).astimezone(UTC)
            if cap == CAL:
                rows.append(
                    {
                        "day": iso,
                        "symbol": None,
                        "is_trading": iso in price,
                        "known_at": at,
                    }
                )
                continue
            if cap == DAILY:
                bar = price[iso]
                row = {k: float(bar[k]) for k in ("open", "high", "low", "close")}
                row.update(
                    product=PRODUCT,
                    settle=row["close"],
                    volume=float(volume),
                    open_interest=float(assumptions["open_interest"]),
                    amount=(row["high"] + row["low"] + row["close"])
                    / 3
                    * contract["size"]
                    * volume,
                    amount_basis="estimated",
                    amount_exact=False,
                    amount_estimator=AMOUNT_ESTIMATOR_ID,
                    amount_estimator_version=AMOUNT_ESTIMATOR_VERSION,
                    amount_derived_from=list(AMOUNT_ESTIMATOR_INPUTS),
                )
            elif cap == CAT:
                row = {
                    "product": PRODUCT,
                    "listing_date": date.fromisoformat(assumptions["listing"]),
                    "maturity_date": date.fromisoformat(assumptions["maturity"]),
                    "multiplier": float(contract["size"]),
                    "tick_size": contract["tick"],
                }
                complete[c] = at
            else:
                row = dict.fromkeys(schema.fields, 0.0)
                row.update(
                    effective_from=day,
                    effective_to=day,
                    rate=rate,
                    close_rate=rate,
                    close_today_rate=rate,
                    margin_rate_long=margin,
                    margin_rate_short=margin,
                    hedge_margin_rate_long=margin,
                    hedge_margin_rate_short=margin,
                )
            row.update(
                day=iso,
                symbol=SYMBOL,
                subject=c.symbol,
                known_at=at,
                timestamp=at,
                field_known_at=dict.fromkeys([*row, "symbol"], at),
            )
            rows.append(row)
        return RowFetchResult(rows, completeness=complete)

    return RowProviderSpec(
        provider_id="demo-" + cap,
        capability_id=cap,
        fields=schema.fields,
        pit_fields=schema.pit_fields,
        cell_key=key,
        fetch=fetch,
    )


class LakeDaily:
    """Admit the original day and field clocks. Never allow a file transport."""

    provider_id = "lesson_daily"
    memory_batch = True
    cache_default = False
    replay_policy = "idempotent_refetch"
    transports = ("live",)
    availability = "assumed_1700_shanghai_not_observed"
    declaration = CapabilityDeclaration(
        capability_id=DAILY,
        source=provider_id,
        schema_version=default_registry().for_capability(DAILY).schema_version,
        history_mode="by_date",
    )
    capabilities = (declaration,)

    def memory_sources(self, capability, settings):
        if MODE != "lake_close" or capability != DAILY or settings:
            raise ValueError("expected private daily observations")
        return self

    def rows(self, demand):
        prices = venue()
        for c in demand:
            if c.symbol != SYMBOL:
                raise ValueError("unexpected contract")
            row = dict(prices[c.day.isoformat()])
            day = row.pop("date")
            if row["symbol"] != SYMBOL.split(".")[1] or day != c.day.isoformat():
                raise ValueError("wrong source identity")
            row.update(day=day, symbol=SYMBOL, product=PRODUCT)
            yield c, datetime.fromisoformat(row["timestamp"]).astimezone(UTC), row


DAL_PROVIDERS = {"demo-" + cap: provider(cap) for cap in (CAL, CAT, TERMS)}
if MODE == "lake_close":
    DAL_PROVIDERS[LakeDaily.provider_id] = LakeDaily
else:
    DAL_PROVIDERS["demo-" + DAILY] = provider(DAILY)


class DailySchedule:
    target_kind = "weights"
    timezone = "Asia/Shanghai"
    products = (PRODUCT,)
    planning = "calendar"
    warmup_sessions = 1
    lookback_sessions = 0
    session_admission = False
    clock = DAILY
    decision_timing = "next_close"

    def plan_window(self, sessions, warmup_sessions, expected):
        if [d.isoformat() for d in sessions] != expected:
            raise ValueError("calendar mismatch")
        self.previous = dict(zip(sessions, [warmup_sessions[-1], *sessions[:-1]], strict=True))
        self.sessions = sessions
        self.warmup_dates = warmup_sessions

    def demands(self, start, end):
        return [CoverageCell(DAILY, d, SYMBOL) for d in self.sessions]


# Bound only while Mini prepares a verified fixed bundle, never during replay.
preparation_days = ContextVar("preparation_days", default=None)


class DailyTurtle(DailySchedule):
    def __init__(self, primary_instrument, signal_source="synthetic", receipt=None):
        import os

        if (
            primary_instrument != SYMBOL
            or signal_source != MODE
            or receipt != os.getenv("TURTLE_PIN_MANIFEST_SHA256")
        ):
            raise ValueError("execution scenario or signal receipt mismatch")
        self.primary_instrument = primary_instrument
        self.decisions = []
        cfg = config()
        self.model = Portfolio(
            {SYMBOL: Contract(**cfg["contract"])},
            capital=cfg["capital"],
            systems=[(s["entry"], s["exit"], s["profit_check"]) for s in cfg["systems"]],
            atr_window=cfg["atr_window"],
            warmup=cfg["warmup"],
            risk_fraction=cfg["risk_fraction"],
            product_limit=cfg["product_limit"],
            direction_limit=cfg["direction_limit"],
        )

    def plan(self, sessions, warmup_sessions):
        days = preparation_days.get()
        if days is None:
            self.plan_window(sessions, warmup_sessions, replay_days())
            return
        if list(warmup_sessions) != [days[0]]:
            raise ValueError("wrong fixed warmup")
        self.plan_window(sessions, warmup_sessions, [d.isoformat() for d in days[1:]])

    def decide(self, as_of, view):
        if preparation_days.get() is not None:
            raise ValueError("fixed bundle is preparation only")
        (row,) = view.rows(DAILY)
        day = date.fromisoformat(str(row["day"]))
        bar = Bar(
            day.isoformat(),
            SYMBOL,
            *(float(row[k]) for k in ("open", "high", "low", "close")),
        )
        if row["symbol"] != SYMBOL or day != as_of.astimezone(ZONE).date():
            raise ValueError("wrong execution cell")
        signal = bar
        if MODE == "lake_signals":
            prior = observed(self.previous[day], as_of)
            signal = Bar(
                prior["date"],
                SYMBOL,
                *(prior[k] for k in ("open", "high", "low", "close")),
            )
        if MODE == "lake_close":
            if as_of.astimezone(ZONE).time() != time(17):
                raise ValueError("expected post-close confirmation")
            if day == self.sessions[0]:
                prior = observed(self.previous[day], as_of)
                self.model.on_bar(
                    Bar(
                        prior["date"], SYMBOL, *(prior[k] for k in ("open", "high", "low", "close"))
                    )
                )
        before = len(self.model.trace)
        self.model.on_bar(signal)
        qty = self.model.positions[SYMBOL]
        weight = qty * bar.close * self.model.contracts[SYMBOL].size / self.model.capital
        self.decisions.append(
            {
                "decision_id": day.isoformat() + "#0",
                "trading_date": day,
                "timestamp": as_of.astimezone(ZONE).replace(tzinfo=None),
                "symbol": PRODUCT,
                "weight": weight,
                "inputs": {
                    "signal_day": signal.date,
                    "reference_contracts": qty,
                    "attempts": len(self.model.trace) - before,
                },
            }
        )
        return [(PRODUCT, weight)]

    def build_targets(self, as_of, weights, context):
        targets = []
        for product, weight in weights:
            name = context.main(product, as_of)
            quantity = context.allocation.target(
                product,
                name,
                weight,
                context.price(name, as_of),
                context.multiplier(name, as_of),
            )
            targets.append(SimpleNamespace(contract=name, quantity=quantity))
        return targets


STRATEGIES = {"DailyTurtle": DailyTurtle}
