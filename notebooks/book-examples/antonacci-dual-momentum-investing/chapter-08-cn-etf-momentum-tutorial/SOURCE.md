# Source for the China ETF momentum tutorial

Publication: Gary Antonacci, [*Dual Momentum Investing: An Innovative Strategy for Higher Returns with Lower Risk*](https://www.mheducation.com/highered/mhp/product/dual-momentum-investing-innovative-strategy-higher-returns-lower-risk.html), McGraw-Hill Education, 2014.
Edition: First edition.
Chapter: 8, Global Equities Momentum.
Published parameters: The [author's public GEM description](https://www.optimalmomentum.com/extended-backtest-of-global-equities-momentum/) uses 12-month momentum, monthly rebalancing, a US equity absolute momentum screen, relative momentum between US and non-US equities, and bonds as a defensive holding.

This tutorial borrows the combination of relative ranking and an absolute hurdle. It uses four China equity ETFs and its own 120-session window, five-session review interval, zero return hurdle, and cash fallback. The next-session close and optional per-side costs are simulation conventions. The neighboring [GEM notebook](../chapter-08-global-equities-momentum/gem.ipynb) covers the published model's asset roles and documents its own implementation assumptions.

Run the notebook in a Python 3.11+ kernel with pandas and Matplotlib. It runs offline on deterministic synthetic data by default. To use an authorized historical snapshot, set `PILOT_ETF_SNAPSHOT` to a local JSON file with the schema shown in the notebook. Provide a complete exchange calendar, at least 120 prior sessions for initial candidates, native closes, tradability, distributions, and split ratios. Keep vendor bars and executed historical outputs outside the public repository. The example uses the snapshot as supplied and does not establish historical data availability or investment performance.
