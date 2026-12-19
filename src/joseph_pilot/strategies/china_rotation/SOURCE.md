# Source for the China ETF momentum tutorial

Publication: Gary Antonacci, [*Dual Momentum Investing: An Innovative Strategy for Higher Returns with Lower Risk*](https://www.mheducation.com/highered/mhp/product/dual-momentum-investing-innovative-strategy-higher-returns-lower-risk.html), McGraw-Hill Education, 2014.
Edition: First edition.
Chapter: 8, Global Equities Momentum.
Published parameters: The [author's public GEM description](https://www.optimalmomentum.com/extended-backtest-of-global-equities-momentum/) uses 12-month momentum, monthly rebalancing, a US equity absolute momentum screen, relative momentum between US and non-US equities, and bonds as a defensive holding.

This teaching adaptation uses a 180-session ranking every five sessions.
Select the first highest positive score in fund order, otherwise hold cash.
See the [China example](../../../../notebooks/dual-momentum/china-etf/SOURCE.md)
for eligibility, instruments and execution assumptions.

The module `eligible_universe.py` registers `EligibleUniverse` under `STRATEGIES`
for the composed Batch path. At each review it publishes one long intent for every
declared instrument that carries a signal value, in declared order, with zero and
negative values included, and leaves the weights to the EqualWeight portfolio. The
equal-weight benchmark reviews every five sessions; each single-fund benchmark
declares one instrument and publishes once at its first eligible review. These
are teaching choices for the lesson's five benchmarks, not published GEM
parameters. The plugin imports the installed Alpha snapshot types and changes no
scoring, weighting or execution.
