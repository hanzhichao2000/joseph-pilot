# Offline DAL quickstart

## TL;DR

Generate data from a versioned synthetic definition, verify it through DAL, and show daily close changes. This is not real market data, a backtest, or an investment result. Installation needs network access; the run does not.

```mermaid
flowchart LR
    A[Fixed synthetic sample] --> B[Local revision]
    B --> C[DAL verification]
    C --> D[Pilot daily changes]
```

Figure: DAL verifies the generated input before Pilot calculates the table.

| Part | Responsibility |
|---|---|
| Definition | Fixed, synthetic observations |
| DAL | Verify the complete revision against the frozen expectation |
| Pilot | Calculate changes without filling missing prices |

This example has been verified on Linux with Python 3.12. The pinned DAL revision reader uses Unix-specific file-opening capabilities and does not support native Windows. From the Pilot checkout on Linux, install the base package and run:

```sh
python -m pip install .
python examples/quickstart/run.py
```

To retain the local run manifest for inspection, use a new path:

```sh
tmp=$(mktemp -d)
python examples/quickstart/run.py --work-dir "$tmp/run"
```

Expected display:

```text
      date  DEMO-A DEMO-B
2024-01-02       —      —
2024-01-03 +10.00%      —
2024-01-04 -10.00%      —
```

See [SOURCE.md](SOURCE.md) for the sample's provenance.

## Details

The definition contains three dates and two invented symbols. A missing close remains missing; it is not forward-filled. The first return is undefined. The run creates its own directory and refuses an existing one, and only writes its manifest after verification. The frozen expected record is generated independently from the input under test.

The schema is `date: date32`, `symbol: string`, `close: float64`; the generated Parquet uses version 2.6, no compression, no dictionary encoding and statistics enabled. The verified writer version is PyArrow 26.0.1, installed by the base dependency. Parquet bytes vary between writer versions: PyArrow 17.0.0 produces different bytes. Other versions fail explicitly before creating output; byte mismatches still fail frozen verification. The version has been exercised on Linux with Python 3.12; other platforms have not been verified. This example requires only the Pilot base dependencies, not a notebook or other Joseph computation packages.
