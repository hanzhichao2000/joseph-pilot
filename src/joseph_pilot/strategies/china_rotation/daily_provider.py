"""Frozen-file DAL provider for the four-fund Shanghai ETF universe.

Both capabilities are cut from one frozen input. The daily revision carries the lake's
daily bars, instruments, trading calendar and trading status together with the four
archived distribution pages; the calendar revision carries the trading calendar alone,
the same files at the same digests. Listings, halts, conversions and distributions are
checked against their own frozen declarations and against each other, so a deleted,
altered or duplicated record is refused before any row streams. Dated terms are published
only through ``daily_terms``; raw rows carry bars alone and cannot be consumed without them.

The lake records no host receipt time. Every daily row carries the assumed 15:00 Asia/Shanghai
close (07:00 UTC) as both ``timestamp`` and ``known_at``. Calendar rows carry the civil day's
midnight UTC as ``timestamp`` and no ``known_at``; session planning needs neither a receipt nor
a publication time. That clock is a frozen assumption, so the provider makes no point-in-time
claim.
"""

from __future__ import annotations

import hashlib
import re
import shutil
import tempfile
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import AbstractContextManager, closing
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from math import isfinite
from pathlib import Path, PurePosixPath
from typing import Any, BinaryIO

import pyarrow.parquet as pq
from joseph_api import RevisionFile, RevisionRecord, RevisionWindow
from joseph_dal import CapabilityDeclaration, CoverageCell, Window, publish_revision
from joseph_dal.coverage import Coverage
from joseph_dal.exceptions import DalHostError
from joseph_dal.protocols import Transport
from joseph_dal.verify import AdmittedRevision, admit_receipt_file

PROVIDER_ID = "china_etf_daily"
DAILY_BARS = "daily_bars"
TRADING_CALENDAR = "trading_calendar"
RECEIPT = "china_etf.revision.json"
_SOURCE = "china-etf-frozen"
_SCHEMA = "1"

POOL = ("SSE.510050", "SSE.510300", "SSE.510500", "SSE.512100")
NATIVE = {
    "SSE.510050": "510050.SH",
    "SSE.510300": "510300.SH",
    "SSE.510500": "510500.SH",
    "SSE.512100": "512100.SH",
}
_LOGICAL = {native: symbol for symbol, native in NATIVE.items()}
START, END = date(2014, 1, 1), date(2024, 12, 31)
# Only the fourth fund lists inside the window; the others trade from the first session.
LISTING = {"SSE.512100": date(2016, 11, 4)}
HALTS = {
    "SSE.510500": (date(2015, 4, 13), date(2015, 4, 14)),
    "SSE.512100": (date(2022, 9, 2),),
}
# A conversion applies before the first close in new units; the 2022 ones round up.
CONVERSIONS = {
    (date(2015, 4, 15), "SSE.510500"): 0.28032483,
    (date(2022, 8, 29), "SSE.510500"): 1.14539,
    (date(2022, 9, 5), "SSE.512100"): 0.36555,
}
ROUND_UP = frozenset({(date(2022, 8, 29), "SSE.510500"), (date(2022, 9, 5), "SSE.512100")})
DISTRIBUTION_COUNTS = (10, 11, 1, 0)
# (fund, record date, ex-date, cash per unit, pay date) in page order per fund.
DISTRIBUTIONS = (
    ("SSE.510050", "2024-11-29", "2024-12-02", 0.055, "2024-12-05"),
    ("SSE.510050", "2023-11-24", "2023-11-27", 0.039, "2023-11-30"),
    ("SSE.510050", "2022-11-30", "2022-12-01", 0.037, "2022-12-06"),
    ("SSE.510050", "2021-11-26", "2021-11-29", 0.041, "2021-12-02"),
    ("SSE.510050", "2020-11-27", "2020-11-30", 0.051, "2020-12-03"),
    ("SSE.510050", "2019-11-29", "2019-12-02", 0.047, "2019-12-05"),
    ("SSE.510050", "2018-11-30", "2018-12-03", 0.049, "2018-12-06"),
    ("SSE.510050", "2017-11-27", "2017-11-28", 0.054, "2017-12-01"),
    ("SSE.510050", "2016-11-28", "2016-11-29", 0.053, "2016-12-02"),
    ("SSE.510050", "2014-11-14", "2014-11-17", 0.043, "2014-11-20"),
    ("SSE.510300", "2024-01-17", "2024-01-18", 0.069, "2024-01-23"),
    ("SSE.510300", "2023-01-13", "2023-01-16", 0.064, "2023-01-19"),
    ("SSE.510300", "2022-01-18", "2022-01-19", 0.075, "2022-01-24"),
    ("SSE.510300", "2021-01-15", "2021-01-18", 0.072, "2021-01-21"),
    ("SSE.510300", "2019-12-10", "2019-12-11", 0.062, "2019-12-16"),
    ("SSE.510300", "2019-01-15", "2019-01-16", 0.059, "2019-01-21"),
    ("SSE.510300", "2018-01-22", "2018-01-23", 0.046, "2018-01-26"),
    ("SSE.510300", "2017-01-20", "2017-01-23", 0.055, "2017-01-26"),
    ("SSE.510300", "2016-01-19", "2016-01-20", 0.051, "2016-01-25"),
    ("SSE.510300", "2015-01-19", "2015-01-20", 0.035, "2015-01-23"),
    ("SSE.510300", "2014-01-20", "2014-01-21", 0.048, "2014-01-27"),
    ("SSE.510500", "2024-05-16", "2024-05-17", 0.087, "2024-05-22"),
)
_FROZEN = tuple(
    (
        symbol,
        date.fromisoformat(record),
        date.fromisoformat(ex),
        float(cash),
        date.fromisoformat(pay),
    )
    for symbol, record, ex, cash, pay in DISTRIBUTIONS
)
_DISTRIBUTION_ROW = re.compile(
    r"(\d{4}-\d\d-\d\d) (\d{4}-\d\d-\d\d) 每10份派现金([\d.]+)元 (\d{4}-\d\d-\d\d)"
)
# After declared terms, a close moves at most this far against the prior close.
PRICE_TOLERANCE = 0.11
CLOSE = time(7, 0)

_LAKE = "lake"
_NOTICES = "notices"
_DATASETS = ("daily_bars", "instruments", "trading_calendar", "trading_status")
_CALENDAR_KEY = f"{_LAKE}/trading_calendar"
_DAILY_LAYOUT = frozenset({f"{_LAKE}/{name}" for name in _DATASETS} | {_NOTICES})
_CALENDAR_LAYOUT = frozenset({_CALENDAR_KEY})

Opener = Callable[[str], AbstractContextManager[BinaryIO]]


class ChinaEtfDailyProvider:
    """File-only registration over published revisions; nothing is acquired."""

    provider_id = PROVIDER_ID
    transports: tuple[Transport, ...] = ("file",)
    published_only = True
    single_revision = True
    receipt_name = RECEIPT
    capabilities = (
        CapabilityDeclaration(
            capability_id=DAILY_BARS,
            schema_version=_SCHEMA,
            source=_SOURCE,
            history_mode="by_date",
        ),
        CapabilityDeclaration(
            capability_id=TRADING_CALENDAR,
            schema_version=_SCHEMA,
            source=_SOURCE,
            history_mode="by_date",
        ),
    )

    @staticmethod
    def compatible(revision: AdmittedRevision) -> bool:
        record = revision.record
        return (record.source, record.schema_version) == (_SOURCE, _SCHEMA) and (
            record.capability_id in (DAILY_BARS, TRADING_CALENDAR)
        )

    @staticmethod
    def coverage(revision: AdmittedRevision) -> Coverage:
        if revision.record.capability_id == DAILY_BARS:
            cells = frozenset(
                CoverageCell(DAILY_BARS, day, symbol)
                for symbol, day in _from_revision(revision).closes
            )
        else:
            cells = frozenset(
                CoverageCell(TRADING_CALENDAR, day, None) for day in _from_revision(revision).days
            )
        return Coverage(_SOURCE, _SCHEMA, cells, True)

    @staticmethod
    def iter_events(
        revision: AdmittedRevision, capability: str
    ) -> Iterator[tuple[CoverageCell, datetime, dict[str, Any]]]:
        yield from ChinaEtfDailyProvider.iter_events_scoped(
            revision, capability, cells=ChinaEtfDailyProvider.coverage(revision).cells
        )

    @staticmethod
    def iter_events_scoped(
        revision: AdmittedRevision, capability: str, *, cells: frozenset[CoverageCell]
    ) -> Iterator[tuple[CoverageCell, datetime, dict[str, Any]]]:
        if capability == DAILY_BARS:
            frozen = _from_revision(revision)
            for symbol, day in sorted(frozen.closes, key=lambda key: (key[1], key[0])):
                cell = CoverageCell(DAILY_BARS, day, symbol)
                if cell in cells:
                    moment = datetime.combine(day, CLOSE, UTC)
                    stamp = moment.isoformat()
                    yield (
                        cell,
                        moment,
                        {
                            "day": day.isoformat(),
                            "subject": symbol,
                            "symbol": symbol,
                            "asset_type": "ETF",
                            "timestamp": stamp,
                            "known_at": stamp,
                            "close": frozen.closes[(symbol, day)],
                            "volume": frozen.volumes[(symbol, day)],
                        },
                    )
        elif capability == TRADING_CALENDAR:
            for day, trading in _calendar_rows(revision):
                cell = CoverageCell(TRADING_CALENDAR, day, None)
                if cell in cells:
                    moment = datetime.combine(day, time.min, UTC)
                    yield (
                        cell,
                        moment,
                        {
                            "trade_date": day,
                            "is_trading": trading,
                            "day": day,
                            "timestamp": moment,
                        },
                    )
        else:
            raise ValueError("unsupported capability")

    @staticmethod
    def validate_daily_universe(config: Mapping[str, Any]) -> bool:
        """Admit the exact declared universe over one pinned, verified daily revision."""
        if not isinstance(config, Mapping):
            return False
        universe = config.get("universe")
        dal = config.get("dal")
        sources = dal.get("sources", {}) if isinstance(dal, Mapping) else {}
        if (
            not isinstance(universe, list)
            or [item.get("symbol") if isinstance(item, Mapping) else None for item in universe]
            != list(POOL)
            or not isinstance(sources, Mapping)
            or list(sources.get(DAILY_BARS, ())) != [PROVIDER_ID]
        ):
            return False
        try:
            daily_terms(config)
        except (ValueError, OSError, DalHostError):
            return False
        return True

    @staticmethod
    def daily_terms(
        config: Mapping[str, Any],
    ) -> tuple[dict[str, date], dict[tuple[date, str], dict[str, Any]]]:
        """The dated listings and security events a strategy source carries; see ``daily_terms``."""
        return daily_terms(config)


DAL_PROVIDERS = {PROVIDER_ID: ChinaEtfDailyProvider}


def daily_terms(
    config: Mapping[str, Any],
) -> tuple[dict[str, date], dict[tuple[date, str], dict[str, Any]]]:
    """Return the dated listings and the complete security-event table of the pinned revision."""
    frozen = _from_revision(_admit(config, DAILY_BARS))
    return dict(frozen.listing), {key: dict(action) for key, action in frozen.terms.items()}


def publish_frozen_revision(
    lake: Path, notices: Path, destination: Path
) -> dict[str, RevisionRecord]:
    """Validate one private copy of the frozen input, then publish both revisions from it."""
    lake, notices, destination = Path(lake), Path(notices), Path(destination)
    sources = _lake_files(lake) + _notice_files(notices)
    destination.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".frozen-input-", dir=destination.parent) as tmp:
        snapshot = Path(tmp)
        for source, relative in sources:
            target = snapshot / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)
        frozen_lake, frozen_notices = snapshot / _LAKE, snapshot / _NOTICES
        frozen = _load(_source_opener(frozen_lake, frozen_notices), _paths(sources), DAILY_BARS)
        staging = _Staging(frozen_lake, frozen_notices)
        records = {
            DAILY_BARS: publish_revision(
                staging,
                DAILY_BARS,
                Window(
                    start=min(day for _, day in frozen.closes),
                    end=max(day for _, day in frozen.closes),
                ),
                destination / DAILY_BARS,
                receipt_name=RECEIPT,
            ),
            TRADING_CALENDAR: publish_revision(
                staging,
                TRADING_CALENDAR,
                Window(start=frozen.days[0], end=frozen.days[-1]),
                destination / TRADING_CALENDAR,
                receipt_name=RECEIPT,
            ),
        }
    shared = {
        entry.path: entry.digest
        for entry in records[DAILY_BARS].files
        if entry.path.startswith(f"{_CALENDAR_KEY}/")
    }
    if shared != {entry.path: entry.digest for entry in records[TRADING_CALENDAR].files}:
        raise ValueError("revisions do not share one trading calendar")
    return records


@dataclass(frozen=True)
class _Frozen:
    days: tuple[date, ...]
    trading: frozenset[date]
    closes: dict[tuple[str, date], float]
    volumes: dict[tuple[str, date], int | float]
    listing: dict[str, date]
    halts: frozenset[tuple[str, date]]
    terms: dict[tuple[date, str], dict[str, Any]]


@dataclass(frozen=True)
class _Staging:
    """The DAL staging protocol: every written revision is validated from its sources."""

    lake: Path
    notices: Path

    def export(self, capability: str, window: Window | None, out_dir: Path) -> RevisionRecord:
        if window is None:
            raise ValueError("a dated window is required")
        if capability == DAILY_BARS:
            sources = _lake_files(self.lake) + _notice_files(self.notices)
        elif capability == TRADING_CALENDAR:
            sources = _lake_files(self.lake, (TRADING_CALENDAR,))
        else:
            raise ValueError("unsupported capability")
        _load(_source_opener(self.lake, self.notices), _paths(sources), capability)
        files = []
        for source, relative in sources:
            target = out_dir / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)
            with target.open("rb") as stream:
                digest = hashlib.file_digest(stream, "sha256").hexdigest()
            files.append(
                RevisionFile(path=relative.as_posix(), digest=digest, size=target.stat().st_size)
            )
        digest = RevisionRecord.compute_content_digest(capability, _SCHEMA, _SOURCE, tuple(files))
        return RevisionRecord(
            capability_id=capability,
            schema_version=_SCHEMA,
            source=_SOURCE,
            revision_id=f"{capability}:{digest}",
            content_digest=digest,
            files=tuple(files),
            window=RevisionWindow(start=window.start, end=window.end),
        )


def _admit(config: Mapping[str, Any], capability: str) -> AdmittedRevision:
    dal = config.get("dal")
    revisions = dal.get("revisions", {}) if isinstance(dal, Mapping) else {}
    pinned = revisions.get(capability) if isinstance(revisions, Mapping) else None
    if (
        isinstance(pinned, (str, bytes))
        or not isinstance(pinned, Sequence)
        or len(pinned) != 1
        or not isinstance(pinned[0], (str, Path))
    ):
        raise ValueError(f"exactly one pinned {capability} revision is required")
    root = Path(pinned[0])
    if not root.is_absolute():
        raise ValueError("pinned revision paths must be absolute")
    revision = admit_receipt_file(root, RECEIPT)
    if not ChinaEtfDailyProvider.compatible(revision):
        raise ValueError("revision is not a published frozen revision")
    if revision.record.capability_id != capability:
        raise ValueError(f"pinned revision is not a {capability} revision")
    return revision


def _from_revision(revision: AdmittedRevision) -> _Frozen:
    if not ChinaEtfDailyProvider.compatible(revision):
        raise ValueError("revision is not a published frozen revision")
    return _load(
        revision.open_verified,
        [entry.path for entry in revision.record.files],
        revision.record.capability_id,
    )


def _calendar_rows(revision: AdmittedRevision) -> Iterator[tuple[date, bool]]:
    frozen = _from_revision(revision)
    for day in frozen.days:
        yield day, day in frozen.trading


def _paths(sources: Sequence[tuple[Path, PurePosixPath]]) -> list[str]:
    return [relative.as_posix() for _, relative in sources]


def _lake_files(
    lake: Path, datasets: Sequence[str] = _DATASETS
) -> list[tuple[Path, PurePosixPath]]:
    files = []
    for dataset in datasets:
        root = lake / dataset
        if root.is_symlink() or not root.is_dir():
            raise ValueError(f"missing lake dataset {dataset}")
        found = sorted(root.rglob("*.parquet"))
        if not found:
            raise ValueError(f"empty lake dataset {dataset}")
        for path in found:
            if path.is_symlink() or not path.is_file():
                raise ValueError("linked or irregular lake file")
            files.append((path, PurePosixPath(_LAKE, dataset, *path.relative_to(root).parts)))
    return files


def _notice_files(notices: Path) -> list[tuple[Path, PurePosixPath]]:
    files = []
    for symbol in POOL:
        name = f"{NATIVE[symbol].split('.')[0]}.html"
        path = notices / name
        if path.is_symlink() or not path.is_file():
            raise ValueError("missing archived distribution page")
        files.append((path, PurePosixPath(_NOTICES, name)))
    return files


def _source_opener(lake: Path, notices: Path) -> Opener:
    def open_file(relative: str) -> AbstractContextManager[BinaryIO]:
        parts = PurePosixPath(relative).parts
        if parts[:1] == (_NOTICES,) and len(parts) == 2:
            path = notices / parts[1]
        elif parts[:1] == (_LAKE,) and len(parts) >= 3 and parts[1] in _DATASETS:
            path = lake.joinpath(*parts[1:])
        else:
            raise ValueError("unexpected frozen input path")
        if path.is_symlink() or not path.is_file():
            raise ValueError("missing or linked frozen input")
        return closing(path.open("rb"))

    return open_file


def _rows(opener: Opener, paths: Sequence[str]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for path in paths:
        with opener(path) as stream:
            rows.extend(pq.read_table(stream).to_pylist())
    return rows


def _load(opener: Opener, paths: Sequence[str], capability: str) -> _Frozen:
    groups: dict[str, list[str]] = {}
    for path in paths:
        parts = PurePosixPath(path).parts
        if ".." in parts or PurePosixPath(path).is_absolute():
            raise ValueError("unsafe revision path")
        if parts[:1] == (_NOTICES,) and len(parts) == 2:
            key = _NOTICES
        elif len(parts) >= 3 and parts[0] == _LAKE and parts[1] in _DATASETS:
            key = f"{_LAKE}/{parts[1]}"
        else:
            raise ValueError("unexpected revision layout")
        groups.setdefault(key, []).append(path)
    days, trading = _calendar(opener, groups.get(_CALENDAR_KEY, ()))
    if capability == TRADING_CALENDAR:
        if set(groups) != _CALENDAR_LAYOUT:
            raise ValueError("unexpected calendar revision layout")
        return _Frozen(days, trading, {}, {}, {}, frozenset(), {})
    if capability != DAILY_BARS or set(groups) != _DAILY_LAYOUT:
        raise ValueError("unexpected daily revision layout")
    listing = _instruments(opener, groups[f"{_LAKE}/instruments"])
    halts = _halts(opener, groups[f"{_LAKE}/trading_status"], trading)
    closes, volumes = _bars(opener, groups[f"{_LAKE}/daily_bars"], trading, listing, halts)
    distributions = _distributions(opener, groups[_NOTICES], trading)
    _check_prices(closes, trading, listing, halts, distributions)
    return _Frozen(days, trading, closes, volumes, listing, halts, _terms(distributions, halts))


def _calendar(opener: Opener, paths: Sequence[str]) -> tuple[tuple[date, ...], frozenset[date]]:
    flags: dict[date, bool] = {}
    for row in _rows(opener, paths):
        day, trading = row.get("trade_date"), row.get("is_trading")
        if type(day) is not date or type(trading) is not bool or day in flags:
            raise ValueError("invalid or duplicate trading calendar row")
        flags[day] = trading
    days = tuple(sorted(flags))
    if not days or days[-1] - days[0] != timedelta(days=len(days) - 1):
        raise ValueError("trading calendar is not contiguous")
    if days[0] > START or days[-1] < END:
        raise ValueError("trading calendar does not cover the frozen window")
    return days, frozenset(day for day in days if flags[day])


def _instruments(opener: Opener, paths: Sequence[str]) -> dict[str, date]:
    recorded: dict[str, date] = {}
    for row in _rows(opener, paths):
        native, day, kind, delisted = (
            row.get("symbol"),
            row.get("list_date"),
            row.get("asset_type"),
            row.get("delist_date"),
        )
        if native not in _LOGICAL or native in recorded:
            raise ValueError("unexpected or duplicate instrument")
        if (
            kind != "etf"
            or type(day) is not date
            or (delisted is not None and type(delisted) is not date)
        ):
            raise ValueError("invalid instrument record")
        if delisted is not None and delisted <= END:
            raise ValueError("an instrument delists inside the frozen window")
        recorded[native] = day
    if set(recorded) != set(NATIVE.values()):
        raise ValueError("instruments do not match the declared pool")
    listing = {}
    for symbol in POOL:
        first = LISTING.get(symbol, START)
        if recorded[NATIVE[symbol]] > first or (
            symbol in LISTING and recorded[NATIVE[symbol]] != first
        ):
            raise ValueError(f"listing date differs from the declaration for {symbol}")
        listing[symbol] = first
    return listing


def _halts(
    opener: Opener, paths: Sequence[str], trading: frozenset[date]
) -> frozenset[tuple[str, date]]:
    seen: set[tuple[str, date]] = set()
    halts: set[tuple[str, date]] = set()
    for row in _rows(opener, paths):
        native, day, trading_flag = row.get("symbol"), row.get("trade_date"), row.get("is_trading")
        if native not in _LOGICAL or type(day) is not date or type(trading_flag) is not bool:
            raise ValueError("invalid trading status row")
        key = (_LOGICAL[native], day)
        if key in seen:
            raise ValueError("duplicate trading status row")
        seen.add(key)
        if trading_flag is False:
            if day not in trading:
                raise ValueError("a halt falls on a non-session")
            halts.add(key)
    if halts != {(symbol, day) for symbol, days in HALTS.items() for day in days}:
        raise ValueError("trading status differs from the declared halts")
    return frozenset(halts)


def _bars(
    opener: Opener,
    paths: Sequence[str],
    trading: frozenset[date],
    listing: dict[str, date],
    halts: frozenset[tuple[str, date]],
) -> tuple[dict[tuple[str, date], float], dict[tuple[str, date], int | float]]:
    closes: dict[tuple[str, date], float] = {}
    volumes: dict[tuple[str, date], int | float] = {}
    for row in _rows(opener, paths):
        native, day = row.get("symbol"), row.get("trade_date")
        close, volume = row.get("close"), row.get("volume")
        if not isinstance(native, str) or native not in _LOGICAL or type(day) is not date:
            raise ValueError("invalid daily bar")
        key = (_LOGICAL[native], day)
        if key in closes:
            raise ValueError("duplicate daily bar")
        if (
            isinstance(close, bool)
            or not isinstance(close, (int, float))
            or not isfinite(close)
            or close <= 0
        ):
            raise ValueError("invalid close")
        if (
            isinstance(volume, bool)
            or not isinstance(volume, (int, float))
            or not isfinite(volume)
            or volume < 0
        ):
            raise ValueError("invalid volume")
        closes[key] = float(close)
        volumes[key] = volume
    expected = {
        (symbol, day)
        for symbol in POOL
        for day in trading
        if day >= listing[symbol] and (symbol, day) not in halts
    }
    if closes.keys() != expected:
        raise ValueError("daily bars differ from the listed sessions less the declared halts")
    for symbol, first in LISTING.items():
        if min(day for held, day in closes if held == symbol) != first:
            raise ValueError("first bar differs from the declared listing date")
    return closes, volumes


def _distributions(
    opener: Opener, paths: Sequence[str], trading: frozenset[date]
) -> tuple[tuple[str, date, date, float, date], ...]:
    pages = {PurePosixPath(path).name: path for path in paths}
    if len(pages) != len(paths) or set(pages) != {
        f"{NATIVE[symbol].split('.')[0]}.html" for symbol in POOL
    }:
        raise ValueError("archived distribution pages do not match the pool")
    # The record date is the session before the ex-date, across weekends and holidays.
    sessions = tuple(sorted(trading))
    order = {day: index for index, day in enumerate(sessions)}
    found: list[tuple[str, date, date, float, date]] = []
    for symbol, count in zip(POOL, DISTRIBUTION_COUNTS, strict=True):
        ticker = NATIVE[symbol].split(".")[0]
        with opener(pages[f"{ticker}.html"]) as stream:
            text = " ".join(re.sub(r"<[^>]+>", " ", stream.read().decode("utf-8")).split())
        if "权益登记日" not in text or ticker not in text:
            raise ValueError(f"review the archived distribution page for {symbol}")
        rows = [
            (record, date.fromisoformat(ex), float(amount) / 10, date.fromisoformat(pay))
            for record, ex, amount, pay in _DISTRIBUTION_ROW.findall(text)
            if START <= date.fromisoformat(ex) <= END
        ]
        if len(rows) != count:
            raise ValueError("distribution count differs from the declaration")
        seen: set[date] = set()
        for record, ex, cash, pay in rows:
            record_day = date.fromisoformat(record)
            if ex in seen or not cash > 0 or ex not in trading or pay not in trading or pay < ex:
                raise ValueError("duplicate or malformed distribution")
            seen.add(ex)
            if order[ex] == 0 or sessions[order[ex] - 1] != record_day:
                raise ValueError("record date is not the session before the ex-date")
            found.append((symbol, record_day, ex, cash, pay))
    if sorted((s, r, e, round(c, 6), p) for s, r, e, c, p in found) != sorted(_FROZEN):
        raise ValueError("distributions differ from the frozen table")
    return tuple(found)


def _check_prices(
    closes: dict[tuple[str, date], float],
    trading: frozenset[date],
    listing: dict[str, date],
    halts: frozenset[tuple[str, date]],
    distributions: tuple[tuple[str, date, date, float, date], ...],
) -> None:
    dividends = {(symbol, ex): cash for symbol, _, ex, cash, _ in distributions}
    splits = {(symbol, day): ratio for (day, symbol), ratio in CONVERSIONS.items()}
    if any(key not in closes for key in dividends) or any(key not in closes for key in splits):
        raise ValueError("a dated term does not fall on a raw bar")
    previous: dict[str, float] = {}
    for day in sorted(trading):
        for symbol in POOL:
            key = (symbol, day)
            if day < listing[symbol] or key in halts:
                continue
            close = closes[key]
            if symbol in previous:
                basis = previous[symbol] - dividends.get(key, 0.0)
                if basis <= 0:
                    raise ValueError(f"ex-dividend close is not positive for {symbol} on {day}")
                if abs(close * splits.get(key, 1.0) / basis - 1.0) > PRICE_TOLERANCE:
                    raise ValueError(f"unexplained price change for {symbol} on {day}")
            previous[symbol] = close


def _terms(
    distributions: tuple[tuple[str, date, date, float, date], ...],
    halts: frozenset[tuple[str, date]],
) -> dict[tuple[date, str], dict[str, Any]]:
    terms: dict[tuple[date, str], dict[str, Any]] = {}
    actions = [
        ((ex, symbol), {"dividend": cash, "payment": pay.isoformat()})
        for symbol, _, ex, cash, pay in distributions
    ]
    actions += [((day, symbol), {"tradable": False}) for symbol, day in halts]
    actions += [
        ((day, symbol), {"split": ratio, "round_up": (day, symbol) in ROUND_UP})
        for (day, symbol), ratio in CONVERSIONS.items()
    ]
    for key, action in actions:
        if key in terms:
            raise ValueError("conflicting security events")
        terms[key] = action
    return terms


__all__ = [
    "CONVERSIONS",
    "DAILY_BARS",
    "DAL_PROVIDERS",
    "DISTRIBUTIONS",
    "HALTS",
    "LISTING",
    "NATIVE",
    "POOL",
    "PROVIDER_ID",
    "RECEIPT",
    "TRADING_CALENDAR",
    "ChinaEtfDailyProvider",
    "daily_terms",
    "publish_frozen_revision",
]
