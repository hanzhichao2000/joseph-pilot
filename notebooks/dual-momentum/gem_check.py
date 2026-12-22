"""Reconcile the independent 02 ledger with the 05 Batch accounts, in memory only.

``compare`` in this folder owns the 02-vs-03 ledger comparison on aligned frames. This
module owns the 02-vs-05 account reconciliation: the dollar equity paths of the
independent pandas ledger against the published Batch accounts, plus structural checks
on the Batch tables alone. Nothing here reads or writes files, imports pandas or touches
the network, so the self-test runs in any interpreter.

Signal dates are month-end closes. Every fill must land on the next session.
"""

import itertools
import json
import math
from datetime import date, datetime
from types import SimpleNamespace

# 02 ledger account (pandas) -> 05 Batch instance (published tables).
NAMES = {
    "Rotation": "Rotation",
    "Equal weight": "Equal_weight",
    "NYSE_ARCA.SPY": "SPY",
    "NASDAQ.ACWX": "ACWX",
    "NYSE_ARCA.AGG": "AGG",
}
SESSIONS = 2516  # XNYS sessions from 2015-01-02 through 2024-12-31
TOLERANCE = 1e-7  # absolute USD difference on daily equity
CAPITAL = 100_000.0
HURDLE = "NYSE_ARCA.BIL"  # signal input only; no account may trade it


def _iso(value):
    """ISO date for str, date, datetime or pandas Timestamp keys."""
    if isinstance(value, str):
        return value[:10]
    if isinstance(value, datetime):
        value = value.date()
    if isinstance(value, date):
        return value.isoformat()
    raise TypeError(f"not a date: {value!r}")


def check(a, b, n=SESSIONS, tolerance=TOLERANCE):
    """Compare two [(date, equity)] sequences; report the first date beyond tolerance."""
    if len(a) != n or len(b) != n or [_iso(x[0]) for x in a] != [_iso(x[0]) for x in b]:
        raise ValueError("date coverage differs")
    dates = [_iso(x[0]) for x in a]
    if dates != sorted(set(dates)):
        raise ValueError("duplicate or unordered dates")
    try:
        errors = [abs(float(v) - float(w)) for (_, v), (_, w) in zip(a, b, strict=True)]
    except (TypeError, ValueError):
        raise ValueError("non-numeric equity") from None
    if not all(math.isfinite(x) for x in errors):
        raise ValueError("nonfinite equity")
    return {
        "days": n,
        "max_abs_usd": max(errors),
        "first_difference": next(
            (d for d, e in zip(dates, errors, strict=True) if e > tolerance), None
        ),
    }


def daily_equity(instance):
    """[(date, equity)] from one published account's daily table."""
    daily = instance.tables["daily"]
    return list(
        zip(
            daily.column("trading_date").to_pylist(),
            daily.column("equity").to_pylist(),
            strict=True,
        )
    )


def compare(paths, results, sessions=SESSIONS, capital=CAPITAL):
    """Compare 02 dollar equity with 05 accounts; raise when any account first differs."""
    if set(paths) != set(NAMES) or set(results.instances) != set(NAMES.values()):
        raise ValueError("account set differs")
    summary = {}
    for ref, key in NAMES.items():
        a = [(d, v) for d, v in paths[ref].items()]
        if not 0.99 * capital <= float(a[0][1]) <= 1.01 * capital:
            raise ValueError(f"{ref}: pass dollar equity near the capital, not unit values")
        summary[key] = check(a, daily_equity(results.instances[key]), sessions)
    if any(s["first_difference"] for s in summary.values()):
        raise AssertionError(summary)
    return summary


def audit(results, hurdle=HURDLE):
    """Structural facts from the 05 tables alone, one entry per account.

    Signal dates come from the decisions table; fill dates from fills and orders. The
    grid joins both so a warm-up month-end maps to the first published session.
    """
    accounts = {}
    for name, instance in results.instances.items():
        tables = instance.tables
        days = [_iso(d) for d in tables["daily"].column("trading_date").to_pylist()]
        decisions = tables["decisions"].to_pylist()
        signals = sorted({_iso(row["trading_date"]) for row in decisions})
        grid = sorted(set(days) | {day for day in signals if day < days[0]})
        following = dict(itertools.pairwise(grid))
        fills = tables["fills"].to_pylist()
        orders = tables["orders"].to_pylist()
        fill_days = sorted({_iso(row["trading_date"]) for row in fills})
        signal_of = {row["decision_id"]: _iso(row["trading_date"]) for row in decisions}
        order_signal = {row["order_id"]: signal_of.get(row["decision_id"]) for row in orders}
        if len(order_signal) != len(orders):
            raise ValueError(f"{name}: duplicate order ID")
        off_session = []
        for fill in fills:
            order_id = fill["order_id"]
            if order_id not in order_signal:
                raise ValueError(f"{name}: fill references unknown order {order_id}")
            expected = following.get(order_signal[order_id])
            if expected is None or _iso(fill["trading_date"]) != expected:
                off_session.append(order_id)
        first_signal = signals[0] if signals else None
        last_signal = signals[-1] if signals else None
        touched = [
            row.get("symbol")
            for table in ("fills", "orders", "positions", "allocations")
            for row in tables[table].to_pylist()
        ]
        accruals = sum(
            1
            for raw in tables["daily"].column("corporate_actions").to_pylist()
            if raw and any(act["action"] == "dividend_accrued" for act in json.loads(raw))
        )
        accounts[name] = {
            "sessions": len(days),
            "first_session": days[0],
            "last_session": days[-1],
            "signal_dates": len(signals),
            "first_signal_date": first_signal,
            "last_signal_date": last_signal,
            "fill_dates": len(fill_days),
            "first_fill_date": fill_days[0] if fill_days else None,
            "last_fill_date": fill_days[-1] if fill_days else None,
            "first_fill_is_next_session": following.get(first_signal) == (fill_days or [None])[0],
            "fills_off_next_session": sorted(off_session),
            "orders_off_next_session": sorted(
                row["order_id"]
                for row in orders
                if row["kind"] == "decision"
                and following.get(signal_of.get(row["decision_id"])) != _iso(row["trading_date"])
            ),
            "unfilled_orders": sorted(
                row["order_id"]
                for row in orders
                if row["status"] != "FILLED" or row["filled_quantity"] != row["quantity"]
            ),
            "hurdle_traded": hurdle in touched,
            "dividend_accruals": accruals,
            "fees_usd": float(instance.summary["total_fees"]),
            "last_signal_has_forward_session": (last_signal in following) if last_signal else None,
            "fills_for_last_signal": sum(
                1 for row in fills if order_signal.get(row["order_id"]) == last_signal
            ),
        }
    return accounts


class _Table:
    """Column storage exposing the two pyarrow methods this module calls."""

    def __init__(self, columns):
        self.columns = {name: list(values) for name, values in columns.items()}

    def column(self, name):
        values = self.columns[name]
        return SimpleNamespace(to_pylist=lambda: list(values))

    def to_pylist(self):
        names = list(self.columns)
        return [
            dict(zip(names, row, strict=True)) for row in zip(*self.columns.values(), strict=True)
        ]


GRID = [
    "2014-12-31",  # warm-up month-end: first signal, outside the published account
    "2015-01-02",
    "2015-01-30",
    "2015-02-02",
    "2015-02-27",
    "2015-03-02",
    "2015-03-31",
    "2015-04-01",
    "2015-04-02",
]
SESSION_DAYS = GRID[1:]
SIGNALS = ["2014-12-31", "2015-01-30", "2015-02-27", "2015-03-31"]
FILLS = ["2015-01-02", "2015-02-02", "2015-03-02", "2015-04-01"]
SWITCHES = {
    "Rotation": ["NYSE_ARCA.AGG", "NYSE_ARCA.SPY", "NYSE_ARCA.SPY", "NYSE_ARCA.AGG"],
    "Equal_weight": [["NYSE_ARCA.SPY", "NASDAQ.ACWX", "NYSE_ARCA.AGG"]] * 4,
    "SPY": ["NYSE_ARCA.SPY"],
    "ACWX": ["NASDAQ.ACWX"],
    "AGG": ["NYSE_ARCA.AGG"],
}
EQUITY = [CAPITAL - 50.0 + 10.0 * i for i in range(len(SESSION_DAYS))]


def _account(held, switch):
    """Decision, order, fill and allocation rows for one account's review schedule."""
    decisions, orders, fills, allocations, positions = [], [], [], [], []
    for index, (signal, fill) in enumerate(zip(SIGNALS, FILLS, strict=True)):
        if index >= len(held):
            break
        targets = held[index] if switch else held[0]
        targets = [targets] if isinstance(targets, str) else targets
        decision = f"{signal}#{index}"
        for symbol in targets:
            decisions.append(
                {
                    "execution_date": fill,
                    "trading_date": signal,
                    "decision_id": decision,
                    "timestamp": f"{signal}T16:00:00",
                    "symbol": symbol,
                    "target_quantity": None,
                    "weight": 1.0 / len(targets),
                    "payload": "{}",
                }
            )
            order = f"order-{index}-{symbol}"
            orders.append(
                {
                    "trading_date": fill,
                    "order_id": order,
                    "decision_id": decision,
                    "kind": "decision",
                    "symbol": symbol,
                    "side": "BUY",
                    "offset": "OPEN",
                    "quantity": 10.0,
                    "status": "FILLED",
                    "filled_quantity": 10.0,
                    "average_fill_price": 100.0,
                    "reason": None,
                }
            )
            fills.append(
                {
                    "trading_date": fill,
                    "order_id": order,
                    "symbol": symbol,
                    "side": "BUY",
                    "fee": 5.0,
                }
            )
            allocations.append({"trading_date": fill, "decision_id": decision, "symbol": symbol})
            positions.append({"trading_date": fill, "symbol": symbol, "quantity": 10.0})
    return decisions, orders, fills, allocations, positions


def synthetic():
    """Fresh 02 paths and 05 results shaped like the published tables; no market data."""
    paths, instances = {}, {}
    accrual = json.dumps(
        [
            {
                "action": "dividend_accrued",
                "symbol": "NYSE_ARCA.SPY",
                "units": 10,
                "cash_per_unit": 0.1,
                "amount": 1.0,
                "payment_date": "2015-01-30",
            }
        ]
    )
    for ref, name in NAMES.items():
        equity = list(EQUITY)
        paths[ref] = dict(zip(SESSION_DAYS, equity, strict=True))
        if name == "SPY":
            equity[3] += 1e-9  # inside tolerance
        decisions, orders, fills, allocations, positions = _account(
            SWITCHES[name], name in ("Rotation", "Equal_weight")
        )
        instances[name] = SimpleNamespace(
            summary={
                "terminal_equity": equity[-1],
                "total_fees": 5.0 * len(fills),
                "fill_count": len(fills),
            },
            tables={
                "daily": _Table(
                    {
                        "trading_date": SESSION_DAYS,
                        "equity": equity,
                        "corporate_actions": [None, accrual] + [None] * (len(equity) - 2),
                    }
                ),
                "decisions": _Table(_rows(decisions)),
                "orders": _Table(_rows(orders)),
                "fills": _Table(_rows(fills)),
                "allocations": _Table(_rows(allocations)),
                "positions": _Table(_rows(positions)),
            },
        )
    return paths, SimpleNamespace(instances=instances)


def _rows(records):
    return {name: [row.get(name) for row in records] for name in records[0]} if records else {}


def self_test():
    """Synthetic vectors only; this produces no strategy performance."""
    a = [("d1", 1.0), ("d2", 2.0)]
    assert check(a, a, 2)["first_difference"] is None
    assert check(a, [a[0], ("d2", 3.0)], 2)["first_difference"] == "d2"
    for b in [a[::-1], [a[0], ("d2", float("nan"))]]:
        try:
            check(a, b, 2)
        except ValueError:
            continue
        raise AssertionError("bad input accepted")
    n = len(SESSION_DAYS)
    paths, results = synthetic()
    report = reconcile(paths, results, sessions=n)
    assert set(report["accounts"]) == set(NAMES.values())
    assert all(facts["first_difference"] is None for facts in report["accounts"].values())
    audit = report["audit"]
    assert all(facts["first_fill_date"] == FILLS[0] for facts in audit.values())
    assert audit["Rotation"]["signal_dates"] == 4 and audit["SPY"]["signal_dates"] == 1
    assert audit["Rotation"]["dividend_accruals"] == 1 and audit["SPY"]["fees_usd"] == 5.0

    def tables(name):
        return results.instances[name].tables

    def unit_values():
        return {ref: {d: v / CAPITAL for d, v in p.items()} for ref, p in paths.items()}

    def drift():
        tables("SPY")["daily"].columns["equity"][3] += 1.0
        return paths

    def hurdle():
        tables("Rotation")["fills"].columns["symbol"][0] = HURDLE
        return paths

    def cancelled():
        tables("AGG")["orders"].columns["status"][0] = "CANCELLED"
        return paths

    def late():
        tables("AGG")["orders"].columns["trading_date"][0] = SESSION_DAYS[1]
        return paths

    def no_dividend():
        tables("ACWX")["daily"].columns["corporate_actions"][:] = [None] * n
        return paths

    def no_fees():
        results.instances["Equal_weight"].summary["total_fees"] = 0.0
        return paths

    def missing():
        del results.instances["AGG"]
        return paths

    def short():
        return {**paths, "NYSE_ARCA.SPY": dict(list(paths["NYSE_ARCA.SPY"].items())[1:])}

    cases = [
        ("dollar equity", unit_values, ValueError),
        ("first_difference", drift, AssertionError),
        ("hurdle", hurdle, ValueError),
        ("unfilled", cancelled, ValueError),
        ("next session", late, ValueError),
        ("dividend", no_dividend, ValueError),
        ("fees", no_fees, ValueError),
        ("account set", missing, ValueError),
        ("date coverage", short, ValueError),
    ]
    for label, change, kind in cases:
        paths, results = synthetic()
        try:
            reconcile(change(), results, sessions=n)
        except kind as exc:
            assert label in str(exc), (label, exc)
        else:
            raise AssertionError(f"{label} accepted")


def reconcile(paths, results, sessions=SESSIONS, capital=CAPITAL):
    """Compare equity and audit structure; raise ValueError on any broken invariant."""
    summary = compare(paths, results, sessions, capital)
    accounts = audit(results)
    for name, facts in accounts.items():
        if facts["sessions"] != sessions:
            raise ValueError(f"{name}: {facts['sessions']} sessions, expected {sessions}")
        if not facts["first_fill_is_next_session"]:
            raise ValueError(f"{name}: first fill does not follow the first signal date")
        if facts["orders_off_next_session"]:
            raise ValueError(
                f"{name}: orders filled off the next session {facts['orders_off_next_session'][:3]}"
            )
        if facts["fills_off_next_session"]:
            raise ValueError(
                f"{name}: fills off the next session {facts['fills_off_next_session'][:3]}"
            )
        if facts["unfilled_orders"]:
            raise ValueError(f"{name}: unfilled orders {facts['unfilled_orders'][:3]}")
        if facts["hurdle_traded"]:
            raise ValueError(f"{name}: the hurdle {HURDLE} was traded")
        if facts["dividend_accruals"] == 0:
            raise ValueError(f"{name}: no dividend accrual recorded")
        if not facts["fees_usd"] > 0:
            raise ValueError(f"{name}: no fees charged")
        if facts["last_signal_has_forward_session"] is False and facts["fills_for_last_signal"]:
            raise ValueError(f"{name}: fills without a forward session after the last signal")
    return {"accounts": summary, "audit": accounts}


def format_summary(summary):
    """One line per account: days, maximum absolute USD difference and first difference."""
    lines = ["account       days   max abs USD   first difference"]
    for name, facts in summary.items():
        diff = facts["first_difference"] or "-"
        lines.append(f"{name:<12} {facts['days']:>6}   {facts['max_abs_usd']:.3e}   {diff}")
    return "\n".join(lines)


if __name__ == "__main__":
    self_test()
    print("gem_check self-test passed on synthetic vectors; no strategy performance was produced.")
