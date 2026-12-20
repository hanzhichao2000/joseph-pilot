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

A real-data run is pending registered DAL providers, verified CNE coverage, and Mini next-close futures timing.

## What the demonstration adds

- Average ranks preserve the ordering of the published sum for a complete four-factor row.
- The notebook uses the existing factor functions without constructing a data snapshot.
  Larger carry indicates stronger backwardation.
- Exclude a product with an unavailable factor before ranking. Never replace an absent
  distant contract with a different maturity or zero. Equal exposures get average ranks.
  The symbol breaks final score ties for this exercise. Changing the basket size is a sensitivity check.
- Stop before forming overlapping baskets. The notebook does not produce selections without verified real inputs.

## Open questions for historical work

Freeze the sample, roll adjustment of the stitched main series, maturity and liquidity tests, factor windows,
skewness estimator, holiday schedule, and fill and cost model before comparing results.
A week-end signal followed by a trade at the next session close is a proposed simulation
assumption. No original prices, figures, return series or reported performance are embedded.

## Weekly component example

The separate weekly example chooses the highest open interest among eligible
contracts, breaking ties by symbol. At a switch it rescales earlier prices by
the new contract's previous traded close divided by the old contract's previous
traded close. The current close enters both momentum windows and the 252 simple
returns used for sample skewness. The ranking step reverses raw skew once.
Carry uses the two physical closes. Final ties follow current main-contract
symbol order. Equal absolute weights share one unit of gross exposure.
These are simulation assumptions. The unadjusted notebook remains a distinct
illustration and cannot verify a series that switches contracts.
