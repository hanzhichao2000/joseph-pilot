# Portfolio Turtle: independent reference

Start with [01: idea and timing](01_strategy_idea.ipynb), then run [02: independent reference](02_independent_reference.ipynb). The second lesson produces a signal-attempt and position trace. It is a teaching diagnostic, not a funded account or a reproduction of the original four-series returns. No Joseph package is used by the reference or its calculation.

The [source notes](SOURCE.md) identify the fixed upstream example and its parameters. [study.yaml](study.yaml) is JSON syntax, a YAML 1.2 subset readable using Python's standard library. Its contract terms apply the original IF99 settings as a teaching assumption to the separate IF2209 exercise, not a statement of historical exchange terms.

## Setup and execution

From a clean shell at the repository root, follow the [reference kernel setup](../dual-momentum/README.md). Start Jupyter from the root, open each notebook in its own directory, select **reference** for 01–03 and **batch** for 04–05, restart and run all. The default dataset is invented and exists only to exercise the mechanics; it is not market data. Run the independent tests with `cd notebooks/vnpy-turtle && python -B -m unittest -v test_reference test_lake_compare`.

For a permitted offline sample, set `TURTLE_INPUT_ADAPTER` before starting the kernel to a trusted local Python file outside Git. It must define `load_bars()` returning `(rows, sessions)`: `rows` is an ordered list of dictionaries with `date` (ISO session date), `symbol`, `open`, `high`, `low`, `close`; `sessions` is the independent ordered list of all expected session dates. The adapter may use an installed local data reader; its input must already be authorized, revision-pinned, and read only. The helper rejects missing, duplicate, out-of-order or unexpected-symbol bars, but cannot independently authenticate the supplied calendar or the adapter. The adapter is arbitrary Python and must be trusted. The reference receives only in-memory rows and has no data-provider dependency.

Private calculations retain prices, positions and trades in memory. Disable autosave, do not save executed notebooks, and do not copy restricted inputs or outputs into Git. Without the adapter, the notebook displays only synthetic results. Configuration display remains current for either mode.

The observed decision is evaluated using indicators from the preceding bar, then indicators update with the current bar. The first decision is therefore on bar 61. Signal-level state changes before portfolio filtering, so a rejected signal still evolves. Same-bar order is exit, then long thresholds, then short thresholds; multiple entries may occur. Prices, costs, and units are reference mechanics, not proven executable fills or funded performance. See [SOURCE.md](SOURCE.md) for unresolved exact upstream equivalence, including floating-point rounding and TA-Lib parity.

## 03: pinned Lake comparison

[03](03_lake_comparison.ipynb) defaults to the same invented sample and labels it `synthetic`; that mode does not use the plugin. The lesson holds the 02 reference calculation and parameters constant. For a real offline comparison set `TURTLE_03_MODE=lake`, `TURTLE_INPUT_ADAPTER` to a trusted independent 02 adapter, `TURTLE_PIN_MANIFEST` to the explicit local CSV, `TURTLE_PIN_MANIFEST_SHA256` to its independently verified SHA-256, `TURTLE_START` and `TURTLE_END` to inclusive ISO session bounds, and `TURTLE_LAKE_PYTHON` to a separate Python executable with compatible Lake plugin and DAL installations. Restart the notebook kernel after changing these settings. Lake is not included in the locked Pilot environment; its version and environment must be verified separately.

Clear the private input variables before returning to synthetic mode. The diagnostic checks a 17:00 Shanghai research timestamp and requires the catalog multiplier and tick to match the study.

The manifest requires `root` and `pin` columns. It must enumerate all three capabilities: future bars, contract catalog and trading calendar. Every pin document is checked against its digest, and every selected calendar session must have exactly one bar and one matching contract row for IF2209. The catalog presence check does not assert that its observed terms were historically known. Contract parameters remain the explicit original-example teaching assumption in `study.yaml`. The independent adapter must return the exact same calendar and bar fields as 02 without calling the plugin. The lesson compares every field and full strategy trace in memory, reporting only counts and match flags. A source, digest, date, contract or comparison failure stops execution.

The two readers can share underlying snapshot storage and decoding; agreement is a reader-path consistency check, not independent source corroboration or upstream strategy equivalence. Input paths, raw data, traces and private executed notebook outputs must stay outside Git. Use a trusted local adapter and do not save executed private notebooks.

## 04 · Joseph in-memory admission

Run all lesson tests from the lesson directory with the locked Batch interpreter using `python -B -m unittest discover -v`.

[04](04_joseph_components.ipynb) uses Joseph DAL memory admission with the same invented bars and Pilot reference state machine. Select the locked **batch** kernel as described in the [kernel setup](../dual-momentum/README.md), restart and run all; no live source or private data is needed. The 17:00 Asia/Shanghai availability is a research assumption. The lesson adapter enforces that cutoff and DAL rejects a missing requested cell; DAL memory admission does not infer the availability time itself. At 15:00 admission fails on the first requested bar, so no comparable component-path signal can be produced; at 17:00 the retrospective traces match. Missing-data and future-perturbation checks are synthetic. This exercise does not invoke Mini execution, Batch fills or an account, and a same-day daily-bar signal evaluated after 17:00 is not proof of a fill earlier that day.

## 05 · Run a funded simulation

Open [05](05_joseph_batch.ipynb) with the **batch** kernel from the locked setup. Start it in this directory and run all cells. The default uses the same 80 invented observations as 02. Every calendar date in that exercise is a fictitious session. No data subscription or Lake installation is needed. Use `python -B -m unittest -v test_batch_review` in the same environment to run the account tests, including a capacity-limited partial fill.

To use **Lake signals with simulated execution**, provide the same authorized local inputs and independent adapter as in 03, set `TURTLE_05_MODE=lake_signals` and restart the kernel. Use a private temporary directory for the cache and run records. Clear the private variables and restart before returning to the synthetic example. No raw Lake bars go into the execution cache. The decision clock, simulated account and signal-derived quantities are private in Lake mode. Do not save or share executed private notebooks.

For these two modes the runner uses the installed Mini Batch CLI entry point from the lesson directory. It materializes [batch.yaml](batch.yaml) in a fresh temporary directory. In `lake_signals` it sets the start to the second input session, ends on the last session and binds the signal mode and receipt digest. The notebook displays the effective configuration. First it runs `--prepare-only`, then two separate replay processes with distinct `--dir-output` directories. It compares all eight native result tables, audits the account and keeps the loaded results in memory. It uses local teaching providers with the normal `local_first` policy. The plugin runs in a separate interpreter, as in 03. The signal receipt covers independent snapshot pins and does not make the teaching account a strict Lake manifest replay.

The **execution prices, terms and account results are simulated** in both modes. The `lake_signals` variant uses a separate deterministic execution series from [scenario.yaml](scenario.yaml). Signals travel through DAL memory admission at decision time. A market observation assumed visible at 17:00 first reaches a 15:00 decision on the next session. The order can then fill at the following simulated close. The final market observation cannot drive an in-window decision. Any missing inputs stop the run. See [SOURCE.md](SOURCE.md) for the sizing and execution differences.


### Historical closes with simulated fills

For `TURTLE_05_MODE=lake_close`, supply the same pinned Lake inputs and trusted independent reader as 03. Use the same locked **batch** kernel for all three modes. Mini 0.6.13 supports `dal.memory_future_bars` and `close_confirmation_cutoffs` with DAL 0.4.10. Only the external Lake reader needs a separate interpreter for this lesson. An older build stops without switching to synthetic execution. Restart the kernel in the notebook directory after changing modes. Disable autosave and keep executed outputs private.

The runner displays the effective configuration, including the number and range of daily confirmation times. It uses Mini's in-process `run_batch` twice with no output directory. Uncached daily bars cannot use CLI cache preparation. The verified plugin reads only the specified snapshots. Mini separately admits the calendar, teaching catalog and execution terms in temporary storage. The two runs must agree on each provider, revision ID, content digest and cell count. Inspect `report["receipts"]` privately. These checks cover regenerated teaching terms and do not establish historical terms. This diagnostic checks every fill against both readers, matches decisions to the virtual reference and reconciles all eight account tables across the two runs.

In all three modes, each decision has one allocation. The audit checks opening and closing quantities against the prior and ending positions. An unfilled cancellation cannot have a fill time. As an independent check on the ledger, daily equity changes must equal the prior position's move from the previous settlement to the execution close, plus the ending position's move from that close to settlement, scaled by the contract multiplier and reduced by fees.

For a reversal, the closing and opening orders share one daily participation limit. An incomplete close blocks the opening order (`dependency unfilled`). If the close finishes and consumes the last available lot, the opening order instead reports `no fill at the bar`. The same capacity reason applies when the day's volume allowance rounds down to zero. The audit derives each required order from the position and admitted target on the decision day. It checks both quantities, the next session and the remaining lots even if one order never trades. At the window end an unexecuted order stays on the decision date without a placement time, fill time or price. The lesson requires at least one fill in the full window to display a trade trace. These checks assume the lesson's market orders and tradable bars without price limits.

The physical session closes at 15:00. With assumed 17:00 publication, yesterday's pending order can be priced using today's original close and confirmed at 17:00. Today's decision can first trade on the next session. [Source and timing notes](SOURCE.md) describe the evidence limits.

### Fixed-contract Lake preflight

Use the locked Batch interpreter from this directory. Set only the authorized
`TURTLE_PIN_MANIFEST`, `TURTLE_PIN_MANIFEST_SHA256` and `TURTLE_LAKE_PYTHON`
described in 03. The commands select their own windows. They need no independent
adapter and do not change the three 05 modes.

```sh
python -B batch_review.py --lake-preflight july
python -B batch_review.py --lake-preflight full
```

Check the July report before running the second command. Expect exit 2 with
`input_coverage=complete` and `strict_execution=blocked` for three verified
input roles. A failed input check stops before this report. Keep reports private.
Use `python -B -m unittest -v test_batch_review.PreflightTests test_lake_compare`
without private inputs for offline regression checks.

| Window | Input sessions | Framework warmup | Planned sessions |
|---|---:|---|---|
| July | 21 | 2022-07-01 | 2022-07-04 through 2022-07-29 |
| Full | 158 | 2022-01-24 | 2022-01-25 through 2022-09-16 |

The full check builds one continuous calendar across pins. July checks inputs
only and cannot warm up the 60-bar indicators. Neither check computes decisions.
The strategy requests daily bars for `CFFEX.IF2209`. The catalog uses product
`CFFEX.IF` and must contain that contract on every session. The gateway remains
`next_close`. The reader verifies each snapshot digest under its declared root,
checks daily fields at the assumed 17:00 Shanghai time and counts missing or late
row and field clocks for the calendar and catalog at 15:00 separately.
Calendar counts include non-trading dates.

The CSV reader accepts exactly those three roles. It cannot verify same-window
`execution-terms` for this contract, account margin class and both directions
at the required time. The preflight stops before creating a Batch manifest or
calling Mini. No framework demand expansion or preparation stages run, so
`deferred` is unknown. Full admission would also require a compatible installed
Lake plugin in the Batch environment, matching provider roots and pins, source
bindings and a verified Batch manifest path and digest. The CSV digest alone
cannot supply that evidence. A teaching CLI `prepared` result and an in-memory
`lake_close` simulation each use teaching terms and cannot establish admission.

### Optional four-role preparation

Run [strict_preflight.py](strict_preflight.py) only with trusted local snapshots
and an independently supplied lowercase SHA-256 for each JSON bundle. Use a clean
shell in the lesson directory with no teaching environment variables set. Use a
separate copy of the locked Batch environment with Mini 0.6.13, DAL 0.4.10 and
the file-only Lake 0.1.8 plugin installed together. The standard lock omits Lake.
A separate reader interpreter for 03 cannot supply this plugin to Mini.
From the repository root, create the check environment and install the
provider from the same DAL tag. Use the locked sync so the workspace
override resolves the older provider dependency to DAL 0.4.10.
Keep the original lesson environment unchanged.

```sh
CHECK_ENV="$(mktemp -d)"
UV_PROJECT_ENVIRONMENT="$CHECK_ENV" uv sync --locked --no-editable --extra batch
uv pip install --python "$CHECK_ENV/bin/python" --no-deps "joseph-dal-lake @ git+https://github.com/hanzhichao2000/joseph-dal.git@v0.4.10#subdirectory=providers/lake"
uv pip check --python "$CHECK_ENV/bin/python"
cd notebooks/vnpy-turtle
source "$CHECK_ENV/bin/activate"
```

Use DAL's `write_bundle_manifest` format (version 1). Each of the four roles
must contain exactly `root`, `pin` and `scope`. Relative roots resolve from
the bundle directory. Each role needs one snapshot covering the selected
window. Monthly CSV pins cannot be concatenated into a single pin. The scope
must enumerate exactly these daily cells, including the first input session.

| Role | Scope symbol | Required dates |
|---|---|---|
| `trading-calendar` | null | All calendar dates |
| `future-bar` | `CFFEX.IF2209` | All sessions |
| `future-contract-catalog` | `CFFEX.IF` | All sessions |
| `execution-terms` | null | All sessions |

The catalog and terms must each identify one matching IF2209 row per session.
The check requires row and field visibility and catalog completeness by 15:00
Shanghai time, including effective fees and long and short speculative margins.
The 17:00 teaching assumption fails this check. Mini applies its own admission
rules, including any earlier applicable cutoff.

Use an authorized private temporary directory outside the input roots. Mini
creates temporary local revisions there during preparation. Keep the bundle,
snapshots and diagnostics outside Git. Run July first and check its report
before using the continuous window.

```sh
python -B strict_preflight.py july --bundle "$JULY_BUNDLE" --sha256 "$JULY_SHA256"
python -B strict_preflight.py full --bundle "$FULL_BUNDLE" --sha256 "$FULL_SHA256"
```

The entry point uses the lesson's own Batch template and constructs the four
Lake source bindings from the verified bundle. It accepts no external Batch YAML.
Mini selects `strict_local` from the bound manifest. A successful exit requires
four completed stages, no deferred work, matching admission counts and measured
zero live activity. Mini plans 20 or 157 strategy sessions and additionally
admits the warmup bar. It requests catalog and terms for the planned sessions.
No decisions, orders or account results are produced. Preparation alone cannot
establish historical execution or the authenticity of supplied timestamps.

Run `python -B -m unittest -v test_strict_preflight` in the combined environment.
The integration tests generate isolated, invented snapshots and calendars in a
temporary directory. They skip when Lake is absent. The synthetic positive
checks provide no evidence about the availability of historical terms.
