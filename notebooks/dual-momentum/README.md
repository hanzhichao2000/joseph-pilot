# Guided ETF research

Start with [GEM](gem/README.md) or try the [China adaptation](china-etf/README.md).
GEM uses authorized live requests for historical US ETF data. China 01–05
use historical exchange sessions and locally verified inputs.
Open [China 05](china-etf/05_joseph_batch.ipynb) to inspect saved results.
[GEM 05](gem/05_joseph_batch.ipynb) keeps results in memory; its markdown
teaches the reading cues and [gem_check.py](gem_check.py) reconciles the
independent 02 ledger with the Batch accounts. Review the market-specific
setup and the [GEM data rights](gem/README.md#data-rights-and-what-may-be-shown)
before executing code.

## Pilot teaching standard

Use five standalone notebooks per strategy. Lead with the trading
idea in 01. Draw the choice, information cutoff and earliest fill. Use a
handwritten or third-party implementation throughout 02. In 03 change only
data access to Joseph DAL and check both inputs and daily account results
against the native reader. In 04 use Joseph components for data, strategy,
analytics and an independent Batch account run. Keep independent comparisons in tests. In 05 read the
YAML, run the installed Batch engine and interpret only funded
profit and loss. Compare results only when inputs and assumptions are aligned; no per-decision equality is established here.

### Three research questions in 01–04

1. **Factor signal** — freeze the score before looking at returns from the
   next entry close through the next switch. Only complete windows qualify.
2. **Simplified trading** — compound the adjusted returns of the target
   weights. Apply each closing weight to the following return without fees, slippage or lot rounding.
3. **End-to-end trading** — simulate whole units, cash, costs and distributions.
   Use account Net Asset Value (NAV) to measure the outcome after fees.

01 works through a single decision. In 02–04 each lesson repeats the full
experiment from a fresh kernel. Compare the same row across lessons.

### Reading the evidence

Declare success criteria before showing results. Only consider a strategy
a candidate for further validation when **all three stages** support it.
Explain weak or missing evidence even when the final return is positive.
The ETF examples ask whether mean rank correlation and the complete rule’s
mean advantage are positive, whether exact weights beat equal weighting and
whether the funded account still wins with no deeper maximum drawdown.
A positive historical result alone cannot establish future performance.

Use the same eligible basket at the same review frequency. Plot every main
strategy and equal weight prominently. Draw individual holdings with thin lines.
Show drawdown for every main strategy and the equal-weight benchmark. Include all funded paths
in annual returns. Label shorter histories and leave unavailable years blank.
BIL sets the GEM hurdle. Only SPY, ACWX and AGG are investable.
China starts with three ETFs and adds the fourth after a complete lookback.

### Both ETF walkthroughs

| Lesson | Data | Factor and simplified portfolio | Account and performance |
|---|---|---|---|
| 02 | Direct CNE or Tiingo | pandas | pandas |
| 03 | Joseph DAL | pandas | Same cash ledger and metrics as 02 |
| 04 | Joseph DAL | Alpha factors, selection and weights, Mini analytics | Installed Batch settlement and Mini analytics |
| 05 | Joseph DAL | Registered Alpha components | Joseph Batch and funded reports only |

Pilot supplies calendar alignment and strategy-specific rules. Alpha produces the investment targets. In both 04 lessons,
`joseph_mini.experimental.analytics` evaluates cross-sectional ranks, applies
closing weights to subsequent returns and measures both NAV paths.
Both 04 lessons then run the installed Batch entry used by 05. Batch calculates its own decisions from the configured rules; it does not receive the teaching targets, and their equality is not established. Only retrospective scoring sees future returns.

## Standalone reference boundary

For GEM, 01 and 02 read Tiingo directly. In 03–05 the DAL plugin supplies
prices, distributions and splits together. Only 03 also makes a native control request per fund. These live
requests produce no retained revision. The independent China 02 reads CNE directly. In 03 the native query supplies
only the 02 control. China 03–05 read daily prices through the Joseph DAL
CNE plugin. 02–04 offer a separate CNE backfill. Use a dedicated lake and protect the DAL cache under `ETF_EVENTS`.
Verify network access, retention and display rights before enabling it. Never pass credentials into a notebook. If storage is forbidden,
do not run a saving notebook, cache results or persist outputs. The China notebooks
support offline diagnosis. Historical Pilot runs still require verified DAL
revisions, exchange calendars, availability timestamps and corporate actions.
Stop if any are missing. Never substitute sample data for a failed request.

## Run in a clean workspace

Use Python 3.12, Git and uv on Linux or macOS. Keep this entire Pilot checkout
including `src`. Run from its root in a fresh directory. Environment names are
local. The setup below is for 01–03. Use the separate 04–05 environment below
for the current component pins.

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
.venv-guided/bin/jupyter lab notebooks/dual-momentum
```

For GEM 04 and 05, install the Batch extra in a separate environment.
The lock selects Mini, Alpha, DAL and the Tiingo plugin. The calendar and
symbol mappings live under `dal.providers` in [batch.yaml](gem/batch.yaml).
Both sources default to in-memory admission. Keep the Tiingo token outside
the file.

```sh
UV_PROJECT_ENVIRONMENT=.venv-gem-batch uv sync --locked --extra ux --extra batch
uv pip check --python .venv-gem-batch/bin/python
.venv-gem-batch/bin/python -m ipykernel install --prefix="$PWD/.venv-guided" --name gem-batch
```

For China 04 and 05, create a separate environment from the Pilot lock and install
these matching component revisions. The Pilot package is optional for these
lessons; the components do not import it.
The first sync is controlled by Pilot’s `uv.lock`. The subsequent install can
change that resolved graph: its direct Git revisions are pinned, but its
transitive dependencies (including the calendar lower bound) are not locked by
Pilot. Record the final resolved package versions for a replay; this procedure
alone does not reproduce an identical complete environment.

```sh
UV_PROJECT_ENVIRONMENT=.venv-batch uv sync --locked --extra ux
uv pip install --python .venv-batch/bin/python \
  'joseph-mini[ux] @ git+https://github.com/hanzhichao2000/joseph-mini.git@4400e69e26b260131a6fcc46a78d991e35f6a9e2' \
  'joseph-alpha @ git+https://github.com/hanzhichao2000/joseph-alpha.git@926621605bda9580587f67b8836c59179bec35eb' \
  'joseph-dal-cnequity @ git+https://github.com/hanzhichao2000/joseph-dal.git@473bd0baae4fbc16f3270a8d93bede1c8a54eddb#subdirectory=providers/cnequity' \
  'joseph-trading-gw @ git+https://github.com/hanzhichao2000/joseph-trading-gw.git@4e40fd3f9a0c07a9f083536402fc09d89a906391' \
  'joseph-trading-gw-bar @ git+https://github.com/hanzhichao2000/joseph-trading-gw.git@4e40fd3f9a0c07a9f083536402fc09d89a906391#subdirectory=plugins/bar' \
  'exchange-calendars>=4.13.4'
uv pip check --python .venv-batch/bin/python
.venv-batch/bin/python -m ipykernel install --prefix="$PWD/.venv-guided" --name batch
```

Before starting Jupyter, complete the [GEM setup](gem/README.md) or the
[China setup](china-etf/README.md).

Open a strategy folder, select **reference** for 01 and 02 and **full** for 03.
For 04 and 05, select **gem-batch** for GEM or **batch** for China. Restart Kernel and Run All separately in each notebook. Start kernels
in the notebook's directory.
Clear Tiingo outputs before saving. For China, publish only authorized
summaries, annual returns, unit NAV and drawdown charts. For GEM, nothing
derived from Tiingo leaves a private session without the owner's explicit
redistribution authorization and Tiingo attribution; see the
[GEM data rights](gem/README.md#data-rights-and-what-may-be-shown). Keep raw
observations, individual fills and credentials outside Git. Record the Git commit and parameters for
each replay. Verify the landed Mini pin and its DAL dependency before a replay.

## How 05 assembles the account

Inspect the full component paths and price fields in each configuration.
The momentum factor reads adjusted closes. Orders use the next session’s
raw close. Check distributions and fund conversions separately from the
factor series. Each strategy and benchmark has its own funded account.

[China 05](china-etf/README.md) runs the installed CLI on frozen local
CNE revisions and reads the new output directory. [GEM 05](gem/README.md)
uses the same engine in process. Tiingo bars and results stay in memory.
Both stop on missing required inputs. Neither requires a Pilot strategy
plugin. The two 04 lessons call the Alpha components explicitly for teaching,
then independently run the same Batch entry and read its published accounts.

Run the admission checks in the guided environment.

```sh
JOSEPH_GUIDED_TESTS=1 PYTHONPATH=src python -m pytest -q tests/notebooks/test_dual_momentum_batch_admission.py
```

GEM adds an in-memory reconciliation of the independent 02 ledger with the 05
accounts, [gem_check.py](gem_check.py), covered offline by
`tests/notebooks/test_gem_reconciliation.py`. Its live driver runs both
lessons in one process of the 04–05 environment; see the
[GEM reconciliation](gem/README.md#reconcile-02-with-05).

## Adapt the lesson

Keep the five files, batch.yaml and source notes together. Use the market-specific
calendar and action checks. Separate the independent ledger from Mini.
Check the decision date, next close and corporate actions before interpreting returns.
