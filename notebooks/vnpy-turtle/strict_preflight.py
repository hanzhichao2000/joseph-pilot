"""Prepare the fixed daily strategy against an explicit local Lake bundle only."""

import argparse
import hashlib
import json
import os
import tempfile
from datetime import date, datetime, time, timedelta
from importlib.metadata import version
from pathlib import Path

import yaml
from batch_review import WINDOWS, require
from joseph_dal import CoverageCell, ManifestRef
from joseph_dal.schemas import default_registry
from joseph_mini.batch import run_batch
from joseph_mini.batch_config import BatchConfig
from joseph_mini.futures_terms import FuturesTerms
from lake_compare import check_calendar, visible
from lesson import config
from turtle_batch import CAL, CAT, DAILY, TERMS, DailyTurtle, preparation_days
from turtle_scenario import MODE, PRODUCT, SYMBOL, ZONE

KEYS = {CAL: None, DAILY: SYMBOL, CAT: PRODUCT, TERMS: None}
STAGES = ("calendar-planning", "decision-clock", "demand-admission", "execution-cost-admission")


def read_roles(ref):
    raw = ref.path.read_bytes()
    require(hashlib.sha256(raw).hexdigest() == ref.sha256, "bundle digest mismatch")
    bundle = json.loads(raw)
    require(set(bundle) == {"version", "roles"} and bundle["version"] == 1, "expected v1 bundle")
    roles = bundle["roles"]
    require(isinstance(roles, dict), "expected bundle roles")
    for cap in KEYS:
        require(cap in roles, f"missing {cap}")
        require(set(roles[cap]) == {"root", "pin", "scope"}, f"{cap}: expected snapshot role")
    require(roles.keys() == KEYS.keys(), "unexpected bundle role")
    return roles


def local_factories():
    for package, expected in (
        ("joseph-mini", "0.6.13"),
        ("joseph-dal", "0.4.10"),
        ("joseph-dal-lake", "0.1.8"),
    ):
        require(version(package) == expected, f"unsupported {package} version")
    from joseph_dal_lake import DAL_PROVIDERS

    return DAL_PROVIDERS


def read_role(cap, role, settings, factory, dates):
    cells = frozenset(CoverageCell(cap, d, KEYS[cap]) for d in dates)
    scope = role["scope"]
    expected = [{"capability_id": cap, "day": d.isoformat(), "symbol": KEYS[cap]} for d in dates]
    require(
        isinstance(scope, list) and sorted(scope, key=lambda item: item["day"]) == expected,
        f"{cap}: wrong fixed scope",
    )
    spec = factory.create(**settings)
    require(
        spec.transports == ("file",)
        and spec.evidence_type == "snapshot"
        and spec.evidence_ref == settings
        and spec.capability_id == cap,
        f"{cap}: expected file-only snapshot binding",
    )
    result = spec.fetch(cells)
    rows = [r for r in result.rows if cap == CAL or r.get("symbol") == SYMBOL]
    require(sorted(r["day"] for r in rows) == dates, f"{cap}: incomplete or ambiguous coverage")
    schema = default_registry().for_capability(cap)
    fields = schema.pit_fields
    if cap == TERMS:
        fields = (*schema.required_fields, "margin_rate_long", "margin_rate_short")
    contract = config()["contract"]
    for row in rows:
        require(all(row.get(key) is not None for key in fields), f"{cap}: missing required field")
        require(
            visible(row, fields) and row.get("availability_basis") != "assumed",
            f"{cap}: missing or late visibility on {row['day']}",
        )
        if cap in (CAT, DAILY):
            require(row["product"] == PRODUCT, "wrong product")
        if cap == CAT:
            cell = CoverageCell(CAT, row["day"], PRODUCT)
            stamp = result.completeness.get(cell)
            require(
                stamp is not None and stamp <= datetime.combine(row["day"], time(15), ZONE),
                "missing or late catalog completeness",
            )
            require(
                row["multiplier"] == contract["size"] and row["tick_size"] == contract["tick"],
                "contract metadata differs from study",
            )
    return rows


def fixed_config(window, ref):
    require(
        MODE == "synthetic" and not os.getenv("TURTLE_PIN_MANIFEST_SHA256"),
        "clear the teaching mode and signal receipt for standalone preparation",
    )
    roles = read_roles(ref)
    factories = local_factories()
    doc = yaml.safe_load(Path(__file__).with_name("batch.yaml").read_text())
    require(
        set(doc)
        == {
            "plugins",
            "start",
            "end",
            "dal",
            "accounts",
            "strategies",
            "portfolios",
            "trading_gateway",
        }
        and doc["plugins"] == ["turtle_batch"]
        and doc["portfolios"] == [{"id": "turtle", "klass": "ActiveEqualNotional"}]
        and doc["trading_gateway"]["klass"] == "NaiveBarGateway"
        and doc["strategies"]
        == [
            {
                "id": "breakout",
                "klass": "DailyTurtle",
                "portfolio": "turtle",
                "accounts": ["funded"],
                "params": {"primary_instrument": SYMBOL},
            }
        ]
        and doc["accounts"]
        == [
            {"id": "funded", "initial_capital": config()["capital"], "margin_class": "speculative"}
        ],
        "unexpected fixed strategy or account",
    )
    gateway = doc["trading_gateway"]["params"]
    require(
        DailyTurtle.products == (PRODUCT,)
        and DailyTurtle.clock == DAILY
        and DailyTurtle.warmup_sessions == 1
        and config()["warmup"] == 60
        and gateway["bar_class"] == "daily"
        and gateway["post_close_time"] == "15:00"
        and gateway["fill_timing"] == DailyTurtle.decision_timing == "next_close",
        "unexpected daily schedule",
    )
    start, end, count = WINDOWS[window]
    first, last = date.fromisoformat(start), date.fromisoformat(end)
    dates = [first + timedelta(days=i) for i in range((last - first).days + 1)]
    sources, providers, rows = {}, {}, {}
    # Resolve the calendar before constructing the session scopes.
    for cap in (CAL, DAILY, CAT, TERMS):
        role = roles[cap]
        name = "lake_" + cap.replace("-", "_")
        sources[cap] = [name]
        require(isinstance(role["root"], str) and role["root"].strip(), f"{cap}: missing root")
        root = (ref.path.parent / role["root"]).resolve(strict=True)
        settings = providers[name] = {"root": str(root), "pin": role["pin"]}
        rows[cap] = read_role(cap, role, settings, factories[name], dates)
        if cap == CAL:
            check_calendar(rows[CAL], start, end)
            dates = sorted(r["day"] for r in rows[CAL] if r["is_trading"])
            require(
                len(dates) == count and dates[0] == first and dates[-1] == last,
                "incomplete fixed calendar",
            )
    terms = FuturesTerms(rows[CAT], rows[TERMS], doc["accounts"][0]["margin_class"])
    for day in dates:
        terms.validate(day, SYMBOL, datetime.combine(day, time(15), ZONE))
    doc.update(
        start=dates[1].isoformat(),
        end=end,
        plugins=["turtle_batch", "joseph_dal_lake"],
        dal={
            "sources": sources,
            "providers": providers,
            "cache_dir": "cache",
            "manifest": {"path": str(ref.path), "sha256": ref.sha256},
        },
    )
    return BatchConfig.model_validate(doc), dates


def prepare(window, path, sha256):
    ref = ManifestRef(Path(path).resolve(strict=True), sha256)
    cfg, days = fixed_config(window, ref)
    with tempfile.TemporaryDirectory(prefix="turtle-prepare-") as folder:
        token = preparation_days.set(days)
        try:
            report = run_batch(cfg, base_dir=Path(folder), prepare_only=True)
        finally:
            preparation_days.reset(token)
    return summarize(report, ref, days)


def summarize(report, ref, days):
    if report["status"] != "prepared":
        failed = [s["name"] for s in report["stages"] if s["status"] != "completed"]
        raise ValueError(f"Mini preparation incomplete at {failed}")
    require(
        report["read_policy"] == "strict_local"
        and report["deferred"] == []
        and report["stages"] == [{"name": name, "status": "completed"} for name in STAGES],
        "incomplete strict preparation",
    )
    counters = report["source_counters"]
    require(
        counters["measured"] is True
        and all(
            counters[k] == 0
            for k in ("attempts", "live_client_constructions", "dispatches", "observed_dispatches")
        ),
        "unexpected source activity",
    )
    caps = report["capabilities"]
    counts = {
        CAL: (days[-1] - days[0]).days + 1,
        DAILY: len(days),
        CAT: len(days) - 1,
        TERMS: len(days) - 1,
    }
    require(
        caps.keys() == KEYS.keys()
        and all(
            caps[k]["status"] == "completed" and caps[k]["cells"] == n and caps[k]["revisions"]
            for k, n in counts.items()
        ),
        "unexpected admission",
    )
    require(
        report["window"] == {"start": days[1].isoformat(), "end": days[-1].isoformat()},
        "wrong prepared window",
    )
    return {
        **{key: report[key] for key in ("window", "status", "read_policy", "stages", "deferred")},
        "bundle_sha256": ref.sha256,
        "cells": counts,
        "framework_warmup": days[0].isoformat(),
        "indicator_warmup": config()["warmup"],
        "historical_execution": "not verified",
        "primary_instrument": SYMBOL,
        "margin_class": "speculative",
        "fill_timing": "next_close",
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("window", choices=WINDOWS)
    parser.add_argument("--bundle", required=True)
    parser.add_argument("--sha256", required=True)
    args = parser.parse_args()
    try:
        summary = prepare(args.window, args.bundle, args.sha256)
    except (ValueError, OSError, KeyError, TypeError, ImportError, RuntimeError) as exc:
        parser.error(str(exc))
    print(json.dumps(summary))
