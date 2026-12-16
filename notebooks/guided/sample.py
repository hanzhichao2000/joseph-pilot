"""Generated weekday sessions. No market data or network access."""

import hashlib
import io
import tempfile
from pathlib import Path

import numpy as np
import pandas as pd

DATES = pd.bdate_range("2019-12-31", "2025-12-31", name="date")
START = DATES.searchsorted("2021-01-01")
POOLS = {
    "gem": ["SPY", "ACWX", "BIL", "AGG"],
    "china": ["510050.SH", "510300.SH", "510500.SH", "512100.SH"],
}
CAPITAL = 100_000


def fixture(case):
    t = np.arange(len(DATES))
    frames = []
    for i, symbol in enumerate(POOLS[case]):
        growth = 0.0002 + 0.002 * np.cos(t / 94 + i * 1.7)
        if case == "gem" and i >= 2:
            growth = np.full(len(t), 0.00005 * (i - 1))
        level = 100 * np.exp(np.cumsum(growth))
        split = np.where(t == START + 55, 2, 1)
        dividend = np.where(t % 63 == 0, 0.15, 0.0)
        close = [100.0]
        for j in range(1, len(t)):
            close.append((close[-1] * level[j] / level[j - 1] - dividend[j]) / split[j])
        frames.append(
            pd.DataFrame(
                {
                    "date": DATES,
                    "symbol": symbol,
                    "close": close,
                    "total": level,
                    "dividend": dividend,
                    "split": split,
                }
            )
        )
    return pd.concat(frames).set_index(["date", "symbol"]).sort_index()


def window(frame, case):
    if case == "gem" and "gem_sessions" in frame.attrs:
        dates = frame.attrs["gem_sessions"]
        expected = pd.MultiIndex.from_product([dates, sorted(POOLS[case])])
        if not frame.index.equals(expected):
            raise ValueError("Check historical trading dates and ETF coverage")
        return dates, dates.searchsorted("2015-01-01")
    validate(frame, case)
    if "calendar" in frame.attrs:
        return pd.DatetimeIndex(frame.attrs["calendar"]), 181
    return DATES, START


def validate(frame, case):
    local = "calendar" in frame.attrs
    dates = pd.DatetimeIndex(frame.attrs["calendar"]) if local else DATES
    expected = pd.MultiIndex.from_product([dates, sorted(POOLS[case])], names=["date", "symbol"])
    if not frame.index.is_unique:
        raise ValueError("Duplicate date/symbol. Resolve competing rows at source.")
    if not frame.index.equals(expected):
        raise ValueError("Check universe mapping, sorted dates and gaps including warm-up.")
    if (
        set(frame)
        != (
            {"close", "total", "dividend", "split", "payment"}
            if local
            else {"close", "total", "dividend", "split"}
        )
        or not np.isfinite(frame.drop(columns="payment", errors="ignore").values).all()
    ):
        raise ValueError("Restore all finite price and action fields.")
    if (
        (frame[["close", "total"]] <= 0).any().any()
        or (frame.dividend < 0).any()
        or not frame.split.isin([1, 2]).all()
    ):
        raise ValueError("Check raw prices, total returns and actions.")
    prior = frame.groupby(level=1).shift()
    implied = (frame.close * frame.split + frame.dividend) / prior.close
    if local:
        implied = frame.close / (prior.close - frame.dividend)
    if not np.allclose(implied, frame.total / prior.total, equal_nan=True, rtol=0, atol=1e-12):
        raise ValueError("Conflicting prices and corporate actions. Reconcile before replay.")


def write_sample(root, case):
    from joseph_api import RevisionFile, RevisionRecord

    data = fixture(case).to_csv().encode()
    digest = hashlib.sha256(data).hexdigest()
    files = (RevisionFile(path="daily.csv", size=len(data), digest=digest),)
    pin = RevisionRecord(
        capability_id="daily",
        schema_version="1",
        source="synthetic",
        revision_id=digest,
        files=files,
        content_digest=RevisionRecord.compute_content_digest("daily", "1", "synthetic", files),
    )
    (root / "daily.csv").write_bytes(data)
    (root / "receipt").write_text(pin.to_json())
    return pin


def dal_sample(case):
    from joseph_dal.verify import admit_receipt_file

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        pin = write_sample(root, case)
        raw = admit_receipt_file(root, "receipt", pin=pin).read_bytes("daily.csv")
    frame = pd.read_csv(
        io.BytesIO(raw),
        parse_dates=["date"],
        index_col=["date", "symbol"],
    )
    validate(frame, case)
    print("Synthetic DAL revision", pin.revision_id, len(frame), "rows")
    return frame
