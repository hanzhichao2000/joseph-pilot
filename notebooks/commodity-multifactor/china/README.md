# Chinese commodity futures · Four-factor selection

[The decision notebook](01_strategy_idea.ipynb) explains the four factors and
weekly ranking and calls the existing factor functions when the reader has supplied
`bars`, `pairs` and `sessions` from an authorized, verified real-data source. It
contains no market snapshot. The final cell reports missing inputs and otherwise
selects the last completed week with a later week in the supplied calendar;
the user must verify the calendar is complete and the source is authorized.

The working parameters are 230- and 20-session momentum, main/near divided by
far close minus one, and negative sample skewness of 252 daily returns. All four
factors must be available for at least ten distinct varieties to form the
five-per-side basket. At least 253 valid main closes per variety are needed for
the skew window, alongside eligible near/far contracts. The precise history,
coverage, rights and point-in-time availability must be verified; the previous
local inventory did not establish adequate coverage for this lesson.

[Source and assumptions](SOURCE.md) distinguishes published rules from working
assumptions. The existing [factors.py](factors.py) documents its accepted
inputs; this notebook does not invent an input format or load another strategy's
data. The module's stitched main series is unadjusted and must not be represented
as a validated roll-adjusted series. A historical selection, execution and
returns remain unverified.

From the Pilot repository root, run `uv sync --locked --extra ux` and select the
project Python kernel. The focused checks are
`.venv/bin/pytest tests/notebooks/test_commodity_multifactor.py -q`.

## One weekly research decision

[weekly_selection.py](weekly_selection.py) uses the installed DAL and Alpha
components. It requires a DAL build supporting `open_interest_min_days`
and an Alpha build exposing `joseph_alpha.multifactor`. The base notebook
environment alone does not provide these optional components.

Supply a verified common trading calendar of ordered local dates, known at
the decision time, including the next actual session. Only the 253 sessions
ending on the decision day contribute observations. For each of the twelve
products in `PRODUCTS`, supply a date-to-`joseph_dal.ranked_futures.MarketDay`
mapping with a complete roster and physical quotes, including reported amount,
volume, open interest and offset-aware availability. Supply one dated
`ContractMapping` per session covering all products. Verify these sources,
units, permissions and clocks independently before calling the example.

```python
from weekly_selection import weekly_selection

portfolio, evidence = weekly_selection(
    calendar=sessions, as_of=decision_time, markets=markets,
    contract_products=contract_products,
)
```

`portfolio.targets` contains five positive and five negative logical weights
under one gross budget. For each target, `evidence[target.asset]` contains
the linked price window with physical main contract and the original far bar.
Only the main contract identifies a possible trade. A product with no qualifying
far expiry has no carry score. An unverified roster, missing required quote
or unavailable roll overlap stops the decision. This example does not fetch
data, submit orders, simulate next-close fills or estimate performance.
