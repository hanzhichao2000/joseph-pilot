# Guided ETF research

| Lesson | China ETF rotation | Global equity momentum |
| --- | --- | --- |
| 01 · One decision | [China](china-etf/01_strategy_idea.ipynb) | [GEM](gem/01_strategy_idea.ipynb) |
| 02 · Independent replication | [China](china-etf/02_independent_replication.ipynb) | [GEM](gem/02_independent_replication.ipynb) |
| 03 · Verify DAL inputs | [China](china-etf/03_joseph_dal.ipynb) | [GEM](gem/03_joseph_dal.ipynb) |
| 04 · Signals, portfolios and orders | [China](china-etf/04_joseph_full.ipynb) | [GEM](gem/04_joseph_full.ipynb) |
| 05 · Run Joseph Batch | [China](china-etf/05_joseph_batch.ipynb) | [GEM](gem/05_joseph_batch.ipynb) |

Read the saved results without credentials. To reproduce them, follow the
[China setup](china-etf/README.md) or [GEM setup](gem/README.md). Each course
uses its own calendar, warm-up and provider. Both report 2015–2024.

Lessons 02 and 03 use an independent account simulation to isolate changes
in data access. Lessons 04 and 05 run the same installed Batch configuration
for each market. Compare their funded results with each other. An order may
be cancelled if the next close makes it unaffordable. A sale has to fill
before its proceeds become available. These execution rules can change the
outcome even with identical signals.

China runs three strategies and five benchmarks. GEM runs one rotation
strategy and four benchmarks. Each account starts with 100,000 in its market
currency. Both examples charge five basis points per side with zero slippage.

### Three research questions in 01–04

1. **Factor signal** — freeze the score before looking at returns from the
   next entry close through the next switch. Only complete windows qualify.
2. **Simplified trading** — compound the adjusted returns of the target
   weights. Apply each closing weight to the following return without fees, slippage or lot rounding.
3. **End-to-end trading** — simulate whole units, cash, costs and distributions.
   Use account Net Asset Value (NAV) to measure the outcome after fees.

01 works through a single decision. In 02–04 each lesson repeats the full
experiment from a fresh kernel. Compare the same row across lessons.

### Reading the evidence

Declare success criteria before showing results. Only consider a strategy
a candidate for further validation when **all three stages** support it.
Explain weak or missing evidence even when the final return is positive.
The ETF examples ask whether mean rank correlation and the complete rule’s
mean advantage are positive, whether exact weights beat equal weighting and
whether the funded account still wins with no deeper maximum drawdown.
A positive historical result alone cannot establish future performance.

Use the same eligible basket at the same review frequency. Plot every main
strategy and equal weight prominently. Draw individual holdings with thin lines.
Show drawdown for every main strategy and the equal-weight benchmark. Include all funded paths
in annual returns. Label shorter histories and leave unavailable years blank.
BIL sets the GEM hurdle. Only SPY, ACWX and AGG are investable.
