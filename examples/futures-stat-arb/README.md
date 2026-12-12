# Synthetic futures statistical arbitrage

Run the two-window futures engineering diagnostic with the locked development environment
from the repository root:

```sh
uv sync --locked
output_dir="$(mktemp -d)/run"
uv run --no-sync python examples/futures-stat-arb/run.py --work-dir "$output_dir"
```

Use a new, writable output directory for each run. The example uses PyArrow 26.0.1 so the
regenerated Parquet bytes can be checked against the frozen receipts alongside the example.
Pilot verifies the separate minute-bar and contract revisions through DAL before simulating
orders. The directory contains the input revisions, the effective configuration in
`config.json`, the verified pins in `manifest.json` and the coverage, roll, ranks, orders
and fills in `audit.json`. The run itself can execute offline once dependencies are installed.

## Read the output

On the first signal date, the first two early-window minutes for A-01 have price and volume
pairs (100, 1) and (108, 3). The other 58 minutes have price 106 and volume 1. This gives a
VWAP estimate of 106 and a score of 6% against the prior late-window price of 100. The
basket is long A, B and C and short D, E and F.

A-01 enters at 100 in the late window. On the following date, the new research front month
is A-02. Its first completed bar closes at 110, so the research history adjusts A's prior
100 by a factor of 1.10 at 09:01. The held A-01 still exits at its own raw early-window VWAP
of 105. The A position realizes 5%, and contributes 5% divided by six to the gross basket.
The audit distinguishes skipped and unresolved windows, including zero volume and missing bars.

See [source and adaptations](../../src/joseph_pilot/strategies/futures_stat_arb/SOURCE.md).

## Full-length synthetic model comparison

Run the 750/250-date synthetic study with the pinned research extra:

```sh
uv sync --locked --extra research
output_dir="$(mktemp -d)/baseline"
uv run --no-sync python examples/futures-stat-arb/run_baseline.py --work-dir "$output_dir"
```

The study builds all 31 features, fits the logistic model with five forward validation folds,
and replays its probabilities alongside the negative lag-one scores through the same
physical fill simulator. The output includes the admitted input pins (`manifest.json`),
effective settings (`config.json`), fold losses and candidate failures (`model.json`), scoring
features (`scores.json`), time-stamped roll anchors (`rolls.json`), decision-time exclusions
(`coverage.json`) and both fill paths (`comparison.json`). Use a new output directory per
run. All dates, contracts and minute
prices in this command are generated locally.

## Replay supplied revisions

For a dataset already qualified for the same normalized bars and contract columns, pass the
receipt directory and a frozen study JSON file to the same comparator:

```sh
uv run --no-sync python examples/futures-stat-arb/run_baseline.py \
  --revision-root "$revision_dir" --study "$study_json" --work-dir "$output_dir"
```

The study file has `dates` (1,000 ordered ISO trading dates), `early_start` and `late_start`
(exchange-local times), `bar_minutes` (1 or 5), and `inputs`. Set `inputs.bars` and
`inputs.contracts` to the full expected DAL revision records from the frozen input handoff.
The revision directory holds each `<capability_id>.revision.json` and its Parquet files.
The comparator checks both files against the expected records before fitting. It uses the
first 750 dates for training and the final 250 for evaluation, with the last date for exits.
Five-minute input requires turnover normalized to price times traded contract volume.
