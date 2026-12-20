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
