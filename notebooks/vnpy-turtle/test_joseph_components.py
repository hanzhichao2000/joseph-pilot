"""Handmade synthetic boundary cases for 04; no market data."""

import unittest

from joseph_components import admit_session, admitted_series, run_comparison
from joseph_dal.preflight import GapError
from lesson import config, run, synthetic


class ComponentTests(unittest.TestCase):
    def setUp(self):
        self.settings = config()
        self.symbol = self.settings["symbol"]
        self.rows, self.sessions = synthetic(self.symbol)

    def test_same_rows_and_signal_trace(self):
        admitted = admitted_series(self.rows, self.sessions, self.symbol)
        self.assertEqual(admitted, self.rows)
        self.assertEqual(
            run(admitted, self.sessions, self.settings).trace,
            run(self.rows, self.sessions, self.settings).trace,
        )
        self.assertTrue(run_comparison(self.settings)["traces_equal"])

    def test_1500_rejected_1700_admitted_without_changing_arrival(self):
        day = self.sessions[0]
        with self.assertRaises(GapError):
            admit_session(self.rows, self.symbol, day, 15)
        self.assertEqual(admit_session(self.rows, self.symbol, day, 17), [self.rows[0]])

    def test_missing_row_fails_dal_coverage(self):
        missing = self.sessions[10]
        with self.assertRaises(GapError):
            admitted_series(self.rows[:10] + self.rows[11:], self.sessions, self.symbol)
        self.assertEqual(admit_session(self.rows, self.symbol, missing, 17), [self.rows[10]])

    def test_future_perturbation_cannot_change_earlier_attempts(self):
        boundary = self.sessions[65]
        changed = [dict(row) for row in self.rows]
        for row in changed[66:]:
            for field in ("open", "high", "low", "close"):
                row[field] *= 3
        left = run(
            admitted_series(self.rows, self.sessions, self.symbol), self.sessions, self.settings
        )
        right = run(
            admitted_series(changed, self.sessions, self.symbol), self.sessions, self.settings
        )
        self.assertEqual(
            [x for x in left.trace if x["date"] <= boundary],
            [x for x in right.trace if x["date"] <= boundary],
        )


if __name__ == "__main__":
    unittest.main()
