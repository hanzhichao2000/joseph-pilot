# Source and scope

Publication: Sheldon Natenberg, [Option Volatility and Pricing: Advanced Trading Strategies and Techniques](https://www.mheducation.com/highered/mhp/product/option-volatility-pricing-advanced-trading-strategies-techniques-2nd-edition.html), McGraw-Hill Education, 2015.

Edition: Second edition, ISBN 978-0-07-181877-3.

Chapter: 12, *Bull and Bear Spreads*, subsection *Vertical Spreads*, pp. 214 onward. The equivalent subsection in the [Chinese translation](https://ebooks.cmpbook.com/detail?id=24130) is §12.4. All page references here are to the English edition.

Published parameters: The bull put example on p. 216 buys one June put with strike 100 and sells one June put with strike 105. The two puts have the same expiry. Figure 12-5 on p. 217 shows the bull spread's expiry P&L profile. The example leaves the entry premiums unspecified.

## Textbook expiry check

Let `C` be the net credit at entry and `S` the underlying price at expiry. For the book's 100/105 put spread, the gross expiry payoff in points is `max(100 - S, 0) - max(105 - S, 0)`. The expiry P&L adds `C`. At `S = 99, 100, 102, 105, 106`, the gross payoffs are `-5, -5, -3, 0, 0`. For `0 < C < 5`, the break-even is `105 - C`, the maximum profit is `C` and the maximum loss is `5 - C` points.

The IO case below keeps the same leg directions and shared expiry. It substitutes local contracts, strikes, settlement marks and the contract multiplier. Its historical marks supply its own net credit.

## Historical example

The fixed historical example runs from 2025-12-01 through expiry on 2025-12-19: short one `IO2512-P-4600` and long one `IO2512-P-4500`. These are illustrative substitution parameters, not published textbook parameters. The CSI 300 index close on 2025-12-01 was 4576.49 points. The exchange's trading parameters for [November 28](http://www.cffex.com.cn/sj/jycs/202511/28/index.xml) and [December 1](http://www.cffex.com.cn/sj/jycs/202512/01/index.xml) identify the contracts and their expiry; their precise historical publication times are unknown, so their availability at a particular intraday decision time is not established. The legs and window were selected retrospectively, not as a prospective or representative strategy sample. Both legs remain fixed; a missing mark must remain a gap rather than cause reselection.

The exchange's [December 1 daily report](http://www.cffex.com.cn/sj/hqsj/rtj/202512/01/index.xml) reports daily settlement marks of 80.2 points for the short 4600 put and 34.4 points for the long 4500 put. The assumed entry net credit is therefore 45.8 points. The spread width is 100 points and the contract multiplier is RMB 100 per index point per lot under Article 5 of the exchange's [equity index option rules](http://www.cffex.com.cn/cn/ssxz/20221214/43100.html).

Settlement marks are not proof of execution: they do not establish synchronized bid/ask quotes, available size, or fills on either leg. The assumed entry is a valuation convention, not a demonstrated trade. Fees, slippage, financing and margin costs are excluded; marked P&L is not an executable net return or evidence of an implied-volatility timing effect.

## Expiry accounting

Let `S` be the official final settlement of the underlying index, `K_H = 4600`, `K_L = 4500`, `m = 100`, and `C = 80.2 - 34.4 = 45.8` points be the short premium less the long premium at the assumed entry marks. The expiration P&L in RMB for one lot of each leg, excluding costs, is

`m × (C - max(K_H - S, 0) + max(K_L - S, 0))`.

The break-even is `K_H - C = 4554.2` points, the maximum profit is `m × C = RMB 4,580`, and the maximum loss is `m × (K_H - K_L - C) = RMB 5,420`. These are payoff scenarios, not executable outcomes.

The exchange's [delivery notice](http://www.cffex.com.cn/cn/jystz/20251219/47012.html) reports an official IO2512 final settlement of 4572.20 points. The short put's intrinsic value is 27.8 points and the long put's is zero, yielding an illustrative settlement-mark P&L of `(45.8 - 27.8) × 100 = RMB 1,800` before costs. The underlying final settlement is distinct from each option's daily settlement and from the index close.

The [Chapter 4 settlement diagnostic](../chapter-04-expiration-pnl/SOURCE.md) describes the exchange exercise-settlement rules and checks observed option settlements against intrinsic values in twelve sampled expiries through November 2025. That sample supports the expiry convention. The December spread uses its own official delivery value and daily marks.

## Data revisions

The data revisions are `option_contracts@lake:7b6cf46c1f784f159e452edc828136cc` (content digest `290c616df591eca9f8965ba740a317ea942ba63a8c09c108ba1b8bfb09a6108f`), `option_bars@lake:dd97f8582206451f831c53f4cc6afce2` (content digest `6be92b070ec3ebb2ae1e73963977b306526b559a2ff37e69c53a84fe195f723c`), and `index_bars@lake:f8ee741273f245019b12fb65783b01cd` (content digest `759e389d0b7b050c3b283b14b2a6fd7af0d908f6c46b514952b6183f0fda4bb1`). The notebook also pins `trading_calendar@lake:4e1c2d0c672b428183106ba1b727ce75` (content digest `959b10be5e39a288d8d9b52b0aa57cebc2189ea64be5a000b5f5a41c360d3881`) and `exchange_parameters@cffex:20251128-20251201` (content digest `399201d418d259ca1a199fbb52bfb9e1f2693b54b8180fa4f24e26542f7784d4`), a receipt-pinned local revision holding the raw XML bytes of the November 28 and December 1 trading-parameter snapshots under `exchange_parameters/2025-11-28.xml` and `exchange_parameters/2025-12-01.xml`. The manifest records option and index bar revision windows of 2023-11-01 through 2026-11-26 and a calendar revision window of 2023-11-26 through 2027-11-26; the example itself uses 2025-12-01 through 2025-12-19.

Snapshot availability is exchange daily file publication only: the receipt records the source URLs, snapshot dates and fetch timestamps, but the precise historical publication times are unknown and availability at any particular intraday decision time is not established.

## Rerun the notebook

Use Python 3.11 or newer and obtain authorized access to the four pinned revision directories listed in the manifest. Raw data are not redistributed here; permission for public redistribution is unknown. The `option_contracts` revision above is background provenance; the notebook loads option bars, index bars, the trading calendar and the pinned `exchange_parameters` revision, deriving its option chain from the verified local snapshot bytes without network access.

From the repository root, in an environment with access to the pinned package dependencies, install the notebook dependencies and launch JupyterLab. Replace each placeholder with your own authorized location; do not include the angle brackets:

```sh
python -m pip install -e '.[ux]' jupyterlab
export PILOT_OPTION_BARS_ROOT='<option-bars-revision-directory>'
export PILOT_INDEX_BARS_ROOT='<index-bars-revision-directory>'
export PILOT_CALENDAR_ROOT='<calendar-revision-directory>'
export PILOT_EXCHANGE_PARAMETERS_ROOT='<exchange-parameters-revision-directory>'
python -m jupyter lab
```

Open `notebooks/book-examples/natenberg-option-volatility-and-pricing/chapter-12-put-spread/put-spread.ipynb` and select the kernel from that same Python environment. The notebook uses repository-root-relative paths. If its kernel starts in the notebook directory, first run `%cd <repository-root>` in a temporary cell, replacing the placeholder with your checkout root, then run the notebook cells in order. Avoid saving that local path in the notebook.

The notebook checks each loaded revision's ID, window and content digest against its manifest, and admits the `exchange_parameters` receipt before reading any snapshot file. It does not need internet access. A missing revision, a missing or changed snapshot file, a changed receipt, or a snapshot whose raw SHA-256 differs from the manifest hash causes the rerun to fail closed; the hashes do not establish when the snapshots were historically available. Revision availability and independent verification depend on the reader's data access; the pins do not prove executable prices.

## Capability IDs

This notebook keeps its original manifest pins and reads its manifest-pinned revisions with `load_revision` (see the shared [book-examples capability decisions](../../README.md#legacy-capability-decisions)):

- `option_bars` is a loaded manifest pin and a CNE dataset ID (`by_date`), retained read-only because core DAL defines no separate canonical option-bar capability. Preconditions: pin unchanged (`revision_id`, `window` `2023-11-01..2026-11-26` and `content_digest` all matching the manifest) and loaded bar coverage checks intact. `option_contracts` is CNE's `snapshot_only` dataset ID and appears only as background provenance in this `SOURCE.md`: it is not in `put-spread.manifest.json` and is not loaded by this notebook (chapter-4 loads it with `window=None` snapshot semantics unchanged).
- `index_bars` maps to canonical `spot-bar` (index role) and is retired as a new DAL ID with no CNE Batch `index_bars` receipt adapter; it is read-only retained here. Precondition: `PILOT_INDEX_BARS_ROOT` points to the `2023-11-01` window-start revision directory so the manifest window check passes.
- `trading_calendar` maps to canonical `trading-calendar` (a CNE `calendar_adapter()` exists in the locked DAL) and is read-only retained under the legacy ID for this notebook; canonical consumers can adapt the same receipt. Precondition: `PILOT_CALENDAR_ROOT` pin matches the manifest.
