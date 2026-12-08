# Source for the China ETF momentum tutorial

Publication: Gary Antonacci, [*Dual Momentum Investing: An Innovative Strategy for Higher Returns with Lower Risk*](https://www.mheducation.com/highered/mhp/product/dual-momentum-investing-innovative-strategy-higher-returns-lower-risk.html), McGraw-Hill Education, 2014.
Edition: First edition.
Chapter: 8, Global Equities Momentum.
Published parameters: The [author's public GEM description](https://www.optimalmomentum.com/extended-backtest-of-global-equities-momentum/) uses 12-month momentum, monthly rebalancing, a US equity absolute momentum screen, relative momentum between US and non-US equities, and bonds as a defensive holding.

This tutorial borrows the combination of relative ranking and an absolute hurdle. It uses four China equity ETFs and its own 180-session window, five-session review interval, zero return hurdle, and cash fallback. The optional study documents how the 5 × 180 rule was selected from fixed-session candidates and shows its later-period result separately. The next-session close and optional per-side costs are simulation conventions. The neighboring [GEM notebook](../chapter-08-global-equities-momentum/gem.ipynb) covers the published model's asset roles and documents its own implementation assumptions.

Run the notebook in an installed Pilot environment with the `ux` extra. It runs offline on deterministic synthetic data by default. For real data, supply an authorized `etf_daily_inputs` revision via `PILOT_ETF_DAL_ROOT` and set `PILOT_ETF_DAL_REVISION_ID` to the expected revision ID. Verified native closes drive fills, verified total-return closes drive rankings, and the dividend ledger drives cash accounting. Use a complete four-symbol revision with no share conversions over its window. A local JSON archive remains available for independent diagnostics through `PILOT_ETF_SNAPSHOT`. Keep source bars and executed historical outputs outside the public repository. The diagnostic uses the revision as supplied and does not establish historical data availability or investment performance.

## Acquire the DAL data

You can use a fixed revision directory provided by your authorized data operator, or export one
yourself from an authorized CNEquity lake. The export helper calls the Joseph DAL provider and
prints the two environment variables to set **before** starting Jupyter. Keep the revision and
export configuration outside this repository.

For an export, use the CNEquity provider and the compatible DAL/API versions in a separate
environment. The example below installs from the DAL commit that provides ETF bundle export.
It assumes an existing CNEquity 0.25.0 source environment, populated lake, and access to all
five source revision pins and the reviewed dividend inventory. Obtain these from your data
operator or your own authorized source pipeline. Export reads those versions; it does not
populate an empty lake or provision source credentials.

```sh
uv venv "$ETF_EXPORT_ENV"
uv pip install --python "$ETF_EXPORT_ENV/bin/python" \
  "joseph-dal @ git+https://github.com/hanzhichao2000/joseph-dal.git@6ab2da33073ac062daa14b2ee0ed5a02b8ba70f4" \
  "joseph-dal-cnequity @ git+https://github.com/hanzhichao2000/joseph-dal.git@6ab2da33073ac062daa14b2ee0ed5a02b8ba70f4#subdirectory=providers/cnequity"
"$ETF_EXPORT_ENV/bin/python" \
  notebooks/book-examples/antonacci-dual-momentum-investing/chapter-08-cn-etf-momentum-tutorial/download_dal.py \
  --config "$ETF_EXPORT_CONFIG" --output "$ETF_REVISION_DIR"
```

Set `ETF_EXPORT_ENV` to a new virtual environment directory, `ETF_EXPORT_CONFIG` to your
operator-supplied JSON, and `ETF_REVISION_DIR` to an output directory. The JSON accepts these
fields. Substitute the absolute paths, exact source revision IDs and inventory digest for your
four-ETF window. The optional `source_cli` defaults to `cne`. Include at least 180 completed return intervals before the first execution and at least two
execution days in the export window. The optional parameter study needs 240 return intervals
of warm-up and coverage through its full selection and later test periods.

```json
{
  "start": "2025-06-06",
  "end": "2026-12-01",
  "source_version": "0.25.0",
  "source_python": "ABSOLUTE_SOURCE_PYTHON",
  "source_config": "ABSOLUTE_SOURCE_CONFIG",
  "source_cli": "ABSOLUTE_SOURCE_CLI",
  "lake_root": "ABSOLUTE_LAKE_ROOT",
  "revision_map": {
    "daily_bars": "DAILY_BARS_REVISION_ID",
    "instruments": "INSTRUMENTS_REVISION_ID",
    "trading_calendar": "TRADING_CALENDAR_REVISION_ID",
    "adj_factors": "ADJUSTMENT_FACTORS_REVISION_ID",
    "corporate_actions": "CORPORATE_ACTIONS_REVISION_ID"
  },
  "dividend_inventory": "ABSOLUTE_REVIEWED_DIVIDEND_INVENTORY",
  "dividend_inventory_sha256": "REVIEWED_INVENTORY_SHA256"
}
```

Set the printed `PILOT_ETF_DAL_ROOT` and `PILOT_ETF_DAL_REVISION_ID` values in the
notebook kernel environment. Run from the Pilot root or this example directory. The reader
checks the exact revision and its files. DAL mode requires the full four-symbol calendar
coverage and supports cash dividends; archive mode also accepts explicit share conversions.


For archive mode, provide a JSON object with `sessions` (sorted unique ISO dates, including
warm-up), `start`, `end`, and `bars` (symbol → date → `[unadjusted_close, volume]`). Also
provide `dividends` rows as `[symbol, ex_date, record_date, payment_date, CNY_per_share]`
and `splits` rows as `[symbol, effective_session, new_shares_per_old_share]`. Use empty arrays
when there are no such events.
