"""Synthetic-compatible commodity factor selection, with no data-provider dependency.

``pair_contracts`` expects one row per date and listed contract, with columns
``date, variety, contract, expiry, open_interest``. ``compute_factors`` expects
``date, contract, close`` bars and pairing columns ``date, variety, main, far, reason``.
The caller supplies the required main and far bars. A stitched main series is not
roll-adjusted. Signal ranks and selected sides are not contract notional weights
or actual whole-lot sizes; those are separate downstream inputs.
"""

import numpy as np
import pandas as pd

FACTORS = ["long_mom", "short_mom", "carry", "skew"]


def pair_contracts(
    listed, *, min_near_days=15, far_target_days=365, far_tolerance_days=90, min_gap_days=60
):
    """Pair highest-OI eligible main with the far expiry nearest the target.

    The far target is measured from the observation date, a working assumption.
    Equal candidates are resolved by contract symbol. An absent far remains missing.
    """
    data = listed.copy()
    data["date"] = pd.to_datetime(data["date"])
    data["expiry"] = pd.to_datetime(data["expiry"])
    rows = []
    for (date, variety), group in data.groupby(["date", "variety"], sort=True):
        days = (group.expiry - date).dt.days
        eligible = group.loc[days >= min_near_days].dropna(subset=["open_interest"])
        if eligible.empty:
            rows.append((date, variety, None, None, "no eligible main"))
            continue
        main = eligible.sort_values(["open_interest", "contract"], ascending=[False, True]).iloc[0]
        candidates = group.loc[
            ((group.expiry - main.expiry).dt.days >= min_gap_days)
            & ((days - far_target_days).abs() <= far_tolerance_days)
        ].copy()
        candidates["distance"] = ((candidates.expiry - date).dt.days - far_target_days).abs()
        candidates = candidates.sort_values(["distance", "contract"])
        far = candidates.iloc[0].contract if not candidates.empty else None
        rows.append(
            (date, variety, main.contract, far, None if far is not None else "far month missing")
        )
    return pd.DataFrame(rows, columns=["date", "variety", "main", "far", "reason"])


def compute_factors(bars, pairs, *, long_window=230, short_window=20, skew_window=252):
    """Compute factors and price/finite flags on the stitched active-main series.

    ``has_infinite_factor`` distinguishes overflow from ordinary warm-up NaNs;
    infinite factors are replaced with NaN after calculating the flags.
    """
    prices = bars.copy()
    prices["date"] = pd.to_datetime(prices["date"])
    result = pairs.copy()
    result["date"] = pd.to_datetime(result["date"])
    result = result.merge(
        prices.rename(columns={"contract": "main", "close": "main_close"}),
        on=["date", "main"],
        how="left",
        validate="many_to_one",
    )
    result = result.merge(
        prices.rename(columns={"contract": "far", "close": "far_close"}),
        on=["date", "far"],
        how="left",
        validate="many_to_one",
    )
    result = result.sort_values(["variety", "date"], kind="stable")
    groups = result.groupby("variety", sort=False).main_close
    result["long_mom"] = result.main_close / groups.shift(long_window) - 1
    result["short_mom"] = result.main_close / groups.shift(short_window) - 1
    result["carry"] = result.main_close / result.far_close - 1
    returns = groups.pct_change(fill_method=None)
    result["skew"] = -returns.groupby(result.variety, sort=False).transform(
        lambda values: values.rolling(skew_window).skew()
    )
    price_values = result[["main_close", "far_close"]]
    result["price_ok"] = (
        price_values.notna() & np.isfinite(price_values) & (price_values > 0)
    ).all(axis=1)
    result["finite_ok"] = np.isfinite(result[FACTORS]).all(axis=1)
    result["has_infinite_factor"] = np.isinf(result[FACTORS]).any(axis=1)
    result[FACTORS] = result[FACTORS].replace([np.inf, -np.inf], np.nan)
    return result.rename(columns={"main": "contract"})[
        [
            "date",
            "variety",
            "contract",
            "far",
            "reason",
            "price_ok",
            "finite_ok",
            "has_infinite_factor",
            *FACTORS,
        ]
    ]


def basket(frame, k, *, min_valid=10):
    """Rank raw skew and other factors on their common complete cross-section."""
    if type(k) is not int or k < 1:
        raise ValueError("Choose a positive integer for each side.")
    if type(min_valid) is not int or min_valid < 2 * k:
        raise ValueError("min_valid must be an integer of at least twice the basket size.")
    valid = frame[FACTORS].dropna().sort_index()
    if len(valid) < min_valid:
        raise ValueError(f"Need {min_valid} complete products, found {len(valid)}.")
    ranks = valid.assign(skew=-valid["skew"]).rank(method="average")
    ranks["score"] = ranks.mean(axis=1)
    ranks = ranks.sort_values("score", ascending=False, kind="stable")
    ranks["side"] = ["LONG"] * k + ["FLAT"] * (len(ranks) - 2 * k) + ["SHORT"] * k
    return ranks


def select_date(factors, date, k):
    """Return selection and excluded contracts with reasons.

    Varieties and non-null contracts must be unique before exclusions, so the
    minimum pool counts unique varieties. Refusal carries ``exclusions`` on the
    ValueError. Computed reversed skew is adapted to basket's raw-skew input.
    """
    frame = factors.loc[pd.to_datetime(factors.date) == pd.Timestamp(date)].copy()
    for column in ("variety", "contract"):
        duplicates = frame.loc[frame[column].notna() & frame[column].duplicated(keep=False), column]
        if not duplicates.empty:
            raise ValueError(f"Duplicate {column}: {duplicates.unique().tolist()}")
    incomplete = frame[FACTORS].isna().any(axis=1)
    nonfinite = (
        frame.has_infinite_factor
        | np.isinf(frame[FACTORS]).any(axis=1)
        | (~frame.finite_ok & ~incomplete)
    )
    reasons = pd.Series(None, index=frame.index, dtype=object)
    reasons.loc[incomplete] = "incomplete factors"
    reasons.loc[nonfinite] = "non-finite factor"
    reasons.loc[~frame.price_ok] = "invalid price"
    reasons.loc[frame.far.isna() | frame.reason.eq("far month missing")] = "far month missing"
    reasons.loc[frame.reason.eq("no eligible main")] = "no eligible main"
    exclusions = frame.loc[reasons.notna(), ["contract", "variety"]].copy()
    exclusions["reason"] = reasons.loc[reasons.notna()]
    valid = frame.loc[reasons.isna()].set_index("contract").copy()
    valid["skew"] = -valid["skew"]
    try:
        selection = basket(valid, k)
    except ValueError as error:
        error.exclusions = exclusions.reset_index(drop=True)
        raise
    return selection, exclusions.reset_index(drop=True)


def weekly_decision_dates(sessions) -> pd.DatetimeIndex:
    """Decide at the week's last session close; fill is downstream."""
    dates = pd.DatetimeIndex(sessions).sort_values().unique()
    iso = dates.isocalendar()
    last = ~pd.MultiIndex.from_arrays([iso.year, iso.week]).duplicated(keep="last")
    return dates[last]
