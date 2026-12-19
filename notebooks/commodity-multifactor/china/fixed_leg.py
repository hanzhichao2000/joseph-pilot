"""Fixed-leg execution adapter shared by daily futures signals."""

from types import SimpleNamespace
from zoneinfo import ZoneInfo

from joseph_api.symbol_utils import extract_variety_and_date, validate_symbol_contract
from joseph_dal import CoverageCell


class FixedLeg:
    target_kind = "weights"
    timezone = "Asia/Shanghai"
    planning = "calendar"
    decision_timing = "next_close"
    session_admission = False
    clock = "futures_bars"

    def __init__(self, primary_instrument, lookback):
        if type(lookback) is not int or lookback < 0:
            raise ValueError("Non-negative lookback required")
        _, code = validate_symbol_contract(primary_instrument)
        product, _ = extract_variety_and_date(code)
        self.products = (product,)
        self.primary_instrument = primary_instrument
        self.lookback_sessions = self.warmup_sessions = lookback
        self.decisions = []

    def plan(self, sessions, warmup):
        self.sessions = list(sessions)
        self.warmup_dates = list(warmup)
        self.days = [*warmup, *sessions]

    def demands(self, start, end):
        return [CoverageCell(self.clock, d, self.primary_instrument) for d in self.days]

    def decide(self, as_of, view):
        rows = sorted(view.rows(self.clock), key=lambda r: r["day"])
        weight, inputs = self.signal(rows)
        stamp = as_of.astimezone(ZoneInfo(self.timezone)).replace(tzinfo=None)
        product = self.products[0]
        self.decisions.append(
            {
                "decision_id": f"{stamp.date()}#0",
                "trading_date": stamp.date(),
                "timestamp": stamp,
                "symbol": product,
                "weight": weight,
                "inputs": inputs,
            }
        )
        return [(product, weight)]

    def build_targets(self, as_of, weights, context):
        for product, weight in weights:
            contract = context.main(product, as_of)
            if contract != self.primary_instrument:
                raise ValueError("Unexpected physical contract")
            quantity = context.allocation.target(
                product,
                contract,
                weight,
                context.price(contract, as_of),
                context.multiplier(contract, as_of),
            )
            yield SimpleNamespace(contract=contract, quantity=quantity)
