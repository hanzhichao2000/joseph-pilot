from __future__ import annotations

import hashlib
import socket
import subprocess
from datetime import date
from pathlib import Path

import pandas as pd
import pyarrow.parquet as pq
import pytest
from joseph_api import RevisionFile, RevisionRecord
from joseph_dal import RevisionVerificationError

from joseph_pilot.manifest import Pin
from joseph_pilot.revision import RevisionData, attach_contracts, load_revision, resolve_expiry
from joseph_pilot.runtime import Settings, bootstrap

WINDOW = (date(2024, 1, 2), date(2024, 1, 5))


BARS = {
    "year=2024/month=1/data_0.parquet": [
        {"symbol": "IO2403C3500.CFE", "trade_date": date(2024, 1, 2), "settle": 91.4},
        {"symbol": "IO2403C3500.CFE", "trade_date": date(2024, 1, 3), "settle": 93.0},
    ]
}
CONTRACTS = {
    "part-0.parquet": [
        {
            "symbol": "IO2403C3500.CFE",
            "expiry_date": None,
            "expiry_month": date(2024, 3, 1),
            "option_type": "call",
            "strike": 3500.0,
            "multiplier": 100.0,
        }
    ]
}


def settings_for(root: Path) -> Settings:
    return Settings(mode="research", revision_root=root)


def test_load_revision_returns_rows_and_pin(make_revision, tmp_path: Path) -> None:
    record = make_revision(tmp_path, "option_bars", BARS)
    data = load_revision("option_bars", settings=settings_for(tmp_path))
    assert isinstance(data, RevisionData)
    assert data.rows["settle"].tolist() == [91.4, 93.0]
    assert data.record == record
    assert data.pin == Pin(
        revision_id="option_bars@lake:fake0001",
        window="2024-01-02..2024-01-05",
        content_digest=record.content_digest,
    )


def test_decodes_from_readable_handle_and_closes_it(
    make_revision, tmp_path: Path, monkeypatch
) -> None:
    record = make_revision(tmp_path, "option_bars", BARS)
    original = pq.read_table
    calls = []

    def checked(source, *args, **kwargs):
        assert callable(getattr(source, "read", None))
        calls.append(source)
        return original(source, *args, **kwargs)

    monkeypatch.setattr(pq, "read_table", checked)
    data = load_revision("option_bars", settings=settings_for(tmp_path), expected=record)
    assert len(calls) == 1
    assert calls[0].closed
    assert data.rows["settle"].tolist() == [91.4, 93.0]
    assert data.pin.content_digest == record.content_digest


def test_snapshots_all_parquet_bytes_before_decoding_in_order(
    make_revision, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from io import BytesIO

    from joseph_dal.verify import AdmittedRevision

    record = make_revision(
        tmp_path, "option_bars", {"b.parquet": [{"x": 2}], "a.parquet": [{"x": 1}]}
    )
    paths = [entry.path for entry in record.files]
    expected_bytes = [(tmp_path / path).read_bytes() for path in paths]
    events = []
    read_bytes = AdmittedRevision.read_bytes
    read_table = pq.read_table

    def track_snapshot(self, path):
        data = read_bytes(self, path)
        events.append(("snapshot", path, data))
        return data

    def track_decode(source, *args, **kwargs):
        assert isinstance(source, BytesIO)
        events.append(("decode", source.getvalue()))
        return read_table(source, *args, **kwargs)

    monkeypatch.setattr(AdmittedRevision, "read_bytes", track_snapshot)
    monkeypatch.setattr(pq, "read_table", track_decode)
    data = load_revision("option_bars", settings=settings_for(tmp_path), expected=record)

    assert events == [
        ("snapshot", paths[0], expected_bytes[0]),
        ("snapshot", paths[1], expected_bytes[1]),
        ("decode", expected_bytes[0]),
        ("decode", expected_bytes[1]),
    ]
    assert data.rows["x"].tolist() == [2, 1]


def test_decode_closes_snapshot_on_failure(make_revision, tmp_path: Path, monkeypatch) -> None:
    make_revision(tmp_path, "option_bars", BARS)
    handles = []

    def fail(source, *args, **kwargs):
        handles.append(source)
        raise ValueError("decode failed")

    monkeypatch.setattr(pq, "read_table", fail)
    with pytest.raises(ValueError, match="decode failed"):
        load_revision("option_bars", settings=settings_for(tmp_path))
    assert len(handles) == 1
    assert handles[0].closed


def test_decode_never_observes_in_place_modification(
    make_revision, tmp_path: Path, monkeypatch
) -> None:
    record = make_revision(tmp_path, "option_bars", BARS)
    path = tmp_path / "option_bars/year=2024/month=1/data_0.parquet"
    original = pq.read_table

    def mutate_then_decode(source, *args, **kwargs):
        path.write_bytes(b"corrupted")
        return original(source, *args, **kwargs)

    monkeypatch.setattr(pq, "read_table", mutate_then_decode)
    data = load_revision("option_bars", settings=settings_for(tmp_path), expected=record)
    assert data.rows["settle"].tolist() == [91.4, 93.0]


@pytest.mark.parametrize("failure", ["missing", "modified", "capability", "replacement"])
def test_rejects_before_decoding(make_revision, tmp_path: Path, monkeypatch, failure: str) -> None:
    frames = {"a.parquet": [{"x": 1}], "b.parquet": [{"x": 2}]}
    expected = make_revision(tmp_path, "option_bars", frames)
    if failure == "missing":
        (tmp_path / "option_bars/b.parquet").unlink()
    elif failure == "modified":
        (tmp_path / "option_bars/b.parquet").write_bytes(b"corrupted")
    elif failure == "capability":
        other = make_revision(tmp_path, "other", frames)
        (tmp_path / "option_bars.revision.json").write_text(other.to_json())
    else:
        make_revision(tmp_path, "option_bars", {"a.parquet": [{"x": 42}]})

    def forbidden(*args, **kwargs):
        pytest.fail("decoding must not occur")

    monkeypatch.setattr(pq, "read_table", forbidden)
    with pytest.raises((RevisionVerificationError, ValueError)):
        load_revision(
            "option_bars",
            settings=settings_for(tmp_path),
            expected=expected if failure == "replacement" else None,
        )


@pytest.mark.parametrize("changed", ["a.parquet", "b.parquet"])
def test_mutation_after_admission_rejected_before_any_decode(
    make_revision, tmp_path: Path, monkeypatch, changed: str
) -> None:
    from joseph_pilot import revision

    make_revision(tmp_path, "option_bars", {"a.parquet": [{"x": 1}], "b.parquet": [{"x": 2}]})
    admit = revision.admit_receipt_file

    def mutate_after_admission(*args, **kwargs):
        admitted = admit(*args, **kwargs)
        (tmp_path / "option_bars" / changed).write_bytes(b"corrupted")
        return admitted

    decoded = []
    original = pq.read_table

    def track(*args, **kwargs):
        decoded.append(True)
        return original(*args, **kwargs)

    monkeypatch.setattr(revision, "admit_receipt_file", mutate_after_admission)
    monkeypatch.setattr(pq, "read_table", track)
    with pytest.raises(RevisionVerificationError):
        load_revision("option_bars", settings=settings_for(tmp_path))
    assert not decoded


def test_requires_plain_parquet(make_revision, tmp_path: Path) -> None:
    add_coverage_file(tmp_path, make_revision(tmp_path, "option_bars", {}))
    with pytest.raises(ValueError, match="contains no Parquet data files"):
        load_revision("option_bars", settings=settings_for(tmp_path))


def add_coverage_file(root: Path, record: RevisionRecord) -> RevisionRecord:
    path = root / f"{record.capability_id}.coverage.json"
    path.write_text(
        '{"calendar_unverified": {"start": "2024-01-02", "end": "2024-01-02"}}',
        encoding="utf-8",
    )
    files = (
        *record.files,
        RevisionFile(
            path=path.relative_to(root).as_posix(),
            digest=hashlib.sha256(path.read_bytes()).hexdigest(),
            size=path.stat().st_size,
        ),
    )
    updated = record.model_copy(
        update={
            "files": files,
            "content_digest": RevisionRecord.compute_content_digest(
                record.capability_id, record.schema_version, record.source, files
            ),
        }
    )
    (root / f"{record.capability_id}.revision.json").write_text(updated.to_json(), encoding="utf-8")
    return updated


def test_load_revision_skips_coverage_json(make_revision, tmp_path: Path) -> None:
    record = add_coverage_file(tmp_path, make_revision(tmp_path, "option_bars", BARS))
    data = load_revision("option_bars", settings=settings_for(tmp_path))
    assert data.record == record
    assert data.rows.to_dict("records") == BARS["year=2024/month=1/data_0.parquet"]
    assert "calendar_unverified" not in data.rows.columns


def test_load_revision_rejects_receipt_without_parquet(make_revision, tmp_path: Path) -> None:
    add_coverage_file(tmp_path, make_revision(tmp_path, "option_bars", {}))
    with pytest.raises(ValueError, match="contains no Parquet data files"):
        load_revision("option_bars", settings=settings_for(tmp_path))


def test_missing_file_fails_by_name_before_any_read(
    make_revision, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    make_revision(tmp_path, "option_bars", BARS)
    (tmp_path / "option_bars/year=2024/month=1/data_0.parquet").unlink()

    def _no_read(*args: object, **kwargs: object) -> None:
        raise AssertionError("no parquet may be read before verification passes")

    monkeypatch.setattr(pq, "read_table", _no_read)
    with pytest.raises(RevisionVerificationError, match="data_0.parquet"):
        load_revision("option_bars", settings=settings_for(tmp_path))


def test_load_revision_makes_no_live_call(
    make_revision, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    make_revision(tmp_path, "option_bars", BARS)

    def _no_subprocess(*args: object, **kwargs: object) -> None:
        raise AssertionError("the reader never runs a subprocess")

    def _no_socket(*args: object, **kwargs: object) -> None:
        raise AssertionError("the reader never opens a socket")

    monkeypatch.setattr(subprocess, "run", _no_subprocess)
    monkeypatch.setattr(socket, "socket", _no_socket)
    data = load_revision("option_bars", settings=settings_for(tmp_path))
    assert len(data.rows) == 2


def test_load_revision_requires_the_root_variable(make_revision, tmp_path: Path) -> None:
    make_revision(tmp_path, "option_bars", BARS)
    with pytest.raises(RuntimeError, match="JOSEPH_PILOT_REVISION_ROOT"):
        load_revision("option_bars", settings=Settings(mode="research"))


def test_bootstrap_reads_the_root_variable(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("JOSEPH_PILOT_REVISION_ROOT", str(tmp_path))
    settings, _, _ = bootstrap()
    assert settings.revision_root == tmp_path


def test_attach_contracts_joins_on_symbol() -> None:
    bars = pd.DataFrame({"symbol": ["IO2403C3500.CFE", "IO2403C3500.CFE"], "settle": [91.4, 93.0]})
    contracts = pd.DataFrame(CONTRACTS["part-0.parquet"])
    joined = attach_contracts(bars, contracts)
    assert joined["expiry_month"].iloc[0] == date(2024, 3, 1)
    assert joined["multiplier"].iloc[0] == 100.0
    assert joined["option_type"].tolist() == ["call", "call"]
    assert joined["strike"].tolist() == [3500.0, 3500.0]
    assert len(joined) == 2


def test_attach_contracts_rejects_duplicate_symbols() -> None:
    bars = pd.DataFrame({"symbol": ["IO2403C3500.CFE"]})
    contracts = pd.DataFrame(CONTRACTS["part-0.parquet"] * 2)
    with pytest.raises(ValueError):
        attach_contracts(bars, contracts)


def test_attach_contracts_reports_bars_without_a_contract() -> None:
    bars = pd.DataFrame({"symbol": ["IO2403C3500.CFE"], "settle": [91.4]})
    contracts = pd.DataFrame(
        [
            {
                "symbol": "HO2311C2125.CFE",
                "expiry_date": None,
                "expiry_month": date(2023, 11, 1),
                "multiplier": 100.0,
            }
        ]
    )
    with pytest.raises(ValueError, match="IO2403C3500.CFE"):
        attach_contracts(bars, contracts)


def test_resolve_expiry_uses_the_source_date_or_the_third_friday() -> None:
    assert resolve_expiry(date(2026, 11, 20), date(2026, 11, 1), date(2026, 11, 20)) == date(
        2026, 11, 20
    )
    assert resolve_expiry(
        None, date(2024, 3, 1), date(2024, 3, 15), trading_calendar={date(2024, 3, 15): True}
    ) == date(2024, 3, 15)
    assert resolve_expiry(
        None, date(2024, 11, 1), date(2024, 11, 15), trading_calendar={date(2024, 11, 15): True}
    ) == date(2024, 11, 15)


def test_resolve_expiry_rolls_holiday_forward_using_calendar() -> None:
    calendar = {
        date(2024, 3, 15): False,
        date(2024, 3, 16): False,
        date(2024, 3, 17): False,
        date(2024, 3, 18): True,
    }
    assert resolve_expiry(
        None, date(2024, 3, 1), date(2024, 3, 18), trading_calendar=calendar
    ) == date(2024, 3, 18)


def test_resolve_expiry_requires_complete_calendar() -> None:
    with pytest.raises(ValueError, match="calendar"):
        resolve_expiry(None, date(2024, 3, 1), date(2024, 3, 15), trading_calendar={})


def test_resolve_expiry_raises_on_disagreement() -> None:
    with pytest.raises(ValueError, match=r"2024-03-15.*2024-03-14"):
        resolve_expiry(
            None, date(2024, 3, 1), date(2024, 3, 14), trading_calendar={date(2024, 3, 15): True}
        )


@pytest.mark.parametrize("mutation", ["replace", "after_first_snapshot"])
def test_late_file_change_rejected_before_any_decode(
    make_revision, tmp_path, monkeypatch, mutation
):
    from joseph_dal.verify import AdmittedRevision

    from joseph_pilot import revision

    make_revision(tmp_path, "option_bars", {"a.parquet": [{"x": 1}], "b.parquet": [{"x": 2}]})
    target = tmp_path / "option_bars" / "b.parquet"
    admit = revision.admit_receipt_file
    read_bytes = AdmittedRevision.read_bytes

    def replace_after_admission(*args, **kwargs):
        admitted = admit(*args, **kwargs)
        replacement = target.with_suffix(".new")
        replacement.write_bytes(target.read_bytes())
        replacement.replace(target)
        return admitted

    def change_after_first(self, path):
        result = read_bytes(self, path)
        if path.endswith("a.parquet"):
            target.write_bytes(b"corrupted")
        return result

    if mutation == "replace":
        monkeypatch.setattr(revision, "admit_receipt_file", replace_after_admission)
    else:
        monkeypatch.setattr(AdmittedRevision, "read_bytes", change_after_first)
    decoded = []
    original = pq.read_table

    def track(*args, **kwargs):
        decoded.append(True)
        return original(*args, **kwargs)

    monkeypatch.setattr(pq, "read_table", track)
    with pytest.raises(RevisionVerificationError):
        load_revision("option_bars", settings=settings_for(tmp_path))
    assert not decoded
