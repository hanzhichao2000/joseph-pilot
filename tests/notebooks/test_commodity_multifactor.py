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
        [(d, v, v + "m", v + "f") for d in dates for v in ("a", "b")],
        columns=["date", "variety", "main", "far"],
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
            "far": ["f"] * 10 + [None],
            "long_mom": list(range(11)),
            "short_mom": list(range(11)),
            "carry": list(range(11)),
            "skew": list(range(11)),
        }
    )
    result = module.select_date(frame, "2024-01-01", 5)
    assert "c10" not in result.index
    assert result.index[0] == "c09"


@pytest.mark.parametrize("k,min_valid", [(0, 10), (-1, 10), (5, 9)])
def test_basket_rejects_invalid_parameters(k, min_valid):
    with pytest.raises(ValueError):
        module.basket(
            pd.DataFrame(columns=["long_mom", "short_mom", "carry", "skew"]), k, min_valid=min_valid
        )
