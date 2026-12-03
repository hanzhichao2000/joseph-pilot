# Source and scope

Publication: Gary Antonacci, *Dual Momentum Investing: An Innovative Strategy for Higher Returns with Lower Risk*, McGraw-Hill Education, 2014.

Edition: First edition (2014).

Chapter: 8, Global Equities Momentum. Book page or figure numbers, the exact historical input series, and the book's execution conventions are not verified here.

Published parameters: as described on the author's pages rather than checked against the book text, the author's [extended GEM backtest](https://www.optimalmomentum.com/extended-backtest-of-global-equities-momentum/) describes a 12-month lookback, monthly rebalancing, absolute momentum applied to US equities, relative momentum between US and non-US equities, and bonds for defense. Not verified: the hurdle series in the book's backtest and the Treasury-bill hurdle, which this module takes from the book's general description of absolute momentum. The notebook uses the US gate; the winner gate is an alternate rule, not used in that demonstration.

The strategy module computes signals and a monthly ledger from supplied observations; it does not fetch data, derive a calendar, or validate that the caller's month-end sessions come from a trusted calendar. Fewer than 13 month-end closes raise a warm-up error. A hurdle is a holding-period total return, not a quoted yield. The US tie-break, defensive holding on equality to the hurdle, and idealized execution at the close used for the signal are demonstration conventions. The equivalence test uses an absolute numerical tolerance of 1e-12.
