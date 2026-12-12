"""Plot diagnostic strategy and benchmark results."""

from typing import Any

import pandas as pd


def plot_diagnostics(comparison: pd.DataFrame) -> tuple[Any, Any]:
    import matplotlib.pyplot as plt

    fig, axes = plt.subplots(2, 1, figsize=(9, 7))
    comparison[["strategy", "benchmark"]].plot(
        ax=axes[0], title="Diagnostic NAV: strategy and SPY benchmark"
    )
    values = comparison["strategy"]
    (values / values.cummax() - 1).plot(ax=axes[1], title="Strategy drawdown")
    fig.tight_layout()
    return fig, axes
