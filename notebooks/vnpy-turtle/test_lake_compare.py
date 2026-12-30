"""Synthetic, data-free checks of the 03 comparison boundary."""

import hashlib
import json
import os
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

from lake_compare import check_calendar, check_membership, compare, execute, pins, read_plugin
from lesson import config, synthetic


class LakeComparisonTests(unittest.TestCase):
    def setUp(self):
        self.settings = config()
        self.rows, self.sessions = synthetic(self.settings["symbol"])

    def test_synthetic_does_not_claim_plugin(self):
        with patch.dict(os.environ, {"TURTLE_03_MODE": "synthetic"}, clear=True):
            result = execute(self.settings)
        self.assertEqual(result["mode"], "synthetic")
        self.assertTrue(result["trace_match"])

    def test_mismatched_price_or_calendar_fails(self):
        changed = [dict(row) for row in self.rows]
        changed[-1]["close"] += 0.1
        with self.assertRaisesRegex(ValueError, "inputs differ"):
            compare(self.settings, self.rows, self.sessions, changed, self.sessions, "test")
        with self.assertRaisesRegex(ValueError, "inputs differ"):
            compare(self.settings, self.rows, self.sessions, self.rows, self.sessions[:-1], "test")

    def test_lake_requires_independent_adapter(self):
        with (
            patch.dict(os.environ, {"TURTLE_03_MODE": "lake"}, clear=True),
            self.assertRaisesRegex(ValueError, "adapter"),
        ):
            execute(self.settings)

    def test_pin_digest_and_incomplete_capabilities_fail(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "future-bar"
            root.mkdir()
            blob = json.dumps({"scope": []}).encode()
            pin = hashlib.sha256(blob).hexdigest()
            (root / (pin + ".json")).write_bytes(blob)
            manifest = Path(tmp) / "pins.csv"
            manifest.write_text(f"root,pin\n{root},{pin}\n")
            digest = hashlib.sha256(manifest.read_bytes()).hexdigest()
            with self.assertRaisesRegex(ValueError, "manifest digest"):
                list(pins(manifest, "0" * 64))
            with self.assertRaisesRegex(ValueError, "missing pin capability"):
                list(pins(manifest, digest))
            (root / (pin + ".json")).write_bytes(b"tampered")
            with self.assertRaisesRegex(ValueError, "snapshot digest"):
                list(pins(manifest, digest))

    def test_conflicting_calendar_and_invalid_contract_lifetime(self):
        day = "2022-01-24"
        with self.assertRaisesRegex(ValueError, "complete and unique"):
            check_calendar([{"day": day, "is_trading": value} for value in (True, False)], day, day)
        with self.assertRaisesRegex(ValueError, "complete and unique"):
            check_calendar([{"day": day, "is_trading": True}], day, "2022-01-25")
        for bad in ("2022-01-23", "2022-01-25"):
            with self.assertRaisesRegex(ValueError, "contract lifetime"):
                check_membership([{"day": day, "listing_date": bad, "maturity_date": bad}])

    def test_plugin_rejects_missing_contract_session(self):
        day = "2022-01-24"
        fixtures = {
            "future-bar": [
                {
                    "day": day,
                    "symbol": "CFFEX.IF2209",
                    "open": 10,
                    "high": 11,
                    "low": 9,
                    "close": 10,
                }
            ],
            "future-contract-catalog": [],
            "trading-calendar": [{"day": day, "is_trading": True}],
        }

        class Factory:
            def __init__(self, rows):
                self.rows = rows

            def create(self, **kwargs):
                return types.SimpleNamespace(
                    fetch=lambda scope: types.SimpleNamespace(rows=self.rows)
                )

        plugin = types.ModuleType("joseph_dal_lake")
        plugin.DAL_PROVIDERS = {
            "lake_" + cap.replace("-", "_"): Factory(rows) for cap, rows in fixtures.items()
        }
        library = types.ModuleType("joseph_dal_lake.library")
        library._scope_from_json = lambda value: value
        fake_pins = [
            (
                cap,
                Path("/fixture") / cap,
                "a" * 64,
                {"scope": [{"symbol": "CFFEX.IF2209" if cap == "future-bar" else "CFFEX.IF"}]},
            )
            for cap in fixtures
        ]
        with (
            patch.dict(
                "sys.modules", {"joseph_dal_lake": plugin, "joseph_dal_lake.library": library}
            ),
            patch("lake_compare.pins", return_value=fake_pins),
            self.assertRaisesRegex(ValueError, "dates do not match"),
        ):
            read_plugin("unused", "unused", day, day, "CFFEX.IF2209")

    def test_private_request_never_falls_back_to_synthetic(self):
        with (
            patch.dict(os.environ, {"TURTLE_INPUT_ADAPTER": "provided"}, clear=True),
            self.assertRaisesRegex(ValueError, "explicitly select"),
        ):
            execute(self.settings)

    def test_unknown_mode_fails(self):
        with (
            patch.dict(os.environ, {"TURTLE_03_MODE": "other"}, clear=True),
            self.assertRaisesRegex(ValueError, "must be"),
        ):
            execute(self.settings)


if __name__ == "__main__":
    unittest.main()
