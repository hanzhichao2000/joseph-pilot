"""Synthetic, local-only futures data adapter for the standard Batch host."""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

from joseph_api import RevisionFile, RevisionRecord, RevisionWindow
from joseph_dal import CapabilityDeclaration, Window, locate, publish_revision
from joseph_dal.coverage import Coverage, CoverageCell
from joseph_dal.ranked_futures import Contract, ContractBar, ContractMapping, MarketDay

TZ = ZoneInfo("Asia/Shanghai")


def _clock(day, hour):
    return datetime.combine(day, time(hour), TZ)


def _native(value):
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, dict):
        return {k: _native(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_native(v) for v in value]
    return value


def _encode(value):
    return json.dumps(
        _native(value), sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode()


def _digest(value):
    return hashlib.sha256(_encode(value)).hexdigest()


def market_inputs(frame):
    """Build MarketDay objects for the local notebook checks."""
    rows = frame.to_dict("records")
    required = {
        "day",
        "product",
        "symbol",
        "listing_date",
        "maturity_date",
        "open",
        "high",
        "low",
        "close",
        "volume",
        "amount",
        "open_interest",
        "settle",
        "multiplier",
        "margin_rate",
    }
    if not rows or not required.issubset(frame.columns):
        raise ValueError("missing synthetic bars or required fields")
    if len({(r["day"], r["symbol"]) for r in rows}) != len(rows):
        raise ValueError("duplicate synthetic contract day")
    days = tuple(sorted({r["day"] for r in rows}))
    markets = {}
    mappings = {}
    for day in days:
        groups = {}
        for row in (r for r in rows if r["day"] == day):
            groups.setdefault(row["product"], []).append(row)
        products = {r["symbol"]: r["product"] for group in groups.values() for r in group}
        mapping = ContractMapping(products, _clock(day, 17), _digest(products))
        mappings[day] = mapping
        for product, group in groups.items():
            group = sorted(group, key=lambda r: r["symbol"])
            roster = tuple(
                Contract(r["symbol"], r["listing_date"], r["maturity_date"]) for r in group
            )
            bars = tuple(
                ContractBar(
                    r["symbol"],
                    day,
                    float(r["open"]),
                    float(r["high"]),
                    float(r["low"]),
                    float(r["close"]),
                    float(r["volume"]),
                    float(r["amount"]),
                    _clock(day, 17),
                    _digest(r),
                    float(r["open_interest"]),
                )
                for r in group
            )
            markets.setdefault(product, {})[day] = MarketDay(
                product,
                day,
                _clock(day, 17),
                roster,
                _clock(day, 17),
                _digest(roster_to_rows(roster)),
                bars,
            )
    return days, markets, mappings


def roster_to_rows(roster):
    return [asdict(c) for c in roster]


class _Provider:
    transports = ("file",)
    published_only = True
    replay_policy = "never_replay_dispatched"
    read_policy = "strict_local"
    on_gap = "reject"
    locate = staticmethod(locate)
    receipt_name = "receipt.json"

    @classmethod
    def compatible(cls, rev):
        r = rev.record
        return (r.capability_id, r.schema_version, r.source) == (
            cls.capability,
            cls.schema,
            cls.source,
        )

    @classmethod
    def coverage(cls, rev):
        if not cls.compatible(rev):
            raise ValueError("incompatible revision")
        index = json.loads(rev.read_bytes("index.json"))
        cells = frozenset(
            CoverageCell(cls.capability, date.fromisoformat(d), s) for d, s in index["cells"]
        )
        if len(cells) != len(index["cells"]):
            raise ValueError("duplicate cells")
        return Coverage(
            cls.source, cls.schema, cells, True, complete=cls.capability == "trading-calendar"
        )

    @classmethod
    def closed_week_before_for_revision(cls, rev):
        return rev.record.window.end + timedelta(days=1)

    @classmethod
    def iter_events(cls, rev, capability):
        yield from cls.iter_events_scoped(rev, capability, cells=cls.coverage(rev).cells)

    @classmethod
    def iter_events_scoped(cls, rev, capability, *, cells):
        if capability != cls.capability or not set(cells) <= cls.coverage(rev).cells:
            raise ValueError("invalid provider scope")
        if cls.capability == "future-contract-authority":
            return
        for day in sorted({c.day for c in cells}):
            for row in json.loads(rev.read_bytes(f"day/{day.isoformat()}.json")):
                cell = CoverageCell(capability, day, row.get("subject"))
                if cell not in cells:
                    continue
                ts = datetime.fromisoformat(row.get("known_at", row.get("timestamp")))
                yield cell, ts.astimezone(UTC), row


def _provider(name, capability, schema):
    return type(
        name,
        (_Provider,),
        {
            "source": name,
            "provider_id": name,
            "capability": capability,
            "schema": schema,
            "schema_version": schema,
            "capabilities": (
                CapabilityDeclaration(
                    capability_id=capability,
                    schema_version=schema,
                    source=name,
                    history_mode="by_date",
                ),
            ),
        },
    )


ContractDay = _provider("synthetic_contract_day", "future-bar", "pilot-synthetic-contract-day-1")
ContractCatalog = _provider(
    "synthetic_contract_catalog", "future-contract-catalog", "pilot-synthetic-contract-catalog-1"
)
Calendar = _provider("synthetic_calendar", "trading-calendar", "synthetic-calendar-1")
Costs = _provider("synthetic_costs", "execution-costs", "1")
Authority = _provider("synthetic_authority", "future-contract-authority", "synthetic-authority-1")
DAL_PROVIDERS = {
    p.provider_id: p for p in (ContractDay, ContractCatalog, Calendar, Costs, Authority)
}


def read_symbol_maps(revision):
    if not ContractDay.compatible(revision):
        raise ValueError("incompatible symbol map")
    return json.loads(revision.read_bytes("symbols.json"))


class _Export:
    def __init__(self, provider, files, start, end):
        self.provider, self.files, self.start, self.end = provider, files, start, end

    def export(self, capability, window, out_dir):
        if capability != self.provider.capability or window != Window(
            start=self.start, end=self.end
        ):
            raise ValueError("invalid export scope")
        files = []
        for name, data in sorted(self.files.items()):
            path = out_dir / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
            files.append(
                RevisionFile(path=name, size=len(data), digest=hashlib.sha256(data).hexdigest())
            )
        digest = RevisionRecord.compute_content_digest(
            capability, self.provider.schema, self.provider.source, files
        )
        return RevisionRecord(
            capability_id=capability,
            schema_version=self.provider.schema,
            source=self.provider.source,
            revision_id=digest,
            content_digest=digest,
            files=tuple(files),
            window=RevisionWindow(start=self.start, end=self.end),
        )


def _publish(provider, root, rows, start, end, extra=None):
    files = dict(extra or {})
    cells = []
    for day, events in rows.items():
        files[f"day/{day.isoformat()}.json"] = _encode(events)
        cells.extend((day.isoformat(), r.get("subject")) for r in events)
    # Some capabilities have multiple events per covered product or date.
    files["index.json"] = _encode({"cells": sorted(set(cells), key=lambda x: (x[0], x[1] or ""))})
    files["provenance.json"] = _encode(
        {
            "source": "synthetic teaching data",
            "availability": "17:00 Shanghai; decision 18:00; calendar XSHG",
            "costs": "zero model",
        }
    )
    dst = root / "revisions" / provider.source
    dst.parent.mkdir(parents=True, exist_ok=True)
    return publish_revision(
        _Export(provider, files, start, end),
        provider.capability,
        Window(start=start, end=end),
        dst,
        receipt_name="receipt.json",
    )


def prepare(directory, frame, template):
    """Publish synthetic revisions and return the standard Batch YAML path.

    The frame contains the complete modeled history; its last two sessions are
    the decision and execution sessions. This is teaching data, not market data.
    """
    import bisect

    import exchange_calendars as xcals
    from joseph_dal.republication import authority_lineage

    root = Path(directory).resolve()
    root.mkdir(parents=True, exist_ok=True)
    if (root / "revisions").exists() or (root / "batch.yaml").exists():
        raise ValueError("destination already contains published data")
    days, markets, _ = market_inputs(frame)
    if len(days) < 254:
        raise ValueError("need 252 warmup sessions, a decision, and an execution session")
    decision, end = days[-2:]
    xcal = xcals.get_calendar("XSHG")
    first_calendar = decision - timedelta(days=3 * 254 + 10)
    calendar_end = end + timedelta(days=7)
    sessions = tuple(xcal.sessions_in_range(first_calendar - timedelta(days=30), calendar_end).date)
    if tuple(d for d in sessions if days[0] <= d <= end) != days:
        raise ValueError("input dates must match consecutive XSHG sessions")
    successors = [d for d in sessions if d > end]
    if not successors:
        raise ValueError("missing calendar successor")
    next_day = successors[0]
    products = sorted(markets)
    source_rows = frame.to_dict("records")
    keyed = {(r["day"], r["symbol"]): r for r in source_rows}
    symbols = {}
    for r in source_rows:
        entry = {
            "expiry": r["maturity_date"].isoformat(),
            "listing_source_sha256": _digest(
                {
                    "synthetic_listing": [
                        r["symbol"],
                        r["listing_date"],
                        r["maturity_date"],
                        r["multiplier"],
                    ]
                }
            ),
        }
        if r["symbol"] in symbols and symbols[r["symbol"]] != entry:
            raise ValueError("inconsistent listing metadata")
        symbols[r["symbol"]] = entry
    identity = {symbol: symbol for symbol in sorted(symbols)}
    symbol_maps = {"raw_to_canonical": identity, "canonical_to_raw": identity, "evidence": symbols}
    contracts, catalog, costs = {}, {}, {}
    all_costs = []
    for day in days:
        previous = sessions[sessions.index(day) - 1]
        lagged = _clock(previous, 17).isoformat()
        contracts[day], catalog[day], costs[day] = [], [], []
        for product in products:
            if day not in markets[product]:
                raise ValueError("missing product day")
            for bar in markets[product][day].bars:
                r = keyed[day, bar.symbol]
                contracts[day].append({**r, "subject": bar.symbol})
                catalog[day].append(
                    {
                        **{
                            k: r[k]
                            for k in (
                                "symbol",
                                "product",
                                "listing_date",
                                "maturity_date",
                                "day",
                                "known_at",
                            )
                        },
                        "subject": product,
                    }
                )
                cost = {
                    "symbol": bar.symbol,
                    "trading_date": day.isoformat(),
                    "known_at": lagged,
                    "rate": 0.0,
                    "fixed_per_lot": 0.0,
                    "close_rate": 0.0,
                    "close_today_rate": 0.0,
                    "close_fixed_per_lot": 0.0,
                    "close_today_fixed_per_lot": 0.0,
                    "multiplier": r["multiplier"],
                }
                costs[day].append({"subject": None, **cost})
                all_costs.append(cost)
    cal = {}
    for i in range((next_day - first_calendar).days + 1):
        day = first_calendar + timedelta(days=i)
        previous = sessions[bisect.bisect_left(sessions, day) - 1]
        known = _clock(previous, 18).isoformat()
        cal[day] = [
            {
                "day": day.isoformat(),
                "subject": None,
                "is_trading": day in sessions,
                "timestamp": known,
                "known_at": known,
            }
        ]
    contract_record = _publish(
        ContractDay, root, contracts, days[0], end, {"symbols.json": _encode(symbol_maps)}
    )
    catalog_record = _publish(ContractCatalog, root, catalog, days[0], end)
    _publish(Calendar, root, cal, first_calendar, next_day)
    _publish(Costs, root, costs, days[0], end, {"execution-costs.json": _encode(all_costs)})
    _publish(
        Authority,
        root,
        {d: [{"subject": None}] for d in days},
        days[0],
        end,
        {"lineage.json": authority_lineage([contract_record, catalog_record])},
    )
    path = root / "batch.yaml"
    # The notebook launcher copies the YAML to its own working directory.
    # Resolve only file bindings here, leaving the strategy and gateway intact.
    import yaml

    config = yaml.safe_load(Path(template).read_text(encoding="utf-8"))
    for key, paths in config["dal"]["revisions"].items():
        config["dal"]["revisions"][key] = [
            str((root / name).resolve(strict=True)) for name in paths
        ]
    path.write_text(yaml.safe_dump(config, sort_keys=False), encoding="utf-8")
    return path
