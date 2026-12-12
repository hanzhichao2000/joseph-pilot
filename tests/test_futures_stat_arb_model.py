from datetime import date, timedelta

import numpy as np
import pytest
from sklearn.exceptions import ConvergenceWarning

from joseph_pilot.strategies.futures_stat_arb import model


def inputs():
    days = tuple(date(2020, 1, 1) + timedelta(days=i) for i in range(300))
    x = np.array([[np.sin(i / 9), np.cos(i / 7)] for i in range(300)])
    y = np.array([int(np.sin(i / 9) + 0.4 * np.cos(i / 7) > 0) for i in range(300)])

    def matrix(start, end):
        return model.Matrix(days[start:end], x[start:end], y[start:end])

    folds = tuple(
        model.Fold(matrix(0, 50 + i * 40), matrix(50 + i * 40, 90 + i * 40)) for i in range(5)
    )
    return folds, matrix(0, 250), x[250:260]


def test_full_grid_repeatable_and_failed_candidate(monkeypatch):
    folds, final, prediction = inputs()
    original = model._fit

    def reject_first(c, x, y):
        if c == pytest.approx(1e-4):
            raise ConvergenceWarning("injected nonconvergence")
        return original(c, x, y)

    monkeypatch.setattr(model, "_fit", reject_first)
    first = model.score_logistic(folds, final, prediction)
    second = model.score_logistic(folds, final, prediction)
    assert len(first.candidates) == 100
    assert first.candidates[0].c == pytest.approx(1e-4)
    assert first.candidates[-1].c == pytest.approx(1e5)
    assert all(len(c.folds) == 5 for c in first.candidates)
    assert first.candidates[0].mean_loss is None
    assert all("ConvergenceWarning" in f.failure for f in first.candidates[0].folds)
    assert first.selected_c != first.candidates[0].c
    assert first.probabilities == second.probabilities
    assert first.failure is None and all(0 <= p <= 1 for p in first.probabilities)


def test_final_failure_withholds_probabilities(monkeypatch):
    folds, final, prediction = inputs()
    original = model._fit

    def fail_final(c, x, y):
        if len(x) == 250:
            raise ConvergenceWarning("final failed")
        return original(c, x, y)

    monkeypatch.setattr(model, "_fit", fail_final)
    result = model.score_logistic(folds, final, prediction)
    assert result.selected_c is not None
    assert result.probabilities is None
    assert "final failed" in result.failure


def test_fold_chronology_rejected():
    folds, final, prediction = inputs()
    with pytest.raises(ValueError, match="chronological"):
        model.score_logistic(tuple(reversed(folds)), final, prediction)


def test_equal_losses_choose_smallest_c_and_one_failed_fold_rejects(monkeypatch):
    folds, final, prediction = inputs()

    class ConstantModel:
        def predict_proba(self, x):
            return np.tile([0.5, 0.5], (len(x), 1))

    def fit(c, x, y):
        if c == pytest.approx(1e-4) and len(x) == 90:
            raise ConvergenceWarning("one fold failed")
        return ConstantModel()

    monkeypatch.setattr(model, "_fit", fit)
    result = model.score_logistic(folds, final, prediction)
    assert result.candidates[0].mean_loss is None
    assert sum(f.failure is not None for f in result.candidates[0].folds) == 1
    assert result.selected_c == result.candidates[1].c
    assert result.probabilities == (0.5,) * len(prediction)
