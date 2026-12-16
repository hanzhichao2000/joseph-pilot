# China ETF walkthrough

Follow [environment setup](../README.md) and read [the source notes](SOURCE.md).
In synthetic mode the 2019-12-31 start provides warm-up for the first 2020-12-31 signal.
Replay 2021–2025 with fictional weekdays and 100,000 starting capital.
Use 5 bp per side, then compare 0, 5, 10 and 20 bp.

1. [Hand calculation](01_strategy_idea.ipynb) · reference kernel
2. [Independent cash book](02_independent_replication.ipynb) · reference kernel
3. [Read daily prices with Joseph DAL](03_joseph_dal.ipynb) · full kernel
4. [Joseph backtest and Joseph Copilot report](04_joseph_full.ipynb) · full kernel

## Local diagnostic

Use an authorized, pinned daily export for the four ETFs in SOURCE.md.
Check storage and display rights first. Keep local data, settings and locally executed
copies outside Git. Use only a reviewed window without unit changes, with
complete trading sessions and record dates immediately before ex-dates.
This exercise assumes fills at positive-volume raw closes and cannot
establish what data was available at each historical decision.

Before starting Jupyter, set these variables from your trusted receipt and
export location. Change `mode` to `"local"` in each notebook. To return to
generated data, clear all three settings and select `"synthetic"`.

* `PILOT_ETF_DAL_ROOT` points to the directory containing the revision.
* `PILOT_ETF_DAL_REVISION_ID` pins its expected identity.
* `ETF_RECEIPT_SHA256` pins the bytes of `etf_daily_inputs.revision.json`.

01 and 02 read raw files directly in the reference kernel. 02 compounds
close divided by (previous close minus ex-date cash per share). 03 and 04
read the verified DAL revision. 03 compares that same calculation with the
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
