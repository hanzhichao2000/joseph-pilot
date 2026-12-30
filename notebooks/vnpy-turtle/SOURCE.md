# Source and scope

Publication: vn.py TurtleStrategy example
Edition: v1.9.1, fixed commit c3cb62db606eacb89d7408ec290a1def80d924f8
Chapter: portfolio TurtleStrategy software example
Published parameters: two systems 20/10 and 55/20; ATR 20; capital 10,000,000; IF99, I99, CU99 and TA99, as detailed below.

The independent educational model examines the vn.py v1.9.1 portfolio Turtle example at commit `c3cb62db606eacb89d7408ec290a1def80d924f8`: [strategy](https://github.com/vnpy/vnpy/blob/c3cb62db606eacb89d7408ec290a1def80d924f8/examples/TurtleStrategy/turtleStrategy.py), [engine](https://github.com/vnpy/vnpy/blob/c3cb62db606eacb89d7408ec290a1def80d924f8/examples/TurtleStrategy/turtleEngine.py), [settings](https://github.com/vnpy/vnpy/blob/c3cb62db606eacb89d7408ec290a1def80d924f8/examples/TurtleStrategy/setting.csv), [notebook](https://github.com/vnpy/vnpy/blob/c3cb62db606eacb89d7408ec290a1def80d924f8/examples/TurtleStrategy/run.ipynb), and [indicator wrapper](https://github.com/vnpy/vnpy/blob/c3cb62db606eacb89d7408ec290a1def80d924f8/vnpy/trader/vtUtility.py). This is a software example, not a book chapter. Its upstream [MIT license](https://github.com/vnpy/vnpy/blob/c3cb62db606eacb89d7408ec290a1def80d924f8/LICENSE) is identified for attribution; this model is independently expressed, not a copy of upstream code.

The original notebook sets 2014-01-01 through 2018-12-30, initial capital 10,000,000 and four continuous series IF99, I99, CU99, TA99. Its saved output ends 2018-11-09; the raw data are not supplied here. An IF2209 single-contract exercise has different coverage and cannot reproduce that portfolio's returns.

| series | size | tick | variable commission | fixed commission | slippage |
| --- | ---: | ---: | ---: | ---: | ---: |
| IF99 | 300 | 0.2 | 0.00003 | 0 | 0.2 |
| I99 | 100 | 0.5 | 0.00006 | 0 | 0.5 |
| CU99 | 5 | 10 | 0.00005 | 0 | 10 |
| TA99 | 5 | 2 | 0 | 12 | 2 |

The two systems use entry/exit channels 20/10 and 55/20, both with 20-period ATR. The first filters a previous profitable virtual trade; the second does not. Each signal warms up 60 bars, calculates indicators after evaluating the current bar, freezes ATR and entry levels while its virtual position is open, uses four entries spaced by 0.5 ATR, and sets a 2 ATR stop from the latest fill. Exits precede entries, long entries precede short entries, and several thresholds can fill on the same bar. Stops fill at the less favorable of open and threshold. Each signal changes its own virtual position before portfolio filters; the first accepted system owns the instrument. Limits are four units per product and ten per direction. Sizing uses 1% of fixed initial capital divided by ATR and contract size; the contract multiplier is fixed while the portfolio has units. The original Python 2 engine rounds to tick after signal accounting, and applies commission as quantity × (fixed + price × variable), slippage as quantity × slippage, without a contract-size multiplier on these costs.

The reference emits accepted and rejected signal attempts and accepted costs, rather than a funded account ledger. Bars must be supplied in chronological order and the caller must enforce calendar completeness. The source's multi-symbol replay uses insertion order, which requires separate verification for differing calendars. The Python 2 half-away rounding helper models exact half cases; binary floating-point edge cases require comparison with the original runtime. ATR is calculated using Wilder smoothing over the rolling 60 bars, but numerical parity with the source TA-Lib binary remains unverified. Zero ATR fails explicitly rather than dividing by zero. Tests are synthetic hand-calculated cases, not market data. Run `python3 -B -m unittest -v` in this directory.

## Input and execution boundaries

The engine's `loadData` expects a local MongoDB collection per symbol in the daily database. It reads the inclusive datetime range in ascending order per collection and inserts bars into an ordered date map. Later symbols can introduce new dates at the end. A shared, complete trading calendar is an explicit assumption in a synchronized demonstration. The source reader does not specify how to build the continuous contracts.

The single-contract study applies the IF99 settings to IF2209 for illustration. Its optional data path compares the same sessions in memory. Snapshot revisions, calendar coverage and any research-time assumptions must be checked separately. A bar observed after the close cannot justify execution at that close. The historical model simulates price triggers within a bar, while a later execution opportunity can yield a different price or no fill. Treat all results here as a **replication diagnostic**.

## Lesson 05 · Account assumptions

- The source experiment uses the same daily bar for multiple stop triggers. The teaching adapter processes each visible signal bar inside the Batch decision callback, then passes one net weight to Mini. Neither decisions nor orders are precomputed. The reference systems see their own virtual fills. They do not receive actual account fills through this weight interface.
- The weight equals signed reference contracts × decision close × contract multiplier ÷ initial capital. Mini's active equal notional portfolio uses its funded budget and whole lots. Equity changes and rounding can change quantities even when the reference holds steady. A new exposure or resize can produce a different number of orders than the original signal attempts.
- The fixed demonstration symbol is IF2209. In the two synthetic venues its assumed contract listing, expiry, flat 12% margin in either direction, hypothetical volume and open interest are scenario inputs. The contract and costs are stipulated before the simulated window. Observed catalog values only check sample identity and never supply historical account terms. The gateway uses 10% participation, zero extra slippage, settlement equal to the simulated close and 0.00003 of notional on opening and closing, with no fixed fee. The reference cost calculation above is separate.
- In `lake_signals`, a triangular execution series starts at 4,000 points, rises two points per session for ten sessions, then reverses and repeats. It uses the session calendar alone. This design tests funding and execution under a controlled price path. It has no historical profit interpretation. The first session provides the preceding day required by Mini. The 60-bar Turtle initialization still starts at the first input bar.
- Actual historical execution would need evidence of price availability at the execution clock, historical terms and limits, and supported binding of the input roles. A research timestamp is insufficient for that claim.

### Historical closing-price diagnostic

`lake_close` consumes the pinned physical daily bars through the Lake plugin. It checks the contract, calendar, OHLC, volume, open interest, turnover, settlement and field clocks. A separate read of the same snapshots checks OHLC and every simulated fill. The first bar initializes the strategy. The signal for each subsequent session uses that session's observation and the preceding indicators. The gateway applies 10% participation against observed volume, with zero additional slippage. Orders pending from the previous session use the unmodified closing price. Account marks and margin use the original settlement price.

The 15:00 close and 17:00 confirmation refer to different events. Publication at 17:00 is a retrospective assumption. Later collection does not establish actual arrival in the historical session. Fees (0.00003 of notional per side), margin (12% both ways), listing and maturity are scenario terms. The exercise assumes tradability without verified daily limits. It cannot establish fillability, a historical account return, or equivalence to intraday stops.
