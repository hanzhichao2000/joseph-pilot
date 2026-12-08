"""Deterministic two-window simulation for the synthetic futures experiment."""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from math import fsum, isfinite
from typing import Any

import pandas as pd

MINUTE = timedelta(minutes=1)
WINDOW = timedelta(hours=1)
BAR_FIELDS = {
    "symbol",
    "trade_date",
    "bar_start",
    "bar_end",
    "open",
    "high",
    "low",
    "close",
    "volume",
}
CONTRACT_FIELDS = {"instrument", "symbol", "listed_on", "last_trade_on", "front_until"}


@dataclass(frozen=True)
class Contract:
    instrument: str
    symbol: str
    listed_on: date
    last_trade_on: date
    front_until: datetime | None = None

    def is_tradable(self, day: date) -> bool:
        return self.listed_on <= day <= self.last_trade_on


@dataclass(frozen=True)
class Bar:
    start: datetime
    close: float
    volume: int
    bar_minutes: int = 1
    turnover: float | None = None

    @property
    def end(self) -> datetime:
        return self.start + self.bar_minutes * MINUTE


@dataclass(frozen=True)
class Position:
    contract: Contract
    side: int
    price: float
    exit_day: date


@dataclass(frozen=True)
class Schedule:
    dates: tuple[date, ...]
    early_start: time
    late_start: time
    bar_minutes: int = 1

    def __post_init__(self) -> None:
        if len(self.dates) < 3 or self.dates != tuple(sorted(set(self.dates))):
            raise ValueError("schedule requires ordered and unique warm-up, entry and exit dates")
        early, late = self.windows(self.dates[0])
        if self.bar_minutes not in (1, 5) or any(
            point.minute % self.bar_minutes or point.second or point.microsecond or point.tzinfo
            for point in (early, late)
        ):
            raise ValueError("expected one- or five-minute bars and aligned local windows")
        if late - early < WINDOW + MINUTE or late + WINDOW >= late.replace(
            hour=0, minute=0
        ) + timedelta(days=1):
            raise ValueError(
                "expected two daytime 60-minute windows separated by at least one minute"
            )

    def windows(self, day: date) -> tuple[datetime, datetime]:
        return datetime.combine(day, self.early_start), datetime.combine(day, self.late_start)


Bars = dict[str, dict[datetime, Bar]]
AuditRow = dict[str, Any]


def validate_inputs(
    bar_rows: pd.DataFrame, contract_rows: pd.DataFrame, schedule: Schedule
) -> tuple[Bars, dict[str, list[Contract]]]:
    fields = BAR_FIELDS | {"turnover"} if schedule.bar_minutes == 5 else BAR_FIELDS
    if set(bar_rows.columns) != fields or set(contract_rows.columns) != CONTRACT_FIELDS:
        raise ValueError("unexpected bars or contract schema")
    contracts: dict[str, Contract] = {}
    by_instrument: dict[str, list[Contract]] = {}
    for row in contract_rows.to_dict("records"):
        instrument = row["instrument"]
        symbol = row["symbol"]
        listed_on = row["listed_on"]
        last_trade_on = row["last_trade_on"]
        front_until = row["front_until"]
        if pd.isna(front_until):
            front_until = None
        if (
            not isinstance(symbol, str)
            or not symbol
            or not isinstance(instrument, str)
            or not instrument
            or not isinstance(listed_on, date)
            or not isinstance(last_trade_on, date)
            or listed_on > last_trade_on
            or symbol in contracts
            or (
                front_until is not None
                and (
                    not isinstance(front_until, datetime)
                    or front_until.tzinfo is not None
                    or not listed_on <= front_until.date() <= last_trade_on
                    or (
                        schedule.bar_minutes == 5
                        and (
                            front_until.minute % 5 or front_until.second or front_until.microsecond
                        )
                    )
                )
            )
        ):
            raise ValueError(f"invalid contract metadata for {symbol!r}")
        contract = Contract(instrument, symbol, listed_on, last_trade_on, front_until)
        contracts[symbol] = contract
        by_instrument.setdefault(instrument, []).append(contract)

    dates = set(schedule.dates)
    bars: Bars = {symbol: {} for symbol in contracts}
    for row in bar_rows.to_dict("records"):
        symbol, day, start = row["symbol"], row["trade_date"], row["bar_start"]
        volume = row["volume"]
        prices = (row["open"], row["high"], row["low"], row["close"])
        if (
            not isinstance(symbol, str)
            or symbol not in contracts
            or not isinstance(day, date)
            or day not in dates
            or not contracts[symbol].is_tradable(day)
            or not isinstance(start, datetime)
            or start.tzinfo is not None
            or start.second != 0
            or start.microsecond != 0
            or start.minute % schedule.bar_minutes
            or start.date() != day
            or pd.isna(row["bar_end"])
            or row["bar_end"] != start + schedule.bar_minutes * MINUTE
            or start in bars[symbol]
            or type(volume) is not int
            or volume < 0
            or any(
                not isinstance(price, int | float) or not isfinite(price) or price <= 0
                for price in prices
            )
            or prices[1] < max(prices)
            or prices[2] > min(prices)
        ):
            raise ValueError(f"invalid bar for {symbol!r} at {start!s}")
        turnover = row.get("turnover")
        if schedule.bar_minutes == 5 and (
            not isinstance(turnover, int | float)
            or not isfinite(turnover)
            or turnover < 0
            or (turnover == 0) != (volume == 0)
        ):
            raise ValueError(f"invalid normalized turnover for {symbol!r} at {start!s}")
        bars[symbol][start] = Bar(start, row["close"], volume, schedule.bar_minutes, turnover)

    return bars, by_instrument


def front_month(contracts: Iterable[Contract], cutoff: datetime) -> Contract | None:
    candidates = (
        contract
        for contract in contracts
        if contract.is_tradable(cutoff.date())
        and (contract.front_until is None or cutoff < contract.front_until)
    )
    return min(candidates, key=lambda c: (c.last_trade_on, c.symbol), default=None)


def roll_at(
    bars: Bars, outgoing: str, incoming: str, switch: datetime, cutoff: datetime
) -> AuditRow:
    old = max(
        (bar for bar in bars[outgoing].values() if bar.volume and bar.end <= min(switch, cutoff)),
        key=lambda bar: bar.start,
        default=None,
    )
    new = min(
        (
            bar
            for bar in bars[incoming].values()
            if bar.volume and switch <= bar.start and bar.end <= cutoff
        ),
        key=lambda bar: bar.start,
        default=None,
    )
    return {
        "outgoing": outgoing,
        "incoming": incoming,
        "switch_at": switch.isoformat(),
        "price_basis": (
            "positive-volume five-minute close"
            if (old and old.bar_minutes == 5) or (new and new.bar_minutes == 5)
            else "positive-volume minute close"
        ),
        "outgoing_anchor": {"end": old.end.isoformat(), "close": old.close} if old else None,
        "incoming_anchor": {"end": new.end.isoformat(), "close": new.close} if new else None,
        "available_at": max(old.end, new.end).isoformat() if old and new else None,
        "factor": new.close / old.close if old and new else None,
    }


def window_price(
    bars: Bars,
    symbol: str,
    start: datetime,
    role: str,
    coverage: list[AuditRow],
    bar_minutes: int = 1,
) -> AuditRow:
    expected = [start + i * MINUTE for i in range(0, 60, bar_minutes)]
    missing = [point.isoformat() for point in expected if point not in bars[symbol]]
    observed = [bars[symbol][point] for point in expected if point in bars[symbol]]
    volume = sum(bar.volume for bar in observed)
    if missing:
        status, price = "missing_minutes" if bar_minutes == 1 else "missing_bars", None
    elif not volume:
        status, price = "zero_volume", None
    elif bar_minutes == 5 and any(bar.turnover is None for bar in observed):
        status, price = "missing_turnover", None
    elif bar_minutes == 5:
        status = "filled"
        price = fsum(bar.turnover for bar in observed if bar.turnover is not None) / volume
    else:
        status = "filled"
        price = fsum(bar.close * bar.volume for bar in observed) / volume
    row = {
        "symbol": symbol,
        "window_start": start.isoformat(),
        "window_end": (start + WINDOW).isoformat(),
        "role": role,
        "status": status,
        "volume": volume,
        ("missing_minutes" if bar_minutes == 1 else "missing_bars"): missing,
        "price": price,
        "price_basis": (
            "normalized turnover / traded contract volume"
            if bar_minutes == 5
            else "close weighted by contract volume (OHLCV estimate)"
        ),
    }
    coverage.append(row)
    return row


def simulate(
    bars: Bars,
    universe: dict[str, list[Contract]],
    schedule: Schedule,
    *,
    score_mode: str = "positive_lag_one",
    scores_by_date: Mapping[date, Mapping[str, float]] | None = None,
) -> AuditRow:
    if score_mode not in {"positive_lag_one", "negative_lag_one"}:
        raise ValueError(f"unsupported score mode: {score_mode}")
    days: list[AuditRow] = []
    positions: list[Position] = []
    unresolved: list[AuditRow] = []
    open_basket_complete = False
    for index, day in enumerate(schedule.dates):
        early, late = schedule.windows(day)
        cutoff = early + WINDOW
        day_audit: AuditRow = {
            "day": day.isoformat(),
            "signal_cutoff": cutoff.isoformat(),
            "coverage": [],
            "rankings": [],
            "rolls": [],
            "excluded": [],
            "orders": [],
            "entries": [],
            "exits": [],
            "gross_return": None,
        }
        days.append(day_audit)
        coverage = day_audit["coverage"]
        for position in positions:
            assert position.exit_day == day
            exit_row = window_price(
                bars, position.contract.symbol, early, "held_exit", coverage, schedule.bar_minutes
            )
            price = exit_row["price"]
            fill = {
                **exit_row,
                "instrument": position.contract.instrument,
                "side": position.side,
                "entry_price": position.price,
                "return": position.side * (price / position.price - 1)
                if price is not None
                else None,
            }
            day_audit["exits"].append(fill)
            if price is None:
                unresolved.append({"day": day.isoformat(), **fill})
        if positions and open_basket_complete and not unresolved:
            day_audit["gross_return"] = fsum(fill["return"] for fill in day_audit["exits"]) / 6
        positions = []

        if index == 0 or index == len(schedule.dates) - 1:
            day_audit["decision"] = "warm_up" if index == 0 else "exit_only"
            continue
        if unresolved:
            day_audit["decision"] = "unresolved_exit"
            continue
        _, previous_late = schedule.windows(schedule.dates[index - 1])
        next_day = schedule.dates[index + 1]
        if scores_by_date is None:
            rankings = rank(
                bars,
                universe,
                early,
                previous_late,
                next_day,
                day_audit,
                score_mode,
                schedule.bar_minutes,
            )
        else:
            rankings = rank_provided(
                universe, early, next_day, scores_by_date.get(day, {}), day_audit
            )
        if len(rankings) < 6:
            day_audit["decision"] = "fewer_than_six_eligible"
            continue

        day_audit["decision"] = "ranked"
        for side, selected in ((1, rankings[:3]), (-1, rankings[-3:])):
            for instrument, contract, _ in selected:
                order = {
                    "instrument": instrument,
                    "symbol": contract.symbol,
                    "side": side,
                    "signal_cutoff": cutoff.isoformat(),
                    "earliest_entry": late.isoformat(),
                }
                day_audit["orders"].append(order)
                fill = window_price(
                    bars, contract.symbol, late, "entry", coverage, schedule.bar_minutes
                )
                day_audit["entries"].append({**order, **fill})
                if fill["price"] is not None:
                    positions.append(Position(contract, side, fill["price"], next_day))
        open_basket_complete = len(positions) == 6

    return {"label": "synthetic engineering diagnostic", "days": days, "unresolved": unresolved}


def rank_provided(
    universe: dict[str, list[Contract]],
    early: datetime,
    exit_day: date,
    scores: Mapping[str, float],
    audit: AuditRow,
) -> list[tuple[str, Contract, float]]:
    cutoff = early + WINDOW
    if scores.keys() - universe.keys():
        raise ValueError("provided scores contain instruments outside the frozen universe")
    rankings = []
    for instrument, score in scores.items():
        contracts = universe[instrument]
        front = front_month(contracts, early)
        if (
            front is None
            or front != front_month(contracts, cutoff)
            or not front.is_tradable(exit_day)
        ):
            audit["excluded"].append({"instrument": instrument, "reason": "ineligible_contract"})
            continue
        if not isfinite(score):
            raise ValueError(f"invalid provided score for {instrument}")
        rankings.append((instrument, front, score))

    rankings.sort(key=lambda row: (-row[2], row[0]))
    audit["rankings"] = [
        {"instrument": key, "symbol": contract.symbol, "score": score, "rank": index}
        for index, (key, contract, score) in enumerate(rankings, start=1)
    ]
    return rankings


def rank(
    bars: Bars,
    universe: dict[str, list[Contract]],
    early: datetime,
    previous_late: datetime,
    exit_day: date,
    audit: AuditRow,
    score_mode: str = "positive_lag_one",
    bar_minutes: int = 1,
) -> list[tuple[str, Contract, float]]:
    cutoff = early + WINDOW
    rankings: list[tuple[str, Contract, float]] = []
    for instrument, contracts in sorted(universe.items()):
        front = front_month(contracts, cutoff)
        # A switch at the exclusive window end does not change the contract inside it.
        prior = front_month(contracts, previous_late)
        if front is None or prior is None or not front.is_tradable(exit_day):
            audit["excluded"].append({"instrument": instrument, "reason": "ineligible_contract"})
            continue
        current = window_price(bars, front.symbol, early, "signal", audit["coverage"], bar_minutes)
        past = window_price(
            bars, prior.symbol, previous_late, "feature_history", audit["coverage"], bar_minutes
        )
        if current["price"] is None or past["price"] is None:
            audit["excluded"].append({"instrument": instrument, "reason": "unavailable_window"})
            continue
        factor = 1.0
        if front != prior:
            if (
                prior.front_until is None
                or not previous_late + WINDOW <= prior.front_until <= early
            ):
                audit["excluded"].append(
                    {"instrument": instrument, "reason": "unsupported_roll_timing"}
                )
                continue
            roll = roll_at(bars, prior.symbol, front.symbol, prior.front_until, cutoff)
            audit["rolls"].append({"instrument": instrument, **roll})
            if roll["factor"] is None:
                audit["excluded"].append({"instrument": instrument, "reason": "unresolved_roll"})
                continue
            factor = roll["factor"]
        previous_adjusted = past["price"] * factor
        feature = current["price"] / previous_adjusted - 1
        score = -feature if score_mode == "negative_lag_one" else feature
        rankings.append((instrument, front, score))

    rankings.sort(key=lambda row: (-row[2], row[0]))
    audit["rankings"] = [
        {
            "instrument": key,
            "symbol": contract.symbol,
            "feature": -score if score_mode == "negative_lag_one" else score,
            "score": score,
            "rank": index,
        }
        for index, (key, contract, score) in enumerate(rankings, start=1)
    ]
    return rankings
