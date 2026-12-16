"""Independent checks for a single-position, next-close rotation ledger."""

import numpy as np
import pandas as pd
from sample import CAPITAL


def performance(ledger):
    """Check calendar CAGR, 252-session sample risk and zero-rate ratios."""
    nav = ledger.nav
    previous = nav.shift(fill_value=CAPITAL)
    returns = nav / previous - 1
    span = (nav.index[-1] - nav.index[0]).days + 1
    cagr = (nav.iloc[-1] / CAPITAL) ** (365.2425 / span) - 1
    worst = (nav / nav.cummax().clip(lower=CAPITAL) - 1).min()
    vol = returns.std() * np.sqrt(252)
    if vol < 1e-12:
        vol = 0.0
    manual = {
        "total": nav.iloc[-1] / CAPITAL - 1,
        "cagr": cagr,
        "max_drawdown": worst,
        "vol": vol,
        "sharpe": returns.mean() * 252 / vol if vol > 0 else np.nan,
        "calmar": cagr / -worst if worst < 0 else np.nan,
    }
    annual = (1 + returns).groupby(nav.index.year).prod() - 1
    manual.update({f"return {year}": value for year, value in annual.items()})
    return manual


def compare_metrics(ledger, result):
    nav = ledger.nav
    previous = nav.shift(fill_value=CAPITAL)
    manual = performance(ledger)
    other = {name: result.metrics.at[0, name] for name in manual if not name.startswith("return ")}
    other.update({f"return {row.year}": row.total for row in result.annual.itertuples()})
    table = pd.DataFrame({"independent": manual, "comparison": other, "source": "Copilot"})

    # All buys start a new holding. Infer its value from closing equity, then
    # recover gross proceeds from cash movements, including both side costs.
    bought = (nav - ledger.cash - ledger.receivable).where(ledger.bought > 0, 0)
    delta = ledger.cash - ledger.cash.shift(fill_value=CAPITAL)
    sold = delta + bought + ledger.fee + ledger.slippage - ledger.dividend
    gross = (ledger.sale + ledger.purchase) / previous
    recovered = (sold + bought) / previous
    np.testing.assert_allclose(gross, recovered, atol=1e-10, rtol=0, equal_nan=False)
    table.loc["gross turnover"] = [gross.sum(), recovered.sum(), "cash & holdings"]
    table["difference"] = table.independent - table.comparison
    np.testing.assert_allclose(table.independent, table.comparison, atol=1e-10, rtol=0)
    return table
