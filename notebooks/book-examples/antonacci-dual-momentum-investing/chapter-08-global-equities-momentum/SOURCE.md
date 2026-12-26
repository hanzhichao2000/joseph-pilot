# Source: Global Equities Momentum

Publication: Gary Antonacci, [*Dual Momentum Investing: An Innovative Strategy for Higher Returns with Lower Risk*](https://www.mheducation.com/highered/mhp/product/dual-momentum-investing-innovative-strategy-higher-returns-lower-risk.html), McGraw-Hill Education, 2014.

Edition: first edition.

Chapter: 8, Global Equities Momentum.

Published parameters: as described on the author's [extended GEM backtest](https://www.optimalmomentum.com/extended-backtest-of-global-equities-momentum/) rather than checked against the book text: 12-month lookback, monthly rebalancing, US-equity absolute momentum gate, relative momentum between US and non-US equities, bonds for defense. The book's exact hurdle, series and execution conventions are not verified. SPY, ACWX, BIL and AGG are ETF proxies, not the author's historical indices. BIL is the hurdle, AGG the defensive holding; equity ties favor SPY and hurdle equality is defensive.

## Data and execution

The lesson uses the existing `notebooks/dual-momentum/gem_history.py` Tiingo daily adapter and independent `reference.py`, just as [lesson 02](../../../dual-momentum/gem/02_independent_replication.ipynb) does. It requires an authorized Tiingo account and `TIINGO_TOKEN` in the environment when the user runs it. Prices and actions stay in memory; do not save raw responses, individual quotes, notebook outputs or derived results without confirming the provider's terms. There is no bundled data, synthetic mode or alternative provider. Missing credentials, incomplete coverage, invalid values or unsupported traded-ETF splits stop execution.

The common XNYS session grid covers 2013-12-31 through 2024-12-31, with evaluation beginning in 2015 and 13 valid month-end adjusted closes required for a 12-month return. Tiingo `adjClose` is used as supplied for momentum; raw close is used for the next-session execution assumption. BIL only sets the hurdle and is never purchased; SPY must strictly beat BIL, equity ties favor SPY, and otherwise AGG is held. The final December 2024 decision has no next-session fill within the window. Crediting distributions to opening shares on the ex-date is an explicit simplifying assumption and may precede actual payment. Trades use whole shares, USD 100,000 starting capital, 5 basis points per trade, no tax or slippage, and no forced final sale. The funded comparators use the same account conventions: US equity, international equity, 50/50 global equity, 30/30/40 global 60/40, relative-only momentum and absolute-only momentum. They review monthly on the same entry dates; comparisons are illustrative rather than authoritative book series. Fee sensitivity repeats GEM at 0, 5, 10, 25 and 50 basis points per transaction.

The notebook displays only aggregate account performance, not source prices or daily account paths. These retrospective observations do not establish receipt times, executable point-in-time availability or actual trading results. Aggregate derived output may also be subject to provider terms; verify permission before retaining or distributing it. This educational example is not investment advice.

## Capability ID decision

`gem.ipynb` uses no DAL capability ID: `gem_history.py` calls Tiingo's daily-price HTTPS endpoint
directly and keeps prices in memory. Its instrument names (such as SPY on `NYSE_ARCA`) are tickers,
not capability identifiers. This direct vendor HTTPS path is documented as-is and unchanged;
migrating to the Tiingo plugin's canonical `spot-bar` capability would be a separate change. See
the shared [capability decisions](../../README.md#legacy-capability-decisions).
