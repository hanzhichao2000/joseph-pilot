# Corporate action research inputs

`action_research.py` provides in-memory research candidates and independent payment
assumptions. These are not historical publication facts. The caller supplies an input
digest, a tolerance justified by source precision, adjacent exchange sessions, and
per-share prices in a common currency. The return formula is valid only when the
adjustment convention supports total returns. Split days are isolated as ambiguous;
other corporate actions may also make a derived cash amount ambiguous.

`derive` produces low-quality cash candidates and warnings. `reconcile` matches on
symbol, ex date and type; duplicate and conflicting keys are isolated. Native-only and
derived-only keys are reported. Convert source amounts such as cash per ten shares to
per-share units before calling. Use `conversion_ratio` for DAL split inputs; the account
adapter translates that field to its own `split` representation.

`payment_scenarios` returns separate assumptions, leaving facts untouched. It uses the
fifth exchange session after ex date and the next open session for availability, or
preserves a supplied actual payment date. Supply the exchange calendar, including
sessions on which an individual security is suspended. Missing coverage raises an
error. Its warning identifies the simulated dates as research assumptions. Real
publication clocks and record dates remain unknown and cannot be invented for release.

A tolerance is an input, not an inferred property of binary floating-point storage.
Without documented source rounding precision, report sensitivity to candidate thresholds
and do not claim an error bound or use event counts to select a threshold. Calendar
sessions are mandatory for derivation: a missing intervening session suppresses that
pair rather than bridging the gap. Scenario digests identify the assumptions and rule.

Call `derive` only after confirming the total-return convention for the source.
Dates must be sortable strings on one exchange calendar per call. For a native cash
amount quoted per ten shares, set `cash_per_shares=10` before `reconcile`; the
returned amount is per share. A matched native event retains its ID and the
`matched_derived_id`. Assumed payments carry `payment_date_basis=assumed_default`
and `payment_date_evidence=unavailable`. The caller must surface returned warnings.

Reconciliation accepts only cash or split events. Verify same-day splits and cash
distributions independently before using them; combined or unknown actions are rejected.
