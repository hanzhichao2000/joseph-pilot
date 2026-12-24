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
    This independent check breaks main ties by expiry, then symbol. An absent far remains missing.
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
        main = eligible.sort_values(
            ["open_interest", "expiry", "contract"], ascending=[False, True, True]
        ).iloc[0]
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

    ``price_ok`` excludes present but invalid main or far prices within the
    current row and preceding maximum-window rows; absent bars remain warm-up NaNs.
    ``has_infinite_factor`` distinguishes overflow from ordinary warm-up NaNs;
    infinite factors are replaced with NaN after calculating the flags.
    """
    prices = bars.copy()
    prices["close"] = pd.to_numeric(prices["close"]).astype(float)
    prices["present"] = True
    prices["date"] = pd.to_datetime(prices["date"])
    result = pairs.copy()
    result["date"] = pd.to_datetime(result["date"])
    result = result.merge(
        prices.rename(
            columns={"contract": "main", "close": "main_close", "present": "main_present"}
        ),
        on=["date", "main"],
        how="left",
        validate="many_to_one",
    )
    result = result.merge(
        prices.rename(columns={"contract": "far", "close": "far_close", "present": "far_present"}),
        on=["date", "far"],
        how="left",
        validate="many_to_one",
    )
    result = result.sort_values(["variety", "date"], kind="stable")
    bad = pd.Series(False, index=result.index)
    for leg in ("main", "far"):
        close = result[f"{leg}_close"].astype(float)
        invalid = ~np.isfinite(close) | (close <= 0)
        bad |= invalid & result[f"{leg}_present"].fillna(False).astype(bool)
        result[f"{leg}_close"] = close.mask(invalid)
    window = max(long_window, short_window, skew_window) + 1
    result["price_ok"] = ~bad.groupby(result.variety, sort=False).transform(
        lambda values: values.rolling(window, min_periods=1).max().astype(bool)
    ).astype(bool)
    groups = result.groupby("variety", sort=False).main_close
    result["long_mom"] = result.main_close / groups.shift(long_window) - 1
    result["short_mom"] = result.main_close / groups.shift(short_window) - 1
    result["carry"] = result.main_close / result.far_close - 1
    returns = groups.pct_change(fill_method=None)
    result["skew"] = -returns.groupby(result.variety, sort=False).transform(
        lambda values: values.rolling(skew_window).skew()
    )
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
    duplicates = frame.index[frame.index.notna() & frame.index.duplicated(keep=False)]
    if len(duplicates):
        raise ValueError(f"Duplicate contract: {duplicates.unique().tolist()}")
    if "variety" in frame:
        duplicates = frame.loc[
            frame.variety.notna() & frame.variety.duplicated(keep=False), "variety"
        ]
        if not duplicates.empty:
            raise ValueError(f"Duplicate variety: {duplicates.unique().tolist()}")
    valid = frame[FACTORS].replace([np.inf, -np.inf], np.nan).dropna().sort_index()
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
    incomplete = frame[FACTORS].isna().any(axis=1)
    nonfinite = (
        frame.has_infinite_factor
        | np.isinf(frame[FACTORS].astype(float)).any(axis=1)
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
    candidate = frame.set_index("contract").copy()
    candidate.loc[reasons.notna().to_numpy(), FACTORS] = np.nan
    candidate["skew"] = -candidate["skew"]
    try:
        selection = basket(candidate, k)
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
