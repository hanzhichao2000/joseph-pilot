from __future__ import annotations

import argparse
import hashlib
import json
import sys
import tempfile
from datetime import date
from pathlib import Path

import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
from joseph_api import RevisionFile, RevisionRecord, RevisionWindow
from joseph_dal.exceptions import RevisionVerificationError

from joseph_pilot.manifest import Manifest, write_manifest
from joseph_pilot.revision import load_revision
from joseph_pilot.runtime import Settings

BASE = Path(__file__).resolve().parent
NAME = "quickstart-closes"


def create_revision(root: Path) -> None:
    path = root / NAME / "data.parquet"
    path.parent.mkdir()
    rows = json.loads((BASE / "definition.json").read_text())["rows"]
    for row in rows:
        row["date"] = date.fromisoformat(row["date"])
    schema = pa.schema([("date", pa.date32()), ("symbol", pa.string()), ("close", pa.float64())])
    table = pa.Table.from_pylist(rows, schema=schema)
    pq.write_table(
        table, path, version="2.6", compression="NONE", use_dictionary=False, write_statistics=True
    )
    file = RevisionFile(
        path=f"{NAME}/data.parquet",
        digest=hashlib.sha256(path.read_bytes()).hexdigest(),
        size=path.stat().st_size,
    )
    files = (file,)
    record = RevisionRecord(
        capability_id=NAME,
        schema_version="quickstart-1",
        source="synthetic-1",
        revision_id=f"{NAME}@synthetic:1",
        content_digest=RevisionRecord.compute_content_digest(
            NAME, "quickstart-1", "synthetic-1", files
        ),
        files=files,
        window=RevisionWindow(start=date(2024, 1, 2), end=date(2024, 1, 4)),
    )
    (root / f"{NAME}.revision.json").write_text(record.to_json())


def run(work_dir: Path) -> tuple[pd.DataFrame, Manifest]:
    if pa.__version__ != "26.0.1":
        raise RuntimeError(
            f"Unsupported PyArrow writer version {pa.__version__}; use PyArrow 26.0.1"
        )
    work_dir.mkdir()
    create_revision(work_dir)
    expected = RevisionRecord.model_validate_json((BASE / "expected.revision.json").read_text())
    try:
        data = load_revision(NAME, settings=Settings(revision_root=work_dir), expected=expected)
    except RevisionVerificationError as exc:
        raise RuntimeError(
            f"Quickstart revision differs from the frozen expectation: {exc}"
        ) from exc
    prices = data.rows.pivot(index="date", columns="symbol", values="close").sort_index()
    table = (prices / prices.shift(1) - 1).reset_index().rename_axis(columns=None)
    manifest = Manifest(
        inputs={NAME: data.pin},
        economic_conventions={"return": "close / previous_close - 1", "missing_close": "no fill"},
        vectorbt_version="not-used",
        seed=0,
        window="2024-01-02/2024-01-04",
        experiment_id="pilot-dal-quickstart",
    )
    write_manifest(manifest, work_dir / "manifest.json")
    return table, manifest


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--work-dir", type=Path)
    args = parser.parse_args()
    try:
        if args.work_dir:
            table, _ = run(args.work_dir)
        else:
            with tempfile.TemporaryDirectory() as tmp:
                table, _ = run(Path(tmp) / "run")
    except (OSError, RuntimeError, ValueError) as exc:
        print(f"quickstart failed: {exc}", file=sys.stderr)
        return 1
    print(
        table.to_string(
            index=False,
            na_rep="—",
            formatters={name: lambda x: f"{x:+.2%}" for name in ("DEMO-A", "DEMO-B")},
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
