"""Hold-every-scored-fund benchmark for the China ETF lesson.

The strategy publishes one long intent for every declared instrument that carries a
signal value, in declared order, with zero and negative values included. Weighting
belongs to the portfolio. The module registers the class under ``STRATEGIES`` so the
composed Batch loader binds it like TopK: the host supplies ``factor`` and
``rebalance_interval`` from the signal source and the clock subscription.
"""

from collections.abc import Mapping, Sequence
from datetime import datetime
from math import isfinite

from joseph_alpha.identity import FuturesIdentity, align_selection_scores
from joseph_alpha.signals import SignalValue, StrategyIntent, StrategySnapshot, declared_order

STRENGTH = 1.0


class EligibleUniverse:
    """Select every scored instrument in declared order; the portfolio sets the weights."""

    def __init__(self, factor: str, rebalance_interval: int) -> None:
        if not isinstance(factor, str) or not factor.strip():
            raise ValueError("factor must be non-empty text")
        if (
            isinstance(rebalance_interval, bool)
            or not isinstance(rebalance_interval, int)
            or rebalance_interval < 1
        ):
            raise ValueError("rebalance_interval must be an integer of at least 1")
        self.factor = factor
        self.rebalance_interval = rebalance_interval

    def select(
        self,
        scores: Mapping[str, float],
        *,
        granularity: str | None = None,
        identities: Mapping[str, FuturesIdentity] | None = None,
        as_of: datetime | None = None,
        universe: Sequence[str] | None = None,
    ) -> list[str]:
        """Return every instrument with a finite score in declared order, whatever its sign."""
        if not isinstance(scores, Mapping):
            raise TypeError("scores must be a mapping")
        if universe is None:
            raise ValueError("a declared universe is required")
        order = declared_order(universe)
        scoped = {asset: score for asset, score in scores.items() if asset in order}
        if identities is not None:
            identities = {asset: item for asset, item in identities.items() if asset in scoped}
        aligned = align_selection_scores(
            scoped, granularity=granularity, identities=identities, as_of=as_of
        )
        for score in aligned.values():
            if (
                isinstance(score, bool)
                or not isinstance(score, (int, float))
                or not isfinite(score)
            ):
                raise ValueError("scores must be finite")
        return [asset for asset in order if asset in aligned]

    def publish(
        self,
        signal: SignalValue,
        *,
        universe: Sequence[str],
        strategy_id: str,
        granularity: str | None = None,
        identities: Mapping[str, FuturesIdentity] | None = None,
    ) -> StrategySnapshot:
        """Publish one complete snapshot of this externally triggered review.

        Every scored instrument gets one long intent whose strength is the constant
        ``STRENGTH``; the selection carries no magnitude, so the portfolio weights it.
        """
        if not isinstance(strategy_id, str) or not strategy_id.strip():
            raise ValueError("strategy_id must be non-empty text")
        if signal.source != self.factor:
            raise ValueError("signal source must match strategy factor")
        as_of = signal.as_of if identities is not None else None
        selected = self.select(
            signal.values,
            granularity=granularity,
            identities=identities,
            as_of=as_of,
            universe=universe,
        )
        intents = tuple(
            StrategyIntent(strategy_id, asset, rank, 1, STRENGTH, signal.as_of)
            for rank, asset in enumerate(selected, 1)
        )
        return StrategySnapshot(strategy_id, signal.as_of, intents)


STRATEGIES = {"EligibleUniverse": EligibleUniverse}
