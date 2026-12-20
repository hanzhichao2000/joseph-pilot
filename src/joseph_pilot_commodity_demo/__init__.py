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
    """Build the exact MarketDay objects used by the published research events."""
    rows = frame.to_dict("records")
    required = {
        "day",
        "product",
        "symbol",
        "listed",
        "expiry",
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
            roster = tuple(Contract(r["symbol"], r["listed"], r["expiry"]) for r in group)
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


def _market_dict(market, mapping):
    return {**_native(asdict(market)), "mapping": _native(asdict(mapping))}


def decode_market_day(row):
    day = date.fromisoformat(row["day"])
    roster = tuple(
        Contract(c["symbol"], date.fromisoformat(c["listed"]), date.fromisoformat(c["expiry"]))
        for c in row["roster"]
    )
    bars = []
    for item in row["bars"]:
        item = dict(item)
        item["day"] = date.fromisoformat(item["day"])
        item["known_at"] = datetime.fromisoformat(item["known_at"])
        bars.append(ContractBar(**item))
    market = MarketDay(
        row["product"],
        day,
        datetime.fromisoformat(row["cutoff"]),
        roster,
        datetime.fromisoformat(row["roster_known_at"]),
        row["roster_digest"],
        tuple(bars),
    )
    m = row["mapping"]
    return market, ContractMapping(
        m["products"], datetime.fromisoformat(m["known_at"]), m["source_digest"]
    )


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
            cls.source, cls.schema, cells, True, complete=cls.capability == "trading_calendar"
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
        if cls.capability == "contract-authority":
            return
        for day in sorted({c.day for c in cells}):
            for row in json.loads(rev.read_bytes(f"day/{day.isoformat()}.json")):
                cell = CoverageCell(capability, day, row.get("subject"))
                if cell not in cells:
                    continue
                if cls.capability == "futures_bars":
                    from joseph_api import Bar

                    bar = Bar.model_validate({k: v for k, v in row.items() if k != "subject"})
                    yield cell, bar.end.astimezone(UTC), bar
                else:
                    ts = datetime.fromisoformat(
                        row["timestamp" if capability != "execution-costs" else "known_at"]
                    )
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


ResearchDay = _provider("synthetic_research_day", "research-futures-day", "research-futures-day-1")
ResearchClock = _provider(
    "synthetic_research_clock", "research-decision-clock", "research-decision-clock-1"
)
ContractDay = _provider("synthetic_contract_day", "contract-day", "synthetic-contract-day-1")
FuturesBars = _provider("synthetic_futures_bars", "futures_bars", "synthetic-futures-bars-1")
Calendar = _provider("synthetic_calendar", "trading_calendar", "synthetic-calendar-1")
Costs = _provider("synthetic_costs", "execution-costs", "1")
Authority = _provider("synthetic_authority", "contract-authority", "synthetic-authority-1")
DAL_PROVIDERS = {
    p.provider_id: p
    for p in (ResearchDay, ResearchClock, ContractDay, FuturesBars, Calendar, Costs, Authority)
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
    days, markets, mappings = market_inputs(frame)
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
            "expiry": r["expiry"].isoformat(),
            "listing_source_sha256": _digest(
                {"synthetic_listing": [r["symbol"], r["listed"], r["expiry"], r["multiplier"]]}
            ),
        }
        if r["symbol"] in symbols and symbols[r["symbol"]] != entry:
            raise ValueError("inconsistent listing metadata")
        symbols[r["symbol"]] = entry
    identity = {symbol: symbol for symbol in sorted(symbols)}
    symbol_maps = {"raw_to_canonical": identity, "canonical_to_raw": identity, "evidence": symbols}
    research, clock, contracts, bars, costs = {}, {}, {}, {}, {}
    all_costs = []
    for day in days:
        i = sessions.index(day)
        previous = sessions[i - 1]
        known = _clock(day, 17).isoformat()
        lagged = _clock(previous, 17).isoformat()
        successor = sessions[i + 1]
        decision_time = _clock(day, 18).isoformat()
        clock[day] = [
            {
                "day": day.isoformat(),
                "subject": None,
                "timestamp": decision_time,
                "known_at": decision_time,
                "next_trading_day": successor.isoformat(),
                "is_decision_day": day.isocalendar()[:2] != successor.isocalendar()[:2],
            }
        ]
        research[day], contracts[day], bars[day], costs[day] = [], [], [], []
        for product in products:
            if day not in markets[product]:
                raise ValueError("missing product day")
            market = markets[product][day]
            research[day].append(
                {
                    "day": day.isoformat(),
                    "subject": product,
                    "timestamp": known,
                    "known_at": known,
                    "market_day": _market_dict(market, mappings[day]),
                }
            )
            for bar in market.bars:
                r = keyed[day, bar.symbol]
                values = {
                    k: float(r[k])
                    for k in (
                        "open",
                        "high",
                        "low",
                        "close",
                        "volume",
                        "open_interest",
                        "settle",
                        "multiplier",
                        "margin_rate",
                    )
                }
                values.update(
                    listing_date=r["listed"].isoformat(), maturity_date=r["expiry"].isoformat()
                )
                prior = keyed.get((previous, bar.symbol))
                values["margin_rate"] = float(prior["margin_rate"]) if prior is not None else None
                availability = {
                    k: (
                        None
                        if v is None
                        else lagged
                        if k in ("listing_date", "maturity_date", "multiplier", "margin_rate")
                        else known
                    )
                    for k, v in values.items()
                }
                provenance = {
                    k: {
                        "source_field": k,
                        "source_sha256": _digest(prior if k == "margin_rate" else r),
                        "endpoint": "synthetic",
                    }
                    for k, v in values.items()
                    if v is not None
                }
                missing = {k: "missing prior session" for k, v in values.items() if v is None}
                contracts[day].append(
                    {
                        "day": day.isoformat(),
                        "subject": product,
                        "product": product,
                        "symbol": bar.symbol,
                        "raw_symbol": bar.symbol,
                        "timestamp": known,
                        "known_at": known,
                        "availability": availability,
                        "provenance": provenance,
                        "missing": missing,
                        **values,
                    }
                )
                bars[day].append(
                    {
                        "subject": bar.symbol,
                        "symbol": bar.symbol,
                        "exchange": bar.symbol.split(".")[0],
                        "start": _clock(day, 9).astimezone(UTC).isoformat(),
                        "end": _clock(day, 15).astimezone(UTC).isoformat(),
                        "open": bar.open,
                        "high": bar.high,
                        "low": bar.low,
                        "close": bar.close,
                        "volume": bar.volume,
                        "freq": "1d",
                        "open_interest": bar.open_interest,
                        "extra": {
                            "source_sha256": bar.source_digest,
                            "visibility_assumption": known,
                        },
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
                    "multiplier": values["multiplier"],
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
    _publish(ResearchDay, root, research, days[0], end)
    _publish(ResearchClock, root, clock, days[0], end)
    contract_record = _publish(
        ContractDay, root, contracts, days[0], end, {"symbols.json": _encode(symbol_maps)}
    )
    _publish(FuturesBars, root, bars, days[0], end)
    _publish(Calendar, root, cal, first_calendar, next_day)
    _publish(Costs, root, costs, days[0], end, {"execution-costs.json": _encode(all_costs)})
    _publish(
        Authority,
        root,
        {d: [{"subject": None}] for d in days},
        days[0],
        end,
        {"lineage.json": authority_lineage([contract_record])},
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
