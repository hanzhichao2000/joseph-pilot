# Source and scope

Publication: Chen Chen (陈辰), Huatai Futures Research Institute, *商品指数组合策略及其因子排名*.
Edition: 7 March 2022, six-page commodity index report. [Publisher PDF](https://htfc.com/wz_upload/png_upload/20220307/164665738192133ef61.pdf), accessed 18 December 2026.
Chapter: Section II (1), page 2, describes the composite. Section II (2), pages 3–4, discusses factor directions.
Published parameters: Rank the daily commodity cross-section by long and short momentum, term structure and reverse skewness. Add the ranks, buy the strongest five and sell the weakest five. Rebalance weekly.

## Parameter provenance

| Parameter | Provenance |
| --- | --- |
| Long momentum: 230 sessions | working assumption — not verified against the paper |
| Short momentum: 20 sessions | working assumption — not verified against the paper |
| Skew: 252 sessions | working assumption — not verified against the paper |
| Near month: at least 15 calendar days remaining | working assumption — not verified against the paper |
| Far month: 365 ± 90 days | working assumption — not verified against the paper |
| Contract gap: at least 60 days | working assumption — not verified against the paper |
| Weekly rebalance | paper |
| Long/short: 5 per side | paper |
| Minimum 10 valid varieties | working assumption — not verified against the paper |
| Exclude varieties missing a far month | working assumption — not verified against the paper |

## Reproducible teaching case

The notebooks use synthetic quotes, synthetic contract specifications and
the XSHG session calendar as a teaching convention. Contract labels are examples.
The 253 closes through Friday 4 March 2022 exclude the execution session.
The contract with greater open interest remains the same throughout, so
the unadjusted pandas series and the DAL ratio series coincide here. This
does not test historical rolls or establish the original index methodology.

Carry is near close divided by far close minus one. Rank sample skewness
in reverse once. Average tied ranks, then sort the mean of the four ranks
descending, keeping contract code order on ties. A complete row has four
ranks, so averaging preserves the order of the published rank sum.

The example starts with 1,000,000. Each selected leg gets a signed weight
of 10%. Divide the target notional by Friday close times multiplier and
truncate toward zero. Friday's observations are available at 17:00 Shanghai
time. Submit at 18:00 and fill at the next session close with sufficient
volume, no fees and no slippage. Settlement P&L equals signed lots times
multiplier times the change from execution close to settlement. The synthetic
multiplier is 10 and the margin rate is 10%. Positions stay open.

The synthetic adapter publishes separate local revisions for the calendar,
clock, observations, contracts, bars, zero costs and contract lineage. The
lineage binds this fixture only. Do not infer real listing coverage, market
availability or trading performance from this exercise.
