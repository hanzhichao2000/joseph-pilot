import unittest

from reference import Bar, Contract, Portfolio, Signal, atr, historical_round


class ReferenceTests(unittest.TestCase):
    def setUp(self):
        self.contract = Contract(10, 0.5, 0.001, 2, 0.25)
        self.port = Portfolio({"X": self.contract}, capital=10000)

    def test_atr_and_warmup(self):
        bars = [Bar(f"{i:03}", "X", 10, 11, 9, 10) for i in range(61)]
        self.assertEqual(atr(bars), 2)
        for bar in bars[:60]:
            self.port.on_bar(bar)
        self.assertEqual(self.port.trace, [])
        self.port.on_bar(bars[60])
        self.assertEqual(len(self.port.trace), 2)
        self.assertEqual(self.port.positions["X"], 5)

    def test_exit_precedes_add_and_gap_fill(self):
        s = Signal(
            20,
            10,
            False,
            unit=1,
            n=2,
            entries_long=[10, 11, 12, 13],
            entries_short=[8, 7, 6, 5],
            exit_low=9,
            exit_high=12,
            stop=8,
            average=10,
        )
        actions = []
        s.process(Bar("1", "X", 8, 14, 7, 10), lambda *a: actions.append(a[1:]))
        self.assertEqual(actions, [(-1, "close", 8, 1)])
        self.assertEqual(s.last_pnl, -2)

    def test_long_precedes_short_and_multiple_adds(self):
        s = Signal(20, 10, False, n=2, entries_long=[10, 11, 12, 13], entries_short=[8, 7, 6, 5])
        actions = []
        s.process(Bar("1", "X", 9, 13, 5, 10), lambda *a: actions.append(a[1:]))
        self.assertEqual([x[2] for x in actions], [10, 11, 12, 13])
        self.assertEqual(s.unit, 4)
        self.assertEqual(s.stop, 9)

    def test_competition_rejection_changes_signal(self):
        first, second = self.port.signals["X"]
        first.n = second.n = 2
        bar = Bar("1", "X", 10, 11, 9, 10)
        first.open(bar, 1, 10, lambda *a: self.port._emit(bar, 1, *a))
        second.open(bar, 1, 10, lambda *a: self.port._emit(bar, 2, *a))
        self.assertEqual(second.unit, 1)
        self.assertEqual(self.port.units["X"], 1)
        self.assertEqual(self.port.trace[-1]["reason"], "other system owns position")
        self.assertEqual(self.port.trace[0]["quantity"], 5)
        self.assertAlmostEqual(self.port.trace[0]["commission"], 10.05)
        self.assertEqual(self.port.trace[0]["slippage"], 1.25)

    def test_prior_winner_rejects_but_virtual_signal_opens(self):
        s = self.port.signals["X"][0]
        s.n, s.last_pnl = 2, 1
        bar = Bar("1", "X", 10, 11, 9, 10)
        s.open(bar, 1, 10, lambda *a: self.port._emit(bar, 1, *a))
        self.assertEqual(s.unit, 1)
        self.assertEqual(self.port.trace[-1]["reason"], "previous profit")

    def test_invalid_input_and_rounding(self):
        self.assertEqual(historical_round(2.5), 3)
        with self.assertRaises(ValueError):
            Bar("1", "X", 10, 9, 8, 10)
        b = Bar("1", "X", 10, 11, 9, 10)
        self.port.on_bar(b)
        with self.assertRaises(ValueError):
            self.port.on_bar(b)


class CalendarTests(unittest.TestCase):
    def test_missing_or_misordered_session_is_rejected(self):
        from lesson import config, run, synthetic

        settings = config()
        rows, sessions = synthetic(settings["symbol"])
        with self.assertRaises(ValueError):
            run(rows[:-1], sessions, settings)
        with self.assertRaises(ValueError):
            run(list(reversed(rows)), sessions, settings)
        portfolio = run(rows, sessions, settings)
        self.assertTrue(portfolio.trace)

    def test_changed_future_cannot_change_earlier_attempts(self):
        from lesson import config, run, synthetic

        settings = config()
        rows, sessions = synthetic(settings["symbol"])
        before = run(rows[:61], sessions[:61], settings)
        changed = rows[:61] + [dict(rows[61], low=1, high=500)]
        after = run(changed, sessions[:62], settings)
        self.assertEqual(before.trace, [x for x in after.trace if x["date"] <= sessions[60]])
        self.assertEqual([x["accepted"] for x in before.trace], [True, False])
        self.assertEqual(before.trace[0]["price"], 161)
        self.assertEqual(before.trace[0]["quantity"], 111)
        self.assertEqual(after.trace[2]["action"], "close")

    def test_directional_cap_across_products(self):
        p = Portfolio({s: Contract(10, 0.5) for s in "ABCD"})
        for i in range(61):
            for s in "ABCD":
                p.on_bar(Bar(f"{i:03}", s, 10, 11 if i < 60 else 16, 9, 10))
        self.assertEqual(p.units, {"A": 4, "B": 4, "C": 2, "D": 0})
        self.assertEqual(p.signals["D"][0].unit, 4)
        self.assertEqual(p.trace[-1]["reason"], "long limit")


if __name__ == "__main__":
    unittest.main()
