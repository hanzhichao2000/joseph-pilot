"""One research decision using verified local inputs. See SOURCE.md."""

from datetime import date, datetime
from importlib import import_module
from itertools import pairwise
from typing import Any
from zoneinfo import ZoneInfo

# DAL excludes contracts with this many days or fewer. Keep day 15.
EXPIRY_CUTOFF_DAYS = 15 - 1

PRODUCTS = (
    "SHFE.rb",
    "SHFE.cu",
    "SHFE.au",
    "SHFE.ag",
    "SHFE.al",
    "SHFE.zn",
    "DCE.i",
    "DCE.m",
    "DCE.y",
    "DCE.p",
    "CZCE.MA",
    "CZCE.TA",
)


def decision_window(calendar: Any, as_of: datetime) -> tuple[date, ...]:
    """Use the following calendar session solely to establish a completed week."""
    if not isinstance(as_of, datetime) or as_of.utcoffset() is None:
        raise ValueError("Supply an offset-aware decision time.")
    day = as_of.astimezone(ZoneInfo("Asia/Shanghai")).date()
    sessions = tuple(calendar)
    if any(type(d) is not date for d in sessions) or any(a >= b for a, b in pairwise(sessions)):
        raise ValueError("Use strictly increasing exchange session dates.")
    if day not in sessions or day == sessions[-1]:
        raise ValueError("Need the decision session and the following calendar session.")
    end = sessions.index(day) + 1
    if day.isocalendar()[:2] == sessions[end].isocalendar()[:2]:
        raise ValueError("The requested session is not the last of the week.")
    if end < 253:
        raise ValueError("Need at least 253 sessions through the requested date.")
    return sessions[end - 253 : end]


def weekly_selection(
    *,
    calendar: Any,
    as_of: datetime,
    markets: Any,
    contract_products: Any,
    products: Any = PRODUCTS,
) -> tuple[Any, dict[str, Any]]:
    """Return one Alpha portfolio and its physical evidence. No execution or I/O.

    An explicit candidate universe may be supplied by a verified research source.
    Each candidate must still have complete evidence for the decision window.
    """
    sessions = decision_window(calendar, as_of)
    products = tuple(products)
    if (
        len(products) < 10
        or any(not isinstance(product, str) or not product.strip() for product in products)
        or len(set(products)) != len(products)
    ):
        raise ValueError("Supply at least ten distinct nonempty candidate products.")
    if set(markets) != set(products):
        raise ValueError("Supply market evidence for exactly the declared products.")

    from joseph_alpha.components import EqualWeight, Momentum
    from joseph_alpha.multifactor import Carry, LongShort, MeanFactorRank, Skew

    ranked: Any = import_module("joseph_dal.ranked_futures")

    columns: dict[str, dict[str, Any]] = {
        name: {} for name in ("long_mom", "short_mom", "carry", "skew")
    }
    evidence = {}
    for product in products:
        key = product + "%1"
        result = ranked.point_in_time_window(
            sessions,
            markets[product],
            rank=1,
            rule="ratio",
            contract_products=contract_products,
            open_interest_min_days=EXPIRY_CUTOFF_DAYS,
        )
        near = result.window.decisions[-1]
        if near.product != product or result.available_after > as_of:
            raise ValueError(f"Wrong product or unavailable window for {product}.")
        far = ranked.far_leg(near, target_days=365, tolerance_days=90, min_gap_days=60)
        closes = [row[3] for row in result.window.values]
        columns["long_mom"][key] = Momentum(230).compute(closes[-231:])
        columns["short_mom"][key] = Momentum(20).compute(closes[-21:])
        columns["carry"][key] = (
            None if far is None else Carry().compute((near.bar.close, far.close))
        )
        columns["skew"][key] = Skew(252).compute(closes)
        evidence[key] = (result, far)

    signal = MeanFactorRank(invert=["skew"]).generate(columns, as_of=as_of, source="score")
    pool = sorted(evidence, key=lambda key: evidence[key][0].physical_bar.symbol)
    snapshot = LongShort(min_valid=10, per_side=5).publish(
        signal,
        universe=pool,
        strategy_id="decision",
        as_of=as_of,
    )
    portfolio = EqualWeight(gross=1.0).compose(
        {"decision": snapshot},
        universe=pool,
        as_of=as_of,
    )
    return portfolio, evidence


def research_snapshot(
    *,
    calendar: Any,
    as_of: datetime,
    markets: Any = None,
    contract_products: Any = None,
    window_inputs: Any = None,
    products: Any,
    far_rule: str = "strict",
    strategy_id: str = "decision",
) -> tuple[Any, dict[str, Any], dict[str, str]]:
    """Produce a research snapshot and retain physical decision evidence.

    Missing histories and ranked-futures errors exclude the affected candidate;
    fewer than ten eligible candidates gives an empty target. This is a decision,
    not a fill or a backtest.
    """
    sessions = decision_window(calendar, as_of)
    if far_rule not in ("strict", "liquid"):
        raise ValueError("far_rule must be strict or liquid.")
    products = tuple(products)
    if (
        len(products) < 10
        or any(not isinstance(product, str) or not product.strip() for product in products)
        or len(set(products)) != len(products)
        or (window_inputs is None and set(markets) != set(products))
        or (window_inputs is not None and set(window_inputs["cutoffs"]) != set(products))
    ):
        raise ValueError("Supply distinct candidates and exactly matching market evidence.")

    from joseph_alpha.components import Momentum
    from joseph_alpha.multifactor import Carry, LongShort, MeanFactorRank, Skew
    from joseph_alpha.signals import StrategySnapshot

    ranked: Any = import_module("joseph_dal.ranked_futures")
    selector = (
        import_module("joseph_dal.futures_universe").FuturesUniverseFilter()
        if window_inputs is not None
        else None
    )

    columns: dict[str, dict[str, Any]] = {
        name: {} for name in ("long_mom", "short_mom", "carry", "skew")
    }
    evidence = {}
    excluded = {}
    by_product: dict[str, list[Any]] = {}
    if window_inputs is not None:
        for row in window_inputs["contract_day_rows"]:
            by_product.setdefault(row.get("product"), []).append(row)
    for product in sorted(products):
        key = product + "%1"
        for column in columns.values():
            column[key] = None
        available_days = (
            window_inputs["cutoffs"][product] if window_inputs is not None else markets[product]
        )
        if not available_days or sessions[0] < min(available_days):
            excluded[product] = "warmup"
            continue
        try:
            if window_inputs is None:
                result = ranked.point_in_time_window(
                    sessions,
                    markets[product],
                    rank=1,
                    rule="ratio",
                    contract_products=contract_products,
                    open_interest_min_days=EXPIRY_CUTOFF_DAYS,
                )
            else:
                assert selector is not None
                result = selector.ranked_window(
                    sessions,
                    key,
                    contract_day_rows=by_product.get(product, []),
                    contract_catalog_rows=window_inputs["contract_catalog_rows"],
                    cutoffs=window_inputs["cutoffs"][product],
                    rule="ratio",
                    open_interest_min_days=EXPIRY_CUTOFF_DAYS,
                )
            near = result.window.decisions[-1]
            if near.product != product or result.available_after > as_of:
                raise ValueError(f"Wrong product or unavailable window for {product}.")
            if far_rule == "strict":
                # Strict selection delegates to DAL without a tradability filter.
                far = ranked.far_leg(near, target_days=365, tolerance_days=90, min_gap_days=60)
            else:
                # This declared strategy-level liquidity rule filters before choosing the target.
                bars = {bar.symbol: bar for bar in near.evidence}
                eligible = [
                    (abs((contract.expiry - near.day).days - 365), contract.symbol)
                    for contract in near.roster
                    if 275 <= (contract.expiry - near.day).days <= 455
                    and (contract.expiry - near.expiry).days >= 60
                    and bars[contract.symbol].volume > 0
                    and bars[contract.symbol].close > 0
                ]
                far = bars[min(eligible)[1]] if eligible else None
            if far is None:
                excluded[product] = "no_far"
                continue
            closes = [row[3] for row in result.window.values]
            columns["long_mom"][key] = Momentum(230).compute(closes[-231:])
            columns["short_mom"][key] = Momentum(20).compute(closes[-21:])
            columns["carry"][key] = Carry().compute((near.bar.close, far.close))
            columns["skew"][key] = Skew(252).compute(closes)
            evidence[key] = (result, far)
        except ranked.RankedFuturesError as error:
            excluded[product] = error.reason

    if len(evidence) < 10:
        return StrategySnapshot(strategy_id, as_of, ()), evidence, excluded
    signal = MeanFactorRank(invert=["skew"]).generate(columns, as_of=as_of, source="score")
    # Reproduce the retained score tie order using the original contract identifiers.
    raw_symbols = {
        row["symbol"]: row["raw_symbol"]
        for row in (window_inputs["contract_day_rows"] if window_inputs else ())
        if str(row["day"]) == str(sessions[-1]) and row.get("raw_symbol")
    }

    def tie_symbol(key: str) -> str:
        symbol = evidence[key][0].physical_bar.symbol
        return str(raw_symbols.get(symbol, symbol))

    pool = sorted(evidence, key=tie_symbol)
    snapshot = LongShort(min_valid=10, per_side=5).publish(
        signal,
        universe=pool,
        strategy_id=strategy_id,
        as_of=as_of,
    )
    return snapshot, evidence, excluded


def research_selection(
    *,
    calendar: Any,
    as_of: datetime,
    markets: Any = None,
    contract_products: Any = None,
    window_inputs: Any = None,
    products: Any,
    far_rule: str = "strict",
) -> tuple[dict[str, float], dict[str, Any], dict[str, str]]:
    """Compose a standalone diagnostic decision; it is not a fill or backtest."""
    snapshot, evidence, excluded = research_snapshot(
        calendar=calendar,
        as_of=as_of,
        markets=markets,
        window_inputs=window_inputs,
        contract_products=contract_products,
        products=products,
        far_rule=far_rule,
    )
    if not snapshot.intents:
        return {}, evidence, excluded
    from joseph_alpha.components import EqualWeight

    pool = sorted(evidence, key=lambda key: evidence[key][0].physical_bar.symbol)
    portfolio = EqualWeight(gross=1.0).compose(
        {"decision": snapshot},
        universe=pool,
        as_of=as_of,
    )
    targets = {
        evidence[target.asset][0].physical_bar.symbol: target.weight for target in portfolio.targets
    }
    return targets, evidence, excluded
