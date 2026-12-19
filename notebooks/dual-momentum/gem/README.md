# Global Equities Momentum · 2015–2024

All five saved lessons use Tiingo daily history. The initial month-end on
31 December 2013 and the 2014 sessions supply the 12-month lookback.
The simulation starts at USD 100,000 and charges 5 basis points per side.
Read the [source notes](SOURCE.md) for the calendar and dividend assumptions.

| Lesson | Question | Kernel |
|---|---|---|
| [01 · Strategy idea](01_strategy_idea.ipynb) | When do bonds replace the leading equity? | reference |
| [02 · Independent replication](02_independent_replication.ipynb) | Does GEM beat monthly equal weighting after costs? | reference |
| [03 · Joseph DAL](03_joseph_dal.ipynb) | Does the plugin reproduce the native daily accounts? | full |
| [04 · Joseph Mini](04_joseph_full.ipynb) | What do Mini analytics and Batch execution report? | full |
| [05 · Joseph Batch](05_joseph_batch.ipynb) | Inspect [batch.yaml](batch.yaml) and run the installed CLI | full |

## Reproduce

The saved run uses local review builds of Mini (`607dfabc`) and the Tiingo DAL plugin (`ea236586`). Released packages may lack these interfaces.
Check for `joseph_dal_tiingo.batch` and `TiingoProvider.configure_export`
with `include_actions` before running. Install the matching builds in a
Python 3.13 environment with pandas, exchange-calendars, matplotlib, PyYAML,
pyarrow and ipykernel. The 04 kernel also needs Joseph Alpha. Point `TIINGO_DAILY_DIR` at an authorized local directory
containing each ticker's retained `bars.jsonl` and `receipt.json`. Each record
must include dividend and split fields; incomplete action data stops the run.
Keep raw data and credentials private and check data-use rights before retaining
or sharing results.

To create a retained dataset with an authorized Tiingo account, supply
`TIINGO_TOKEN` privately as an environment variable and export each instrument
with the official provider. For example, given `mapping`, `days`, `start`, `end`
and an empty per-ticker output directory `destination`:

```python
import os
from joseph_api import resolve_auth
from joseph_dal.protocols import Window
from joseph_dal.publish import publish_revision
from joseph_dal_tiingo import TiingoProvider

provider = TiingoProvider(resolve_auth(TiingoProvider.auth, explicit={"token": os.environ["TIINGO_TOKEN"]}))
provider.configure_export(mapping, days, enable_persistent_cache=True, include_actions=True)
publish_revision(provider, "daily_bars", Window(start=start, end=end), destination, receipt_name="receipt.json")
```

Use SPY, ACWX, AGG and BIL mappings and XNYS sessions from 2013-12-31 through
2024-12-31. Run each notebook from its lesson directory with a fresh full kernel.
Lesson 03 compares the direct retained-data reader with the official DAL reader.
Later data revisions can change results. For sensitivity, change `months = 12`
to `months = 6` in a local copy of lessons 01–03; Batch uses 12 months.

## Batch replay

Lessons 04 and 05 use `batch.yaml`, the Tiingo DAL batch provider, and the
`NaiveBarGateway`. The configuration starts at the December 2014 decision close;
performance begins at the next US session. Each account has its own output folder
with daily equity, fills and orders. Momentum uses the previous year's month-end
adjusted close; the gateway matches whole-share orders at the next close, with
5 basis points commission per side and zero slippage. Orders use available funds
at decision time, so a price increase may prevent a planned purchase.

The batch provider requires an authorized local Tiingo daily data directory in
`TIINGO_DAILY_DIR`. A complete corporate-action record is required. Dividends are credited on the
ex-date as a teaching assumption; actual payment dates can differ.
