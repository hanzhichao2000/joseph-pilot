# China ETF rotation

[01 · Hand calculation](01_strategy_idea.ipynb) follows the first decision of the
2015 simulation. It uses 181 observed closes for the 180-session return.
The fourth fund had yet to list. Use the same local CNE data and archived
distributions as 02. Lesson 01 never downloads data.
Missing historical inputs stop the lesson. The separate local export diagnostic
in `china_inputs.py` accepts only `local` mode and requires `PILOT_ETF_DAL_ROOT`,
`PILOT_ETF_DAL_REVISION_ID` and the independently retained `ETF_RECEIPT_SHA256`.
Use the native CNE cells in 02 or the provider cells in 03 for the main study.

Run the same 2015–2024 experiment with 2014 warm-up in four ways.

| Lesson | What changes | What to check |
|---|---|---|
| [02 · Native replication](02_independent_replication.ipynb) | Direct CNE read and pandas | Factor ranking, target weights and account P&L |
| [03 · Joseph DAL](03_joseph_dal.ipynb) | CNE plugin and pandas | Native vs. verified inputs, every signal and daily account |
| [04 · Joseph Mini](04_joseph_full.ipynb) | Mini experimental analytics and the installed Batch | Rank IC, ideal weights, trades and after-fee performance |
| [05 · Joseph Batch](05_joseph_batch.ipynb) | Run the installed `joseph batch` from a clean kernel and read the unified results | Funded P&L for Top1, both Top2 strategies and the five benchmarks |

Follow three questions in 02–04. In 05 examine only the final accounts.

1. **Signal** — do the momentum ranks predict returns after the next close?
2. **Simplified trading** — how much do the ideal weights earn? Use fractional
   exposure, zero costs, no lot sizes and no execution restrictions. Weights
   first earn the return following the entry close.
3. **Account** — how much remains after whole-unit fills, fees, suspensions
   and the delay between dividend entitlement and payment?

In 04, `joseph_mini.experimental.analytics` supplies `evaluate_factor`,
`evaluate_portfolio`, `evaluate_equal_weight` and `evaluate_nav`. The lesson
calls the Alpha components explicitly, then settles the three strategies and
the five benchmarks through the installed Batch from the same
[batch.yaml](batch.yaml) as 05 and reads the published accounts through
`joseph_mini.notebook`. Both the ideal portfolio and the funded account use `evaluate_nav`.

Open 02–05 for saved summaries, annual returns, unit NAV and drawdowns.
Lessons 04–05 also retain a safe configuration and completion summary. Their
saved outputs are historical from Pilot `5c6bd5d`; later edits require a fresh
run and are not represented in those tables. Check data rights before sharing
results from a different input revision.
Lessons 04 and 05 read the same frozen historical inputs through the
installed Batch. Read the [sources and assumptions](SOURCE.md) first.

## Main strategies

Top1, Top2 equal and Top2 inverse vol share the same three tests in 02–04.
In 05 the upper panel and the annual table include all five benchmarks.
The drawdown panel focuses on the three strategies. The equal-weight
benchmark includes all eligible funds with a score.

In [batch.yaml](batch.yaml), `universe` lists the eligible funds in their tie
order. Factors, the score and full-universe strategies inherit that order; the
four single-fund strategies explicitly narrow their instruments. Mini infers daily bar and portfolio
snapshot subscriptions from the declared inputs. Each `klass` gives the full
registered Python path. The shared `review` schedule starts at the last warm-up
close and repeats every five trading days. A trading day can span several
sessions. Only its final close triggers the review.

The `factors` compute the 180-session trend and the 60-session risk from
daily bars, `signal_generators` turns the trend into one return per fund, and each
of the three `strategies` entries selects up to `k` funds strictly above
`threshold` in decimal units every five exchange sessions, then references its own
portfolio and a separately funded account. The five benchmarks are configured the
same way on the same signal: `Equal_weight` takes every fund with a score at each
review, and each fund is held alone by a `SelectAll` strategy that
publishes once at its first eligible review (`once_when_ready`) and never again.
Both kinds leave the weights to EqualWeight. The accounts size whole shares
(`lot_size: 1`), use explicit daily bars, trade at the next close and pay 5 basis points per side.
Review targets are sized and submitted at that same close; `next_close` fills on the following
session. If that close makes a whole order unaffordable, the order is cancelled and the notebooks
show its decision, submission time, quantity and reason while the account stays in cash. These
execution-clock results do not match older outputs that used execution-day sizing.

To try Top3, append `- {id: Top3_equal, initial_capital: 100000, lot_size: 1}`
under `accounts`, `- {id: top3_equal, klass: joseph_alpha.components.EqualWeight, params: {gross: 1.0}}`
under `portfolios`, and the following item under `strategies` after Top1. Rerun 05 and add `Top3_equal` to the plot if desired.
The Python experiment in 04 keeps the original three strategies.

```yaml
  - id: Top3_equal
    signals: [score]
    schedule: *review
    portfolio: top3_equal
    accounts: [Top3_equal]
    klass: joseph_alpha.components.TopK
    params: {k: 3, threshold: 0.0}
```

## Reproduce the decade

For 01–03 follow the [base environment setup](../README.md). Use Python 3.12 and the
reference kernel for 01–02 and the full kernel for 03. For 04–05 use [Batch replay](#batch-replay). Install CNE and the calendar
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

Start Jupyter from the same shell. For a new lake, set `download = True` in 02 only after confirming download, storage and display rights.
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

## Batch replay

Run 04 and 05 beside [batch.yaml](batch.yaml) in the [locked Batch kernel](../README.md).
Set `CHINA_ETF_FROZEN_ROOT` before starting Jupyter. Mini looks up each
revision and its independent expected record by the capability in the YAML.
For an existing verified CNE bundle, add these relative links once inside a
private **copy** of the bundle. Keep the original receipts and contents intact.

```sh
cd "${CHINA_ETF_FROZEN_ROOT:?set the private bundle directory first}" || exit 1
ln -s daily_bars spot-bar
ln -s trading_calendar trading-calendar
ln -s daily_bars.json expected/spot-bar.json
ln -s trading_calendar.json expected/trading-calendar.json
```

Skip this step if the four capability paths already exist. DAL's read-only
legacy adapter reads the original `daily_bars.revision.json` under `spot-bar/`;
04 consumes its canonical `spot-bar` stream without calling the legacy provider.
Check distributions, conversions and rounding against independent inventories
for every symbol, including explicit coverage for symbols with no events.
Keep each trusted expected record separate from its revision and receipt. The assumed
close time is a replay convention. The source does not establish historical
receipt times.

The `daily_bars` revision also supplies corporate actions. Both factors use
`adj_close`. Starting at one, multiply the previous level by today's raw
close times the conversion ratio divided by yesterday's raw close less
today's cash distribution per share. Execution and valuation use raw closes.

Check `daily.parquet` in each account for `corporate_actions`. A distribution
creates a receivable on the ex-date. Payment moves it to cash and creates a
`DIVIDEND` entry in `ledger.parquet`. Conversions change shares using the
declared rounding rule and adjust average cost. Source events can include
warm-up days and dates when an account held no shares.

The live progress bar counts completed account sessions. Set `progress=False`
in `batch.run` to silence it. The result reader checks calendar coverage, while
the lessons show a concise account count without displaying private receipts.

Mini binds these inputs in a private working copy, displays the full component
paths with Rich, and runs the installed command in a fresh directory.

```sh
joseph batch --path-config batch.yaml --dir-output output
```

Keep the working directory, effective configuration and diagnostics private.
The notebook uses the public Mini runner and imports the optional
`performance` helper from `joseph_mini.experimental.performance` separately.
The five code cells show the configuration, run the command, check the published
accounts, compare performance and plot selected strategies. To reproduce a
different comparison, edit the strategy or portfolio in YAML and rerun the cells.

Results are read through `joseph_mini.batch_results.read_results`. Before display,
Mini verifies configured strategy ownership and requires exactly one
account record per valuation session, as well as complete daily instance tables.
For the independent case checks, use the original eight-account configuration.
The teaching lock supports inspection only. An audit-capable installation of
Mini must provide both the run callback and the result audit. In that
environment, run a fresh batch with the prepared configuration. Keep the
callback value separately from the published directory. For example, from
a new private working directory containing the prepared `batch.yaml`:

```python
import json
from pathlib import Path

from joseph_mini.batch import run_batch
from joseph_mini.batch_config import load_config

work = Path.cwd()
receipts = []
run_batch(
    load_config(work / "batch.yaml"),
    base_dir=work,
    output=work / "output",
    ownership_audit=True,
    ownership_receipt=receipts.append,
)
(run_id,) = receipts
with (work / "receipt.json").open("x") as stream:
    json.dump(run_id, stream)
```

Run the following from the repository root in the same environment.
Never copy the run identifier from the results into a receipt.

```sh
python tests/notebooks/test_dual_momentum_outputs.py /path/to/work/output /path/to/work/batch.yaml --receipt /path/to/work/receipt.json
```

The command currently exits with a nonzero status. It requires a traced v3
manifest and a format 2 run with dates from the configuration. It checks each
decision fill against its order and next eligible Shanghai close. A later
fill needs evidence that the order remained active through the delay.
Daily fees must equal the exact sum of the decimal values of the fill fees.

A window-end sale can reconcile with the holdings and cash ledger while
its origin remains unknown. The checker rejects the timing exemption
until Batch independently identifies the order as an engine-initiated
exit. The order ID prefix, label and submission time cannot establish that.

IDs can repeat across accounts. The audit reader checks the independent
receipt and the course account mapping against the published tables.
These checks detect accidental substitutions. They cannot authenticate
a receipt supplied by an untrusted party. Missing receipts or an unsupported
reader prevent certification. Even with matching accounts, next-close
funding still needs independent evidence of order priority, reserved cash
and costs at execution. Closing balances alone cannot establish these facts.

For historical lesson 04 and 05 runs, use a separate read-only command
with the original prepared configuration and the locked teaching environment.

```sh
python tests/notebooks/test_dual_momentum_history.py /path/to/work/output /path/to/work/batch.yaml
```

This command reads a v2 or v3 trace with integer run format 1. It preserves
ordinal v2 IDs and named v3 IDs. The composed v3 writer can record a null
decision timing. The checker keeps it null and verifies the configured
gateway, effective next-close policy and individual order and fill times.
A fund with only a cash cancellation must have a matching cancellation
record and no position. Counts distinguish fills from cancellations.
The command reports `certified: false`. It cannot establish independent
account ownership, engine exit origin or funding behavior. The audit command
above never falls back to this inspection.

Use the same installed environment for the command and the checker. The tests
exercise missing records, account ownership, warm-up, review scheduling, late
listing, suspended baskets, decision links, fills and package versions. They do
not reconstruct missing data.

The case checker verifies that each decision has a payload. It cannot recover
the full input window, scores or ranks from that field. The host supplies 181
warm-up sessions. The checker verifies those dates and the first decisions.
Keep all inputs and the working directory outside Git.
