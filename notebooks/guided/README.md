# Guided ETF research

Start with [GEM](gem/README.md) or try the [China adaptation](china/README.md).
GEM uses authorized live requests for historical US ETF data. China 01
uses generated weekdays by default. China 02–04 use historical exchange sessions.
Open the saved results without credentials. Review the market-specific setup
before executing code.

## Three questions in every lesson

1. **Factor signal** — freeze the score before looking at returns from the
   next entry close through the next switch. Only complete windows qualify.
2. **Simplified trading** — compound the adjusted returns of the target
   weights. Apply each closing weight to the following return without fees, slippage or lot rounding.
3. **End-to-end trading** — simulate whole units, cash, costs and distributions.
   Use account NAV to measure the outcome after fees.

01 works through a single decision. In 02–04 each lesson repeats the full
experiment from a fresh kernel. Compare the same row across lessons.

### Both ETF walkthroughs

| Lesson | Data | Factor and simplified portfolio | Account and performance |
|---|---|---|---|
| 02 | Direct CNE or Tiingo | pandas | pandas |
| 03 | Joseph DAL | pandas | Same cash ledger and metrics as 02 |
| 04 | Joseph DAL | Mini experimental analytics | Mini cash settlement and analytics |

Pilot constructs the forward returns and target weights. In both 04 lessons,
`joseph_mini.experimental.analytics` evaluates cross-sectional ranks, applies
closing weights to subsequent returns and measures both NAV paths.
The [adapter](replay.py) formats cash sessions and settlements. Mini receives
decisions based on the prior close. Only retrospective scoring sees future returns.

## Standalone reference boundary

For GEM, 01 and 02 read Tiingo directly. In 03 and 04 the DAL plugin supplies
prices and the native endpoint supplies distributions and splits. These live
requests produce no retained revision. The independent China 02 reads CNE directly. In 03 the native query supplies
only the 02 control. China 03 and 04 read daily prices through the Joseph DAL
CNE plugin. All three offer an explicit CNE backfill before the read.
Verify network access, retention and display rights before enabling it. Never pass credentials into a notebook. If storage is forbidden,
do not run a saving notebook, cache results or persist outputs. The China notebooks
support offline diagnosis. Historical Pilot runs still require verified DAL
revisions, exchange calendars, availability timestamps and corporate actions.
Stop if any are missing. Never substitute sample data for a failed request.

## Run in a clean workspace

Use Python 3.12, Git and uv on Linux or macOS. Keep this entire Pilot checkout
including `src`. Run from its root in a fresh directory. Environment names are
local. Do not install the Pilot distribution alongside Mini because their DAL
pins differ. The final GEM lesson imports the pure signal function from this checkout. The following commands use the public Mini cash batch review snapshot
from [#70](https://github.com/hanzhichao2000/joseph-mini/pull/70).

```sh
uv venv --python 3.12 .venv-reference
uv pip install --python .venv-reference/bin/python pandas pyarrow matplotlib ipykernel
uv venv --python 3.12 .venv-guided
uv pip install --python .venv-guided/bin/python pandas matplotlib ipykernel jupyterlab \
  "git+https://github.com/hanzhichao2000/joseph-mini.git@021c420ba9f63f6921ebed313bdbc0c65afc9b23"
.venv-reference/bin/python -m ipykernel install --prefix="$PWD/.venv-guided" --name reference
.venv-guided/bin/python -m ipykernel install --prefix="$PWD/.venv-guided" --name full
.venv-guided/bin/jupyter lab notebooks/guided
```

Before starting Jupyter, complete the [GEM setup](gem/README.md) or the
[China setup](china/README.md).

Open a strategy folder, select **reference** for 01 and 02, **full** for 03
and 04. Restart Kernel and Run All separately in each notebook. Start kernels
in the notebook's directory.
Save each lesson after a fresh Run All. Publish only authorized summaries,
annual returns, unit NAV and drawdown charts. Keep raw observations, individual
fills and credentials outside Git. Record the Git commit and parameters for
each replay. Mini supplies DAL `bba8aaaa347a1b9c3ee5d8a88629fd063060a9b8`.

## Adapt the lesson

Keep the four files and source notes together. Use the market-specific
calendar and action checks. Separate the independent ledger from Mini.
Check the decision date, next close and corporate actions before interpreting returns.
