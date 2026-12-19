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
Use the XNYS calendar as the common US session grid. Retained Tiingo records
supply adjusted closes for momentum and ideal returns, raw closes for fills and
valuation, and dividend and split fields for the account. Dividends are credited
on the ex-date, a teaching assumption that can make them available earlier than
the actual payment date. BIL has a split in the sample and is only a hurdle;
a split in a traded ETF requires review before proceeding.

Freeze the signal at the last session of each month. Trade at the following
session close. The final December 2024 holding contributes to account returns
through year-end but lacks a complete forward evaluation window. The ideal
portfolio uses adjusted returns. GEM, monthly equal weight and individual
holdings use whole shares, zero slippage, 5 basis points commission per side and
no forced final sale. The Batch gateway sizes orders from available funds at
decision time; subsequent price movement can prevent execution. Retrospective
prices and assumed closing fills do not establish point-in-time availability
or actual execution.
