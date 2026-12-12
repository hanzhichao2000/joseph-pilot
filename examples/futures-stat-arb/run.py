"""Generate and run the pinned synthetic two-window futures experiment."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq
from joseph_api import RevisionFile, RevisionRecord, RevisionWindow
from joseph_dal.exceptions import RevisionVerificationError

from joseph_pilot.manifest import Manifest, write_manifest
from joseph_pilot.revision import RevisionData, load_revision
from joseph_pilot.runtime import Settings
from joseph_pilot.strategies.futures_stat_arb.simulation import (
    Schedule,
    simulate,
    validate_inputs,
)

BASE = Path(__file__).resolve().parent
BARS = "synthetic-futures-bars"
CONTRACTS = "synthetic-futures-contracts"
SCHEDULE = Schedule(tuple(date(2024, 1, n) for n in (2, 3, 4, 5)), time(9), time(10, 30))
SWITCH = datetime(2024, 1, 4, 9)
BAR_SCHEMA = pa.schema(
    [
        ("symbol", pa.string()),
        ("trade_date", pa.date32()),
        ("bar_start", pa.timestamp("us")),
        ("bar_end", pa.timestamp("us")),
        ("open", pa.float64()),
        ("high", pa.float64()),
        ("low", pa.float64()),
        ("close", pa.float64()),
        ("volume", pa.int64()),
    ]
)
CONTRACT_SCHEMA = pa.schema(
    [
        ("instrument", pa.string()),
        ("symbol", pa.string()),
        ("listed_on", pa.date32()),
        ("last_trade_on", pa.date32()),
        ("front_until", pa.timestamp("us")),
    ]
)
SCHEMAS = {BARS: BAR_SCHEMA, CONTRACTS: CONTRACT_SCHEMA}
CONFIG = {
    "study_dates": [day.isoformat() for day in SCHEDULE.dates],
    "exchange_clock": "synthetic local clock, Asia/Shanghai",
    "bar_interval": "[start, end), known at end",
    "early_start": SCHEDULE.early_start.isoformat(),
    "late_start": SCHEDULE.late_start.isoformat(),
    "window_minutes": 60,
    "volume_unit": "contracts",
    "turnover": "unavailable",
    "vwap": "minute close weighted by traded volume (OHLCV estimate)",
    "roll": "new first completed positive-volume close / old last completed positive-volume close",
    "fill": "unadjusted VWAP of the traded physical contract",
    "score": "early research VWAP / previous adjusted late VWAP - 1",
    "holding_trading_days": 1,
    "ranks_each_side": 3,
}


def fixture_tables() -> dict[str, list[dict[str, Any]]]:
    """Define a four-day schedule with one front-month switch and overlapping contracts."""
    bars: list[dict[str, Any]] = []
    contracts: list[dict[str, Any]] = []
    instruments = "ABCDEF"
    symbols = [f"{instrument}-01" for instrument in instruments] + ["A-02"]
    for symbol in symbols:
        instrument = symbol[0]
        case = instruments.index(instrument)
        contracts.append(
            {
                "instrument": instrument,
                "symbol": symbol,
                "listed_on": date(2023, 12, 1),
                "last_trade_on": date(2024, 2 if symbol == "A-02" else 1, 19),
                "front_until": SWITCH if symbol == "A-01" else None,
            }
        )
        for idx, day in enumerate(SCHEDULE.dates):
            for window, start in enumerate(SCHEDULE.windows(day)):
                if symbol == "A-02" and start < SWITCH:
                    continue
                if symbol == "A-01" and (idx == 3 or (idx == 2 and window == 1)):
                    continue
                close = 100.0
                if idx == 1 and window == 0:
                    close = 106.0 - case
                elif idx == 2 and window == 0:
                    close = 105.0 if symbol == "A-01" else 100.0
                if symbol == "A-02":
                    close = 110.0
                for minute in range(60):
                    bar_start = start + timedelta(minutes=minute)
                    bar_close, volume = close, 1
                    if symbol == "A-01" and idx == 1 and window == 0 and minute < 2:
                        bar_close, volume = (100.0, 1) if minute == 0 else (108.0, 3)
                    bars.append(
                        {
                            "symbol": symbol,
                            "trade_date": day,
                            "bar_start": bar_start,
                            "bar_end": bar_start + timedelta(minutes=1),
                            "open": bar_close,
                            "high": bar_close,
                            "low": bar_close,
                            "close": bar_close,
                            "volume": volume,
                        }
                    )
    return {BARS: bars, CONTRACTS: contracts}


def write_revision(
    root: Path,
    name: str,
    rows: list[dict[str, Any]] | pa.Table,
    *,
    schedule: Schedule = SCHEDULE,
    fixture: str = "synthetic",
) -> RevisionRecord:
    path = root / name / "data.parquet"
    path.parent.mkdir()
    table = rows if isinstance(rows, pa.Table) else pa.Table.from_pylist(rows, schema=SCHEMAS[name])
    pq.write_table(
        table,
        path,
        version="2.6",
        compression="NONE",
        use_dictionary=False,
        write_statistics=True,
    )
    entry = RevisionFile(
        path=f"{name}/data.parquet",
        size=path.stat().st_size,
        digest=hashlib.sha256(path.read_bytes()).hexdigest(),
    )
    files = (entry,)
    source = f"{fixture}-1"
    record = RevisionRecord(
        capability_id=name,
        schema_version="synthetic-futures-1",
        source=source,
        revision_id=f"{name}@{fixture}:1",
        files=files,
        content_digest=RevisionRecord.compute_content_digest(
            name, "synthetic-futures-1", source, files
        ),
        window=RevisionWindow(start=schedule.dates[0], end=schedule.dates[-1]),
    )
    (root / f"{name}.revision.json").write_text(record.to_json(), encoding="utf-8")
    return record


def read_expectations() -> dict[str, RevisionRecord]:
    return {
        name: RevisionRecord.model_validate_json(
            (BASE / f"{name}.expected.json").read_text(encoding="utf-8")
        )
        for name in SCHEMAS
    }


def load_inputs(root: Path, expected: dict[str, RevisionRecord]) -> dict[str, RevisionData]:
    settings = Settings(revision_root=root)
    revisions = {}
    for name in SCHEMAS:
        try:
            revisions[name] = load_revision(name, settings=settings, expected=expected[name])
        except RevisionVerificationError as exc:
            raise RevisionVerificationError(f"{name}: {exc}") from exc
    return revisions


def evaluate(root: Path, expected: dict[str, RevisionRecord]) -> tuple[dict[str, Any], Manifest]:
    revisions = load_inputs(root, expected)
    bars, universe = validate_inputs(revisions[BARS].rows, revisions[CONTRACTS].rows, SCHEDULE)
    audit = simulate(bars, universe, SCHEDULE)
    manifest = Manifest(
        inputs={name: data.pin for name, data in revisions.items()},
        economic_conventions={key: str(CONFIG[key]) for key in ("vwap", "roll", "fill", "score")},
        vectorbt_version="none",
        seed=0,
        experiment_id="synthetic-futures-stat-arb",
        window=f"{SCHEDULE.dates[0]}/{SCHEDULE.dates[-1]}",
    )
    return audit, manifest


def run(work_dir: Path) -> tuple[dict[str, Any], Manifest]:
    if pa.__version__ != "26.0.1":
        raise RuntimeError(
            f"Unsupported PyArrow writer version {pa.__version__}; use PyArrow 26.0.1"
        )
    expected = read_expectations()
    work_dir.mkdir()
    for name, rows in fixture_tables().items():
        write_revision(work_dir, name, rows)
    audit, manifest = evaluate(work_dir, expected)
    for name, content in (("config", CONFIG), ("audit", audit)):
        path = work_dir / f"{name}.json"
        path.write_text(
            json.dumps(content, indent=2, sort_keys=True, allow_nan=False) + "\n", encoding="utf-8"
        )
    write_manifest(manifest, work_dir / "manifest.json")
    return audit, manifest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work-dir", type=Path, required=True, help="new local evidence directory")
    args = parser.parse_args()
    try:
        audit, _ = run(args.work_dir)
    except (OSError, RuntimeError, ValueError, RevisionVerificationError) as exc:
        print(f"synthetic futures run failed: {exc}", file=sys.stderr)
        return 1
    print(audit["label"])
    print(f"Evidence written to {args.work_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
