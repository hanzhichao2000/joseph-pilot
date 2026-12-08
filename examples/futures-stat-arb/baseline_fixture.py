"""Original minute inputs for the full-length synthetic futures baseline."""

from datetime import date, datetime, timedelta
from pathlib import Path

import pyarrow as pa
from joseph_api import RevisionRecord
from run import BAR_SCHEMA, BARS, CONTRACTS, SCHEDULE, write_revision

from joseph_pilot.strategies.futures_stat_arb.simulation import Schedule

TRAIN_DAYS = 750
EVALUATION_DAYS = 250
INSTRUMENTS = tuple("ABCDEF")


def study_schedule() -> Schedule:
    start = date(2020, 1, 6)
    weekdays = (
        start + timedelta(days=offset) for offset in range((TRAIN_DAYS + EVALUATION_DAYS) * 2)
    )
    days = tuple(day for day in weekdays if day.weekday() < 5)[: TRAIN_DAYS + EVALUATION_DAYS]
    return Schedule(days, SCHEDULE.early_start, SCHEDULE.late_start)


def prices(day: int, instrument: int) -> tuple[float, float]:
    """Use integer price increments so input pins are independent of random state."""
    late = 100 + 5 * instrument + ((day * (instrument + 3) + day // 13) % 37) / 20
    early = late + (((day * day + 13 * instrument * (day + 3)) % 47) - 23) / 25
    return early, late


def minute_table(symbol: str, day: date, start: datetime, price: float) -> pa.RecordBatch:
    times = pa.array(
        [start + timedelta(minutes=offset) for offset in range(60)],
        type=pa.timestamp("us"),
    )
    ends = pa.array(
        [start + timedelta(minutes=offset) for offset in range(1, 61)],
        type=pa.timestamp("us"),
    )
    values = pa.array([price] * 60)
    return pa.RecordBatch.from_arrays(
        [
            pa.array([symbol] * 60),
            pa.array([day] * 60, type=pa.date32()),
            times,
            ends,
            values,
            values,
            values,
            values,
            pa.array([offset % 5 + 1 for offset in range(1, 61)], type=pa.int64()),
        ],
        schema=BAR_SCHEMA,
    )


def write_inputs(root: Path, schedule: Schedule) -> dict[str, RevisionRecord]:
    dates = schedule.dates
    roll_index = TRAIN_DAYS + 6
    roll_day = dates[roll_index]
    roll_time, _ = schedule.windows(roll_day)
    listed = dates[0] - timedelta(days=1)
    expiry = dates[-1] + timedelta(days=1)
    contracts = [
        {
            "instrument": instrument,
            "symbol": f"{instrument}-01",
            "listed_on": listed,
            "last_trade_on": roll_day if instrument == "A" else expiry,
            "front_until": roll_time if instrument == "A" else None,
        }
        for instrument in INSTRUMENTS
    ]
    contracts.append(
        {
            "instrument": "A",
            "symbol": "A-02",
            "listed_on": roll_day,
            "last_trade_on": expiry,
            "front_until": None,
        }
    )

    batches = []
    for index, day in enumerate(dates):
        early_start, late_start = schedule.windows(day)
        for instrument_index, instrument in enumerate(INSTRUMENTS):
            early, late = prices(index, instrument_index)
            if instrument == "A" and index == roll_index:
                batches.append(minute_table("A-01", day, early_start, early))
            if instrument == "A" and index >= roll_index:
                symbol, early, late = "A-02", early * 1.1, late * 1.1
            else:
                symbol = f"{instrument}-01"
            batches.append(minute_table(symbol, day, early_start, early))
            batches.append(minute_table(symbol, day, late_start, late))

    bars = pa.Table.from_batches(batches, schema=BAR_SCHEMA).combine_chunks()
    return {
        name: write_revision(root, name, rows, schedule=schedule, fixture="synthetic-baseline")
        for name, rows in ((BARS, bars), (CONTRACTS, contracts))
    }


def expected_inputs() -> dict[str, RevisionRecord]:
    """Load the versioned expectations separately from generated receipts."""
    return {
        name: RevisionRecord.model_validate_json(
            Path(__file__).with_name(f"baseline-{name}.expected.json").read_text(encoding="utf-8")
        )
        for name in (BARS, CONTRACTS)
    }
