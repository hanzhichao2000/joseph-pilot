import hashlib
import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

import pandas as pd
import pytest
from conftest import _make_revision
from joseph_api import RevisionFile, RevisionRecord

SCRIPT = Path(__file__).resolve().parents[1] / "tools" / "index_momentum_diagnostic.py"


def test_revision_cli_reads_admitted_data(make_revision, tmp_path: Path) -> None:
    record = make_revision(
        tmp_path,
        "bars",
        {
            "part.parquet": [
                {"symbol": symbol, "trade_date": day, "close": price}
                for day, a, b in [
                    ("2024-01-31", 100.0, 100.0),
                    ("2024-02-29", 110.0, 90.0),
                    ("2024-03-28", 99.0, 108.0),
                ]
                for symbol, price in [("A", a), ("B", b)]
            ]
        },
    )
    result = subprocess.run(
        [
            sys.executable,
            str(SCRIPT),
            "--revision",
            "bars",
            "--symbols",
            "A",
            "B",
            "--lookback",
            "1",
        ],
        env={**os.environ, "JOSEPH_PILOT_REVISION_ROOT": str(tmp_path)},
        text=True,
        capture_output=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    output = json.loads(result.stdout)
    assert output["input_sha256"] == [
        hashlib.sha256((tmp_path / "bars/part.parquet").read_bytes()).hexdigest()
    ]
    assert output["revision_content_digest"] == record.content_digest
    assert output["input_sha256"] != [record.content_digest]
    assert output["label"] == "diagnostic_only"
    assert output["lookback_months"] == 1
    assert output["limitations"] == (
        "Observed closes only; calendar completeness, adjustment and point-in-time status "
        "are not established. Not a strategy or investment result."
    )
    assert output["coverage"] == {
        symbol: {"rows": 3, "first": "2024-01-31", "last": "2024-03-28"} for symbol in ("A", "B")
    }
    assert [month["month"] for month in output["months"]] == ["2024-01", "2024-02", "2024-03"]
    assert output["months"][0]["returns"] == {"A": None, "B": None}
    assert output["months"][1]["returns"] == pytest.approx({"A": 0.1, "B": -0.1})
    assert output["months"][2]["returns"] == pytest.approx({"A": -0.1, "B": 0.2})


def test_revision_cli_hashes_all_parquet_in_record_order(make_revision, tmp_path: Path) -> None:
    record = make_revision(
        tmp_path,
        "bars",
        {
            "z.parquet": [
                {"symbol": symbol, "trade_date": "2024-01-31", "close": 100.0}
                for symbol in ("A", "B")
            ],
            "a.parquet": [{"symbol": "C", "trade_date": "2024-01-31", "close": 100.0}],
        },
    )
    metadata = tmp_path / "bars/metadata.txt"
    metadata.write_bytes(b"revision metadata")
    metadata_entry = RevisionFile(
        path="bars/metadata.txt",
        digest=hashlib.sha256(metadata.read_bytes()).hexdigest(),
        size=metadata.stat().st_size,
    )
    files = (record.files[0], metadata_entry, record.files[1])
    digest = RevisionRecord.compute_content_digest(
        record.capability_id, record.schema_version, record.source, files
    )
    record = record.model_copy(update={"files": files, "content_digest": digest})
    (tmp_path / "bars.revision.json").write_text(record.to_json(), encoding="utf-8")
    assert [entry.path for entry in record.files] == [
        "bars/z.parquet",
        "bars/metadata.txt",
        "bars/a.parquet",
    ]

    result = subprocess.run(
        [
            sys.executable,
            str(SCRIPT),
            "--revision",
            "bars",
            "--symbols",
            "A",
            "B",
            "--lookback",
            "1",
        ],
        env={**os.environ, "JOSEPH_PILOT_REVISION_ROOT": str(tmp_path)},
        text=True,
        capture_output=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    output = json.loads(result.stdout)
    assert output["input_sha256"] == [
        hashlib.sha256((tmp_path / path).read_bytes()).hexdigest()
        for path in ("bars/z.parquet", "bars/a.parquet")
    ]
    assert metadata_entry.digest not in output["input_sha256"]
    assert output["revision_content_digest"] == digest
    assert digest not in output["input_sha256"]


@pytest.mark.parametrize(
    "revision", ["bars.parquet", "bars.csv", "/tmp/bars", "../bars", "a/b", r"a\b"]
)
def test_rejects_standalone_input_before_read(revision: str, tmp_path: Path) -> None:
    result = subprocess.run(
        [
            sys.executable,
            str(SCRIPT),
            "--revision",
            revision,
            "--symbols",
            "A",
            "B",
            "--lookback",
            "1",
        ],
        env={**os.environ, "JOSEPH_PILOT_REVISION_ROOT": str(tmp_path)},
        text=True,
        capture_output=True,
        check=False,
    )
    assert result.returncode != 0
    assert result.stdout == ""
    assert "capability name" in result.stderr


@pytest.mark.parametrize(
    ("revision", "symbols", "lookback", "message"),
    [
        ("bars.parquet", ["A", "B"], 1, "capability name"),
        ("bars.csv", ["A", "B"], 1, "capability name"),
        ("/tmp/bars", ["A", "B"], 1, "capability name"),
        ("../bars", ["A", "B"], 1, "capability name"),
        ("a/b", ["A", "B"], 1, "capability name"),
        (r"a\b", ["A", "B"], 1, "capability name"),
        ("bars", ["A"], 1, "at least two distinct symbols"),
        ("bars", ["A", "A"], 1, "at least two distinct symbols"),
        ("bars", ["A", "B"], 0, "lookback must be positive"),
        ("bars", ["A", "B"], -1, "lookback must be positive"),
    ],
)
def test_invalid_arguments_rejected_before_loading_or_decoding(
    revision: str,
    symbols: list[str],
    lookback: int,
    message: str,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    import pyarrow.parquet as pq

    spec = importlib.util.spec_from_file_location("index_momentum_diagnostic", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    def forbidden(*args: object, **kwargs: object) -> None:
        pytest.fail("invalid arguments must not load a revision or decode Parquet")

    monkeypatch.setattr(module, "load_revision", forbidden)
    monkeypatch.setattr(pq, "read_table", forbidden)
    with pytest.raises(ValueError, match=message):
        module.diagnose(revision, symbols, lookback)
    assert capsys.readouterr().out == ""


def run_diagnostic(path: Path, lookback: int = 1) -> subprocess.CompletedProcess[str]:
    rows = pd.read_parquet(path).to_dict("records")
    _make_revision(path.parent, "bars", {"part.parquet": rows})
    return subprocess.run(
        [
            sys.executable,
            str(SCRIPT),
            "--revision",
            "bars",
            "--symbols",
            "A",
            "B",
            "--lookback",
            str(lookback),
        ],
        env={**os.environ, "JOSEPH_PILOT_REVISION_ROOT": str(path.parent)},
        text=True,
        capture_output=True,
        check=False,
    )


def test_reports_observed_monthly_returns_and_coverage(tmp_path: Path) -> None:
    path = tmp_path / "bars.parquet"
    pd.DataFrame(
        [
            ("A", "2024-01-31", 100.0),
            ("B", "2024-01-31", 100.0),
            ("A", "2024-02-29", 110.0),
            ("B", "2024-02-29", 90.0),
            ("A", "2024-03-28", 99.0),
            ("B", "2024-03-28", 108.0),
        ],
        columns=["symbol", "trade_date", "close"],
    ).to_parquet(path)
    result = run_diagnostic(path)
    assert result.returncode == 0, result.stderr
    output = json.loads(result.stdout)
    assert output["label"] == "diagnostic_only"
    assert output["coverage"]["A"]["rows"] == 3
    assert output["months"][1]["returns"]["A"] == pytest.approx(0.1)
    assert output["months"][1]["returns"]["B"] == pytest.approx(-0.1)
    assert output["months"][2]["returns"]["A"] == pytest.approx(-0.1)
    assert output["months"][2]["returns"]["B"] == pytest.approx(0.2)
    assert len(output["input_sha256"][0]) == 64


@pytest.mark.parametrize(
    "rows",
    [
        [("A", "2024-01-31", 1), ("A", "2024-01-31", 2), ("B", "2024-01-31", 1)],
        [("A", "2024-01-31", 1), ("B", "2024-02-29", 1)],
        [("A", "2024-01-31", 0), ("B", "2024-01-31", 1)],
        [
            ("A", "2024-01-31", 1),
            ("B", "2024-01-31", 1),
            ("A", "2024-03-29", 2),
            ("B", "2024-03-29", 2),
        ],
    ],
)
def test_rejects_ambiguous_or_incomplete_observations(tmp_path: Path, rows: list) -> None:
    path = tmp_path / "bars.parquet"
    pd.DataFrame(rows, columns=["symbol", "trade_date", "close"]).to_parquet(path)
    result = run_diagnostic(path)
    assert result.returncode != 0
    assert not result.stdout


def test_rejects_same_month_different_last_observation(tmp_path: Path) -> None:
    path = tmp_path / "bars.parquet"
    pd.DataFrame(
        [("A", "2024-01-30", 1), ("B", "2024-01-31", 1)],
        columns=["symbol", "trade_date", "close"],
    ).to_parquet(path)
    assert run_diagnostic(path).returncode != 0


@pytest.mark.parametrize(
    "dates",
    [
        [20240131, 20240229],
        ["2024-01-31 09:00", "2024-01-31 15:00"],
        ["2024-01-31T00:00:00+00:00", "2024-02-29T00:00:00+00:00"],
    ],
)
def test_rejects_non_date_inputs(tmp_path: Path, dates: list) -> None:
    path = tmp_path / "bars.parquet"
    pd.DataFrame(
        [(symbol, date, 1.0) for date in dates for symbol in ("A", "B")],
        columns=["symbol", "trade_date", "close"],
    ).to_parquet(path)
    result = run_diagnostic(path)
    assert result.returncode != 0
    assert not result.stdout
    assert "invalid trade date" in result.stderr
    assert "Traceback" not in result.stderr


def test_rejects_overflowing_return_cleanly(tmp_path: Path) -> None:
    path = tmp_path / "bars.parquet"
    pd.DataFrame(
        [
            ("A", "2024-01-31", 1e-300),
            ("B", "2024-01-31", 1.0),
            ("A", "2024-02-29", 1e300),
            ("B", "2024-02-29", 1.0),
        ],
        columns=["symbol", "trade_date", "close"],
    ).to_parquet(path)
    result = run_diagnostic(path)
    assert result.returncode != 0
    assert not result.stdout
    assert "non-finite return" in result.stderr
    assert "Traceback" not in result.stderr


def test_insufficient_lookback_emits_null_returns(tmp_path: Path) -> None:
    path = tmp_path / "bars.parquet"
    pd.DataFrame(
        [(symbol, date, 1.0) for date in ("2024-01-31", "2024-02-29") for symbol in ("A", "B")],
        columns=["symbol", "trade_date", "close"],
    ).to_parquet(path)
    result = run_diagnostic(path, lookback=2)
    assert result.returncode == 0, result.stderr
    assert [m["returns"] for m in json.loads(result.stdout)["months"]] == [
        {"A": None, "B": None},
        {"A": None, "B": None},
    ]
