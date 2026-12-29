"""Readers should see a complete example without starting a kernel."""

import hashlib
import json
import math
import re
from bisect import bisect_left
from datetime import date, datetime, time
from decimal import ROUND_CEILING, ROUND_FLOOR, Decimal
from fractions import Fraction
from pathlib import Path
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest
import yaml

CHINA = Path(__file__).resolve().parents[2] / "notebooks/dual-momentum/china-etf"
POOL = ["SSE.510050", "SSE.510300", "SSE.510500", "SSE.512100"]
STRATEGIES = ["Top1", "Top2_equal", "Top2_inverse_vol"]
BENCHMARKS = ["Equal weight", *POOL]
INSTANCES = [*STRATEGIES, "Equal_weight", *POOL]
PLUGINS = ["joseph_dal_cnequity"]
PACKAGES = (
    "joseph-mini",
    "joseph-alpha",
    "joseph-dal",
    "joseph-api",
    "joseph-trading-gw",
    "joseph-trading-gw-bar",
    "pyarrow",
)


def test_china_notebooks_save_executed_examples(monkeypatch):
    monkeypatch.syspath_prepend(
        str(Path(__file__).resolve().parents[2] / "notebooks/dual-momentum")
    )
    from symbol_identity import CHINA_POOL

    paths = sorted(CHINA.glob("*.ipynb"))
    assert [p.name[:2] for p in paths] == ["01", "02", "03", "04", "05"]
    reconciliations = []
    reports = []
    for path in paths:
        cells = json.loads(path.read_text())["cells"]
        code = [cell for cell in cells if cell["cell_type"] == "code"]
        outputs = [out for cell in code for out in cell["outputs"]]
        if path.name.startswith(("04", "05")):
            display = json.dumps(outputs)
            assert "spot-bar: cnequity_daily" in display
            assert "trading-calendar: cnequity_calendar" in display
        if path.name.startswith("05"):
            assert len(code) == 5
            assert code[0]["execution_count"] == 1 and code[0]["outputs"]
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
        counts = list(range(1, len(code) + 1))
        assert [cell["execution_count"] for cell in code] == counts, path
        assert all(out["output_type"] != "error" for out in outputs), path
        assert any("image/png" in out.get("data", {}) for out in outputs), path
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
        if path.name.startswith("02"):
            assert "from joseph_" not in source and "from reference import run" in source
        if path.name.startswith("03"):
            assert "from joseph_dal" in source and "from reference import run" in source
            assert "from joseph_mini" not in source
        if path.name.startswith("04"):
            assert "from joseph_alpha." in source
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
        if not path.name.startswith("01"):
            assert "chart(values, drawdowns, main)" in source
            for marker in ("Mean Rank IC", "Total return (%)", "Calendar year (%)"):
                for table in tables:
                    if marker in table:
                        assert all(
                            name in table for name in ("Top1", "Top2 equal", "Top2 inverse vol")
                        )
            text = "\n".join(tables)
            # Compare the same ETFs even when the engine uses exchange-prefixed symbols.
            if path.name.startswith("04"):
                for symbol, ticker in CHINA_POOL.items():
                    assert symbol in text
                    tables = [table.replace(symbol, ticker) for table in tables]
                text = "\n".join(tables)
            # Both gross and funded results must match the independent path.
            rows = [
                line.split() for line in text.splitlines() if line.startswith("Total return (%)")
            ]
            assert len(rows) == 2, path
            assets = ("510050.SH", "510300.SH", "510500.SH", "512100.SH")
            width = 7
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
        else:
            assert "load_with_receipt" in source and "require_replayable=True" in source
            assert "window.dropna(axis=1)" in source
            assert "synthetic" not in json.dumps(cells).lower() and "fixture(" not in source
            output = "".join("".join(o.get("text", [])) for o in outputs)
            assert "signal cutoff 2014-12-31" in output
            assert "earliest trade 2015-01-05" in output
            assert "Account P&L" in output
    assert len(reports) == 3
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
DECISION = f"{FIRST}#0"
ORDER = "target-2014-12-31-0-0"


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
        "corporate_actions": ["[]"] * count,
    }


def _funded_ledger(*trades):
    """Fixture cash entries for (session, fill ID, fund, signed trade value, fee)."""
    import pyarrow as pa

    rows = []

    def post(day, kind, amount, source=None, symbol=None):
        balance = rows[-1]["balance_after"] if rows else 0.0
        rows.append(
            {
                "trading_date": day,
                "timestamp": f"{day}T15:00:00",
                "entry_id": f"L{len(rows) + 1:06d}",
                "entry_type": kind,
                "amount": amount,
                "balance_after": balance + amount,
                "source_id": source,
                "symbol": symbol,
            }
        )

    post(FIRST, "INIT", 100000.0)
    for day, source, symbol, value, fee in trades:
        post(day, "TRADE_VALUE", value, source, symbol)
        post(day, "COMMISSION", -fee, source, symbol)
    return pa.Table.from_pylist(rows)


def _unified(settings, installed):
    """A complete unified result shaped like read_results output over the real calendar."""
    import pyarrow as pa

    sessions = SESSIONS
    # The late-listed fund trades one session after its first eligible review.
    grid = (HISTORY + sessions)[len(HISTORY) - 1 :: 5]
    listing = sessions.index(min(day for day in sessions if day >= LATE_LISTING["SSE.512100"]))
    eligible = min(day for day in grid if day >= sessions[listing + 180])
    late_from = sessions.index(eligible) + 1
    account_daily = []
    instances, records = {}, []
    for name in INSTANCES:
        main = name in STRATEGIES
        days = sessions[late_from:] if name == "SSE.512100" else sessions
        first = FIRST if name != "SSE.512100" else eligible
        decision = f"{first}#0"
        order_id = f"target-{first}-0-0"
        reviews = (
            [day for day in grid if day < sessions[-1]]
            if name in (*STRATEGIES, "Equal_weight")
            else [first]
        )
        decision_ids = [f"{day}#0" for day in reviews]
        symbol = name if name in POOL else "SSE.510050"
        filled_day = days[0]
        daily = _daily(sessions)
        daily["fill_count"][sessions.index(filled_day)] = 1
        daily["fees"][sessions.index(filled_day)] = 5.0
        account_daily.extend(
            {
                "account": name,
                "trading_date": day.isoformat(),
                "fill_count": count,
                "fees": count * 5.0,
            }
            for day, count in zip(sessions, daily["fill_count"], strict=True)
        )
        instances[name] = SimpleNamespace(
            summary={"terminal_equity": 101000.0, "total_fees": 5.0, "fill_count": 1},
            tables={
                "daily": pa.table(daily),
                "positions": pa.table(
                    {
                        "trading_date": days[:1],
                        "symbol": [symbol],
                        "direction": ["LONG"],
                        "quantity": [100.0],
                        "avg_price": [10.0],
                        "margin": [0.0],
                    }
                ),
                "fills": pa.table(
                    {
                        "trading_date": days[:1],
                        "timestamp": [f"{filled_day}T15:00:00"],
                        "fill_id": ["f1"],
                        "order_id": [order_id],
                        "symbol": [symbol],
                        "side": ["BUY"],
                        "offset": ["OPEN"],
                        "fill_price": [10.0],
                        "fill_quantity": [100.0],
                        "fee": [5.0],
                        "submitted_at": [f"{first}T15:00:00"],
                        "filled_at": [f"{filled_day}T15:00:00"],
                    }
                ),
                "ledger": _funded_ledger((filled_day, "f1", symbol, -1000.0, 5.0)),
                "orders": pa.table(
                    {
                        "trading_date": days[:1],
                        "order_id": [order_id],
                        "decision_id": [decision],
                        "kind": ["decision"],
                        "symbol": [symbol],
                        "side": ["BUY"],
                        "offset": ["OPEN"],
                        "quantity": [100.0],
                        "status": ["FILLED"],
                        "filled_quantity": [100.0],
                        "average_fill_price": [10.0],
                        "reason": [None],
                        "submitted_at": [f"{first}T15:00:00"],
                        "placed_at": [f"{filled_day}T15:00:00"],
                        "filled_at": [f"{filled_day}T15:00:00"],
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
                        "trading_date": [first],
                        "timestamp": [f"{filled_day}T15:00:00"],
                        "order_id": [order_id],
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
                        "symbol": [symbol] * len(reviews),
                        "target_quantity": [None] * len(reviews),
                        "weight": [1.0] * len(reviews),
                        "payload": [
                            json.dumps({"score": 0.1, "as_of": f"{day}T15:00:00"})
                            for day in reviews
                        ],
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
                "files": {key: f"{name}/{key}.parquet" for key in instances[name].tables},
                "decisions_recorded": True,
            }
            for name in INSTANCES
        ],
    }
    run = {
        "versions": dict(installed),
        "strategies": records,
        "account_daily": account_daily,
    }
    return SimpleNamespace(manifest=manifest, instances=instances, run=run)


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def label(name):
    return name.replace("_", " ")


def _verify_fill_ledger(name, ledger, orders, fills, stamp):
    """Use the funded account's own postings, keyed by fill ID within this instance."""
    postings = {}
    for entry in ledger.to_pylist():
        kind = entry.get("entry_type")
        if kind not in ("TRADE_VALUE", "COMMISSION"):
            continue
        key = (entry.get("source_id"), kind)
        require(key not in postings, f"{name}: missing or duplicate account ledger posting")
        postings[key] = entry

    fees = {}
    values = {}
    for fill in fills:
        price, fee = fill.get("fill_price"), fill.get("fee")
        require(
            all(
                isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)
                for x in (price, fee)
            )
            and price > 0
            and fee >= 0,
            f"{name}: invalid fill price or fee",
        )
        # Funded ETF accounting posts signed decimal proceeds before the commission.
        value = float(Decimal(str(fill["fill_quantity"])) * Decimal(str(price)))
        values.setdefault(fill["order_id"], []).append(value)
        fees.setdefault(fill["trading_date"], []).append(Fraction(str(fee)))
        if fill["side"] == "BUY":
            value = -value
        for kind, amount in (("TRADE_VALUE", value), ("COMMISSION", -fee)):
            entry = postings.pop((fill["fill_id"], kind), None)
            require(entry is not None, f"{name}: missing or duplicate account ledger posting")
            require(
                entry.get("symbol") == fill["symbol"]
                and entry.get("trading_date") == fill["trading_date"]
                and stamp(entry.get("timestamp")) == stamp(fill["timestamp"])
                and entry.get("amount") == amount,
                f"{name}: account ledger differs for {fill['fill_id']} {kind}",
            )
    require(not postings, f"{name}: account ledger has unmatched fill postings")
    for order in orders.values():
        if order["status"] == "FILLED":
            average = order.get("average_fill_price")
            require(
                isinstance(average, (int, float))
                and not isinstance(average, bool)
                and math.isclose(
                    average,
                    math.fsum(values[order["order_id"]]) / order["filled_quantity"],
                    rel_tol=1e-12,
                ),
                f"{name}: order average differs from account fills",
            )
    return {day: sum(amounts, Fraction()) for day, amounts in fees.items()}


def _verify_final_sales(name, tables, sessions, orders, fills):
    """A window-end sale needs a long holding left after the last regular trades."""
    symbols = {row["symbol"] for row in orders.values() if row["kind"] == "finalization"}
    if not symbols:
        return
    last = sessions[-1]
    positions = tables["positions"].to_pylist()
    actions = json.loads(tables["daily"]["corporate_actions"][-1].as_py() or "[]")
    for symbol in symbols:
        prior = [
            row
            for row in positions
            if row["symbol"] == symbol and row["trading_date"] == sessions[-2]
        ]
        require(
            len(prior) == 1 and prior[0]["direction"] == "LONG" and prior[0]["quantity"] > 0,
            f"{name}: finalization lacks position evidence for {symbol}",
        )
        units = prior[0]["quantity"]
        for action in actions:
            if action["symbol"] == symbol and action["action"] == "conversion":
                require(action["units"] == units, f"{name}: finalization conversion differs")
                units = action["new_units"]
        sold = math.fsum(
            fill["fill_quantity"]
            for fill in fills
            if fill["trading_date"] == last and fill["symbol"] == symbol and fill["side"] == "SELL"
        )
        bought = math.fsum(
            fill["fill_quantity"]
            for fill in fills
            if fill["trading_date"] == last and fill["symbol"] == symbol and fill["side"] == "BUY"
        )
        closing = [
            row for row in positions if row["symbol"] == symbol and row["trading_date"] == last
        ]
        require(
            sold <= units
            and len(closing) <= 1
            and all(row["direction"] == "LONG" for row in closing)
            and sum(row["quantity"] for row in closing) == units + bought - sold,
            f"{name}: finalization differs from holdings for {symbol}",
        )


def _check_trade_structure(name, tables, history, sessions):
    """Reconcile trades and holdings without certifying who initiated a sale."""
    zone = ZoneInfo("Asia/Shanghai")
    calendar = history[-1:] + sessions
    following = dict(zip(calendar[:-1], sessions, strict=True))
    exchange_days = set(calendar)

    def stamp(value):
        try:
            parsed = datetime.fromisoformat(value) if isinstance(value, str) else value
            if not isinstance(parsed, datetime):
                raise TypeError("missing timestamp")
            return parsed.replace(tzinfo=zone) if parsed.tzinfo is None else parsed.astimezone(zone)
        except (TypeError, ValueError):
            raise RuntimeError(f"{name}: invalid timestamp {value!r}") from None

    def close(value, day):
        actual = stamp(value)
        require(
            day in exchange_days and actual.date() == day and actual.time() == time(15),
            f"{name}: timestamp is not a session close",
        )
        return actual

    decisions = {}
    for row in tables["decisions"].to_pylist():
        decision_id = row.get("decision_id")
        require(isinstance(decision_id, str) and decision_id, f"{name}: missing decision ID")
        when = close(row.get("timestamp"), row["trading_date"])
        payload = json.loads(row["payload"])
        require(stamp(payload.get("as_of")) == when, f"{name}: decision as_of differs")
        pair = (row["trading_date"], when)
        require(
            decision_id not in decisions or decisions[decision_id] == pair,
            f"{name}: inconsistent decision group",
        )
        decisions[decision_id] = pair

    orders = {}
    eligibility = {}
    for row in tables["orders"].to_pylist():
        order_id = row.get("order_id")
        require(
            isinstance(order_id, str) and order_id and order_id not in orders,
            f"{name}: duplicate or missing order ID",
        )
        orders[order_id] = row
        require(
            row.get("symbol") in POOL
            and (row.get("side"), row.get("offset")) in (("BUY", "OPEN"), ("SELL", "CLOSE")),
            f"{name}: invalid ETF order instrument or direction",
        )
        if name in POOL:
            require(row["symbol"] == name, f"{name}: order belongs to another fund")
        decision_id = row.get("decision_id")
        # Batch classifies finalization by the reserved order ID prefix.
        # A label alone must never exempt a decision from next-close timing.
        finalization = order_id.startswith("backtest-finalize-")
        if row.get("kind") == "finalization":
            require(
                finalization and decision_id is None and row.get("trading_date") == sessions[-1],
                f"{name}: invalid finalization identity",
            )
            require(
                (row["side"], row["offset"]) == ("SELL", "CLOSE")
                and stamp(row.get("submitted_at")).date() == sessions[-1],
                f"{name}: finalization must close a long ETF position on the last session",
            )
            continue
        require(
            row.get("kind") == "decision" and not finalization,
            f"{name}: invalid decision order kind",
        )
        require(decision_id in decisions, f"{name}: order has unknown decision")
        day, when = decisions[decision_id]
        require(stamp(row.get("submitted_at")) == when, f"{name}: incorrect order submission")
        require(day in following, f"{name}: no next session")
        eligible = datetime.combine(following[day], time(15), zone)
        eligibility[order_id] = eligible
        if row.get("placed_at") is not None:
            require(stamp(row["placed_at"]) >= eligible, f"{name}: order placed before eligibility")

    grouped = {key: [] for key in orders}
    fill_ids = set()
    daily_counts = {}
    trades = tables["fills"].to_pylist()
    for row in trades:
        fill_id, order_id = row.get("fill_id"), row.get("order_id")
        require(
            isinstance(fill_id, str) and fill_id and fill_id not in fill_ids,
            f"{name}: duplicate or missing fill ID",
        )
        fill_ids.add(fill_id)
        require(order_id in orders, f"{name}: orphan fill")
        order = orders[order_id]
        require(
            all(row.get(key) == order.get(key) for key in ("symbol", "side", "offset")),
            f"{name}: fill differs from order",
        )
        submitted = stamp(row.get("submitted_at"))
        require(
            submitted == stamp(order.get("submitted_at")),
            f"{name}: fill submission differs from order",
        )
        when = close(row.get("timestamp"), row["trading_date"])
        require(stamp(row.get("filled_at")) == when, f"{name}: fill timestamps differ")
        if order.get("kind") == "decision":
            eligible = eligibility[order_id]
            require(when >= eligible, f"{name}: fill before eligibility")
            require(when == eligible, f"{name}: delayed fill lacks activity evidence")
            require(order.get("placed_at") is not None, f"{name}: missing placement for fill")
        else:
            require(row["trading_date"] == sessions[-1], f"{name}: early finalization fill")
        require(submitted <= when, f"{name}: submission after fill")
        if order.get("placed_at") is not None:
            placed = stamp(order["placed_at"])
            require(submitted <= placed, f"{name}: placement before submission")
            require(placed <= when, f"{name}: placement after fill")
        quantity = row.get("fill_quantity")
        require(
            isinstance(quantity, (int, float))
            and not isinstance(quantity, bool)
            and math.isfinite(quantity)
            and quantity > 0,
            f"{name}: invalid fill quantity",
        )
        grouped[order_id].append((when, quantity))
        daily_counts[row["trading_date"]] = daily_counts.get(row["trading_date"], 0) + 1

    cancellations = {}
    for action in tables["actions"].to_pylist():
        key = action.get("order_id")
        if key in orders and orders[key]["kind"] == "finalization":
            require(action.get("decision_id") is None, f"{name}: finalization linked to decision")
        if action.get("action") == "cancel":
            require(
                key in orders and key not in cancellations and orders[key]["status"] == "CANCELLED",
                f"{name}: orphan or conflicting cancellation",
            )
            cancellations[key] = action

    for order_id, order in orders.items():
        fills = grouped[order_id]
        quantity, filled = order.get("quantity"), order.get("filled_quantity")
        require(
            all(
                isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)
                for x in (quantity, filled)
            )
            and quantity > 0
            and 0 <= filled <= quantity,
            f"{name}: invalid order quantity",
        )
        require(
            math.fsum(q for _, q in fills) == filled,
            f"{name}: order fill quantity mismatch",
        )
        status = order.get("status")
        if status == "FILLED":
            require(order.get("reason") is None, f"{name}: FILLED order carries a failure reason")
            require(
                bool(fills) and filled == quantity,
                f"{name}: FILLED order lacks complete fills",
            )
            require(
                stamp(order.get("filled_at")) == max(t for t, _ in fills),
                f"{name}: order last fill differs",
            )
            require(
                order.get("trading_date") == max(t for t, _ in fills).date(),
                f"{name}: order terminal date differs",
            )
        elif status == "CANCELLED":
            require(
                not fills and filled == 0, f"{name}: partial cancellation lacks remainder evidence"
            )
            require(
                order.get("filled_at") is None
                and order.get("average_fill_price") is None
                and order.get("reason") == "insufficient cash at execution",
                f"{name}: cancellation lacks evidence",
            )
            action = cancellations.get(order_id)
            require(
                action
                and action.get("reason") == order["reason"]
                and action.get("decision_id") == order["decision_id"]
                and order_id in eligibility,
                f"{name}: cancellation confirmation missing",
            )
            # The action is keyed by review date. Its timestamp identifies
            # the terminal session, without inventing an order cancellation time.
            terminal = order.get("trading_date")
            require(
                action.get("trading_date") == decisions[order["decision_id"]][0]
                and terminal == eligibility[order_id].date()
                and stamp(action.get("timestamp")).date() == terminal
                and stamp(action.get("timestamp")) >= eligibility[order_id]
                and (
                    order.get("placed_at") is None
                    or stamp(order["placed_at"]) <= stamp(action["timestamp"])
                ),
                f"{name}: cancellation session differs",
            )
        elif status == "REJECTED":
            raise RuntimeError(f"{name}: rejection lacks independent evidence")
        else:
            raise RuntimeError(f"{name}: unsupported or unproven order status {status!r}")
    if not fill_ids:
        require(
            not any(tables["positions"]["quantity"].to_pylist()), f"{name}: holdings without fills"
        )
    _verify_final_sales(name, tables, sessions, orders, trades)
    require("ledger" in tables, f"{name}: account ledger missing")
    daily_fees = _verify_fill_ledger(name, tables["ledger"], orders, trades, stamp)
    for row in tables["daily"].to_pylist():
        require(
            type(row["fill_count"]) is int
            and row["fill_count"] == daily_counts.get(row["trading_date"], 0),
            f"{name}: daily fill count differs",
        )
        require(
            type(row.get("fees")) in (int, float)
            and math.isfinite(row["fees"])
            and Fraction(str(row["fees"])) == daily_fees.get(row["trading_date"], 0),
            f"{name}: daily fees differ from account fills",
        )


def _verify_trade_timing(name, tables, history, sessions):
    """Only independently attributed exits could bypass decision timing."""
    _check_trade_structure(name, tables, history, sessions)
    # The writer derives kind from the ID prefix. Neither a balanced position
    # nor the submission clock establishes that the engine initiated the sale.
    for order in tables["orders"].to_pylist():
        if order["kind"] == "finalization":
            raise RuntimeError(
                f"{name}: independent finalization origin missing for {order['order_id']}"
            )


def _check_course_consistency(
    batch, settings, benchmarks, first_review, history, lookback, late_listing, installed, sessions
):
    """Check declared account relationships and trade timing within the supplied tables."""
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
            "decision_timing" not in entry or entry["decision_timing"] == "next_close",
            f"{entry['instance_id']}: decision timing is {entry.get('decision_timing')}, not next_close",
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
    account_counts = {}
    account_fees = {}
    for row in run.get("account_daily", []):
        account_fees.setdefault(row["account"], []).append(row.get("fees"))
        account_counts.setdefault(row["account"], []).append(row.get("fill_count"))
        accounts.setdefault(row["account"], []).append(date.fromisoformat(row["trading_date"]))
    missing = sorted(capital.keys() - accounts.keys())
    require(not missing, f"account records missing: {missing}")
    require(not accounts.keys() - capital.keys(), "undeclared account records")
    records = {item["instance_id"]: item for item in run.get("strategies", [])}
    missing = [name for name in batch.instances if name not in records]
    require(not missing, f"run records missing: {missing}")
    entries_by_id = {entry["instance_id"]: entry for entry in manifest["instances"]}
    require(
        len(entries_by_id) == len(manifest["instances"])
        and entries_by_id.keys() == batch.instances.keys()
        and len(records) == len(run["strategies"]),
        "ambiguous account table sources",
    )
    step = settings["strategies"][0]["schedule"]["every_trading_days"]
    grid = (history + sessions)[len(history) - 1 :: step]
    rules = {rule["id"]: rule for rule in settings["strategies"]}
    for name, instance in batch.instances.items():
        tables = instance.tables
        # read_results binds each table to the instance directory in the manifest.
        # The IDs inside those files are local and can repeat across accounts.
        files = entries_by_id[name].get("files")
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
            require(
                isinstance(files, dict) and files.get(table) == f"{name}/{table}.parquet",
                f"{name}: account table source missing or inconsistent for {table}",
            )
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
        _verify_trade_timing(name, tables, history, sessions)
        require(
            all(type(n) is int for n in account_counts[owner])
            and account_counts[owner] == tables["daily"]["fill_count"].to_pylist(),
            f"{name}: account fill count differs",
        )
        require(
            account_fees[owner] == tables["daily"]["fees"].to_pylist(),
            f"{name}: account fees differ",
        )
    require(
        any(instance.tables["fills"].num_rows for instance in batch.instances.values()),
        "no executed trades in course results",
    )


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
    warm_init = _unified(settings, installed)
    tables = warm_init.instances["Top1"].tables
    assert tables["ledger"].to_pylist()[0]["trading_date"] == HISTORY[-1]
    _check_course_consistency(warm_init, *args)
    tables["ledger"] = tables["ledger"].slice(0, 1)
    with pytest.raises(RuntimeError, match="Top1: missing or duplicate account ledger"):
        _check_course_consistency(warm_init, *args)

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
                    "decision_id": [DECISION, "off-grid#0"],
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
            "Top1: order target-2014-12-31-0-0 of kind decision carries no decision ID",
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
        (
            lambda b: b.run["account_daily"][0].update(fill_count=0),
            "Top1: account fill count differs",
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
            _check_course_consistency(batch, *args)
    # A warm-up ending the session before the first review also counts the review close.
    for warmup in (HISTORY[-181:-1], WARMUP[:-1]):
        batch = _unified(settings, installed)
        batch.run["strategies"][0]["warmup_dates"] = [day.isoformat() for day in warmup]
        _check_course_consistency(batch, *args)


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
        _check_course_consistency(batch, *args)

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
        _check_course_consistency(batch, *args)

    batch = _unified(settings, installed)
    table = batch.instances["Top1"].tables["decisions"]
    rows = table.to_pylist()
    rows[1]["payload"] = json.dumps(
        {
            "score": 0.1,
            "as_of": f"{rows[1]['trading_date']}T15:00:00",
            "skipped_suspended": ["SSE.510050"],
        }
    )
    for row in rows:
        row["execution_date"] = row["trading_date"]
    batch.instances["Top1"].tables["decisions"] = pa.Table.from_pylist(rows)
    _check_course_consistency(batch, *args)
    rows[1]["execution_date"] = next(day for day in SESSIONS if day > rows[1]["trading_date"])
    batch.instances["Top1"].tables["decisions"] = pa.Table.from_pylist(rows)
    with pytest.raises(
        RuntimeError, match="suspended-basket execution date is not the review close"
    ):
        _check_course_consistency(batch, *args)
    rows[1]["execution_date"] = rows[1]["trading_date"]
    rows[1]["payload"] = json.dumps({"skipped_suspended": []})
    batch.instances["Top1"].tables["decisions"] = pa.Table.from_pylist(rows)
    with pytest.raises(RuntimeError, match="invalid suspended-basket evidence"):
        _check_course_consistency(batch, *args)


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


def _result_documents(output, *, historical):
    """Dispatch on the two original declarations before invoking the reader."""
    try:
        manifest = json.loads((output / "manifest.json").read_text())
        require(isinstance(manifest, dict), "invalid manifest")
        version = manifest.get("format_version")
        if historical:
            require(version in ("v2", "v3"), "historical trace requires v2 or v3")
        else:
            require(version == "v3", "new result requires manifest format v3")
        require(manifest.get("run") == "run.json", "missing run declaration")
        run = json.loads((output / "run.json").read_text())
    except (OSError, ValueError) as exc:
        raise RuntimeError(f"result identity unavailable: {exc}") from exc
    expected = 1 if historical else 2
    require(
        isinstance(run, dict)
        and type(run.get("format_version")) is int
        and run["format_version"] == expected,
        f"expected integer run format {expected}",
    )
    require(
        manifest.get("date_source")
        == run.get("date_source")
        in (("config", "cli") if historical else ("config",)),
        "invalid date source",
    )
    return manifest, run


def _reject_retired(value, path):
    if isinstance(value, dict):
        for field in ("decision_timing", "execution_timing"):
            require(field not in value, f"retired {field} in {path}")
        for key, child in value.items():
            if isinstance(child, (dict, list)):
                _reject_retired(child, f"{path}.{key}")
    elif isinstance(value, list):
        for index, child in enumerate(value):
            if isinstance(child, (dict, list)):
                _reject_retired(child, f"{path}[{index}]")


def _new_result_identity(output):
    manifest, run = _result_documents(output, historical=False)
    _reject_retired(manifest, "manifest")
    _reject_retired(run, "run")
    require(
        manifest.get("status") == "complete"
        and manifest.get("instances")
        and all(row.get("decisions_recorded") is True for row in manifest["instances"]),
        "complete decision traces required",
    )
    return manifest, run


def _compare(actual, expected, path):
    """Compare declared values without letting Python equate True and 1."""
    if isinstance(expected, dict):
        require(
            isinstance(actual, dict) and actual.keys() == expected.keys(), f"{path} fields differ"
        )
        for key, value in expected.items():
            _compare(actual[key], value, f"{path}.{key}")
    elif isinstance(expected, list):
        require(isinstance(actual, list) and len(actual) == len(expected), f"{path} length differs")
        for index, value in enumerate(expected):
            _compare(actual[index], value, f"{path}[{index}]")
    else:
        require(
            actual == expected and isinstance(actual, bool) == isinstance(expected, bool),
            f"{path} differs",
        )


def _verify_course_config(settings, run):
    from importlib.metadata import entry_points

    from joseph_mini.batch_config import validate_batch_config
    from joseph_trading_gw_bar import BarGateway

    # The prepared YAML adds local input pins. Compare course rules before
    # model coercion, then compare the reader's normalized configuration.
    course = yaml.safe_load((CHINA / "batch.yaml").read_text())

    # Local input paths are projected by the writer. Verify pinned terms
    # separately against the prepared YAML, not absolute path spellings.
    def without_paths(document):
        require(isinstance(document.get("dal"), dict), "missing DAL configuration")
        return {
            **document,
            "dal": {
                key: value
                for key, value in document["dal"].items()
                if key not in ("revisions", "expected_records")
            },
        }

    _compare(without_paths(settings), course, "course")
    matches = [
        ep
        for ep in entry_points(group="joseph_trading_gw.gateways")
        if ep.name == "NaiveBarGateway"
    ]
    require(
        len(matches) == 1
        and matches[0].value == "joseph_trading_gw_bar:BarGateway"
        and matches[0].load() is BarGateway,
        "gateway registration is unverified",
    )
    config = validate_batch_config(settings)
    normalized = config.model_dump(mode="json")
    recorded = run.get("configuration")
    require(isinstance(recorded, dict), "missing run configuration")
    # Batch omits these empty defaults from the run document. Keep all
    # other normalized fields, including execution, owner and required features.
    for key, default in (
        ("settlement_cutoffs", None),
        ("session_close", None),
        ("execution_params", {}),
    ):
        if key not in recorded and normalized.get(key) == default:
            normalized.pop(key, None)
    _compare(without_paths(recorded), without_paths(normalized), "run")
    effective = run.get("effective_gateway_params")
    require(isinstance(effective, dict), "missing effective gateway parameters")
    for key, value in config.trading_gateway.effective.items():
        _compare(effective.get(key), value, f"effective gateway.{key}")


def _verify_execution_identity(manifest, run, settings, published):
    """Validate declared facts independently of the pending funding check."""
    _verify_course_config(settings, run)
    require(published.manifest == manifest and published.run == run, "reader identity differs")
    entries = manifest["instances"]
    records = run.get("strategies", [])
    require(
        [entry.get("instance_id") for entry in entries] == INSTANCES
        and [record.get("instance_id") for record in records] == INSTANCES
        and set(published.instances) == set(INSTANCES),
        "instance identity differs",
    )
    for key in ("start", "end"):
        require(run.get(key) == manifest.get(key) == str(settings[key]), f"run {key} differs")
    expected_sessions = [day.isoformat() for day in SESSIONS]
    fields = {
        "trigger",
        "gateway_id",
        "fill_policy",
        "funding_policy",
        "assumptions",
        "terms_id",
        "rounding_id",
    }
    for rule, entry, record in zip(settings["strategies"], entries, records, strict=True):
        name = rule["id"]
        require(
            entry.get("klass") == record.get("klass") == rule["klass"],
            f"{name}: strategy class differs",
        )
        require(record.get("portfolio") == rule["portfolio"], f"{name}: portfolio differs")
        require(
            record.get("account") == name
            and record.get("budget") == 100000
            and record.get("integer_lots") is True
            and record.get("execution_scope") == "independent_subledger",
            f"{name}: account identity differs",
        )
        require(
            record.get("identity", {}).get("timezone") == settings["timezone"]
            and record["identity"].get("clock") == "spot-bar",
            f"{name}: clock differs",
        )
        require(record.get("sessions") == expected_sessions, f"{name}: sessions differ")
        evidence = record.get("execution_evidence")
        require(
            isinstance(evidence, dict) and set(evidence) == fields,
            f"{name}: execution evidence fields differ",
        )
        for key, value in (
            ("trigger", "calendar"),
            ("gateway_id", "NaiveBarGateway"),
            ("fill_policy", "next_close"),
        ):
            require(evidence[key] == value, f"{name}: {key} differs")
        require(
            evidence["funding_policy"] == "sell_and_buy",
            f"{name}: funding policy conflicts with next_close",
        )
        require(isinstance(evidence["assumptions"], list), f"{name}: assumptions missing")
        for key in ("terms", "rounding"):
            require(
                evidence[f"{key}_id"] is None and f"{key}_unverified" in evidence["assumptions"],
                f"{name}: {key} identity unverified",
            )
        require(len(evidence["assumptions"]) == 2, f"{name}: unexpected execution assumptions")


def _read_historical_result(output):
    """Return the original trace for inspection. Timing labels do not prove fills."""
    from joseph_mini.batch_results import read_results

    manifest, run = _result_documents(output, historical=True)
    entries = manifest["instances"]
    records = run.get("strategies", [])
    require(len(records) == len(entries), "historical strategy count differs")
    for index, (entry, record) in enumerate(zip(entries, records, strict=True), 1):
        name = entry["instance_id"]
        if manifest["format_version"] == "v2":
            require(name == f"strategy-{index}", "historical ordinal differs")
        require(
            record.get("instance_id") == name
            and ("klass" not in record or record["klass"] == entry["klass"]),
            f"{name}: historical identity differs",
        )
        require("decision_timing" in entry, f"{name}: missing historical timing")
        if entry["decision_timing"] is None:
            require(
                manifest["format_version"] == "v3"
                and run.get("configuration", {}).get("decision_path") == "composed",
                f"{name}: invalid historical null timing",
            )
    return read_results(output)


def _read_audited(output, receipt):
    from joseph_mini import batch_results

    # Account identities come from the tracked course, never from the output.
    course = yaml.safe_load((CHINA / "batch.yaml").read_text())
    owners = {
        rule["id"]: rule["accounts"][0]
        for rule in course["strategies"]
        if len(rule["accounts"]) == 1
    }
    require(owners == {name: name for name in INSTANCES}, "unexpected course accounts")
    path = Path(receipt).resolve(strict=True)
    require(not path.is_relative_to(Path(output).resolve()), "external receipt required")
    run_id = json.loads(path.read_text())
    require(isinstance(run_id, str) and run_id.strip(), "invalid ownership receipt")
    audit = getattr(batch_results, "audit_results", None)
    require(callable(audit), "installed reader lacks account audit support")
    return audit(Path(output), run_id=run_id, owners=owners)


def _verify_real_result(output, config, *, receipt=None):
    """Run the same case checks on a published Batch output directory."""
    import importlib.metadata

    from joseph_mini.batch_results import read_results

    manifest, run = _new_result_identity(output)
    settings = yaml.safe_load(Path(config).read_text())
    installed = {name: importlib.metadata.version(name) for name in PACKAGES}
    _reject_retired(settings, "config")
    try:
        published = (
            read_results(Path(output)) if receipt is None else _read_audited(output, receipt)
        )
    except ValueError as exc:
        raise RuntimeError("installed reader rejected run format 2 or its evidence") from exc
    _verify_execution_identity(manifest, run, settings, published)
    account = published.instances["Equal_weight"].tables
    for instance in published.instances.values():
        _verify_corporate_actions(instance.tables, settings, Path(config).resolve().parent)
    assert date(2015, 4, 15) not in account["fills"]["trading_date"].to_pylist()
    _check_course_consistency(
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
    require(receipt is not None, "independent account origin missing for published trades")
    raise RuntimeError("next_close funding behavior awaits independent verification")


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


@pytest.mark.parametrize(
    "version,timing",
    [("v1", "same_close"), ("v2", "next_open"), ("v3", "next_close"), ("v3", None)],
)
def test_historical_trace_is_read_only_and_never_certifies(tmp_path, version, timing, capsys):
    import pyarrow as pa
    import pyarrow.parquet as pq
    from joseph_mini.batch_results import _SCHEMAS, _files, read_results

    trace = version != "v1"
    manifest = {
        "format_version": version,
        "status": "complete",
        "start": "2015-01-05",
        "end": "2015-01-05",
        "instances": [],
    }
    if version == "v3":
        manifest["receipts"] = {}
    run = {
        "format_version": 1,
        "configuration": {"decision_path": "composed"} if timing is None else {},
        "date_source": "cli",
        "start": manifest["start"],
        "end": manifest["end"],
        "strategies": [],
    }
    for index in (1, 2):
        name = f"strategy-{index}" if version != "v3" else INSTANCES[index - 1]
        (tmp_path / name).mkdir()
        files = _files(name, trace)
        identity = {"instance_id": name, "klass": f"Example{index}"}
        manifest["instances"].append(
            {
                **identity,
                "files": files,
                "provenance": [],
                "decision_timing": timing,
                "look_ahead_sensitive": None if timing is None else timing == "same_close",
                "decisions_recorded": True if trace else None,
            }
        )
        run["strategies"].append(identity)
        for table, filename in files.items():
            if table == "summary":
                (tmp_path / filename).write_text(
                    json.dumps({"terminal_equity": 100000.0, "total_fees": 0.0, "fill_count": 0})
                )
            else:
                pq.write_table(
                    pa.Table.from_pylist([], schema=_SCHEMAS[table]), tmp_path / filename
                )
    if trace:
        manifest.update(date_source="cli", run="run.json")
        (tmp_path / "run.json").write_text(json.dumps(run))
    (tmp_path / "manifest.json").write_text(json.dumps(manifest))

    def snapshot():
        return {p: p.read_bytes() for p in tmp_path.rglob("*") if p.is_file()}

    original = snapshot()
    if trace:
        result = _read_historical_result(tmp_path)
        assert result.run == run
        assert result.manifest["instances"] == manifest["instances"]
    else:
        assert read_results(tmp_path).run is None
        with pytest.raises(RuntimeError, match="historical trace"):
            _read_historical_result(tmp_path)
    with pytest.raises(
        RuntimeError, match="integer run format 2" if version == "v3" else "manifest format v3"
    ):
        _verify_real_result(tmp_path, CHINA / "batch.yaml")
    assert snapshot() == original and not capsys.readouterr().out
    if trace:
        for bad in (True, 1.0, "1", 2, None):
            (tmp_path / "run.json").write_text(json.dumps({**run, "format_version": bad}))
            with pytest.raises(RuntimeError, match="integer run format 1"):
                _read_historical_result(tmp_path)
        record = run["strategies"][0]
        record["klass"] = "Different"
        (tmp_path / "run.json").write_text(json.dumps(run))
        with pytest.raises(RuntimeError, match="historical identity"):
            _read_historical_result(tmp_path)
        del record["klass"]
        (tmp_path / "run.json").write_text(json.dumps(run))
        assert _read_historical_result(tmp_path).run == run
        run["strategies"].reverse()
        (tmp_path / "run.json").write_text(json.dumps(run))
        with pytest.raises(RuntimeError, match="historical identity"):
            _read_historical_result(tmp_path)


def test_new_result_schema_rejects_legacy_and_invalid_versions(tmp_path):
    manifest = {
        "format_version": "v3",
        "date_source": "config",
        "run": "run.json",
        "status": "complete",
        "instances": [{"decisions_recorded": True}],
    }
    run = {"format_version": 2, "date_source": "config"}

    def write():
        (tmp_path / "manifest.json").write_text(json.dumps(manifest))
        (tmp_path / "run.json").write_text(json.dumps(run))

    with pytest.raises(RuntimeError, match="identity unavailable"):
        _new_result_identity(tmp_path)
    write()
    with pytest.raises(RuntimeError, match="installed reader rejected"):
        _verify_real_result(tmp_path, CHINA / "batch.yaml")
    assert _new_result_identity(tmp_path) == (manifest, run)
    for version in (True, 1, 2.0, 3, "2", None):
        run["format_version"] = version
        write()
        with pytest.raises(RuntimeError, match="integer run format 2"):
            _new_result_identity(tmp_path)
    run["format_version"] = 2
    for version in ("v1", "v2", 3, None):
        manifest["format_version"] = version
        write()
        with pytest.raises(RuntimeError, match="manifest format v3"):
            _new_result_identity(tmp_path)
    manifest["format_version"] = "v3"
    for document in (manifest, run):
        document["date_source"] = "cli"
        write()
        with pytest.raises(RuntimeError, match="invalid date source"):
            _new_result_identity(tmp_path)
        document["date_source"] = "config"
    manifest["instances"][0]["decisions_recorded"] = False
    write()
    with pytest.raises(RuntimeError, match="complete decision traces"):
        _new_result_identity(tmp_path)
    manifest["instances"][0]["decisions_recorded"] = True
    manifest["instances"][0]["decision_timing"] = None
    write()
    with pytest.raises(RuntimeError, match="retired decision_timing in manifest"):
        _new_result_identity(tmp_path)
    del manifest["instances"][0]["decision_timing"]
    run["nested"] = [{"execution_timing": None}]
    write()
    with pytest.raises(RuntimeError, match="retired execution_timing"):
        _new_result_identity(tmp_path)
    run["nested"] = [{"decision_timing": None}]
    write()
    with pytest.raises(RuntimeError, match="retired decision_timing"):
        _new_result_identity(tmp_path)


def test_trade_timing_rejects_each_fill_and_quantity_violation():
    import pyarrow as pa

    settings = yaml.safe_load((CHINA / "batch.yaml").read_text())
    batch = _unified(settings, {"joseph-mini": "1.0"})
    tables = batch.instances["Top1"].tables
    _verify_trade_timing("Top1", tables, HISTORY, SESSIONS)
    original = tables["fills"].to_pylist()[0]
    variants = [
        (
            {
                "timestamp": "2014-12-31T15:00:00",
                "filled_at": "2014-12-31T15:00:00",
                "trading_date": FIRST,
            },
            "fill before eligibility",
        ),
        ({"order_id": "missing"}, "orphan fill"),
        ({"symbol": "SSE.510300"}, "fill differs from order"),
        ({"fill_quantity": 99.0}, "order fill quantity mismatch"),
        (
            {
                "timestamp": "2015-01-06T15:00:00",
                "filled_at": "2015-01-06T15:00:00",
                "trading_date": SESSIONS[1],
            },
            "delayed fill lacks activity evidence",
        ),
    ]
    for changes, message in variants:
        tables["fills"] = pa.Table.from_pylist([{**original, **changes}])
        with pytest.raises(RuntimeError, match=message):
            _verify_trade_timing("Top1", tables, HISTORY, SESSIONS)
    tables["fills"] = pa.Table.from_pylist([], schema=tables["fills"].schema)
    with pytest.raises(RuntimeError, match="order fill quantity mismatch"):
        _verify_trade_timing("Top1", tables, HISTORY, SESSIONS)


def _execution_fixture(funding="sell_and_buy"):
    from joseph_mini.batch_config import validate_batch_config

    settings = yaml.safe_load((CHINA / "batch.yaml").read_text())
    settings["dal"].update(
        revisions={"spot-bar": ["rev"], "trading-calendar": ["calendar"]},
        expected_records={"spot-bar": "expected.json", "trading-calendar": "calendar.json"},
    )
    config = validate_batch_config(settings)
    manifest = {
        "format_version": "v3",
        "run": "run.json",
        "date_source": "config",
        "status": "complete",
        "start": "2015-01-01",
        "end": "2024-12-31",
        "instances": [],
    }
    run = {
        "format_version": 2,
        "date_source": "config",
        "start": manifest["start"],
        "end": manifest["end"],
        "configuration": config.model_dump(mode="json"),
        "strategies": [],
        "effective_gateway_params": dict(config.trading_gateway.effective),
    }
    for rule in settings["strategies"]:
        name = rule["id"]
        identity = {"instance_id": name, "klass": rule["klass"]}
        manifest["instances"].append({**identity, "decisions_recorded": True})
        run["strategies"].append(
            {
                **identity,
                "account": name,
                "budget": 100000,
                "portfolio": rule["portfolio"],
                "integer_lots": True,
                "execution_scope": "independent_subledger",
                "identity": {"timezone": "Asia/Shanghai", "clock": "spot-bar"},
                "sessions": [d.isoformat() for d in SESSIONS],
                "execution_evidence": {
                    "trigger": "calendar",
                    "gateway_id": "NaiveBarGateway",
                    "fill_policy": "next_close",
                    "funding_policy": funding,
                    "assumptions": ["terms_unverified", "rounding_unverified"],
                    "terms_id": None,
                    "rounding_id": None,
                },
            }
        )
    return (
        manifest,
        run,
        settings,
        SimpleNamespace(manifest=manifest, run=run, instances=dict.fromkeys(INSTANCES)),
    )


def test_execution_identity_and_pending_funding(monkeypatch):
    import importlib.metadata

    args = _execution_fixture()
    manifest, run, settings, published = args
    _verify_execution_identity(*args)
    record = run["strategies"][0]
    evidence = record["execution_evidence"]
    config = run["configuration"]
    effective = run["effective_gateway_params"]
    assert effective["commission_source"] == "params" and effective["slippage_bp"] == 0
    for target, field, value, message in (
        (settings, "timezone", "UTC", "course.timezone"),
        (settings["accounts"][0], "lot_size", True, "lot_size"),
        (settings["accounts"][0], "initial_capital", 99999, "initial_capital"),
        (settings["strategies"][4]["schedule"], "once_when_ready", 1, "once_when_ready"),
        (settings["trading_gateway"], "klass", "Unregistered", "trading_gateway.klass"),
        (config, "timezone", "UTC", "run.timezone"),
        (config, "execution", "other", "run.execution"),
        (config, "order_owner", "other", "run.order_owner"),
        (config, "required_execution_features", ["other"], "run.required_execution_features"),
        (config, "execution_params", {"other": True}, "run.execution_params"),
        (config, "session_close", {"2015-01-05": "12:00"}, "run.session_close"),
        (config, "verify_clock_grid", False, "run fields differ"),
        (config["accounts"][0], "lot_size", True, "lot_size"),
        (config["strategies"][0], "accounts", ["Equal_weight"], "accounts"),
        (config["strategies"][0]["schedule"], "every_trading_days", 4, "every_trading_days"),
        (config["portfolios"][0], "id", "other", "portfolios"),
        (config["trading_gateway"]["params"], "commission_bp", 0, "commission_bp"),
        (effective, "participation", True, "participation"),
        (effective, "round_fees", 0, "round_fees"),
        (effective, "fill_timing", "next_open", "fill_timing"),
        (manifest["instances"][0], "klass", "other", "strategy class"),
        (manifest["instances"][0], "instance_id", "Top2_equal", "instance identity"),
        (run, "end", "2024-12-30", "run end"),
        (record, "portfolio", "other", "portfolio differs"),
        (record, "account", "Top2_equal", "account identity"),
        (record, "budget", 1, "account identity"),
        (record, "sessions", record["sessions"][1:], "sessions differ"),
        (record["identity"], "timezone", "UTC", "clock differs"),
        (record, "execution_evidence", {**evidence, "extra": True}, "evidence fields"),
        (evidence, "trigger", "bar", "trigger differs"),
        (evidence, "gateway_id", "other", "gateway_id differs"),
        (evidence, "fill_policy", "same_close", "fill_policy differs"),
        (evidence, "funding_policy", "margin", "funding policy conflicts"),
        (
            evidence,
            "assumptions",
            [*evidence["assumptions"], "same_close_simulation"],
            "unexpected execution assumptions",
        ),
        (evidence, "terms_id", "unknown", "terms identity"),
        (evidence, "rounding_id", "unknown", "rounding identity"),
        (evidence, "assumptions", ["terms_unverified"], "rounding identity"),
        (evidence, "assumptions", ["rounding_unverified"], "terms identity"),
    ):
        with monkeypatch.context() as patch:
            patch.setitem(target, field, value)
            with pytest.raises(RuntimeError, match=message):
                _verify_execution_identity(*args)
    with monkeypatch.context() as patch:
        for key in ("execution_params", "session_close", "settlement_cutoffs"):
            patch.delitem(config, key)
        _verify_execution_identity(*args)
        patch.delitem(config, "order_owner")
        with pytest.raises(RuntimeError, match="run fields differ"):
            _verify_execution_identity(*args)
    with monkeypatch.context() as patch:
        patch.delitem(published.instances, "Top1")
        with pytest.raises(RuntimeError, match="instance identity"):
            _verify_execution_identity(*args)
    with monkeypatch.context() as patch:
        patch.setattr(published, "run", {})
        with pytest.raises(RuntimeError, match="reader identity"):
            _verify_execution_identity(*args)
    monkeypatch.setattr(importlib.metadata, "entry_points", lambda **kwargs: [])
    with pytest.raises(RuntimeError, match="gateway registration"):
        _verify_execution_identity(*args)


def _formal_fixture(tmp_path, monkeypatch, funding="sell_and_buy"):
    from importlib.metadata import version

    import joseph_mini.batch_results as results

    manifest, run, settings, _ = _execution_fixture(funding)
    _action_fixture(tmp_path)
    config = tmp_path / "batch.yaml"
    config.write_text(yaml.safe_dump(settings))
    batch = _unified(settings, {key: version(key) for key in PACKAGES})
    for row, trace in zip(run["strategies"], batch.run["strategies"], strict=True):
        row["warmup_dates"] = trace["warmup_dates"]
    run.update(versions=batch.run["versions"], account_daily=batch.run["account_daily"])
    for entry, trace in zip(manifest["instances"], batch.manifest["instances"], strict=True):
        entry["files"] = trace["files"]
    batch.manifest, batch.run = manifest, run
    for name, value in (("manifest.json", manifest), ("run.json", run)):
        (tmp_path / name).write_text(json.dumps(value))

    # Only the unavailable reader boundary is isolated. Run the real course,
    # tables, installed versions, inventory and funding checks.
    def read_fixture(path):
        assert path == tmp_path
        assert _new_result_identity(path) == (manifest, run)
        return batch

    monkeypatch.setattr(results, "read_results", read_fixture)
    return batch, config


@pytest.mark.parametrize("funding", ["sell_and_buy", "sell_then_buy"])
def test_formal_entry_rejects_missing_receipt_or_wrong_funding(
    tmp_path, monkeypatch, capsys, funding
):
    _, config = _formal_fixture(tmp_path, monkeypatch, funding)
    expected = (
        "independent account origin" if funding == "sell_and_buy" else "funding policy conflicts"
    )
    with pytest.raises(RuntimeError, match=expected):
        _verify_real_result(tmp_path, config)
    assert "Case verification passed" not in capsys.readouterr().out


@pytest.mark.parametrize("swap", ["none", "identical", "bundle"])
def test_formal_entry_requires_independent_account_origin(tmp_path, monkeypatch, capsys, swap):
    import pyarrow as pa

    batch, config = _formal_fixture(tmp_path, monkeypatch)
    top = batch.instances["Top1"].tables
    if swap == "identical":
        fund = batch.instances["SSE.510050"].tables
        assert top["fills"].equals(fund["fills"])
        top["fills"], fund["fills"] = fund["fills"], top["fills"]
    elif swap == "bundle":
        # Both instances have the same review grid, IDs, fees and counts.
        # A coherent exchange survives the path and within-account checks.
        other = batch.instances["Top2_equal"].tables
        for key, field in (("orders", "average_fill_price"), ("fills", "fill_price")):
            row = other[key].to_pylist()[0]
            other[key] = pa.Table.from_pylist([{**row, field: 11.0}])
        other["ledger"] = _funded_ledger((SESSIONS[0], "f1", "SSE.510050", -1100.0, 5.0))
        position = other["positions"].to_pylist()[0]
        other["positions"] = pa.Table.from_pylist([{**position, "avg_price": 11.0}])
        batch.instances["Top1"], batch.instances["Top2_equal"] = (
            batch.instances["Top2_equal"],
            batch.instances["Top1"],
        )
        assert batch.instances["Top1"].tables["fills"]["fill_price"].to_pylist() == [11.0]

    with pytest.raises(RuntimeError, match="independent account origin"):
        _verify_real_result(tmp_path, config)
    assert "Case verification passed" not in capsys.readouterr().out


def test_trade_timing_multiple_fills():
    import pyarrow as pa

    settings = yaml.safe_load((CHINA / "batch.yaml").read_text())
    batch = _unified(settings, {})
    tables = batch.instances["Top1"].tables
    fill = tables["fills"].to_pylist()[0]
    split = [
        {**fill, "fill_id": "split-1", "fill_quantity": 40.0},
        {**fill, "fill_id": "split-2", "fill_quantity": 60.0},
    ]
    tables["fills"] = pa.Table.from_pylist(split)
    tables["ledger"] = _funded_ledger(
        (SESSIONS[0], "split-1", "SSE.510050", -400.0, 5.0),
        (SESSIONS[0], "split-2", "SSE.510050", -600.0, 5.0),
    )
    daily = tables["daily"].to_pylist()
    daily[0].update(fill_count=2, fees=10.0)
    tables["daily"] = pa.Table.from_pylist(daily)
    _verify_trade_timing("Top1", tables, HISTORY, SESSIONS)
    split[1].update(
        timestamp="2014-12-31T15:00:00", filled_at="2014-12-31T15:00:00", trading_date=FIRST
    )
    tables["fills"] = pa.Table.from_pylist(split)
    with pytest.raises(RuntimeError, match="fill before eligibility"):
        _verify_trade_timing("Top1", tables, HISTORY, SESSIONS)


def _cash_cancellation(tables, quantity):
    import pyarrow as pa

    order = tables["orders"].to_pylist()[0]
    order.update(
        quantity=quantity,
        filled_quantity=0.0,
        status="CANCELLED",
        reason="insufficient cash at execution",
        average_fill_price=None,
        placed_at=None,
        filled_at=None,
    )
    action = tables["actions"].to_pylist()[0]
    action.update(action="cancel", reason=order["reason"])
    tables["actions"] = pa.Table.from_pylist([action])
    tables["orders"] = pa.Table.from_pylist([order])
    return order, action


def test_late_fund_cancellation_keeps_its_own_symbol_and_dates():
    import pyarrow as pa

    settings = yaml.safe_load((CHINA / "batch.yaml").read_text())
    tables = _unified(settings, {}).instances["SSE.512100"].tables
    order, action = _cash_cancellation(tables, 117726.0)
    assert (order["symbol"], order["submitted_at"], order["trading_date"]) == (
        "SSE.512100",
        "2017-08-02T15:00:00",
        date(2017, 8, 3),
    )
    tables["fills"] = tables["fills"].slice(0, 0)
    tables["ledger"] = _funded_ledger()
    tables["positions"] = tables["positions"].slice(0, 0)
    tables["daily"] = pa.table(_daily(SESSIONS))
    _verify_trade_timing("SSE.512100", tables, HISTORY, SESSIONS)
    for key, rows, message in (
        ("positions", [{"quantity": 1}], "holdings without fills"),
        ("actions", [], "confirmation missing"),
        ("actions", [{**action, "reason": "another reason"}], "confirmation missing"),
        ("actions", [{**action, "timestamp": "2017-08-02T15:00:00"}], "session differs"),
        ("orders", [{**order, "trading_date": date(2017, 8, 4)}], "session differs"),
        ("orders", [{**order, "reason": "window ended"}], "cancellation lacks"),
        ("orders", [{**order, "symbol": "SSE.510050"}], "another fund"),
        ("orders", [], "orphan or conflicting cancellation"),
    ):
        with pytest.raises(RuntimeError, match=message):
            _verify_trade_timing(
                "SSE.512100", {**tables, key: pa.Table.from_pylist(rows)}, HISTORY, SESSIONS
            )


def test_trade_timing_rejects_duplicate_ids_and_early_placement():
    import pyarrow as pa

    settings = yaml.safe_load((CHINA / "batch.yaml").read_text())
    tables = _unified(settings, {}).instances["Top1"].tables
    order = tables["orders"].to_pylist()[0]
    tables["orders"] = pa.Table.from_pylist([order, order])
    with pytest.raises(RuntimeError, match="duplicate or missing order ID"):
        _verify_trade_timing("Top1", tables, HISTORY, SESSIONS)
    order["placed_at"] = "2014-12-31T15:00:00"
    tables["orders"] = pa.Table.from_pylist([order])
    with pytest.raises(RuntimeError, match="order placed before eligibility"):
        _verify_trade_timing("Top1", tables, HISTORY, SESSIONS)
    order["placed_at"] = "2015-01-05T15:00:00"
    tables["orders"] = pa.Table.from_pylist([order])
    fill = tables["fills"].to_pylist()[0]
    tables["fills"] = pa.Table.from_pylist([fill, fill])
    with pytest.raises(RuntimeError, match="duplicate or missing fill ID"):
        _verify_trade_timing("Top1", tables, HISTORY, SESSIONS)


def test_decision_groups_orders_and_fills_are_local_to_each_account():
    import pyarrow as pa

    settings = yaml.safe_load((CHINA / "batch.yaml").read_text())
    batch = _unified(settings, {})
    tables = batch.instances["Top2_equal"].tables
    decisions = tables["decisions"].to_pylist()
    decisions.append(
        {
            **decisions[0],
            "symbol": "SSE.510300",
            "weight": 0.0,
            "payload": json.dumps({"as_of": "2014-12-31T07:00:00Z"}),
        }
    )
    tables["decisions"] = pa.Table.from_pylist(decisions)
    # A sale can reduce a holding outside the new selection.
    sale = {"order_id": "sale", "symbol": "SSE.510500", "side": "SELL", "offset": "CLOSE"}
    for key in ("orders", "fills"):
        row = tables[key].to_pylist()[0]
        second = {**row, **sale}
        if key == "fills":
            second.update(fill_id="sale-fill", timestamp="2015-01-05T07:00:00Z")
        tables[key] = pa.Table.from_pylist([row, second])
    daily = tables["daily"].to_pylist()
    daily[0].update(fill_count=2, fees=10.0)
    tables["daily"] = pa.Table.from_pylist(daily)
    tables["ledger"] = _funded_ledger(
        (SESSIONS[0], "f1", "SSE.510050", -1000.0, 5.0),
        (SESSIONS[0], "sale-fill", "SSE.510500", 1000.0, 5.0),
    )
    batch.instances["Top2_equal"].summary.update(fill_count=2, total_fees=10.0)
    next(row for row in batch.run["account_daily"] if row["account"] == "Top2_equal").update(
        fill_count=2, fees=10.0
    )
    _check_course_consistency(
        batch, settings, BENCHMARKS, FIRST, HISTORY, 180, LATE_LISTING, {}, SESSIONS
    )

    other = batch.instances["Top1"].tables
    other["fills"] = tables["fills"].slice(1, 1)
    with pytest.raises(RuntimeError, match="Top1: orphan fill"):
        _verify_trade_timing("Top1", other, HISTORY, SESSIONS)
    decisions[-1] = {**decisions[1], "decision_id": DECISION}
    tables["decisions"] = pa.Table.from_pylist(decisions)
    with pytest.raises(RuntimeError, match="inconsistent decision group"):
        _verify_trade_timing("Top2_equal", tables, HISTORY, SESSIONS)


def test_same_order_and_fill_ids_need_account_sources():
    import pyarrow as pa

    settings = yaml.safe_load((CHINA / "batch.yaml").read_text())
    batch = _unified(settings, {})
    top = batch.instances["Top1"].tables
    fund = batch.instances["SSE.510050"].tables

    def check():
        _check_course_consistency(
            batch, settings, BENCHMARKS, FIRST, HISTORY, 180, LATE_LISTING, {}, SESSIONS
        )

    # The accounts legitimately share IDs and even identical first trades.
    shared = [batch.instances[name].tables for name in INSTANCES if name != "SSE.512100"]
    assert len(shared) == 7
    assert all(table["orders"]["order_id"].to_pylist() == [ORDER] for table in shared)
    assert all(table["fills"]["fill_id"].to_pylist() == ["f1"] for table in shared)
    assert top["fills"].equals(fund["fills"])
    assert top["orders"].equals(fund["orders"])
    check()
    files = batch.manifest["instances"][0]["files"]
    for key in ("orders", "fills", "ledger"):
        original = files.pop(key)
        with pytest.raises(RuntimeError, match="Top1: account table source"):
            check()
        files[key] = f"SSE.510050/{key}.parquet"
        with pytest.raises(RuntimeError, match="Top1: account table source"):
            check()
        files[key] = original

    # Same IDs, symbol, quantity and clocks, but different account economics.
    fill = fund["fills"].to_pylist()[0]
    fund["fills"] = pa.Table.from_pylist([{**fill, "fill_price": 11.0}])
    order = fund["orders"].to_pylist()[0]
    fund["orders"] = pa.Table.from_pylist([{**order, "average_fill_price": 11.0}])
    fund["ledger"] = _funded_ledger((SESSIONS[0], "f1", "SSE.510050", -1100.0, 5.0))
    check()
    original_order = top["orders"]
    top["orders"] = fund["orders"]
    with pytest.raises(RuntimeError, match="Top1: order average differs"):
        check()
    top["orders"] = original_order
    original = top["fills"]
    top["fills"] = fund["fills"]
    with pytest.raises(RuntimeError, match="Top1: account ledger differs"):
        check()
    top["fills"] = original
    ledger = top["ledger"]
    for rows in (
        ledger.slice(0, 1),
        ledger.slice(0, 2),
        pa.concat_tables([ledger, ledger.slice(1, 1)]),
    ):
        top["ledger"] = rows
        with pytest.raises(RuntimeError, match="Top1: missing or duplicate account ledger"):
            check()
    top["ledger"] = ledger
    top["fills"] = pa.Table.from_pylist([{**fill, "fee": 6.0}])
    with pytest.raises(RuntimeError, match="Top1: account ledger differs"):
        check()
    top["ledger"] = _funded_ledger((SESSIONS[0], "f1", "SSE.510050", -1000.0, 6.0))
    with pytest.raises(RuntimeError, match="Top1: daily fees differ"):
        check()
    daily = top["daily"].to_pylist()
    daily[0]["fees"] = 6.0
    top["daily"] = pa.Table.from_pylist(daily)
    with pytest.raises(RuntimeError, match="Top1: account fees differ"):
        check()


def test_order_labels_and_directions_cannot_bypass_decision_timing():
    import pyarrow as pa

    settings = yaml.safe_load((CHINA / "batch.yaml").read_text())
    batch = _unified(settings, {})
    tables = batch.instances["Top1"].tables
    order = tables["orders"].to_pylist()[0]
    fill = tables["fills"].to_pylist()[0]

    def check(shared, **order_changes):
        tables["orders"] = pa.Table.from_pylist([{**order, **shared, **order_changes}])
        tables["fills"] = pa.Table.from_pylist([{**fill, **shared}])
        _check_course_consistency(
            batch, settings, BENCHMARKS, FIRST, HISTORY, 180, LATE_LISTING, {}, SESSIONS
        )

    check({})
    for submitted in ("2015-01-05T15:00:00", "2015-01-05T16:00:00"):
        with pytest.raises(RuntimeError, match="invalid finalization identity"):
            check({"submitted_at": submitted}, kind="finalization", placed_at=None)
    with pytest.raises(RuntimeError, match="invalid decision order kind"):
        check({"order_id": "backtest-finalize-1"})
    for side, offset in (("BUY", "CLOSE"), ("SELL", "OPEN"), ("invalid", "invalid")):
        with pytest.raises(RuntimeError, match="invalid ETF order"):
            check({"side": side, "offset": offset})


def test_non_decision_finalization_identity_and_sequence(tmp_path, monkeypatch, capsys):
    import pyarrow as pa

    batch, config = _formal_fixture(tmp_path, monkeypatch)
    instance = batch.instances["Top1"]
    tables = instance.tables
    last = SESSIONS[-1]
    shared = {
        "order_id": "backtest-finalize-1",
        "side": "SELL",
        "offset": "CLOSE",
        "trading_date": last,
        "submitted_at": f"{last}T14:59:00",
        "filled_at": f"{last}T15:00:00",
    }
    order = {
        **tables["orders"].to_pylist()[0],
        **shared,
        "kind": "finalization",
        "decision_id": None,
        "placed_at": None,
    }
    fill = {
        **tables["fills"].to_pylist()[0],
        **shared,
        "timestamp": shared["filled_at"],
        "fill_id": "exit",
    }
    daily = tables["daily"].to_pylist()
    position = tables["positions"].to_pylist()[0]
    tables["positions"] = pa.Table.from_pylist(
        [position, {**position, "trading_date": SESSIONS[-2]}]
    )
    tables["ledger"] = _funded_ledger(
        (SESSIONS[0], "f1", "SSE.510050", -1000.0, 5.0),
        (last, "exit", "SSE.510050", 1000.0, 5.0),
    )
    daily[-1].update(fill_count=1, fees=5.0)
    tables["daily"] = pa.Table.from_pylist(daily)

    def amended_tables(**changes):
        extra = {**order, **changes}
        trade = {
            **fill,
            **{key: extra[key] for key in ("order_id", "submitted_at", "side", "offset")},
        }
        return {
            **tables,
            "orders": pa.Table.from_pylist([*tables["orders"].to_pylist(), extra]),
            "fills": pa.Table.from_pylist([*tables["fills"].to_pylist(), trade]),
        }

    def check(**changes):
        _verify_trade_timing("Top1", amended_tables(**changes), HISTORY, SESSIONS)

    # The sale reconciles against the prior long position and both cash entries.
    # These structural diagnostics alone cannot attribute the exit to the engine.
    _check_trade_structure("Top1", amended_tables(), HISTORY, SESSIONS)
    _check_trade_structure("Top1", amended_tables(placed_at=shared["filled_at"]), HISTORY, SESSIONS)
    # Even a balanced last-close sale with the reserved prefix and no decision
    # link must fail at the formal entry, before the general account blocker.
    instance.tables = amended_tables(submitted_at=shared["filled_at"])
    instance.summary.update(fill_count=2, total_fees=10.0)
    next(
        row
        for row in batch.run["account_daily"]
        if row["account"] == "Top1" and row["trading_date"] == last.isoformat()
    ).update(fill_count=1, fees=5.0)
    (tmp_path / "run.json").write_text(json.dumps(batch.run))
    with pytest.raises(RuntimeError, match="Top1: independent finalization origin missing"):
        _verify_real_result(tmp_path, config)
    assert "Case verification passed" not in capsys.readouterr().out

    for submitted in (shared["filled_at"], shared["submitted_at"]):
        with pytest.raises(RuntimeError, match="independent finalization origin"):
            check(submitted_at=submitted)
    with pytest.raises(RuntimeError, match="finalization must close"):
        check(side="BUY", offset="OPEN", submitted_at=shared["filled_at"])
    positions = tables["positions"]
    tables["positions"] = positions.slice(0, 1)
    with pytest.raises(RuntimeError, match="finalization lacks position evidence"):
        check()
    tables["positions"] = pa.Table.from_pylist(
        [position, {**position, "trading_date": SESSIONS[-2], "quantity": 99.0}]
    )
    with pytest.raises(RuntimeError, match="finalization differs from holdings"):
        check()
    tables["positions"] = positions
    with pytest.raises(RuntimeError, match="finalization must close"):
        check(submitted_at=f"{SESSIONS[-2]}T15:00:00")
    for changes in (
        {"decision_id": DECISION},
        {"order_id": "other"},
        {"trading_date": SESSIONS[0]},
    ):
        with pytest.raises(RuntimeError, match="invalid finalization identity"):
            check(**changes)
    with pytest.raises(RuntimeError, match="submission after fill"):
        check(submitted_at=f"{last}T15:00:01")
    with pytest.raises(RuntimeError, match="placement before submission"):
        check(placed_at=f"{last}T14:58:00")
    action = tables["actions"].to_pylist()[0]
    tables["actions"] = pa.Table.from_pylist([{**action, "order_id": shared["order_id"]}])
    with pytest.raises(RuntimeError, match="finalization linked to decision"):
        check()


def test_order_terminal_and_clock_contradictions():
    import pyarrow as pa

    settings = yaml.safe_load((CHINA / "batch.yaml").read_text())
    tables = _unified(settings, {}).instances["Top1"].tables
    for key, changes, message in (
        ("decisions", {"payload": '{"as_of":"2014-12-31T15:00:00Z"}'}, "decision as_of"),
        ("orders", {"submitted_at": "2014-12-31T14:59:59"}, "incorrect order submission"),
        ("orders", {"placed_at": None}, "missing placement"),
        ("orders", {"placed_at": "2015-01-05T15:01:00"}, "placement after fill"),
        ("orders", {"trading_date": SESSIONS[1]}, "terminal date differs"),
        ("orders", {"filled_at": "2015-01-06T15:00:00"}, "last fill differs"),
        ("orders", {"reason": "insufficient cash at execution"}, "FILLED order carries"),
        ("orders", {"quantity": 101}, "lacks complete fills"),
        ("orders", {"quantity": float("inf")}, "invalid order quantity"),
        ("orders", {"status": "CANCELLED", "quantity": 101}, "partial cancellation"),
        ("orders", {"status": "REJECTED"}, "rejection lacks"),
        ("orders", {"status": "PENDING"}, "unsupported or unproven"),
        ("fills", {"side": "SELL"}, "fill differs from order"),
        ("fills", {"offset": "CLOSE"}, "fill differs from order"),
        ("fills", {"submitted_at": "2015-01-05T15:00:00"}, "fill submission differs"),
        ("fills", {"filled_at": "2015-01-05T14:59:59"}, "fill timestamps differ"),
        ("fills", {"timestamp": "2015-01-05T14:59:59"}, "not a session close"),
        ("fills", {"fill_quantity": float("nan")}, "invalid fill quantity"),
        ("fills", {"fill_quantity": True}, "invalid fill quantity"),
        ("daily", {"fill_count": 0}, "daily fill count differs"),
    ):
        rows = tables[key].to_pylist()
        rows[0].update(changes)
        with pytest.raises(RuntimeError, match=message):
            _verify_trade_timing(
                "Top1", {**tables, key: pa.Table.from_pylist(rows)}, HISTORY, SESSIONS
            )


def test_top1_later_fill_uses_its_own_review():
    import pyarrow as pa

    settings = yaml.safe_load((CHINA / "batch.yaml").read_text())
    tables = _unified(settings, {}).instances["Top1"].tables
    order = tables["orders"].to_pylist()[0]
    cancelled, _ = _cash_cancellation(tables, 39165.0)
    order.update(
        order_id="target-2015-01-09-0-0",
        decision_id="2015-01-09#0",
        quantity=39599.0,
        filled_quantity=39599.0,
        average_fill_price=2.5,
        trading_date=date(2015, 1, 12),
        submitted_at="2015-01-09T15:00:00",
        placed_at="2015-01-12T15:00:00",
        filled_at="2015-01-12T15:00:00",
    )
    fill = tables["fills"].to_pylist()[0]
    fill.update(
        order_id=order["order_id"],
        trading_date=date(2015, 1, 12),
        submitted_at="2015-01-09T15:00:00",
        timestamp="2015-01-12T15:00:00",
        filled_at="2015-01-12T15:00:00",
        fill_quantity=39599.0,
        fill_price=2.5,
    )
    tables["orders"] = pa.Table.from_pylist([order, cancelled])
    tables["ledger"] = _funded_ledger((date(2015, 1, 12), "f1", "SSE.510050", -98997.5, 5.0))
    tables["fills"] = pa.Table.from_pylist([fill])
    daily = tables["daily"].to_pylist()
    for row in daily:
        row["fill_count"] = int(row["trading_date"] == date(2015, 1, 12))
        row["fees"] = 5.0 * row["fill_count"]
    tables["daily"] = pa.Table.from_pylist(daily)
    _verify_trade_timing("Top1", tables, HISTORY, SESSIONS)
    order["decision_id"] = DECISION
    tables["orders"] = pa.Table.from_pylist([order, cancelled])
    with pytest.raises(RuntimeError, match="incorrect order submission"):
        _verify_trade_timing("Top1", tables, HISTORY, SESSIONS)


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Verify published China ETF Batch results")
    parser.add_argument("output", type=Path)
    parser.add_argument("config", type=Path)
    parser.add_argument("--receipt", type=Path, help="independently retained JSON run receipt")
    arguments = parser.parse_args()
    _verify_real_result(arguments.output, arguments.config, receipt=arguments.receipt)
