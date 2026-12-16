"""Local, authorized ETF exports only. No download or output cache."""

import hashlib
import io
import json
import os
import sys
from pathlib import Path

import pandas as pd
from sample import POOLS, validate

LOOKBACK = 180


def check_receipt(root):
    receipt = (root / "etf_daily_inputs.revision.json").read_bytes()
    if hashlib.sha256(receipt).hexdigest() != os.environ["ETF_RECEIPT_SHA256"]:
        raise ValueError("Check the trusted local receipt digest.")
    record = json.loads(receipt)
    if record["revision_id"] != os.environ["PILOT_ETF_DAL_REVISION_ID"]:
        raise ValueError("Unexpected input revision.")
    return record


def snapshot_reader(root):
    record = check_receipt(root)
    pins = {entry["path"]: entry["digest"] for entry in record["files"]}

    def read(name):
        data = (root / name).read_bytes()
        if hashlib.sha256(data).hexdigest() != pins[name]:
            raise ValueError(f"Input digest mismatch for {name}")
        return data

    return read


def independent(root):
    """Reconstruct returns from raw export files without Joseph."""
    read = snapshot_reader(root)
    raw = pd.read_parquet(io.BytesIO(read("daily-bars.parquet")))
    return raw_panel(read, raw)


def cne_window(root):
    """Match the dates of the reviewed calendar and distribution inventory."""
    source = json.loads(snapshot_reader(root)("source-receipt.json"))
    request = source["source_receipt"]["request"]
    if request["symbols"] != POOLS["china"]:
        raise ValueError("Check the CNE universe against the four teaching ETFs.")
    return request["start"], request["end"]


def plugin_panel(revision, root):
    """Read only admitted prices, calendar and distribution files."""
    from joseph_dal.verify import admit_receipt_file

    check_receipt(root)
    support = admit_receipt_file(root, "etf_daily_inputs.revision.json")
    if support.record.revision_id != os.environ["PILOT_ETF_DAL_REVISION_ID"]:
        raise ValueError("Unexpected supporting revision.")
    parts = []
    for file in revision.record.files:
        if file.path.endswith(".parquet"):
            with revision.open_verified(file.path) as stream:
                parts.append(
                    pd.read_parquet(stream, columns=["trade_date", "symbol", "close", "volume"])
                )
    raw = pd.concat(parts, ignore_index=True)
    return raw_panel(support.read_bytes, raw[raw.symbol.isin(POOLS["china"])].copy())


def raw_panel(read, raw):
    calendar = pd.read_parquet(io.BytesIO(read("trading-calendar.parquet")))
    dates = pd.DatetimeIndex(calendar.loc[calendar.is_trading, "trade_date"]).sort_values()
    raw["date"] = pd.to_datetime(raw.trade_date)
    frame = raw.set_index(["date", "symbol"])[["close", "volume"]].sort_index()
    events = json.loads(read("dividends.json"))
    if events["currency"] != "CNY" or events["amount_basis"] != "per_unit":
        raise ValueError("Expected CNY per unit.")
    actions = [
        (e["symbol"], e["ex_date"], e["record_date"], e["payment_date"], e["cash_yuan_per_unit"])
        for e in events["events"]
    ]
    return panel(frame, dates, actions)


def verified(root):
    """Reuse the book tutorial's DAL admission and exact adjustment checks."""
    check_receipt(root)
    tutorial = (
        Path(__file__).resolve().parents[1]
        / "book-examples"
        / "antonacci-dual-momentum-investing"
        / "chapter-08-cn-etf-momentum-tutorial"
    )
    sys.path.insert(0, str(tutorial))
    try:
        from etf_data import market_series, read_revision
    finally:
        sys.path.pop(0)

    snapshot = read_revision(root, os.environ["PILOT_ETF_DAL_REVISION_ID"], LOOKBACK)
    market_series(snapshot)
    dates = pd.DatetimeIndex(snapshot["sessions"])
    rows = [
        (pd.Timestamp(day), symbol, price, volume, snapshot["adjusted"][symbol][day])
        for symbol, bars in snapshot["bars"].items()
        for day, (price, volume) in bars.items()
    ]
    frame = pd.DataFrame(rows, columns=["date", "symbol", "close", "volume", "total"])
    return panel(frame.set_index(["date", "symbol"]).sort_index(), dates, snapshot["dividends"])


def panel(frame, dates, actions):
    if not dates.is_unique or len(dates) < LOOKBACK + 2 or not frame.pop("volume").gt(0).all():
        raise ValueError("Check calendar, warm-up and trading volume.")
    frame["dividend"] = 0.0
    frame["split"] = 1
    frame["payment"] = pd.NaT
    for symbol, ex, record, payment, value in actions:
        day, pay = pd.Timestamp(ex), pd.Timestamp(payment)
        i = dates.get_loc(day)
        if (
            i == 0
            or dates[i - 1] != pd.Timestamp(record)
            or pay < day
            or (pay <= dates[-1] and pay not in dates)
            or float(value) <= 0
            or frame.at[(day, symbol), "dividend"] != 0
        ):
            raise ValueError("Check record, ex and payment dates and duplicate events.")
        frame.loc[(day, symbol), ["dividend", "payment"]] = [float(value), pay]
    if "total" in frame:
        frame["total"] /= frame.total.groupby(level=1).transform("first")
    else:
        frame["total"] = rebuild(frame)
    frame.attrs["calendar"] = tuple(dates)
    validate(frame, "china")
    return frame


def rebuild(frame):
    prior = frame.close.groupby(level=1).shift()
    growth = frame.close / (prior - frame.dividend)
    return growth.fillna(1).groupby(level=1).cumprod()


def load(*, dal):
    root = Path(os.environ["PILOT_ETF_DAL_ROOT"]).expanduser()
    print("Local diagnostic", os.environ["PILOT_ETF_DAL_REVISION_ID"], POOLS["china"])
    return verified(root) if dal else independent(root)


def check_mode(mode):
    keys = ("PILOT_ETF_DAL_ROOT", "PILOT_ETF_DAL_REVISION_ID", "ETF_RECEIPT_SHA256")
    if mode in ("local", "cne"):
        if mode == "cne" and not os.environ.get("CNE_CONFIG"):
            raise ValueError("Set CNE_CONFIG to the dedicated ETF lake configuration.")
        if not all(os.environ.get(key) for key in keys):
            raise ValueError("Set the three local input variables in china/README.md.")
        return
    if mode != "synthetic" or any(key in os.environ for key in keys):
        raise ValueError("Select local mode or clear local settings for the synthetic lesson.")
    print("Synthetic weekdays only")


def lesson(mode, *, dal):
    from sample import dal_sample, fixture

    check_mode(mode)
    if mode == "cne":
        raise ValueError("Use the explicit native and plugin cells in 02 and 03.")
    if mode == "local":
        return load(dal=dal)
    return dal_sample("china") if dal else fixture("china")
