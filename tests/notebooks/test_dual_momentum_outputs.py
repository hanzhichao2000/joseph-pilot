"""Readers should see a complete example without starting a kernel."""

import json
import re
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

CHINA = Path(__file__).resolve().parents[2] / "notebooks/dual-momentum/china-etf"
POOL = ["SSE.510050", "SSE.510300", "SSE.510500", "SSE.512100"]
STRATEGIES = ["Top1", "Top2_equal", "Top2_inverse_vol"]
BENCHMARKS = ["Equal weight", *POOL]
INSTANCES = [*STRATEGIES, "Equal_weight", *POOL]
PLUGINS = [
    "joseph_pilot.strategies.china_rotation.daily_provider",
]


@pytest.mark.parametrize("market", ["china", "gem"])
def test_dual_momentum_notebooks_save_executed_examples(market, monkeypatch):
    monkeypatch.syspath_prepend(
        str(Path(__file__).resolve().parents[2] / "notebooks/dual-momentum")
    )
    from symbol_identity import CHINA_POOL, GEM_POOL

    root = (
        Path(__file__).resolve().parents[2]
        / "notebooks/dual-momentum"
        / ("china-etf" if market == "china" else market)
    )
    paths = sorted(root.glob("*.ipynb"))
    assert [p.name[:2] for p in paths] == ["01", "02", "03", "04", "05"]
    reconciliations = []
    reports = []
    funded = []
    for path in paths:
        cells = json.loads(path.read_text())["cells"]
        code = [cell for cell in cells if cell["cell_type"] == "code"]
        outputs = [out for cell in code for out in cell["outputs"]]
        assert [cell["execution_count"] for cell in code] == list(range(1, len(code) + 1)), path
        assert all(out["output_type"] != "error" for out in outputs), path
        assert any("image/png" in out.get("data", {}) for out in outputs), path
        tables = ["".join(o.get("data", {}).get("text/plain", [])) for o in outputs]
        if path.name.startswith(("04", "05")) and outputs:
            # Compare daily-account reports in the saved Python and CLI runs.
            rows = [
                line.split()[3:]
                for text in tables
                for line in text.splitlines()
                if line.startswith("Total return (%)")
            ]
            funded.append(rows[-1])
        if market == "china" and path.name.startswith("05"):
            continue
        if path.name.startswith("05"):
            source = "".join("".join(cell["source"]) for cell in code)
            assert '"batch", "--path-config"' in source and "cash_daily.json" in source
            assert "evaluate_factor" not in source and "evaluate_portfolio" not in source
            messages = "".join("".join(o.get("text", [])) for o in outputs)
            config = (root / "batch.yaml").read_text().strip()
            # Saved 05 outputs predate the internal-symbol migration and are not refreshed
            # without data access; accept the same config in its pre-migration identity form.
            legacy = config
            catalog = CHINA_POOL if market == "china" else GEM_POOL
            for internal, raw in catalog.items():
                legacy = legacy.replace(internal, raw)
            assert config in messages or legacy in messages
            settings = yaml.safe_load(config)
            assert settings["plugins"] == ["dual_momentum_batch"]
            assert settings["dal"]["sources"]["daily_bars"] and settings["factors"]
            assert all("role" not in entry for entry in settings["universe"])
            assert settings["trading_gateway"] == {
                "klass": "CashBarGateway",
                "params": {
                    "fill_timing": "next_close",
                    "commission_bp": 5,
                    "slippage_bp": 0,
                },
            }
            assert 'settings["accounts"]' in source
            names = ["Rotation"]
            assert settings["accounts"] == [
                {"id": name, "initial_capital": 100000} for name in names
            ]
            assert [rule["id"] for rule in settings["strategies"]] == names
            portfolios = {p["id"] for p in settings["portfolios"]}
            for rule in settings["strategies"]:
                assert rule["accounts"] == [rule["id"]]
                assert "account" not in rule
                assert rule["portfolio"] in portfolios
            assert settings["strategies"][0]["params"]["roles"] == {
                "us": "NYSE_ARCA.SPY",
                "international": "NASDAQ.ACWX",
                "bonds": "NYSE_ARCA.AGG",
                "hurdle": "NYSE_ARCA.BIL",
            }
            assert not ({"cash_plugin", "market", "account"} & settings.keys())
            text = "\n".join(tables)
            assert all(key in text for key in ("Net P&L", "Sharpe", "Calmar", "Equal weight"))
            assert funded[0] == funded[1]
            assert all(str(year) in text for year in range(2015, 2025))
            assert "<th>close</th>" not in str(outputs)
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
                assert "CashBarGateway(" in source
            assert "from joseph_mini.experimental.analytics import" in source
            assert all(
                call in source
                for call in (
                    "evaluate_factor(",
                    "evaluate_portfolio(",
                    "run_cash_plans(" if market == "china" else "run_cash_batch(",
                    "evaluate_equal_weight(",
                    "run_equal_weight(",
                    "evaluate_nav(",
                )
            )
            assert not any(
                module in source for module in ("from reference", "from compare", "from metrics")
            )
            assert "Change in P&L" not in str(outputs)
        elif not path.name.startswith("01"):
            (reconciliation,) = [t for t in tables if "Change in P&L" in t]
            assert "Target weights" in reconciliation and "Account with fees" in reconciliation
            reconciliations.append(reconciliation.split())
        if not path.name.startswith("01"):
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
            assert 'mode = "synthetic"' in "".join(code[0]["source"]), path
            assert "Synthetic weekdays only" in "".join(code[0]["outputs"][0]["text"]), path
    assert reports[0] == reports[1] == reports[2]
    assert all(table == reconciliations[0] for table in reconciliations[1:])


def _calendar():
    """XSHG sessions from the 2014 warm-up through the valuation window."""
    import exchange_calendars as xc

    calendar = xc.get_calendar("XSHG", start="2014-01-01", end="2024-12-31")
    days = [day.date() for day in calendar.sessions]
    split = date(2015, 1, 1)
    return [day for day in days if day < split], [day for day in days if day >= split]


LATE_LISTING = {"SSE.512100": date(2016, 11, 4)}
CLOCK = {"event": "clock", "schedule": "session_close", "every_sessions": 5}
ONCE = {**CLOCK, "once_when_ready": True}


def test_china_batch_notebook_reads_unified_results():
    path = CHINA / "05_joseph_batch.ipynb"
    cells = json.loads(path.read_text())["cells"]
    code = [cell for cell in cells if cell["cell_type"] == "code"]
    source = "".join("".join(cell["source"]) for cell in code)
    config = (CHINA / "batch.yaml").read_text()
    settings = yaml.safe_load(config)
    # A clean kernel runs the installed command from an empty directory, binds the
    # frozen revisions into an effective copy there and reads the unified results only.
    assert '"batch", "--path-config", "batch.yaml", "--dir-output", "output"' in source
    assert "cwd=work" in source and 'if key != "PYTHONPATH"' in source
    assert 'shutil.which("joseph")' in source and "joseph_mini.__file__" in source
    assert 'sysconfig.get_path("purelib")' in source
    assert 'os.environ.get("CHINA_ETF_FROZEN_ROOT")' in source and '"revisions"' in source
    assert "yaml.safe_dump(effective" in source
    assert "read_results(output)" in source and "def verify(" not in source
    assert "xc.get_calendar(" in source and '"XSHG"' in source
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
    assert settings["dal"] == {
        "sources": {
            "daily_bars": ["china_etf_daily"],
            "trading_calendar": ["china_etf_daily"],
        }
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
        assert rule["klass"] == "SelectAll" and not rule.get("params")
        assert rule["subscriptions"] == [ONCE if rule["id"] != "Equal_weight" else CLOCK]
    for rule in settings["strategies"][:3]:
        assert rule["klass"] == "TopK" and rule["subscriptions"] == [CLOCK]
    assert settings["accounts"] == [
        {"id": name, "initial_capital": 100000, "lot_size": 1} for name in INSTANCES
    ]
    assert settings["portfolios"] == [
        {
            "id": "top1_equal",
            "klass": "EqualWeight",
            "subscriptions": [{"event": "snapshot"}],
            "params": {"gross": 1.0},
        },
        {
            "id": "top2_equal",
            "klass": "EqualWeight",
            "subscriptions": [{"event": "snapshot"}],
            "params": {"gross": 1.0},
        },
        {
            "id": "top2_inverse",
            "klass": "InverseVolatility",
            "subscriptions": [{"event": "snapshot"}],
            "params": {"gross": 1.0, "factor": "risk"},
        },
        *[
            {
                "id": f"bench_{name[-6:]}",
                "klass": "EqualWeight",
                "subscriptions": [{"event": "snapshot"}],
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
        "klass": "NaiveBarGateway",
        "params": {"participation": 1.0, "commission_bp": 5, "round_fees": False},
    }
    assert (
        not ({"plugins", "cash_plugin", "sizers", "executions", "risk_managers"} - {"plugins"})
        & settings.keys()
    )
    absolute_path = re.compile(r"(?<![\w./])/[^/\s]+/")
    assert not absolute_path.search(config)
    assert "worktrees" not in config and "revisions" not in settings["dal"]
    outputs = [out for cell in code for out in cell["outputs"]]
    assert [cell["execution_count"] for cell in code] == list(range(1, len(code) + 1))
    assert all(out["output_type"] != "error" for out in outputs)
    assert any("image/png" in out.get("data", {}) for out in outputs)
    tables = ["".join(o.get("data", {}).get("text/plain", [])) for o in outputs]
    text = "\n".join(tables)
    messages = "".join("".join(o.get("text", [])) for o in outputs)
    assert "Configuration:" in messages and "Results:" in messages
    assert config.strip() not in messages and not absolute_path.search(messages)
    assert all(
        key in text for key in ("Net P&L", "Sharpe", "Calmar", *BENCHMARKS, "Top2 inverse vol")
    )
    assert all(str(year) in text for year in range(2015, 2025))
    rows = [
        line.split()[3:]
        for table in tables
        for line in table.splitlines()
        if line.startswith("Total return (%)")
    ]
    lesson = json.loads((CHINA / "04_joseph_full.ipynb").read_text())["cells"]
    other = [
        "".join(o.get("data", {}).get("text/plain", []))
        for cell in lesson
        if cell["cell_type"] == "code"
        for o in cell["outputs"]
    ]
    expected = [
        line.split()[3:]
        for table in other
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
    step = next(
        item["every_sessions"]
        for item in settings["strategies"][0]["subscriptions"]
        if "every_sessions" in item
    )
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
        for table in ("fills", "positions", "ledger"):
            outside = set(tables[table].column("trading_date").to_pylist()) - set(days)
            require(
                not outside,
                f"{name}: {table} fall outside the daily account on {min(outside, default=None)}",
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
            clock = next(
                item for item in rules[name]["subscriptions"] if item.get("event") == "clock"
            )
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
                next_session = next((day for day in sessions if day > row["trading_date"]), None)
                require(
                    row.get("execution_date") == next_session and next_session is not None,
                    f"{name}: suspended-basket execution date is not the next session",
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

    def ledger(kind, amount):
        return table(
            "Top1",
            "ledger",
            {"trading_date": sessions[:2], "entry_type": kind, "amount": amount},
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
    review = rows[1]["trading_date"]
    rows[1]["payload"] = json.dumps({"score": 0.1, "skipped_suspended": ["SSE.510050"]})
    for row in rows:
        row["execution_date"] = next(day for day in SESSIONS if day > row["trading_date"])
    batch.instances["Top1"].tables["decisions"] = pa.Table.from_pylist(rows)
    verify(batch, *args)
    rows[1]["execution_date"] = review
    batch.instances["Top1"].tables["decisions"] = pa.Table.from_pylist(rows)
    with pytest.raises(RuntimeError, match="execution date is not the next session"):
        verify(batch, *args)
    rows[1]["execution_date"] = next(day for day in SESSIONS if day > review)
    rows[1]["payload"] = json.dumps({"skipped_suspended": []})
    batch.instances["Top1"].tables["decisions"] = pa.Table.from_pylist(rows)
    with pytest.raises(RuntimeError, match="invalid suspended-basket evidence"):
        verify(batch, *args)


@pytest.mark.parametrize("exit_code", [0, 7])
def test_china_batch_command_cell_keeps_logs_private(tmp_path, capsys, exit_code):
    """The live command cell must not echo process output or exception details."""
    import os
    import traceback

    root = tmp_path / "private-root"
    (root / "daily_bars").mkdir(parents=True)
    (root / "trading_calendar").mkdir()
    work = tmp_path / "china-etf-batch-test"
    work.mkdir()
    secret = "sensitive-example-value"
    completed = SimpleNamespace(returncode=exit_code, stdout=secret, stderr=secret)
    cells = json.loads((CHINA / "05_joseph_batch.ipynb").read_text())["cells"]
    source = "".join(cells[4]["source"])
    settings = yaml.safe_load((CHINA / "batch.yaml").read_text())
    namespace = {
        "Path": Path,
        "work": work,
        "shutil": SimpleNamespace(which=lambda _name: "/env/bin/joseph"),
        "sys": SimpleNamespace(executable="/env/bin/python"),
        "sysconfig": SimpleNamespace(get_path=lambda _name: "/env/site"),
        "joseph_mini": SimpleNamespace(__file__="/env/site/joseph_mini/__init__.py"),
        "importlib": SimpleNamespace(metadata=SimpleNamespace(version=lambda _name: "1")),
        "frozen_root": str(root),
        "settings": settings,
        "yaml": yaml,
        "os": os,
        "subprocess": SimpleNamespace(run=lambda *_args, **_kwargs: completed),
        "traceback": traceback,
    }
    if exit_code:
        with pytest.raises(RuntimeError, match="Batch failed") as error:
            exec(compile(source, "05-command-cell", "exec"), namespace)  # noqa: S102
        assert secret not in str(error.value) and str(root) not in str(error.value)
        assert (work / "diagnostic.log").is_file()
    else:
        exec(compile(source, "05-command-cell", "exec"), namespace)  # noqa: S102
    assert capsys.readouterr().out == ""
    assert (work / "stdout.log").read_text() == secret
    assert (work / "stderr.log").read_text() == secret


@pytest.mark.parametrize("damage", ["none", "empty", "missing", "duplicate", "owner"])
def test_china_batch_read_cell_guards_account_records(tmp_path, damage, capsys):
    """Exercise the teaching cell itself, before the report cells can run."""
    import traceback

    import exchange_calendars as xc

    settings = yaml.safe_load((CHINA / "batch.yaml").read_text())
    batch = _unified(settings, {"joseph-mini": "1.0"})
    if damage == "empty":
        batch.run["account_daily"] = []
    elif damage == "missing":
        batch.run["account_daily"].pop(0)
    elif damage == "duplicate":
        batch.run["account_daily"].insert(1, batch.run["account_daily"][0].copy())
    elif damage == "owner":
        batch.run["strategies"][0]["account"] = "Top2_equal"
    path = CHINA / "05_joseph_batch.ipynb"
    cells = json.loads(path.read_text())["cells"]
    source = next(
        "".join(c["source"])
        for c in cells
        if "batch = read_results(output)" in "".join(c["source"])
    )
    namespace = {
        "xc": xc,
        "warmup_year": 2014,
        "settings": settings,
        "read_results": lambda _output: batch,
        "output": tmp_path,
        "work": tmp_path,
        "traceback": traceback,
        "require": require,
    }
    if damage == "none":
        exec(compile(source, str(path), "exec"), namespace)  # noqa: S102
        assert "Results: 8 accounts, 2431 sessions" in capsys.readouterr().out
    else:
        with pytest.raises(RuntimeError, match="Batch results failed validation") as error:
            exec(compile(source, str(path), "exec"), namespace)  # noqa: S102
        assert str(tmp_path) not in str(error.value)
        assert (tmp_path / "diagnostic.log").is_file()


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
    verify(
        read_results(Path(output)),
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


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Verify published China ETF Batch results")
    parser.add_argument("output", type=Path)
    parser.add_argument("config", type=Path)
    arguments = parser.parse_args()
    _verify_real_result(arguments.output, arguments.config)
