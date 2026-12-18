"""Readers should see a complete example without starting a kernel."""

import json
from pathlib import Path

import pytest
import yaml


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
        assert [cell["execution_count"] for cell in code] == list(range(1, len(code) + 1)), path
        outputs = [out for cell in code for out in cell["outputs"]]
        assert all(out["output_type"] != "error" for out in outputs), path
        assert any("image/png" in out.get("data", {}) for out in outputs), path
        tables = ["".join(o.get("data", {}).get("text/plain", [])) for o in outputs]
        if path.name.startswith(("04", "05")):
            # Compare daily-account reports in the saved Python and CLI runs.
            rows = [
                line.split()[3:]
                for text in tables
                for line in text.splitlines()
                if line.startswith("Total return (%)")
            ]
            funded.append(rows[-1])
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
                "params": {"fill_timing": "next_close", "commission_bp": 5, "slippage_bp": 0},
            }
            assert 'settings["accounts"]' in source
            names = (
                ["Top1", "Top2 equal", "Top2 inverse vol"] if market == "china" else ["Rotation"]
            )
            assert settings["accounts"] == [
                {"id": name, "initial_capital": 100000} for name in names
            ]
            assert [rule["id"] for rule in settings["strategies"]] == names
            portfolios = {p["id"] for p in settings["portfolios"]}
            for rule in settings["strategies"]:
                assert rule["accounts"] == [rule["id"]]
                assert "account" not in rule
                assert rule["portfolio"] in portfolios
            if market == "gem":
                assert settings["strategies"][0]["params"]["roles"] == {
                    "us": "NYSE_ARCA.SPY",
                    "international": "NASDAQ.ACWX",
                    "bonds": "NYSE_ARCA.AGG",
                    "hurdle": "NYSE_ARCA.BIL",
                }
            assert not ({"cash_plugin", "market", "account"} & settings.keys())
            text = "\n".join(tables)
            assert all(key in text for key in ("Net P&L", "Sharpe", "Calmar", "Equal weight"))
            if market == "china":
                assert "Top2 inverse vol" in text
                assert "main = strategies" in source
                assert "chart(values, drawdowns, main)" in source
                assert 'settings["strategies"]' in source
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
