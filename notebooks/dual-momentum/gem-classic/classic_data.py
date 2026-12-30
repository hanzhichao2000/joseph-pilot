"""Read a complete four-fund panel through installed DAL components."""

import json
from importlib.metadata import entry_points, version
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import pandas as pd
from joseph_dal import CoverageCell, discover_batch_providers, select_preflight
from joseph_dal.row_provider import RowProviderSpec
from joseph_dal.row_registration import register_row_provider
from joseph_dal.schemas import default_registry
from joseph_dal.streaming import open_stream

FIELDS = ("open", "high", "low", "close", "volume", "adj_close")


def _example(symbols, sessions):
    # Match the illustrative cycles in lesson 02. The synthetic panel stays in memory.
    t = np.arange(len(sessions))[:, None]
    change = 0.00015 + 0.001 * np.sin(t / 151 + np.arange(4))
    change[:, 3] = 0.00007
    close = 100 * np.exp(change.cumsum(axis=0))
    opening = close * (1 + 0.002 * np.cos(t))
    dates = dict(zip(sessions.date, range(len(sessions)), strict=True))

    def fetch(cells):
        for cell in cells:
            i, j = dates[cell.day], symbols.index(cell.symbol)
            price, first = float(close[i, j]), float(opening[i, j])
            yield {
                "day": cell.day,
                "symbol": cell.symbol,
                "availability_basis": "assumed",
                "open": first,
                "high": max(price, first),
                "low": min(price, first),
                "close": price,
                "adj_close": price,
                "volume": 1000,
            }

    spec = RowProviderSpec(
        provider_id="example_daily",
        capability_id="spot-bar",
        fields=FIELDS,
        pit_fields=(),
        cell_key=lambda row: CoverageCell("spot-bar", row["day"], row["symbol"]),
        fetch=fetch,
        cache_default=False,
        source_identity="example.daily.cycles.v1",
    )
    return spec.provider_id, register_row_provider(spec, registry=default_registry())


def _installed(source, symbols, sessions, directory):
    if source == "ifind":
        name = "ifind_spot_daily_bars"
        (entry,) = entry_points(group="joseph_dal.providers", name=name)
        from joseph_dal_ifind import spot_v2

        if entry.load() is not spot_v2.DAL_PROVIDERS[name]:
            raise ValueError("Unexpected iFinD registration")
        providers = discover_batch_providers(
            [spot_v2], provider_ids={name}, schemas=default_registry(), controlled=True
        )
        return name, providers[name]
    if source != "tiingo":
        raise ValueError("Expected ifind, tiingo or example")
    from joseph_api import resolve_auth
    from joseph_dal_tiingo import InstrumentMapping, TiingoProvider
    from joseph_dal_tiingo.cache import row_provider

    mappings = [
        InstrumentMapping(s, s.split(".")[-1], sessions[0].date(), sessions[-1].date())
        for s in symbols
    ]
    # The installed row reader requires a provider even for strict local replay.
    offline = resolve_auth(
        TiingoProvider.auth,
        explicit={"token": "offline"},
        environment={},
        home=directory,
        xdg_config_home=str(directory),
    )
    spec = row_provider(TiingoProvider(offline), mappings, enable_persistent_cache=True)
    return spec.provider_id, register_row_provider(spec, registry=default_registry())


def validate_rows(rows, symbols, sessions, require_clock=False):
    """Validate the exact daily grid and report the first malformed key."""
    expected = {(d.date(), s) for d in sessions for s in symbols}
    counts = {}
    for row in rows:
        key = (pd.Timestamp(row["day"]).date(), row["symbol"])
        counts[key] = counts.get(key, 0) + 1
    duplicates = sorted(k for k, count in counts.items() if count > 1)
    missing = sorted(expected - counts.keys())
    extra = sorted(counts.keys() - expected)
    for kind, keys in (("duplicate", duplicates), ("missing", missing), ("unexpected", extra)):
        if keys:
            raise ValueError(f"{kind} symbol/session {keys[0]} (count={len(keys)})")
    for row in sorted(rows, key=lambda r: (r["day"], r["symbol"])):
        if require_clock:
            clock = row.get("timestamp") or row.get("known_at")
            try:
                parsed = pd.Timestamp(clock) if clock is not None else pd.NaT
            except (TypeError, ValueError) as error:
                raise ValueError(f"invalid clock at {(row['day'], row['symbol'])}") from error
            if pd.isna(parsed) or parsed.tzinfo is None:
                raise ValueError(f"missing or invalid clock at {(row['day'], row['symbol'])}")
        for field in FIELDS:
            value = row.get(field)
            if (
                value is None
                or not np.isfinite(value)
                or (value < 0 if field == "volume" else value <= 0)
            ):
                raise ValueError(f"invalid {field} at {(row['day'], row['symbol'])}")
        for field in ("open", "close"):
            if not row["low"] <= row[field] <= row["high"]:
                raise ValueError(f"{field} outside daily range at {(row['day'], row['symbol'])}")
    return len(expected)


def validate_manifest_demand(document, symbols, sessions):
    """Reject a mismatched declared demand before DAL replay, with the first key."""
    demand = document.get("demand")
    if not isinstance(demand, list):
        raise TypeError("Manifest is missing its declared demand")
    counts = {}
    for item in demand:
        if item.get("capability_id") != "spot-bar":
            raise ValueError("Manifest contains a non-spot-bar demand")
        key = (pd.Timestamp(item["day"]).date(), item["symbol"])
        counts[key] = counts.get(key, 0) + 1
    expected = {(d.date(), symbol) for d in sessions for symbol in symbols}
    for kind, keys in (
        ("duplicate", sorted(k for k, value in counts.items() if value > 1)),
        ("missing", sorted(expected - counts.keys())),
        ("unexpected", sorted(counts.keys() - expected)),
    ):
        if keys:
            raise ValueError(f"manifest {kind} symbol/session {keys[0]} (count={len(keys)})")


def account_input_gaps(rows, source):
    """Report missing observed account inputs; do not turn defaults into facts."""
    ordered = sorted(rows, key=lambda r: (r["day"], r["symbol"]))
    gaps = {}
    if source != "example":
        for field in ("dividend", "split", "payment"):
            absent = [
                r for r in ordered if r.get(field) is None or field in (r.get("missing") or [])
            ]
            if absent:
                gaps[field] = {
                    "count": len(absent),
                    "first": [str(absent[0]["day"]), absent[0]["symbol"]],
                }
        # The spot reader's tradable flag is a provider default, not an observed status role.
        if ordered:
            gaps["security_status"] = {
                "count": len(ordered),
                "first": [str(ordered[0]["day"]), ordered[0]["symbol"]],
            }
    return gaps


def require_formal_account(receipt):
    """Fail closed until observed security status and corporate actions are bound."""
    audit = receipt.get("pilot_preflight", {})
    if audit.get("source") == "example":
        raise ValueError("Synthetic inputs cannot be used for a formal account")
    gaps = audit.get("account_role_gaps")
    if gaps is None:
        raise ValueError("Account input preflight was not performed")
    if gaps:
        field = min(gaps)
        raise ValueError(f"Unverified account role {field}: {gaps[field]}")


def read_panel(symbols, sessions, source="example", manifest_path=None):
    """Replay one authorized revision, or run an isolated synthetic DAL example."""
    if (source == "example") != (manifest_path is None):
        raise ValueError("Supply both a historical source and its manifest, or neither")
    demand = {CoverageCell("spot-bar", d, s) for d in sessions.date for s in symbols}
    with TemporaryDirectory() as tmp:
        directory = Path(tmp)
        if source == "example":
            name, registration = _example(symbols, sessions)
            options = {}
        else:
            name, registration = _installed(source, symbols, sessions, directory)
            document = json.loads(Path(manifest_path).read_text())
            validate_manifest_demand(document, symbols, sessions)
            options = {"manifest": document, "read_policy": "strict_local"}
            if source == "tiingo":
                options["provider_settings"] = {name: {"cache": True}}
        _, result = select_preflight(
            demand,
            [name],
            {name: registration},
            work_dir=directory / "work",
            persist_manifest=False,
            **options,
        )
        if source == "example":
            rows = [row for _, row in result.events()]
        else:
            stream = open_stream(result.revisions, "spot-bar", registration.provider)
            try:
                rows = list(iter(stream.next, None))
            finally:
                stream.close()
        receipt = result.manifest
    count = validate_rows(rows, symbols, sessions, require_clock=source != "example")
    receipt = dict(receipt)
    receipt["pilot_preflight"] = {
        "source": source,
        "versions": {
            name: version(name)
            for name in ("joseph-dal", "joseph-api")
            + (("joseph-dal-ifind",) if source == "ifind" else ())
        },
        "rows": count,
        "sessions": len(sessions),
        "first": str(sessions[0].date()),
        "last": str(sessions[-1].date()),
        "fields": list(FIELDS),
        "zero_volume": sum(r["volume"] == 0 for r in rows),
        "rows_without_clock": sum(
            r.get("timestamp") is None and r.get("known_at") is None for r in rows
        ),
        "account_role_gaps": account_input_gaps(rows, source),
    }
    frame = pd.DataFrame(rows)
    frame["day"] = pd.to_datetime(frame.day)
    panel = {
        f: frame.pivot(index="day", columns="symbol", values=f)[symbols].astype(float)
        for f in FIELDS
    }
    for field, values in panel.items():
        if (
            not np.isfinite(values).all().all()
            or (values < 0 if field == "volume" else values <= 0).any().any()
        ):
            raise ValueError(f"Invalid {field}")
    if not all(frame.index.equals(sessions) for frame in panel.values()):
        raise ValueError("Unexpected session index")
    for side in ("open", "close"):
        if ((panel[side] > panel["high"]) | (panel[side] < panel["low"])).any().any():
            raise ValueError("Price outside daily range")
    return panel, receipt
