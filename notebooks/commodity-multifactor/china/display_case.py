"""Compact display for a single Batch account. Never print a run receipt."""

from contextlib import redirect_stdout
from io import StringIO

import matplotlib.pyplot as plt
import pandas as pd


def read_account(run, calendar):
    from joseph_mini import notebook as batch

    with redirect_stdout(StringIO()):
        result = batch.read_results(run, calendar=calendar)
    (account,) = result.instances.values()
    return {name: table.to_pandas() for name, table in account.tables.items()}


def overview(tables):
    daily = tables["daily"].set_index("trading_date")
    return daily[["fill_count", "settlement_pnl", "fees", "equity", "account_margin"]].rename(
        columns={
            "fill_count": "Fills",
            "settlement_pnl": "Settlement P&L",
            "fees": "Fees",
            "equity": "Equity",
            "account_margin": "Margin",
        }
    )


def plot_pnl(tables, *, synthetic):
    ledger = tables["ledger"]
    amounts = (
        ledger.loc[ledger.entry_type == "SETTLEMENT"].groupby("symbol").amount.sum().sort_values()
    )
    if synthetic:
        amounts = amounts.reindex(tables["positions"].symbol, fill_value=0.0).sort_values()
    if amounts.empty:
        print("No settlement entries. Check orders and available volume.")
        return
    if len(amounts) > 16:
        amounts = pd.concat([amounts.head(8), amounts.tail(8)])
        title = "Settlement P&L  /  eight lowest and eight highest"
    else:
        title = "Settlement P&L by contract"
    label = "Synthetic example" if synthetic else "Configured run"
    _fig, ax = plt.subplots(figsize=(8.4, 0.32 * len(amounts) + 1.1), layout="constrained")
    colors = ["#c05234" if x < 0 else "#00786b" for x in amounts]
    ax.barh(amounts.index, amounts, color=colors, height=0.62)
    ax.axvline(0, color="#384d61", lw=0.9)
    bound = max(1, amounts.abs().max())
    ax.set_xlim(-1.40 * bound, 1.40 * bound)
    for i, x in enumerate(amounts):
        sign = -1 if x < 0 else 1
        ax.annotate(
            f"{x:+,.2f}" if x else "0",
            (x, i),
            xytext=(5 * sign, 0),
            textcoords="offset points",
            va="center",
            ha="right" if x < 0 else "left",
        )
    ax.set_title(f"{title}   ·   {label}", loc="left", color="#17354d", pad=12, weight="bold")
    ax.spines[:].set_visible(False)
    ax.tick_params(length=0, colors="#33485d")
    ax.xaxis.set_visible(False)
    plt.show()


RETIRED_SYNTHETIC_CASE = (
    "The synthetic four-factor Batch case is retired under joseph-mini V2: its configuration "
    "used the removed futures execution-costs capability, and its daily multi-contract "
    "execution is outside the V2 futures Batch path. Set JOSEPH_BATCH_CONFIG and "
    "JOSEPH_BATCH_CALENDAR to run a V2 configuration; see README.md."
)


def load_case(env):
    from pathlib import Path

    from joseph_mini import notebook as batch

    if "JOSEPH_BATCH_CONFIG" in env or "JOSEPH_BATCH_CALENDAR" in env:
        return (
            batch.load(Path(env["JOSEPH_BATCH_CONFIG"]).expanduser()),
            env["JOSEPH_BATCH_CALENDAR"],
            None,
        )
    raise RuntimeError(RETIRED_SYNTHETIC_CASE)
