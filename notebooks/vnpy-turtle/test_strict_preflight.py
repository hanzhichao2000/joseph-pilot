"""Independent, synthetic snapshot bundle for the preparation boundary."""

import json
import tempfile
import unittest
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from importlib.util import find_spec
from pathlib import Path
from unittest.mock import patch

import yaml
from joseph_dal import CoverageCell, write_bundle_manifest
from joseph_dal.export import export_window
from joseph_dal.lake_snapshot import Cutover, LakeExport, publish_snapshot
from joseph_dal.row_registration import register_row_provider
from joseph_dal.schemas import default_registry
from strict_preflight import fixed_config, prepare, read_roles
from turtle_batch import CAL, CAT, DAILY, PRODUCT, SYMBOL, TERMS, provider


def synthetic_bundle(folder, *, full=False, late=None):
    start = date(2022, 1, 24) if full else date(2022, 7, 1)
    dates = [start + timedelta(days=i) for i in range(236 if full else 29)]
    # A fictitious calendar with exactly 158 sessions for the longer window.
    weekdays = [d for d in dates if d.weekday() < 5]
    sessions = weekdays[:157] + weekdays[-1:] if full else weekdays
    prices = {
        d.isoformat(): {"open": 99.0, "close": 100.0, "high": 101.0, "low": 98.0} for d in sessions
    }
    symbols = {DAILY: SYMBOL, CAT: PRODUCT, CAL: None, TERMS: None}
    calendar = provider(CAL)

    def dated_calendar(cells):
        result = calendar.fetch(cells)
        for row in result.rows:
            row["field_known_at"] = {
                "is_trading": row["known_at"] + timedelta(hours=9 if late == CAL else 0)
            }
        return result

    specs = {cap: provider(cap) for cap in symbols}
    specs[CAL] = replace(calendar, fetch=dated_calendar)
    if late == TERMS:
        terms = specs[TERMS]

        def late_terms(cells):
            result = terms.fetch(cells)
            for row in result.rows:
                row["known_at"] = row["timestamp"] = datetime(2022, 8, 1, tzinfo=UTC)
                row["field_known_at"]["margin_rate_short"] = datetime(2022, 8, 1, tzinfo=UTC)
            return result

        specs[TERMS] = replace(terms, fetch=late_terms)
    providers = {
        "demo-" + cap: register_row_provider(specs[cap], registry=default_registry())
        for cap in symbols
    }
    roles = {}
    for cap, symbol in symbols.items():
        root = folder / cap
        source = "demo-" + cap
        with patch("turtle_batch.venue", return_value=prices):
            doc = export_window(
                source,
                cap,
                providers=providers,
                sources={CAL: ["demo-" + CAL]},
                start=dates[0],
                end=dates[-1],
                lake_dir=root / "export",
                symbols=[symbol] if symbol else None,
            )
        stamps = {
            item["record"]["revision_id"]: datetime(2022, 10, 1, tzinfo=UTC)
            for chunk in doc["chunks"]
            for item in chunk["revisions"]
        }
        cells = [
            CoverageCell(cap, d, symbol) for d in dates if cap == CAL or d.isoformat() in prices
        ]
        pin = publish_snapshot(
            root,
            [LakeExport(doc, stamps, "Asia/Shanghai", "native", "identity", "identity")],
            cells,
            cutover=Cutover("CN", cap, None, dates[0], source, source),
            parent=None,
        )
        scope = json.loads((root / (pin + ".json")).read_bytes())["scope"]
        roles[cap] = {"root": str(root), "pin": pin, "scope": scope}
    return write_bundle_manifest(folder / "bundle.json", roles)


class BundleTests(unittest.TestCase):
    def test_digest_and_missing_terms_before_plugin(self):
        with tempfile.TemporaryDirectory() as tmp, patch("strict_preflight.run_batch") as run:
            ref = write_bundle_manifest(
                Path(tmp) / "missing.json",
                {
                    cap: {"root": "unused", "pin": "0" * 64, "scope": []}
                    for cap in (CAL, DAILY, CAT)
                },
            )
            with self.assertRaisesRegex(ValueError, "digest mismatch"):
                prepare("july", ref.path, "1" * 64)
            with self.assertRaisesRegex(ValueError, "missing execution-terms"):
                prepare("july", ref.path, ref.sha256)
            run.assert_not_called()

    def test_no_plugin_or_version_fallback(self):
        from importlib.metadata import PackageNotFoundError

        from strict_preflight import local_factories

        with (
            patch(
                "strict_preflight.version",
                side_effect=["0.6.13", "0.4.10", PackageNotFoundError("joseph-dal-lake")],
            ),
            self.assertRaises(ImportError),
        ):
            local_factories()
        for versions, package in (
            (["0.6.10"], "joseph-mini"),
            (["0.6.13", "0.4.9"], "joseph-dal"),
            (["0.6.13", "0.4.10", "0.1.7"], "joseph-dal-lake"),
        ):
            with (
                self.subTest(package=package),
                patch("strict_preflight.version", side_effect=versions),
                self.assertRaisesRegex(ValueError, f"unsupported {package} version$"),
            ):
                local_factories()

    def test_reject_report_with_deferred_or_nonlocal_policy(self):
        from strict_preflight import STAGES, summarize

        report = {
            "status": "prepared",
            "read_policy": "strict_local",
            "deferred": [],
            "stages": [{"name": s, "status": "completed"} for s in STAGES],
        }
        for update in [{"read_policy": "local_first"}, {"deferred": ["terms"]}, {"stages": []}]:
            with self.assertRaisesRegex(ValueError, "incomplete"):
                summarize({**report, **update}, None, [])


@unittest.skipUnless(find_spec("joseph_dal_lake"), "optional Lake integration")
class StrictPreparationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        cls.folder = Path(folder.name)
        cls.ref = synthetic_bundle(cls.folder / "july")

    def test_july_then_continuous_window(self):
        from turtle_batch import DailyTurtle, preparation_days

        with patch.object(DailyTurtle, "decide", side_effect=AssertionError("unexpected signal")):
            for window, n in [("july", 21), ("full", 158)]:
                ref = (
                    self.ref
                    if window == "july"
                    else synthetic_bundle(self.folder / "full", full=True)
                )
                with self.subTest(window=window):

                    def inventory(root):
                        return {p: p.stat().st_mtime_ns for p in root.rglob("*")}

                    before = inventory(ref.path.parent)
                    result = prepare(window, ref.path, ref.sha256)
                    self.assertEqual(before, inventory(ref.path.parent))
                    self.assertEqual(result["read_policy"], "strict_local")
                    self.assertEqual(result["status"], "prepared")
                    self.assertEqual(result["cells"][DAILY], n)
                    self.assertEqual(result["cells"][TERMS], n - 1)
                    self.assertEqual(result["historical_execution"], "not verified")
                    self.assertEqual(result["deferred"], [])
                    self.assertIsNone(preparation_days.get())

    def test_pinned_sources_only(self):
        cfg, days = fixed_config("july", self.ref)
        self.assertEqual(days[0], date(2022, 7, 1))
        self.assertEqual(cfg.dal.manifest.reference(), self.ref)
        for cap, role in read_roles(self.ref).items():
            name = "lake_" + cap.replace("-", "_")
            self.assertEqual(cfg.dal.sources[cap], [name])
            self.assertEqual(cfg.dal.providers[name], {"pin": role["pin"], "root": role["root"]})

    def test_invalid_snapshot_or_scope_stops_before_mini(self):
        for change in ("root", "pin", "wrong contract", "missing day"):
            roles = read_roles(self.ref)
            if change == "root":
                roles[DAILY]["root"] = roles[CAT]["root"]
            elif change == "pin":
                roles[DAILY]["pin"] = "0" * 64
            elif change == "wrong contract":
                roles[DAILY]["scope"][0]["symbol"] = PRODUCT
            else:
                roles[TERMS]["scope"].pop()
            ref = write_bundle_manifest(self.folder / "bad.json", roles)
            with self.subTest(change=change), patch("strict_preflight.run_batch") as run:
                with self.assertRaises((OSError, ValueError)):
                    prepare("july", ref.path, ref.sha256)
                run.assert_not_called()

    def test_late_calendar_or_short_margin_stops_before_mini(self):
        for cap in (CAL, TERMS):
            ref = synthetic_bundle(self.folder / ("late-" + cap), late=cap)
            with self.subTest(cap=cap), patch("strict_preflight.run_batch") as run:
                with self.assertRaisesRegex(ValueError, cap + ": missing or late visibility"):
                    prepare("july", ref.path, ref.sha256)
                run.assert_not_called()

    def test_changed_account_or_plugin_stops_before_mini(self):
        for change in ("account", "plugin"):
            doc = yaml.safe_load(Path("batch.yaml").read_text())
            if change == "account":
                doc["accounts"][0]["margin_class"] = "hedging"
            else:
                doc["plugins"].append("unknown")
            with (
                self.subTest(change=change),
                patch("strict_preflight.yaml.safe_load", return_value=doc),
                patch("strict_preflight.run_batch") as run,
            ):
                with self.assertRaisesRegex(ValueError, "unexpected fixed"):
                    prepare("july", self.ref.path, self.ref.sha256)
                run.assert_not_called()
