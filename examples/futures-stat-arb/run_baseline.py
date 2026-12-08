"""Compare logistic and reversal scores on pinned futures revisions."""

import argparse
import json
import sys
from dataclasses import asdict
from datetime import date, time
from pathlib import Path

import numpy as np
import pyarrow as pa
from baseline_fixture import TRAIN_DAYS, expected_inputs, study_schedule, write_inputs
from joseph_api import RevisionRecord
from joseph_dal.exceptions import RevisionVerificationError
from run import BARS, CONFIG, CONTRACTS, load_inputs

from joseph_pilot.manifest import Manifest, write_manifest
from joseph_pilot.revision import RevisionData, load_revision
from joseph_pilot.runtime import Settings
from joseph_pilot.strategies.futures_stat_arb.model import Fold, Matrix, score_logistic
from joseph_pilot.strategies.futures_stat_arb.research import (
    LAGS,
    ResearchRow,
    build_panel,
    fold_rows,
    training_rows,
)
from joseph_pilot.strategies.futures_stat_arb.simulation import (
    AuditRow,
    Schedule,
    simulate,
    validate_inputs,
)


def matrix(rows: list[ResearchRow]) -> Matrix:
    return Matrix(
        dates=tuple(row.trade_date for row in rows),
        features=[row.features for row in rows],
        labels=[row.label for row in rows],
    )


def json_output(root: Path, name: str, value: object) -> None:
    (root / f"{name}.json").write_text(
        json.dumps(value, allow_nan=False, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )


def run(root: Path) -> None:
    if pa.__version__ != "26.0.1":
        raise RuntimeError(f"Unsupported PyArrow writer version {pa.__version__}; use 26.0.1")
    expected = expected_inputs()
    schedule = study_schedule()
    root.mkdir()
    write_inputs(root, schedule)
    inputs = load_inputs(root, expected)
    compare(root, inputs, schedule, data_class="synthetic")


def run_pinned(root: Path, revision_root: Path, study_path: Path) -> None:
    study = json.loads(study_path.read_text(encoding="utf-8"))
    schedule = Schedule(
        tuple(date.fromisoformat(day) for day in study["dates"]),
        time.fromisoformat(study["early_start"]),
        time.fromisoformat(study["late_start"]),
        study["bar_minutes"],
    )
    if len(schedule.dates) != 1000:
        raise ValueError("the pinned study requires 750 training dates and 250 evaluation dates")
    pins = {
        name: RevisionRecord.model_validate(study["inputs"][role])
        for name, role in ((BARS, "bars"), (CONTRACTS, "contracts"))
    }
    if pins[BARS].capability_id == pins[CONTRACTS].capability_id:
        raise ValueError("bars and contracts must use separate capabilities")
    settings = Settings(revision_root=revision_root)
    inputs = {
        name: load_revision(pin.capability_id, settings=settings, expected=pin)
        for name, pin in pins.items()
    }
    root.mkdir()
    compare(root, inputs, schedule, data_class="external")


def compare(
    root: Path, inputs: dict[str, RevisionData], schedule: Schedule, *, data_class: str
) -> None:
    bars, universe = validate_inputs(inputs[BARS].rows, inputs[CONTRACTS].rows, schedule)
    roll_evidence: list[AuditRow] = []
    exclusion_evidence: list[AuditRow] = []
    panel = build_panel(
        bars,
        universe,
        schedule,
        roll_evidence=roll_evidence,
        exclusion_evidence=exclusion_evidence,
    )
    train_dates = schedule.dates[:TRAIN_DAYS]
    evaluation_dates = schedule.dates[TRAIN_DAYS:]
    cutoff = evaluation_dates[0]
    blocks = [tuple(block) for block in np.array_split(train_dates[max(LAGS) : -1], 6)]
    folds = []
    fold_audits = []
    for index, val_dates in enumerate(blocks[1:], start=1):
        fold_train = tuple(day for day in train_dates if day < val_dates[0])
        validation_cutoff = blocks[index + 1][0] if index + 1 < len(blocks) else cutoff
        members, fitting, validation = fold_rows(
            panel, universe, fold_train, val_dates, validation_label_before=validation_cutoff
        )
        folds.append(Fold(matrix(fitting), matrix(validation)))
        last_maturity = max(
            (row.label_available_date for row in fitting if row.label_available_date),
            default=None,
        )
        fold_audits.append(
            {
                "members": members,
                "train_rows": len(fitting),
                "validation_rows": len(validation),
                "last_fit_label_date": last_maturity.isoformat() if last_maturity else None,
                "validation_start": val_dates[0].isoformat(),
                "validation_end": val_dates[-1].isoformat(),
            }
        )
    members, final_train = training_rows(panel, universe, train_dates, label_before=cutoff)
    evaluation_set = set(evaluation_dates[:-1])
    prediction = [
        row
        for row in panel
        if row.trade_date in evaluation_set
        and row.instrument in members
        and row.features is not None
    ]
    model = score_logistic(tuple(folds), matrix(final_train), [row.features for row in prediction])
    json_output(
        root,
        "model",
        {
            **asdict(model),
            "folds": fold_audits,
            "final_train_rows": len(final_train),
            "final_members": members,
        },
    )
    if model.probabilities is None:
        raise ValueError(model.failure or "missing model probabilities")

    probability_scores: dict[date, dict[str, float]] = {}
    reversal_scores: dict[date, dict[str, float]] = {}
    scores = []
    for row, probability in zip(prediction, model.probabilities, strict=True):
        assert row.features is not None
        reversal = -row.features[0]
        probability_scores.setdefault(row.trade_date, {})[row.instrument] = probability
        reversal_scores.setdefault(row.trade_date, {})[row.instrument] = reversal
        scores.append(
            {
                "trade_date": row.trade_date.isoformat(),
                "instrument": row.instrument,
                "features": row.features,
                "probability": probability,
                "reversal": reversal,
            }
        )

    frozen = {instrument: universe[instrument] for instrument in members}
    replay_dates = (train_dates[-1], *evaluation_dates)
    evaluation = Schedule(
        replay_dates, schedule.early_start, schedule.late_start, schedule.bar_minutes
    )
    audits = {
        name: simulate(bars, frozen, evaluation, scores_by_date=by_date)
        for name, by_date in (("logistic", probability_scores), ("reversal", reversal_scores))
    }
    if data_class == "external":
        for audit in audits.values():
            audit["label"] = "gross methodology diagnostic on supplied revisions"
    json_output(root, "scores", scores)
    json_output(root, "rolls", roll_evidence)
    json_output(root, "coverage", exclusion_evidence)
    json_output(root, "comparison", audits)
    conventions = {key: CONFIG[key] for key in ("vwap", "roll", "fill")}
    if schedule.bar_minutes == 5:
        conventions["vwap"] = "normalized turnover / traded contract volume"
        conventions["roll"] = (
            "new first completed five-minute close / old last completed five-minute close"
        )
    json_output(
        root,
        "config",
        {
            **CONFIG,
            **conventions,
            "study_dates": [day.isoformat() for day in schedule.dates],
            "exchange_clock": "Asia/Shanghai"
            if data_class == "external"
            else CONFIG["exchange_clock"],
            "early_start": schedule.early_start.isoformat(),
            "late_start": schedule.late_start.isoformat(),
            "bar_minutes": schedule.bar_minutes,
            "turnover": "normalized" if schedule.bar_minutes == 5 else CONFIG["turnover"],
            "training_dates": len(train_dates),
            "evaluation_dates": len(evaluation_dates),
            "lag_days": LAGS,
            "score": "logistic probability and negative lag-one research return",
            "data_class": data_class,
        },
    )
    write_manifest(
        Manifest(
            inputs={data.record.capability_id: data.pin for data in inputs.values()},
            economic_conventions=conventions,
            vectorbt_version="none",
            seed=0,
            experiment_id=f"{data_class}-futures-baseline",
            window=f"{schedule.dates[0]}/{schedule.dates[-1]}",
        ),
        root / "manifest.json",
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work-dir", type=Path, required=True)
    parser.add_argument("--revision-root", type=Path)
    parser.add_argument("--study", type=Path)
    arguments = parser.parse_args()
    if (arguments.revision_root is None) != (arguments.study is None):
        parser.error("--revision-root and --study must be supplied together")
    try:
        if arguments.study is None:
            run(arguments.work_dir)
        else:
            run_pinned(arguments.work_dir, arguments.revision_root, arguments.study)
    except (
        OSError,
        RuntimeError,
        ValueError,
        KeyError,
        TypeError,
        RevisionVerificationError,
    ) as exc:
        print(f"baseline failed: {exc}", file=sys.stderr)
        return 1
    print(f"Baseline evidence written to {arguments.work_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
