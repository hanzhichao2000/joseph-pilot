# China ETF walkthrough

Follow [environment setup](../README.md) and read [the source notes](SOURCE.md).
In synthetic mode the 2019-12-31 start provides warm-up for the first 2020-12-31 signal.
Replay 2021–2025 with fictional weekdays and 100,000 starting capital.
Use 5 bp per side, then compare 0, 5, 10 and 20 bp.

1. [Hand calculation](01_strategy_idea.ipynb) · reference kernel
2. [Independent cash book](02_independent_replication.ipynb) · reference kernel
3. [Read daily prices with Joseph DAL](03_joseph_dal.ipynb) · full kernel
4. [Joseph backtest and Joseph Copilot report](04_joseph_full.ipynb) · full kernel

## Local inputs for 02 and 03

Use an authorized, pinned daily export for the four ETFs in SOURCE.md.
Check storage and display rights first. Keep local data, settings and locally executed
copies outside Git. Use only a reviewed window without unit changes, with
complete trading sessions and record dates immediately before ex-dates.
This exercise assumes fills at positive-volume raw closes and cannot
establish what data was available at each historical decision.

Before starting Jupyter, set these variables from your trusted receipt and
export location. For offline replay set `mode = "local"`. To return to
generated data, clear all three settings and select `"synthetic"`.

* `PILOT_ETF_DAL_ROOT` points to the directory containing the revision.
* `PILOT_ETF_DAL_REVISION_ID` pins its expected identity.
* `ETF_RECEIPT_SHA256` pins the bytes of `etf_daily_inputs.revision.json`.

## Native prices and Joseph DAL

The published charts use generated prices. For the online experiment use a
dedicated lake and the three trusted settings above. The supporting bundle
provides the universe, window, exchange calendar and reviewed dividend terms.
Only daily prices are downloaded. Both paths reconstruct total returns using
the same events. A shared source error could affect both results.

After the [base setup](../README.md), install CNE in both kernels and the
matching DAL plugin in the full kernel. Use an authorized plugin installation.
From the checkout root, create a new local directory outside Git.

```sh
uv pip install --python .venv-reference/bin/python 'cnequity==0.25.0'
uv pip install --python .venv-guided/bin/python 'cnequity==0.25.0' \
  'git+https://github.com/hanzhichao2000/joseph-dal.git@bba8aaaa347a1b9c3ee5d8a88629fd063060a9b8#subdirectory=providers/cnequity'
umask 077
work=$(mktemp -d "$HOME/etf-lesson.XXXXXXXX")
export CNE_CONFIG="$work/config.toml"
.venv-reference/bin/cne config create --config "$CNE_CONFIG" --data-root "$work/lake"
PYTHONPATH=notebooks/guided .venv-reference/bin/python - <<'PY'
import os
from pathlib import Path

import polars as pl
from cnequity.config import load_config
from cnequity.storage.lake_write import publish_frames
from cnequity.storage.layout import init_data_layout
from china_inputs import snapshot_reader

cfg = load_config(Path(os.environ["CNE_CONFIG"]))
if cfg.data_root.exists():
    raise ValueError("Use a new teaching lake.")
read = snapshot_reader(Path(os.environ["PILOT_ETF_DAL_ROOT"]))
frames = {
    "instruments": pl.read_parquet(read("instruments.parquet")),
    "trading_calendar": pl.read_parquet(read("trading-calendar.parquet")),
}
init_data_layout(cfg)
publish_frames(cfg, frames, run_id="etf-reference", message="Reviewed instruments and calendar")
PY
.venv-guided/bin/jupyter lab notebooks/guided
```

1. In 02 select `mode = "cne"` and `download = True` to backfill four daily
   series. The native query prints the resulting revision. Check row counts,
   dates and the first fill. Keep this lake unchanged for comparison.
2. In 03 select `mode = "cne"` with `download = False`. The plugin invokes
   the CNE storage export, then DAL verifies the receipt and files. The
   revision after `daily_bars@lake:` should match 02. To start from 03
   on a newly prepared lake, enable its download cell first.
3. Compare the two ledgers and NAV gap. 03 repeats the native read and stops
   if the daily version changes within the experiment. Use 04 separately
   with its supported offline inputs to compare trading engines.

## Offline comparison

01 and 02 read raw files directly in the reference kernel. 02 compounds
close divided by (previous close minus ex-date cash per share). 03 and 04
read the verified DAL revision. 03 repeats the independent read and compares its result with the
supplied adjusted series normalized to one. Both readers use one export,
so they cannot detect errors common to the underlying source.

To compare both readers separately, run from this checkout's root in the
full environment with the same settings. No output files are required.

```sh
PYTHONPATH=notebooks/guided:src .venv-guided/bin/python - <<'PY'
from china_inputs import lesson
from compare import compare
from reference import run
from replay import run_full

raw = lesson("local", dal=False)
verified = lesson("local", dal=True)
compare(raw, verified, 1e-12)
for bp in (0, 5, 10, 20):
    control = run(verified, "china", bp=bp)
    compare(run(raw, "china", bp=bp), control)
    compare(control, run_full(verified, "china", bp=bp))
PY
```

Allow 181 closes for the first 180-session signal. Replay from session 182
through the last complete close. Compare exact dates, symbols and share
counts, with absolute tolerances of 1e-12 for prices, 1e-7 for ledger
amounts and 1e-10 for metrics. Try changing `interval` from 5 to 10 sessions
in 02–04. Keep the lookback unchanged and compare decision counts.
