# Source and scope

Publication: Chen Chen (陈辰), Huatai Futures Research Institute, *商品指数组合策略及其因子排名*.
Edition: 7 March 2022, six-page commodity index report. [Publisher PDF](https://htfc.com/wz_upload/png_upload/20220307/164665738192133ef61.pdf), accessed 18 December 2026.
Chapter: Section II (1), page 2, describes the composite. Section II (2), pages 3–4, discusses factor directions.
Published parameters: Rank the daily commodity cross-section by long and short momentum, term structure and reverse skewness. Add the ranks, buy the strongest five and sell the weakest five. Rebalance weekly.

## What the demonstration adds

- Average ranks preserve the ordering of the published sum for a complete four-factor row.
- Invented exposures represent one decision. Larger carry indicates stronger backwardation.
  The futures symbols illustrate identity only. The example makes no listing or liquidity claim.
- Exclude a product with an unavailable factor before ranking. Never replace an absent
  distant contract with a different maturity or zero. Equal exposures get average ranks.
  The symbol breaks final score ties for this exercise. Changing the basket size is a sensitivity check.
- Stop before forming overlapping baskets. The notebook produces selections only.

## Open questions for historical work

Freeze the sample, daily roll adjustments, maturity and liquidity tests, factor windows,
skewness estimator, holiday schedule, and fill and cost model before comparing results.
A week-end signal followed by a trade at the next session close is a proposed simulation
assumption. No original prices, figures, return series or reported performance are embedded.
