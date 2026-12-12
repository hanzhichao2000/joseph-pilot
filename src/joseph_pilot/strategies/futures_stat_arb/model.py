"""Fold-local logistic scoring; callers own features, dates and leakage prevention.

Each Matrix contains rows in nondecreasing decision-date order, numeric features and
binary labels.  Fold training dates must precede validation dates; the caller must
also enforce label maturity, fold-local selection and preprocessing before calling.
"""

import warnings
from dataclasses import dataclass
from datetime import date

import numpy as np
from sklearn.exceptions import ConvergenceWarning  # type: ignore[import-untyped]
from sklearn.linear_model import LogisticRegression  # type: ignore[import-untyped]
from sklearn.metrics import log_loss  # type: ignore[import-untyped]


@dataclass(frozen=True)
class Matrix:
    dates: tuple[date, ...]
    features: object
    labels: object


@dataclass(frozen=True)
class Fold:
    train: Matrix
    validation: Matrix


@dataclass(frozen=True)
class FoldAudit:
    loss: float | None
    failure: str | None


@dataclass(frozen=True)
class CandidateAudit:
    c: float
    folds: tuple[FoldAudit, ...]
    mean_loss: float | None


@dataclass(frozen=True)
class ScoreResult:
    candidates: tuple[CandidateAudit, ...]
    selected_c: float | None
    probabilities: tuple[float, ...] | None
    failure: str | None


def _matrix(matrix: Matrix) -> tuple[np.ndarray, np.ndarray]:
    x = np.asarray(matrix.features, dtype=float)
    y = np.asarray(matrix.labels)
    if x.ndim != 2 or not x.shape[0] or not x.shape[1] or y.ndim != 1:
        raise ValueError("expected nonempty two-dimensional features and one-dimensional labels")
    if len(matrix.dates) != len(x) or len(y) != len(x):
        raise ValueError("dates, features and labels must have equal row counts")
    if (
        any(not isinstance(day, date) for day in matrix.dates)
        or tuple(sorted(matrix.dates)) != matrix.dates
    ):
        raise ValueError("dates must be ordered dates")
    if not np.isfinite(x).all() or not np.isin(y, [0, 1]).all():
        raise ValueError("features must be finite and labels binary")
    return x, y.astype(int)


def _fit(c: float, x: np.ndarray, y: np.ndarray) -> LogisticRegression:
    model = LogisticRegression(C=c, l1_ratio=0.0, solver="lbfgs", max_iter=100)
    with warnings.catch_warnings():
        warnings.simplefilter("error", ConvergenceWarning)
        model.fit(x, y)
    return model


def score_logistic(
    folds: tuple[Fold, ...], final_train: Matrix, predict_features: object
) -> ScoreResult:
    """Fit five already isolated chronological folds and score final prediction rows.

    Prediction rows are unlabeled and must use the final training feature columns and
    preprocessing.  Validation and final label availability are the caller's duty.
    Failures are retained per fold; no scores are returned after a failed final fit.
    """
    if len(folds) != 5:
        raise ValueError("exactly five folds are required")
    prepared = []
    previous_validation_end = None
    for fold in folds:
        train_x, train_y = _matrix(fold.train)
        val_x, val_y = _matrix(fold.validation)
        if train_x.shape[1] != val_x.shape[1]:
            raise ValueError("fold feature dimensions differ")
        if max(fold.train.dates) >= min(fold.validation.dates):
            raise ValueError("training dates must precede validation dates")
        if (
            previous_validation_end is not None
            and min(fold.validation.dates) <= previous_validation_end
        ):
            raise ValueError("validation folds must be chronological and disjoint")
        previous_validation_end = max(fold.validation.dates)
        prepared.append((train_x, train_y, val_x, val_y))
    final_x, final_y = _matrix(final_train)
    prediction = np.asarray(predict_features, dtype=float)
    if (
        prediction.ndim != 2
        or not len(prediction)
        or prediction.shape[1] != final_x.shape[1]
        or not np.isfinite(prediction).all()
    ):
        raise ValueError("prediction features must be finite and match final training columns")
    audits = []
    for c_value in np.logspace(-4, 5, 100):
        c = float(c_value)
        fold_audits = []
        for train_x, train_y, val_x, val_y in prepared:
            try:
                model = _fit(c, train_x, train_y)
                loss = float(log_loss(val_y, model.predict_proba(val_x), labels=[0, 1]))
                fold_audits.append(FoldAudit(loss, None))
            except (ConvergenceWarning, ValueError, FloatingPointError) as exc:
                fold_audits.append(FoldAudit(None, f"{type(exc).__name__}: {exc}"))
        mean = (
            float(np.mean([item.loss for item in fold_audits]))
            if all(item.loss is not None for item in fold_audits)
            else None
        )
        audits.append(CandidateAudit(c, tuple(fold_audits), mean))
    eligible = [item for item in audits if item.mean_loss is not None]
    if not eligible:
        return ScoreResult(tuple(audits), None, None, "no converged candidate")
    selected = min(eligible, key=lambda item: (item.mean_loss, item.c))
    try:
        model = _fit(selected.c, final_x, final_y)
        probabilities = tuple(float(p) for p in model.predict_proba(prediction)[:, 1])
    except (ConvergenceWarning, ValueError, FloatingPointError) as exc:
        return ScoreResult(
            tuple(audits), selected.c, None, f"final fit: {type(exc).__name__}: {exc}"
        )
    return ScoreResult(tuple(audits), selected.c, probabilities, None)
