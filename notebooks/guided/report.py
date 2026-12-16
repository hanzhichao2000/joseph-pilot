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


def chart(values, drawdowns):
    _fig, (top, bottom) = plt.subplots(
        2,
        1,
        figsize=(11, 6),
        sharex=True,
        layout="constrained",
        gridspec_kw={"height_ratios": [2, 1]},
    )
    for name, color in zip(values.columns[2:], ["#a6a1d8", "#8fbacc", "#cfad86", "#bd98ac"]):
        top.plot(values.index, values[name], label=name, color=color, lw=1)
    for name, color in zip(["Rotation", "Equal weight"], ["#006c63", "#ad4a21"], strict=True):
        top.plot(values.index, values[name], label=name, color=color, lw=2)
        bottom.plot(values.index, 100 * drawdowns[name], label=name, color=color, lw=1.4)
    top.set(ylabel="Unit NAV", title="Growth of one unit of capital after fees")
    top.legend(ncol=3, frameon=False)
    bottom.set(ylabel="Drawdown (%)", xlabel="Trading year")
    bottom.legend(ncol=2, frameon=False, loc="lower right")
    for ax in (top, bottom):
        ax.grid(axis="y", alpha=0.2)
        ax.spines[["top", "right"]].set_visible(False)
    plt.show()
