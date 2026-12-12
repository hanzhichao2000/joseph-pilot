# Source

Publication: Fabian Waldow, Matthias Schnaubelt, Christopher Krauss, and Thomas Günter Fischer, *Machine Learning in Futures Markets*.
Edition: Journal of Risk and Financial Management 14(3), 119 (2021), DOI 10.3390/jrfm14030119.
Chapter: Sections 2, 3.1–3.4, and 4.1.
Published parameters: Two 60-minute volume-weighted price windows with a one-minute separation, a 750/250 trading-day split, 31 lagged returns, and a baseline with a one-trading-day hold and three long and short ranks per side.

The fixture exercises the paper's time ordering and one-day, three-per-side basket on four
generated dates and six fictional instruments. It uses two synthetic clock windows at
09:00 and 10:30 and estimates VWAP from volume-weighted minute closes.
Its deterministic scorer is the single prior-window return described in the example.
The declared transition adjusts earlier research prices by the ratio of completed anchor closes.
Realized gross returns use the exact physical contract held, with each basket allocation
carrying one sixth of gross exposure. All input values are generated from the original recipe
in the example. The output is an engineering diagnostic for this fixture.

The full-length synthetic baseline uses 750 training dates and 250 evaluation dates on a
weekday-only synthetic calendar with the same six instruments. It treats the paper's
logarithmic grid from 10⁻⁴ to 10⁵ as 100 values of scikit-learn's inverse regularization
strength `C`. It uses five expanding date folds, holds out labels maturing at the validation
boundary, and selects on mean validation log loss. Equal losses favor smaller `C`.
L-BFGS has a 100-iteration cap. Failed validation candidates and failed final fits are
recorded in the model audit. Training keeps instruments listed on more than 90% of the
training dates and ranks up to 60 by volatility of matured training returns.

The local comparison scores the negative lag-one research return. Both scores are replayed
on the same frozen universe with the same physical contract orders, window rules and
one-sixth basket weights. The last evaluation date only exits remaining positions.
The synthetic comparison tests this methodology without using domestic market observations.

For the domestic five-minute adaptation, both 60-minute windows align to the five-minute
grid. A qualified input supplies turnover normalized to price times traded contracts, plus
traded contract volume. Window VWAP uses the sums of these fields across 12 complete bars.
Research roll anchors use completed five-minute closes, while simulated fills preserve the
held physical contract. The paper's one-minute window boundary is kept in the source
description.
