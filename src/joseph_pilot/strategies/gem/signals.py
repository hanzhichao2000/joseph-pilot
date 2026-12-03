from __future__ import annotations

import math
from collections.abc import Sequence
from typing import Literal

Holding = Literal["us", "international", "bonds"]
GateMode = Literal["winner_gate", "us_gate"]


def _value(value: object, name: str, period: str, *, level: bool = False) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{name} at {period}: invalid value {value!r}")  # noqa: TRY004
    try:
        number = float(value)
    except OverflowError as exc:
        raise ValueError(f"{name} at {period}: invalid value {value!r}") from exc
    if not math.isfinite(number) or (number <= 0 if level else number < -1):
        raise ValueError(f"{name} at {period}: invalid value {value!r}")
    return number


def compound_returns(observations: Sequence[tuple[str, float]], *, input_name: str) -> float:
    if len(observations) != 12:
        raise ValueError(f"{input_name}: expected 12 monthly returns, got {len(observations)}")
    growth = 1.0
    for period, value in observations:
        growth *= 1 + _value(value, input_name, period)
        if not math.isfinite(growth):
            raise ValueError(f"{input_name} at {period}: compounded return is non-finite")
    return growth - 1


def compound_levels(observations: Sequence[tuple[str, float]], *, input_name: str) -> float:
    if len(observations) != 13:
        raise ValueError(f"{input_name}: expected 13 month-end levels, got {len(observations)}")
    levels = [_value(value, input_name, period, level=True) for period, value in observations]
    result = levels[-1] / levels[0] - 1
    if not math.isfinite(result):
        raise ValueError(f"{input_name} at {observations[-1][0]}: compounded return is non-finite")
    return result


def select_holding(
    us: float,
    international: float,
    hurdle: float,
    *,
    mode: GateMode,
    period: str,
) -> Holding:
    if mode not in ("winner_gate", "us_gate"):
        raise ValueError(f"mode at {period}: invalid gate mode {mode!r}")
    us = _value(us, "us", period)
    international = _value(international, "international", period)
    hurdle = _value(hurdle, "hurdle", period)
    winner: Holding = "us" if us >= international else "international"
    gated = max(us, international) if mode == "winner_gate" else us
    return winner if gated > hurdle else "bonds"
