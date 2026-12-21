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
05 publishes synthetic contract-day, contract-catalog, trading-calendar, execution-cost
and contract-authority revisions and resolves the bindings in [batch.yaml](batch.yaml).
Notebooks 01–04 are executed on native inputs; the 05 batch run is verified in acceptance.
The pandas calculation only checks completed output.
The reference expects the supplied single-account example unchanged.

## Run a local configuration

Set both `JOSEPH_BATCH_CONFIG` (a standard single-account YAML with absolute
revision paths) and `JOSEPH_BATCH_CALENDAR` (a reporting calendar accepted by
exchange-calendars). Install the corresponding authorized providers in the
kernel environment. Run 05 in a private directory. Invalid inputs fail instead
of switching to the demo. Inspect non-filled orders and use `tables` for
details. Keep local results private and never commit them to the example.

The original [factor helpers](factors.py) and [weekly selection](weekly_selection.py)
remain available. See [source and assumptions](SOURCE.md) before using any
historical data.
