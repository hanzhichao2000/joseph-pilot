# Source: Global Equities Momentum

Publication: Gary Antonacci, [*Dual Momentum Investing: An Innovative Strategy for Higher Returns with Lower Risk*](https://www.mheducation.com/highered/mhp/product/dual-momentum-investing-innovative-strategy-higher-returns-lower-risk.html), McGraw-Hill Education, 2014.

Edition: first edition.

Chapter: 8, Global Equities Momentum.

Published parameters: as described on the author's [extended GEM backtest](https://www.optimalmomentum.com/extended-backtest-of-global-equities-momentum/) rather than checked against the book text: 12-month lookback, monthly rebalancing, US-equity absolute momentum gate, relative momentum between US and non-US equities, bonds for defense. The book's exact hurdle, series and execution conventions are not verified. SPY, ACWX, BIL and AGG are ETF proxies, not the author's historical indices. BIL is the hurdle, AGG the defensive holding; equity ties favor SPY and hurdle equality is defensive.

## Offline data gate

The default is historical mode, which requires `PILOT_GEM_CONFIG` pointing to a JSON configuration. Obtain authorized total-return data and export immutable Joseph DAL revisions separately, under terms permitting the requested use and any retained outputs. This notebook does not acquire data, construct a provider, access credentials or contact a network. No revision or rights to redistribute source data are supplied. Raw close prices do not suffice: supplied levels must reflect distributions and corporate actions. Consult your authorized provider and DAL export documentation for acquisition and receipt creation; provider availability and permissions are not guaranteed here.

The configuration object has `revision_root` (directory holding the receipt files and revision content), `records` (capability-to-RevisionRecord JSON objects), `manifest` (Pilot Manifest JSON with matching capability pins, revision IDs, content digests and windows), `mapping` (SPY, ACWX, BIL, AGG to four distinct capabilities), and `month_ends` (ordered trusted exchange session dates). Each revision must supply `date`, `value`, and `available_at` columns. All pins and all receipts are verified before any Parquet decoding. Missing or mismatched pins and corrupted revisions fail; historical mode never substitutes synthetic data. Unknown availability is idealized, not point-in-time evidence. The caller must independently verify session calendar, exchange mappings, revision windows and availability. The supplied dates require 12 warm-up months plus at least one signal month, and every input must cover each required month; missing data fail rather than shorten coverage. Benchmark coverage is aligned exactly, with extra dates disclosed.

From the repository root, with the locked research notebook environment installed, run:

```sh
PILOT_GEM_MODE=synthetic jupyter nbconvert --to notebook --execute --stdout notebooks/book-examples/antonacci-dual-momentum-investing/chapter-08-global-equities-momentum/gem.ipynb > /dev/null
PILOT_GEM_MODE=historical PILOT_GEM_CONFIG=gem-config.json jupyter nbconvert --to notebook --execute --stdout notebooks/book-examples/antonacci-dual-momentum-investing/chapter-08-global-equities-momentum/gem.ipynb > /dev/null
```

Synthetic mode is a deterministic teaching fixture, not real-data authority, historical acceptance or a reproduction of book performance. Do not commit restricted inputs, configuration, or executed outputs; confirm source rights before retaining or redistributing results.

## Interpretation

Signals use the close of the decision month for the next month's return; each replay and benchmark close is frozen at its own month-end using the latest eligible vintage, and later revisions do not restate prior NAV. Unknown availability remains idealized. Same-close execution is idealized, not executable point-in-time, and delay, taxes and slippage are not modeled. Initial capital is USD 10 million, fractional holdings, initial entry free, and full switches pay both sale and purchase one-way costs. Gross and net sensitivities use 0, 5, 10, 25 and 50 basis points. The SPY benchmark is fully invested and has no modeled transaction costs; the strategy changes allocation, so the comparison is diagnostic. Annualized return assumes 12 monthly periods; Sharpe uses monthly sample volatility and zero risk-free rate; Calmar uses absolute maximum drawdown. Turnover is gross purchases plus sales over pre-trade NAV. Annual tables mark partial years, and drawdown episodes identify open recoveries. Hypothetical results are not investment advice.

Comparisons use zero-cost monthly rebalancing and the same reporting dates and initial capital: US 100% SPY, non-US 100% ACWX, global proxy 50% SPY/50% ACWX, and global 60/40 proxy 30% SPY/30% ACWX/40% AGG. These are illustrative allocations, not capitalization-weighted indices or authoritative book series. Relative-only momentum chooses the stronger equity (ties SPY); absolute-only holds SPY when its return exceeds BIL, otherwise AGG. Both use the same signal timing and frozen replay closes. The status table identifies unavailable variants. The annual difference table reports observed strategy-minus-comparator differences of at least five percentage points and flags partial years; it does not attribute causes. Normalized input levels start at 100 at warmup start. The reproducibility record lists sessions, actual boundaries, conventions and hashed source identifiers; keep the private source mapping separately. Historical receipts do not independently establish rights or calendar accuracy.

The public reproducibility record hashes revision identifiers and unrestricted manifest and receipt metadata instead of publishing their raw values. Retain the original configuration and mapping only in authorized private evidence; they are required for historical replay. Digests can reveal low-entropy values through guessing and are not encryption; assess publication rights and sensitivity before sharing outputs.
