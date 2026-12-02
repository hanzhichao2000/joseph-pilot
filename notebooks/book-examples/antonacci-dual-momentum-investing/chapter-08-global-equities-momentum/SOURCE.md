# Source and scope

Publication: Gary Antonacci, *Dual Momentum Investing: An Innovative Strategy for Higher Returns with Lower Risk*, McGraw-Hill Education, 2014.

Edition: First edition.

Chapter: 8, global equities momentum; Chinese edition page numbers have not been verified.

Published parameters: The book describes a 12-month momentum lookback and a relative/absolute momentum framework; the four Chinese index and ETF substitutions and GC001 assumptions below are not published book parameters.

This is an A-share adaptation, not a replication of the book's US-market portfolio. It is a mechanism illustration labelled `hypothesis_only`, not evidence of profitability or executable fills. Transaction costs, slippage and rounding are excluded. Index closes determine rank; separately sourced dividend-adjusted ETF closes determine returns. Index and cash growth factors are compared as exact rational numbers; only a strictly higher index growth factor selects an ETF, and an exact tie selects cash. Decimal and integer inputs retain their exact values. For compatibility with existing synthetic examples and floating-point revisions, float inputs are interpreted as the exact rational value of their shortest decimal representation; this cannot recover precision already lost at the source. Use decimal-typed or decimal-string source values when exact source precision matters.

GC001 (204001) is simulated using a previously observed annualized percentage quote. For a trade at close t, settlement at the next session m accrues m through the following session exclusive, credited once at m. See the [exchange rules](https://www.sse.com.cn/lawandrules/sselawsrules2025/bond/trading/currency/c/c_20250606_10781048.shtml) and [holiday example](https://www.sse.com.cn/aboutus/mediacenter/conference/c/c_20170519_4313866.shtml). These are assumptions, not execution guarantees.

The synthetic example uses a finite, artificial weekday calendar from 2022-10-03 through 2026-12-04, with 2025-01-28 through 2025-02-04 closed to illustrate the Spring Festival boundary. It is not an authoritative exchange calendar and does not claim to include all actual closures. Parameters requiring warmup or end-of-window coverage beyond the sample are rejected. Its prices rise, fall, and recover to illustrate ETF/GC001 switches; execution occurs after the old position earns the execution session's return.

No real data revision, verified source, coverage or digest is asserted. The input manifest documents the missing inputs; synthetic examples must remain separate from real data. To supply data, set `REVISION_ROOT` in the notebook to a local directory containing Pilot-compatible receipts and Parquet files for the four manifest capabilities. Fill each manifest entry with the verified revision ID, receipt window, content digest, exact receipt source, small-window `source_validation` evidence and `usage_permission` evidence. The receipt verifier checks each file and aggregate digest before reading it; the notebook then checks manifest pins, fields, symbols, values and required dates. Evidence strings document a human verification and are not proof of source credibility or permission by themselves. The calendar must contain one boolean open/closed row for every calendar day from the session preceding the warmup month-end through the first session after the window. This establishes the warmup month-end and required settlement sessions without requiring whole extra months. Missing inputs block the historical result. The notebook uses vectorbt with one shared cash account; the GC001 proxy is represented by a synthetic price series built from the settlement factors. Plotly figures use non-widget rendering, avoiding an additional widget dependency.


## Run from a fresh checkout

Use Python 3.11 or newer. From the repository root, create and activate a virtual environment, then install the existing development and notebook extras:

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -e '.[dev,ux]'
python -m ipykernel install --user --name joseph-pilot --display-name 'Python (joseph-pilot)'
```

Open `dual-momentum.ipynb` in a Jupyter-compatible editor, select `Python (joseph-pilot)`, and run all cells. A separate Jupyter interface is required if your editor does not provide one. By default the real-data gate blocks and the independent synthetic illustration runs; no data download or login is performed.

For each real input, provide `source_methodology` (dataset, adjustment/quote and calendar conventions and a verifiable reference), `evidence_reference` (where the source-check and usage-permission records can be inspected), and `confirmation` with a human `reviewer` and ISO `date`, alongside `source_validation` and `usage_permission`. These are human attestations, not automated proof or a substitute for checking actual terms. The declared revision window must cover all consumed warmup and settlement boundary dates. A passing real-data run reconciles every daily pandas ledger value against the vectorbt account before displaying the historical simulation; a mismatch stops the result.
