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
| [04 · Joseph Mini](04_joseph_full.ipynb) | What do Mini analytics and cash settlement report? | full |
| [05 · Joseph Batch](05_joseph_batch.ipynb) | Inspect [batch.yaml](batch.yaml) and run the installed CLI | full |

## Reproduce

Follow the [shared setup](../README.md) through kernel registration.
Install the calendar in both environments and the matching DAL plugin in
the full environment. Run from the Pilot root.

```sh
uv pip install --python .venv-reference/bin/python 'exchange-calendars==4.13.4'
uv pip install --python .venv-guided/bin/python 'exchange-calendars==4.13.4' \
  'git+https://github.com/hanzhichao2000/joseph-dal.git@ce241b88dc41cf3459bb5a8e403dc7a1bdf73b52#subdirectory=providers/tiingo'
```

Start Jupyter with an authorized `TIINGO_TOKEN` supplied privately in the
environment. Never paste it into a notebook. Restart the selected kernel
and run all cells. Each lesson makes four requests. Only 03 adds four native
requests for independent checks. These requests use memory
only. Errors or incomplete coverage stop the run. Later vendor revisions
can change the results.

Check account terms before requesting data, retaining outputs or sharing
reports. Keep raw prices, actions, credentials and trade records private.
For a sensitivity exercise change `months = 12` to `months = 6` in a local
copy and keep the same 2015–2024 evaluation dates.


## Batch replay

Run 05 in the full kernel after installing the provider. The notebook
passes the dual-momentum folder and Pilot source on the child process import path.
The plugin reads input once for all accounts. The cash engine writes daily
equity, cash, receivables and fees to a temporary `cash_daily.json`. Only
aggregate reports and charts are saved in the notebook.

The [configuration](batch.yaml) lists tradable symbols and the hurdle in
`universe`. The GEM strategy assigns four distinct symbols under `params.roles`.
Rotation binds its own account with `accounts: [Rotation]` and uses the `equal` portfolio. The momentum
lookback and review interval both count months. The default
`us_gate` compares US equities to the hurdle. To test a different rule in
05, change `gate` to `winner_gate` to compare the leading equity to the hurdle.
Only one fund is held at a time. The research lessons keep their original rule.
