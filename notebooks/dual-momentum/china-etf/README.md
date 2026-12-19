# China ETF rotation

[01 · Hand calculation](01_strategy_idea.ipynb) illustrates one decision on
generated weekdays by default. Its prices and dates differ from the decade.

Run the same 2015–2024 experiment with 2014 warm-up in four ways.

| Lesson | What changes | What to check |
|---|---|---|
| [02 · Native replication](02_independent_replication.ipynb) | Direct CNE read and pandas | Factor ranking, target weights and account P&L |
| [03 · Joseph DAL](03_joseph_dal.ipynb) | CNE plugin and pandas | Native vs. verified inputs, every signal and daily account |
| [04 · Joseph Mini](04_joseph_full.ipynb) | Mini experimental analytics and cash settlement | Rank IC, ideal weights, trades and after-fee performance |
| [05 · Joseph Batch](05_joseph_batch.ipynb) | Run the installed `joseph batch` from a clean kernel and read the unified results | Funded P&L for Top1, both Top2 strategies and the five benchmarks |

Follow three questions in 02–04. In 05 examine only the final accounts.

1. **Signal** — do the momentum ranks predict returns after the next close?
2. **Simplified trading** — how much do the ideal weights earn? Use fractional
   exposure, zero costs, no lot sizes and no execution restrictions. Weights
   first earn the return following the entry close.
3. **Account** — how much remains after whole-unit fills, fees, suspensions
   and the delay between dividend entitlement and payment?

In 04, `joseph_mini.experimental.analytics` supplies `evaluate_factor`,
`evaluate_portfolio`, `evaluate_equal_weight` and `evaluate_nav`. Mini's `run_cash_plans` settles all three strategies. `run_equal_weight` settles the funded benchmarks. Both the ideal portfolio and the funded account use `evaluate_nav`.

Open 02–05 for saved summaries, annual returns, unit NAV and drawdowns.
04 uses the legacy cash interface. The saved 05 replication diagnostic uses
a candidate Batch build with frozen historical inputs. Read the [sources and assumptions](SOURCE.md) first.

## Main strategies

Top1, Top2 equal and Top2 inverse vol share the same three tests in 02–04.
Their funded results appear alongside equal weight in both panels and in
the annual table in 02–05. The benchmark includes all eligible funds.

In [batch.yaml](batch.yaml), `universe` lists the eligible funds in their tie
order. Factors, the score and full-universe strategies inherit that order; the
four single-fund strategies explicitly narrow their instruments. Daily bar
subscriptions still list the symbols. The YAML anchor `&pool` names that list
and `*pool` reuses it for the other subscriptions. Keep this list in sync with
the universe when changing funds.

The `factors` compute the 180-session trend and the 60-session risk from
daily bars, `signal_generators` turns the trend into one return per fund, and each
of the three `strategies` entries selects up to `k` funds strictly above
`threshold` in decimal units every five exchange sessions, then references its own
portfolio and account of the same name. The five benchmarks are configured the
same way on the same signal: `Equal_weight` takes every fund with a score at each
review, and each fund is held alone by a `SelectAll` strategy that
publishes once at its first eligible review (`once_when_ready`) and never again.
Both kinds leave the weights to EqualWeight. The accounts size whole shares
(`lot_size: 1`), trade at the next close and pay 5 basis points per side.

To try Top3, append `- {id: Top3_equal, initial_capital: 100000, lot_size: 1}`
under `accounts`, `- {id: top3_equal, klass: EqualWeight, subscriptions: [{event: snapshot}], params: {gross: 1.0}}`
under `portfolios`, and the following item under `strategies`; then rerun 05.
The Python experiment in 04 keeps the original three strategies.

```yaml
  - id: Top3_equal
    signals: [score]
    subscriptions: [{event: clock, schedule: session_close, every_sessions: 5}]
    portfolio: top3_equal
    accounts: [Top3_equal]
    klass: TopK
    params: {k: 3, threshold: 0.0}
```

## Reproduce the decade

Follow the [base environment setup](../README.md). Use Python 3.12 and the
reference kernel for 02, full kernel for 03–05. Install CNE and the calendar
in both, and the matching authorized plugin in the full kernel.

```sh
uv pip install --python .venv-reference/bin/python 'cnequity==0.25.0' 'exchange-calendars==4.13.4'
uv pip install --python .venv-guided/bin/python 'cnequity==0.25.0' 'exchange-calendars==4.13.4' \
  'git+https://github.com/hanzhichao2000/joseph-dal.git@ce241b88dc41cf3459bb5a8e403dc7a1bdf73b52#subdirectory=providers/cnequity'
```

For an existing dedicated CNE lake set `CNE_CONFIG` to its absolute config
path and `ETF_EVENTS` to a protected directory with the four distribution
pages named by six-digit ticker, e.g. `510050.html`. Retain the same files
and daily revision for both runs. Keep all inputs outside Git.

For a fresh run first set `ETF_INSTRUMENTS` to an authorized native CNE
instruments Parquet file with the four listed ETFs and their listing dates.
The following creates a dedicated lake with only reference data. It never
initializes a market-wide download. Run from the checkout root.

```sh
umask 077
work=$(mktemp -d "$HOME/etf-lesson.XXXXXXXX")
export CNE_CONFIG="$work/config.toml" ETF_EVENTS="$work/events"
.venv-reference/bin/cne config create --config "$CNE_CONFIG" --data-root "$work/lake"
PYTHONPATH=notebooks/dual-momentum .venv-reference/bin/python - <<'PY'
import os
from pathlib import Path
import exchange_calendars as xc
import pandas as pd
import polars as pl
from cnequity.config import load_config
from cnequity.domain.schemas import with_provenance
from cnequity.storage.lake_write import publish_frames
from cnequity.storage.layout import init_data_layout
from china_history import SYMBOLS, START, END
from symbol_identity import native

symbols = [native(s) for s in SYMBOLS]
cfg = load_config(Path(os.environ["CNE_CONFIG"]))
if cfg.data_root.exists():
    raise ValueError("Use a new teaching lake.")
instruments = pl.read_parquet(os.environ["ETF_INSTRUMENTS"]).filter(pl.col("symbol").is_in(symbols))
if sorted(instruments["symbol"].to_list()) != sorted(symbols):
    raise ValueError("Check the ETF instrument list.")
sessions = xc.get_calendar("XSHG", start=START, end=END).sessions
days = pd.date_range(START, END)
calendar = pl.DataFrame({"trade_date": days.date.tolist(), "is_trading": days.isin(sessions)})
frames = {"instruments": instruments, "trading_calendar": with_provenance(
    calendar, source="exchange_calendars", data_version=xc.__version__)}
init_data_layout(cfg)
publish_frames(cfg, frames, run_id="etf-decade", message="ETF instruments and XSHG calendar")
PY
```

Start Jupyter from the same shell. Set `download = True` in the first
notebook you run only after confirming download, storage and display rights.
CNE backfills daily prices. The distribution pages are downloaded separately.
The DAL plugin exports missing ranges from the populated lake into a verified local cache. Set `download = False` for
subsequent notebooks and repeats. A partial status requires checking the
exact session grid. Unexpected gaps stop the calculation.

Inspect `result.receipt` locally for native revision identity. 03 checks the
plugin revision against its independent native control. Each reader generates its own
Top1, Top2 equal and Top2 inverse-volatility orders. Compare target weights before
checking daily strategy and benchmark accounts. The input and weight tolerance is 1e-12, money 1e-7 and metrics 1e-10,
all absolute. Verify the same calendar, distributions and revisions before
attributing a difference to the reader. A new download may change past data.

## Optional short-window replay in 01

Use a reviewed ETF bundle without unit changes. Set `PILOT_ETF_DAL_ROOT`,
`PILOT_ETF_DAL_REVISION_ID` and `ETF_RECEIPT_SHA256` from the trusted
revision, then select `mode = "local"`. Clear all three for generated runs.

For an optional Mini replay on that same short window, use the full kernel
from this folder with those variables set. Keep all results local.

```python
import sys
from pathlib import Path
sys.path[:0] = [str(Path.cwd().parent), str(Path.cwd().parents[2] / "src")]
from china_inputs import lesson
from compare import compare
from reference import run
from replay import run_full

bars = lesson("local", dal=True)
compare(run(bars, "china"), run_full(bars, "china"))
```


## Batch replay

Run 05 in a full kernel with the China daily data provider from `joseph-pilot`,
`joseph-alpha` with built-in `SelectAll`, and `joseph-mini` with support for
inherited instrument scopes. Install the execution and bar-gateway plugins and
the XSHG calendar from `exchange-calendars`. The notebook runs the following
command in Event mode after binding the frozen inputs to a working copy of the configuration.

```sh
joseph batch --path-config batch.yaml --dir-output output
```

Set `CHINA_ETF_FROZEN_ROOT` to the directory that holds the two published frozen
revisions, `daily_bars` and `trading_calendar`, of the `china_etf_daily` provider.
The public YAML contains no local revision paths. The notebook checks that `joseph` resolves beside the running
interpreter and that `joseph_mini` loads from the kernel's site-packages rather
than a source checkout, creates a new empty working directory, writes the effective
configuration there with the two revision paths bound under `dal.revisions`, and
runs the command in it with `PYTHONPATH` removed. Output shows one configuration
summary and a result summary with a run ID. To locate the protected run directory,
join that ID to `tempfile.gettempdir()` in the same kernel. The directory holds
`batch.yaml`, `stdout.log`, `stderr.log`, results, and, on failure, `diagnostic.log`.
These files can contain local paths or sensitive details; keep them private and
inspect them locally. Set `TMPDIR` to a private location before starting the kernel
if a specific parent directory is needed.

Results are read through `joseph_mini.batch_results.read_results`. Before display,
the notebook verifies configured strategy ownership and requires exactly one
account record per valuation session, as well as complete daily instance tables.
To run the independent
case checks on the local run directory from the repository root:

```sh
python tests/notebooks/test_dual_momentum_outputs.py /path/to/work/output /path/to/work/batch.yaml
```

Use the same installed environment for the command and the checker. The tests
exercise missing records, account ownership, warm-up, review scheduling, late
listing, suspended baskets, decision links, fills and package versions. They do
not reconstruct missing data.

The visible window, scores and ranks behind each decision have no published field
yet; the case checker verifies only that each decision carries a payload object. The configuration
carries no warm-up or first-review field; the host warms up 181 sessions before
the first valuation session, and the case checker verifies the published warm-up dates and first
decisions. The saved output omits local paths. Keep the working directory outside Git when rerunning the notebook.
