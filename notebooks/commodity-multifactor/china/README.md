# Commodity four-factor strategy

[05 · Joseph Batch](05_joseph_batch.ipynb) keeps the saved account table, settlement
chart and reconciliation of the earlier run; under joseph-mini V2 its synthetic Batch
configuration is retired (see below). All five notebooks save **synthetic** outputs.
The [Huatai report](SOURCE.md) supplies the ranking idea. The numbers below exercise
the implementation only.

| Step | Question answered |
| --- | --- |
| [01 · Inputs](01_strategy_idea.ipynb) | Which of two contracts trades? |
| [02 · pandas](02_independent_replication.ipynb) | What do the four ranks, signed lots and settlement imply? |
| [03 · Joseph DAL](03_joseph_dal.ipynb) | Are the 253 closes and far leg identical for each product? |
| [04 · Joseph Alpha](04_joseph_full.ipynb) | Do the factors, ranks and weights agree with pandas? |
| [05 · Joseph Batch](05_joseph_batch.ipynb) (saved run; synthetic configuration retired) | Do orders, fills, margin and closing equity reconcile? |

## Run any notebook

From the repository root, run `uv sync --locked --extra batch`. Select the
resulting Python kernel with its `joseph` executable first on PATH and run
from this directory. Each notebook starts independently. The lock fixes
the DAL commit even though its development reference follows main. A pip
install of the wheel resolves main independently.

With both environment variables below unset, [commodity_sample.py](commodity_sample.py) generates
the same 12 products and 254 sessions offline. [02](commodity_reference.py) uses pandas
without Joseph. [03 and 04](checks.py) verify the inputs and targets.
The futures strategy reads each product once through `future-bar` and
`future-contract-catalog`. The `%1` selectors in `universe.symbols` use open
interest and include contracts with exactly 15 calendar days left. DAL uses a
strict cutoff, so the configuration and selection evidence use 14. The earlier
cutoff of 15 excluded day 15. Recompute comparisons across this boundary.
Equal open interest favors the earlier maturity, then the contract code. The strategy
refreshes active mappings between weekly decisions without issuing new targets.
Providers with
field-level publication times must include the time for turnover (`amount`)
and any original code used for ranking.

The synthetic example also publishes `trading-calendar` and
`future-contract-authority`. Saved notebook results describe the earlier
example run.
The pandas calculation only checks completed output.
The reference expects the supplied single-account example unchanged.

## Retired under joseph-mini V2

With the lock at joseph-mini `ea368f7` (V2-only), the synthetic Batch
configuration that lived in `batch.yaml` was removed. Mini rejects futures
`execution-costs` without `execution-terms`, and this lesson decides on the daily
`future-bar` clock with `next_close` fills across twelve contracts, which the V2
futures Batch path does not run. A configuration-only migration would load but
never run, so the synthetic case is retired instead: `05` keeps its saved
outputs, and rerunning it raises the retirement error. Any later V2 Batch
configuration for this lesson publishes `execution-terms` as a synthetic scenario
snapshot, never as vendor-native terms, and says so. Replay the earlier run with
the previous lock (joseph-mini `28c601da`, joseph-dal `af8724c5`). The
"Run a local configuration" section below still works for V2 configurations.

## Run a local configuration

Set both `JOSEPH_BATCH_CONFIG` (a standard single-account YAML with absolute
revision paths) and `JOSEPH_BATCH_CALENDAR` (a reporting calendar accepted by
exchange-calendars). Install the corresponding authorized providers in the
kernel environment. Run 05 in a private directory. Invalid inputs fail; there is
no synthetic fallback. Inspect non-filled orders and use `tables` for
details. Keep local results private and never commit them to the example.

The original [factor helpers](factors.py) and [weekly selection](weekly_selection.py)
are independent reference tools only. Batch uses DAL for contract selection. See [source and assumptions](SOURCE.md) before using any
historical data.
