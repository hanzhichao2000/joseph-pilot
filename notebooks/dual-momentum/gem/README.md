# Global Equities Momentum · 2015–2024

All five lessons use Tiingo daily history. The initial month-end on
31 December 2013 and the 2014 sessions supply the 12-month lookback.
The simulation starts at USD 100,000 and charges 5 basis points per side.
Read the [source notes](SOURCE.md) for the calendar and dividend assumptions.

| Lesson | Question | Kernel |
|---|---|---|
| [01 · Strategy idea](01_strategy_idea.ipynb) | When do bonds replace the leading equity? | reference |
| [02 · Independent replication](02_independent_replication.ipynb) | Does GEM beat monthly equal weighting after costs? | reference |
| [03 · Joseph DAL](03_joseph_dal.ipynb) | Does the plugin reproduce the native daily accounts? | full |
| [04 · Joseph Mini](04_joseph_full.ipynb) | What do Mini analytics and the in-memory Batch report? | batch |
| [05 · Joseph Batch](05_joseph_batch.ipynb) | How does [Batch](batch.yaml) compare five accounts in memory? | batch |

## Reproduce

Follow the [shared setup](../README.md) through kernel registration.
For lessons 01–03, install the calendar in both environments and the matching DAL plugin in
the full environment. Run from the Pilot root.

```sh
uv pip install --python .venv-reference/bin/python 'exchange-calendars==4.13.4'
uv pip install --python .venv-guided/bin/python 'exchange-calendars==4.13.4' \
  'git+https://github.com/hanzhichao2000/joseph-dal.git@ce241b88dc41cf3459bb5a8e403dc7a1bdf73b52#subdirectory=providers/tiingo'
```

Start Jupyter with an authorized `TIINGO_TOKEN` supplied privately in the
environment. Never paste it into a notebook. Restart the selected kernel
and run all cells. Each of lessons 01–03 makes four requests. Only 03 adds four native
requests for independent checks. These requests use memory
only. Errors or incomplete coverage stop the run. Later vendor revisions
can change the results.

Check account terms before requesting data, retaining outputs or sharing
reports. Keep raw prices, actions, credentials and trade records private.
For a sensitivity exercise change `months = 12` to `months = 6` in a local
copy and keep the same 2015–2024 evaluation dates.


## Batch replay

Use a separate kernel for 04 and 05. They need Mini with in-memory Batch and the UX
extra, Alpha with `joseph_alpha.gem.GEM`, DAL with its Tiingo memory extra,
and the bar gateway with unrounded fees. The older provider pin above is
for 03. Lesson 04 calls the Alpha components explicitly and then runs the
same in-memory Batch entry as 05. Batch calculates its own decisions from the
configured rules, independently of the teaching targets. The two Tiingo reads
may observe different revisions; per-decision equality is not established.

Supply `JOSEPH_TIINGO_TOKEN` privately before starting the kernel (lessons
01–03 read the same value as `TIINGO_TOKEN`). Disable
autosave, open 04 or 05 from this folder and run all cells. Keep the results
in memory and clear market-derived outputs before saving. Lesson 05 retains only
the data-free configuration display. The CLI requires an output
directory, so it rejects this configuration. Follow the
[private live protocol](#private-live-protocol) and the
[data rights](#data-rights-and-what-may-be-shown) below.

In [batch.yaml](batch.yaml), compare the four input symbols with the three
tradable funds. BIL supplies the hurdle only. At the last New York close
each month, SPY must beat BIL on 12-month adjusted returns. If it does,
hold the stronger of SPY and ACWX. Otherwise hold AGG. Equal weight reviews
monthly and the single-fund accounts invest once.

[batch_classic.yaml](batch_classic.yaml) is a separate GEM Classic configuration
coexisting with the pool above: it adds `NYSE_ARCA.VEU` (Tiingo ticker `VEU`) and
`NASDAQ.BND` (Tiingo ticker `BND`) alongside SPY, ACWX, AGG and BIL through the same
explicit Tiingo mappings, trades SPY, VEU and BND with BIL as the hurdle, keeps AGG
and ACWX in the universe for single-fund benchmarks, and uses internal symbols end
to end. For research reference only, `adj_open` is derived as `open * adj_close / close`
in `gem_history.py` (`derive_adj_open`) and reconciled with native Tiingo `adjOpen`
(`reconcile_adj_open`); Tiingo `mappings` always use bare tickers, never `.P` or `.O`
vendor suffixes, and the configuration stays in memory without `futures_v2` or
`lake_snapshots`.

The model uses the next session’s raw close for fills and credits dividends
on the ex-date. It assumes closing prices are available at session close.
Actual receipt and payment times can differ. Changes to vendor history can
change the results.

## Lesson 05 · five cells, no saved results

[05_joseph_batch.ipynb](05_joseph_batch.ipynb) keeps the same five code cells as
[China 05](../china-etf/05_joseph_batch.ipynb): show the configuration, run
Batch, read the published accounts, display net profit, summary and annual
returns, then plot growth and drawdown. Because Tiingo data may not be stored,
the notebook carries only the configuration display on GitHub. The tables and
the figure exist in a private session. The markdown therefore teaches how to
read them before you run:

- **Fee impact.** Rotation pays five basis points per side only in the months
  when the decision changes the holding. Equal weight pays a small amount in
  most months because rebalancing trades only the drift. The single-fund
  accounts pay once, about 50 USD on the first 100,000 purchase.
- **Dividend timing.** Cash is credited on the ex-date and becomes spendable
  at once, while the fund pays later. The daily table records the accrual and
  the payment separately.
- **Relative drawdown.** The lower panel compares each path with its own
  previous peak. Read Rotation against Equal weight for depth and recovery
  time, not from a shared starting point.

A month-end decision is the signal date; its fill is the next session. Keep the
two apart when you audit the tables.

## Reconcile 02 with 05

[gem_check.py](../gem_check.py) compares the independent 02 ledger with the 05
accounts in memory and audits the Batch tables alone. Run it from the Pilot root
after activating the 04–05 environment from the shared setup. It makes
eight Tiingo requests and writes nothing unless you pass `--output`:

```sh
python notebooks/dual-momentum/gem_reconcile.py \
  --env-file /path/to/private.env --output /path/to/private/reconciliation.json
```

The driver executes 02 cells 1, 3, 5, 7, 9 and 05 cells 2, 4, 6 in separate
namespaces of one interpreter, then compares daily equity per account:
Rotation, Equal_weight, SPY, ACWX and AGG over 2,516 XNYS sessions within an
absolute tolerance of 1e-7 USD, reporting the first differing date. The audit
lists, per account, the first and last signal dates (month-end closes) and fill
dates (next sessions), every order and fill outside the next session, unfilled
orders, whether BIL was ever traded, dividend accruals, fees, and whether the
last signal still has a forward session. Equality of daily equity does not
establish per-decision equality, and later vendor revisions can change results.

The checks run offline on synthetic vectors in CI
(`tests/notebooks/test_gem_reconciliation.py`); no token is needed. Run the
self-test anywhere with `python notebooks/dual-momentum/gem_check.py`.

## Private live protocol

1. Build the 04–05 environment from the [shared setup](../README.md) and keep
   it inside your checkout; it is not tracked.
2. Load `JOSEPH_TIINGO_TOKEN` and `TIINGO_TOKEN` into the kernel environment
   from a private file before starting. Never paste either into a cell, a
   command line or a log.
3. Run with autosave and checkpoints off: the reconciliation from the Pilot
   root first, then 05 in a fresh kernel started in this folder. Expect five
   accounts and 2,516 sessions.
4. Stop on the first HTTP 429. Record `Retry-After` if present, do not retry,
   and do not substitute cached or synthetic data.
5. Keep executed notebooks, figures and the reconciliation report under a
   private directory outside Git and share them privately. Clear every
   market-derived output before saving a notebook into the repository; 05 keeps
   only its configuration display.

## Data rights and what may be shown

Tiingo's [Terms of Use](https://www.tiingo.com/tos/) (Version 1, effective
16 January 2022; check the page for later edits) govern every lesson here.

- §1.6(a): Starter and trial plans "may not write, save, archive, back up, or
  otherwise retain Tiingo Data in any persistent or durable storage" and may
  "process Tiingo Data only transiently in volatile memory or in a temporary,
  non-persistent cache". GEM therefore has no frozen revision like the China
  lessons: 01–05 keep Tiingo rows in memory and never write one to disk.
- §7.3: "All data via the API is for internal consumption only." Redistribution
  needs Tiingo's permission and the attribution "Data sourced by Tiingo" with a
  link to tiingo.com.
- §1.6 "Derived Products" may not permit reconstruction of the underlying
  series: no anchor, reference value, key, lookup table or sufficiently
  complete sequence. A whole-share, single-fund account's daily NAV is a
  rescaled price series, so publishing those curves or tables would effectively
  redistribute Tiingo data. Aggregate summaries and annual returns are lower
  risk but remain the owner's decision.

| Surface | May show |
|---|---|
| GitHub: 05 notebook, READMEs, batch.yaml, gem_check | configuration, rules, run guide, the data-free configuration display; no results |
| Private session | executed tables, figure, reconciliation report; shared privately, never committed |
| Any published performance | only with the owner's explicit redistribution authorization and Tiingo attribution |

Lessons 01–03 keep saved outputs from earlier runs; whether those aggregate
tables and charts may stay published is the owner's decision under the same
terms. The reconciliation report holds counts, dates and error magnitudes
only, never prices.
