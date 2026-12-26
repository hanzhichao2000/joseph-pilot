import importlib.util
from pathlib import Path

import pandas as pd
import pytest
from pandas.testing import assert_frame_equal

PATH = Path(__file__).parents[2] / "notebooks/commodity-multifactor/china/factors.py"
WEEKLY_PATH = (
    Path(__file__).parents[2] / "src/joseph_pilot/strategies/commodity_multifactor/__init__.py"
)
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


@pytest.mark.parametrize(
    ("days_a", "days_b", "oi_a", "expected"),
    [(14, 15, 200, "2303"), (45, 35, 100, "2303"), (35, 35, 100, "2206")],
)
def test_near_contract_matches_dal(monkeypatch, days_a, days_b, oi_a, expected):
    from datetime import timedelta

    from joseph_dal.futures_universe import FuturesUniverseFilter
    from joseph_dal.ranked_futures import far_leg

    from joseph_pilot.strategies.commodity_multifactor import EXPIRY_CUTOFF_DAYS

    monkeypatch.syspath_prepend(str(PATH.parent))
    from checks import inputs
    from commodity_sample import DECISION, contract_day_rows

    frame = contract_day_rows()
    pair = frame[(frame.day == DECISION) & (frame["product"] == "SHFE.rb")].copy()
    pair["maturity_date"] = [DECISION + timedelta(days=d) for d in (days_a, days_b)]
    pair["open_interest"] = [oi_a, 100]
    data = inputs(pair)
    source = data["window_inputs"]
    window = FuturesUniverseFilter().ranked_window(
        [DECISION],
        "SHFE.rb%1",
        rule="ratio",
        contract_day_rows=source["contract_day_rows"],
        contract_catalog_rows=source["contract_catalog_rows"],
        cutoffs=source["cutoffs"]["SHFE.rb"],
        open_interest_min_days=EXPIRY_CUTOFF_DAYS,
    )
    listed = pair.rename(
        columns={
            "day": "date",
            "product": "variety",
            "symbol": "contract",
            "maturity_date": "expiry",
        }
    )
    reference = module.pair_contracts(listed).iloc[0]
    assert reference.main == window.physical_bar.symbol == "SHFE.rb" + expected
    assert pd.isna(reference.far) and reference.reason == "far month missing"
    assert (
        far_leg(window.window.decisions[-1], target_days=365, tolerance_days=90, min_gap_days=60)
        is None
    )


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


@pytest.fixture
def basket_snapshot():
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
    return frame


def test_basket_selection_missing_and_shuffle(basket_snapshot):
    frame = basket_snapshot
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


def test_basket_excludes_infinite_factor(basket_snapshot):
    frame = basket_snapshot.copy()
    frame.loc["CZCE.MA2505", "carry"] = float("inf")
    result = module.basket(frame, 5)
    assert "CZCE.MA2505" not in result.index
    assert (result.side == "LONG").sum() == (result.side == "SHORT").sum() == 5


def test_basket_rejects_duplicate_variety(basket_snapshot):
    frame = basket_snapshot.copy()
    frame["variety"] = frame.index.str.split(".").str[-1].str.rstrip("0123456789")
    frame.loc["SHFE.cu2506"] = frame.loc["SHFE.cu2505"]
    with pytest.raises(ValueError, match="variety"):
        module.basket(frame, 5)


def test_saved_commodity_sequence():
    import base64

    import nbformat

    notebooks = sorted(PATH.parent.glob("0*.ipynb"))
    assert [p.name[:2] for p in notebooks] == ["01", "02", "03", "04", "05"]
    for path in notebooks:
        book = nbformat.read(path, as_version=4)
        nbformat.validate(book)
        assert len(book.cells) == 5 and "synthetic" in book.cells[0].source.lower()
        code = [cell for cell in book.cells if cell.cell_type == "code"]
        assert [cell.execution_count for cell in code] == [1, 2, 3]
        assert all(cell.outputs for cell in code)
        outputs = [out for cell in code for out in cell.outputs]
        assert not any(out.output_type == "error" for out in outputs)
        assert any("text/html" in out.get("data", {}) for out in outputs)
        text = path.read_text()
        assert all(key not in text for key in ("/tmp/", "joseph-batch-", "revision_id"))
    assert "batch.run(" in code[0].source
    assert "Matched pandas" in code[-1].outputs[-1].text
    images = [o.data["image/png"] for o in outputs if "image/png" in o.get("data", {})]
    assert len(images) == 1 and base64.b64decode(images[0]).startswith(b"\x89PNG\r\n\x1a\n")


def test_sample_emits_native_contract_rows(monkeypatch):
    monkeypatch.syspath_prepend(str(PATH.parent))
    from commodity_sample import catalog_rows, contract_day_rows

    frame = contract_day_rows()
    catalog = catalog_rows()
    assert len(frame) == len(catalog) == 254 * 12 * 2
    assert {"listing_date", "maturity_date", "known_at", "source_digest"} <= set(frame)
    assert set(catalog) == {"symbol", "product", "day", "listing_date", "maturity_date", "known_at"}
    assert frame.iloc[0].symbol == "SHFE.rb2206"
    assert frame.iloc[0].known_at.hour == 17
    assert len(frame.iloc[0].source_digest) == 64


def test_native_revisions_publish_physical_contract_cells(monkeypatch, tmp_path):
    from datetime import UTC, date, datetime

    from joseph_api import RevisionRecord
    from joseph_dal.coverage import CoverageCell
    from joseph_dal.verify import admit_revision

    from joseph_pilot_commodity_demo import DAL_PROVIDERS, prepare

    monkeypatch.syspath_prepend(str(PATH.parent))
    from commodity_sample import bars

    prepare(tmp_path, bars(), PATH.parent / "batch.yaml")
    provider = DAL_PROVIDERS["synthetic_contract_day"]
    root = tmp_path / "revisions" / "synthetic_contract_day"
    record = RevisionRecord.model_validate_json((root / "receipt.json").read_text())
    revision = admit_revision(root, (root / "receipt.json").read_text(), record)
    cells = provider.coverage(revision).cells
    assert any(cell.symbol == "SHFE.rb2206" for cell in cells)
    assert all(cell.symbol[-4:] in {"2206", "2303"} for cell in cells)
    assert provider.schema == "pilot-synthetic-contract-day-1"
    day = date(2022, 3, 4)
    cell = CoverageCell("future-bar", day, "SHFE.rb2206")
    events = list(provider.iter_events_scoped(revision, "future-bar", cells={cell}))
    assert len(events) == 1
    actual_cell, timestamp, row = events[0]
    assert actual_cell == cell and timestamp == datetime(2022, 3, 4, 9, tzinfo=UTC)
    expected = bars().query("day == @day and symbol == 'SHFE.rb2206'").iloc[0]
    assert row["close"] == expected.close and row["source_digest"] == expected.source_digest
    assert {
        "symbol",
        "product",
        "day",
        "open",
        "high",
        "low",
        "close",
        "volume",
        "open_interest",
        "amount",
        "settle",
        "multiplier",
        "listing_date",
        "maturity_date",
        "margin_rate",
        "known_at",
        "source_digest",
    } <= row.keys()

    catalog = DAL_PROVIDERS["synthetic_contract_catalog"]
    root = tmp_path / "revisions" / "synthetic_contract_catalog"
    receipt = (root / "receipt.json").read_text()
    record = RevisionRecord.model_validate_json(receipt)
    revision = admit_revision(root, receipt, record)
    assert catalog.schema == "pilot-synthetic-contract-catalog-1"
    cell = CoverageCell("future-contract-catalog", day, "SHFE.rb")
    assert cell in catalog.coverage(revision).cells
    events = list(catalog.iter_events_scoped(revision, "future-contract-catalog", cells={cell}))
    assert {row["symbol"] for _, _, row in events} == {"SHFE.rb2206", "SHFE.rb2303"}
    assert all(ts == datetime(2022, 3, 4, 9, tzinfo=UTC) for _, ts, _ in events)
    assert all(
        {"symbol", "product", "day", "listing_date", "maturity_date", "known_at"} <= row.keys()
        for _, _, row in events
    )

    from joseph_dal.republication import validate_authority

    authority_root = tmp_path / "revisions" / "synthetic_authority"
    authority_receipt = (authority_root / "receipt.json").read_text()
    authority_record = RevisionRecord.model_validate_json(authority_receipt)
    authority_rev = admit_revision(authority_root, authority_receipt, authority_record)
    bar_root = tmp_path / "revisions" / "synthetic_contract_day"
    bar_receipt = (bar_root / "receipt.json").read_text()
    bar_rev = admit_revision(bar_root, bar_receipt, RevisionRecord.model_validate_json(bar_receipt))
    catalog_rev = admit_revision(
        tmp_path / "revisions" / "synthetic_contract_catalog", receipt, record
    )
    validate_authority(authority_rev, [bar_rev, catalog_rev], path="lineage.json")


def test_hand_calculation_excludes_execution_day(monkeypatch):
    monkeypatch.syspath_prepend(str(PATH.parent))
    import commodity_reference as reference
    from commodity_sample import CAPITAL, EXECUTION, bars

    frame = bars()
    values = reference.factors(frame)
    weights = reference.targets(values).weight
    legs = reference.settle(frame, weights)
    assert len(values) == 12 and len(legs) == 10
    assert (weights > 0).sum() == (weights < 0).sum() == 5
    assert CAPITAL + legs.pnl.sum() == pytest.approx(999785)
    assert legs.margin.sum() == pytest.approx(93444.11)
    frame.loc[frame.day == EXECUTION, "close"] *= 2
    assert_frame_equal(values, reference.factors(frame))


def test_native_windows_match_pandas_contracts(monkeypatch):
    monkeypatch.syspath_prepend(str(PATH.parent))
    import checks
    from commodity_sample import DECISION, PRODUCTS, bars

    frame = bars()
    evidence = checks.windows(checks.inputs(frame))
    import commodity_reference as reference

    near, far = reference.fixture_pairs(frame)
    assert len(evidence) == len(PRODUCTS) == 12
    for product in PRODUCTS:
        window, leg = evidence[product + "%1"]
        expected = near[near["product"] == product].sort_values("day")
        other = far[(far["product"] == product) & (far.day == DECISION)].iloc[0]
        assert window.physical_bar.symbol == expected.iloc[-1].symbol
        assert [row[3] for row in window.window.values] == expected.close.tolist()
        assert leg.symbol == other.symbol
        assert leg.close == other.close


def test_commodity_research_matches_hand_calculation(monkeypatch):
    pytest.importorskip("joseph_alpha")
    from joseph_pilot.strategies.commodity_multifactor import research_selection

    monkeypatch.syspath_prepend(str(PATH.parent))
    import checks
    from commodity_sample import bars

    frame = bars()
    inputs = checks.inputs(frame)
    checks.compare_history(frame, checks.windows(inputs))
    weights, evidence, excluded = research_selection(**inputs)
    assert not excluded
    checks.compare_weights(frame, evidence, weights)


def test_basket_rejects_duplicate_contract():
    frame = pd.DataFrame(1.0, index=["same", "same"], columns=module.FACTORS)
    with pytest.raises(ValueError, match="contract"):
        module.basket(frame, 1)


def test_historical_bad_price_excluded():
    dates = pd.date_range("2023-01-01", periods=270)
    pairs = pd.DataFrame(
        [(d, "v", "m", "f", None) for d in dates],
        columns=["date", "variety", "main", "far", "reason"],
    )
    bars = pd.DataFrame(
        [
            (d, c, (-1.0 if c == "m" and i == 39 else 100 + i * 0.1))
            for i, d in enumerate(dates)
            for c in ("m", "f")
        ],
        columns=["date", "contract", "close"],
    )
    factors = module.compute_factors(bars, pairs)
    assert not factors.iloc[-1].price_ok
    assert pd.isna(factors.iloc[-1].long_mom)
    with pytest.raises(ValueError) as error:
        module.select_date(factors, dates[-1], 1)
    assert error.value.exclusions.reason.tolist() == ["invalid price"]


def test_empty_and_mainless_inputs_exclude_cleanly():
    bars = pd.DataFrame(columns=["date", "contract", "close"])
    pairs = pd.DataFrame(columns=["date", "variety", "main", "far", "reason"])
    empty = module.compute_factors(bars, pairs)
    assert empty.empty and set(module.FACTORS).issubset(empty.columns)
    assert empty.price_ok.dtype == bool
    pairs = pd.DataFrame(
        [(pd.Timestamp("2024-01-01"), v, None, None, "no eligible main") for v in ("a", "b")],
        columns=pairs.columns,
    )
    result = module.compute_factors(bars, pairs)
    assert result[module.FACTORS].isna().all().all()
    with pytest.raises(ValueError) as error:
        module.select_date(result, "2024-01-01", 1)
    assert error.value.exclusions.reason.tolist() == ["no eligible main"] * 2


def test_weekly_selection_stops_before_unverified_history():
    from datetime import UTC, date, datetime

    case = importlib.util.spec_from_file_location("weekly_selection", WEEKLY_PATH)
    weekly = importlib.util.module_from_spec(case)
    case.loader.exec_module(weekly)
    cutoff = datetime(2024, 4, 3, 8, tzinfo=UTC)
    with pytest.raises(ValueError, match="offset-aware"):
        weekly.decision_window([], cutoff.replace(tzinfo=None))
    with pytest.raises(ValueError, match="following calendar"):
        weekly.decision_window([cutoff.date()], cutoff)
    with pytest.raises(ValueError, match="last of the week"):
        weekly.decision_window([date(2024, 4, 2), cutoff.date()], cutoff.replace(day=2))
    with pytest.raises(ValueError, match="253 sessions"):
        weekly.decision_window([cutoff.date(), date(2024, 4, 8)], cutoff)


def test_weekly_selection_requires_explicit_complete_candidate_scope(monkeypatch):
    case = importlib.util.spec_from_file_location("weekly_selection", WEEKLY_PATH)
    weekly = importlib.util.module_from_spec(case)
    case.loader.exec_module(weekly)
    monkeypatch.setattr(weekly, "decision_window", lambda calendar, as_of: ())
    candidates = tuple(f"product-{i}" for i in range(10))
    common = {"calendar": (), "as_of": None, "contract_products": {}}
    with pytest.raises(ValueError, match="ten distinct"):
        weekly.weekly_selection(**common, markets={}, products=candidates[:9])
    with pytest.raises(ValueError, match="ten distinct"):
        weekly.weekly_selection(**common, markets={}, products=candidates + candidates[:1])
    with pytest.raises(ValueError, match="exactly the declared"):
        weekly.weekly_selection(**common, markets={}, products=candidates)
    with pytest.raises(ValueError, match="exactly matching"):
        weekly.research_selection(**common, markets={}, products=candidates)


def test_research_selection_with_no_market_history_excludes_all(monkeypatch):
    from datetime import UTC, date, datetime

    pytest.importorskip("joseph_alpha.multifactor")
    pytest.importorskip("joseph_dal.ranked_futures")
    case = importlib.util.spec_from_file_location("weekly_selection", WEEKLY_PATH)
    weekly = importlib.util.module_from_spec(case)
    case.loader.exec_module(weekly)
    monkeypatch.setattr(weekly, "decision_window", lambda calendar, as_of: (date(2022, 3, 4),))
    markets = {product: {} for product in weekly.PRODUCTS}
    targets, evidence, excluded = weekly.research_selection(
        calendar=(),
        as_of=datetime(2022, 3, 4, tzinfo=UTC),
        markets=markets,
        contract_products={},
        products=weekly.PRODUCTS,
    )
    assert targets == evidence == {}
    assert excluded == dict.fromkeys(weekly.PRODUCTS, "warmup")


def test_research_host_declares_native_demands_and_gates_midweek():
    from datetime import date, datetime
    from zoneinfo import ZoneInfo

    from joseph_pilot.strategies.commodity_multifactor import PRODUCTS
    from joseph_pilot.strategies.commodity_multifactor.host import CommodityResearch

    strategy = CommodityResearch(list(PRODUCTS))
    days = [date(2022, 3, 1), date(2022, 3, 2), date(2022, 3, 4), date(2022, 3, 7)]
    strategy.plan(days, [])
    demands = strategy.demands(days[0], days[-1])
    assert {cell.capability_id for cell in demands} == {"future-bar", "future-contract-catalog"}
    assert all(cell.symbol in PRODUCTS for cell in demands)
    assert strategy.clock == "future-bar"
    assert strategy.decision_timing == "next_close"
    assert strategy.planning == "calendar"
    assert not hasattr(strategy, "bind_research_inputs")
    assert not hasattr(strategy, "bind_daily_inputs")

    class View:
        verified_clock = "future-bar"

    assert (
        strategy.publish(
            datetime(2022, 3, 1, 17, tzinfo=ZoneInfo("Asia/Shanghai")), View(), strategy_id="x"
        )
        is None
    )


def test_research_host_skips_final_session_without_next():
    from datetime import date, datetime
    from zoneinfo import ZoneInfo

    from joseph_pilot.strategies.commodity_multifactor import PRODUCTS
    from joseph_pilot.strategies.commodity_multifactor.host import CommodityResearch

    strategy = CommodityResearch(list(PRODUCTS))
    strategy.plan([date(2022, 3, 4), date(2022, 3, 7)], [date(2022, 3, 3)])

    class View:
        verified_clock = "future-bar"

    assert (
        strategy.publish(
            datetime(2022, 3, 7, 17, tzinfo=ZoneInfo("Asia/Shanghai")), View(), strategy_id="x"
        )
        is None
    )


def test_research_host_uses_shared_ranked_windows_without_direct_builder(monkeypatch):
    from datetime import datetime
    from zoneinfo import ZoneInfo

    from joseph_dal.futures_universe import FuturesUniverseFilter

    from joseph_pilot.strategies.commodity_multifactor import PRODUCTS, host

    monkeypatch.syspath_prepend(str(PATH.parent))
    from commodity_sample import bars, catalog_rows

    frame = bars()
    days = sorted(frame.day.unique())
    strategy = host.CommodityResearch(list(PRODUCTS))
    strategy.plan(days[252:], days[:252])

    class View:
        verified_clock = "future-bar"

        def rows(self, capability):
            return {
                "future-bar": frame.to_dict("records"),
                "future-contract-catalog": catalog_rows().to_dict("records"),
            }[capability]

    calls = []
    original = FuturesUniverseFilter.ranked_window

    def ranked(self, sessions, selector, **kwargs):
        calls.append((tuple(sessions), selector, kwargs))
        return original(self, sessions, selector, **kwargs)

    monkeypatch.setattr(FuturesUniverseFilter, "ranked_window", ranked)
    now = datetime(2022, 3, 4, 17, tzinfo=ZoneInfo("Asia/Shanghai"))
    view = View()
    snapshot = strategy.publish(now, view, strategy_id="x")
    details = strategy.selection_evidence(now, view)
    assert len(snapshot.intents) == 10
    assert all(item["open_interest_min_days"] == 14 for item in details.values())
    assert len(calls) == len(PRODUCTS) == len(details)
    assert {selector for _, selector, _ in calls} == {product + "%1" for product in PRODUCTS}
    assert all(
        kwargs["rule"] == "ratio" and kwargs["open_interest_min_days"] == 14
        for _, _, kwargs in calls
    )
    assert all(call[2]["contract_day_rows"] for call in calls)
    assert all(call[2]["contract_catalog_rows"] for call in calls)
    assert all(call[2]["cutoffs"] for call in calls)


def test_research_host_excludes_untraded_far_leg(monkeypatch):
    import hashlib
    import json
    from datetime import date, datetime
    from zoneinfo import ZoneInfo

    import joseph_dal.ranked_futures as ranked

    from joseph_pilot.strategies.commodity_multifactor import PRODUCTS
    from joseph_pilot.strategies.commodity_multifactor.host import CommodityResearch

    monkeypatch.syspath_prepend(str(PATH.parent))
    from commodity_sample import DECISION, bars, catalog_rows

    frame = bars()
    catalog = catalog_rows()
    runner = frame[frame.symbol == "SHFE.rb2303"].copy()
    runner["symbol"] = "SHFE.rb2304"
    runner["maturity_date"] = date(2023, 4, 15)
    runner["source_digest"] = runner.drop(columns="source_digest").apply(
        lambda row: hashlib.sha256(
            json.dumps(row.to_dict(), sort_keys=True, default=str).encode()
        ).hexdigest(),
        axis=1,
    )
    frame = pd.concat([frame, runner], ignore_index=True)
    catalog = pd.concat([catalog, runner[catalog.columns]], ignore_index=True)
    frame.loc[(frame.day == DECISION) & (frame.symbol == "SHFE.rb2303"), "volume"] = 0
    assert (
        frame.loc[(frame.day == DECISION) & (frame.symbol == "SHFE.rb2304"), "volume"].iloc[0] > 0
    )
    days = sorted(frame.day.unique())
    strategy = CommodityResearch(list(PRODUCTS), far_rule="strict")
    strategy.plan(days[252:], days[:252])
    selected = {}
    original_far_leg = ranked.far_leg

    def record_far_leg(near, **kwargs):
        far = original_far_leg(near, **kwargs)
        selected[near.product] = far.symbol if far else None
        return far

    monkeypatch.setattr(ranked, "far_leg", record_far_leg)

    class View:
        verified_clock = "future-bar"

        def rows(self, capability):
            return {
                "future-bar": frame.to_dict("records"),
                "future-contract-catalog": catalog.to_dict("records"),
            }[capability]

    now = datetime(2022, 3, 4, 17, tzinfo=ZoneInfo("Asia/Shanghai"))
    view = View()
    strategy.publish(now, view, strategy_id="decision")
    assert strategy.exclusions["SHFE.rb"] == "untraded_overlap"
    assert "SHFE.rb%1" not in strategy.selection_evidence(now, view)

    from joseph_pilot.strategies.commodity_multifactor import host

    actual_snapshot = host.research_snapshot
    liquid_evidence = {}

    def record_snapshot(**kwargs):
        result = actual_snapshot(**kwargs)
        liquid_evidence.update(result[1])
        return result

    monkeypatch.setattr(host, "research_snapshot", record_snapshot)
    liquid = CommodityResearch(list(PRODUCTS), far_rule="liquid")
    liquid.plan(days[252:], days[:252])
    liquid.publish(now, view, strategy_id="liquid-decision")
    assert "SHFE.rb" not in liquid.exclusions
    assert liquid_evidence["SHFE.rb%1"][1].symbol == "SHFE.rb2304"

    frame = frame[frame.symbol != "SHFE.rb2303"]
    catalog = catalog[catalog.symbol != "SHFE.rb2303"]
    strategy = CommodityResearch(list(PRODUCTS), far_rule="strict")
    strategy.plan(days[252:], days[:252])
    view = View()
    strategy.publish(now, view, strategy_id="decision")
    assert "SHFE.rb" not in strategy.exclusions
    assert "SHFE.rb%1" in strategy.selection_evidence(now, view)
    assert selected["SHFE.rb"] == "SHFE.rb2304"


def test_research_host_native_snapshot_matches_reference(monkeypatch):
    pytest.importorskip("joseph_dal.futures_universe")

    from datetime import datetime
    from zoneinfo import ZoneInfo

    from joseph_alpha.components import EqualWeight

    from joseph_pilot.strategies.commodity_multifactor import PRODUCTS
    from joseph_pilot.strategies.commodity_multifactor.host import CommodityResearch

    monkeypatch.syspath_prepend(str(PATH.parent))
    import commodity_reference as reference
    from commodity_sample import bars, catalog_rows

    frame = bars()
    days = sorted(frame.day.unique())
    strategy = CommodityResearch(list(PRODUCTS))
    strategy.plan(days[252:], days[:252])

    class View:
        verified_clock = "future-bar"

        def rows(self, capability):
            return {
                "future-bar": frame.to_dict("records"),
                "future-contract-catalog": catalog_rows().to_dict("records"),
            }[capability]

    now = datetime(2022, 3, 4, 17, tzinfo=ZoneInfo("Asia/Shanghai"))
    view = View()
    snapshot = strategy.publish(now, view, strategy_id="decision")
    details = strategy.selection_evidence(now, view)
    portfolio = EqualWeight(gross=1.0).compose(
        {"decision": snapshot}, universe=sorted(details), as_of=now
    )
    actual = {
        details[target.asset]["physical_symbol"]: target.weight for target in portfolio.targets
    }
    expected = reference.targets(reference.factors(frame))
    expected = expected[expected.weight != 0]
    assert actual == pytest.approx(expected.weight.to_dict(), abs=1e-12)
    assert len(snapshot.intents) == 10
    for intent in snapshot.intents:
        symbol = details[intent.asset]["physical_symbol"]
        assert intent.rank == list(expected.index).index(symbol) + 1
        assert intent.strength == pytest.approx(expected.loc[symbol, "score"])


def test_commodity_batch_declares_universe_symbols_without_repeated_products():
    from joseph_mini.batch_config import bind_universe_symbols, load_config, universe_filter_plugins

    from joseph_pilot.strategies.commodity_multifactor.host import CommodityResearch

    config = load_config(PATH.parent / "batch.yaml")
    assert config.trading_gateway.params["fill_timing"] == "next_close"
    assert config.universe is not None
    assert [item.symbol for item in config.universe.symbols] == [
        "CZCE.MA%1",
        "CZCE.TA%1",
        "DCE.i%1",
        "DCE.m%1",
        "DCE.p%1",
        "DCE.y%1",
        "SHFE.ag%1",
        "SHFE.al%1",
        "SHFE.au%1",
        "SHFE.cu%1",
        "SHFE.rb%1",
        "SHFE.zn%1",
    ]
    assert config.universe.filters == {"futures": {"min_days_before_expiry": 14}}
    assert universe_filter_plugins(config) == ["futures"]
    assert "products" not in config.strategies[0].params
    assert "selector" not in config.strategies[0].params
    assert config.universe.allow_duplicate_products is False
    strategy = CommodityResearch()
    bind_universe_symbols(strategy, config)
    assert strategy.products == tuple(item.symbol[:-2] for item in config.universe.symbols)
    assert strategy.primary_instrument == "CZCE.MA%1"
    assert strategy.additional_instruments == tuple(
        item.symbol for item in config.universe.symbols[1:]
    )
