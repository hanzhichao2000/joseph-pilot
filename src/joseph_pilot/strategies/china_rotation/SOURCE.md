# Source for the China ETF momentum tutorial

Publication: Gary Antonacci, [*Dual Momentum Investing: An Innovative Strategy for Higher Returns with Lower Risk*](https://www.mheducation.com/highered/mhp/product/dual-momentum-investing-innovative-strategy-higher-returns-lower-risk.html), McGraw-Hill Education, 2014.
Edition: First edition.
Chapter: 8, Global Equities Momentum.
Published parameters: The [author's public GEM description](https://www.optimalmomentum.com/extended-backtest-of-global-equities-momentum/) uses 12-month momentum, monthly rebalancing, a US equity absolute momentum screen, relative momentum between US and non-US equities, and bonds as a defensive holding.

This teaching adaptation uses a 180-session ranking every five sessions.
Select the first highest positive score in fund order, otherwise hold cash.
See the [China example](../../../../notebooks/dual-momentum/china-etf/SOURCE.md)
for eligibility, instruments and execution assumptions.

The five Batch benchmarks use the standard Alpha `SelectAll` strategy with the
score explicitly bound. It includes zero and negative scores, preserves the
declared universe order, and leaves weights to EqualWeight. The equal-weight
benchmark reviews every five sessions; each single-fund benchmark explicitly
declares its one instrument and publishes once at its first eligible review.
These are teaching choices for the lesson's five benchmarks, not published GEM
parameters.
