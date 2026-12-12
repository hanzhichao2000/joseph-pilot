"""Validation of caller-supplied monthly total-return levels."""

from collections.abc import Mapping

import numpy as np
import pandas as pd
from joseph_api import RevisionRecord

from joseph_pilot.manifest import Manifest
from joseph_pilot.revision import RevisionData
from joseph_pilot.runtime import Settings

TICKERS = ["SPY", "ACWX", "BIL", "AGG"]


def normalize_closes(closes: pd.DataFrame, month_ends: pd.DatetimeIndex) -> pd.DataFrame:
    if not isinstance(closes.index, pd.DatetimeIndex) or closes.empty:
        raise ValueError("closes must have a nonempty DatetimeIndex")
    months = closes.index.to_period("M")
    duplicates = months[months.duplicated()]
    if len(duplicates):
        raise ValueError(f"closes duplicate observation for inputs {TICKERS} at {duplicates[0]}")
    if not closes.index.is_monotonic_increasing:
        raise ValueError("closes must have one ordered observation per month")
    if len(months) > 1 and not (np.diff(months.asi8) == 1).all():
        missing = pd.period_range(months[0], months[-1], freq="M").difference(months)
        raise ValueError(f"closes missing inputs {TICKERS} at {missing[0]}")
    if not closes.columns.is_unique or set(closes.columns) != set(TICKERS):
        raise ValueError("closes must contain SPY, ACWX, BIL, and AGG")
    if not closes.index.equals(month_ends):
        missing_months = month_ends.to_period("M").difference(months)
        if len(missing_months):
            raise ValueError(f"closes missing month-end inputs {TICKERS} at {missing_months[0]}")
        raise ValueError("closes must contain exactly the supplied month-end sessions")
    for name in TICKERS:
        for period, value in closes[name].items():
            try:
                number = float(value)
            except (TypeError, ValueError, OverflowError) as exc:
                raise ValueError(f"{name} at {period:%Y-%m}: invalid level {value!r}") from exc
            if not np.isfinite(number) or number <= 0:
                raise ValueError(f"{name} at {period:%Y-%m}: invalid level {value!r}")
    return closes[TICKERS].astype(float)


def normalize_vintages(
    rows: pd.DataFrame, month_ends: pd.DatetimeIndex, *, cutoff: pd.Timestamp
) -> pd.DataFrame:
    eligible = rows.loc[
        (rows["available_at"].isna() | (rows["available_at"] <= cutoff))
        & rows["date"].isin(month_ends)
    ].copy()
    ambiguous = eligible.groupby(["date", "input"])["available_at"].transform(
        lambda values: values.isna().any() and len(values) > 1
    )
    if ambiguous.any():
        duplicate = eligible.loc[ambiguous].iloc[0]
        raise ValueError(
            f"{duplicate['input']} at {duplicate['date']:%Y-%m}: ambiguous vintage availability"
        )
    if eligible.duplicated(["date", "input", "available_at"]).any():
        duplicate = eligible.loc[eligible.duplicated(["date", "input", "available_at"])].iloc[0]
        raise ValueError(f"{duplicate['input']} at {duplicate['date']:%Y-%m}: duplicate vintage")
    eligible = eligible.sort_values("available_at").drop_duplicates(["date", "input"], keep="last")
    closes = eligible.pivot(index="date", columns="input", values="value")
    for date in month_ends:
        for name in TICKERS:
            if (
                date not in closes.index
                or name not in closes.columns
                or pd.isna(closes.loc[date, name])
            ):
                raise ValueError(f"{name} at {date:%Y-%m}: missing eligible observation")
    return normalize_closes(closes.reindex(month_ends), month_ends)


def load_pinned_inputs(
    records: Mapping[str, RevisionRecord], *, manifest: Manifest, settings: Settings
) -> dict[str, RevisionData]:
    from joseph_dal.verify import admit_receipt_file

    from joseph_pilot.revision import load_revision

    if not records:
        raise ValueError("revision records must be nonempty")
    missing_pins = set(records) - set(manifest.inputs)
    extra_pins = set(manifest.inputs) - set(records)
    if missing_pins or extra_pins:
        raise ValueError(
            f"{sorted(missing_pins)}: missing manifest pin; extra pins: {sorted(extra_pins)}"
        )
    for capability, record in records.items():
        window = f"{record.window.start}..{record.window.end}" if record.window else None
        pin = manifest.inputs.get(capability)
        if (
            pin is None
            or pin.revision_id != record.revision_id
            or pin.content_digest != record.content_digest
            or pin.window != window
            or record.capability_id != capability
        ):
            raise ValueError(f"{capability}: missing or mismatched manifest pin")
    if settings.revision_root is None:
        raise RuntimeError("JOSEPH_PILOT_REVISION_ROOT is not set")
    for capability, record in records.items():
        admit_receipt_file(settings.revision_root, f"{capability}.revision.json", record)
    return {
        capability: load_revision(capability, settings=settings, expected=record)
        for capability, record in records.items()
    }


def map_input_rows(sources: Mapping[str, pd.DataFrame], mapping: Mapping[str, str]) -> pd.DataFrame:
    if set(mapping) != set(TICKERS) or len(set(mapping.values())) != len(TICKERS):
        raise ValueError(f"mapping must identify four distinct inputs {TICKERS}")
    frames = []
    for name in TICKERS:
        source = mapping[name]
        if source not in sources or sources[source].empty:
            raise ValueError(f"{name}: missing source {source}")
        frame = sources[source].copy()
        if not {"date", "value", "available_at"}.issubset(frame.columns):
            raise ValueError(f"{name}: date, value and available_at required")
        frame["input"] = name
        frames.append(frame[["date", "input", "value", "available_at"]])
    return pd.concat(frames, ignore_index=True)
