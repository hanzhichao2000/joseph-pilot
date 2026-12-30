"""Offline regression checks for the 05 teaching account."""

import os
import unittest
from copy import deepcopy
from datetime import date, datetime
from unittest.mock import patch

import turtle_scenario as case
from batch_review import (
    effective_config,
    lake_preflight,
    prepare_and_run,
    reconcile,
    reference_check,
)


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

    def test_ledger_and_equity_cannot_drift_together(self):
        data = deepcopy(self.tables)
        entry = data["ledger"][-1]
        self.assertEqual(entry["entry_type"], "SETTLEMENT")
        entry["amount"] += 1000
        entry["balance_after"] += 1000
        data["daily"][-1]["equity"] += 1000
        with self.assertRaisesRegex(ValueError, "equity change"):
            reconcile(data)

    def test_fill_and_order_cannot_close_a_flat_position(self):
        data = deepcopy(self.tables)
        fill = data["fills"][0]
        order = next(o for o in data["orders"] if o["order_id"] == fill["order_id"])
        order["offset"] = fill["offset"] = "CLOSE"
        with self.assertRaisesRegex(ValueError, "offset"):
            reconcile(data)

    def test_no_fill_time_on_unfilled_cancellation(self):
        data = deepcopy(self.tables)
        data["orders"][-1]["filled_at"] = data["fills"][-1]["filled_at"]
        with self.assertRaisesRegex(ValueError, "unfilled order"):
            reconcile(data)

    def test_window_end_has_no_placement_price_or_other_session(self):
        data = deepcopy(self.tables)
        order = data["orders"][-1]
        for key, bad in (
            ("trading_date", date(2020, 1, 1)),
            ("placed_at", order["submitted_at"]),
            ("average_fill_price", 999),
        ):
            with (
                self.subTest(key=key),
                patch.dict(order, {key: bad}),
                self.assertRaises(ValueError),
            ):
                reconcile(data)

    def test_one_allocation_per_decision(self):
        data = deepcopy(self.tables)
        data["allocations"].append(deepcopy(data["allocations"][-1]))
        with self.assertRaisesRegex(ValueError, "allocation"):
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


class LowLiquidityTests(unittest.TestCase):
    """Run the real daily gateway on invented 17:00 bars, without reading snapshots."""

    def setUp(self):
        import batch_review
        import turtle_batch

        for module in (case, batch_review, turtle_batch):
            self.enterContext(patch.object(module, "MODE", "lake_close"))
        provider = turtle_batch.LakeDaily
        self.enterContext(patch.dict(turtle_batch.DAL_PROVIDERS, {provider.provider_id: provider}))
        self.enterContext(
            patch.dict(
                os.environ,
                TURTLE_PIN_MANIFEST_SHA256="a" * 64,
                TURTLE_PIN_MANIFEST="fixture",
                TURTLE_INPUT_ADAPTER="fixture",
                TURTLE_LAKE_PYTHON="fixture",
                TURTLE_START="2020-01-01",
                TURTLE_END="2020-03-20",
            )
        )
        for reader in (case.inputs, case.execution_inputs):
            reader.cache_clear()
            self.addCleanup(reader.cache_clear)

    def replay(self, volume, reversal_volume=None):
        from lesson import config, synthetic

        rows, days = synthetic(config()["symbol"])
        for i in range(68, len(rows)):
            price = 168 - 3 * (i - 67)
            rows[i].update(open=price, high=price + 2, low=price - 1, close=price + 1)
        bars = deepcopy(rows)
        fields = ("open", "high", "low", "close", "volume", "settle", "open_interest", "amount")
        for i, bar in enumerate(bars):
            stamp = bar["date"] + "T17:00:00+08:00"
            lots = 10000 if i < 62 else volume
            if i == 74 and reversal_volume is not None:
                lots = reversal_volume
            bar.update(
                volume=lots,
                settle=bar["close"] + 0.2,
                open_interest=30000,
                amount=bar["close"] * lots * 300,
                timestamp=stamp,
                known_at=stamp,
                availability=dict.fromkeys(fields, stamp),
            )
        self.enterContext(patch("lake_compare.plugin_input", return_value=(bars, days)))
        self.enterContext(patch("batch_review.load_input", return_value=(rows, days, "fixture")))
        _, tables = prepare_and_run(effective_config())
        self.assertEqual(reference_check(tables)["matched_decisions"], 79)
        reconcile(tables)
        return tables

    def test_partial_close_blocks_reversal(self):
        tables = self.replay(60)
        close, opening = self.reversal(tables)
        self.assertEqual(opening["reason"], "dependency unfilled")
        self.assertEqual((close["quantity"], close["filled_quantity"]), (147, 6))
        self.assertEqual((opening["quantity"], opening["filled_quantity"]), (184, 0))
        tables["orders"].reverse()
        reconcile(tables)
        for key, bad in (
            ("reason", "no fill at the bar"),
            ("reason", "unknown"),
            ("offset", "CLOSE"),
            ("side", "BUY"),
            ("placed_at", close["placed_at"]),
            ("filled_at", close["filled_at"]),
            ("average_fill_price", 148),
            ("filled_quantity", 1),
            ("trading_date", date(2020, 3, 16)),
        ):
            with (
                self.subTest(key=key, bad=bad),
                patch.dict(opening, {key: bad}),
                self.assertRaises(ValueError),
            ):
                reconcile(tables)

    def test_reversal_cannot_merge_open_into_partial_close(self):
        tables = self.replay(60)
        close, entry = self.reversal(tables)
        close["quantity"] += entry["quantity"]
        tables["orders"].remove(entry)
        with self.assertRaises(ValueError):
            reconcile(tables)

    def test_partial_open_requires_a_completed_close(self):
        tables = self.replay(60, reversal_volume=1480)
        close, entry = self.reversal(tables)
        self.assertEqual((close["filled_quantity"], entry["filled_quantity"]), (147, 1))
        close.update(quantity=148, status="CANCELLED", reason="participation")
        entry.update(quantity=183)
        with self.assertRaises(ValueError):
            reconcile(tables)

    def reversal(self, tables):
        legs = {
            order["offset"]: order
            for order in tables["orders"]
            if order["trading_date"] == date(2020, 3, 15)
        }
        return legs["CLOSE"], legs["OPEN"]

    def test_zero_lot_budget(self):
        tables = self.replay(5)
        close, entry = self.reversal(tables)
        self.assertEqual(close["reason"], "no fill at the bar")
        self.assertEqual(entry["reason"], "dependency unfilled")
        with patch.dict(entry, reason="no fill at the bar"), self.assertRaises(ValueError):
            reconcile(tables)
        order = next(o for o in tables["orders"] if o["reason"] == "no fill at the bar")
        self.assertEqual((order["quantity"], order["filled_quantity"]), (111, 0))
        with patch.dict(order, reason="dependency unfilled"), self.assertRaises(ValueError):
            reconcile(tables)
        with patch.dict(order, offset="CLOSE"), self.assertRaisesRegex(ValueError, "offset"):
            reconcile(tables)
        with self.assertRaisesRegex(ValueError, "capacity"):
            reconcile(tables, participation=0.2)

    def test_complete_close_exhausts_shared_budget(self):
        tables = self.replay(60, reversal_volume=1470)
        close, opening = self.reversal(tables)
        self.assertEqual(opening["reason"], "no fill at the bar")
        self.assertEqual((close["quantity"], close["filled_quantity"]), (147, 147))
        self.assertEqual((opening["offset"], opening["filled_quantity"]), ("OPEN", 0))
        with patch.dict(opening, reason="dependency unfilled"), self.assertRaises(ValueError):
            reconcile(tables)
        bar = case.venue()[str(opening["trading_date"])]
        with patch.dict(bar, volume=1480), self.assertRaises(ValueError):
            reconcile(tables)


class PreflightTests(unittest.TestCase):
    def setUp(self):
        self.days = [
            date(2022, 7, i).isoformat() for i in range(1, 30) if date(2022, 7, i).weekday() < 5
        ]
        self.summary = {
            "symbol": case.SYMBOL,
            "bars": 21,
            "catalog_rows": 21,
            "catalog_unavailable_at_close": 1,
            "calendar_unavailable_at_close": 0,
        }

    def test_july_coverage_cannot_admit_execution(self):
        with (
            patch.dict(os.environ, {"TURTLE_PIN_MANIFEST_SHA256": "a" * 64}),
            patch("lake_compare.plugin_input", return_value=(self.summary, self.days)) as read,
            patch("batch_review.invoke") as cli,
            patch("batch_review.memory_run") as memory,
        ):
            result = lake_preflight("july")
        read.assert_called_once_with(window=("2022-07-01", "2022-07-29"))
        cli.assert_not_called()
        memory.assert_not_called()
        self.assertEqual(result["physical_strategy_demands"], 20)
        self.assertEqual(result["start"], "2022-07-04")
        self.assertEqual(result["indicator_warmup"], 60)
        self.assertEqual(result["strict_execution"], "blocked")
        self.assertIsNone(result["deferred"])
        self.assertEqual(result["gateway_post_close_time"], "15:00")
        self.assertTrue(any("future-bar" in gap for gap in result["gaps"]))
        self.assertIn("execution-terms", result["gaps"][0])
        self.assertTrue(any("catalog" in gap for gap in result["gaps"]))

    def test_wrong_contract_or_missing_session(self):
        for summary, days in [
            (dict(self.summary, symbol=case.PRODUCT), self.days),
            (dict(self.summary, symbol="CFFEX.IF2208"), self.days),
            (self.summary, self.days[:10] + self.days[11:]),
        ]:
            with (
                patch("lake_compare.plugin_input", return_value=(summary, days)),
                self.assertRaisesRegex(ValueError, "wrong contract or incomplete"),
            ):
                lake_preflight("july")

    def test_metadata_needs_both_clocks(self):
        from lake_compare import visible

        close = datetime.fromisoformat("2022-07-01T15:00:00+08:00")
        late = close.replace(hour=17)
        row = {"day": "2022-07-01", "known_at": close, "field_known_at": {"product": close}}
        self.assertTrue(visible(row, ["product"]))
        self.assertFalse(visible(row, ["tick_size"]))
        self.assertFalse(visible(dict(row, known_at=late), ["product"]))
        self.assertFalse(visible(dict(row, field_known_at={"product": late}), ["product"]))
