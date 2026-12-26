# Pilot strategy notebooks

## Organize by strategy

Give each strategy group its own `<author-book>/chapter-<number>-<topic>/` folder. Keep
related notebooks, source notes and any public configuration in that folder. Distinct
strategies inspired by the same book can use sibling folders. Include a `SOURCE.md` with
the publication, edition, chapter and published parameters, and identify any adaptation
or example assumption.

Keep the notebook focused on the explanation, configuration, a few calls and their
outputs. Put reusable data access, signal and execution rules, accounting, metrics and
plots in importable Python modules. Put group-specific utilities next to the notebook or
in a dedicated package under `src/joseph_pilot/strategies/` if shared across notebooks.
Keep shared utilities outside individual strategy folders. Reuse Pilot and Joseph
components where the contracts match.

## Let the reader reproduce the data

- Use real historical inputs. Stop if coverage or verification fails. Never substitute
  generated market data. For memory-only sources such as the GEM Tiingo example, use
  the in-memory reader and check coverage against the exchange calendar. Keep prices,
  responses and restricted outputs out of files, including temporary files.
- Introduce the instruments, their exchange and role, the benchmark, the start and end
  dates, and the lookback or warm-up needed before trading.
- For stored sources, include Joseph DAL acquisition commands or an export script. State the
  required provider and access, capability, symbols, date range including warm-up, output
  directory, and how to pass the resulting revision to the notebook. If the source is
  permissioned, explain how an authorized reader obtains access and how to supply it securely.
- For a Joseph Batch configuration, prepare stored inputs with the same configuration:
  `joseph batch --path-config <config> --prepare-only` writes the cache and prints one JSON
  report without publishing Batch trading results, and exits non-zero when a stage failed or is
  unresolved (see the joseph-mini README). Then run the normal batch in a new process against the
  same cache. Completed stages make no source calls when their cache is compatible, persisted and
  reusable under the read policy; this excludes uncached sources and the current, not yet closed
  week. Name futures products with exchange-qualified identities such as `CFFEX.IF`.
- For stored sources, verify the revision ID and file digests through DAL before use. Show actual coverage and
  explain the calendar, raw and adjusted prices, corporate actions and any missing
  observations. Keep credentials, restricted source data and restricted outputs out of Git.

## Explain the trade

Use a timeline or diagram and one concrete trade example. Show what is known at signal
time, when an order can fill, which price it uses and what happens if execution is delayed.
Explain ranking, position size, cash, position changes, and fee and slippage assumptions.
Make the selected dates and instruments visible in the resulting signal and fill tables.

## Explain the results

- Chart strategy and benchmark NAV on the same scale and comparison window. Use the same
  starting capital and disclose any differences in allocation, cost or date coverage.
- Report total and annualized return, maximum drawdown, Sharpe ratio, Calmar ratio and
  turnover. Give the return frequency, annualization, risk-free assumption and turnover
  convention. For example, say whether turnover counts buys and sells together as gross
  traded value relative to NAV. Show undefined ratios as unavailable.
- Show gross and net performance under a stated cost assumption and include cost
  sensitivity. Give annual strategy and benchmark results with a short discussion of
  the material differences. Mark partial years explicitly.
- Show the drawdown curve and identify the largest distinct drawdown episodes with peak,
  trough, depth and recovery date. Mark episodes still open at the end of the window.

Run the notebook from a clean kernel and check that the same pinned inputs and
configuration reproduce the reported outputs. Label the data mode and the status of
the results. Treat the outputs as replication diagnostics. Follow the public Joseph
**Runtime conventions**. Keep credentials and sensitive configuration out of outputs, logs,
and run manifests. Send progress and diagnostics to stderr when a helper emits JSON on stdout.

## Legacy capability decisions

Book examples keep their original revision pins unchanged. `joseph_pilot.revision.load_revision`
admits the local receipt file, checks that its `capability_id` matches the requested name, and
loads its Parquet files; each notebook then compares `revision_id`, `window` and `content_digest`
against its manifest (with `calendar_unverified` excluded from the manifest pin comparison where
the notebook sets it aside). This file-level read path does not project legacy IDs into canonical
capabilities, so a retired legacy receipt can be read for pinned diagnostics without migrating it.

The decisions below were checked against the locked DAL (`joseph-dal` and `joseph-dal-cnequity`
from the same commit in `uv.lock`). Migrating any of these inputs to a canonical capability would
change the revision ID and therefore the pinned manifest, and is not done here.

| Legacy ID / source | Where used | Canonical direction | Decision | Precondition |
|---|---|---|---|---|
| `index_bars` | Natenberg `basic-positions-io.ipynb`, `parity-io-2024-2025.ipynb` and `put-spread.ipynb` (`index_bars` revision; `parity` and `put-spread` require the `2023-11-01` window-start directory) | `spot-bar` with the index legacy role (`index` receipt role, `asset_type='INDEX'`, non-tradable `index_identity` policy). Retired as a new DAL acquisition ID; the locked CNE Batch provider has no `index_bars` receipt adapter (`cnequity_daily` adapts `daily_bars`). | Read-only retained under the legacy ID for the pinned revisions. | Original manifest pins and receipt directories unchanged; `index_bars` pin checks pass (window starting `2023-11-01` where required by the notebook). |
| `futures_bars` | Natenberg `parity-io-2024-2025.ipynb` (IF expiry-day settlement reference, outside Mini Batch) | Hard-retired in core DAL (`unsupported` for new acquisition, no legacy alias to `future-bar`). Canonical `future-bar` requires `contract-day` legacy lineage plus contract authority governance (`authority_governed=True`). | Hard-retired, retained read-only for the pinned historical revision only. | Original pin unchanged; manifest pin check passes. Any future move to `future-bar` needs authority governance, a new revision and a new manifest pin. |
| `trading_calendar` | Natenberg `put-spread.ipynb` | Canonical `trading-calendar`; the locked CNE `calendar_adapter()` / `cnequity_calendar` legacy adapter can already wrap a `trading_calendar` receipt for canonical consumers. | Read-only retained under the legacy ID for the pinned notebook; canonical `trading-calendar` is available to future Batch consumers. | Original pin unchanged; `revision_id`, `window` and `content_digest` check passes. |
| `option_bars` | Natenberg `basic-positions-io.ipynb`, `parity-io-2024-2025.ipynb` and `put-spread.ipynb` | CNE provider's own dataset capability ID (`by_date` dataset, `coverage_start` 2023-11-01). Not in core canonical or retired registries; there is no separate hyphenated canonical `option-bar` capability. | Retained as the current CNE dataset ID, read from pinned revisions. | Original pins unchanged; `calendar_unverified` prefix (`2023-11-01` to `2023-11-25`) and coverage assertions preserved. |
| `option_contracts` | Natenberg `basic-positions-io.ipynb` and `parity-io-2024-2025.ipynb` (background provenance also recorded in the chapter-12 `SOURCE.md`; not in `put-spread.manifest.json`, not loaded by `put-spread.ipynb`) | CNE provider's own dataset capability ID (`snapshot_only` dataset, `window=None`). Not in core canonical or retired registries; there is no separate hyphenated canonical `option-contract` capability. | Retained as the current CNE dataset ID, read from pinned revisions. | Original pins unchanged; snapshot `window=None` semantics preserved. |
| `etf_daily_inputs` | Antonacci `cn-etf-momentum.ipynb` via `etf_data.py` (`CAPABILITY = "etf_daily_inputs"`, schema `cne-etf-inputs-v1`) | CNE bundle capability declared by `CnequityProvider` (`EtfBundleConfig`) and `cnequity_etf` (`CnequityEtfBatchProvider`), not part of the core canonical `spot-bar` family and not accepted directly as a Mini Batch `dal.sources` key. | Read-only retained as the CNE bundle capability ID for pinned replay; not migrated to `spot-bar`. | Original `etf_daily_inputs` revision pin unchanged; receipt admission, `revision_id`, `cne-etf-inputs-v1` schema, price, calendar and dividend checks pass. |
| No DAL capability ID (`gem.ipynb`) | Antonacci `gem.ipynb` via `gem_history.py` | Direct Tiingo HTTPS REST daily prices (`https://api.tiingo.com/tiingo/daily/...`) held in memory only. `NYSE_ARCA` / ticker names are instrument symbols, not capability IDs. Canonical `spot-bar` (Tiingo plugin) would be a separate future integration. | Documented as direct vendor HTTPS access; unchanged. | Authorized Tiingo token supplied at run time (never written to repository files or logs); prices stay in memory and only aggregate tables are displayed. |

`put-spread.ipynb` also pins a local `exchange_parameters` receipt of exchange XML snapshots and
verifies their file hashes; that snapshot pin follows the same unchanged-pin rule.

Verification on the current `uv.lock` (DAL `af8724c5`, Mini `28c601da`, Alpha `9266216`):
all ten Natenberg manifest pin checks above pass, `tests/test_revision.py` and
`tests/notebooks/book-examples/test_cn_etf_inputs.py` pass (36 tests), and both Antonacci
notebooks (`cn-etf-momentum.ipynb` and `gem.ipynb`) pass strict fresh-kernel `nbconvert`
execution with unchanged source cells and original pins. Executed Antonacci notebooks are kept
outside Git because of market-data redistribution terms.
