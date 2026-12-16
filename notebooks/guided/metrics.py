"""Independent checks for a single-position, next-close rotation ledger."""

import numpy as np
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
