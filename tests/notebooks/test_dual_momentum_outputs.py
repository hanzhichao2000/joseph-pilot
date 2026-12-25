"""Readers should see a complete example without starting a kernel."""

import hashlib
import json
import re
from bisect import bisect_left
from datetime import date
from decimal import ROUND_CEILING, ROUND_FLOOR, Decimal
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

CHINA = Path(__file__).resolve().parents[2] / "notebooks/dual-momentum/china-etf"
POOL = ["SSE.510050", "SSE.510300", "SSE.510500", "SSE.512100"]
STRATEGIES = ["Top1", "Top2_equal", "Top2_inverse_vol"]
BENCHMARKS = ["Equal weight", *POOL]
INSTANCES = [*STRATEGIES, "Equal_weight", *POOL]
PLUGINS = ["joseph_dal_cnequity"]


@pytest.mark.parametrize("market", ["china", "gem"])
def test_dual_momentum_notebooks_save_executed_examples(market, monkeypatch):
    monkeypatch.syspath_prepend(
        str(Path(__file__).resolve().parents[2] / "notebooks/dual-momentum")
    )
    from symbol_identity import CHINA_POOL

    root = (
        Path(__file__).resolve().parents[2]
        / "notebooks/dual-momentum"
        / ("china-etf" if market == "china" else market)
    )
    paths = sorted(root.glob("*.ipynb"))
    assert [p.name[:2] for p in paths] == ["01", "02", "03", "04", "05"]
    reconciliations = []
    reports = []
    for path in paths:
        cells = json.loads(path.read_text())["cells"]
        code = [cell for cell in cells if cell["cell_type"] == "code"]
        outputs = [out for cell in code for out in cell["outputs"]]
        if market == "china" and path.name.startswith(("04", "05")):
            display = json.dumps(outputs)
            assert "spot-bar: cnequity_daily" in display
            assert "trading-calendar: cnequity_calendar" in display
        if path.name.startswith("05"):
            assert len(code) == 5
            assert code[0]["execution_count"] == 1 and code[0]["outputs"]
            if market == "gem":
                assert all(not cell["outputs"] for cell in code[1:])
            else:
                assert [cell["execution_count"] for cell in code] == [1, 2, 3, 4, 5]
                assert any("image/png" in out.get("data", {}) for out in outputs)
            assert "redirect_stdout(StringIO())" in "".join(code[2]["source"])
            steps = (
                "batch.show_config(",
                "batch.run(",
                "batch.read_results(",
                "performance(",
                "report.plot(",
            )
            for cell, step in zip(code, steps, strict=True):
                source = "".join(cell["source"])
                assert step in source
                assert not any(
                    term in source
                    for term in (
                        "subprocess",
                        "cash_daily",
                        "to_csv",
                        "savefig",
                        "raise RuntimeError",
                    )
                )
            continue
        # GEM 04 requests Tiingo and runs the Batch in memory like 05, so it saves no outputs.
        saved = not (market == "gem" and path.name.startswith("04"))
        if saved:
            counts = list(range(1, len(code) + 1))
            assert [cell["execution_count"] for cell in code] == counts, path
            assert all(out["output_type"] != "error" for out in outputs), path
            assert any("image/png" in out.get("data", {}) for out in outputs), path
        else:
            assert not outputs and all(cell["execution_count"] is None for cell in code), path
        tables = ["".join(o.get("data", {}).get("text/plain", [])) for o in outputs]
        if path.name.startswith("05"):
            continue
        headings = [
            line.strip()
            for cell in cells
            if cell["cell_type"] == "markdown"
            for line in cell["source"]
            if line.startswith(("## 1 ·", "## 2 ·", "## 3 ·"))
        ]
        stages = ("Factor signal", "Simplified trading", "End-to-end trading")
        assert len(headings) == 3 and all(
            stage in heading for stage, heading in zip(stages, headings, strict=True)
        ), path
        source = "".join("".join(cell["source"]) for cell in code)
        assert "copilot" not in source.lower(), path
        if market == "gem":
            assert "gem_history" in source and "fixture(" not in source
            assert "synthetic" not in source.lower()
            if path.name.startswith(("03", "04")):
                assert "provider.daily(symbols=symbols, days=days, include_actions=True)" in source
                if path.name.startswith("04"):
                    assert "daily(ticker)" not in source
        if path.name.startswith("02"):
            assert "from joseph_" not in source and "from reference import run" in source
        if path.name.startswith("03"):
            assert "from joseph_dal" in source and "from reference import run" in source
            assert "from joseph_mini" not in source
        if path.name.startswith("04"):
            assert "from joseph_alpha." in source
            if market == "china":
                assert "TopK(" in source and "InverseVolatility(" in source
                assert "rule.select(" in source and "portfolio.allocate(" in source
                assert "revisions_root=frozen" in source
                assert 'dal["revisions"]["spot-bar"]' in source
                assert 'dal["expected_records"]["spot-bar"]' in source
                assert "CnequityDailyBatchProvider" not in source
                assert "daily_adapter(" in source and "open_stream(" in source
                assert "redirect_stdout(StringIO())" in source
                visible = json.dumps(outputs)
                assert "Configuration" in visible and "session coverage checked" in visible
                assert "joseph-batch-" not in visible
            assert "from joseph_mini.experimental.analytics import" in source
            assert "from joseph_mini import notebook as batch" in source
            assert all(
                call in source
                for call in (
                    "batch.run(",
                    "batch.read_results(",
                    "evaluate_factor(",
                    "evaluate_portfolio(",
                    "evaluate_equal_weight(",
                    "evaluate_nav(",
                )
            )
            assert not any(
                retired in source
                for retired in ("run_cash_plans(", "run_cash_batch(", "run_equal_weight(")
            )
            assert not any(
                module in source for module in ("from reference", "from compare", "from metrics")
            )
            assert "Change in P&L" not in str(outputs)
        elif not path.name.startswith("01"):
            (reconciliation,) = [t for t in tables if "Change in P&L" in t]
            assert "Target weights" in reconciliation and "Account with fees" in reconciliation
            reconciliations.append(reconciliation.split())
        if saved and not path.name.startswith("01"):
            if market == "china":
                assert "chart(values, drawdowns, main)" in source
                for marker in ("Mean Rank IC", "Total return (%)", "Calendar year (%)"):
                    for table in tables:
                        if marker in table:
                            assert all(
                                name in table for name in ("Top1", "Top2 equal", "Top2 inverse vol")
                            )

            text = "\n".join(tables)
            # Compare the same ETFs even when the engine uses exchange-prefixed symbols.
            if market == "china" and path.name.startswith("04"):
                for symbol, ticker in CHINA_POOL.items():
                    assert symbol in text
                    tables = [table.replace(symbol, ticker) for table in tables]
                text = "\n".join(tables)
            # Both gross and funded results must match the independent path.
            rows = [
                line.split() for line in text.splitlines() if line.startswith("Total return (%)")
            ]
            assert len(rows) == 2, path
            assets = (
                ("SPY", "ACWX", "AGG")
                if market == "gem"
                else ("510050.SH", "510300.SH", "510500.SH", "512100.SH")
            )
            width = 7 if market == "china" else 5
            assert len(rows[0]) == width and len(rows[1]) == width + len(assets)
            # Compare the full displayed signal, both risk tables and annual results.
            markers = ("Mean Rank IC", "Total return (%)", "Calendar year (%)")
            reports.append([t.split() for t in tables if any(key in t for key in markers)])
            assert len(reports[-1]) == 4
            assert all(asset in text for asset in assets)
            messages = "".join("".join(o.get("text", [])) for o in outputs)
            assert all(
                stage in messages
                for stage in (
                    "Ranking and full rule",
                    "Exact-weight return",
                    "Funded return and downside",
                )
            )
            if path.name.startswith("03"):
                assert "All funded benchmark paths agree" in messages
            assert all(key in text for key in ("Sharpe", "Calmar", "Equal weight")), path
            assert all(str(year) in text for year in range(2015, 2025)), path
            assert "synthetic" not in json.dumps(cells).lower(), path
            assert not any(
                key in str(outputs) for key in ("trade_date", "<th>shares</th>", "<th>close</th>")
            )
        elif market == "china":
            assert "load_with_receipt" in source and "require_replayable=True" in source
            assert "window.dropna(axis=1)" in source
            assert "synthetic" not in json.dumps(cells).lower() and "fixture(" not in source
            output = "".join("".join(o.get("text", [])) for o in outputs)
            assert "signal cutoff 2014-12-31" in output
            assert "earliest trade 2015-01-05" in output
            assert "Account P&L" in output
    # China compares 02, 03 and the saved 04; GEM compares 02 and 03 (04 saves no outputs).
    assert len(reports) == (3 if market == "china" else 2)
    assert all(report == reports[0] for report in reports)
    assert all(table == reconciliations[0] for table in reconciliations[1:])


def _calendar():
    """XSHG sessions from the 2014 warm-up through the valuation window."""
    import exchange_calendars as xc

    calendar = xc.get_calendar("XSHG", start="2014-01-01", end="2024-12-31")
    days = [day.date() for day in calendar.sessions]
    split = date(2015, 1, 1)
    return [day for day in days if day < split], [day for day in days if day >= split]


LATE_LISTING = {"SSE.512100": date(2016, 11, 4)}
CLOCK = {"at": "trading_day_close", "every_trading_days": 5}
ONCE = {**CLOCK, "once_when_ready": True}


def test_china_batch_notebook_reads_unified_results():
    path = CHINA / "05_joseph_batch.ipynb"
    cells = json.loads(path.read_text())["cells"]
    code = [cell for cell in cells if cell["cell_type"] == "code"]
    source = "".join("".join(cell["source"]) for cell in code)
    config = (CHINA / "batch.yaml").read_text()
    settings = yaml.safe_load(config)
    assert len(code) == 5
    for cell, call in zip(
        code,
        (
            "batch.show_config(",
            "batch.run(",
            "batch.read_results(",
            "performance(",
            "report.plot(",
        ),
        strict=True,
    ):
        assert call in "".join(cell["source"])
    assert "from joseph_mini import notebook as batch" in source
    assert (
        'revisions_root=environ["CHINA_ETF_FROZEN_ROOT"]' in source and 'calendar="XSHG"' in source
    )
    assert "joseph_pilot" not in source + config
    assert all(term not in source for term in ("subprocess", "def ", "sysconfig", "yaml.safe_"))
    assert "subscriptions" not in config
    assert [item["klass"] for item in settings["factors"]] == [
        "joseph_alpha.components.Momentum",
        "joseph_alpha.components.Volatility",
    ]
    assert settings["signal_generators"][0]["klass"] == "joseph_alpha.signals.ReturnScore"
    assert LATE_LISTING == {"SSE.512100": date(2016, 11, 4)}
    for retired in (
        "sys.path",
        "cash_daily.json",
        "dual_momentum_batch",
        "run_cash_plans",
        "CashBarGateway",
        "PYTHONPATH=",
        "evaluate_factor",
        "evaluate_portfolio",
    ):
        assert retired not in source, retired
    # One composed model in Event mode: three strategies and five benchmarks, each
    # with its own account and portfolio instance, over the declared universe order.
    assert settings["decision_path"] == "composed" and settings["mode"] == "event"
    assert settings["timezone"] == "Asia/Shanghai"
    assert (settings["start"], settings["end"]) == (
        date(2015, 1, 1),
        date(2024, 12, 31),
    )
    assert settings["plugins"] == PLUGINS
    assert all(item["inputs"] == ["adj_close"] for item in settings["factors"])
    assert settings["dal"] == {
        "corporate_actions": {"source": "spot-bar"},
        "sources": {
            "spot-bar": ["cnequity_daily"],
            "trading-calendar": ["cnequity_calendar"],
        },
    }
    assert [item["symbol"] for item in settings["universe"]] == POOL
    assert all(item["name"] and "role" not in item for item in settings["universe"])
    assert [rule["id"] for rule in settings["strategies"]] == INSTANCES
    assert [rule["params"] for rule in settings["strategies"][:3]] == [
        {"k": 1, "threshold": 0.0},
        {"k": 2, "threshold": 0.0},
        {"k": 2, "threshold": 0.0},
    ]
    assert [rule["portfolio"] for rule in settings["strategies"]] == [
        "top1_equal",
        "top2_equal",
        "top2_inverse",
        "bench_equal",
        "bench_510050",
        "bench_510300",
        "bench_510500",
        "bench_512100",
    ]
    for rule in settings["strategies"]:
        assert rule["signals"] == ["score"] and rule["accounts"] == [rule["id"]]
        if rule["id"] in (*STRATEGIES, "Equal_weight"):
            assert "instruments" not in rule
        else:
            assert rule["instruments"] == [rule["id"]]
    for rule in settings["strategies"][3:]:
        assert rule["klass"] == "joseph_alpha.components.SelectAll" and not rule.get("params")
        assert rule["schedule"] == (ONCE if rule["id"] != "Equal_weight" else CLOCK)
    for rule in settings["strategies"][:3]:
        assert rule["klass"] == "joseph_alpha.components.TopK" and rule["schedule"] == CLOCK
    assert settings["accounts"] == [
        {"id": name, "initial_capital": 100000, "lot_size": 1} for name in INSTANCES
    ]
    assert settings["portfolios"] == [
        {
            "id": "top1_equal",
            "klass": "joseph_alpha.components.EqualWeight",
            "params": {"gross": 1.0},
        },
        {
            "id": "top2_equal",
            "klass": "joseph_alpha.components.EqualWeight",
            "params": {"gross": 1.0},
        },
        {
            "id": "top2_inverse",
            "klass": "joseph_alpha.components.InverseVolatility",
            "params": {"gross": 1.0, "factor": "risk"},
        },
        *[
            {
                "id": f"bench_{name[-6:]}",
                "klass": "joseph_alpha.components.EqualWeight",
                "params": {"gross": 1.0},
            }
            for name in ("equal", "510050", "510300", "510500", "512100")
        ],
    ]
    assert [factor["params"] for factor in settings["factors"]] == [
        {"lookback": 180},
        {"lookback": 60},
    ]
    assert all("instruments" not in factor for factor in settings["factors"])
    assert "instruments" not in settings["signal_generators"][0]
    assert settings["signal_generators"][0]["factors"] == ["trend"]
    assert settings["trading_gateway"] == {
        "klass": "joseph_trading_gw_bar.BarGateway",
        "params": {
            "fill_timing": "next_close",
            "bar_class": "daily",
            "participation": 1.0,
            "commission_bp": 5,
            "round_fees": False,
        },
    }
    assert (
        not ({"plugins", "cash_plugin", "sizers", "executions", "risk_managers"} - {"plugins"})
        & settings.keys()
    )
    absolute_path = re.compile(r"(?<![\w./])/[^/\s]+/")
    assert not absolute_path.search(config)
    assert "worktrees" not in config and "revisions" not in settings["dal"]
    outputs = [out for cell in code for out in cell["outputs"]]
    assert [cell["execution_count"] for cell in code] == [1, 2, 3, 4, 5]
    assert all(out["output_type"] != "error" for out in outputs)
    text = json.dumps(outputs)
    visible = re.sub(r"\s+", "", text)
    for group in ("factors", "signal_generators", "strategies", "portfolios"):
        assert all(item["klass"] in visible for item in settings[group])
    assert settings["trading_gateway"]["klass"] in visible
    assert "adj_close" in visible and "trading_day_close" in visible
    assert "session coverage checked" in text and "Batch completed" in text
    plain = "".join(
        "".join(out.get("text", [])) + "".join(out.get("data", {}).get("text/plain", []))
        for out in outputs
    )
    assert "joseph-batch-" not in text and not absolute_path.search(plain)
    assert "Total return (%)" in text and "image/png" in text
    tables = ["".join(out.get("data", {}).get("text/plain", [])) for out in outputs]
    assert all(key in text for key in ("Net P&L", "Sharpe", "Calmar", *INSTANCES))
    assert all(str(year) in text for year in range(2015, 2025))
    rows = [
        line.split()[3:]
        for table in tables
        for line in table.splitlines()
        if line.startswith("Total return (%)")
    ]
    full = json.loads((CHINA / "04_joseph_full.ipynb").read_text())
    full_tables = [
        "".join(out.get("data", {}).get("text/plain", []))
        for cell in full["cells"]
        for out in cell.get("outputs", [])
    ]
    expected = [
        line.split()[3:]
        for table in full_tables
        for line in table.splitlines()
        if line.startswith("Total return (%)")
    ][-1]
    assert rows[-1][: len(expected)] == expected


FIRST = date(2014, 12, 31)
HISTORY, SESSIONS = _calendar()
WARMUP = HISTORY[-181:]
DECISION = f"{FIRST}#1"
ORDER = "target-2014-12-31-1-0"


def _daily(days):
    count = len(days)
    return {
        "trading_date": days,
        "equity": [100000.0] * (count - 1) + [101000.0],
        "cash": [100000.0] * count,
        "positions_value": [0.0] * count,
        "receivable": [0.0] * count,
        "settlement_pnl": [0.0] * count,
        "account_margin": [0.0] * count,
        "fees": [0.0] * count,
        "fill_count": [0] * count,
    }


def _unified(settings, installed):
    """A complete unified result shaped like read_results output over the real calendar."""
    import pyarrow as pa

    sessions = SESSIONS
    # The late-listed fund trades one session after its first eligible review.
    grid = (HISTORY + sessions)[len(HISTORY) - 1 :: 5]
    listing = sessions.index(min(day for day in sessions if day >= LATE_LISTING["SSE.512100"]))
    eligible = min(day for day in grid if day >= sessions[listing + 180])
    late_from = sessions.index(eligible) + 1
    account_days = dict.fromkeys(INSTANCES, sessions)
    instances, records = {}, []
    for name in INSTANCES:
        main = name in STRATEGIES
        days = sessions[late_from:] if name == "SSE.512100" else sessions
        first = FIRST if name != "SSE.512100" else eligible
        decision = DECISION if first == FIRST else f"{first}#1"
        reviews = (
            [day for day in grid if day < sessions[-1]]
            if name in (*STRATEGIES, "Equal_weight")
            else [first]
        )
        decision_ids = [DECISION if day == FIRST else f"{day}#1" for day in reviews]
        instances[name] = SimpleNamespace(
            summary={"terminal_equity": 101000.0, "total_fees": 5.0, "fill_count": 1},
            tables={
                "daily": pa.table(_daily(sessions)),
                "positions": pa.table(
                    {
                        "trading_date": days[:1],
                        "symbol": ["SSE.510050"],
                        "direction": ["long"],
                        "quantity": [100.0],
                        "avg_price": [10.0],
                        "margin": [0.0],
                    }
                ),
                "fills": pa.table(
                    {
                        "trading_date": days[:1],
                        "timestamp": ["2015-01-05T15:00:00"],
                        "fill_id": ["f1"],
                        "order_id": [ORDER],
                        "symbol": ["SSE.510050"],
                        "side": ["BUY"],
                        "offset": ["OPEN"],
                        "fill_price": [10.0],
                        "fill_quantity": [100.0],
                        "fee": [5.0],
                        "submitted_at": [None],
                        "filled_at": ["2015-01-05T15:00:00"],
                    }
                ),
                "ledger": pa.table(
                    {
                        "trading_date": days[:2],
                        "timestamp": ["2014-12-31T15:00:00", "2015-01-05T15:00:00"],
                        "entry_id": ["e1", "e2"],
                        "entry_type": ["INIT", "COMMISSION"],
                        "amount": [100000.0, -5.0],
                        "balance_after": [100000.0, 99995.0],
                        "source_id": [None, "f1"],
                        "symbol": [None, "SSE.510050"],
                    }
                ),
                "orders": pa.table(
                    {
                        "trading_date": days[:1],
                        "order_id": [ORDER],
                        "decision_id": [decision],
                        "kind": ["decision"],
                        "symbol": ["SSE.510050"],
                        "side": ["BUY"],
                        "offset": ["OPEN"],
                        "quantity": [100.0],
                        "status": ["FILLED"],
                        "filled_quantity": [100.0],
                        "average_fill_price": [10.0],
                        "reason": [None],
                        "submitted_at": ["2014-12-31T15:00:00"],
                        "placed_at": [None],
                        "filled_at": ["2015-01-05T15:00:00"],
                    }
                ),
                "allocations": pa.table(
                    {
                        "trading_date": days[:1],
                        "decision_id": [decision],
                        "requested_quantity": [100.0],
                        "admitted_quantity": [100.0],
                        "share": [0.5],
                        "notional": [1000.0],
                        "reason": [None],
                    }
                ),
                "actions": pa.table(
                    {
                        "trading_date": days[:1],
                        "timestamp": ["2015-01-05T15:00:00"],
                        "order_id": [ORDER],
                        "decision_id": [decision],
                        "action": ["admit"],
                        "reason": ["ok"],
                        "required_margin": [1005.0],
                        "available_margin": [100000.0],
                    }
                ),
                "decisions": pa.table(
                    {
                        "trading_date": reviews,
                        "decision_id": decision_ids,
                        "timestamp": [f"{day}T15:00:00" for day in reviews],
                        "symbol": ["SSE.510050"] * len(reviews),
                        "target_quantity": [None] * len(reviews),
                        "weight": [1.0] * len(reviews),
                        "payload": ['{"score": 0.1}'] * len(reviews),
                    }
                ),
            },
        )
        records.append(
            {
                "instance_id": name,
                "account": name,
                "budget": 100000.0,
                "warmup_dates": [day.isoformat() for day in WARMUP] if main else [],
            }
        )
    manifest = {
        "status": "complete",
        "format_version": "v3",
        "start": "2015-01-01",
        "end": "2024-12-31",
        "instances": [
            {
                "instance_id": name,
                "decision_timing": "next_close",
                "decisions_recorded": True,
            }
            for name in INSTANCES
        ],
    }
    run = {
        "versions": dict(installed),
        "strategies": records,
        "account_daily": [
            {"account": name, "trading_date": day.isoformat()}
            for name in INSTANCES
            for day in account_days[name]
        ],
    }
    return SimpleNamespace(manifest=manifest, instances=instances, run=run)


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def label(name):
    return name.replace("_", " ")


def verify(
    batch, settings, benchmarks, first_review, history, lookback, late_listing, installed, sessions
):
    """Stop on any account, benchmark, table or decision record the Batch did not publish."""
    manifest, run = batch.manifest, batch.run or {}
    require(manifest["status"] == "complete", f"batch status is {manifest['status']!r}")
    require(
        manifest["format_version"] in ("v2", "v3"),
        f"no trace tables in format {manifest['format_version']}",
    )
    strategies = [rule["id"] for rule in settings["strategies"]]
    names = {label(name): name for name in batch.instances}
    missing = [name for name in benchmarks if name not in names]
    require(not missing, f"benchmark results missing: {missing}")
    missing = [name for name in strategies if name not in batch.instances]
    require(not missing, f"strategy results missing: {missing}")
    window = (str(settings["start"]), str(settings["end"]))
    require(
        (manifest["start"], manifest["end"]) == window,
        f"valuation window {manifest['start']} to {manifest['end']} differs from {window}",
    )
    for entry in manifest["instances"]:
        require(
            entry["decision_timing"] == "next_close",
            f"{entry['instance_id']}: decision timing is {entry['decision_timing']}, not next_close",
        )
        require(
            entry["decisions_recorded"] is True,
            f"{entry['instance_id']}: decisions were not recorded",
        )
    versions = run.get("versions", {})
    differ = {
        name: (versions.get(name), value)
        for name, value in installed.items()
        if versions.get(name) != value
    }
    require(not differ, f"result package versions differ from this kernel: {differ}")
    capital = {account["id"]: account["initial_capital"] for account in settings["accounts"]}
    owners = {rule["id"]: rule["accounts"][0] for rule in settings["strategies"]}
    accounts = {}
    for row in run.get("account_daily", []):
        accounts.setdefault(row["account"], []).append(date.fromisoformat(row["trading_date"]))
    missing = sorted(capital.keys() - accounts.keys())
    require(not missing, f"account records missing: {missing}")
    records = {item["instance_id"]: item for item in run.get("strategies", [])}
    missing = [name for name in batch.instances if name not in records]
    require(not missing, f"run records missing: {missing}")
    step = settings["strategies"][0]["schedule"]["every_trading_days"]
    grid = (history + sessions)[len(history) - 1 :: step]
    rules = {rule["id"]: rule for rule in settings["strategies"]}
    for name, instance in batch.instances.items():
        tables = instance.tables
        for table in (
            "daily",
            "positions",
            "fills",
            "ledger",
            "orders",
            "allocations",
            "actions",
            "decisions",
        ):
            require(table in tables, f"{name}: {table} table missing")
        main = name in strategies and label(name) not in benchmarks
        owner = records[name].get("account")
        require(owner in accounts, f"{name}: no account record for {owner!r}")
        if name in strategies:
            require(
                owner == owners[name],
                f"{name}: run record names account {owner!r}, not {owners[name]!r}",
            )
        days = tables["daily"].column("trading_date").to_pylist()
        require(
            days and days == sorted(set(days)),
            f"{name}: daily account dates are not ordered sessions",
        )
        require(accounts[owner] == days, f"{name}: account record differs from the daily account")
        listed = late_listing.get(name)
        expected = sessions
        require(
            days == expected,
            f"{name}: daily account covers {days[0]} to {days[-1]}, not the exchange "
            f"sessions {expected[0]} to {expected[-1]}",
        )
        for table in ("fills", "positions"):
            outside = set(tables[table].column("trading_date").to_pylist()) - set(days)
            require(
                not outside,
                f"{name}: {table} fall outside the daily account on {min(outside, default=None)}",
            )
        ledger_rows = tables["ledger"].to_pylist()
        require(
            all(
                r["trading_date"] in days
                or (r["trading_date"] == history[-1] and r["entry_type"] == "INIT")
                for r in ledger_rows
            ),
            f"{name}: ledger outside daily account beyond final warm-up INIT",
        )
        summary = instance.summary
        require(
            summary["fill_count"] == tables["fills"].num_rows,
            f"{name}: fill count differs from the fills table",
        )
        equity = tables["daily"].column("equity").to_pylist()
        require(
            abs(summary["terminal_equity"] - equity[-1]) < 1e-9,
            f"{name}: terminal equity differs from the daily account",
        )
        entries = list(
            zip(
                tables["ledger"].column("entry_type").to_pylist(),
                tables["ledger"].column("amount").to_pylist(),
                strict=True,
            )
        )
        opening = [amount for kind, amount in entries if kind == "INIT"]
        require(len(opening) == 1, f"{name}: ledger opens with {len(opening)} INIT entries")
        if owner in capital:
            require(
                opening[0] == capital[owner],
                f"{name}: INIT amount {opening[0]} differs from the account capital",
            )
        eligible = None
        if listed is not None:
            listed_start = sessions.index(min(day for day in sessions if day >= listed))
            eligible = sessions[min(listed_start + lookback, len(sessions) - 1)]
        warmup = [date.fromisoformat(d) for d in records[name].get("warmup_dates", [])]
        if main:
            closes = len(warmup) + (warmup[-1] != first_review if warmup else 0)
            stretch = warmup == history[-len(warmup) :] or (
                warmup and warmup == history[-len(warmup) - 1 : -1]
            )
            require(
                stretch and closes >= lookback + 1,
                f"{name}: warm-up of {len(warmup)} sessions from {warmup[0] if warmup else None} to "
                f"{warmup[-1] if warmup else None} gives {closes} closes for the {lookback}-session "
                f"window at {first_review}; expected a final stretch of 2014 with at least {lookback + 1}",
            )
        else:
            require(
                all(day < days[0] for day in warmup),
                f"{name}: benchmark warm-up runs into its first session {days[0]}",
            )
        decisions = tables["decisions"]
        require(decisions.num_rows > 0, f"{name}: no decision records")
        first = min(decisions.column("trading_date").to_pylist())
        if main or listed is None:
            require(first == first_review, f"{name}: first review {first} is not {first_review}")
        else:
            eligible_review = min(day for day in grid if day >= eligible)
            require(
                first == eligible_review,
                f"{name}: first review {first} is not the first eligible review {eligible_review} "
                f"after its listing on {listed}",
            )
        off_grid = sorted(set(decisions.column("trading_date").to_pylist()) - set(grid))
        require(
            not off_grid, f"{name}: decisions off the {step}-session review grid: {off_grid[:3]}"
        )
        after = min(day for day in sessions if day > first)
        if listed is not None:
            initial = capital[owner]
            before = tables["daily"].slice(0, days.index(after)).to_pylist()
            require(
                all(
                    row["cash"] == row["equity"] == initial
                    and row["fill_count"]
                    == row["fees"]
                    == row["positions_value"]
                    == row["receivable"]
                    == 0
                    for row in before
                )
                and all(d >= after for d in tables["fills"].column("trading_date").to_pylist()),
                f"{name}: expected cash only before {after}",
            )
        require(
            all(item is not None for item in decisions.column("weight").to_pylist()),
            f"{name}: a decision carries no weight",
        )
        for item in decisions.column("payload").to_pylist():
            try:
                recorded = json.loads(item) if item else None
            except (TypeError, ValueError):
                raise RuntimeError(f"{name}: a decision payload is not JSON") from None
            require(
                isinstance(recorded, dict) and recorded,
                f"{name}: decision inputs are not recorded",
            )
        ids = set(decisions.column("decision_id").to_pylist())
        for table in ("orders", "allocations", "actions"):
            linked = {item for item in tables[table].column("decision_id").to_pylist() if item}
            unknown = sorted(linked - ids)
            require(not unknown, f"{name}: {table} reference unknown decisions {unknown[:3]}")
        # A review can publish several target rows, including zero targets. Compare
        # dates, not row counts, and never infer a missing review from account activity.
        review_dates = set(decisions.column("trading_date").to_pylist())
        if name in rules:
            clock = rules[name]["schedule"]
            if clock.get("once_when_ready"):
                require(review_dates == {first}, f"{name}: once-only strategy has repeated reviews")
            else:
                expected_reviews = {day for day in grid if day < sessions[-1]}
                missing_reviews = sorted(expected_reviews - review_dates)
                require(not missing_reviews, f"{name}: missing reviews: {missing_reviews[:3]}")
        # Suspended baskets are recorded as decisions, not reconstructed from fills.
        for row in decisions.to_pylist():
            payload = json.loads(row["payload"])
            skipped = payload.get("skipped_suspended")
            if skipped is not None:
                require(
                    isinstance(skipped, list)
                    and bool(skipped)
                    and all(
                        isinstance(symbol, str) and symbol in rules[name].get("instruments", POOL)
                        for symbol in skipped
                    )
                    and len(set(skipped)) == len(skipped),
                    f"{name}: invalid suspended-basket evidence",
                )
                require(
                    row.get("execution_date") is not None
                    and row.get("execution_date") == row["trading_date"],
                    f"{name}: suspended-basket execution date is not the review close",
                )
                linked_orders = [
                    order
                    for order in tables["orders"].to_pylist()
                    if order.get("decision_id") == row["decision_id"]
                ]
                require(not linked_orders, f"{name}: suspended-basket decision has an order")
        published = {}
        for order_id, kind, decision_id in zip(
            tables["orders"].column("order_id").to_pylist(),
            tables["orders"].column("kind").to_pylist(),
            tables["orders"].column("decision_id").to_pylist(),
            strict=True,
        ):
            if kind == "decision":
                require(
                    decision_id, f"{name}: order {order_id} of kind decision carries no decision ID"
                )
            published[order_id] = kind
        filled = tables["fills"].column("order_id").to_pylist()
        unknown = sorted(set(filled) - published.keys())
        require(not unknown, f"{name}: fills reference unknown orders {unknown[:3]}")
        outside = sorted({o for o in filled if published[o] not in ("decision", "finalization")})
        require(not outside, f"{name}: fills come from orders outside decisions: {outside[:3]}")


def test_china_batch_verification_stops_on_unpublished_results():
    import pyarrow as pa

    settings = yaml.safe_load((CHINA / "batch.yaml").read_text())
    sessions = SESSIONS
    assert len(sessions) == 2431 and sessions[0] == date(2015, 1, 5)
    installed = {"joseph-mini": "1.0", "pyarrow": "26.0.1"}
    args = (
        settings,
        BENCHMARKS,
        FIRST,
        HISTORY,
        180,
        LATE_LISTING,
        installed,
        sessions,
    )
    verify(_unified(settings, installed), *args)

    warm_init = _unified(settings, installed)
    warm_init.instances["Top1"].tables["ledger"] = pa.table(
        {"trading_date": [HISTORY[-1]], "entry_type": ["INIT"], "amount": [100000.0]}
    )
    verify(warm_init, *args)

    def table(name, key, columns):
        return lambda batch: batch.instances[name].tables.__setitem__(key, pa.table(columns))

    def daily(name, days):
        return table(name, "daily", _daily(days))

    def shrink(name, days):
        """Shorten an instance's daily account together with its account record."""

        def change(batch):
            daily(name, days)(batch)
            others = [r for r in batch.run["account_daily"] if r["account"] != name]
            batch.run["account_daily"] = others + [
                {"account": name, "trading_date": day.isoformat()} for day in days
            ]

        return change

    def decisions(name, **change):
        row = {
            "trading_date": [FIRST],
            "decision_id": [DECISION],
            "timestamp": [f"{FIRST}T15:00:00"],
            "symbol": ["SSE.510050"],
            "target_quantity": [None],
            "weight": [1.0],
            "payload": ['{"score": 0.1}'],
        }
        return table(name, "decisions", {**row, **change})

    def orders(name, **change):
        row = {
            "trading_date": [sessions[0]],
            "order_id": [ORDER],
            "decision_id": [DECISION],
            "kind": ["decision"],
        }
        return table(name, "orders", {**row, **change})

    def entry(key, value):
        return lambda batch: batch.manifest["instances"][0].__setitem__(key, value)

    def summary(key, value):
        return lambda batch: batch.instances["Top1"].summary.__setitem__(key, value)

    def record(key, value):
        return lambda batch: batch.run["strategies"][0].__setitem__(key, value)

    def last_day_only(batch):
        last = sessions[-1]
        tables = batch.instances["SSE.512100"].tables
        tables["daily"] = pa.table(_daily([last]))
        tables["positions"] = pa.table({"trading_date": [last]})
        tables["fills"] = pa.table({"trading_date": [last], "order_id": [ORDER]})
        tables["ledger"] = pa.table(
            {"trading_date": [last], "entry_type": ["INIT"], "amount": [100000.0]}
        )
        others = [r for r in batch.run["account_daily"] if r["account"] != "SSE.512100"]
        batch.run["account_daily"] = others + [
            {"account": "SSE.512100", "trading_date": last.isoformat()}
        ]

    def ledger(kind, amount, days=None):
        return table(
            "Top1",
            "ledger",
            {"trading_date": days or sessions[:2], "entry_type": kind, "amount": amount},
        )

    def account_rows(exclude):
        return lambda batch: batch.run.__setitem__(
            "account_daily",
            [r for r in batch.run["account_daily"] if r["account"] != exclude],
        )

    cases = [
        (lambda b: b.instances.pop("Top1"), r"strategy results missing: \['Top1'\]"),
        (
            lambda b: b.instances.pop("Equal_weight"),
            r"benchmark results missing: \['Equal weight'\]",
        ),
        (lambda b: b.manifest.__setitem__("end", "2024-12-30"), "valuation window"),
        (entry("decision_timing", "same_close"), "decision timing is same_close"),
        (entry("decisions_recorded", None), "decisions were not recorded"),
        (
            lambda b: b.run["versions"].__setitem__("joseph-mini", "0.9"),
            "package versions differ",
        ),
        (account_rows("Top1"), r"account records missing: \['Top1'\]"),
        (lambda b: b.run["strategies"].pop(0), r"run records missing: \['Top1'\]"),
        # A session missing from every account still fails against the calendar.
        (shrink("Top1", sessions[:100] + sessions[101:]), "Top1: daily account covers"),
        (shrink("Top1", sessions[1:]), "Top1: daily account covers"),
        (
            shrink("SSE.512100", sessions[500:600] + sessions[601:]),
            "SSE.512100: daily account covers",
        ),
        # The equal-weight benchmark trades from the start; only the late-listed fund may not.
        (shrink("Equal_weight", sessions[100:]), "Equal_weight: daily account covers"),
        # Starting before its first possible eligible review fails even if its decisions agree.
        (
            decisions("SSE.512100", trading_date=[sessions[1]]),
            "SSE.512100: first review 2015-01-06 is not the first eligible review",
        ),
        # The late-listed benchmark has a funded cash account before its first trade.
        (
            table(
                "SSE.512100",
                "daily",
                {**_daily(sessions), "cash": [0.0] * len(sessions)},
            ),
            "SSE.512100: expected cash only",
        ),
        (last_day_only, "SSE.512100: daily account covers"),
        (
            lambda b: b.instances["Top1"].tables.pop("fills"),
            "Top1: fills table missing",
        ),
        (record("warmup_dates", []), "Top1: warm-up of 0 sessions .* gives 0 closes"),
        (
            record("warmup_dates", [day.isoformat() for day in WARMUP[-60:]]),
            "Top1: warm-up of 60 sessions .* gives 60 closes",
        ),
        # A final stretch of exactly 180 sessions ending at the review lacks one close.
        (
            record("warmup_dates", [day.isoformat() for day in HISTORY[-180:]]),
            "Top1: warm-up of 180 sessions .* gives 180 closes for the 180-session window",
        ),
        (
            record("account", "Top2_equal"),
            "run record names account 'Top2_equal', not 'Top1'",
        ),
        (
            account_rows("Equal_weight"),
            r"account records missing: \['Equal_weight'\]",
        ),
        (decisions("Top1", payload=["{}"]), "Top1: decision inputs are not recorded"),
        (
            decisions("Top1", payload=["not json"]),
            "Top1: a decision payload is not JSON",
        ),
        (decisions("Top1", weight=[None]), "Top1: a decision carries no weight"),
        (
            decisions("Top1", trading_date=[sessions[0]]),
            "Top1: first review 2015-01-05 is not 2014-12-31",
        ),
        (
            decisions("Equal_weight", trading_date=[date(2014, 12, 30)]),
            "Equal_weight: first review 2014-12-30 is not 2014-12-31",
        ),
        # A decision between grid dates is refused even when the first review is right.
        (
            table(
                "SSE.510050",
                "decisions",
                {
                    "trading_date": [FIRST, sessions[1]],
                    "decision_id": [DECISION, "off-grid#1"],
                    "timestamp": [f"{FIRST}T15:00:00", f"{sessions[1]}T15:00:00"],
                    "symbol": ["SSE.510050", "SSE.510050"],
                    "target_quantity": [None, None],
                    "weight": [1.0, 1.0],
                    "payload": ['{"score": 0.1}', '{"score": 0.2}'],
                },
            ),
            "SSE.510050: decisions off the 5-session review grid",
        ),
        (
            orders("Top1", decision_id=["unknown"]),
            r"Top1: orders reference unknown decisions \['unknown'\]",
        ),
        (
            orders("Top1", decision_id=[None]),
            "Top1: order target-2014-12-31-1-0 of kind decision carries no decision ID",
        ),
        (
            orders("Top1", kind=["other"]),
            "Top1: fills come from orders outside decisions",
        ),
        (
            lambda b: b.instances["Top1"].tables.__setitem__(
                "fills",
                pa.table({"trading_date": [sessions[0]], "order_id": ["target-unknown-0-0"]}),
            ),
            r"Top1: fills reference unknown orders \['target-unknown-0-0'\]",
        ),
        (
            ledger(["INIT", "INIT"], [100000.0, 1.0]),
            "Top1: ledger opens with 2 INIT entries",
        ),
        (
            ledger(["INIT", "COMMISSION"], [99999.0, -5.0]),
            "differs from the account capital",
        ),
        (
            ledger(["INIT", "INIT"], [100000.0, 100000.0], [HISTORY[-1], HISTORY[-1]]),
            "Top1: ledger opens with 2 INIT entries",
        ),
        (
            ledger(["INIT", "COMMISSION"], [100000.0, -5.0], [HISTORY[-1], HISTORY[-1]]),
            "ledger outside daily account",
        ),
        (
            ledger(["INIT"], [100000.0], [HISTORY[-2]]),
            "ledger outside daily account",
        ),
        (
            ledger(["INIT"], [100000.0], [date(2025, 1, 2)]),
            "ledger outside daily account",
        ),
        (
            table(
                "Top1",
                "fills",
                {"trading_date": [FIRST], "order_id": [ORDER]},
            ),
            "Top1: fills fall outside the daily account on 2014-12-31",
        ),
        (summary("fill_count", 2), "Top1: fill count differs from the fills table"),
        (
            summary("terminal_equity", 1.0),
            "Top1: terminal equity differs from the daily account",
        ),
        (
            lambda b: b.run["account_daily"].pop(),
            "SSE.512100: account record differs from the daily account",
        ),
    ]
    for change, message in cases:
        batch = _unified(settings, installed)
        change(batch)
        with pytest.raises(RuntimeError, match=message):
            verify(batch, *args)
    # A warm-up ending the session before the first review also counts the review close.
    for warmup in (HISTORY[-181:-1], WARMUP[:-1]):
        batch = _unified(settings, installed)
        batch.run["strategies"][0]["warmup_dates"] = [day.isoformat() for day in warmup]
        verify(batch, *args)


def test_china_batch_review_grid_and_suspension_evidence():
    import pyarrow as pa

    settings = yaml.safe_load((CHINA / "batch.yaml").read_text())
    installed = {"joseph-mini": "1.0", "pyarrow": "26.0.1"}
    args = (
        settings,
        BENCHMARKS,
        FIRST,
        HISTORY,
        180,
        LATE_LISTING,
        installed,
        SESSIONS,
    )

    batch = _unified(settings, installed)
    table = batch.instances["Top1"].tables["decisions"]
    batch.instances["Top1"].tables["decisions"] = table.slice(0, 1)
    with pytest.raises(RuntimeError, match="Top1: missing reviews"):
        verify(batch, *args)

    batch = _unified(settings, installed)
    table = batch.instances["SSE.510050"].tables["decisions"]
    row = table.to_pylist()[0].copy()
    row.update(
        trading_date=SESSIONS[4],
        decision_id="repeat",
        timestamp=f"{SESSIONS[4]}T15:00:00",
    )
    batch.instances["SSE.510050"].tables["decisions"] = pa.concat_tables(
        [table, pa.Table.from_pylist([row], schema=table.schema)]
    )
    with pytest.raises(RuntimeError, match="once-only strategy has repeated reviews"):
        verify(batch, *args)

    batch = _unified(settings, installed)
    table = batch.instances["Top1"].tables["decisions"]
    rows = table.to_pylist()
    rows[1]["payload"] = json.dumps({"score": 0.1, "skipped_suspended": ["SSE.510050"]})
    for row in rows:
        row["execution_date"] = row["trading_date"]
    batch.instances["Top1"].tables["decisions"] = pa.Table.from_pylist(rows)
    verify(batch, *args)
    rows[1]["execution_date"] = next(day for day in SESSIONS if day > rows[1]["trading_date"])
    batch.instances["Top1"].tables["decisions"] = pa.Table.from_pylist(rows)
    with pytest.raises(
        RuntimeError, match="suspended-basket execution date is not the review close"
    ):
        verify(batch, *args)
    rows[1]["execution_date"] = rows[1]["trading_date"]
    rows[1]["payload"] = json.dumps({"skipped_suspended": []})
    batch.instances["Top1"].tables["decisions"] = pa.Table.from_pylist(rows)
    with pytest.raises(RuntimeError, match="invalid suspended-basket evidence"):
        verify(batch, *args)


def test_china_batch_uses_only_installed_components():
    """The lesson must run without a local provider or source path injection."""
    settings = yaml.safe_load((CHINA / "batch.yaml").read_text())
    assert settings["plugins"] == ["joseph_dal_cnequity"]
    assert not (
        CHINA.parents[2] / "src/joseph_pilot/strategies/china_rotation/daily_provider.py"
    ).exists()
    for group in ("factors", "signal_generators", "strategies", "portfolios"):
        assert all("." in row["klass"] for row in settings[group])


def _verify_corporate_actions(tables, settings, base_dir=Path(".")):
    """Derive all dividend and conversion events from prior holdings and pinned terms."""
    dal = settings["dal"]
    revs = dal.get("revisions", {}).get("spot-bar")
    exp = dal.get("expected_records", {}).get("spot-bar")
    revs = [revs] if isinstance(revs, (str, Path)) else revs
    assert isinstance(revs, list) and len(revs) == 1 and exp, "pinned spot-bar revision required"
    root, pin = (base_dir / revs[0]).resolve(), (base_dir / exp).resolve()
    assert not pin.is_relative_to(root), "expected record must be independent"
    files = {f["path"]: f["digest"] for f in json.loads(pin.read_text())["files"]}
    docs = {}
    for name in ("action-inventory.json", "daily-metadata.json"):
        raw = (root / name).read_bytes()
        assert hashlib.sha256(raw).hexdigest() == files.get(name), f"unverified {name}"
        docs[name] = json.loads(raw)

    days = tables["daily"].column("trading_date").to_pylist()
    pos = {(r["trading_date"], r["symbol"]): r["quantity"] for r in tables["positions"].to_pylist()}
    want = {}

    def put(key, value):
        assert key not in want, f"duplicate derived action {key}"
        want[key] = value

    def prior_q(day, symbol):
        i = bisect_left(days, day)
        return pos.get((days[i - 1], symbol), 0) if 0 < i < len(days) and days[i] == day else 0

    for symbol, info in docs["action-inventory.json"]["symbols"].items():
        for e in info["events"]:
            ex, pay = date.fromisoformat(e["ex"]), date.fromisoformat(e["payment"])
            q, j = prior_q(ex, symbol), bisect_left(days, pay)
            if q:
                assert j < len(days), f"dividend payment {pay} beyond window"
                cash = float(e["cash"])
                amt = float(Decimal(str(q)) * Decimal(str(e["cash"])))
                k = (ex, symbol, "dividend_accrued")
                put(
                    k,
                    {
                        "units": q,
                        "cash_per_unit": cash,
                        "amount": amt,
                        "payment_date": pay.isoformat(),
                    },
                )
                put(
                    (days[j], symbol, "dividend_paid"),
                    {"amount": amt, "payment_date": pay.isoformat()},
                )
    for c in docs["daily-metadata.json"]["conversions"]:
        d, symbol = date.fromisoformat(c["day"]), c["symbol"]
        q = prior_q(d, symbol)
        if q:
            prod = Decimal(str(q)) * Decimal(str(c["split"]))
            nu = float(
                prod.to_integral_value(rounding=ROUND_CEILING if c["round_up"] else ROUND_FLOOR)
            )
            put((d, symbol, "conversion"), {"units": q, "ratio": c["split"], "new_units": nu})

    actual = {}
    for r in tables["daily"].to_pylist():
        for e in json.loads(r["corporate_actions"] or "[]"):
            key = (r["trading_date"], e["symbol"], e["action"])
            assert (
                e["action"] in ("dividend_accrued", "dividend_paid", "conversion")
                and key not in actual
            ), key
            actual[key] = e
    assert actual.keys() == want.keys(), f"action keys differ: {actual.keys() ^ want.keys()}"
    for key, spec in want.items():
        for field, value in spec.items():
            tol = (
                1e-9 if field == "amount" else 1e-12 if field in ("cash_per_unit", "ratio") else 0.0
            )
            ok = abs(actual[key][field] - value) <= tol if tol else actual[key][field] == value
            assert ok, f"{key} {field}: {actual[key][field]} != {value}"

    led = {}
    for r in tables["ledger"].to_pylist():
        if r["entry_type"] == "DIVIDEND":
            k = (r["trading_date"], r["symbol"])
            led[k] = led.get(k, 0.0) + r["amount"]
    exp_led = {}
    for (d, s, kind), spec in want.items():
        if kind == "dividend_paid":
            exp_led[(d, s)] = exp_led.get((d, s), 0.0) + spec["amount"]
    assert led.keys() == exp_led.keys() and all(
        abs(led[k] - exp_led[k]) <= 1e-9 for k in exp_led
    ), "ledger DIVIDEND mismatch"
    fills = {(r["trading_date"], r["symbol"]) for r in tables["fills"].to_pylist()}
    assert all((d, s) not in fills for d, s, kind in want if kind == "conversion"), (
        "fill on conversion day"
    )


def _verify_real_result(output, config):
    """Run the same case checks on a published Batch output directory."""
    import importlib.metadata

    from joseph_mini.batch_results import read_results

    settings = yaml.safe_load(Path(config).read_text())
    packages = (
        "joseph-mini",
        "joseph-alpha",
        "joseph-dal",
        "joseph-api",
        "joseph-trading-gw",
        "joseph-trading-gw-bar",
        "pyarrow",
    )
    installed = {name: importlib.metadata.version(name) for name in packages}
    published = read_results(Path(output))
    account = published.instances["Equal_weight"].tables
    for instance in published.instances.values():
        _verify_corporate_actions(instance.tables, settings, Path(config).resolve().parent)
    assert date(2015, 4, 15) not in account["fills"]["trading_date"].to_pylist()
    verify(
        published,
        settings,
        BENCHMARKS,
        FIRST,
        HISTORY,
        180,
        LATE_LISTING,
        installed,
        SESSIONS,
    )
    print("Case verification passed")


def _action_fixture(tmp_path):
    days = [
        date(2015, 1, 19),
        date(2015, 1, 20),
        date(2015, 1, 23),
        date(2015, 4, 14),
        date(2015, 4, 15),
    ]

    def ev(a, s, **kw):
        return {"action": a, "symbol": s, **kw}

    events = {
        days[1]: [
            ev(
                "dividend_accrued",
                "SSE.510300",
                units=200.0,
                cash_per_unit=0.05,
                amount=10.0,
                payment_date="2015-01-23",
            )
        ],
        days[2]: [ev("dividend_paid", "SSE.510300", amount=10.0, payment_date="2015-01-23")],
        days[4]: [ev("conversion", "SSE.510500", units=1001.0, ratio=1.5, new_units=1502.0)],
    }
    rows = {
        "daily": [
            {"trading_date": d, "corporate_actions": json.dumps(events.get(d, []))} for d in days
        ],
        "positions": [
            {"trading_date": days[i], "symbol": s, "quantity": q}
            for i, s, q in [
                (0, "SSE.510300", 200.0),
                (1, "SSE.510300", 999.0),
                (3, "SSE.510500", 1001.0),
                (4, "SSE.510500", 1502.0),
            ]
        ],
        "ledger": [
            {"trading_date": days[i], "entry_type": k, "symbol": s, "amount": a}
            for i, k, s, a in [(0, "INIT", None, 100000.0), (2, "DIVIDEND", "SSE.510300", 10.0)]
        ],
        "fills": [{"trading_date": days[0], "symbol": "SSE.510300"}],
    }
    root = tmp_path / "rev"
    root.mkdir()
    inv = {
        "symbols": {
            "SSE.510300": {
                "events": [{"cash": "0.05", "ex": "2015-01-20", "payment": "2015-01-23"}]
            }
        }
    }
    meta = {
        "conversions": [
            {"day": "2015-04-15", "split": 1.5, "round_up": True, "symbol": "SSE.510500"}
        ]
    }
    files = []
    for name, doc in (("action-inventory.json", inv), ("daily-metadata.json", meta)):
        raw = json.dumps(doc).encode()
        (root / name).write_bytes(raw)
        files.append({"path": name, "digest": hashlib.sha256(raw).hexdigest()})
    pin = tmp_path / "expected.json"
    pin.write_text(json.dumps({"files": files}))
    settings = {
        "dal": {"revisions": {"spot-bar": [str(root)]}, "expected_records": {"spot-bar": str(pin)}}
    }
    return rows, settings, root, pin


def _action_tables(rows):
    import pyarrow as pa

    return {k: pa.Table.from_pylist(v) for k, v in rows.items()}


def _edit_ca(rows, index, **fields):
    evs = json.loads(rows["daily"][index]["corporate_actions"])
    evs[0].update(fields)
    rows["daily"][index]["corporate_actions"] = json.dumps(evs)


def test_china_batch_action_terms_binding_and_holdings(tmp_path):
    rows, settings, root, pin = _action_fixture(tmp_path)
    _verify_corporate_actions(_action_tables(rows), settings)
    # Prior-day holdings drive units (200 -> 400) while ex-day quantity (999) is ignored.
    rows["positions"][0]["quantity"] = 400.0
    _edit_ca(rows, 1, units=400.0, amount=20.0)
    _edit_ca(rows, 2, amount=20.0)
    rows["ledger"][1]["amount"] = 20.0
    _verify_corporate_actions(_action_tables(rows), settings)

    target = root / "daily-metadata.json"
    target.write_bytes(target.read_bytes() + b" ")
    with pytest.raises(AssertionError, match="unverified"):
        _verify_corporate_actions(_action_tables(rows), settings)
    files = [
        {"path": n, "digest": hashlib.sha256((root / n).read_bytes()).hexdigest()}
        for n in ("action-inventory.json", "daily-metadata.json")
    ]
    pin.write_text(json.dumps({"files": files}))
    inside = root / "expected.json"
    inside.write_text(pin.read_text())
    settings["dal"]["expected_records"]["spot-bar"] = str(inside)
    with pytest.raises(AssertionError, match="independent"):
        _verify_corporate_actions(_action_tables(rows), settings)


@pytest.mark.parametrize(
    "mutate",
    [
        lambda r: _edit_ca(r, 1, amount=10.01),
        lambda r: _edit_ca(r, 1, units=201.0),
        lambda r: _edit_ca(r, 1, cash_per_unit=0.06),
        lambda r: _edit_ca(r, 1, payment_date="2015-01-24"),
        lambda r: _edit_ca(r, 2, amount=10.02),
        lambda r: r["daily"][2].update(corporate_actions="[]"),
        lambda r: _edit_ca(r, 4, new_units=1501.0),
        lambda r: _edit_ca(r, 4, units=1000.0),
        lambda r: _edit_ca(r, 4, ratio=1.4),
        lambda r: r["ledger"][1].update(amount=9.0),
        lambda r: r["ledger"].pop(),
        lambda r: r["positions"][0].update(quantity=300.0),
        lambda r: r["fills"].append({"trading_date": date(2015, 4, 15), "symbol": "SSE.510500"}),
    ],
    ids=[
        "acc_amt",
        "acc_units",
        "cash_rate",
        "accrual_date",
        "paid_amt",
        "missing_paid",
        "conv_round",
        "conv_units",
        "conv_ratio",
        "led_amt",
        "led_missing",
        "prior_pos",
        "conv_fill",
    ],
)
def test_china_batch_action_mutations_rejected(tmp_path, mutate):
    rows, settings, _, _ = _action_fixture(tmp_path)
    mutate(rows)
    with pytest.raises(AssertionError):
        _verify_corporate_actions(_action_tables(rows), settings)


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Verify published China ETF Batch results")
    parser.add_argument("output", type=Path)
    parser.add_argument("config", type=Path)
    arguments = parser.parse_args()
    _verify_real_result(arguments.output, arguments.config)
