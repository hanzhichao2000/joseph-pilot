# Synthetic ETF walkthrough

Follow [environment setup](../README.md) and read [the source notes](SOURCE.md).
Before starting Jupyter, install the reporting dependency for GEM 03 and 04.

```sh
uv pip install --python .venv-guided/bin/python "git+https://github.com/hanzhichao2000/joseph-copilot.git@d011615d9335f6899bc99b8f642a04df0bec7496"
```

The 2019-12-31 start provides warm-up for the first 2020-12-31 signal.
Replay 2021–2025 with fictional weekdays and 100,000 starting capital.
Use 5 bp per side, then compare 0, 5, 10 and 20 bp.

1. [Hand calculation](01_strategy_idea.ipynb) · reference kernel
2. [Independent cash book](02_independent_replication.ipynb) · reference kernel
3. [DAL transport](03_joseph_dal.ipynb) · full kernel
4. [Joseph backtest and Joseph Copilot report](04_joseph_full.ipynb) · full kernel

In 01 follow one entry to the next monthly switch. In 02–04 rank the two
equity proxies, compare full exposure with and without the BIL hurdle, then
reconcile those returns with cash accounts before and after fees. The last
decision still trades even though its forward month is incomplete.

Copy this folder alongside the original. Change `months = 12` to `months = 6`
in all four copies and restart each. Keep the original worked example as the
12-month control. Explain how the first choice and fee change.
