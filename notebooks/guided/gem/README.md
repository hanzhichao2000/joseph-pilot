# Global Equities Momentum · 2015–2024

All four saved lessons use Tiingo daily history. The initial month-end on
31 December 2013 and the 2014 sessions supply the 12-month lookback.
The simulation starts at USD 100,000 and charges 5 basis points per side.
Read the [source notes](SOURCE.md) for the calendar and dividend assumptions.

| Lesson | Question | Kernel |
|---|---|---|
| [01 · Strategy idea](01_strategy_idea.ipynb) | When do bonds replace the leading equity? | reference |
| [02 · Independent replication](02_independent_replication.ipynb) | How much does the defensive rule change returns? | reference |
| [03 · Joseph DAL](03_joseph_dal.ipynb) | Does the plugin reproduce the native daily accounts? | full |
| [04 · Joseph Mini](04_joseph_full.ipynb) | What do Mini analytics and cash settlement report? | full |

## Reproduce

Follow the [shared setup](../README.md) through kernel registration.
Install the calendar in both environments and the matching DAL plugin in
the full environment. Run from the Pilot root.

```sh
uv pip install --python .venv-reference/bin/python 'exchange-calendars==4.13.4'
uv pip install --python .venv-guided/bin/python 'exchange-calendars==4.13.4' \
  'git+https://github.com/hanzhichao2000/joseph-dal.git@bba8aaaa347a1b9c3ee5d8a88629fd063060a9b8#subdirectory=providers/tiingo'
```

Start Jupyter with an authorized `TIINGO_TOKEN` supplied privately in the
environment. Never paste it into a notebook. Restart the selected kernel
and run all cells. The native reader makes four live requests. The DAL
lessons also request prices through the plugin. These requests use memory
only. Errors or incomplete coverage stop the run. Later vendor revisions
can change the results.

Check account terms before requesting data, retaining outputs or sharing
reports. Keep raw prices, actions, credentials and trade records private.
For a sensitivity exercise change `months = 12` to `months = 6` in a local
copy and keep the same 2015–2024 evaluation dates.
