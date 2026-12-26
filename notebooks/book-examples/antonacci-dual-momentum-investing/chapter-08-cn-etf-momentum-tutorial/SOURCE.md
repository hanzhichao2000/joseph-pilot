# Source for the China ETF momentum tutorial

Publication: Gary Antonacci, [*Dual Momentum Investing: An Innovative Strategy for Higher Returns with Lower Risk*](https://www.mheducation.com/highered/mhp/product/dual-momentum-investing-innovative-strategy-higher-returns-lower-risk.html), McGraw-Hill Education, 2014.
Edition: First edition.
Chapter: 8, Global Equities Momentum.
Published parameters: The [author's public GEM description](https://www.optimalmomentum.com/extended-backtest-of-global-equities-momentum/) uses 12-month momentum, monthly rebalancing, a US equity absolute momentum screen, relative momentum between US and non-US equities, and bonds as a defensive holding.

This fixed teaching example reviews four China equity ETFs every five exchange sessions.
It ranks 180-session total returns and holds cash when no candidate has a positive return.
The equal-weight comparator keeps a 120-session eligibility lookback and monthly entry checks. Next-session
unadjusted closes and proportional trading costs are simulation conventions. The neighboring
[GEM notebook](../chapter-08-global-equities-momentum/gem.ipynb) describes the published model.

Run the notebook in an installed Pilot environment with the `ux` extra. This lesson requires
historical `etf_daily_inputs` from Joseph DAL. Supply either a source configuration
or a saved export and its expected revision ID. Missing inputs stop the run.
Verified native closes drive
fills, verified total-return closes drive ranking, and verified CNY cash dividends drive
cash accounting. Keep source bars and executed historical outputs outside the public repository.
A fixed revision supports replay; point-in-time availability requires separate evidence.

## Acquire the DAL data

The Notebook invokes Joseph DAL when the data cell runs. Prepare the local configuration
below and set `PILOT_ETF_SOURCE_CONFIG` to its path before starting Jupyter. Dates and
source version pins live in that configuration. The Notebook handles the export, verification
and temporary files.

If the provider is in a separate environment, build it once and set
`PILOT_ETF_EXPORT_PYTHON` to its Python executable, as shown below. This example pins the DAL
version that supports calendar exports without a fixed historical start. The ETF bundle still
requires an authorized populated CNEquity lake, listing coverage and a dividend inventory.

```sh
uv venv "$ETF_EXPORT_ENV"
uv pip install --python "$ETF_EXPORT_ENV/bin/python" \
  "joseph-dal @ git+https://github.com/hanzhichao2000/joseph-dal.git@18d5f2c76b56991b7ddd12a06e82bdcd6c930d97" \
  "joseph-dal-cnequity @ git+https://github.com/hanzhichao2000/joseph-dal.git@18d5f2c76b56991b7ddd12a06e82bdcd6c930d97#subdirectory=providers/cnequity"
export PILOT_ETF_SOURCE_CONFIG="$ETF_EXPORT_CONFIG"
export PILOT_ETF_EXPORT_PYTHON="$ETF_EXPORT_ENV/bin/python"
```

Set `ETF_EXPORT_ENV` to a new virtual environment directory and `ETF_EXPORT_CONFIG` to
your local data-source JSON. Substitute the absolute paths, exact source revision IDs
and inventory digest for your four-ETF window. The optional `source_cli` defaults to `cne`. Include at least 180 completed
return intervals before the first scheduled execution. Use dates for which the source can
supply all four ETFs and the required company actions.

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

Run from the Pilot root or this example directory. To replay a previously saved export, leave
`PILOT_ETF_SOURCE_CONFIG` unset and set `PILOT_ETF_DAL_ROOT` and `PILOT_ETF_DAL_REVISION_ID`.
The reader verifies the revision and its files in both modes. The provider requires all four
symbols across its calendar and accepts cash dividends. The Notebook requires a separate
record session before ex, at most one cash dividend per ETF and ex-date, a native bar on
the ex-date, and a payment session when payment falls inside the replay calendar.

## Capability ID decision

`etf_daily_inputs` (`etf_data.py`, schema `cne-etf-inputs-v1`) is retained read-only as a CNE bundle
capability ID. It is declared by `CnequityProvider` when configured with `EtfBundleConfig` and by
the `cnequity_etf` Batch provider (`CnequityEtfBatchProvider`); it is not part of core DAL's
canonical `spot-bar` family and is not accepted directly as a Mini Batch `dal.sources` key. It is
therefore not migrated to `spot-bar` here. Preconditions: the original revision pin is unchanged,
and `admit_receipt_file` receipt verification, `revision_id` equality, schema and price, calendar
and dividend assertions all pass. See the shared [capability decisions](../../README.md#legacy-capability-decisions).
