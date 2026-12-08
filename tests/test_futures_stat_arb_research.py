from dataclasses import replace
from datetime import date, datetime, time, timedelta
from functools import partial

import pytest

from joseph_pilot.strategies.futures_stat_arb.research import (
    LAGS,
    ResearchRow,
    _adjusted_return,
    build_panel,
    fold_rows,
    select_universe,
    training_rows,
)
from joseph_pilot.strategies.futures_stat_arb.simulation import (
    WINDOW,
    Bar,
    Contract,
    Schedule,
    roll_at,
)


def test_long_panel_labels_boundaries_and_future_perturbation():
    dates = tuple(date(2020, 1, 1) + timedelta(days=i) for i in range(246))
    schedule = Schedule(dates, time(9), time(10, 30))
    universe = {name: [Contract(name, name, dates[0], dates[-1])] for name in "ABCDEF"}
    bars = {name: {} for name in universe}
    # Prior late = 100; early prices create six returns with median zero.
    returns = (-0.03, -0.02, -0.01, 0.01, 0.02, 0.03)
    for day_index, day in enumerate(dates):
        early, late = schedule.windows(day)
        for name, ret in zip(universe, returns, strict=True):
            for start, price in ((early, 100 * (1 + ret * (1 + day_index % 2))), (late, 100.0)):
                for minute in range(60):
                    t = start + timedelta(minutes=minute)
                    bars[name][t] = Bar(t, price, 1)
    panel = build_panel(bars, universe, schedule)
    by_key = {(row.trade_date, row.instrument): row for row in panel}
    assert by_key[(dates[239], "A")].features is None
    first = by_key[(dates[240], "A")]
    assert len(LAGS) == len(first.features) == 31
    assert first.features[0] == pytest.approx(-0.03)
    assert first.features[-1] == pytest.approx(-0.03)
    cohort = [by_key[(dates[240], name)] for name in universe]
    assert [row.label for row in cohort] == [0, 0, 0, 1, 1, 1]
    assert all(row.label_available_date == dates[241] for row in cohort)
    assert by_key[(dates[-1], "A")].label is None
    members, fit, valid = fold_rows(
        panel, universe, dates[:243], dates[243:245], validation_label_before=dates[245]
    )
    assert set(members) == set(universe)
    assert {r.trade_date for r in fit} == {dates[240], dates[241]}
    assert {r.trade_date for r in valid} == {dates[243]}
    final_members, final_fit = training_rows(panel, universe, dates[:243], label_before=dates[243])
    assert final_members == members
    assert final_fit == fit
    assert all(r.label_available_date < dates[243] for r in final_fit)
    # Evaluation-period returns and labels must not affect final fitted rows.
    altered = [
        replace(r, realized_return=999.0, label=1) if r.trade_date >= dates[243] else r
        for r in panel
    ]
    assert training_rows(altered, universe, dates[:243], label_before=dates[243]) == (members, fit)
    # Perturb only data after the chosen cutoff; the earlier feature vector is invariant.
    future = dates[243]
    start, _ = schedule.windows(future)
    for minute in range(60):
        t = start + timedelta(minutes=minute)
        bars["A"][t] = Bar(t, 333.0, 1)
    changed = build_panel(bars, universe, schedule)
    assert (
        next(r for r in changed if r.trade_date == dates[240] and r.instrument == "A").features
        == first.features
    )
    changed_members, changed_fit, _ = fold_rows(
        changed, universe, dates[:243], dates[243:245], validation_label_before=dates[245]
    )
    assert changed_members == members
    assert changed_fit == fit


def test_equal_to_median_and_strict_listing_fold_universe():
    days = tuple(date(2023, 1, 1) + timedelta(days=i) for i in range(12))
    contracts = {
        "A": [Contract("A", "A", days[0], days[-1])],
        "B": [Contract("B", "B", days[1], days[-1])],
        "C": [Contract("C", "C", days[0], days[-1])],
    }
    # B is listed on exactly nine of ten training dates and must be excluded.
    rows = []
    for i, day in enumerate(days[:10]):
        for name, value in (("A", float(i % 2)), ("B", 50.0 * (i % 2)), ("C", 2.0 * (i % 2))):
            rows.append(ResearchRow(day, name, (0.0,) * 31, 1, days[i + 1], value, True))
    assert select_universe(rows, contracts, days[:10], label_before=days[10]) == ("C", "A")
    members, fit, _ = fold_rows(
        rows, contracts, days[:10], (days[10],), validation_label_before=days[11]
    )
    assert members == ("C", "A")
    assert all(row.trade_date != days[9] for row in fit)
    # On even days both cohort returns equal the median and both labels are zero.
    assert [r.label for r in fit if r.trade_date == days[0]] == [0, 0]
    later_contracts = dict(contracts)
    later_contracts["B"] = [replace(contracts["B"][0], listed_on=days[0])]
    assert select_universe(rows, later_contracts, days[:10], label_before=days[10])[0] == "B"


def test_roll_is_adjusted_only_once_anchor_is_visible():
    day = date(2024, 1, 2)
    switch = datetime(2024, 1, 2, 9)
    old = Contract("A", "old", day, day + timedelta(days=2), switch)
    new = Contract("A", "new", day, day + timedelta(days=3))
    bars = {
        "old": {switch - timedelta(minutes=1): Bar(switch - timedelta(minutes=1), 100, 1)},
        "new": {switch: Bar(switch, 110, 1)},
    }
    factor_at = partial(roll_at, bars)
    args = ([old, new], (old, 100.0), switch, (new, 121.0), switch)
    assert _adjusted_return(*args, switch, factor_at) is None
    assert _adjusted_return(*args, switch + timedelta(minutes=1), factor_at) == pytest.approx(0.1)
    assert _adjusted_return(*args, switch + WINDOW, factor_at) == pytest.approx(0.1)


def test_panel_applies_roll_to_features_and_matured_labels():
    dates = tuple(date(2022, 1, 1) + timedelta(days=i) for i in range(243))
    schedule = Schedule(dates, time(9), time(10, 30))
    switch = datetime.combine(dates[241], time(9))
    old = Contract("A", "old", dates[0], dates[-1], switch)
    new = Contract("A", "new", dates[0], dates[-1] + timedelta(days=1))
    bars = {"old": {}, "new": {}}
    for day in dates:
        for start in schedule.windows(day):
            symbol, price = ("old", 100.0) if start < switch else ("new", 110.0)
            for minute in range(60):
                t = start + timedelta(minutes=minute)
                bars[symbol][t] = Bar(t, price, 1)
    panel = build_panel(bars, {"A": [old, new]}, schedule)
    assert panel[240].realized_return == pytest.approx(0)
    assert panel[240].label_available_date == dates[241]
    assert panel[241].features == pytest.approx((0.0,) * 31)
    assert panel[241].label == 0


def test_volatility_ties_use_instrument_id_and_limit_sixty():
    days = tuple(date(2025, 1, 1) + timedelta(days=i) for i in range(4))
    universe = {
        f"I{i:02}": [Contract(f"I{i:02}", f"I{i:02}", days[0], days[-1])] for i in range(61)
    }
    rows = [
        ResearchRow(day, name, None, None, days[i + 1], float(i), True)
        for name in universe
        for i, day in enumerate(days[:2])
    ]
    selected = select_universe(rows, universe, days[:3], label_before=days[3])
    assert selected == tuple(f"I{i:02}" for i in range(60))


def test_exclusion_evidence_reports_decision_windows_and_unresolved_roll():
    dates = tuple(date(2021, 1, 1) + timedelta(days=i) for i in range(243))
    schedule = Schedule(dates, time(9), time(10, 30))
    first_switch = datetime.combine(dates[240], time(12))
    second_switch = datetime.combine(dates[241], time(8))
    universe = {
        "A": [Contract("A", "A", dates[0], dates[-1])],
        "B": [Contract("B", "B", dates[0], dates[-1])],
        "C": [Contract("C", "C", dates[0], dates[-1])],
        "R": [
            Contract("R", "old", dates[0], dates[-1], first_switch),
            Contract("R", "middle", dates[0], dates[-1] + timedelta(days=1), second_switch),
            Contract("R", "new", dates[0], dates[-1] + timedelta(days=2)),
        ],
    }
    bars = {symbol: {} for symbol in ("A", "B", "C", "old", "middle", "new")}
    for day in dates:
        for start in schedule.windows(day):
            symbols = ("A", "B", "C", "old" if start < first_switch else "new")
            for symbol in symbols:
                for minute in range(60):
                    t = start + timedelta(minutes=minute)
                    if symbol == "A" and start == schedule.windows(dates[239])[1] and minute == 3:
                        continue
                    volume = 0 if symbol == "B" and start == schedule.windows(dates[240])[0] else 1
                    bars[symbol][t] = Bar(t, 100.0, volume)
    evidence = []
    roll_evidence = []
    panel = build_panel(
        bars, universe, schedule, exclusion_evidence=evidence, roll_evidence=roll_evidence
    )
    day240 = [r for r in evidence if r["trade_date"] == dates[240].isoformat()]
    missing = next(r for r in day240 if r["instrument"] == "A")
    assert (missing["reason"], missing["role"], missing["lag"], missing["symbol"]) == (
        "missing_minutes",
        "feature_history",
        1,
        "A",
    )
    assert missing["missing_minutes"] == [
        (schedule.windows(dates[239])[1] + timedelta(minutes=3)).isoformat()
    ]
    zero = next(r for r in day240 if r["instrument"] == "B")
    assert (zero["reason"], zero["role"], zero["symbol"]) == ("zero_volume", "early", "B")
    unresolved = next(
        r for r in evidence if r["trade_date"] == dates[241].isoformat() and r["instrument"] == "R"
    )
    assert (unresolved["reason"], unresolved["outgoing"], unresolved["incoming"]) == (
        "unresolved_roll",
        "old",
        "middle",
    )
    assert unresolved["switch_at"] == first_switch.isoformat()
    assert unresolved["cutoff"] == (schedule.windows(dates[241])[0] + WINDOW).isoformat()
    assert unresolved["incoming_anchor"] is None
    assert any(
        r.instrument == "R" and r.trade_date == dates[241] and r.features is None for r in panel
    )
    assert all(r["trade_date"] >= dates[240].isoformat() for r in evidence)
    assert all(r["trade_date"] != dates[-1].isoformat() for r in evidence)
    assert any(r["outgoing"] == "old" and r["incoming"] == "middle" for r in roll_evidence)


def test_future_unfilled_windows_do_not_enter_decision_exclusions():
    dates = tuple(date(2020, 1, 1) + timedelta(days=i) for i in range(242))
    schedule = Schedule(dates, time(9), time(10, 30))
    universe = {"A": [Contract("A", "A", dates[0], dates[-1])]}
    bars = {"A": {}}
    for day in dates:
        for start in schedule.windows(day):
            if start == schedule.windows(dates[240])[1]:
                continue
            for minute in range(60):
                t = start + timedelta(minutes=minute)
                bars["A"][t] = Bar(t, 100.0, 1)
    evidence = []
    panel = build_panel(bars, universe, schedule, exclusion_evidence=evidence)
    assert panel[240].features == pytest.approx((0.0,) * 31)
    assert panel[240].label is None
    assert evidence == []


def test_unexplained_contract_change_reports_unsupported_transition():
    day = date(2024, 1, 2)
    old = Contract("A", "old", day, day)
    new = Contract("A", "new", day, day + timedelta(days=2))
    failure = []
    value = _adjusted_return(
        [old, new],
        (old, 100.0),
        datetime.combine(day, time(11, 30)),
        (new, 110.0),
        datetime.combine(day + timedelta(days=1), time(9)),
        datetime.combine(day + timedelta(days=1), time(10)),
        lambda *args: {},
        failure,
    )
    assert value is None
    assert failure == [{"reason": "unsupported_transition", "outgoing": "old", "incoming": "new"}]
