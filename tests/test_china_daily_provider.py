"""Synthetic checks for the frozen China ETF provider; no market data is read."""

from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path, PurePosixPath

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from joseph_dal import CoverageCell, discover_batch_providers, select_preflight
from joseph_dal.exceptions import RevisionVerificationError
from joseph_dal.verify import admit_receipt_file

from joseph_pilot.strategies.china_rotation import daily_provider as dp

FIRST, LAST = dp.START, dp.END
WEEKDAYS = tuple(
    FIRST + timedelta(days=offset)
    for offset in range((LAST - FIRST).days + 1)
    if (FIRST + timedelta(days=offset)).weekday() < 5
)
HALT_DAYS = {(day, symbol) for symbol, days in dp.HALTS.items() for day in days}
ROW_KEYS = {"day", "subject", "symbol", "asset_type", "timestamp", "known_at", "close", "volume"}


def _bars() -> list[dict[str, object]]:
    rows = []
    for symbol in dp.POOL:
        level = 10.0
        for day in WEEKDAYS:
            if day < dp.LISTING.get(symbol, dp.START) or (day, symbol) in HALT_DAYS:
                continue
            if (day, symbol) in dp.CONVERSIONS:
                level /= dp.CONVERSIONS[(day, symbol)]
            rows.append(
                {"symbol": dp.NATIVE[symbol], "trade_date": day, "close": level, "volume": 1000}
            )
    return rows


def _page(symbol: str, rows: list[tuple[str, str, float, str]]) -> str:
    ticker = dp.NATIVE[symbol].split(".")[0]
    body = "".join(
        f"<tr><td>{record}</td><td>{ex}</td><td>每10份派现金{cash * 10:.4f}元</td>"
        f"<td>{pay}</td></tr>"
        for record, ex, cash, pay in rows
    )
    return (
        f"<html><body><h2>{ticker} 分红</h2><table><tr><th>权益登记日</th><th>除息日</th>"
        f"<th>每份分红</th><th>派息日</th></tr>{body}</table></body></html>"
    )


def _rows(symbol: str) -> list[tuple[str, str, float, str]]:
    return [(record, ex, cash, pay) for s, record, ex, cash, pay in dp.DISTRIBUTIONS if s == symbol]


def _freeze_single_distribution(monkeypatch, row: tuple[str, str, str, float, str]) -> None:
    """Narrow the declaration to one distribution so a test sees a single ex-date."""
    table = (row,)
    monkeypatch.setattr(dp, "DISTRIBUTIONS", table)
    monkeypatch.setattr(dp, "DISTRIBUTION_COUNTS", (1, 0, 0, 0))
    monkeypatch.setattr(
        dp,
        "_FROZEN",
        tuple(
            (s, date.fromisoformat(r), date.fromisoformat(e), float(c), date.fromisoformat(p))
            for s, r, e, c, p in table
        ),
    )


class Lake:
    """A synthetic lake with the declared grid, terms and archived pages."""

    def __init__(self, root: Path):
        self.main = root / "main"
        self.notices = root / "events"
        self.destination = root / "frozen"
        self.write(
            "trading_calendar",
            [{"trade_date": day, "is_trading": day.weekday() < 5} for day in _days()],
        )
        self.write(
            "instruments",
            [
                {
                    "symbol": dp.NATIVE[symbol],
                    "name": symbol,
                    "exchange": "SH",
                    "asset_type": "etf",
                    "list_date": dp.LISTING.get(symbol, date(2013, 1, 4)),
                    "delist_date": None,
                }
                for symbol in dp.POOL
            ],
        )
        self.write(
            "trading_status",
            [
                {
                    "symbol": dp.NATIVE[symbol],
                    "trade_date": day,
                    "is_trading": False,
                    "status": "suspended",
                }
                for day, symbol in sorted(HALT_DAYS)
            ],
        )
        self.write("daily_bars", _bars())
        for symbol in dp.POOL:
            # One record after the window exercises the window filter.
            rows = [*_rows(symbol), ("2025-12-16", "2025-12-17", 0.08, "2025-12-22")]
            self.write_page(symbol, _page(symbol, rows))

    def write(self, dataset: str, rows: list[dict[str, object]]) -> None:
        path = self.main / dataset / "part.parquet"
        path.parent.mkdir(parents=True, exist_ok=True)
        pq.write_table(pa.Table.from_pylist(rows), path)

    def read(self, dataset: str) -> list[dict[str, object]]:
        return pq.read_table(self.main / dataset / "part.parquet").to_pylist()

    def write_page(self, symbol: str, text: str) -> None:
        self.notices.mkdir(parents=True, exist_ok=True)
        (self.notices / f"{dp.NATIVE[symbol].split('.')[0]}.html").write_text(
            text, encoding="utf-8"
        )

    def config(self, **dal: object) -> dict[str, object]:
        revisions = {key: [self.destination / key] for key in ("daily_bars", "trading_calendar")}
        return {
            "universe": [{"symbol": symbol, "name": symbol} for symbol in dp.POOL],
            "dal": {
                "sources": {"daily_bars": ["china_etf_daily"]},
                "revisions": revisions,
                **dal,
            },
        }


def _days() -> list[date]:
    return [FIRST + timedelta(days=offset) for offset in range((LAST - FIRST).days + 1)]


@pytest.fixture
def lake(tmp_path: Path) -> Lake:
    return Lake(tmp_path)


@pytest.fixture
def frozen(lake: Lake) -> tuple[Lake, dict[str, object]]:
    records = dp.publish_frozen_revision(lake.main, lake.notices, lake.destination)
    assert set(records) == {"daily_bars", "trading_calendar"}
    assert all(record.source == "china-etf-frozen" for record in records.values())
    return lake, lake.config()


def _expected_cells() -> set[tuple[str, date]]:
    return {
        (symbol, day)
        for symbol in dp.POOL
        for day in WEEKDAYS
        if day >= dp.LISTING.get(symbol, dp.START) and (day, symbol) not in HALT_DAYS
    }


def test_registration_and_dal_discovery():
    assert dp.DAL_PROVIDERS == {"china_etf_daily": dp.ChinaEtfDailyProvider}
    providers = discover_batch_providers([dp], provider_ids={"china_etf_daily"})
    registration = providers["china_etf_daily"]
    assert registration.provider is dp.ChinaEtfDailyProvider
    assert registration.transports == ("file",)
    assert set(registration.capabilities) == {"daily_bars", "trading_calendar"}


def test_terms_are_complete_and_typed(frozen):
    _, config = frozen
    provider = dp.ChinaEtfDailyProvider
    assert provider.validate_daily_universe(config) is True
    listings, terms = provider.daily_terms(config)
    assert listings == {symbol: dp.LISTING.get(symbol, dp.START) for symbol in dp.POOL}
    assert len(terms) == 28
    dividends = {key: a for key, a in terms.items() if "dividend" in a}
    assert len(dividends) == 22
    for (day, symbol), action in dividends.items():
        assert set(action) == {"dividend", "payment"}
        assert action["dividend"] == pytest.approx(
            next(
                cash
                for s, _, ex, cash, _ in dp.DISTRIBUTIONS
                if s == symbol and ex == day.isoformat()
            )
        )
        assert date.fromisoformat(action["payment"]) >= day
    halts = {key for key, a in terms.items() if a == {"tradable": False}}
    assert halts == HALT_DAYS
    splits = {key: a for key, a in terms.items() if "split" in a}
    assert {key: a["split"] for key, a in splits.items()} == dp.CONVERSIONS
    assert all(type(a["round_up"]) is bool for a in splits.values())
    assert {key for key, a in splits.items() if a["round_up"]} == dp.ROUND_UP
    assert all(
        set(a) <= {"tradable", "split", "dividend", "round_up", "payment"} for a in terms.values()
    )
    terms[(date(2020, 1, 2), "SSE.510050")] = {"split": 2}
    assert len(dp.daily_terms(config)[1]) == 28


def test_ex_dates_after_a_weekend_are_admitted(frozen):
    """Monday ex-dates take the Friday before as the record date, across the weekend."""
    _, config = frozen
    mondays = [ex for _, _, ex, _, _ in dp.DISTRIBUTIONS if date.fromisoformat(ex).weekday() == 0]
    assert len(mondays) >= 10
    records = {record for _, record, ex, _, _ in dp.DISTRIBUTIONS if ex in mondays}
    assert {date.fromisoformat(record).weekday() for record in records} == {4}
    _, terms = dp.daily_terms(config)
    assert {(date.fromisoformat(ex), s) for s, _, ex, _, _ in dp.DISTRIBUTIONS} <= set(terms)


def test_a_civil_day_record_date_is_refused(lake: Lake):
    """The civil day before a Monday ex-date is a Sunday, never the record date."""
    page = lake.notices / "510050.html"
    record, ex, cash, pay = _rows("SSE.510050")[0]
    assert date.fromisoformat(ex).weekday() == 0
    row = f"<tr><td>{record}</td><td>{ex}</td><td>每10份派现金{cash * 10:.4f}元</td><td>{pay}</td></tr>"
    shifted = row.replace(f"<td>{record}</td>", "<td>2024-12-01</td>", 1)
    page.write_text(page.read_text(encoding="utf-8").replace(row, shifted, 1), encoding="utf-8")
    with pytest.raises(ValueError, match="record date is not the session before the ex-date"):
        dp.publish_frozen_revision(lake.main, lake.notices, lake.destination)


def test_a_holiday_on_the_record_date_is_refused(lake: Lake):
    record = date(2024, 11, 29)
    lake.write(
        "trading_calendar",
        [{"trade_date": day, "is_trading": day.weekday() < 5 and day != record} for day in _days()],
    )
    lake.write("daily_bars", [row for row in _bars() if row["trade_date"] != record])
    with pytest.raises(ValueError, match="record date is not the session before the ex-date"):
        dp.publish_frozen_revision(lake.main, lake.notices, lake.destination)


def test_a_holiday_between_record_and_ex_dates_is_admitted(tmp_path, monkeypatch):
    """Record 2019-09-30 and ex-date 2019-10-08 straddle the National Day week."""
    _freeze_single_distribution(
        monkeypatch, ("SSE.510050", "2019-09-30", "2019-10-08", 0.05, "2019-10-10")
    )
    lake = Lake(tmp_path)
    holiday = {date(2019, 10, day) for day in range(1, 8)}
    lake.write(
        "trading_calendar",
        [
            {"trade_date": day, "is_trading": day.weekday() < 5 and day not in holiday}
            for day in _days()
        ],
    )
    lake.write("daily_bars", [row for row in _bars() if row["trade_date"] not in holiday])
    records = dp.publish_frozen_revision(lake.main, lake.notices, lake.destination)
    assert set(records) == {"daily_bars", "trading_calendar"}
    _, terms = dp.daily_terms(lake.config())
    assert terms[(date(2019, 10, 8), "SSE.510050")] == {"dividend": 0.05, "payment": "2019-10-10"}


def test_each_revision_carries_only_its_capability_files(frozen):
    """Two revisions from one input: the calendar files are the same bytes in both."""
    lake, _ = frozen
    daily = admit_receipt_file(lake.destination / "daily_bars", dp.RECEIPT).record
    calendar = admit_receipt_file(lake.destination / "trading_calendar", dp.RECEIPT).record
    calendar_files = {entry.path: entry.digest for entry in calendar.files}
    assert {PurePosixPath(path).parts[:2] for path in calendar_files} == {
        ("lake", "trading_calendar")
    }
    assert any(entry.path.startswith("notices/") for entry in daily.files)
    shared = {e.path: e.digest for e in daily.files if e.path.startswith("lake/trading_calendar/")}
    assert shared == calendar_files
    assert daily.content_digest != calendar.content_digest


def test_a_calendar_revision_cannot_stand_in_for_the_daily_pin(frozen):
    lake, config = frozen
    dal = config["dal"]
    assert isinstance(dal, dict)
    dal["revisions"]["daily_bars"] = [lake.destination / "trading_calendar"]
    assert dp.ChinaEtfDailyProvider.validate_daily_universe(config) is False
    with pytest.raises(ValueError, match="not a daily_bars revision"):
        dp.daily_terms(config)


def test_publication_reads_one_private_copy_of_the_input(lake: Lake, monkeypatch):
    """A source edited after the first revision lands cannot leak into the second."""
    original = lake.read("trading_calendar")
    publish = dp.publish_revision

    def mutate_after_daily(staging, capability, window, destination, *, receipt_name):
        record = publish(staging, capability, window, destination, receipt_name=receipt_name)
        if capability == dp.DAILY_BARS:
            rows = lake.read("trading_calendar")
            rows[1]["is_trading"] = False  # a closure that stays contiguous and covering
            lake.write("trading_calendar", rows)
        return record

    monkeypatch.setattr(dp, "publish_revision", mutate_after_daily)
    records = dp.publish_frozen_revision(lake.main, lake.notices, lake.destination)
    shared = {
        e.path: e.digest
        for e in records["daily_bars"].files
        if e.path.startswith("lake/trading_calendar/")
    }
    assert shared == {e.path: e.digest for e in records["trading_calendar"].files}
    published = pq.read_table(
        lake.destination / "trading_calendar/lake/trading_calendar/part.parquet"
    ).to_pylist()
    assert published == original != lake.read("trading_calendar")


def test_dal_pinned_preflight_streams_the_grid(frozen, tmp_path):
    _, config = frozen
    providers = discover_batch_providers([dp], provider_ids={"china_etf_daily"})
    root = Path(config["dal"]["revisions"]["daily_bars"][0]).resolve()  # type: ignore[index]
    revision = admit_receipt_file(root, dp.RECEIPT)
    assert dp.ChinaEtfDailyProvider.compatible(revision) is True
    coverage = dp.ChinaEtfDailyProvider.coverage(revision)
    assert {(c.symbol, c.day) for c in coverage.cells} == _expected_cells()
    assert (coverage.source, coverage.schema_version, coverage.supported) == (
        "china-etf-frozen",
        "1",
        True,
    )
    provider_id, result = select_preflight(
        coverage.cells, ["china_etf_daily"], providers, work_dir=tmp_path, revisions=(root,)
    )
    assert provider_id == "china_etf_daily"
    assert len(result.revisions) == 1
    scoped = result.revisions[0]
    events = list(
        dp.ChinaEtfDailyProvider.iter_events_scoped(
            scoped.revision, "daily_bars", cells=scoped.scope
        )
    )
    assert len(events) == len(_expected_cells())
    stamps = [stamp for _, stamp, _ in events]
    assert stamps == sorted(stamps)
    close = datetime.combine(WEEKDAYS[0], time(7, 0), UTC)
    first = events[0]
    assert first[0] == CoverageCell("daily_bars", WEEKDAYS[0], "SSE.510050")
    assert first[1] == close
    assert set(first[2]) == ROW_KEYS
    assert first[2]["timestamp"] == first[2]["known_at"] == close.isoformat()
    assert first[2]["subject"] == first[2]["symbol"] == "SSE.510050"
    assert first[2]["asset_type"] == "ETF"
    assert first[2]["close"] == 10.0 and first[2]["volume"] == 1000
    assert {(row["symbol"], date.fromisoformat(row["day"])) for _, _, row in events} == (
        _expected_cells()
    )
    # A scoped read yields only the requested cells.
    some = frozenset({CoverageCell("daily_bars", date(2015, 4, 15), "SSE.510500")})
    rows = [
        row
        for _, _, row in dp.ChinaEtfDailyProvider.iter_events_scoped(
            revision, "daily_bars", cells=some
        )
    ]
    assert [row["close"] for row in rows] == [pytest.approx(10.0 / 0.28032483)]


def test_calendar_revision_streams_every_day(frozen, tmp_path):
    _, config = frozen
    providers = discover_batch_providers([dp], provider_ids={"china_etf_daily"})
    root = Path(config["dal"]["revisions"]["trading_calendar"][0]).resolve()  # type: ignore[index]
    cells = {CoverageCell("trading_calendar", day, None) for day in _days()}
    provider_id, result = select_preflight(
        cells, ["china_etf_daily"], providers, work_dir=tmp_path, revisions=(root,)
    )
    assert provider_id == "china_etf_daily"
    events = list(
        dp.ChinaEtfDailyProvider.iter_events(result.revisions[0].revision, "trading_calendar")
    )
    assert [cell.day for cell, _, _ in events] == _days()
    assert all(stamp == datetime.combine(cell.day, time.min, UTC) for cell, stamp, _ in events)  # type: ignore[arg-type]
    assert {row["is_trading"] for _, _, row in events} == {True, False}
    assert sum(row["is_trading"] for _, _, row in events) == len(WEEKDAYS)
    assert {row["day"] for _, _, row in events if row["is_trading"]} == set(WEEKDAYS)


def test_publishing_twice_keeps_the_same_records(frozen):
    lake, _ = frozen
    again = dp.publish_frozen_revision(lake.main, lake.notices, lake.destination)
    first = admit_receipt_file(lake.destination / "daily_bars", dp.RECEIPT).record
    assert again["daily_bars"] == first


@pytest.mark.parametrize(
    ("mutate", "message"),
    [
        ("delete_record", "distribution count differs"),
        ("extra_record", "distribution count differs"),
        ("alter_amount", "distributions differ from the frozen table"),
        ("duplicate_record", "duplicate or malformed distribution"),
        ("drop_page", "missing archived distribution page"),
    ],
)
def test_damaging_a_page_is_refused(lake: Lake, mutate: str, message: str):
    page = lake.notices / "510050.html"
    text = page.read_text(encoding="utf-8")
    record, ex, cash, pay = _rows("SSE.510050")[0]
    row = f"<tr><td>{record}</td><td>{ex}</td><td>每10份派现金{cash * 10:.4f}元</td><td>{pay}</td></tr>"
    if mutate == "delete_record":
        page.write_text(text.replace(row, "", 1), encoding="utf-8")
    elif mutate == "extra_record":
        page.write_text(text + row, encoding="utf-8")
    elif mutate == "alter_amount":
        page.write_text(
            text.replace(f"{cash * 10:.4f}", f"{cash * 10 + 0.01:.4f}", 1), encoding="utf-8"
        )
    elif mutate == "duplicate_record":
        # The declared count still holds, so only the duplicate guard can refuse.
        other = _rows("SSE.510050")[1]
        twin = f"<tr><td>{other[0]}</td><td>{other[1]}</td><td>每10份派现金{other[2] * 10:.4f}元</td><td>{other[3]}</td></tr>"
        page.write_text(text.replace(twin, row, 1), encoding="utf-8")
    else:
        page.unlink()
    with pytest.raises(ValueError, match=message):
        dp.publish_frozen_revision(lake.main, lake.notices, lake.destination)


@pytest.mark.parametrize(
    ("dataset", "change", "message"),
    [
        ("trading_status", "drop_halt", "trading status differs from the declared halts"),
        ("instruments", "shift_listing", "listing date differs from the declaration"),
        ("daily_bars", "drop_bar", "daily bars differ from the listed sessions"),
        ("daily_bars", "bar_on_halt", "daily bars differ from the listed sessions"),
        ("daily_bars", "price_jump", "unexplained price change"),
        ("daily_bars", "duplicate_bar", "duplicate daily bar"),
        ("daily_bars", "zero_close", "invalid close"),
        ("trading_calendar", "gap", "trading calendar is not contiguous"),
    ],
)
def test_damaging_the_lake_is_refused(lake: Lake, dataset: str, change: str, message: str):
    rows = lake.read(dataset)
    if change == "drop_halt":
        rows = rows[1:]
    elif change == "shift_listing":
        next(r for r in rows if r["symbol"] == "512100.SH")["list_date"] = date(2016, 11, 7)
    elif change == "drop_bar":
        rows = rows[1:]
    elif change == "bar_on_halt":
        rows.append({**rows[0], "symbol": "510500.SH", "trade_date": date(2015, 4, 13)})
    elif change == "price_jump":
        rows[5]["close"] = 15.0
    elif change == "duplicate_bar":
        rows.append(dict(rows[3]))
    elif change == "zero_close":
        rows[2]["close"] = 0.0
    else:
        rows = [row for row in rows if row["trade_date"] != date(2019, 6, 3)]
    lake.write(dataset, rows)
    with pytest.raises(ValueError, match=message):
        dp.publish_frozen_revision(lake.main, lake.notices, lake.destination)


EX = date(2024, 12, 2)  # 510050's latest declared distribution
EX_ROW = ("SSE.510050", "2024-11-29", "2024-12-02", 0.055, "2024-12-05")
CASH = float("0.5500") / 10  # the page amount as the provider parses it


def _level_close(symbol: str, before: float, on_ex: float, after: float) -> list[dict[str, object]]:
    rows = []
    for row in _bars():
        if row["symbol"] == symbol:
            row["close"] = (
                before if row["trade_date"] < EX else on_ex if row["trade_date"] == EX else after
            )
        rows.append(row)
    return rows


def test_an_ex_date_drop_by_the_dividend_is_admitted(tmp_path, monkeypatch):
    """The ex-date close may fall by today's dividend: the basis is the ex-dividend prior close."""
    _freeze_single_distribution(monkeypatch, EX_ROW)
    lake = Lake(tmp_path)
    lake.write("daily_bars", _level_close("510050.SH", 0.4, 0.4 - CASH, 0.4 - CASH))
    records = dp.publish_frozen_revision(lake.main, lake.notices, lake.destination)
    assert set(records) == {"daily_bars", "trading_calendar"}


def test_an_ex_date_rise_against_the_ex_dividend_close_is_refused(tmp_path, monkeypatch):
    """+10% against the raw prior close is +23.6% against the ex-dividend basis."""
    _freeze_single_distribution(monkeypatch, EX_ROW)
    lake = Lake(tmp_path)
    lake.write("daily_bars", _level_close("510050.SH", 0.5, 0.55, 0.5))
    with pytest.raises(ValueError, match="unexplained price change"):
        dp.publish_frozen_revision(lake.main, lake.notices, lake.destination)


@pytest.mark.parametrize("level", [CASH, 0.05])
def test_a_prior_close_that_does_not_cover_the_dividend_is_refused(
    tmp_path, monkeypatch, level: float
):
    _freeze_single_distribution(monkeypatch, EX_ROW)
    lake = Lake(tmp_path)
    lake.write("daily_bars", _level_close("510050.SH", level, max(level - CASH, 0.01), 0.01))
    with pytest.raises(ValueError, match="ex-dividend close is not positive"):
        dp.publish_frozen_revision(lake.main, lake.notices, lake.destination)


def test_a_split_on_a_dividend_date_is_refused(lake: Lake, monkeypatch):
    monkeypatch.setattr(dp, "CONVERSIONS", {(EX, "SSE.510050"): 1.0, **dp.CONVERSIONS})
    with pytest.raises(ValueError, match="conflicting security events"):
        dp.publish_frozen_revision(lake.main, lake.notices, lake.destination)


def test_tampering_a_published_revision_fails_verification(frozen):
    lake, config = frozen
    provider = dp.ChinaEtfDailyProvider
    assert provider.validate_daily_universe(config) is True
    page = lake.destination / "daily_bars" / "notices" / "510050.html"
    page.write_text(
        page.read_text(encoding="utf-8").replace("0.5500", "0.6500", 1), encoding="utf-8"
    )
    assert provider.validate_daily_universe(config) is False
    with pytest.raises(RevisionVerificationError, match="digest mismatch"):
        dp.daily_terms(config)


def test_changed_sources_cannot_republish_over_a_revision(frozen):
    lake, _ = frozen
    bars = lake.read("daily_bars")
    bars[0]["close"] = 11.0
    lake.write("daily_bars", bars)
    with pytest.raises(RevisionVerificationError, match="pin mismatch"):
        dp.publish_frozen_revision(lake.main, lake.notices, lake.destination)


@pytest.mark.parametrize(
    "damage",
    ["order", "missing", "two_sources", "other_source", "relative", "unpinned", "no_dal"],
)
def test_universe_and_pin_guards(frozen, damage: str):
    _, config = frozen
    dal = config["dal"]
    assert isinstance(dal, dict)
    if damage == "order":
        config["universe"] = [{"symbol": s, "name": s} for s in reversed(dp.POOL)]
    elif damage == "missing":
        config["universe"] = config["universe"][:3]  # type: ignore[index]
    elif damage == "two_sources":
        dal["sources"]["daily_bars"] = ["china_etf_daily", "china_etf_daily"]
    elif damage == "other_source":
        dal["sources"]["daily_bars"] = ["derived_daily_bars"]
    elif damage == "relative":
        dal["revisions"]["daily_bars"] = [Path("frozen/daily_bars")]
    elif damage == "unpinned":
        del dal["revisions"]["daily_bars"]
    else:
        del config["dal"]
    assert dp.ChinaEtfDailyProvider.validate_daily_universe(config) is False
    if damage in ("relative", "unpinned", "no_dal"):
        with pytest.raises(ValueError):
            dp.daily_terms(config)
    else:
        # The universe gate refuses; the pinned revision alone still yields the terms.
        assert len(dp.daily_terms(config)[1]) == 28


def test_string_paths_from_a_json_dump_are_accepted(frozen):
    _, config = frozen
    dal = config["dal"]
    assert isinstance(dal, dict)
    dal["revisions"] = {
        key: [str(path) for path in paths] for key, paths in dal["revisions"].items()
    }
    assert dp.ChinaEtfDailyProvider.validate_daily_universe(config) is True


def test_raw_rows_require_the_published_terms(frozen):
    lake, _ = frozen
    revision = admit_receipt_file(lake.destination / "daily_bars", dp.RECEIPT)
    _, _, row = next(iter(dp.ChinaEtfDailyProvider.iter_events(revision, "daily_bars")))
    assert set(row) == ROW_KEYS
    assert not {"dividend", "split", "payment", "round_up", "tradable"} & set(row)


def test_unsupported_capability_is_refused(frozen):
    lake, _ = frozen
    revision = admit_receipt_file(lake.destination / "daily_bars", dp.RECEIPT)
    with pytest.raises(ValueError, match="unsupported capability"):
        list(dp.ChinaEtfDailyProvider.iter_events(revision, "execution-costs"))
