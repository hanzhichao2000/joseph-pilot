"""Future market data cannot change a prior fitted model or its predictions."""

from datetime import date, time, timedelta

from joseph_pilot.strategies.futures_stat_arb.model import Fold, Matrix, score_logistic
from joseph_pilot.strategies.futures_stat_arb.research import build_panel, fold_rows, training_rows
from joseph_pilot.strategies.futures_stat_arb.simulation import Bar, Contract, Schedule


def test_future_bar_does_not_change_earlier_fit_or_probabilities():
    dates = tuple(date(2020, 1, 1) + timedelta(days=i) for i in range(283))
    schedule = Schedule(dates, time(9), time(10, 30))
    universe = {name: [Contract(name, name, dates[0], dates[-1])] for name in "ABCDEF"}
    bars = {name: {} for name in universe}
    for i, day in enumerate(dates):
        early, late = schedule.windows(day)
        for j, name in enumerate(universe):
            # Vary the cross-sectional labels and feature vectors through time.
            early_price = 100 + j * 2 + ((i * (j + 1)) % 11) * 0.3
            late_price = 100 + j * 2 + ((i * (7 - j)) % 13) * 0.2
            for start, price in ((early, early_price), (late, late_price)):
                for minute in range(60):
                    t = start + timedelta(minutes=minute)
                    bars[name][t] = Bar(t, price, 1)

    def matrix(rows):
        assert rows and all(row.features is not None and row.label is not None for row in rows)
        return Matrix(
            tuple(row.trade_date for row in rows),
            [row.features for row in rows],
            [row.label for row in rows],
        )

    def prepare(panel):
        folds = []
        for start in (246, 251, 256, 261, 266):
            _, train, valid = fold_rows(
                panel,
                universe,
                dates[:start],
                dates[start : start + 5],
                validation_label_before=dates[start + 5],
            )
            assert all(row.label_available_date < dates[start] for row in train)
            assert all(row.label_available_date < dates[start + 5] for row in valid)
            folds.append(Fold(matrix(train), matrix(valid)))
        members, train = training_rows(panel, universe, dates[:274], label_before=dates[274])
        assert all(row.label_available_date < dates[274] for row in train)
        evaluation = [
            row.features
            for row in panel
            if row.trade_date == dates[275]
            and row.instrument in members
            and row.features is not None
        ]
        assert len(evaluation) == 6
        return tuple(folds), matrix(train), evaluation

    original = build_panel(bars, universe, schedule)
    before = prepare(original)
    original_result = score_logistic(*before)
    assert original_result.failure is None and original_result.probabilities is not None

    future_start, _ = schedule.windows(dates[278])
    for minute in range(60):
        t = future_start + timedelta(minutes=minute)
        bars["A"][t] = Bar(t, 333.0, 1)
    changed = build_panel(bars, universe, schedule)
    after = prepare(changed)
    assert before == after
    changed_result = score_logistic(*after)
    assert changed_result.failure is None
    assert changed_result.selected_c == original_result.selected_c
    assert changed_result.probabilities == original_result.probabilities
    original_later = next(r for r in original if r.trade_date == dates[278] and r.instrument == "A")
    changed_later = next(r for r in changed if r.trade_date == dates[278] and r.instrument == "A")
    assert original_later.features is not None and changed_later.features is not None
    assert original_later.features != changed_later.features
