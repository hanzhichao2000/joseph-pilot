"""Offline regression checks for the 05 teaching account."""

import os
import unittest
from copy import deepcopy
from datetime import date, datetime
from unittest.mock import patch

import turtle_scenario as case
from batch_review import effective_config, prepare_and_run, reconcile, reference_check


@unittest.skipUnless(case.MODE == "synthetic", "run the public checks with synthetic inputs")
class BatchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.prepared, cls.tables = prepare_and_run(effective_config())

    def test_new_process_replay(self):
        self.assertEqual(self.prepared["status"], "prepared")
        self.assertEqual(reference_check(self.tables)["matched_decisions"], 80)
        result = reconcile(self.tables)
        self.assertEqual(result["first_signal_session"], "2020-03-01")
        self.assertEqual(result["first_fill"], "2020-03-02T15:00:00")
        self.assertEqual(self.tables["fills"][0]["fill_quantity"], 111)
        self.assertEqual(self.tables["orders"][-1]["reason"], "window end")

    def test_refuse_same_session_and_orphan_fills(self):
        for key, bad in [
            ("trading_date", date(2020, 3, 1)),
            ("order_id", "absent"),
            ("filled_at", "2020-03-02T14:59:00"),
        ]:
            with self.subTest(key=key):
                data = deepcopy(self.tables)
                data["fills"][0][key] = bad
                with self.assertRaises(ValueError):
                    reconcile(data)

    def test_session_volume_is_shared_between_orders(self):
        data = deepcopy(self.tables)
        fill = deepcopy(data["fills"][0])
        order = deepcopy(next(r for r in data["orders"] if r["order_id"] == fill["order_id"]))
        order["order_id"] = fill["order_id"] = "another"
        fill["fill_id"] = "another"
        data["fills"].append(fill)
        data["orders"].append(order)
        with self.assertRaisesRegex(ValueError, "participation exceeded"):
            reconcile(data, participation=0.02)

    def test_reject_price_change_even_when_order_matches(self):
        data = deepcopy(self.tables)
        fill = data["fills"][0]
        fill["fill_price"] += 0.2
        order = next(r for r in data["orders"] if r["order_id"] == fill["order_id"])
        order["average_fill_price"] = fill["fill_price"]
        with self.assertRaisesRegex(ValueError, "wrong close"):
            reconcile(data)

    def test_private_prices_never_fall_back_to_synthetic(self):
        with (
            patch.dict(os.environ, {}, clear=True),
            patch.object(case, "MODE", "lake_close"),
            self.assertRaises(ValueError),
        ):
            case.inputs.__wrapped__()

    def test_reject_broken_accounts(self):
        for table, field in [
            ("daily", "equity"),
            ("daily", "settlement_pnl"),
            ("positions", "margin"),
            ("fills", "fee"),
            ("orders", "filled_quantity"),
        ]:
            with self.subTest(field=field):
                data = deepcopy(self.tables)
                data[table][0][field] += 1
                with self.assertRaises(ValueError):
                    reconcile(data)

    def test_timing_and_future_perturbation(self):
        rows, days = case.inputs()
        previous = date.fromisoformat(days[0])
        at = datetime.fromisoformat(days[1] + "T15:00:00+08:00")
        expected = case.observed(previous, at)
        changed = deepcopy(rows)
        changed[1]["high"] += 100
        with patch.object(case, "inputs", return_value=(changed, days)):
            self.assertEqual(expected, case.observed(previous, at))
        with self.assertRaises(ValueError):
            case.observed(at.date(), at)
        with self.assertRaises(ValueError):
            case.observed(previous, at.replace(tzinfo=None))

    def test_lake_mode_refuses_missing_inputs(self):
        with (
            patch.dict(os.environ, {}, clear=True),
            patch.object(case, "MODE", "lake_signals"),
            self.assertRaises((ValueError, KeyError)),
        ):
            case.inputs.__wrapped__()

    def test_volume_limited_fill_and_cancelled_remainder(self):
        import tempfile
        from pathlib import Path

        import yaml
        from batch_review import invoke, replay

        doc = effective_config()
        doc["trading_gateway"]["params"]["participation"] = 1 / case.TERMS["volume"]
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            path = root / "batch.yaml"
            path.write_text(yaml.safe_dump(doc))
            invoke(path, "--prepare-only")
            result = replay(path, root / "partial")
        first = result["orders"][0]
        self.assertEqual((first["status"], first["reason"]), ("CANCELLED", "participation"))
        self.assertEqual((first["quantity"], first["filled_quantity"]), (111, 1))
        self.assertEqual(result["fills"][0]["order_id"], first["order_id"])
        self.assertEqual(result["positions"][0]["quantity"], 1)
        cap = doc["trading_gateway"]["params"]["participation"]
        self.assertGreater(reconcile(result, participation=cap)["fills"], 0)
        with self.assertRaisesRegex(ValueError, "participation exceeded"):
            reconcile(result, participation=cap / 2)
