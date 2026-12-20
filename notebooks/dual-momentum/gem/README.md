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
directory, so it rejects this configuration.

In [batch.yaml](batch.yaml), compare the four input symbols with the three
tradable funds. BIL supplies the hurdle only. At the last New York close
each month, SPY must beat BIL on 12-month adjusted returns. If it does,
hold the stronger of SPY and ACWX. Otherwise hold AGG. Equal weight reviews
monthly and the single-fund accounts invest once.

The model uses the next session’s raw close for fills and credits dividends
on the ex-date. It assumes closing prices are available at session close.
Actual receipt and payment times can differ. Changes to vendor history can
change the results.
