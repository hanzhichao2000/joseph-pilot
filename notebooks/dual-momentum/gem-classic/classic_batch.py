"""Prepare explicit DAL research inputs and run the installed Mini Batch API."""

import importlib.util
from datetime import UTC, date, datetime, time
from functools import partial
from pathlib import Path
from zoneinfo import ZoneInfo

import exchange_calendars as xc
import pandas as pd
import yaml
from classic_data import read_panel, require_formal_account
from joseph_dal import (
    CoverageCell,
    role_from_preflight_manifest,
    select_preflight,
    write_bundle_manifest,
)
from joseph_dal.row_provider import RowProviderFactory, RowProviderSpec
from joseph_dal.row_registration import register_row_provider
from joseph_dal.schemas import default_registry
from joseph_mini.batch import run_batch, runtime_context
from joseph_mini.batch_config import load_config
from joseph_mini.batch_results import read_results

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("action_research", HERE.parent / "action_research.py")
actions = importlib.util.module_from_spec(spec)
spec.loader.exec_module(actions)

# Each file-only declaration describes the same fields on publication and replay.
ROLES = {
    "spot-bar": ("open high low close volume asset_type tradable", "close"),
    "trading-calendar": ("is_trading", "is_trading"),
    "security-status": ("listing_date listed tradable", ""),
    "corporate-action": (
        "event_id event_type publication_date ex_date payment_date cash_dividend conversion_ratio",
        "event_type publication_date ex_date payment_date cash_dividend conversion_ratio",
    ),
}


def provider_id(role):
    return "simulation_" + role.replace("-", "_")


def row_spec(role, scenario, rows=None):
    fields, clocks = ROLES[role]

    def key(row):
        return CoverageCell(role, row["day"], row.get("symbol"))

    def fetch(cells):
        if rows is None:
            raise RuntimeError("No fetch allowed during pinned replay")
        return (r for r in rows if key(r) in cells)

    return RowProviderSpec(
        provider_id=provider_id(role),
        capability_id=role,
        fields=tuple(fields.split()),
        pit_fields=tuple(clocks.split()),
        cell_key=key,
        fetch=fetch,
        source_identity=f"simulation.{role}.{scenario}",
        transports=("file",),
        supported_intervals=(),
    )


DAL_PROVIDERS = {
    provider_id(role): RowProviderFactory(provider_id(role), role, partial(row_spec, role))
    for role in ROLES
}


def settings(source):
    cfg = yaml.safe_load((HERE / "batch.yaml").read_text())
    study = yaml.safe_load((HERE / "study.yaml").read_text())
    warmup = min(m["start"] for m in cfg["dal"]["providers"]["tiingo"]["mappings"])
    if source == "example":
        cfg["end"] = study["example"]["end"]
    (strategy,) = cfg["strategies"]
    symbols = list(strategy["params"]["roles"].values())
    # Replay the admitted four-role scenario instead of fetching during settlement.
    cfg["plugins"] = ["classic_batch"]
    del cfg["dal"]
    return cfg, study, symbols, warmup


def _history(source, manifest, cfg, study, symbols, warmup, account_mode):
    rules = study["research"]
    cal = xc.get_calendar("XNYS", start=rules["calendar_start"], end=rules["calendar_end"])
    sessions = cal.sessions_in_range(warmup, cfg["end"])
    # Historical manifests bind the complete declared demand, even for a shorter run.
    if source == "example":
        input_sessions = sessions
    else:
        declared = yaml.safe_load((HERE / "batch.yaml").read_text())
        input_end = max(m["end"] for m in declared["dal"]["providers"]["tiingo"]["mappings"])
        input_sessions = cal.sessions_in_range(warmup, input_end)
    bars, receipt = read_panel(symbols, input_sessions, source, manifest)
    bars = {field: panel.loc[sessions] for field, panel in bars.items()}
    print("Input preflight:", receipt["pilot_preflight"])
    print("Selected run sessions:", len(sessions))
    print(
        "Execution fee scenario (basis points per side):",
        cfg["trading_gateway"]["params"]["commission_bp"],
    )
    if account_mode == "formal":
        require_formal_account(receipt)
    if source != "example" and (
        receipt["read_policy"] != "strict_local"
        or receipt["strict_local_zero_host_live"] is not True
    ):
        raise ValueError("A strict local revision is required")
    (record,) = receipt["revisions"]
    digest = record["record"]["content_digest"]
    if source == "example":
        # Simulate one ex-date drop. Leave the synthetic total-return series intact.
        for field in ("open", "high", "low", "close"):
            bars[field].loc[str(study["example"]["distribution_day"]) :, symbols[:3]] *= (
                1 - study["example"]["distribution_fraction"]
            )
    return cal, bars, digest


def _scenario(bars, cal, digest, rules):
    sessions = cal.sessions.strftime("%Y-%m-%d").tolist()
    split = rules["conversion"]
    rows = []
    for symbol in sorted(bars["close"], key=lambda s: s.split(".")[-1]):
        for day, raw, adj in zip(
            bars["close"].index.date, bars["close"][symbol], bars["adj_close"][symbol], strict=True
        ):
            ratio = split["ratio"] if (symbol, day) == (split["symbol"], split["date"]) else 1
            rows.append(
                {
                    "symbol": symbol,
                    "date": str(day),
                    "close": raw,
                    "adjusted_close": adj,
                    "conversion_ratio": ratio,
                }
            )
    derive = partial(actions.derive, rows, input_digest=digest, sessions=sessions)
    events, warnings = derive(tolerance=rules["tolerance"])
    plans, info = actions.payment_scenarios(events, sessions)
    info["warnings"] = warnings
    info["sensitivity"] = {t: len(derive(tolerance=t)[0]) for t in rules["sensitivity"]}
    info["events"] = [{**e, **p} for e, p in zip(events, plans, strict=True)]
    info["input_digest"] = digest
    return info


def _rows(cfg, study, bars, cal, info):
    zone = ZoneInfo(cfg["timezone"])
    sessions = {d: t.to_pydatetime() for d, t in zip(cal.sessions.date, cal.closes, strict=True)}
    result = {role: [] for role in ROLES}

    def append(role, day, clocks, **values):
        stamp = sessions.get(day) or datetime.combine(
            day, time.fromisoformat(cfg["trading_sessions"]["windows"][0]["end"]), tzinfo=zone
        ).astimezone(UTC)
        result[role].append(
            dict(
                day=day,
                timestamp=stamp,
                known_at=stamp,
                field_known_at=dict.fromkeys(clocks.split(), stamp),
                **values,
            )
        )

    for day in pd.date_range(study["research"]["calendar_start"], cfg["end"]).date:
        append("trading-calendar", day, "is_trading", is_trading=day in sessions)
    fields = ["open", "high", "low", "close", "volume"]
    for symbol in bars["close"]:
        raw = pd.DataFrame({f: bars[f][symbol] for f in fields})
        for stamp, values in raw.to_dict("index").items():
            append(
                "spot-bar",
                stamp.date(),
                "close",
                symbol=symbol,
                subject=symbol,
                asset_type="ETF",
                tradable=True,
                **values,
            )
            append(
                "security-status",
                stamp.date(),
                "listing_date listed tradable",
                symbol=symbol,
                listing_date=raw.index[0].date(),
                listed=True,
                tradable=True,
            )
    for event in info["events"]:
        ex = date.fromisoformat(event["ex_date"])
        append(
            "corporate-action",
            ex,
            "event_type publication_date cash_dividend",
            symbol=event["symbol"],
            event_id=event["event_id"],
            event_type="dividend",
            conversion_ratio=1.0,
            publication_date=ex,
            ex_date=ex,
            payment_date=date.fromisoformat(event["payment_date"]),
            cash_dividend=event["cash_dividend"],
        )
    split = study["research"]["conversion"]
    if split["date"] <= cfg["end"]:
        append(
            "corporate-action",
            split["date"],
            "event_type publication_date conversion_ratio",
            symbol=split["symbol"],
            event_id="bil-conversion",
            event_type="split",
            cash_dividend=0.0,
            payment_date=None,
            missing=["payment_date"],
            publication_date=split["date"],
            ex_date=split["date"],
            conversion_ratio=split["ratio"],
            round_up=False,
        )
    return result


def prepare(root, source="example", manifest=None, account_mode="research", end=None):
    if account_mode not in {"research", "formal"}:
        raise ValueError("Expected account_mode research or formal")
    cfg, study, symbols, warmup = settings(source)
    if end is not None:
        if not pd.Timestamp(cfg["start"]) <= pd.Timestamp(end) <= pd.Timestamp(cfg["end"]):
            raise ValueError("End must lie within the configured study window")
        cfg["end"] = pd.Timestamp(end).date()
    cal, bars, digest = _history(source, manifest, cfg, study, symbols, warmup, account_mode)
    info = _scenario(bars, cal, digest, study["research"])
    scenario = info["scenario_digest"]
    roles = {}
    for role, rows in _rows(cfg, study, bars, cal, info).items():
        definition = row_spec(role, scenario, rows)
        name = definition.provider_id
        reg = register_row_provider(definition, registry=default_registry())
        _, result = select_preflight(
            {definition.cell_key(row) for row in rows},
            [name],
            {name: reg},
            work_dir=root / role,
            provider_settings={name: {"location": str(root / "inputs")}},
            persist_manifest=False,
        )
        roles[role] = role_from_preflight_manifest(result.manifest)
    bundle = write_bundle_manifest(root / "bundle.json", roles)
    cfg["dal"] = {
        "manifest": {"path": str(bundle.path), "sha256": bundle.sha256},
        "sources": {role: [provider_id(role)] for role in ROLES},
        "providers": {provider_id(role): {"scenario": scenario} for role in ROLES},
        "research_inputs": {
            "source": "research-derived",
            "reason": f"{source} raw, simulated notices, assumed payment and tradability",
            "scope": digest,
            "manifest_sha256": bundle.sha256,
        },
    }
    path = root / "batch.yaml"
    path.write_text(yaml.safe_dump(cfg))
    return path, bars, info


def execute(path, output):
    config = load_config(path)
    run_batch(config, base_dir=path.parent, output=output, runtime=runtime_context(config))
    return {k: t.to_pandas() for k, t in read_results(output).instances["Rotation"].tables.items()}
