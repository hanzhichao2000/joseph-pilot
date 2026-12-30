# Sources for GEM Classic

Publication: Gary Antonacci, [*Dual Momentum Investing: An Innovative Strategy for Higher Returns with Lower Risk*](https://www.mheducation.com/highered/mhp/product/dual-momentum-investing-innovative-strategy-higher-returns-lower-risk.html), McGraw-Hill Education, 2014.

Edition: First edition.

Chapter: 8, Global Equities Momentum.

Published parameters: The author's [extended GEM backtest](https://www.optimalmomentum.com/extended-backtest-of-global-equities-momentum/) describes monthly decisions using 12-month momentum, a US equity absolute momentum test, a relative choice between US and international equities, and bonds for defense. The exact book text, hurdle, proxies and trading costs have not been independently verified against the print edition.

## Reproducible comparison rule

The implementation reference is the
[GEMClassic decision tree](https://github.com/SimonKreis/keller-strategies/blob/0dcb9a777906c3153205a5ba98167f4dacd96e86/strategies/gem.py)
and the [run_ledger accounting routine](https://github.com/SimonKreis/keller-strategies/blob/0dcb9a777906c3153205a5ba98167f4dacd96e86/common/ledger.py)
at the same revision. Use this implementation as an external check.
The ETF window excludes earlier proxy histories and index splices.

At the last exchange close of month t, compute each simple return as
adjusted close at t divided by adjusted close at t − 12, minus one.

- If SPY fails to beat BIL strictly, choose BND.
- Otherwise choose SPY when its return equals or exceeds VEU's, and VEU
  when VEU leads.
- BIL supplies the hurdle only. It never receives a target allocation.

The reference holds continuous weights at 100% gross exposure. For each
session use raw open times adjusted close divided by raw close as the
adjusted opening price. Use it only for retrospective return measurement.
The reference charges 10 basis points per side on traded value and leaves
the last position open. The [study settings](README.md) specify the
funded account and comparison boundaries.

## Corporate action assumptions

Follow the [research input conventions](../ACTION_RESEARCH.md) separately
for each price series. Check the adjustment convention and precision before
inferring cash distributions. Flag ambiguous differences and isolate
share conversions. The BIL conversion affects the hurdle history even
though the portfolio never trades BIL.

For the funded simulation, keep the original price-derived estimate in
`inferred_cash_dividend`. Round the simulated per-share payment to six
decimal places in USD (ties to even) before multiplying by whole shares.
This example assumption keeps floating-point noise out of the cash ledger.
The detection threshold applies to the original estimate. The scenario
digest covers both amounts and the chosen precision.

Keep event evidence separate from payment assumptions. In the absence of
a verified payment date, assume payment five exchange sessions after the
ex-date for all four ETFs, including SPY. Make cash available at the next
session open after payment. Extend the calendar beyond the valuation
cutoff to schedule pending events without bringing future cash forward.

Treat ex-date close notices, inferred amounts and assumed listing or
tradability status as retrospective research inputs. Retain their warnings.
These assumptions cannot establish historical announcement times or
actual cash receipts. Never add dividends a second time to adjusted returns.
