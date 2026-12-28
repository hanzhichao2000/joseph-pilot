# Guided ETF research

[GEM Classic](gem-classic/README.md) follows the Keller decision tree.
[China ETF](china-etf/README.md) adapts momentum to a different market.
Start with the example that matches your question.

| Lesson | GEM Classic | China ETF |
|---|---|---|
| 01 | [US stocks must clear the hurdle](gem-classic/01_strategy_idea.ipynb) | [Rank eligible funds](china-etf/01_strategy_idea.ipynb) |
| 02 | Compare adjusted open-to-open returns with trading costs | Build an independent cash ledger |
| 03 | Check a four-fund panel through DAL | Compare DAL and native inputs |
| 04 | Check monthly Alpha targets against the independent rule | Evaluate Alpha signals, portfolios and accounts |
| 05 | [Fund a switch at the next open](gem-classic/05_joseph_batch.ipynb) | [Review next-close fills](china-etf/05_joseph_batch.ipynb) |

The former simplified GEM series and its chapter 8 example have been retired.
Use [GEM Classic’s settings](gem-classic/batch.yaml) for the instruments,
costs and clock. The changed proxies and execution time affect comparisons
with historical examples.

## Read three results separately

First check which fund the signal selects. Next measure the return on target
weights over complete holding intervals. Finally inspect orders, fills, costs,
cash and holdings. A correct target can still leave the account underinvested.
Keep the independent reference separate from the installed Batch calculation.
Use the same dates and inputs when comparing two implementations.

## Historical inputs

For China, lesson 02 reads CNE directly. Lesson 03 uses the native reader as
a control for DAL. Use a dedicated lake for any authorized backfill and
protect the cache under `ETF_EVENTS`. Lessons 04 and 05 require verified
CNE revisions, the calendar and corporate actions. See the [China replay
guide](china-etf/README.md#batch-replay).

For GEM, lesson 02 can read an authorized local price panel. Lessons 03–05
require a matching manifest for historical inputs. A failed historical
request must stop. Run the synthetic example separately with the source
and manifest unset.

## Run in a clean workspace

Use Python 3.12, Git and uv on Linux or macOS. Keep this entire Pilot checkout
including `src`. Run from its root in a fresh directory. Environment names are
local. Use the reference kernel for 01–02, the full kernel for China 03 and
the Batch kernel for GEM 03–05 and China 04–05.

```sh
MINI_F2_SHA="77389cbc5b5e476346e0c33abcf7606c5a5b713c"
uv venv --python 3.12 .venv-reference
uv pip install --python .venv-reference/bin/python pandas pyarrow matplotlib ipykernel
uv venv --python 3.12 .venv-guided
uv pip install --python .venv-guided/bin/python pandas matplotlib ipykernel jupyterlab pytest exchange-calendars==4.13.4 \
  "git+https://github.com/hanzhichao2000/joseph-mini.git@$MINI_F2_SHA"
uv pip install --python .venv-guided/bin/python "git+https://github.com/hanzhichao2000/joseph-alpha.git@f3d529ebb0aaf4dc57a3d280d75d3bac3fae7631"
uv pip check --python .venv-guided/bin/python
.venv-reference/bin/python -m ipykernel install --prefix="$PWD/.venv-guided" --name reference
.venv-guided/bin/python -m ipykernel install --prefix="$PWD/.venv-guided" --name full
```

For both markets, run lessons 04 and 05 in the same locked Batch environment.
The Batch extra includes Mini, Alpha, the CNE and Tiingo providers and the bar
gateway. China reads verified local inputs. GEM defaults to synthetic examples and accepts authorized local manifests.

```sh
UV_PROJECT_ENVIRONMENT=.venv-batch uv sync --locked --no-editable --extra ux --extra batch
uv pip check --python .venv-batch/bin/python
.venv-batch/bin/python -m ipykernel install --prefix="$PWD/.venv-guided" --name batch \
  --env PATH "$PWD/.venv-batch/bin:\${PATH}"
```

Before starting Jupyter, complete the [GEM setup](gem-classic/README.md) or the
[China setup](china-etf/README.md). The Batch kernel puts its own scripts
first on PATH so the installed Joseph command and the Python runtime agree.
Launch the server from the repository root after registering the kernels.

```sh
.venv-guided/bin/jupyter lab notebooks/dual-momentum
```

Start each notebook in its own directory with a fresh kernel. Keep historical
inputs, credentials and private outputs outside Git. Follow the source-specific
storage rules in the [GEM guide](gem-classic/README.md#run-the-funded-account).
For China, publish only authorized summaries and charts. Record the software
version, input revisions and parameters for each comparison.
