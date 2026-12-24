# Source for the China ETF momentum tutorial

Publication: Gary Antonacci, [*Dual Momentum Investing: An Innovative Strategy for Higher Returns with Lower Risk*](https://www.mheducation.com/highered/mhp/product/dual-momentum-investing-innovative-strategy-higher-returns-lower-risk.html), McGraw-Hill Education, 2014.
Edition: First edition.
Chapter: 8, Global Equities Momentum.
Published parameters: The [author's public GEM description](https://www.optimalmomentum.com/extended-backtest-of-global-equities-momentum/) uses 12-month momentum, monthly rebalancing, a US equity absolute momentum screen, relative momentum between US and non-US equities, and bonds as a defensive holding.

This fixed teaching example reviews four China equity ETFs every five exchange sessions.
The 180-session teaching horizon follows the
[existing tutorial](../../book-examples/antonacci-dual-momentum-investing/chapter-08-cn-etf-momentum-tutorial/SOURCE.md).
Reset equal weights every five sessions. Hold each fund separately from its first eligible review.
The separate 120-session horizon is not used. The example assumes whole
shares, immediate settlement, no board lots or taxes, and no trading during suspensions.
Local dividends accrue on the ex-date and become spendable on the payment date.
The 05 configuration sets `round_fees: false` so both estimates and fills retain the full five-basis-point fee used by 02.

## 2015–2024 experiment in 02 through 05

The four names are a retrospective teaching selection. CNE 0.25.0 supplied
unadjusted daily bars. The Shanghai calendar uses XSHG in exchange-calendars
4.13.4. The instrument list dates 512100.SH to 2016-11-04. Rank only funds
with 181 closes spanning 180 sessions. Use the last known mark on a halt,
skip blocked switches, and resume ranking on the normal five-session schedule.

The distribution histories for [510050](https://fundf10.eastmoney.com/fhsp_510050.html),
[510300](https://fundf10.eastmoney.com/fhsp_510300.html),
[510500](https://fundf10.eastmoney.com/fhsp_510500.html) and
[512100](https://fundf10.eastmoney.com/fhsp_512100.html) give record,
ex and payment dates and cash per ten units. Include 2014 for warm-up.
For ranking, multiply the closing price by the unit ratio and divide by the
prior close less ex-date cash per unit. Book distributions separately in
cash accounting, spending them only from payment day.

Apply the following published ratios to opening units on the first session
with a new-unit price. They correct price discontinuities in the return index
even when the account owns no shares.

| Fund | First adjusted session | Ratio and rounding | Halt |
|---|---|---|---|
| 510500 | 2015-04-15 | [0.28032483, down](https://www.sse.com.cn/disclosure/fund/announcement/c/2015-04-15/510500_20150415_2.pdf) | [April 13 and 14](https://www.sse.com.cn/disclosure/fund/announcement/c/2015-04-07/510500_20150408_1.pdf) |
| 510500 | 2022-08-29 | [1.14539, up](https://www.sse.com.cn/disclosure/fund/announcement/c/new/2022-08-23/510500_20220823_1_aMMa3ZNB.pdf) | None |
| 512100 | 2022-09-05 | [0.36555, up](https://www.sse.com.cn/disclosure/fund/announcement/c/new/2022-09-05/512100_20220905_1_UJdHwEYe.pdf) | September 2 |

Lessons 02–05 share the events and timing assumptions. Lessons 02 and 03
share a pandas cash simulation to isolate transport. Lesson 04 uses Mini's
experimental analytics for factor, portfolio and NAV evaluation. Batch independently calculates decisions from the same configured rules; it does not receive those teaching targets, and per-decision equality is not established. Historical data availability
at each decision and actual closing execution remain unverified.

Lesson 05 replays the same rules through the installed Batch in Event mode
and reads only its published results. The review close fixes the selection,
weights and whole-share quantities from the visible prices and one common budget
per account, then immediately submits the order intent. The next session close
fills the order at the unadjusted closing price with 5 basis points per side and
no slippage. If that execution price and fees make a whole buy unaffordable, the
order is cancelled rather than resized. Ranking uses the
180-session total-return window ending at the review close; the risk window
is the prior 60 daily total returns. 2014 is warm-up, 2014-12-31 is the first
review and accounts are valued from the first 2015 session to 2024-12-31.
The five benchmarks run on the same signal as configured strategies: equal
weight holds every fund with a score at each review, and each fund is held
alone from its first eligible review onward. The frozen provider treats every
row as visible at the 15:00 Asia/Shanghai close, a declared assumption rather
than a recorded receipt time.


In 02–05 compare three main strategies, Top1 and two Top2 portfolios. Rank the same 180-session total returns. Split equally or
weight by inverse sample standard deviation of the prior 60 daily total returns.
If one qualifies use that fund alone. If none qualify hold cash. A repeated
single holding stays unchanged. Two-fund portfolios rebalance every five
sessions. These variations are teaching choices, not published GEM parameters.
