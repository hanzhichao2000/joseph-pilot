import json
import subprocess
import sys
from pathlib import Path

import pandas as pd
import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "tools" / "index_momentum_diagnostic.py"


def run_diagnostic(path: Path, lookback: int = 1) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            sys.executable,
            str(SCRIPT),
            "--symbols",
            "A",
            "B",
            "--lookback",
            str(lookback),
            "--",
            str(path),
        ],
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
