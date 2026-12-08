"""Point-in-time research panel for the futures experiment.

The supplied contract metadata must already be admitted as historically available. Missing
windows and unresolved or unsupported transitions withhold the affected feature or label.
This module does not place orders or fit a model.
"""

from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
from functools import cache
from math import prod
from statistics import median, pstdev

from joseph_pilot.strategies.futures_stat_arb.simulation import (
    WINDOW,
    AuditRow,
    Bars,
    Contract,
    Schedule,
    front_month,
    roll_at,
    window_price,
)

LAGS = tuple(range(1, 21)) + tuple(range(40, 241, 20))


@dataclass(frozen=True)
class ResearchRow:
    trade_date: date
    instrument: str
    features: tuple[float, ...] | None
    label: int | None
    label_available_date: date | None
    realized_return: float | None
    eligible: bool


def _window(
    bars: Bars, contracts: list[Contract], start: datetime, bar_minutes: int
) -> tuple[tuple[Contract, float] | None, AuditRow]:
    contract = front_month(contracts, start)
    info: AuditRow = {
        "window_start": start.isoformat(),
        "window_end": (start + WINDOW).isoformat(),
        "symbol": contract.symbol if contract else None,
    }
    if contract is None:
        return None, {**info, "reason": "no_front_contract"}
    if front_month(contracts, start + WINDOW - timedelta(microseconds=1)) != contract:
        return None, {**info, "reason": "contract_changes_in_window"}
    coverage: list[AuditRow] = []
    audit = window_price(bars, contract.symbol, start, "research", coverage, bar_minutes)
    value = audit["price"]
    if value is None:
        missing_key = "missing_minutes" if bar_minutes == 1 else "missing_bars"
        return None, {
            **info,
            "reason": audit["status"],
            missing_key: audit[missing_key],
        }
    return (contract, float(value)), info


def _adjusted_return(
    contracts: list[Contract],
    earlier: tuple[Contract, float],
    earlier_end: datetime,
    later: tuple[Contract, float],
    later_start: datetime,
    cutoff: datetime,
    factor_at: Callable[[str, str, datetime, datetime], AuditRow],
    failure: list[AuditRow] | None = None,
) -> float | None:
    """Chain only explicit switches between the windows, using anchors known by cutoff."""
    current = earlier[0]
    factors = []
    switches = sorted(
        {
            c.front_until
            for c in contracts
            if c.front_until is not None and earlier_end <= c.front_until <= later_start
        }
    )
    for switch in switches:
        before = front_month(contracts, switch - timedelta(microseconds=1))
        after = front_month(contracts, switch)
        if before == after:
            continue
        if before != current or after is None:
            if failure is not None:
                failure.append(
                    {
                        "reason": "unsupported_transition",
                        "switch_at": switch.isoformat(),
                        "outgoing": before.symbol if before else None,
                        "incoming": after.symbol if after else None,
                    }
                )
            return None
        roll = factor_at(before.symbol, after.symbol, switch, cutoff)
        factor = roll["factor"]
        if factor is None or factor <= 0:
            if failure is not None:
                failure.append({**roll, "reason": "unresolved_roll"})
            return None
        factors.append(float(factor))
        current = after
    if current != later[0]:
        if failure is not None:
            failure.append(
                {
                    "reason": "unsupported_transition",
                    "outgoing": current.symbol,
                    "incoming": later[0].symbol,
                }
            )
        return None
    return later[1] / (earlier[1] * prod(factors)) - 1


def build_panel(
    bars: Bars,
    universe: dict[str, list[Contract]],
    schedule: Schedule,
    *,
    roll_evidence: list[AuditRow] | None = None,
    exclusion_evidence: list[AuditRow] | None = None,
) -> list[ResearchRow]:
    """Build rows in date/instrument order; features are known at the early-window cutoff.

    Labels compare each valid next-early/entry-late return with its entry-date cohort's
    median. Labels are unavailable on the final schedule date or for incomplete windows.
    The 240-day warm-up is represented by features=None rather than shortened features.
    exclusion_evidence receives decision-time omissions after warm-up, not label failures.
    """
    windows = {
        (instrument, start): _window(bars, contracts, start, schedule.bar_minutes)
        for day in schedule.dates
        for start in schedule.windows(day)
        for instrument, contracts in universe.items()
    }

    @cache
    def factor_at(outgoing: str, incoming: str, switch: datetime, cutoff: datetime) -> AuditRow:
        result = roll_at(bars, outgoing, incoming, switch, cutoff)
        if roll_evidence is not None:
            roll_evidence.append({**result, "cutoff": cutoff.isoformat()})
        return result

    rows: list[ResearchRow] = []
    for index, day in enumerate(schedule.dates):
        early, late = schedule.windows(day)
        cutoff = early + WINDOW
        next_day = schedule.dates[index + 1] if index + 1 < len(schedule.dates) else None
        cohort: list[ResearchRow] = []
        for instrument, contracts in sorted(universe.items()):
            decision = front_month(contracts, cutoff)
            eligible = bool(decision and next_day and decision.is_tradable(next_day))
            current, current_info = windows[instrument, early]
            if current is not None and current[0] != decision:
                current = None
                current_info = {**current_info, "reason": "contract_changed_at_cutoff"}

            def exclude(
                info: AuditRow,
                role: str,
                lag: int | None = None,
                *,
                _day: date = day,
                _instrument: str = instrument,
                _cutoff: datetime = cutoff,
            ) -> None:
                if exclusion_evidence is not None:
                    exclusion_evidence.append(
                        {
                            "trade_date": _day.isoformat(),
                            "instrument": _instrument,
                            "cutoff": _cutoff.isoformat(),
                            "role": role,
                            "lag": lag,
                            **info,
                        }
                    )

            if index >= max(LAGS) and next_day is not None:
                if decision is None:
                    exclude({"reason": "no_front_contract", "symbol": None}, "eligibility")
                elif not decision.is_tradable(next_day):
                    exclude(
                        {"reason": "ineligible_exit_contract", "symbol": decision.symbol},
                        "eligibility",
                    )
                elif current is None:
                    exclude(current_info, "early")
            features: tuple[float, ...] | None = None
            if eligible and current is not None and index >= max(LAGS):
                values = []
                for lag in LAGS:
                    _, history_start = schedule.windows(schedule.dates[index - lag])
                    history, history_info = windows[instrument, history_start]
                    failures: list[AuditRow] = []
                    value = (
                        _adjusted_return(
                            contracts,
                            history,
                            history_start + WINDOW,
                            current,
                            early,
                            cutoff,
                            factor_at,
                            failures,
                        )
                        if history
                        else None
                    )
                    if value is None:
                        info = {**history_info, **(failures[0] if failures else {})}
                        exclude(info, "feature_history", lag)
                        break
                    values.append(value)
                if len(values) == len(LAGS):
                    features = tuple(values)
            realized = None
            if eligible and next_day is not None:
                entry, _ = windows[instrument, late]
                next_early, _ = schedule.windows(next_day)
                exit_window, _ = windows[instrument, next_early]
                if entry and entry[0] == decision and exit_window:
                    realized = _adjusted_return(
                        contracts,
                        entry,
                        late + WINDOW,
                        exit_window,
                        next_early,
                        next_early + WINDOW,
                        factor_at,
                    )
            cohort.append(
                ResearchRow(
                    day,
                    instrument,
                    features,
                    None,
                    next_day if realized is not None else None,
                    realized,
                    eligible,
                )
            )
        returns = [row.realized_return for row in cohort if row.realized_return is not None]
        if returns:
            boundary = median(returns)
            cohort = [
                replace(row, label=int(row.realized_return > boundary))
                if row.realized_return is not None
                else row
                for row in cohort
            ]
        rows.extend(cohort)
    return rows


def select_universe(
    rows: list[ResearchRow],
    universe: dict[str, list[Contract]],
    training_dates: tuple[date, ...],
    *,
    label_before: date,
) -> tuple[str, ...]:
    """Rank listed instruments by population volatility of matured training returns.

    Listing means at least one contract tradable on a date. A volatility needs at least
    two usable returns, each realized before label_before. Ties use instrument ID.
    """
    if not training_dates or tuple(sorted(set(training_dates))) != training_dates:
        raise ValueError("training dates must be nonempty, ordered and unique")
    if label_before <= training_dates[-1]:
        raise ValueError("label cutoff must follow all training dates")
    selected = []
    dates = set(training_dates)
    for instrument, contracts in sorted(universe.items()):
        listed = sum(
            any(contract.is_tradable(day) for contract in contracts) for day in training_dates
        )
        if listed * 10 <= len(training_dates) * 9:
            continue
        values = [
            row.realized_return
            for row in rows
            if row.instrument == instrument
            and row.trade_date in dates
            and row.label_available_date is not None
            and row.label_available_date < label_before
            and row.realized_return is not None
        ]
        if len(values) >= 2:
            selected.append((instrument, pstdev(values)))
    selected.sort(key=lambda item: (-item[1], item[0]))
    return tuple(instrument for instrument, _ in selected[:60])


def _cohort_labels(rows: list[ResearchRow], dates: set[date]) -> list[ResearchRow]:
    """Recompute labels within the selected universe and requested dates only."""
    medians = {}
    for day in dates:
        values = [
            r.realized_return for r in rows if r.trade_date == day and r.realized_return is not None
        ]
        if values:
            medians[day] = median(values)
    return [
        replace(r, label=int(r.realized_return > medians[r.trade_date]))
        for r in rows
        if r.trade_date in dates and r.trade_date in medians and r.realized_return is not None
    ]


def training_rows(
    rows: list[ResearchRow],
    universe: dict[str, list[Contract]],
    training_dates: tuple[date, ...],
    *,
    label_before: date,
) -> tuple[tuple[str, ...], list[ResearchRow]]:
    """Freeze a training universe and return only labels matured before the cutoff.

    Only training-date cohorts are relabeled; evaluation labels are not consumed.
    """
    members = select_universe(rows, universe, training_dates, label_before=label_before)
    matured = [
        r
        for r in rows
        if r.instrument in members
        and r.label_available_date is not None
        and r.label_available_date < label_before
    ]
    labeled = _cohort_labels(matured, set(training_dates))
    return members, [r for r in labeled if r.features is not None]


def fold_rows(
    rows: list[ResearchRow],
    universe: dict[str, list[Contract]],
    training_dates: tuple[date, ...],
    validation_dates: tuple[date, ...],
    *,
    validation_label_before: date,
) -> tuple[tuple[str, ...], list[ResearchRow], list[ResearchRow]]:
    """Select each fold's universe and keep fitting labels strictly before validation."""
    if not validation_dates or tuple(sorted(set(validation_dates))) != validation_dates:
        raise ValueError("validation dates must be nonempty, ordered and unique")
    if not training_dates or training_dates[-1] >= validation_dates[0]:
        raise ValueError("training dates must precede validation dates")
    if validation_label_before <= validation_dates[0]:
        raise ValueError("validation label cutoff must follow validation start")
    members, fit = training_rows(rows, universe, training_dates, label_before=validation_dates[0])
    available = [
        r
        for r in rows
        if r.instrument in members
        and r.label_available_date is not None
        and r.label_available_date < validation_label_before
    ]
    valid = [r for r in _cohort_labels(available, set(validation_dates)) if r.features is not None]
    return members, fit, valid
