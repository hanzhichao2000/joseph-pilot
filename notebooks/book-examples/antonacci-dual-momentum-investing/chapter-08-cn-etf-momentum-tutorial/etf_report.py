"""Portfolio diagnostics for the pinned-input ETF example."""

import math

import matplotlib.pyplot as plt
import pandas as pd

TRADING_DAYS_PER_YEAR = 252


def daily_returns(nav):
    """Include the first day's move from initial capital, including entry fees."""
    return nav.div(nav.shift(fill_value=1.0)).sub(1)


def drawdown(nav):
    return nav.div(nav.cummax().clip(lower=1.0)).sub(1)


def turnover(replay):
    prior_nav = replay.nav.shift(fill_value=1.0)
    traded = replay.trades.groupby("fill_date")["gross_value"].sum()
    return traded.reindex(prior_nav.index, fill_value=0.0).div(2 * prior_nav)


def metrics(replay):
    nav = replay.nav
    daily = daily_returns(nav)
    mdd = float(drawdown(nav).min())
    annual = float(nav.iat[-1] ** (TRADING_DAYS_PER_YEAR / len(nav)) - 1)
    volatility = float(daily.std(ddof=1))
    return {
        "Cumulative return": float(nav.iat[-1] - 1),
        "Annualized return": annual,
        "Sharpe": float(daily.mean()) / volatility * math.sqrt(TRADING_DAYS_PER_YEAR)
        if volatility > 0
        else float("nan"),
        "Max drawdown": mdd,
        "Calmar": annual / abs(mdd) if mdd < 0 else float("nan"),
        "Annualized turnover": float(turnover(replay).mean() * TRADING_DAYS_PER_YEAR),
    }


def yearly(runs):
    nav = pd.DataFrame({name: replay.nav for name, replay in runs.items()})
    rotation_turnover = turnover(runs["Rotation"])
    fills = runs["Rotation"].trades["fill_date"].str[:4].value_counts()
    data = []
    for year, group in nav.groupby(nav.index.str[:4]):
        previous = nav.shift(fill_value=1.0).loc[group.index[0]]
        result = group.iloc[-1] / previous - 1
        difference = result["Rotation"] - result["Equal weight"]
        comparison = (
            f"Rotation led by {difference * 100:.1f} pp."
            if difference > 0
            else f"Rotation lagged by {abs(difference) * 100:.1f} pp."
            if difference < 0
            else "Returns matched."
        )
        first, last = group.index[0], group.index[-1]
        if first[5:10] > "01-07" or last[5:10] < "12-25":
            coverage = "Partial year"
        elif first == nav.index[0] or last == nav.index[-1]:
            coverage = "Sample boundary"
        else:
            coverage = "Full year"
        rotation_year = group["Rotation"] / previous["Rotation"]
        year_drawdown = drawdown(rotation_year).min()
        trade_count = int(fills.get(year, 0))
        data.append(
            {
                "Year": year,
                "Coverage": coverage,
                "Observed window": f"{group.index[0]} to {group.index[-1]}",
                "Rotation": result["Rotation"],
                "Equal weight": result["Equal weight"],
                "Excess return": difference,
                "Rotation turnover": rotation_turnover.loc[group.index].sum(),
                "Rotation max drawdown": year_drawdown,
                "Discussion": f"{comparison} {trade_count} fills; deepest in-year drawdown {abs(year_drawdown):.1%}.",
            }
        )
    return pd.DataFrame(data).set_index("Year")


def drawdown_episodes(nav, limit=3):
    peak_value = 1.0
    peak = "Initial capital"
    trough_date = None
    trough = 0.0
    episodes = []
    for day, value in nav.items():
        if value >= peak_value:
            if trough_date is not None:
                episodes.append((peak, trough_date, day, trough))
                trough_date = None
                trough = 0.0
            peak, peak_value = day, value
        else:
            decline = value / peak_value - 1
            if decline < trough:
                trough_date, trough = day, decline
    if trough_date is not None:
        episodes.append((peak, trough_date, "Unrecovered at end", trough))
    return pd.DataFrame(
        sorted(episodes, key=lambda episode: episode[-1])[:limit],
        columns=["Peak", "Trough", "Recovery", "Depth"],
    )


def cost_sensitivity(runs):
    zero = runs[0]
    return pd.DataFrame(
        [
            {
                "Cost per side (bp)": bp,
                "Portfolio": name,
                "Net cumulative return": replay.nav.iat[-1] - 1,
                "Return drag": zero[name].nav.iat[-1] - replay.nav.iat[-1],
                "Total fees / initial capital": replay.trades["fee"].sum(),
                "Fill count": len(replay.trades),
            }
            for bp, portfolios in runs.items()
            for name, replay in portfolios.items()
        ]
    )


def plot_timing(lookback, review_every):
    fig, ax = plt.subplots(figsize=(11, 2.7))
    ax.set_axis_off()
    boxes = [
        (0.14, f"T close\n{lookback}-session return ranks"),
        (0.50, "Highest return > 0?\nTop ETF or cash"),
        (0.86, "T+1 close\nTrade only if target changes"),
    ]
    for x, text in boxes:
        ax.text(
            x,
            0.62,
            text,
            ha="center",
            va="center",
            transform=ax.transAxes,
            bbox={"boxstyle": "round,pad=0.65", "facecolor": "#e8f2fa", "edgecolor": "#25638a"},
        )
    for left, right in ((0.251, 0.394), (0.607, 0.739)):
        ax.annotate(
            "",
            (right, 0.62),
            (left, 0.62),
            xycoords=ax.transAxes,
            arrowprops={"arrowstyle": "->", "color": "#25638a", "lw": 1.6},
        )
    ax.text(
        0.5,
        0.19,
        f"Repeat every {review_every} exchange sessions · Carry an unfilled switch forward",
        ha="center",
        transform=ax.transAxes,
    )
    return fig


def plot_performance(portfolios):
    nav = pd.DataFrame({name: replay.nav for name, replay in portfolios.items()})
    declines = nav.apply(drawdown) * 100
    dates = pd.to_datetime(nav.index)
    fig, (top, bottom) = plt.subplots(2, 1, figsize=(10, 6), sharex=True, layout="constrained")
    nav.set_axis(dates).plot(
        ax=top, title="Daily NAV after modeled trading cost", ylabel="Initial capital = 1"
    )
    declines.set_axis(dates).plot(ax=bottom, legend=False, ylabel="Drawdown (%)")
    return fig


def plot_costs(costs):
    returns = costs.pivot(
        index="Cost per side (bp)", columns="Portfolio", values="Net cumulative return"
    )
    axis = (returns * 100).plot(
        marker="o", figsize=(9, 3), ylabel="Cumulative return (%)", title="Cost sensitivity"
    )
    return axis.get_figure()


def format_table(frame, formats):
    display_frame = frame.copy()
    for column, style in formats.items():
        display_frame[column] = [
            "—" if pd.isna(value) else style.format(value) for value in frame[column]
        ]
    return display_frame


def plot_yearly(annual):
    return (annual[["Rotation", "Equal weight"]] * 100).plot.bar(
        figsize=(9, 3), ylabel="Return (%)", title="Returns by observed calendar year", rot=0
    )


def plot_test_nav(nav, *, title):
    dates = pd.to_datetime(nav.index)
    axis = nav.set_axis(dates).plot(figsize=(10, 4), title=title, ylabel="Test NAV (starts at 1)")
    axis.axhline(1, color="#707780", linestyle=":", linewidth=1)
    return axis
