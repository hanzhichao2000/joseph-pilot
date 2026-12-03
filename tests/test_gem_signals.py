import math

import pytest

from joseph_pilot.strategies.gem.signals import (
    compound_levels,
    compound_returns,
    select_holding,
)


def test_twelve_returns_and_thirteen_levels_agree():
    returns = [(f"2024-{month:02d}", 0.01) for month in range(1, 13)]
    levels = [("2023-12", 100.0)] + [
        (f"2024-{month:02d}", 100.0 * 1.01**month) for month in range(1, 13)
    ]
    assert compound_returns(returns, input_name="US") == pytest.approx(
        0.1268250301319698, rel=0, abs=1e-12
    )
    assert compound_levels(levels, input_name="US") == pytest.approx(
        compound_returns(returns, input_name="US"), rel=0, abs=1e-12
    )


@pytest.mark.parametrize(
    ("us", "international", "hurdle", "mode", "expected"),
    [
        (0.03, 0.10, 0.04, "winner_gate", "international"),
        (0.03, 0.10, 0.04, "us_gate", "bonds"),
        (0.10, 0.03, 0.04, "winner_gate", "us"),
        (0.10, 0.03, 0.04, "us_gate", "us"),
        (0.10, 0.10, 0.04, "winner_gate", "us"),
        (0.10, 0.10, 0.04, "us_gate", "us"),
        (0.03, 0.02, 0.04, "winner_gate", "bonds"),
        (0.03, 0.02, 0.04, "us_gate", "bonds"),
        (0.04, 0.02, 0.04, "winner_gate", "bonds"),
        (0.04, 0.10, 0.04, "us_gate", "bonds"),
    ],
)
def test_gate_selection(us, international, hurdle, mode, expected):
    assert select_holding(us, international, hurdle, mode=mode, period="2024-12") == expected


def test_mode_is_required_and_invalid_mode_rejected():
    with pytest.raises(TypeError):
        select_holding(0.03, 0.10, 0.04, period="2024-12")
    with pytest.raises(ValueError, match="mode"):
        select_holding(0.03, 0.10, 0.04, mode="other", period="2024-12")


@pytest.mark.parametrize("bad", [math.nan, math.inf, -math.inf, "bad", None, -1.01])
def test_invalid_return_names_input_and_period(bad):
    observations = [(f"2024-{month:02d}", 0.01) for month in range(1, 13)]
    observations[4] = ("2024-05", bad)
    with pytest.raises(ValueError, match="US.*2024-05"):
        compound_returns(observations, input_name="US")


@pytest.mark.parametrize("bad", [math.nan, math.inf, -math.inf, "bad", None, 0, -1])
def test_invalid_level_names_input_and_period(bad):
    observations = [(f"2024-{month:02d}", 100.0) for month in range(1, 13)]
    observations.insert(0, ("2023-12", 100.0))
    observations[4] = ("2024-04", bad)
    with pytest.raises(ValueError, match="international.*2024-04"):
        compound_levels(observations, input_name="international")


@pytest.mark.parametrize("name", ["us", "international", "hurdle"])
@pytest.mark.parametrize("bad", [math.nan, math.inf, -math.inf, "bad", None, -1.01])
def test_invalid_signal_names_input_and_period(name, bad):
    values = {"us": 0.03, "international": 0.10, "hurdle": 0.04}
    values[name] = bad
    with pytest.raises(ValueError, match=f"{name}.*2024-12"):
        select_holding(**values, mode="winner_gate", period="2024-12")


@pytest.mark.parametrize(("function", "count"), [(compound_returns, 11), (compound_levels, 12)])
def test_incorrect_observation_count_names_input(function, count):
    with pytest.raises(ValueError, match="US"):
        function([(str(i), 1.0) for i in range(count)], input_name="US")


def test_total_loss_return_is_valid():
    assert (
        compound_returns([(str(i), -1.0 if i == 5 else 0.0) for i in range(12)], input_name="US")
        == -1.0
    )
    assert select_holding(-1.0, -1.0, -1.0, mode="winner_gate", period="2024-12") == "bonds"


def test_compounded_overflow_fails_closed():
    with pytest.raises(ValueError, match="US"):
        compound_returns([(str(i), 1e308) for i in range(12)], input_name="US")
    with pytest.raises(ValueError, match="US"):
        compound_levels(
            [("initial", 1e-308)] + [(str(i), 1e308) for i in range(12)], input_name="US"
        )
