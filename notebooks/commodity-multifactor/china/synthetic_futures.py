"""Synthetic futures teaching data only; no market data provider."""

import json
import os
from datetime import date, datetime, timedelta
from hashlib import sha256
from itertools import groupby
from pathlib import Path

from joseph_api import Bar, RevisionFile, RevisionRecord
from joseph_dal import CapabilityDeclaration, CoverageCell, Window, publish_revision
from joseph_dal.coverage import Coverage

DATA = Path(os.environ["SYNTHETIC_FUTURES_INPUT"])
RAW = json.loads(DATA.read_bytes())
if RAW.get("source") != "synthetic":
    raise ValueError("This adapter accepts synthetic teaching data only")
DIGEST = sha256(DATA.read_bytes()).hexdigest()
SOURCE = "synthetic-futures@" + DIGEST


def cell(cap, row):
    return CoverageCell(cap, date.fromisoformat(row["day"]), row["subject"])


def rows(revision):
    with revision.open_verified("rows.json") as f:
        return json.load(f)


class Export:
    def __init__(self, records):
        self.records = records

    def export(self, capability, window, out_dir):
        files = []
        payload = {"rows.json": self.records}
        if capability == "execution-costs":
            payload["execution-costs.json"] = [
                {k: v for k, v in row.items() if k not in ("day", "timestamp", "subject")}
                for row in self.records
            ]
        for name, items in payload.items():
            data = json.dumps(items, sort_keys=True, allow_nan=False).encode()
            (out_dir / name).write_bytes(data)
            files.append(RevisionFile(path=name, size=len(data), digest=sha256(data).hexdigest()))
        digest = RevisionRecord.compute_content_digest(capability, "1", SOURCE, tuple(files))
        return RevisionRecord(
            revision_id=digest,
            capability_id=capability,
            schema_version="1",
            source=SOURCE,
            content_digest=digest,
            window={"start": window.start, "end": window.end},
            files=tuple(files),
        )


class SyntheticFutures:
    provider_id = "synthetic_futures"
    transports = ("file",)
    capabilities = tuple(
        CapabilityDeclaration(
            capability_id=k, source=SOURCE, schema_version="1", history_mode="by_date"
        )
        for k in (
            "trading_calendar",
            "futures_bars",
            "contract-day",
            "execution-costs",
        )
    )

    @staticmethod
    def closed_week_before():
        # Hash-bound file exports do not change between sessions.
        today = date.today()
        return today - timedelta(days=today.weekday())

    @staticmethod
    def compatible(revision):
        return revision.record.source == SOURCE and revision.record.schema_version == "1"

    @staticmethod
    def coverage(revision):
        cap = revision.record.capability_id
        return Coverage(SOURCE, "1", frozenset(cell(cap, r) for r in rows(revision)), True)

    @staticmethod
    def iter_events(revision, capability):
        for r in rows(revision):
            stamp = datetime.fromisoformat(r["timestamp"])
            event = r
            if capability == "futures_bars":
                symbol = r["subject"]
                event = Bar(
                    symbol=symbol,
                    exchange=symbol.split(".")[0],
                    start=datetime.fromisoformat(r["start"]),
                    end=stamp,
                    open=r["open"],
                    high=r["high"],
                    low=r["low"],
                    close=r["close"],
                    volume=r["volume"],
                    open_interest=r.get("open_interest"),
                    freq="1d",
                    extra=r.get("extra", {}),
                )
            yield cell(capability, r), stamp, event

    def acquire(self, cells, *, target_dir):
        cap = next(iter(cells)).capability_id
        raw = DATA.read_bytes()
        if sha256(raw).hexdigest() != DIGEST:
            raise ValueError("Input changed during run")
        selected = [r for r in json.loads(raw)[cap] if cell(cap, r) in cells]
        selected.sort(key=lambda r: (r["timestamp"], r["subject"] or ""))
        if not selected:
            return
        groups = (
            groupby(selected, key=lambda r: r["day"])
            if cap == "execution-costs"
            else [(cap, selected)]
        )
        for _, group in groups:
            records = list(group)
            days = [cell(cap, r).day for r in records]
            folder = target_dir / (cap + "-" + sha256(json.dumps(records).encode()).hexdigest())
            publish_revision(
                Export(records),
                cap,
                Window(start=min(days), end=max(days)),
                folder,
                receipt_name="receipt.json",
            )
            yield folder


DAL_PROVIDERS = {"synthetic_futures": SyntheticFutures}
