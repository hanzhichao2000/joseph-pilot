# GEM Classic · Global Equities Momentum

At each month-end, compare the past 12 months of total returns. If US stocks
(SPY) fail to beat Treasury bills (BIL), hold bonds (BND). Otherwise hold the
stronger of SPY and international stocks (VEU), choosing SPY on a tie.
BIL sets the threshold and never receives an order.

This series follows the [Keller implementation of Antonacci’s rule](SOURCE.md).
Start with [one decision](01_strategy_idea.ipynb). Then compare the signal,
the return on a fully invested portfolio and the cash account separately.
All five lessons use the same [four-fund configuration](batch.yaml).
Lessons 01 and 02 run independently in the **reference** kernel.

## Run the first two lessons

Follow the [kernel setup](../README.md) and add the calendar and YAML reader
before starting Jupyter from the repository root.

```sh
uv pip install --python .venv-reference/bin/python exchange-calendars==4.13.4 PyYAML
```

Open [01](01_strategy_idea.ipynb) or [02](02_independent_replication.ipynb)
in its own directory, select **reference**, restart and run all. Both
examples work offline with synthetic data. Lesson 02 reads the roles, window and
trading cost from the [Batch configuration](batch.yaml).

For a private historical run of 02, set GEM_CLASSIC_PARQUET before launching
the kernel to one authorized Parquet file or a directory containing only
its partitions. Supply one series per run with day (New York session date),
symbol (ticker or exchange.ticker), open, close and adj_close in USD.
Use raw open and close and a total-return adjusted close. Include every
XNYS session from 2008-12-01 through 2025-12-31. Verify the input revision
before use. Never save private outputs in the distributed notebook.
Unset the variable to return to the example.

## Run the DAL and Alpha lessons

[03 · Joseph DAL](03_joseph_dal.ipynb) changes the reader. [04 · Joseph
Alpha](04_joseph_alpha.ipynb) also changes the score and target producer.
Lessons 03–05 use one locked **batch** kernel. From the Pilot root,
after creating the [Jupyter environment](../README.md), run the following
commands to register it.

```sh
UV_PROJECT_ENVIRONMENT=.venv-batch uv sync --locked --no-editable --extra ux --extra batch
uv pip check --python .venv-batch/bin/python
.venv-batch/bin/python -m ipykernel install --prefix="$PWD/.venv-guided" --name batch \
  --env PATH "$PWD/.venv-batch/bin:\${PATH}"
```

Restart the selected kernel and run all cells. With no settings, 03 and
04 use DAL memory admission for the same synthetic panel as 02. The first
table shows the number of observations per field. Check the data label
before interpreting the chart.

For an authorized offline replay, set these environment variables privately
before starting Jupyter. Use only trusted manifests with intact revision files.

| Variable | Meaning |
| --- | --- |
| GEM_CLASSIC_SOURCE | `ifind` for the main series or `tiingo` for a separate control |
| GEM_CLASSIC_MANIFEST | Absolute path to the corresponding DAL spot-bar preflight manifest |
| GEM_CLASSIC_CONTROL_MANIFEST | Optional Tiingo manifest for the side-by-side comparison in 03 with iFinD primary |

Each manifest must cover the exact four symbols and all 4,298 XNYS
sessions. The required fields are raw OHLC in USD, volume in shares and
total-return adjusted close. Only use the Tiingo mode with rights to
replay an existing persistent revision. The explicit cache setting admits
that revision. The lessons request strict local replay with no live fallback.
No data credentials are needed. Unset all three variables to restore the
example. Keep private input paths and historical outputs out of Git.

The iFinD provider handles the BND ticker transition. Compare adjusted
returns across sources because their level anchors differ. iFinD acquisition
timestamps and Tiingo assumed availability do not prove what was visible
at a historical close. The lessons measure retrospective signal and
reference-return parity. The funded simulation requires separate inputs
for distributions, cash availability and security status.

## Run the funded account

Open [05 · Joseph Batch](05_joseph_batch.ipynb) with the **batch** kernel.
Run all cells from a fresh kernel. The example uses the first six months
of 2010, with invented prices and a simulated distribution. It exercises
the same installed components as the historical study. The output shows
the resolved account settings, warnings, a fill trace, cancellations,
receivables, settlement and closing exposure.

For the historical window select one authorized source and manifest as
above. Set `GEM_CLASSIC_VOLATILE_DIR` to a private, writable memory-backed
directory outside the repository. Verify the storage policy locally.
Mini requires temporary files for its authenticated input bundle and
account results. The helper uses a temporary subdirectory and releases it
after reading the published tables. Do not run with a source whose terms
prohibit this use. Keep historical notebooks unsaved, disable autosave
for those sessions and clear all outputs before saving. For programmatic
runs, execute in memory and retain only permitted aggregate evidence.

The [Batch helper](classic_batch.py) prepares four DAL roles. It passes
raw OHLC and volume, the XNYS calendar, assumed listing and trading
status, and explicit research actions to Mini. Publication at the ex-date
close is simulated. The 2017-11-30 BIL conversion is a separate input
with a 0.5 ratio. The default cash threshold is a research choice.
Inspect both alternative counts before interpreting small inferred amounts.
All warnings apply even when the sensitivity counts agree.

The [checks](classic_checks.py) trace fills to the original decision
and next session open, verify daily holdings against signed fills,
match the cash ledger and test dividend entitlements against prior
holdings. Review actual exposure after a switch. Compare the filled buy with
the available cash and net sale proceeds. The chart shows closing
account equity. Do not compare the final December close directly to
the earlier opening boundary in 04.

## Reading order

| Lesson | Question | Evidence to inspect |
| --- | --- | --- |
| 01 · Strategy idea | What could the investor know at the decision? | One month-end decision and its next eligible open |
| 02 · Independent replication | Does the decision tree match the reference? | Monthly returns by ETF, gate, winner, target and first disagreement |
| 03 · Joseph DAL | Does changing the data source change the decision? | Session coverage, adjusted returns, raw opens and adjustment changes |
| 04 · Joseph Alpha | Does the installed strategy reproduce the independent targets? | Exact decision timestamps and target identities, including ties |
| 05 · Joseph Batch | What could the account actually buy? | Orders, fills, cancellations, fees, cash, positions and equity |

## One configuration for the funded comparison

[batch.yaml](batch.yaml) specifies the four instruments, the monthly rule,
the Rotation account and the execution settings. Its Tiingo mapping defines
the historical request. [study.yaml](study.yaml) contains the independent
reference and scenario assumptions. In 05, the helper binds the selected
input to the four prepared DAL roles before invoking Mini. A direct run
of the base YAML alone omits that preparation.

| Setting | Study value |
| --- | --- |
| Selection | One Rotation account with SPY, VEU and BND as possible holdings and BIL as the hurdle |
| Calendar | XNYS, America/New_York, regular session 09:30–16:00. Respect exchange holidays and early closes |
| History | Warm up from 2008-12-01. Evaluate 2010-01-01 through 2025-12-31 |
| Data | Run iFinD first and Tiingo separately on the same sessions. Use a single source for both prices and inferred events in each run |
| Inputs | Supply daily raw bars, trading calendar, security status and corporate actions. Record assumptions with the research inputs |
| Account | USD 100,000, whole shares, lot size 1. Set rotation gross to 0.97. Change only gross to 1.00 for the cash sensitivity check |
| Execution | Composed event path, daily NaiveBarGateway, fill_timing next_open, omit participation |
| Costs | commission_bp 10 on each side, round_fees false, zero modeled slippage |

The 3% reserve is a target. Overnight gaps can still make an order
unaffordable. Check available cash at submission and again at the open.
For this daily cash account, omitting `accounts[].funding_policy` selects
`sell_then_buy`. Mini links both orders before the open. The simulation
assumes the buy can use net proceeds from a confirmed sale in the same
opening batch. An incomplete sale cannot fund the linked buy. A first
purchase from cash alone can still be cancelled in full after a gap.

To compare simultaneous submission, set `funding_policy: sell_and_buy`
on the Rotation account in [batch.yaml](batch.yaml), next to `lot_size`.
That mode limits the buy to cash available before the sale. Neither mode
spends unpaid dividends. Compare the first closing weight after each
switch with the intended weight.

Check both status and filled quantity. A cancelled buy can have one
opening fill and a cancelled remainder. The checks reconcile the fill
and its fee against a completed sale and verify that the remaining cash
cannot buy another share. A cancellation with zero shares has no fill.

## How to read the comparison

1. Use 13 consecutive month-end adjusted closes for each decision. Stop
   on missing observations. Compare the four input returns before
   attributing a different target to the strategy.
2. Compare the frictionless target return with a fully invested reference
   that includes turnover costs. Use identical open-to-open intervals.
   Within the evaluation window, expect 192 eligible entry boundaries
   and 191 complete intervals. The 2025-12-01 open ends the last complete
   interval. Omit a terminal liquidation fee. A December month-end signal
   has no executable next open in the window.
3. Compare the funded account on the same boundaries, then show its
   separate 2025-12-31 closing value. Trace discrepancies to the first
   differing decision, order, fill or cash entry. Report the cash reserve,
   share rounding, fees and dividend timing alongside performance.

The reference uses adjusted prices. Account fills and marks use raw
prices with explicit actions. Verify each fill against the order and
the next session's open, and reconcile equity to the account ledger.
Pilot supplies configuration and displays component output. Missing
account records must remain visible.

Use installed packages in a single locked Batch environment. Record package
versions, input and scenario digests, and warnings with each private run.
Keep credentials, observations, manifests and run outputs outside Git.
