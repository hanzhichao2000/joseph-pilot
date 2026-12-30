"""Synthetic 04 experiment: DAL memory admission plus Pilot's state machine."""

from datetime import UTC, date, datetime, time
from zoneinfo import ZoneInfo

from joseph_dal.coverage import CoverageCell
from joseph_dal.memory_batch import admit_memory
from joseph_dal.protocols import CapabilityDeclaration
from lesson import run, synthetic

SHANGHAI = ZoneInfo("Asia/Shanghai")
CAPABILITY = "future-bar"


class TimedBars:
    """Supply requested synthetic rows no earlier than their assumed availability."""

    provider_id = "turtle-synthetic"
    availability = "assumed_1700_shanghai_not_observed"
    declaration = CapabilityDeclaration(
        capability_id=CAPABILITY,
        schema_version="1",
        source="turtle-synthetic",
        history_mode="by_date",
    )

    def __init__(self, rows, cutoff):
        self._rows = rows
        self._cutoff = cutoff

    def rows(self, demand):
        for row in self._rows:
            day = date.fromisoformat(row["date"])
            cell = CoverageCell(CAPABILITY, day, row["symbol"])
            available = datetime.combine(day, time(17), SHANGHAI).astimezone(UTC)
            if cell in demand and available <= self._cutoff:
                yield cell, available, row


def admit_session(rows, symbol, day, hour):
    """Request one session at its actual decision cutoff; missing data fail closed."""
    session = date.fromisoformat(day)
    cutoff = datetime.combine(session, time(hour), SHANGHAI).astimezone(UTC)
    cell = CoverageCell(CAPABILITY, session, symbol)
    admitted = admit_memory({cell}, TimedBars(rows, cutoff))
    return [dict(row) for _, row in admitted.events()]


def admitted_series(rows, sessions, symbol, hour=17):
    result = []
    for session in sessions:
        result.extend(admit_session(rows, symbol, session, hour))
    return result


def run_comparison(settings):
    rows, sessions = synthetic(settings["symbol"])
    component_rows = admitted_series(rows, sessions, settings["symbol"])
    direct = run(rows, sessions, settings)
    component = run(component_rows, sessions, settings)
    if direct.trace != component.trace or direct.positions != component.positions:
        raise ValueError("strategy trace mismatch")
    return {
        "input": "synthetic",
        "availability": "assumed 17:00 Asia/Shanghai",
        "sessions": len(sessions),
        "first_possible_signal": sessions[60],
        "signal_attempts": len(direct.trace),
        "traces_equal": True,
    }
