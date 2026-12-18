import importlib.util
from pathlib import Path

import pandas as pd
import pytest
from pandas.testing import assert_frame_equal

PATH = Path(__file__).parents[2] / "notebooks/commodity-multifactor/china/factors.py"
spec = importlib.util.spec_from_file_location("commodity_factors", PATH)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


def test_pair_contracts_filters_and_chooses_nearest():
    date = pd.Timestamp("2024-01-01")
    listed = pd.DataFrame(
        [
            (date, "a", "early", "2024-01-15", 999),
            (date, "a", "main", "2024-02-01", 100),
            (date, "a", "other", "2024-03-01", 50),
            (date, "a", "far", "2024-12-30", 5),
            (date, "a", "farther", "2025-02-01", 4),
            (date, "b", "bmain", "2024-12-01", 100),
            (date, "b", "bfar", "2025-01-01", 1),
        ],
        columns=["date", "variety", "contract", "expiry", "open_interest"],
    )
    result = module.pair_contracts(listed).set_index("variety")
    assert result.loc["a", "main"] == "main"
    assert result.loc["a", "far"] == "far"
    assert pd.isna(result.loc["b", "far"])


def test_compute_factors_warmup_and_signs():
    dates = pd.date_range("2024-01-01", periods=5)
    pairs = pd.DataFrame(
        [(d, v, v + "m", v + "f", None) for d in dates for v in ("a", "b")],
        columns=["date", "variety", "main", "far", "reason"],
    )
    values = {
        "am": [100, 110, 121, 150, 165],
        "af": [100] * 5,
        "bm": [100, 90, 81, 70, 63],
        "bf": [100] * 5,
    }
    bars = pd.DataFrame(
        [(d, c, xs[i]) for i, d in enumerate(dates) for c, xs in values.items()],
        columns=["date", "contract", "close"],
    )
    result = module.compute_factors(bars, pairs, long_window=2, short_window=1, skew_window=3)
    first = result[result.date == dates[0]]
    assert first[["long_mom", "short_mom", "skew"]].isna().all().all()
    last = result[result.date == dates[-1]].set_index("variety")
    assert last.loc["a", "long_mom"] == pytest.approx(165 / 121 - 1)
    assert last.loc["a", "short_mom"] == pytest.approx(165 / 150 - 1)
    assert last.loc["a", "carry"] == pytest.approx(0.65)
    assert last.loc["a", "skew"] < 0
    assert last.loc["b", "long_mom"] < 0


def test_basket_selection_missing_and_shuffle():
    rows = [
        ("SHFE.cu2505", 8, 4, 3, -0.9),
        ("SHFE.al2505", 6, 3, 2, -0.4),
        ("SHFE.zn2505", 3, 2, 5, -0.5),
        ("SHFE.rb2505", -1, -3, 1, 0.3),
        ("DCE.m2505", 7, 1, 4, -0.2),
        ("DCE.i2505", -5, 0, -2, 0.8),
        ("DCE.p2505", -3, -4, -1, 0.1),
        ("DCE.y2505", 1, 6, 0, 0),
        ("CZCE.SR2505", -8, -5, -3, 1.2),
        ("CZCE.CF2505", -2, -1, -5, 0.6),
        ("CZCE.TA2505", 4, 1, 1, -0.1),
        ("CZCE.MA2505", 10, 7, None, -1),
    ]
    frame = pd.DataFrame(
        rows, columns=["symbol", "long_mom", "short_mom", "carry", "skew"]
    ).set_index("symbol")
    result = module.basket(frame, 5)
    assert result.index[result.side == "LONG"].tolist() == [
        "SHFE.cu2505",
        "SHFE.zn2505",
        "SHFE.al2505",
        "DCE.m2505",
        "CZCE.TA2505",
    ]
    assert result.index[result.side == "SHORT"].tolist() == [
        "SHFE.rb2505",
        "DCE.p2505",
        "CZCE.CF2505",
        "DCE.i2505",
        "CZCE.SR2505",
    ]
    assert "CZCE.MA2505" not in result.index
    assert_frame_equal(result, module.basket(frame.sample(frac=1, random_state=3), 5))
    thin = frame.drop(index=["SHFE.cu2505", "DCE.i2505"])
    with pytest.raises(ValueError):
        module.basket(thin, 5)
    assert (module.basket(thin, 3, min_valid=6).side == "LONG").sum() == 3


def test_select_date_excludes_missing_far():
    frame = pd.DataFrame(
        {
            "date": [pd.Timestamp("2024-01-01")] * 11,
            "contract": [f"c{i:02}" for i in range(11)],
            "variety": [f"v{i:02}" for i in range(11)],
            "far": ["f"] * 10 + [None],
            "reason": [None] * 11,
            "price_ok": [True] * 11,
            "finite_ok": [True] * 11,
            "has_infinite_factor": [False] * 11,
            "long_mom": list(range(11)),
            "short_mom": list(range(11)),
            "carry": list(range(11)),
            "skew": list(range(11)),
        }
    )
    result, exclusions = module.select_date(frame, "2024-01-01", 5)
    assert "c10" not in result.index
    assert result.index[0] == "c09"
    assert exclusions.to_dict("records") == [
        {"contract": "c10", "variety": "v10", "reason": "far month missing"}
    ]


@pytest.mark.parametrize("k,min_valid", [(0, 10), (-1, 10), (5, 9)])
def test_basket_rejects_invalid_parameters(k, min_valid):
    with pytest.raises(ValueError):
        module.basket(
            pd.DataFrame(columns=["long_mom", "short_mom", "carry", "skew"]), k, min_valid=min_valid
        )


@pytest.mark.parametrize(
    "factor,low_rank,high_rank",
    [("long_mom", 1, 10), ("short_mom", 1, 10), ("carry", 1, 10), ("skew", 10, 1)],
)
def test_factor_rank_direction(factor, low_rank, high_rank):
    frame = pd.DataFrame(0.0, index=[f"c{i}" for i in range(10)], columns=module.FACTORS)
    frame[factor] = range(10)
    ranks = module.basket(frame, 5)
    assert ranks.loc["c0", factor] == low_rank
    assert ranks.loc["c9", factor] == high_rank


def test_weekly_decision_dates_iso_year_and_unsorted_sessions():
    sessions = pd.to_datetime(["2021-01-04", "2020-12-31", "2021-01-01", "2021-01-05"])
    assert module.weekly_decision_dates(sessions).tolist() == list(
        pd.to_datetime(["2021-01-01", "2021-01-05"])
    )


def test_warmup_weekend_window():
    sessions = pd.bdate_range("2023-01-02", periods=310)
    varieties = [f"v{i:02}" for i in range(11)]
    exit_date = sessions[299]
    listed = []
    bars = []
    for i, date in enumerate(sessions):
        for j, variety in enumerate(varieties):
            main, far = f"{variety}m", f"{variety}f"
            listed.append((date, variety, main, date + pd.Timedelta(days=100), 100))
            far_expiry = date + pd.Timedelta(days=365)
            if variety == "v10" and date >= exit_date:
                far_expiry = exit_date
            listed.append((date, variety, far, far_expiry, 10))
            bars.append((date, far, 120 + j))
            bars.append((date, main, 100 + j + i * 0.1 + (i % 7) * 0.01))
    listed = pd.DataFrame(
        listed, columns=["date", "variety", "contract", "expiry", "open_interest"]
    )
    bars = pd.DataFrame(bars, columns=["date", "contract", "close"])
    factors = module.compute_factors(bars, module.pair_contracts(listed))
    assert factors.loc[factors.date < sessions[230], "long_mom"].isna().all()
    with pytest.raises(ValueError) as error:
        module.select_date(factors, sessions[229], 5)
    assert set(error.value.exclusions.reason) == {"incomplete factors"}
    assert len(error.value.exclusions) == 11
    decisions = module.weekly_decision_dates(sessions)
    friday = decisions[10]
    assert friday.weekday() == 4
    # The fill is downstream, at the next session's close.
    assert sessions[sessions.get_loc(friday) + 1].weekday() == 0
    assert exit_date in decisions
    selection, exclusions = module.select_date(factors, exit_date, 5)
    assert len(selection) == 10
    assert exclusions.to_dict("records") == [
        {"contract": "v10m", "variety": "v10", "reason": "far month missing"}
    ]


def test_pair_reasons_and_invalid_factor_exclusions():
    date = pd.Timestamp("2024-01-01")
    listed = pd.DataFrame(
        [
            (date, "no_main", "expired", date, 1),
            (date, "no_far", "only_main", date + pd.Timedelta(days=90), 1),
        ],
        columns=["date", "variety", "contract", "expiry", "open_interest"],
    )
    pairs = module.pair_contracts(listed)
    assert pairs.set_index("variety").loc["no_main", "reason"] == "no eligible main"
    assert pairs.set_index("variety").loc["no_far", "reason"] == "far month missing"
    assert pairs.set_index("variety").loc["no_far", "main"] == "only_main"
    extra = pd.DataFrame(
        [(date, v, v + "m", v + "f", None) for v in ("zero", "nan", "overflow")],
        columns=["date", "variety", "main", "far", "reason"],
    )
    bars = pd.DataFrame(
        [
            (date, "only_main", 1.0),
            (date, "zerom", 1.0),
            (date, "zerof", 0.0),
            (date, "nanm", float("nan")),
            (date, "nanf", 1.0),
            (date, "overflowm", 1e308),
            (date, "overflowf", 1e-308),
        ],
        columns=["date", "contract", "close"],
    )
    factors = module.compute_factors(bars, pd.concat([pairs, extra], ignore_index=True))
    with pytest.raises(ValueError) as error:
        module.select_date(factors, date, 1)
    reasons = error.value.exclusions.set_index("variety").reason.to_dict()
    assert reasons == {
        "no_main": "no eligible main",
        "no_far": "far month missing",
        "zero": "invalid price",
        "nan": "invalid price",
        "overflow": "non-finite factor",
    }
    overflow = factors.set_index("variety").loc["overflow"]
    assert overflow.price_ok and not overflow.finite_ok
    assert pd.isna(overflow.carry)


@pytest.mark.parametrize("column", ["variety", "contract"])
def test_select_date_rejects_duplicate_cross_section(column):
    frame = pd.DataFrame(
        {
            "date": [pd.Timestamp("2024-01-01")] * 2,
            "contract": ["a", "b"],
            "variety": ["a", "b"],
            "far": [None, None],
            "reason": [None, None],
            "price_ok": [False, False],
            "finite_ok": [False, False],
            "has_infinite_factor": [False, False],
            **{factor: [None, None] for factor in module.FACTORS},
        }
    )
    frame.loc[1, column] = frame.loc[0, column]
    with pytest.raises(ValueError, match=f"{column}.*a"):
        module.select_date(frame, "2024-01-01", 1)
