import pandas as pd
import pytest

from joseph_pilot.strategies.gem.backtest import build_monthly_signals


def test_invalid_close_identifies_input_and_month():
    dates = pd.date_range("2020-01-31", periods=13, freq="ME")
    closes = pd.DataFrame(100.0, index=dates, columns=["SPY", "ACWX", "BIL", "AGG"])
    closes.loc[dates[3], "SPY"] = float("nan")
    with pytest.raises(ValueError, match="SPY.*2020-04"):
        build_monthly_signals(closes, month_ends=dates)


def test_unknown_availability_is_labeled_idealized():
    dates = pd.date_range("2020-01-31", periods=13, freq="ME")
    closes = pd.DataFrame(100.0, index=dates, columns=["SPY", "ACWX", "BIL", "AGG"])
    signals = build_monthly_signals(closes, month_ends=dates)
    assert signals.attrs["timing"] == "idealized month-end"
    assert signals.attrs["executable_pit"] is False
    assert signals["cutoff"].tolist() == [dates[-1]]


def test_missing_and_duplicate_months_identify_period():
    dates = pd.date_range("2020-01-31", periods=14, freq="ME")
    closes = pd.DataFrame(100.0, index=dates, columns=["SPY", "ACWX", "BIL", "AGG"])
    with pytest.raises(ValueError, match="SPY.*2020-04"):
        build_monthly_signals(closes.drop(dates[3]), month_ends=dates)
    duplicate = pd.concat([closes.iloc[:4], closes.iloc[3:]])
    with pytest.raises(ValueError, match="SPY.*2020-04"):
        build_monthly_signals(duplicate, month_ends=dates)


def test_future_changes_do_not_change_past_signals():
    dates = pd.date_range("2020-01-31", periods=15, freq="ME")
    closes = pd.DataFrame(100.0, index=dates, columns=["SPY", "ACWX", "BIL", "AGG"])
    changed = closes.copy()
    changed.loc[dates[-1], "SPY"] = 200.0
    original = build_monthly_signals(closes, month_ends=dates)
    altered = build_monthly_signals(changed, month_ends=dates)
    pd.testing.assert_frame_equal(original.iloc[:-1], altered.iloc[:-1])


def test_late_revision_is_excluded_at_signal_cutoff():
    from joseph_pilot.strategies.gem.inputs import normalize_vintages

    dates = pd.date_range("2020-01-31", periods=13, freq="ME")
    rows = pd.DataFrame(
        [
            {"date": date, "input": name, "value": 100.0, "available_at": date}
            for date in dates
            for name in ["SPY", "ACWX", "BIL", "AGG"]
        ]
    )
    rows.loc[len(rows)] = [dates[0], "SPY", 500.0, dates[-1] + pd.Timedelta(days=1)]
    closes = normalize_vintages(rows, dates, cutoff=dates[-1])
    assert closes.loc[dates[0], "SPY"] == 100.0
    unavailable = rows[~((rows["date"] == dates[0]) & (rows["input"] == "SPY"))]
    with pytest.raises(ValueError, match="SPY.*2020-01"):
        normalize_vintages(unavailable, dates, cutoff=dates[-1])


def test_formal_inputs_require_manifest_pin_before_decode(make_revision, tmp_path, monkeypatch):
    import pyarrow.parquet as pq

    from joseph_pilot.manifest import Manifest, Pin
    from joseph_pilot.runtime import Settings
    from joseph_pilot.strategies.gem.inputs import load_pinned_inputs

    record = make_revision(tmp_path, "prices", {"part.parquet": [{"value": 1.0}]})
    manifest = Manifest(
        inputs={"other": Pin(revision_id=record.revision_id, content_digest=record.content_digest)},
        economic_conventions={"timing": "idealized"},
        vectorbt_version="test",
        seed=0,
        window=None,
        experiment_id="test",
    )

    def forbidden(*args, **kwargs):
        pytest.fail("decoded without pin")

    monkeypatch.setattr(pq, "read_table", forbidden)
    with pytest.raises(ValueError, match="prices.*pin"):
        load_pinned_inputs(
            {"prices": record},
            manifest=manifest,
            settings=Settings(mode="research", revision_root=tmp_path),
        )


@pytest.mark.parametrize("index", [0, -1])
def test_missing_endpoint_reports_period(index):
    dates = pd.date_range("2020-01-31", periods=14, freq="ME")
    closes = pd.DataFrame(100.0, index=dates, columns=["SPY", "ACWX", "BIL", "AGG"])
    with pytest.raises(ValueError, match=f"SPY.*{dates[index]:%Y-%m}"):
        build_monthly_signals(closes.drop(dates[index]), month_ends=dates)


def test_per_cutoff_signals_exclude_late_vintages_and_future():
    from joseph_pilot.strategies.gem.backtest import build_vintage_signals

    dates = pd.date_range("2020-01-31", periods=14, freq="ME")
    rows = pd.DataFrame(
        [
            {
                "date": date,
                "input": name,
                "value": 110.0 if name == "SPY" and date >= dates[12] else 100.0,
                "available_at": date,
            }
            for date in dates
            for name in ["SPY", "ACWX", "BIL", "AGG"]
        ]
    )
    rows.loc[len(rows)] = [dates[1], "SPY", 200.0, dates[13]]
    signals = build_vintage_signals(rows, month_ends=dates)
    assert signals["holding"].tolist() == ["SPY", "AGG"]
    assert signals["cutoff"].tolist() == dates[12:].tolist()
    assert signals.attrs["executable_pit"] is False
    missing = rows[
        ~(
            (rows["date"] == dates[0])
            & (rows["input"] == "SPY")
            & (rows["available_at"] == dates[0])
        )
    ]
    with pytest.raises(ValueError, match="SPY.*2020-01"):
        build_vintage_signals(missing, month_ends=dates)


def test_normalization_mapping_is_complete_and_provider_neutral():
    from joseph_pilot.strategies.gem.backtest import build_vintage_signals
    from joseph_pilot.strategies.gem.inputs import map_input_rows

    dates = pd.date_range("2020-01-31", periods=13, freq="ME")

    def source(prefix):
        return {
            prefix + str(i): pd.DataFrame(
                {
                    "date": dates,
                    "value": [110.0 if i == 0 and n == 12 else 100.0 for n in range(13)],
                    "available_at": dates,
                }
            )
            for i in range(4)
        }

    one = map_input_rows(
        source("alpha"),
        dict(zip(["SPY", "ACWX", "BIL", "AGG"], ["alpha0", "alpha1", "alpha2", "alpha3"])),
    )
    two = map_input_rows(
        source("beta"),
        dict(zip(["SPY", "ACWX", "BIL", "AGG"], ["beta0", "beta1", "beta2", "beta3"])),
    )
    pd.testing.assert_frame_equal(
        build_vintage_signals(one, month_ends=dates), build_vintage_signals(two, month_ends=dates)
    )
    with pytest.raises(ValueError, match="four|SPY"):
        map_input_rows({}, {})


def test_all_revision_integrity_checked_before_any_decode(make_revision, tmp_path, monkeypatch):
    import pyarrow.parquet as pq
    from joseph_dal import RevisionVerificationError

    from joseph_pilot.manifest import Manifest, Pin
    from joseph_pilot.runtime import Settings
    from joseph_pilot.strategies.gem.inputs import load_pinned_inputs

    records = {
        name: make_revision(tmp_path, name, {"part.parquet": [{"value": 1.0}]})
        for name in ["first", "second"]
    }
    manifest = Manifest(
        inputs={
            name: Pin(
                revision_id=r.revision_id,
                content_digest=r.content_digest,
                window=f"{r.window.start}..{r.window.end}",
            )
            for name, r in records.items()
        },
        economic_conventions={"timing": "idealized"},
        vectorbt_version="test",
        seed=0,
        window=None,
        experiment_id="test",
    )
    (tmp_path / "second" / "part.parquet").write_bytes(b"corrupt")

    def forbidden(*args, **kwargs):
        pytest.fail("decoded before all revisions verified")

    monkeypatch.setattr(pq, "read_table", forbidden)
    with pytest.raises(RevisionVerificationError):
        load_pinned_inputs(
            records, manifest=manifest, settings=Settings(mode="research", revision_root=tmp_path)
        )


def test_manifest_calendar_metadata_is_accepted(make_revision, tmp_path):
    from datetime import date

    from joseph_pilot.manifest import CalendarRange, Manifest, Pin
    from joseph_pilot.runtime import Settings
    from joseph_pilot.strategies.gem.inputs import load_pinned_inputs

    record = make_revision(tmp_path, "prices", {"part.parquet": [{"value": 1.0}]})
    pin = Pin(
        revision_id=record.revision_id,
        content_digest=record.content_digest,
        window=f"{record.window.start}..{record.window.end}",
        calendar_unverified=CalendarRange(start=date(2024, 1, 2), end=date(2024, 1, 5)),
    )
    manifest = Manifest(
        inputs={"prices": pin},
        economic_conventions={"timing": "idealized"},
        vectorbt_version="test",
        seed=0,
        window=None,
        experiment_id="test",
    )
    assert load_pinned_inputs(
        {"prices": record},
        manifest=manifest,
        settings=Settings(mode="research", revision_root=tmp_path),
    )["prices"].rows["value"].tolist() == [1.0]


def test_synthetic_verified_revisions_flow_to_signals(make_revision, tmp_path):
    from datetime import date

    from joseph_pilot.manifest import Manifest, Pin
    from joseph_pilot.runtime import Settings
    from joseph_pilot.strategies.gem.backtest import build_vintage_signals
    from joseph_pilot.strategies.gem.inputs import load_pinned_inputs, map_input_rows

    dates = pd.date_range("2020-01-31", periods=13, freq="ME")
    names = ["us_feed", "foreign_feed", "bill_feed", "bond_feed"]
    records = {}
    for i, name in enumerate(names):
        data = [
            {
                "date": date.to_pydatetime(),
                "value": 110.0 if i == 0 and n == 12 else 100.0,
                "available_at": date.to_pydatetime(),
            }
            for n, date in enumerate(dates)
        ]
        records[name] = make_revision(
            tmp_path, name, {"part.parquet": data}, window=(date(2020, 1, 31), date(2021, 1, 31))
        )
    manifest = Manifest(
        inputs={
            name: Pin(
                revision_id=r.revision_id,
                content_digest=r.content_digest,
                window=f"{r.window.start}..{r.window.end}",
            )
            for name, r in records.items()
        },
        economic_conventions={"timing": "idealized"},
        vectorbt_version="test",
        seed=0,
        window=None,
        experiment_id="synthetic",
    )
    revisions = load_pinned_inputs(
        records, manifest=manifest, settings=Settings(mode="research", revision_root=tmp_path)
    )
    rows = map_input_rows(
        {name: value.rows for name, value in revisions.items()},
        dict(zip(["SPY", "ACWX", "BIL", "AGG"], names)),
    )
    signals = build_vintage_signals(rows, month_ends=dates)
    assert signals["holding"].tolist() == ["SPY"]
    assert signals.iloc[0]["SPY"] == pytest.approx(0.1)
    assert signals.attrs["executable_pit"] is False


def test_unknown_and_known_vintages_are_not_silently_ordered():
    from joseph_pilot.strategies.gem.inputs import normalize_vintages

    dates = pd.date_range("2020-01-31", periods=13, freq="ME")
    rows = pd.DataFrame(
        [
            {"date": date, "input": name, "value": 100.0, "available_at": date}
            for date in dates
            for name in ["SPY", "ACWX", "BIL", "AGG"]
        ]
    )
    rows.loc[len(rows)] = [dates[0], "SPY", 200.0, pd.NaT]
    with pytest.raises(ValueError, match="SPY.*2020-01"):
        normalize_vintages(rows, dates, cutoff=dates[-1])


def test_extra_manifest_pin_rejected_before_admission_or_decode(
    make_revision, tmp_path, monkeypatch
):
    import joseph_dal.verify
    import pyarrow.parquet as pq

    from joseph_pilot.manifest import Manifest, Pin
    from joseph_pilot.runtime import Settings
    from joseph_pilot.strategies.gem.inputs import load_pinned_inputs

    record = make_revision(tmp_path, "prices", {"part.parquet": [{"value": 1.0}]})
    pin = Pin(
        revision_id=record.revision_id,
        content_digest=record.content_digest,
        window=f"{record.window.start}..{record.window.end}",
    )
    manifest = Manifest(
        inputs={"prices": pin, "extra": pin},
        economic_conventions={"timing": "idealized"},
        vectorbt_version="test",
        seed=0,
        window=None,
        experiment_id="test",
    )

    def forbidden(*args, **kwargs):
        pytest.fail("admission or decode before key mismatch rejected")

    monkeypatch.setattr(joseph_dal.verify, "admit_receipt_file", forbidden)
    monkeypatch.setattr(pq, "read_table", forbidden)
    with pytest.raises(ValueError, match="extra.*pin|pin.*extra"):
        load_pinned_inputs(
            {"prices": record},
            manifest=manifest,
            settings=Settings(mode="research", revision_root=tmp_path),
        )


def test_unknown_availability_metadata_reaches_ledger_and_summary():
    from joseph_pilot.strategies.gem.backtest import build_vintage_signals, run_gem, summarize_gem

    dates = pd.date_range("2020-01-31", periods=14, freq="ME")
    closes = pd.DataFrame(100.0, index=dates, columns=["SPY", "ACWX", "BIL", "AGG"])
    rows = pd.DataFrame(
        [
            {"date": date, "input": name, "value": 100.0, "available_at": pd.NaT}
            for date in dates
            for name in closes.columns
        ]
    )
    signals = build_vintage_signals(rows, month_ends=dates)
    ledger = run_gem(closes, signals, month_ends=dates)
    summary = summarize_gem(ledger)
    for output in (signals, ledger, summary):
        assert output.attrs["timing"] == "idealized month-end"
        assert output.attrs["executable_pit"] is False
