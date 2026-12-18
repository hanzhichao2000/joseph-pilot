# Guided ETF research

Start with [GEM](gem/README.md) or try the [China adaptation](china-etf/README.md).
GEM uses authorized live requests for historical US ETF data. China 01
uses generated weekdays by default. China 02–05 use historical exchange sessions.
Open the saved results without credentials. Review the market-specific setup
before executing code.

## Pilot teaching standard

Use five standalone, executed notebooks per strategy. Lead with the trading
idea in 01. Draw the choice, information cutoff and earliest fill. Use a
handwritten or third-party implementation throughout 02. In 03 change only
data access to Joseph DAL and check both inputs and daily account results
against the native reader. In 04 use Joseph components for data, strategy,
analytics and settlement. Keep independent comparisons in tests. In 05 read the
YAML, run the installed `joseph batch` command and interpret only funded
profit and loss. Compare 04 and 05 on every date outside the lessons.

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
| 04 | Joseph DAL | Alpha factors, selection and weights, Mini analytics | Mini cash settlement and analytics |
| 05 | Joseph DAL | Same strategy via a Pilot cash plugin | Joseph Batch and funded reports only |

Pilot supplies calendar alignment and strategy-specific rules. Alpha produces the investment targets. In both 04 lessons,
`joseph_mini.experimental.analytics` evaluates cross-sectional ranks, applies
closing weights to subsequent returns and measures both NAV paths.
The [adapter](replay.py) formats cash sessions and settlements. Mini receives
decisions based on the prior close. Only retrospective scoring sees future returns.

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
local. Do not install the Pilot distribution alongside Mini because their DAL
pins differ. GEM imports its signal rule from this checkout. The commands below use the matching named-account interface and daily plugins.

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

Before starting Jupyter, complete the [GEM setup](gem/README.md) or the
[China setup](china-etf/README.md).

Open a strategy folder, select **reference** for 01 and 02, **full** for 03
through 05. Restart Kernel and Run All separately in each notebook. Start kernels
in the notebook's directory.
Save each lesson after a fresh Run All. Publish only authorized summaries,
annual returns, unit NAV and drawdown charts. Keep raw observations, individual
fills and credentials outside Git. Record the Git commit and parameters for
each replay. Verify the landed Mini pin and its DAL dependency before a replay.

## How 05 assembles the account

Run only trusted configurations. Mini loads Alpha's components and discovers
the installed cash gateway automatically. Only `dual_momentum_batch` belongs in
`plugins` for these lessons. It registers GEM and prepares daily inputs.
Each strategy references a weighting rule in `portfolios` and binds one separate,
equally funded account using `strategies[].accounts: [account_id]`. The account ID labels the report.
The gateway quotes net orders. Mini sizes whole units, settles cash and
writes daily results to `cash_daily.json`. Inspect `cash_run.json` for
account assignments, benchmark names and effective gateway settings.

The 05 configuration previews show the current YAML. The charts and funded
results still come from an earlier run.
The previous setup pinned Mini `e15cc409f104b94d2241633a6503b838f42afd86`
and Alpha `bed5fd7066f91945086028399c376669581c7fb3`; the precise versions
behind the saved historical charts are not recorded. These results have not
been rerun on real daily data with the new configuration. For a fresh comparison
rerun 04 and 05 with the same authorized inputs and compare every daily account.

The guided daily builder supplies Mini's mandatory offline pre-gateway admission
check. China accepts a nonempty subset of its listed funds; GEM requires its
complete four-fund dataset. Both require the source combination shown in their
YAML, dates within 2015-01-01 through 2024-12-31 inclusive, and at least one
exchange session in the requested range (XSHG for China, XNYS for GEM). The
builder checks again. Admission does not guarantee data availability or
completeness; later data loading can still reject the run. A custom daily builder
must provide its own synchronous `validate_cash_universe(config)` and return
`True` only after checking every symbol against its own offline dataset catalog;
migrate it before upgrading Mini.

Run the admission integration tests in the guided environment; the flag makes
missing guided dependencies a failure rather than a skip:

```sh
JOSEPH_GUIDED_TESTS=1 PYTHONPATH=src .venv-guided/bin/python -m pytest -q tests/notebooks/test_dual_momentum_batch_admission.py
```

If a Mini upgrade or adapter migration fails validation, stop the run and restore
the previously verified Mini and adapter versions together with their original
configuration. The prior path does not provide Mini-enforced admission. No
specific rollback release has yet been established; do not automatically fall back.

Each lesson supports the source combination shown in its YAML. The DAL
plugin supplies daily bars. Pilot uses exchange calendars and checks
corporate actions against the configured source. China uses local notices
and GEM receives actions with the Tiingo bars. Index names describe ETF
exposure. All trades use the listed ETF symbols.

To test friction, set `trading_gateway.params.commission_bp` to
zero or change `slippage_bp` and rerun 05. The Fees column shows commissions.
Slippage changes the execution price and therefore account P&L.
The only supported timing here is the next session's close.

## Adapt the lesson

Keep the five files, batch.yaml and source notes together. Use the market-specific
calendar and action checks. Separate the independent ledger from Mini.
Check the decision date, next close and corporate actions before interpreting returns.
