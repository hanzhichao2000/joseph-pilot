# China ETF rotation

[01 · Hand calculation](01_strategy_idea.ipynb) illustrates one decision on
generated weekdays by default. Its prices and dates differ from the decade.

Run the same 2015–2024 experiment with 2014 warm-up in four ways.

| Lesson | What changes | What to check |
|---|---|---|
| [02 · Native replication](02_independent_replication.ipynb) | Direct CNE read and pandas | Factor ranking, target weights and account P&L |
| [03 · Joseph DAL](03_joseph_dal.ipynb) | CNE plugin and pandas | Native vs. verified inputs, every signal and daily account |
| [04 · Joseph Mini](04_joseph_full.ipynb) | Mini experimental analytics and cash settlement | Rank IC, ideal weights, trades and after-fee performance |
| [05 · Joseph Batch](05_joseph_batch.ipynb) | Inspect [batch.yaml](batch.yaml) and run the installed CLI | Funded P&L for Top1, both Top2 strategies and benchmarks |

Follow three questions in 02–04. In 05 examine only the final accounts.

1. **Signal** — do the momentum ranks predict returns after the next close?
2. **Simplified trading** — how much do the ideal weights earn? Use fractional
   exposure, zero costs, no lot sizes and no execution restrictions. Weights
   first earn the return following the entry close.
3. **Account** — how much remains after whole-unit fills, fees, suspensions
   and the delay between dividend entitlement and payment?

In 04, `joseph_mini.experimental.analytics` supplies `evaluate_factor`,
`evaluate_portfolio`, `evaluate_equal_weight` and `evaluate_nav`. Mini's `run_cash_plans` settles all three strategies. `run_equal_weight` settles the funded benchmarks. Both the ideal portfolio and the funded account use `evaluate_nav`.

Open [lesson 05](05_joseph_batch.ipynb) to see the saved summaries, annual returns, unit NAV and
drawdowns. Read the [sources and assumptions](SOURCE.md) first.

## Main strategies

Top1, Top2 equal and Top2 inverse vol share the same three tests in 02–04.
Their funded results appear alongside equal weight in both panels and in
the annual table in 02–05. The benchmark includes all eligible funds.

In [batch.yaml](batch.yaml), `universe` lists eligible symbols and their
tie order. Each `strategies` entry references a portfolio and an independent
account of the same name. `TopK` selects up to `k` funds strictly above `threshold`
in decimal units. The factor lookbacks and review interval count exchange
sessions. All accounts share one trend factor and review schedule so the
equal-weight benchmark remains comparable. The risk window must fit within
the momentum window.

To test a different selection count, edit the relevant TopK entry's
`k` in place and update its display label in 05. The default configuration covers
the original eight accounts.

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

The saved simulation used Mini `607dfabc` and the CNE plugin from DAL
`ca790775`. These are local review builds. The released packages may not
support this configuration yet.

Use Python 3.13 for the notebook and Batch. With the matching Mini and
DAL candidate checkouts in `MINI_DIR` and `DAL_DIR`, install both packages
in the same virtual environment. The strategy imports pandas when it reads
distribution notices, so the CLI needs pandas too.

```sh
uv venv --python 3.13 .venv-05
. .venv-05/bin/activate
uv pip install --no-sources "$MINI_DIR" "$DAL_DIR/providers/cnequity" pandas
uv pip install matplotlib ipykernel nbclient
python -c 'from joseph_dal_cnequity import DAL_PROVIDERS as p; print(p["cnequity_lake_daily"], p["cnequity_lake_calendar"])'
```

Launch Jupyter with this environment on PATH and select its kernel.
Keep the CNE 0.25.0 command `cne` on PATH as well. The Batch plugin
`joseph_dal_cnequity` uses that command to read the local lake.
`china_rotation` supplies the strategies.

Set `CNE_CONFIG` for the local lake with 2014–2024 daily prices
and the XSHG calendar. Set `ETF_EVENTS` to the local archive of distribution
notices. Run 05 from this directory. The plugin reads the local lake, and
Batch records the source versions automatically. The lesson starts with
an empty cache and uses no separate fee file.

The gateway setting `commission_bp: 5` applies a fixed teaching assumption
on each side. Slippage is zero. Orders in old units are cancelled on
share conversion. Sales must fill before proceeds can fund a purchase.
The 2014-12-31 close sets the first targets. Performance covers 2015–2024.
