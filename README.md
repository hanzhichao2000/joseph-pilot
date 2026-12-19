# joseph-pilot

Public, lightweight experiment layer built **only on open-source packages**: vectorbt on pinned
revisions, notebooks, and run manifests attached to GitHub Issues. Unrelated to the trading core by
design; results are hypotheses, not claims.

## What may live here

- **Example strategies** and **replications of textbook or published strategies** (a book, a paper,
  a public course), each with a `SOURCE.md` that cites the publication and states which parameters
  are the published ones.
- Tooling: the revision reader, the manifest schema, notebooks, CI.

## What may never live here

- **Our own money-making strategies**: any strategy whose edge depends on non-public rules,
  parameters, signals, features or models. Those live in the private sandbox,
  which may depend on this package; this package never depends on it.
- Research results, tuned parameter sweeps, manifests or data that are not public.

## Boundary rule, one line

Public = code that reproduces a published strategy with its published parameters, and its
replication results on public data labeled as replication diagnostics. Private = anything tuned,
or evaluated as a candidate for capital.

## Notebooks

- [China ETF dual momentum, lessons 01–05](notebooks/dual-momentum/china-etf/README.md) · [Batch results](notebooks/dual-momentum/china-etf/05_joseph_batch.ipynb)
- [Global equity momentum, lessons 01–05](notebooks/dual-momentum/gem/README.md) · [Batch results](notebooks/dual-momentum/gem/05_joseph_batch.ipynb)
- [Daily commodity factors, lesson 05](notebooks/commodity-multifactor/china/05_joseph_batch.ipynb) uses synthetic contract histories to illustrate ranking and order execution.

Book examples belong under `notebooks/book-examples/<author-book>/chapter-<number>-<topic>/`.
Each notebook must have a `SOURCE.md` in its chapter directory identifying publication, edition,
chapter, and published parameters, with any example assumptions distinguished from the source.
Label results as replication diagnostics, not evidence of strategy validity. See the
[notebook authoring guide](notebooks/book-examples/README.md) for runtime and reporting requirements.

[Chinese commodity futures · Four-factor selection](notebooks/commodity-multifactor/china/01_strategy_idea.ipynb)
uses a synthetic daily snapshot to illustrate weekly long and short selection.

## Offline quickstart

[Run the synthetic DAL quickstart](examples/quickstart/README.md) to calculate a small daily change table without live market data. Pilot runtime obtains market data only through DAL. See the [Pilot teaching standard](notebooks/dual-momentum/README.md) for the five notebooks, three evaluation stages and standalone reference boundary.

## Index coverage and momentum diagnostic

`tools/index_momentum_diagnostic.py` reads a verified DAL revision with `symbol`, `trade_date`,
and `close` columns and emits JSON to standard output. The reader holds verified snapshots of all
Parquet files in a revision in memory before decoding, in addition to decoded data and frames;
large revisions therefore require memory for the entire compressed revision and its decoded form.
Set `JOSEPH_PILOT_REVISION_ROOT` to the
revision root, then run:

```sh
python tools/index_momentum_diagnostic.py --revision bars --symbols INDEX_A INDEX_B --lookback 12
```

This changes the CLI: standalone files and the former positional arguments are no longer accepted.

The lookback is an independent diagnostic assumption, not a published book parameter. The tool
reports input hashes, observed coverage, and trailing changes between the last observed close in
each month. Dates must be Parquet date values or exact `YYYY-MM-DD` strings; numeric dates and
timestamps, including midnight or timezone-bearing timestamps, are rejected. It requires aligned
observation dates and consecutive observed months, and rejects invalid or duplicate selected rows
and non-finite calculated returns. The first `lookback` months have null returns; if there are no
more than `lookback` months, all returns are null. `input_sha256` lists the verified Parquet file
SHA-256 digests in revision record order; `revision_content_digest` identifies the whole revision.
The list includes every decoded Parquet file before symbol filtering, including files without selected
symbols, and excludes non-Parquet files.
The tool does not resolve a catalog or delete files. Observed coverage does not establish trading
calendar completeness, point-in-time availability, adjustment, or investability. This is a data
diagnostic, not a strategy, book replication, backtest, or investment claim.

## Contract expiry

`attach_contracts` takes contract attributes from `option_contracts` and rejects missing or
repeated symbols. `resolve_expiry` uses the source expiry date when present; otherwise it starts
at the third Friday of `expiry_month` and advances to the first trading day. Supply an authoritative
exchange calendar mapping every calendar date from that Friday through the resulting trading day
to its trading status; missing dates fail closed. The helper does not fetch a calendar.

The source or calendar-derived expiry is authoritative, not the last bar in a potentially truncated
revision window. The helper compares the expiry to the symbol's last bar date and raises with both
dates if they differ. To validate the cross-check, provide a revision whose window covers the full
contract lifetime through expiry and whose calendar covers the holiday adjustment; an earlier last
bar may indicate truncation or missing data, not an earlier expiry.

## Local hooks

Run `uv sync --locked --extra dev`, then `.venv/bin/pre-commit install && .venv/bin/pre-commit install --hook-type pre-push`.
`keywords/public-boundary.txt` holds publishable markers only; private-term scanning runs in the
private hub on the PR head.

## Reproduce the public boundary check

Run the private dev CLI's `check-keywords keywords/public-boundary.txt .` command.
Run the checker from a clean checkout to reproduce CI. It reads paths from the
Git index and content from the working tree. A run with local changes cannot
verify the staged snapshot.
