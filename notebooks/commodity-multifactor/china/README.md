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

An explicitly verified candidate universe can be passed as `products=...`;
the default remains the twelve products above. Supply at least ten distinct
products and exactly matching market evidence. This interface still requires
complete evidence for every candidate; it does not infer a historical universe
or skip candidates with missing histories. In particular it does not yet run
the 49-product historical study or provide a Batch execution adapter.

`research_selection` accepts the same evidence and an explicit candidate scope,
excluding candidates that lack history, a far leg, or a valid ranked-futures
window. It returns physical-symbol target weights, decision evidence, and
exclusion reasons; fewer than ten eligible products gives an empty target. The
default `far_rule="strict"` uses the closest maturity and requires a valid bar;
`far_rule="liquid"` chooses the closest qualifying maturity with a positive
close and volume. Neither rule performs execution or produces returns.
The returned physical symbols come from the same point-in-time near decisions
used in the factors; a separate default selector must not silently remap them.

The installed package also exposes `research_snapshot`, which returns the
unweighted Alpha strategy snapshot and the same evidence and exclusions.
`joseph_pilot.strategies.commodity_multifactor.host` registers a research
strategy for a compatible Batch host. The host must first admit the calendar,
research-day coverage and physical symbol mapping, and bind the registered
decoder and verified inputs through `bind_research_inputs`. The strategy emits
no update on non-decision sessions and stops when the next session or required
source evidence is unknown. Standard portfolio composition and execution are
the host's responsibility. A completed historical Batch run is still required
before reporting returns, costs, positions, or paper comparisons.

[05 · Joseph Batch](05_joseph_batch.ipynb) loads a locally supplied standard
Batch YAML from `JOSEPH_BATCH_CONFIG` and the reporting calendar from
`JOSEPH_BATCH_CALENDAR`. It runs the installed engine, then displays published
account results, risk, positions, orders and the paper's reference metrics and
holdings. The short execution diagnostic is not comparable to full-window paper
metrics. Keep configuration bindings, data and run outputs in an authorized
private location and clear notebook outputs before sharing. From the Pilot root,
run `uv sync --locked --extra batch`, then select that environment's Python
kernel and ensure its `joseph` command is on the kernel's PATH. The optional
extra supplies the compatible Mini and Alpha components, reporting calendar,
plotting and notebook kernel dependencies. The base dependency set is unchanged;
its DAL pin is updated to the compatible version.
It does not install a data provider or supply data. Install an independently
verified provider separately and bind authorized private data. Mini declares a
moving DAL reference, so Pilot's uv override resolves it to Pilot's fixed DAL
commit, including the built-in futures filter. The override applies to this
repository's uv lock, not wheel metadata; installing the wheel's `batch` extra
with another resolver can fail on the conflicting DAL references. Missing
required inputs are rejected; inspect and explain rejected, partial and unfilled
orders. The short diagnostic does not establish a full-window historical Batch
run.
