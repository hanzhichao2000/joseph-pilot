# Source for the China ETF momentum tutorial

Publication: Gary Antonacci, [*Dual Momentum Investing: An Innovative Strategy for Higher Returns with Lower Risk*](https://www.mheducation.com/highered/mhp/product/dual-momentum-investing-innovative-strategy-higher-returns-lower-risk.html), McGraw-Hill Education, 2014.
Edition: First edition.
Chapter: 8, Global Equities Momentum.
Published parameters: The [author's public GEM description](https://www.optimalmomentum.com/extended-backtest-of-global-equities-momentum/) uses 12-month momentum, monthly rebalancing, a US equity absolute momentum screen, relative momentum between US and non-US equities, and bonds as a defensive holding.

This tutorial borrows the combination of relative ranking and an absolute hurdle. It uses four China equity ETFs and its own 120-session window, five-session review interval, zero return hurdle, and cash fallback. The next-session close and optional per-side costs are simulation conventions. The neighboring [GEM notebook](../chapter-08-global-equities-momentum/gem.ipynb) covers the published model's asset roles and documents its own implementation assumptions.

Run the notebook in an installed Pilot environment with the `ux` extra. It runs offline on deterministic synthetic data by default. For real data, supply an authorized `etf_daily_inputs` revision via `PILOT_ETF_DAL_ROOT` and set `PILOT_ETF_DAL_REVISION_ID` to the expected revision ID. Verified native closes drive fills, verified total-return closes drive rankings, and the dividend ledger drives cash accounting. Use a complete four-symbol revision with no share conversions over its window. A local JSON archive remains available for independent diagnostics through `PILOT_ETF_SNAPSHOT`. Keep source bars and executed historical outputs outside the public repository. The diagnostic uses the revision as supplied and does not establish historical data availability or investment performance.
