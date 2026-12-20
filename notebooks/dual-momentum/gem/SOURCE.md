# Source: Global Equities Momentum

Publication: Gary Antonacci, [*Dual Momentum Investing: An Innovative Strategy for Higher Returns with Lower Risk*](https://www.mheducation.com/highered/mhp/product/dual-momentum-investing-innovative-strategy-higher-returns-lower-risk.html), McGraw-Hill Education, 2014.

Edition: first edition.

Chapter: 8, Global Equities Momentum.

Published parameters: as described on the author's [extended GEM backtest](https://www.optimalmomentum.com/extended-backtest-of-global-equities-momentum/) rather than checked against the book text: 12-month lookback, monthly rebalancing, US-equity absolute momentum gate, relative momentum between US and non-US equities, bonds for defense. The book's exact hurdle, series and execution conventions are not verified. SPY, ACWX, BIL and AGG are ETF proxies, not the author's historical indices. BIL is the hurdle, AGG the defensive holding; equity ties favor SPY and hurdle equality is defensive.

## Historical ETF implementation

The [Pilot example](../../book-examples/antonacci-dual-momentum-investing/chapter-08-global-equities-momentum/SOURCE.md)
motivates this separate daily simulation. Instrument labels follow the issuer
listings for [SPY](https://www.ssga.com/us/en/individual/etfs/state-street-spdr-sp-500-etf-trust-spy),
[BIL](https://www.ssga.com/us/en/institutional/etfs/state-street-spdr-bloomberg-1-3-month-t-bill-etf-bil),
[ACWX](https://www.ishares.com/us/literature/fact-sheet/acwx-ishares-msci-acwi-ex-u-s-etf-fund-fact-sheet-en-us.pdf)
and [AGG](https://www.ishares.com/us/literature/fact-sheet/agg-ishares-core-u-s-aggregate-bond-etf-fund-fact-sheet-en-us.pdf).
Use the XNYS calendar from exchange-calendars 4.13.4 as the common US
session grid. The [Tiingo daily endpoint](https://www.tiingo.com/documentation/end-of-day)
provides adjusted closes for momentum and ideal returns, raw closes for
settlement, and cash distributions and split factors for action checks.
The [plugin](https://github.com/hanzhichao2000/joseph-dal/blob/a540673f469c7b9059ebca5a83255f104f3d2218/providers/tiingo/README.md)
supplies prices and actions in memory via `include_actions=True`.

Freeze the signal at the last session of each month. Trade at the following
session close. The final December 2024 holding contributes to account returns
through year-end but lacks a complete forward evaluation window. BIL is
only a hurdle. Its adjusted history includes its unit change. A split in
a traded instrument requires review before proceeding.

The ideal portfolio reinvests distributions via adjusted returns. The
cash model credits opening shares on the ex-date, which can make dividends
spendable earlier than the actual payment. Cash earns zero. GEM, monthly equal weight and
individual holdings of SPY, ACWX and AGG use whole shares, immediate settlement, no taxes or slippage
and no forced final sale. Retrospective prices and the assumed closing fills
do not establish point-in-time availability or actual execution.

Lesson 04 first computes teaching targets and analytics, then Batch independently
calculates decisions using the same rules. The teaching targets are not passed
to Batch and per-decision equality is not established. Its two live Tiingo reads
may observe different revisions, so even matching rules do not ensure matching inputs.
