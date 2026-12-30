"""Independent educational model of the historical portfolio example."""

from dataclasses import dataclass, field
from itertools import pairwise
from math import floor, isfinite


@dataclass(frozen=True)
class Bar:
    date: str
    symbol: str
    open: float
    high: float
    low: float
    close: float

    def __post_init__(self):
        if (
            not all(isfinite(v) and v > 0 for v in (self.open, self.high, self.low, self.close))
            or not self.low <= min(self.open, self.close) <= max(self.open, self.close) <= self.high
        ):
            raise ValueError("invalid OHLC")


@dataclass(frozen=True)
class Contract:
    size: float
    tick: float
    variable: float = 0
    fixed: float = 0
    slippage: float = 0

    def __post_init__(self):
        if (
            not all(
                isfinite(v)
                for v in (self.size, self.tick, self.variable, self.fixed, self.slippage)
            )
            or min(self.size, self.tick) <= 0
            or min(self.variable, self.fixed, self.slippage) < 0
        ):
            raise ValueError("invalid contract")


def historical_round(value):
    """Python 2 round for nonnegative quantities, with half away from zero."""
    if value < 0 or not isfinite(value):
        raise ValueError("expected nonnegative finite value")
    return floor(value + 0.5)


def atr(bars, period=20):
    """TA-Lib Wilder ATR recalculated on the last 60 bars, as in the example."""
    bars = bars[-60:]
    if len(bars) <= period:
        raise ValueError("insufficient bars")
    tr = [
        max(b.high - b.low, abs(b.high - p.close), abs(b.low - p.close)) for p, b in pairwise(bars)
    ]
    value = sum(tr[:period]) / period
    for x in tr[period:]:
        value = (value * (period - 1) + x) / period
    return value


@dataclass
class Signal:
    entry_window: int
    exit_window: int
    profit_check: bool
    atr_window: int = 20
    unit: int = 0
    n: float = 0
    entries_long: list = field(default_factory=list)
    entries_short: list = field(default_factory=list)
    exit_high: float = 0
    exit_low: float = 0
    stop: float = 0
    average: float = 0
    last_pnl: float = 0

    def update_indicators(self, bars):
        self.exit_high = max(b.high for b in bars[-self.exit_window :])
        self.exit_low = min(b.low for b in bars[-self.exit_window :])
        if not self.unit:
            self.n = atr(bars, self.atr_window)
            up = max(b.high for b in bars[-self.entry_window :])
            down = min(b.low for b in bars[-self.entry_window :])
            self.entries_long = [up + i * self.n / 2 for i in range(4)]
            self.entries_short = [down - i * self.n / 2 for i in range(4)]
            self.stop = 0

    def process(self, bar, emit):
        if not self.entries_long:
            return
        if self.unit > 0 and bar.low <= max(self.stop, self.exit_low):
            self.close(bar, -1, max(self.stop, self.exit_low), emit)
            return
        if self.unit < 0 and bar.high >= min(self.stop, self.exit_high):
            self.close(bar, 1, min(self.stop, self.exit_high), emit)
            return
        if self.unit >= 0:
            traded = False
            for i, level in enumerate(self.entries_long):
                if bar.high >= level and self.unit < i + 1:
                    self.open(bar, 1, level, emit)
                    traded = True
            if traded:
                return
        if self.unit <= 0:
            for i, level in enumerate(self.entries_short):
                if bar.low <= level and self.unit > -i - 1:
                    self.open(bar, -1, level, emit)

    def open(self, bar, side, level, emit):
        price = max(bar.open, level) if side > 0 else min(bar.open, level)
        self.average = (self.average * abs(self.unit) + price) / (abs(self.unit) + 1)
        self.unit += side
        emit(self, side, "open", price, 1)
        self.stop = price - side * 2 * self.n

    def close(self, bar, side, level, emit):
        price = max(bar.open, level) if side > 0 else min(bar.open, level)
        volume = abs(self.unit)
        self.last_pnl = self.unit * (price - self.average)
        self.unit = 0
        self.average = 0
        emit(self, side, "close", price, volume)


class Portfolio:
    def __init__(
        self,
        contracts,
        capital=10_000_000,
        systems=None,
        atr_window=20,
        warmup=60,
        risk_fraction=0.01,
        product_limit=4,
        direction_limit=10,
    ):
        if not contracts or not isfinite(capital) or capital <= 0:
            raise ValueError("invalid portfolio")
        systems = systems or [(20, 10, True), (55, 20, False)]
        if (
            warmup != 60
            or not 1 <= atr_window < warmup
            or len(systems) != 2
            or any(not 1 <= min(e, x) <= max(e, x) <= warmup for e, x, _ in systems)
            or not 0 < risk_fraction <= 1
            or product_limit != 4
            or direction_limit < 1
        ):
            raise ValueError("invalid reference parameters")
        self.warmup = warmup
        self.risk_fraction = risk_fraction
        self.product_limit = product_limit
        self.direction_limit = direction_limit
        self.contracts = contracts
        self.capital = capital
        self.signals = {
            s: [Signal(e, x, check, atr_window) for e, x, check in systems] for s in contracts
        }
        self.history = {s: [] for s in contracts}
        self.units = dict.fromkeys(contracts, 0)
        self.positions = dict.fromkeys(contracts, 0)
        self.owner = {}
        self.multiplier = {}
        self.trace = []
        self.last_date = {}

    def on_bar(self, bar):
        if bar.symbol not in self.contracts or (
            bar.symbol in self.last_date and bar.date <= self.last_date[bar.symbol]
        ):
            raise ValueError("unknown symbol or non-increasing date")
        self.last_date[bar.symbol] = bar.date
        history = self.history[bar.symbol]
        history.append(bar)
        del history[: -self.warmup]
        if len(history) < self.warmup:
            return
        for index, signal in enumerate(self.signals[bar.symbol], 1):
            signal.process(
                bar,
                lambda sig, side, action, price, volume, index=index: self._emit(
                    bar, index, sig, side, action, price, volume
                ),
            )
            signal.update_indicators(history)

    def _emit(self, bar, system, signal, side, action, price, volume):
        symbol = bar.symbol
        unit = self.units[symbol]
        contract = self.contracts[symbol]
        if not unit:
            if signal.n <= 0:
                raise ValueError("zero ATR cannot size position")
            self.multiplier[symbol] = historical_round(
                self.capital * self.risk_fraction / (signal.n * contract.size)
            )
        mult = self.multiplier[symbol]
        reason = ""
        if action == "open":
            if signal.profit_check and signal.last_pnl > 0:
                reason = "previous profit"
            elif side > 0 and (
                sum(max(0, x) for x in self.units.values()) >= self.direction_limit
                or unit >= self.product_limit
            ):
                reason = "long limit"
            elif side < 0 and (
                sum(min(0, x) for x in self.units.values()) <= -self.direction_limit
                or unit <= -self.product_limit
            ):
                reason = "short limit"
        elif (side > 0 and unit >= 0) or (side < 0 and unit <= 0):
            reason = "no position to close"
        else:
            volume = min(volume, abs(unit))
        if not reason and symbol in self.owner and self.owner[symbol] is not signal:
            reason = "other system owns position"
        rounded = historical_round(price / contract.tick) * contract.tick
        qty = volume * mult
        if not reason:
            if action == "open":
                self.owner[symbol] = signal
            else:
                self.owner.pop(symbol)
            self.units[symbol] += side * volume
            self.positions[symbol] += side * qty
        self.trace.append(
            {
                "date": bar.date,
                "symbol": symbol,
                "system": system,
                "action": action,
                "side": side,
                "signal_price": price,
                "price": rounded,
                "units": volume,
                "quantity": qty,
                "accepted": not reason,
                "reason": reason,
                "position": self.positions[symbol],
                "commission": (qty * (contract.fixed + rounded * contract.variable))
                if not reason
                else 0,
                "slippage": (qty * contract.slippage) if not reason else 0,
            }
        )
