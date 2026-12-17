"""Selection rule for the guided China ETF rotation."""

from collections.abc import Mapping
from math import isfinite


def select_holding(momentum: Mapping[str, float]) -> str:
    """Choose the first highest positive score among eligible funds, or cash."""
    if not momentum or not all(isfinite(value) for value in momentum.values()):
        raise ValueError("Expected finite scores for eligible funds")
    leader = max(momentum, key=momentum.__getitem__)
    return leader if momentum[leader] > 0 else ""
