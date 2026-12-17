"""Display aggregate results without exposing market rows or order details."""

import matplotlib.pyplot as plt


def risk_table(stats):
    summary = stats.loc[["total", "cagr", "vol", "max_drawdown", "sharpe", "calmar"]].copy()
    summary.iloc[:4] *= 100
    summary.index = [
        "Total return (%)",
        "CAGR (%)",
        "Volatility (%)",
        "Max drawdown (%)",
        "Sharpe",
        "Calmar",
    ]
    return summary.round(4)


def chart(values, drawdowns, main=("Rotation", "Equal weight")):
    _fig, (top, bottom) = plt.subplots(
        2,
        1,
        figsize=(12, 7),
        sharex=True,
        layout="constrained",
        gridspec_kw={"height_ratios": [2, 1]},
    )
    for name, color in zip(
        values.columns.drop(list(main)), ["#a6a1d8", "#8fbacc", "#cfad86", "#bd98ac"]
    ):
        top.plot(values.index, values[name], label=name, color=color, lw=1)
    colors = ["#006c63", "#2b59b5", "#984099", "#6b7120"]
    for i, name in enumerate(main):
        color = "#ad4a21" if name == "Equal weight" else colors[i % len(colors)]
        style = "--" if name == "Equal weight" else "-." if i == 2 else "-"
        top.plot(values.index, values[name], label=name, color=color, lw=1.8, ls=style)
        bottom.plot(values.index, 100 * drawdowns[name], label=name, color=color, lw=1.45, ls=style)
    top.set(ylabel="Unit NAV", title="Growth of one unit of capital after fees")
    top.legend(ncol=4, frameon=False, fontsize=9)
    bottom.set(ylabel="Drawdown (%)", xlabel="Trading year")
    bottom.legend(ncol=4, frameon=False, loc="lower right", fontsize=9)
    for ax in (top, bottom):
        ax.grid(axis="y", alpha=0.2)
        ax.spines[["top", "right"]].set_visible(False)
    plt.show()
