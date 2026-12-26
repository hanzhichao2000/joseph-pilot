# Commodity four-factor strategy

Open [05 · Joseph Batch](05_joseph_batch.ipynb) for a complete run and its
account table, settlement chart and reconciliation. All five notebooks save
**synthetic** outputs. The [Huatai report](SOURCE.md) supplies the ranking
idea. The numbers below exercise the implementation only.

| Step | Question answered |
| --- | --- |
| [01 · Inputs](01_strategy_idea.ipynb) | Which of two contracts trades? |
| [02 · pandas](02_independent_replication.ipynb) | What do the four ranks, signed lots and settlement imply? |
| [03 · Joseph DAL](03_joseph_dal.ipynb) | Are the 253 closes and far leg identical for each product? |
| [04 · Joseph Alpha](04_joseph_full.ipynb) | Do the factors, ranks and weights agree with pandas? |
| [05 · Joseph Batch](05_joseph_batch.ipynb) | Do orders, fills, margin and closing equity reconcile? |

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

The synthetic example also publishes `trading-calendar`, `execution-costs`
and `future-contract-authority`. Saved notebook results describe the earlier
example run. The current synthetic Batch workflow still needs end-to-end
verification.
The pandas calculation only checks completed output.
The reference expects the supplied single-account example unchanged.

With the lock at joseph-mini `ea368f7` (V2-only), [batch.yaml](batch.yaml) does not
load: Mini rejects `execution-costs` for futures configurations and asks for
`execution-terms`. Until the synthetic provider publishes `execution-terms`, replay
this lesson with the previous lock (joseph-mini `28c601da`, joseph-dal `af8724c5`).

## Run a local configuration

Set both `JOSEPH_BATCH_CONFIG` (a standard single-account YAML with absolute
revision paths) and `JOSEPH_BATCH_CALENDAR` (a reporting calendar accepted by
exchange-calendars). Install the corresponding authorized providers in the
kernel environment. Run 05 in a private directory. Invalid inputs fail instead
of switching to the demo. Inspect non-filled orders and use `tables` for
details. Keep local results private and never commit them to the example.

The original [factor helpers](factors.py) and [weekly selection](weekly_selection.py)
are independent reference tools only. Batch uses DAL for contract selection. See [source and assumptions](SOURCE.md) before using any
historical data.
