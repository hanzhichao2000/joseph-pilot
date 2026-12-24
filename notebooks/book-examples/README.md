# Pilot strategy notebooks

## Organize by strategy

Give each strategy group its own `<author-book>/chapter-<number>-<topic>/` folder. Keep
related notebooks, source notes and any public configuration in that folder. Distinct
strategies inspired by the same book can use sibling folders. Include a `SOURCE.md` with
the publication, edition, chapter and published parameters, and identify any adaptation
or example assumption.

Keep the notebook focused on the explanation, configuration, a few calls and their
outputs. Put reusable data access, signal and execution rules, accounting, metrics and
plots in importable Python modules. Put group-specific utilities next to the notebook or
in a dedicated package under `src/joseph_pilot/strategies/` if shared across notebooks.
Keep shared utilities outside individual strategy folders. Reuse Pilot and Joseph
components where the contracts match.

## Let the reader reproduce the data

- Use real historical inputs. Stop if coverage or verification fails. Never substitute
  generated market data. For memory-only sources such as the GEM Tiingo example, use
  the in-memory reader and check coverage against the exchange calendar. Keep prices,
  responses and restricted outputs out of files, including temporary files.
- Introduce the instruments, their exchange and role, the benchmark, the start and end
  dates, and the lookback or warm-up needed before trading.
- For stored sources, include Joseph DAL acquisition commands or an export script. State the
  required provider and access, capability, symbols, date range including warm-up, output
  directory, and how to pass the resulting revision to the notebook. If the source is
  permissioned, explain how an authorized reader obtains access and how to supply it securely.
- For a Joseph Batch configuration, prepare stored inputs with the same configuration:
  `joseph batch --path-config <config> --prepare-only` writes the cache and prints one JSON
  report without publishing Batch trading results, and exits non-zero when a stage failed or is
  unresolved (see the joseph-mini README). Then run the normal batch in a new process against the
  same cache. Completed stages make no source calls when their cache is compatible, persisted and
  reusable under the read policy; this excludes uncached sources and the current, not yet closed
  week. Name futures products with exchange-qualified identities such as `CFFEX.IF`.
- For stored sources, verify the revision ID and file digests through DAL before use. Show actual coverage and
  explain the calendar, raw and adjusted prices, corporate actions and any missing
  observations. Keep credentials, restricted source data and restricted outputs out of Git.

## Explain the trade

Use a timeline or diagram and one concrete trade example. Show what is known at signal
time, when an order can fill, which price it uses and what happens if execution is delayed.
Explain ranking, position size, cash, position changes, and fee and slippage assumptions.
Make the selected dates and instruments visible in the resulting signal and fill tables.

## Explain the results

- Chart strategy and benchmark NAV on the same scale and comparison window. Use the same
  starting capital and disclose any differences in allocation, cost or date coverage.
- Report total and annualized return, maximum drawdown, Sharpe ratio, Calmar ratio and
  turnover. Give the return frequency, annualization, risk-free assumption and turnover
  convention. For example, say whether turnover counts buys and sells together as gross
  traded value relative to NAV. Show undefined ratios as unavailable.
- Show gross and net performance under a stated cost assumption and include cost
  sensitivity. Give annual strategy and benchmark results with a short discussion of
  the material differences. Mark partial years explicitly.
- Show the drawdown curve and identify the largest distinct drawdown episodes with peak,
  trough, depth and recovery date. Mark episodes still open at the end of the window.

Run the notebook from a clean kernel and check that the same pinned inputs and
configuration reproduce the reported outputs. Label the data mode and the status of
the results. Treat the outputs as replication diagnostics. Follow the public Joseph
**Runtime conventions**. Keep credentials and sensitive configuration out of outputs, logs,
and run manifests. Send progress and diagnostics to stderr when a helper emits JSON on stdout.
