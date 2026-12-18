"""Compare in trading order so a later mismatch cannot hide an earlier one."""

import numpy as np
import pandas as pd


def compare(left, right, tolerance=1e-7):
    if not left.index.equals(right.index) or set(left) != set(right):
        raise ValueError("Align dates, instrument mapping and fields before comparing.")
    errors = {}
    for key in left:
        a, b = left[key], right[key]
        if pd.api.types.is_float_dtype(a):
            errors[key] = ~np.isclose(a, b, atol=tolerance, rtol=0)
        else:
            errors[key] = ~(a.eq(b) | (a.isna() & b.isna()))
    differences = pd.DataFrame(errors, index=left.index)
    if differences.any().any():
        i, j = np.argwhere(differences.to_numpy())[0]
        key = left.columns[j]
        cause = (
            "Check data and prior signal before fills."
            if key in ("total", "close", "target", "signal")
            else "Check splits, income, quantities and fees before marking NAV."
        )
        impact = (
            f" Final NAV gap {right.nav.iloc[-1] - left.nav.iloc[-1]:.8f}." if "nav" in left else ""
        )
        raise ValueError(
            f"First difference {left.index[i]} {key}: "
            f"{left.iloc[i, j]} vs {right[key].iloc[i]}. {cause}{impact}"
        )
    print(len(left), "rows agree within", tolerance, "· no first difference")
    return differences.groupby(level=0).sum()
